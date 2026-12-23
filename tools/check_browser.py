"""Actual Chromium checks; isolated data, guarded server, local-only browser routing.

Run explicitly, outside pytest's global no-socket suite. No provider guard is removed.
No traces, storage states, network dumps or credential-bearing artifacts are saved.
"""

import json
import os
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from steamcompass.auth import PH, Auth
from steamcompass.database import Database
from steamcompass.design_demo import seed

PROJECT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:18181"
EVIDENCE = PROJECT / "docs/phase-2a-evidence"


@contextmanager
def server(path, *, normal=False, steam_demo=False):
    env = {**os.environ, "PYTHONPATH": str(PROJECT / "tests/network_guard")}
    process = subprocess.Popen(
        [sys.executable, str(PROJECT / "tools/browser_server.py"), str(path)]
        + (["--normal"] if normal else [])
        + (["--steam-demo"] if steam_demo else []),
        env=env,
    )
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Guarded browser server exited")
            try:
                with urlopen(ORIGIN + "/health", timeout=0.2) as result:
                    if result.status == 200:
                        break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("Loopback startup failed")
        yield
    finally:
        process.terminate()
        process.wait(timeout=10)


def ratio(a, b):
    def luminance(color):
        components = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in components]
        return sum(x * y for x, y in zip(linear, (0.2126, 0.7152, 0.0722), strict=True))

    x, y = sorted((luminance(a), luminance(b)))
    return round((y + 0.05) / (x + 0.05), 2)


