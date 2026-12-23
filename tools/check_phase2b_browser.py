"""Actual Chromium Library acceptance, server/provider guard retained throughout."""

import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from steamcompass.database import Database
from steamcompass.design_demo import seed
from tools.check_browser import ORIGIN, PROJECT, ratio, server
from tools.phase2b_support import community, metadata


def main():
    output = PROJECT / "docs/phase-2b-evidence"
    output.mkdir(exist_ok=True)
    report = {"screenshots": [], "checks": [], "external_requests": 0, "browser_errors": 0}
    with TemporaryDirectory(prefix="sc-2b-browser-") as temp, sync_playwright() as pw:
        directory = Path(temp)
        db = Database(directory / "browser.sqlite3")
        password = secrets.token_urlsafe(32) + " synthetic"
        seed(db, password)
        metadata(db)
        community(db, directory, 40000)
        browser = pw.chromium.launch()
        for normal in (True, False):
            context = browser.new_context(reduced_motion="reduce")
            blocked = []
            errors = []
            context.route(
                "**/*",
                lambda route, blocked=blocked: (
                    route.continue_()
                    if route.request.url.startswith(ORIGIN + "/")
                    else (blocked.append("blocked"), route.abort())
                ),
            )
            page = context.new_page()
            page.on("pageerror", lambda _, errors=errors: errors.append("page error"))
            page.on(
                "console",
                lambda m, errors=errors: (
                    errors.append("console error") if m.type == "error" else None
                ),
            )
            with server(db.path, normal=normal):
                page.goto(ORIGIN + "/login")
                page.get_by_label("Username", exact=True).fill("explorer")
                page.get_by_label("Password", exact=True).fill(password)
                page.get_by_role("button", name="Sign in", exact=True).click()
                page.wait_for_url(ORIGIN + "/")
                for width, height, label in (
                    (1440, 900, "desktop"),
                    (1280, 800, "handheld"),
                    (390, 844, "mobile"),
                ):
                    page.set_viewport_size({"width": width, "height": height})
                    for route, name in (
                        ("/library?profile=1", "grid"),
                        ("/library?profile=1&view=table", "table"),
                        ("/library/3000000?profile=1&view=table&q=Signal", "detail"),
                        ("/library?profile=1&native_linux=yes&genre=Strategy", "filters"),
                        ("/library?profile=1&native_linux=unknown", "unknown"),
                        ("/library?profile=2", "empty"),
                    ):
                        page.goto(ORIGIN + route)
                        expect(page.locator("h1")).to_be_visible()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        page.evaluate("window.scrollTo(0,0)")
                        filename = f"{'normal' if normal else 'demo'}-{name}-{label}.png"
                        page.screenshot(path=str(output / filename), animations="disabled")
                        report["screenshots"].append(filename)
                        if name == "detail":
                            page.get_by_role("heading", name="Know what runs.", exact=True).locator(
                                ".."
                            ).scroll_into_view_if_needed()
                            extra = f"{'normal' if normal else 'demo'}-compatibility-{label}.png"
                            page.screenshot(path=str(output / extra), animations="disabled")
                            report["screenshots"].append(extra)
                    page.goto(ORIGIN + "/library?profile=1")
                    page.get_by_label("Search games", exact=True).fill("Signal")
                    page.get_by_role("button", name="Apply", exact=True).click()
                    expect(
                        page.get_by_role("heading", name="1 matching game", exact=True)
                    ).to_be_visible()
                    assert "q=Signal" in page.url
                    expect(
                        page.get_by_role("heading", name="1 matching game", exact=True)
                    ).to_be_focused()
                    page.get_by_role("heading", name="Signal Frontier", exact=True).click()
                    expect(page.get_by_role("heading", name="Personal notes")).to_be_visible()
                    page.get_by_label("Notes for this profile", exact=True).fill(
                        "Synthetic browser note <safe>"
                    )
                    # Wait for the persisted POST and its HX-Redirect navigation. The filled
                    # textarea alone already has this value before the mutation completes.
                    with page.expect_navigation(wait_until="networkidle"):
                        with page.expect_response(
                            lambda r: r.request.method == "POST" and "/notes?" in r.url
                        ) as saved:
                            page.get_by_role("button", name="Save notes", exact=True).click()
                    assert saved.value.status == 200
                    assert "q=Signal" in page.url
                    expect(page.get_by_label("Notes for this profile", exact=True)).to_have_value(
                        "Synthetic browser note <safe>"
                    )
                    page.get_by_role("link", name="Back to Library", exact=False).click()
                    expect(
                        page.get_by_role("heading", name="1 matching game", exact=True)
                    ).to_be_visible()
                    page.keyboard.press("Tab")
                    assert (
                        page.locator(":focus").evaluate("e=>getComputedStyle(e).outlineStyle")
                        == "solid"
                    )
                    assert page.evaluate('matchMedia("(prefers-reduced-motion: reduce)").matches')
                    page.goto(ORIGIN + "/backlog?profile=1")
                    selection = page.locator(".backlog-select input").first
                    selection.focus()
                    page.keyboard.press("Space")
                    expect(page.locator("#selection-count")).to_have_text("(1)")
                    page.keyboard.press("Space")
                    expect(page.locator("#selection-count")).to_be_empty()
                    apply = page.get_by_role("button", name="Apply to selected games")
                    expect(apply).to_be_disabled()
                    page_size = page.locator(".backlog-select input").count()
                    page.get_by_role("button", name="Select this page").click()
                    expect(page.locator(".backlog-select input:checked")).to_have_count(page_size)
                    expect(page.locator("#selection-count")).to_have_text(f"({page_size})")
                    expect(apply).to_be_enabled()
                    page.get_by_role("button", name="Clear selection").click()
                    expect(page.locator(".backlog-select input:checked")).to_have_count(0)
                    expect(apply).to_be_disabled()
                    report["checks"].append(
                        f"{'normal' if normal else 'demo'} {label}: "
                        "search, HTMX, detail, notes, context, focus, motion, overflow"
                    )
            assert not blocked and not errors
            context.close()
        browser.close()
    report["contrast"] = {
        "muted_on_panel": ratio("#a5b6c7", "#131e2b"),
        "body_on_background": ratio("#e5edf3", "#0d141e"),
    }
    assert min(report["contrast"].values()) >= 4.5
    (output / "browser-verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
