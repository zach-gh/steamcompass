"""Real Chromium attribution checks over a temporary authored reader; no provider traffic."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from steamcompass.config import Settings
from steamcompass.web import create_app
from tests.test_finite_cache_reader import authored, opened
from tools.measure_finite_reader import live
from tools.measure_overview import ORIGIN


def main():
    output = Path("docs/phase-5-finite-reader-nc1-results")
    report = {
        "authored_only": True,
        "actual_G1_accessed": False,
        "external_requests": 0,
        "checks": [],
    }
    blocked = []
    errors = []
    with TemporaryDirectory(prefix="sc-finite-browser-") as t:
        a = authored.__wrapped__(Path(t))
        g, b, db, auth, token, csrf, did = a
        with (
            opened(a) as reader,
            live(create_app(Settings(database_path=db.path, port=18182), _qualification=reader)),
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch()
            context = browser.new_context(reduced_motion="reduce")
            context.add_cookies(
                [
                    {"name": "sc_session", "value": token, "url": ORIGIN},
                    {"name": "sc_csrf", "value": csrf, "url": ORIGIN},
                ]
            )

            def route(r):
                if r.request.url.startswith(ORIGIN + "/"):
                    r.continue_()
                else:
                    blocked.append("blocked")
                    r.abort()

            context.route("**/*", route)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append("browser error"))
            for width, height, label in [
                (1440, 1000, "desktop"),
                (1280, 800, "handheld"),
                (390, 844, "mobile"),
            ]:
                page.set_viewport_size({"width": width, "height": height})
                for name, url in [
                    ("library", "/library?profile=1"),
                    ("detail", "/library/3000000?profile=1"),
                    ("discovery", f"/discover?profile=1&device={did}&retained=yes"),
                ]:
                    response = page.goto(ORIGIN + url)
                    assert response.status == 200
                    notice = page.get_by_role("complementary", name="Licensed community evidence")
                    expect(notice).to_be_visible()
                    expect(notice).to_contain_text("Authored qualification fixture")
                    notice.get_by_text("Source, method and uncertainty", exact=True).click()
                    for link in [
                        "ODbL 1.0",
                        "DbCL 1.0",
                        "Immutable interpretation method",
                        "Complete implementing source and reproduction tools",
                        "Dependency lock",
                    ]:
                        expect(notice.get_by_role("link", name=link, exact=True)).to_be_visible()
                    expect(notice).to_contain_text("No additional licensed-data restrictions")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    filename = f"finite-{name}-{label}.png"
                    page.screenshot(path=str(output / filename), animations="disabled")
                    report["checks"].append(name + " " + label)
            browser.close()
    assert not blocked and not errors
    report.update(
        browser_errors=len(errors), blocked_external=len(blocked), horizontal_overflow=False
    )
    (output / "reader-browser.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
