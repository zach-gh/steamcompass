"""Actual Chromium3A/3B checkpoint; authored data only, server provider guard retained."""

import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from steamcompass.database import Database
from steamcompass.demo_prices import seed_prices
from steamcompass.design_demo import seed
from tools.check_browser import ORIGIN, PROJECT, server


def main():
    output = PROJECT / "docs/phase-3-evidence"
    output.mkdir(exist_ok=True)
    report = {
        "checks": [],
        "screenshots": [],
        "external_requests": 0,
        "browser_errors": 0,
        "scope": "Partial3A/3B UI checkpoint; not full Phase3 acceptance",
    }
    with TemporaryDirectory(prefix="sc-phase3-browser-") as temp, sync_playwright() as pw:
        db = Database(Path(temp) / "browser.sqlite3")
        password = secrets.token_urlsafe(32) + " synthetic"
        seed(db, password)
        seed_prices(db)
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
                        ("/wishlist?profile=1", "wishlist"),
                        ("/wishlist/3100000?profile=1", "price-detail"),
                        ("/wishlist/3100001?profile=1", "conditional-offer"),
                        ("/wishlist/3100002?profile=1", "unknown-offer"),
                        ("/alerts?profile=1", "alerts"),
                        ("/credentials", "credentials"),
                        ("/wishlist/import?profile=1", "import"),
                    ):
                        page.goto(ORIGIN + route)
                        expect(page.locator("h1")).to_be_visible()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        filename = f"{'normal' if normal else 'demo'}-{name}-{label}.png"
                        page.screenshot(path=str(output / filename), animations="disabled")
                        report["screenshots"].append(filename)
                    page.goto(ORIGIN + "/wishlist?profile=1")
                    page.get_by_label("Search tracked games", exact=True).fill("Starfall")
                    page.get_by_role("button", name="Apply", exact=True).click()
                    expect(
                        page.get_by_role("heading", name="1 matching game", exact=True)
                    ).to_be_visible()
                    page.get_by_role("heading", name="Starfall Caravan", exact=True).click()
                    page.wait_for_url(ORIGIN + "/wishlist/3100000?profile=1")
                    page.get_by_label("Personal notes", exact=True).fill(
                        "Invented browser note <safe>"
                    )
                    revision = page.locator('input[name="revision"]').first.input_value()
                    page.get_by_role("button", name="Save preferences", exact=True).click()
                    page.wait_for_function(
                        "previous => document.querySelector('input[name=revision]')"
                        "?.value !== previous",
                        arg=revision,
                    )
                    expect(page.get_by_label("Personal notes", exact=True)).to_have_value(
                        "Invented browser note <safe>"
                    )
                    page.wait_for_load_state("networkidle")
                    page.get_by_label("Target price", exact=True).fill("1.001")
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and "/wishlist/" in r.url
                    ):
                        page.get_by_role("button", name="Save preferences", exact=True).click()
                    expect(
                        page.get_by_role("heading", name="Check the submitted values", exact=True)
                    ).to_be_visible()
                    page.goto(ORIGIN + "/alerts?profile=1")
                    page.get_by_role("button", name="Mark all read", exact=True).click()
                    expect(
                        page.get_by_text(
                            "0 unread · Local history is independent of external delivery.",
                            exact=True,
                        )
                    ).to_be_visible()
                    page.wait_for_load_state("networkidle")
                    page.get_by_role("link", name="Skip to content", exact=True).focus()
                    page.keyboard.press("Tab")
                    assert (
                        page.locator(":focus").evaluate("e=>getComputedStyle(e).outlineStyle")
                        == "solid"
                    )
                    assert page.evaluate('matchMedia("(prefers-reduced-motion: reduce)").matches')
                    report["checks"].append(
                        f"{'normal' if normal else 'demo'} {label}: "
                        "search/HTMX, notes, target validation, alerts/read, focus/motion/overflow"
                    )
                if not normal:
                    page.goto(ORIGIN + "/credentials")
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and r.url.endswith("/credentials")
                    ) as mutation:
                        page.get_by_role(
                            "button", name="Initialize synthetic keyring", exact=True
                        ).click()
                    assert mutation.value.status == 200
                    page.wait_for_load_state("networkidle")
                    page.goto(ORIGIN + "/credentials")
                    marker = "synthetic-browser-credential-fixture"
                    page.get_by_label("Invented credential", exact=True).fill(marker)
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and r.url.endswith("/credentials")
                    ) as mutation:
                        page.get_by_role(
                            "button", name="Replace synthetic credential", exact=True
                        ).click()
                    assert mutation.value.status == 200
                    page.wait_for_load_state("networkidle")
                    page.goto(ORIGIN + "/credentials")
                    expect(page.get_by_label("Invented credential", exact=True)).to_have_value("")
                    row = page.get_by_role("heading", name="ITAD · api-key", exact=True).locator(
                        ".."
                    )
                    expect(
                        row.get_by_text(
                            "Configured · encrypted · protected storage verified; "
                            "value unchecked; live dispatch closed",
                            exact=True,
                        )
                    ).to_be_visible()
                    assert marker not in page.content() and marker not in page.url
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and r.url.endswith("/credentials")
                    ) as mutation:
                        page.get_by_role(
                            "button", name="Rotate synthetic encryption key", exact=True
                        ).click()
                    assert mutation.value.status == 200
                    page.wait_for_load_state("networkidle")
                    page.goto(ORIGIN + "/credentials")
                    assert marker not in page.content()
                    report["checks"].append(
                        "demo synthetic credential initialize/replace/rotation; no value reflection"
                    )
            assert not blocked and not errors
            context.close()
        browser.close()
    (output / "browser-checkpoint.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        "Phase3 partial browser checkpoint passed:6 layout/flow cases; no external requests/errors"
    )


if __name__ == "__main__":
    main()
