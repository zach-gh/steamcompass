"""Exercise only the disposable, network-guarded Steam simulation."""

import os
import re
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from steamcompass.database import Database
from steamcompass.design_demo import seed
from tools.check_browser import ORIGIN, server


def main():
    with TemporaryDirectory(prefix="sc-sync-") as root, sync_playwright() as pw:
        secret = secrets.token_urlsafe(32) + " synthetic"
        demo = Database(Path(root) / "demo.sqlite3")
        seed(demo, secret)
        errors = []
        browser = pw.chromium.launch()
        context = browser.new_context(reduced_motion="reduce", service_workers="block")

        def route_request(route):
            if route.request.url.startswith(ORIGIN + "/"):
                route.continue_()
            else:
                errors.append("unexpected request")
                route.abort()

        context.route("**/*", route_request)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("browser error"))

        def capture(name, width, height):
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate("window.scrollTo(0,0)")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if target := os.getenv("SC_STEAM_EVIDENCE_DIR"):
                page.screenshot(
                    path=Path(target) / f"steam-{name}.png", full_page=True, animations="disabled"
                )

        def grant(kind):
            section = page.locator("#" + kind)
            section.get_by_role("checkbox").check()
            section.get_by_role("button", name="Enable demo").press("Enter")
            expect(section).to_contain_text("DEMO ACTIVE")
            return section

        def wait_result(kind, label):
            for _ in range(25):
                if label in page.locator("#" + kind + " strong").inner_text():
                    return
                time.sleep(0.3)
                page.reload()
            raise AssertionError(f"Missing {kind} outcome")

        with server(demo.path, steam_demo=True):
            page.goto(ORIGIN + "/login")
            page.get_by_label("Username", exact=True).fill("explorer")
            page.get_by_label("Password", exact=True).fill(secret)
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.wait_for_url(ORIGIN + "/")
            page.goto(ORIGIN + "/settings?profile=1")
            page.get_by_text("Steam sync & history").click()
            capture("before", 1440, 900)
            page.get_by_text("Manage demo key").click()
            with page.expect_response(
                lambda r: r.request.method == "POST" and r.url.endswith("/credentials?profile=1")
            ) as result:
                page.get_by_text("Initialize keyring").click()
            assert result.value.status == 200
            page.wait_for_load_state("networkidle")
            page.locator("select[name=provider]").select_option("steam")
            page.locator("input[name=secret]").fill("synthetic-example")
            with page.expect_response(
                lambda r: r.request.method == "POST" and r.url.endswith("/credentials?profile=1")
            ) as result:
                page.get_by_text("Replace credential").click()
            assert result.value.status == 200
            expect(
                page.get_by_role("heading", name="STEAM · api-key").locator("..").locator("p").first
            ).to_have_text(re.compile("^Configured"))
            page.wait_for_load_state("networkidle")
            page.get_by_role("link", name="Steam sync →").click()
            page.wait_for_url(ORIGIN + "/steam?profile=1")
            owned = grant("owned")
            wait_result("owned", "Complete")
            owned.locator("input[name=hours]").fill("168")
            owned.get_by_text("Save schedule").click()
            expect(owned).to_contain_text("permission ends before this schedule runs")
            owned.locator("input[name=hours]").fill("12")
            owned.get_by_text("Save schedule").click()
            expect(owned).to_contain_text("Next run")
            grant("recent")
            wait_result("recent", "Complete")
            page.goto(ORIGIN + "/library/4200001?profile=1")
            page.get_by_text("Check demo reviews & achievements").click()
            for kind in ("reviews", "achievements"):
                section = grant(kind)
                expect(section.locator("input[name=appid]")).to_have_value("4200001")
                section.get_by_role("button", name="Refresh").click()
                wait_result(kind, "Available")
            for size in [("desktop", 1440, 900), ("handheld", 1280, 800), ("mobile", 390, 844)]:
                capture(*size)
            page.locator("#reviews").get_by_text("AppID 4200001").click()
            expect(page.locator("main")).to_contain_text("Glass Harbor")
            expect(page.locator("main")).to_contain_text("80 reviews")
            expect(page.locator("main")).to_contain_text("1 / 2 unlocked")
            page.go_back()
            owned.get_by_text("Revoke permission").click()
            expect(owned).to_contain_text("CONSENT REVOKED")
            expect(owned).not_to_contain_text("Next run")
            expect(page.locator("#recent")).to_contain_text("DEMO ACTIVE")
            assert not errors
            browser.close()
        print("Guarded Steam demo passed, 3 viewports, no page errors or external requests")


if __name__ == "__main__":
    main()