def main():
    EVIDENCE.mkdir(exist_ok=True)
    secret = secrets.token_urlsafe(32) + " synthetic"
    report = {"screenshots": [], "external_requests": 0, "browser_errors": 0, "checks": []}
    started = time.perf_counter()
    encoded = PH.hash(secret)
    elapsed = (time.perf_counter() - started) * 1000
    assert PH.verify(encoded, secret)
    report["argon2_hash_ms"] = round(elapsed, 2)
    report["contrast"] = {
        "body_on_background": ratio("#e5edf3", "#0d141e"),
        "muted_on_panel": ratio("#a5b6c7", "#131e2b"),
        "button_label": ratio("#0d2332", "#5db4e3"),
        "focus_on_panel": ratio("#a2d9fa", "#131e2b"),
    }
    assert min(report["contrast"].values()) >= 4.5
    with TemporaryDirectory(prefix="sc-browser-") as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1440, "height": 900}, reduced_motion="reduce"
        )
        unexpected = []
        errors = []

        def route_request(route):
            if route.request.url.startswith(ORIGIN + "/"):
                route.continue_()
            else:
                unexpected.append("blocked external request")
                route.abort()

        context.route("**/*", route_request)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append("browser error"))
        page.on(
            "console",
            lambda message: (
                errors.append("console error")
                if message.type == "error"
                and not any(code in message.text for code in ("400", "403"))
                else None
            ),
        )

        def screenshot(name, width, height):
            page.set_viewport_size({"width": width, "height": height})
            page.screenshot(path=str(EVIDENCE / name), full_page=False, animations="disabled")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            report["screenshots"].append(name)

        initial = Database(Path(directory) / "first-run.sqlite3")
        initial.initialize()
        auth = Auth(initial)
        token = auth.issue_bootstrap()
        with server(initial.path, normal=True):
            page.goto(ORIGIN + "/setup")
            screenshot("setup-desktop.png", 1440, 900)
            screenshot("setup-mobile.png", 390, 844)
            page.keyboard.press("Tab")
            assert page.locator(":focus").count() == 1
            assert (
                page.locator(":focus").evaluate("e => getComputedStyle(e).outlineStyle") == "solid"
            )
            page.keyboard.press("Tab")
            assert page.locator(":focus").get_attribute("href") == "/"
            for element_id in ("token", "username", "password"):
                page.keyboard.press("Tab")
                assert page.locator(":focus").get_attribute("id") == element_id
            report["checks"].append("Keyboard order and visible focus on setup")
            page.get_by_label("Bootstrap token", exact=True).fill(token)
            page.get_by_label("Username", exact=True).fill("synthetic-admin")
            page.get_by_label("Create a password", exact=True).fill(secret)
            page.get_by_role("button", name="Create administrator").click()
            page.wait_for_url(ORIGIN + "/login")
            page.get_by_label("Username", exact=True).fill("synthetic-admin")
            page.get_by_label("Password", exact=True).fill(secret)
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.wait_for_url(ORIGIN + "/onboarding")
            page.get_by_label("I understand administrator").check()
            page.get_by_role("button", name="Finish local setup").click()
            page.wait_for_url(ORIGIN + "/")
            assert page.get_by_text("A clear horizon.").is_visible()
            report["checks"].append(
                "Protected bootstrap → login → provider-free onboarding → empty state"
            )
            # Finish deferred favicon loads before stopping this disposable server.
            page.wait_for_load_state("networkidle")
        context.clear_cookies()
        demo = Database(Path(directory) / "concept.sqlite3")
        seed(demo, secret)
        with server(demo.path):
            page.goto(ORIGIN + "/login")
            screenshot("login-desktop.png", 1440, 900)
            screenshot("login-mobile.png", 390, 844)
            page.get_by_label("Username", exact=True).fill("explorer")
            page.get_by_label("Password", exact=True).fill("wrong synthetic password")
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page.get_by_role("alert")).to_be_visible()
            screenshot("login-error-mobile.png", 390, 844)
            page.get_by_label("Username", exact=True).fill("explorer")
            page.get_by_label("Password", exact=True).fill(secret)
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.wait_for_url(ORIGIN + "/")
            for name, width, height in [
                ("overview-desktop.png", 1440, 900),
                ("overview-handheld.png", 1280, 800),
                ("overview-mobile.png", 390, 844),
            ]:
                screenshot(name, width, height)
                assert page.get_by_role("heading", name="Your library, in sight.").is_visible()
                assert page.get_by_text("Invented games and local sample records.").is_visible()
            page.get_by_label("Account menu", exact=True).focus()
            page.keyboard.press("Enter")
            expect(page.locator(".mobile-menu a[href='/account']")).to_be_visible()
            page.keyboard.press("Tab")
            page.keyboard.press("Escape")
            expect(page.locator(".mobile-menu summary")).to_be_focused()
            expect(page.locator(".mobile-menu a[href='/account']")).to_be_hidden()
            page.keyboard.press("Enter")
            page.locator(".mobile-menu button").focus()
            page.keyboard.press("Tab")
            expect(page.locator(".mobile-menu a[href='/account']")).to_be_hidden()
            assert page.locator("#main :focus").count() == 1
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("button", name="Collapse navigation").click()
            assert page.locator("body").evaluate("e=>e.classList.contains('compact')")
            page.get_by_role("button", name="Expand navigation").click()
            assert page.evaluate(
                "htmx.config.allowEval===false && htmx.config.allowScriptTags===false "
                "&& htmx.config.historyCacheSize===0"
            )
            page.get_by_role("button", name="Collapse navigation").click()
            page.get_by_label("Active profile", exact=True).select_option("2")
            page.get_by_role("button", name="Switch", exact=True).click()
            page.wait_for_url(ORIGIN + "/?profile=2")
            assert page.get_by_text("A clear horizon.").is_visible()
            expect(page.locator("#main")).to_be_focused()
            expect(page.locator("nav [aria-current='page']")).to_have_attribute(
                "aria-label", "Overview"
            )
            expect(page.locator(".sidebar [aria-label='Library']")).to_have_attribute(
                "href", "/library?profile=2"
            )
            expect(page.locator(".mobile-menu a").filter(has_text="Devices")).to_have_attribute(
                "href", "/devices?profile=2"
            )
            page.get_by_role("button", name="Expand navigation").click()
            page.get_by_label("Active profile", exact=True).select_option("1")
            page.get_by_role("button", name="Switch", exact=True).click()
            page.wait_for_url(ORIGIN + "/?profile=1")
            assert page.get_by_role("heading", name="Signal Frontier", exact=True).is_visible()
            expect(page.locator("#main")).to_be_focused()
            card = page.locator(".game-grid").get_by_role("link", name="Signal Frontier")
            card.focus()
            page.keyboard.press("Enter")
            page.wait_for_url(ORIGIN + "/library/3000000?profile=1")
            expect(page.locator("h1")).to_have_text("Signal Frontier")
            assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
            report["checks"].append(
                "Responsive overflow, collapsed navigation, profile switching via HTMX under CSP, "
                "empty/disabled states, reduced motion"
            )
            page.goto(ORIGIN + "/admin")
            page.get_by_label("Username", exact=True).fill("synthetic-crew")
            page.get_by_role("button", name="Create single-use activation token").click()
            expect(page.locator("#activation")).to_be_visible()
            invitation = page.locator("#activation").input_value()
            page.get_by_role("button", name="Show token").click()
            assert page.locator("#activation").get_attribute("type") == "text"
            # Token remains only in memory; no screenshot/trace/storage dump here.
            recipient = browser.new_context()
            recipient.route("**/*", route_request)
            invited = recipient.new_page()
            invited.goto(ORIGIN + "/activate")
            invited.get_by_label("Activation token", exact=True).fill(invitation)
            invited.get_by_label("Create a password", exact=True).fill(secret)
            invited.get_by_role("button", name="Activate account", exact=True).click()
            invited.wait_for_url(ORIGIN + "/login")
            invited.get_by_label("Username", exact=True).fill("synthetic-crew")
            invited.get_by_label("Password", exact=True).fill(secret)
            invited.get_by_role("button", name="Sign in", exact=True).click()
            invited.wait_for_url(ORIGIN + "/")
            expect(invited.get_by_text("A clear horizon.")).to_be_visible()
            recipient.close()
            page.goto(ORIGIN + "/")
            report["checks"].append(
                "Administrator invitation, HTMX token reveal, single-use activation "
                "and standard-user sign-in"
            )
            page.get_by_role("button", name="Sign out", exact=True).click()
            page.wait_for_url(ORIGIN + "/login")
            report["checks"].append("Protected logout")
            # Finish deferred favicon loads before stopping this disposable server.
            page.wait_for_load_state("networkidle")
        context.clear_cookies()
        normal = Database(Path(directory) / "normal.sqlite3")
        seed(normal, secret)
        with normal.transaction(write=True) as c:
            c.execute("UPDATE library SET observed_at='2020-01-01T00:00:00+00:00'")
            c.execute(
                "UPDATE library SET total_minutes=NULL,recent_minutes=NULL WHERE appid=3000000"
            )
        with server(normal.path, normal=True):
            page.goto(ORIGIN + "/login")
            page.get_by_label("Username", exact=True).fill("explorer")
            page.get_by_label("Password", exact=True).fill(secret)
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.wait_for_url(ORIGIN + "/")
            for name, width, height in [
                ("normal-overview-desktop.png", 1440, 900),
                ("normal-overview-handheld.png", 1280, 800),
                ("normal-overview-mobile.png", 390, 844),
            ]:
                screenshot(name, width, height)
                assert page.get_by_text("Stale local records", exact=True).count() == 1
                assert not page.get_by_text("SYNTHETIC DEMO", exact=True).count()
            page.set_viewport_size({"width": 1280, "height": 800})
            page.goto(ORIGIN + "/settings?profile=1")
            expect(page.get_by_role("heading", name="Installation settings")).to_be_visible()
            screenshot("normal-settings-handheld.png", 1280, 800)
            page.goto(ORIGIN + "/?profile=2")
            expect(page.get_by_text("A clear horizon.")).to_be_visible()
            screenshot("normal-empty-mobile.png", 390, 844)
            page.goto(ORIGIN + "/?profile=1")
            page.evaluate("""() => {
                const option = document.createElement('option');
                option.value='999999'; option.textContent='Unavailable profile';
                document.querySelector('#profile').append(option);
            }""")
            page.get_by_label("Active profile", exact=True).select_option("999999")
            page.get_by_role("button", name="Switch", exact=True).click()
            expect(page.get_by_role("heading", name="Access denied", exact=True)).to_be_visible()
            screenshot("access-denied-mobile.png", 390, 844)
            with normal.transaction(write=True) as c:
                c.execute("UPDATE sessions SET activity=0")
            page.goto(ORIGIN + "/account")
            page.wait_for_url(ORIGIN + "/login?state=expired")
            screenshot("session-expired-mobile.png", 390, 844)
            page.get_by_label("Username", exact=True).fill("explorer")
            page.get_by_label("Password", exact=True).fill(secret)
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.wait_for_url(ORIGIN + "/")
            with normal.transaction(write=True) as c:
                c.execute("UPDATE sessions SET reauthenticated=?", (time.time() - 601,))
            page.goto(ORIGIN + "/admin")
            page.get_by_label("Username", exact=True).fill("pending-review")
            page.get_by_role("button", name="Create single-use activation token").click()
            page.wait_for_url(ORIGIN + "/reauth")
            screenshot("reauthentication-mobile.png", 390, 844)
            page.get_by_label("Current password", exact=True).fill("wrong synthetic password")
            page.get_by_role("button", name="Confirm password", exact=True).click()
            expect(page.get_by_role("alert")).to_be_visible()
            screenshot("reauthentication-error-mobile.png", 390, 844)
            page.get_by_label("Current password", exact=True).fill(secret)
            page.get_by_role("button", name="Confirm password", exact=True).click()
            page.wait_for_url(ORIGIN + "/account")
            with normal.transaction() as c:
                assert (
                    c.execute(
                        "SELECT count(*) FROM app_users WHERE username='pending-review'"
                    ).fetchone()[0]
                    == 0
                )
            report["checks"].append(
                "Normal-instance authorized Overview/settings, stale and unknown records, "
                "empty profile, "
                "expired-session login and reauthentication without sensitive-form replay"
            )
            # Exercise the provider-disabled first-library path on the previously empty profile.
            page.goto(ORIGIN + "/?profile=2")
            page.get_by_role("link", name="Import library →").click()
            page.get_by_label("Library data").fill(
                "schema_version,appid,name,total_minutes\n"
                "1,4001000,North & South,0\n1,4001001,Lost Beacon,45"
            )
            page.get_by_role("button", name="Preview library").click()
            expect(page.get_by_role("status")).to_have_text("2 validated · Profile 2")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_label("Apply these records").check()
            page.get_by_role("button", name="Import reviewed games").click()
            expect(page.get_by_role("status")).to_have_text("2 entries processed")
            page.get_by_role("link", name="Find a game").click()
            expect(page.get_by_role("heading", name="No eligible games")).to_be_visible()
            page.get_by_role("link", name="Include unknown compatibility").click()
            expect(page.get_by_role("heading", name="2 eligible matches")).to_be_visible()
            expect(page.get_by_role("link", name="North & South")).to_be_visible()
            page.goto(ORIGIN + "/backlog?profile=2")
            first = page.locator('input[name="select_4001000"]')
            first.focus()
            page.keyboard.press("Space")
            page.keyboard.press("Tab")
            expect(page.locator('a[href="#bulk-status"]:focus')).to_be_in_viewport()
            page.keyboard.press("Enter")
            expect(page.locator("#bulk-status")).to_be_focused()
            page.locator('input[name="select_4001001"]').check()
            page.get_by_label("New manual status").select_option("unstarted")
            page.get_by_role("button", name="Apply to selected games").click()
            expect(page.locator(".personal-list")).to_contain_text("Unstarted")
            page.goto(ORIGIN + "/library?profile=2&status=unstarted")
            expect(page.get_by_role("heading", name="2 matching games")).to_be_visible()
            report["checks"].append(
                "Provider-disabled library preview, confirmed import, explicit exploration, "
                "checkbox bulk update and profile-scoped filters"
            )
            # Exercise the same bounded file transport as a large import, including reimport.
            collection = "schema_version,appid,name,total_minutes\n" + "".join(
                f"1,{4200000 + i},Sky Atlas {i},{i + 5}\n" for i in range(1000)
            )

            def file_preview(contents):
                page.goto(ORIGIN + "/library/import?profile=2")
                page.get_by_label("Library file").set_input_files(
                    {"name": "collection.csv", "mimeType": "text/csv", "buffer": contents.encode()}
                )
                page.get_by_role("button", name="Preview file").click()
                expect(page.locator("#review-title")).to_be_visible(timeout=20000)
                expect(page.locator("#review-title")).to_be_focused()

            file_preview(collection)
            page.get_by_role("button", name="Cancel preview").click()
            expect(page.locator("#file-message")).to_contain_text("No changes saved")
            file_preview(collection)
            expect(page.locator("#apply-file")).to_contain_text("games")
            page.get_by_label("I reviewed the changes").check()
            page.locator("#apply-file").click()
            expect(page.locator("#file-message")).to_contain_text("games saved", timeout=20000)
            file_preview(
                collection.replace("Atlas 1,6\n", "Atlas 1,1\n").replace(
                    "Atlas 2,7\n", "Atlas 2,27\n"
                )
                + "1,4300000,Harbor Signal,15\n"
            )
            expect(page.locator("#review-filter")).to_have_value("conflicts")
            expect(page.locator("#differences")).to_contain_text("Lower value")
            for width, height, label in (
                (1440, 900, "desktop"),
                (1280, 800, "handheld"),
                (390, 844, "mobile"),
            ):
                page.evaluate("window.scrollTo(0, 0)")
                screenshot(f"reimport-{label}.png", width, height)
            page.get_by_role("button", name="998 Unchanged").click()
            expect(page.locator("#record-range")).to_contain_text("998")
            page.get_by_role("button", name="1 Conflicts").click()
            expect(page.locator("#differences")).to_be_focused()
            page.get_by_label("Search preview").fill("4200001")
            expect(page.locator("#differences")).to_contain_text("Sky Atlas 1")
            page.get_by_label("I reviewed the changes").check()
            expect(page.locator("#apply-file")).to_have_text("Import 2 games")
            page.locator("#apply-file").click()
            expect(page.locator("#file-message")).to_contain_text("2 games saved")
            file_preview(collection + "1,4200001,Duplicate,25\n")
            expect(page.locator("#differences")).to_contain_text("Duplicate AppID")
            expect(page.locator("#approval")).to_be_hidden()
            report["checks"].append(
                "Large file cancel, confirm, conflict review, update and duplicate refusal"
            )
            page.goto(ORIGIN + "/library?profile=2&size=100")
            page.get_by_role("link", name="Skip to page controls").focus()
            page.keyboard.press("Enter")
            expect(page.locator("#pages")).to_be_focused()
            page.keyboard.press("Tab")
            expect(page.locator("#pages :focus")).to_have_text("Next")
            assert page.evaluate(
                "matchMedia('(prefers-reduced-motion: reduce)').matches && "
                "getComputedStyle(document.documentElement).scrollBehavior === 'auto' && "
                "document.getAnimations().length === 0"
            )
            report["checks"].append(
                "Mobile menu dismissal, selected-game status jump, pagination and reduced motion"
            )
            plain = browser.new_context(
                java_script_enabled=False, viewport={"width": 390, "height": 844}
            )
            plain.route("**/*", route_request)
            basic = plain.new_page()
            basic.goto(ORIGIN + "/login")
            basic.get_by_label("Username", exact=True).fill("explorer")
            basic.get_by_label("Password", exact=True).fill(secret)
            basic.get_by_role("button", name="Sign in", exact=True).click()
            basic.wait_for_url(ORIGIN + "/")
            expect(basic.locator(".basic-mode")).to_be_visible()
            basic.get_by_label("Account menu", exact=True).press("Enter")
            expect(basic.locator(".mobile-menu[open]>div")).to_have_css("position", "static")
            plain.close()
            report["checks"].append("No-script mobile navigation keeps content below open menu")
            page.wait_for_load_state("networkidle")
        browser.close()
        report["external_requests"] = len(unexpected)
        # HTMX handles generic validation errors without script/CSP errors.
        report["browser_errors"] = len(errors)
        assert not unexpected
        assert not errors, "Unexpected browser/CSP error"
    (EVIDENCE / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
