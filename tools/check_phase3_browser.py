"""Actual Chromium3A/3B checkpoint; authored data only, server provider guard retained."""

import json
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from steamcompass.database import Database
from steamcompass.demo_prices import seed_prices
from steamcompass.design_demo import seed
from tools.check_browser import ORIGIN, PROJECT, server


def main():
    output = PROJECT / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-3-final-evidence")
    output.mkdir(exist_ok=True)
    report = {
        "checks": [],
        "screenshots": [],
        "external_requests": 0,
        "browser_errors": 0,
        "scope": "Final bounded Phase3 UI; SC-3-01/02 corrected; no live provider traffic",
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
                        ("/settings?profile=1", "settings-health"),
                        ("/notifications", "notification-settings"),
                        ("/wishlist/import?profile=1", "import"),
                    ):
                        page.goto(ORIGIN + route)
                        expect(page.locator("h1")).to_be_visible()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        filename = f"{'normal' if normal else 'demo'}-{name}-{label}.png"
                        page.screenshot(path=str(output / filename), animations="disabled")
                        report["screenshots"].append(filename)
                        if name == "price-detail":
                            page.get_by_role(
                                "heading",
                                name="Comparable history during active tracking",
                                exact=True,
                            ).scroll_into_view_if_needed()
                            history_name = (
                                f"{'normal' if normal else 'demo'}-tracking-history-{label}.png"
                            )
                            page.screenshot(path=str(output / history_name), animations="disabled")
                            report["screenshots"].append(history_name)
                    page.goto(ORIGIN + "/wishlist?profile=1")
                    page.get_by_label("Search tracked games", exact=True).fill("Starfall")
                    page.get_by_role("button", name="Apply", exact=True).click()
                    expect(
                        page.get_by_role("heading", name="1 matching game", exact=True)
                    ).to_be_visible()
                    page.get_by_role("heading", name="Starfall Caravan", exact=True).click()
                    page.wait_for_url(ORIGIN + "/wishlist/3100000?profile=1&q=Starfall")
                    expect(page.get_by_role("link", name="← Wishlist")).to_have_attribute(
                        "href", "/wishlist?profile=1&q=Starfall"
                    )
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
                    mark_all = page.get_by_role("button", name="Mark all read", exact=True)
                    # The previous viewport leaves the same profile caught up.
                    if not normal or label != "desktop":
                        expect(mark_all).to_be_disabled()
                        page.get_by_role("button", name="Mark unread", exact=True).first.click()
                        expect(mark_all).to_be_enabled()
                        page.wait_for_load_state("networkidle")
                    mark_all.click()
                    expect(mark_all).to_be_disabled()
                    expect(
                        page.get_by_text(
                            "0 unread · Local history is independent of external delivery.",
                            exact=True,
                        )
                    ).to_be_visible()
                    page.wait_for_load_state("networkidle")
                    page.get_by_role("button", name="Mark unread", exact=True).first.click()
                    expect(
                        page.get_by_text(
                            "1 unread · Local history is independent of external delivery.",
                            exact=True,
                        )
                    ).to_be_visible()
                    page.wait_for_load_state("networkidle")
                    page.get_by_role("button", name="Mark read", exact=True).first.click()
                    expect(
                        page.get_by_text(
                            "0 unread · Local history is independent of external delivery.",
                            exact=True,
                        )
                    ).to_be_visible()
                    page.goto(ORIGIN + "/wishlist/import?profile=1")
                    imported_id = {"desktop": 3999101, "handheld": 3999102, "mobile": 3999103}[
                        label
                    ]
                    page.get_by_label("Wishlist data", exact=True).fill(
                        json.dumps(
                            {
                                "schema_version": 1,
                                "wishlist": [
                                    {
                                        "appid": imported_id,
                                        "name": "Invented browser import",
                                        "target_minor": 999,
                                        "alerts": True,
                                    }
                                ],
                            }
                        )
                    )
                    page.get_by_role("button", name="Preview", exact=True).click()
                    expect(page.get_by_role("status")).to_have_text(
                        "1 validated rows. Review the input before committing to profile 1."
                    )
                    page.wait_for_load_state("networkidle")
                    page.get_by_role("button", name="Commit add/update", exact=True).click()
                    page.wait_for_url(ORIGIN + "/wishlist?profile=1")
                    page.goto(ORIGIN + f"/wishlist/{imported_id}?profile=1")
                    expect(page.get_by_label("Target price", exact=True)).to_have_value("9.99")
                    target_form = page.locator("form").filter(
                        has=page.locator('input[name="kind"][value="target"]')
                    )
                    previous_rule = int(
                        target_form.locator('input[name="rule_revision"]').input_value()
                    )
                    target_form.get_by_role("checkbox").check()
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and "/rules?" in r.url
                    ) as rule_response:
                        target_form.get_by_role(
                            "button", name="Create / reset rule", exact=True
                        ).click()
                    assert rule_response.value.status == 200
                    page.wait_for_load_state("networkidle")
                    expect(
                        page.get_by_text(
                            f"target · created · revision {previous_rule + 1}", exact=True
                        )
                    ).to_be_visible()
                    target_form = page.locator("form").filter(
                        has=page.locator('input[name="kind"][value="target"]')
                    )
                    expect(target_form.get_by_role("checkbox")).to_be_checked()
                    target_form.get_by_role("checkbox").uncheck()
                    target_form.get_by_role(
                        "button", name="Create / reset rule", exact=True
                    ).click()
                    expect(
                        page.get_by_text(
                            f"target · disabled · revision {previous_rule + 2}", exact=True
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
                        "search/HTMX, notes, target validation, per-event read/unread, "
                        "import preview/commit, "
                        "rule enable/disable, focus/motion/overflow"
                    )
                page.goto(ORIGIN + "/wishlist/import?profile=2")
                page.get_by_label("Wishlist data", exact=True).fill(
                    json.dumps(
                        {
                            "schema_version": 1,
                            "wishlist": [
                                {"appid": 3100000, "name": "New profile tracking boundary"}
                            ],
                        }
                    )
                )
                page.get_by_role("button", name="Preview", exact=True).click()
                expect(page.get_by_role("status")).to_have_text(
                    "1 validated rows. Review the input before committing to profile 2."
                )
                page.wait_for_load_state("networkidle")
                page.get_by_role("button", name="Commit add/update", exact=True).click()
                page.wait_for_url(ORIGIN + "/wishlist?profile=2")
                page.goto(ORIGIN + "/wishlist/3100000?profile=2")
                expect(
                    page.get_by_text(
                        "More comparable observations are needed for a chart.", exact=True
                    )
                ).to_be_visible()
                assert "Your recorded combined comparable low:" not in page.content()
                assert "Invented browser note &lt;safe&gt;" not in page.content()
                report["checks"].append(
                    f"{'normal' if normal else 'demo'} SC-3-01: new profile excludes prior "
                    "installation history/lifetime and private notes"
                )
                if not normal:
                    page.goto(ORIGIN + "/credentials")
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and r.url.endswith("/credentials")
                    ) as mutation:
                        page.get_by_role("button", name="Initialize keyring", exact=True).click()
                    assert mutation.value.status == 200
                    page.wait_for_load_state("networkidle")
                    page.goto(ORIGIN + "/credentials")
                    marker = "synthetic-browser-credential-fixture"
                    page.get_by_label("Invented credential", exact=True).fill(marker)
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and r.url.endswith("/credentials")
                    ) as mutation:
                        page.get_by_role("button", name="Replace credential", exact=True).click()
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
                        page.get_by_role("button", name="Rotate encryption key", exact=True).click()
                    assert mutation.value.status == 200
                    page.wait_for_load_state("networkidle")
                    page.goto(ORIGIN + "/credentials")
                    assert marker not in page.content()
                    report["checks"].append(
                        "demo synthetic credential initialize/replace/rotation; no value reflection"
                    )
                    page.goto(ORIGIN + "/notifications")
                    destination = "https://staged-browser.example/invented"
                    page.get_by_label("Invented HTTPS destination", exact=True).fill(destination)
                    page.get_by_label("Approved connect addresses", exact=True).fill(
                        "93.184.216.34"
                    )
                    page.get_by_role("checkbox").check()
                    page.get_by_role(
                        "button", name="Stage synthetic destination", exact=True
                    ).click()
                    expect(
                        page.get_by_text(
                            "Configured · staged synthetic destination; live delivery closed",
                            exact=True,
                        )
                    ).to_be_visible()
                    page.wait_for_load_state("networkidle")
                    assert destination not in page.content()
                    expect(
                        page.get_by_label("Invented HTTPS destination", exact=True)
                    ).to_have_value("")
                    report["checks"].append(
                        "protected invented destination staged; no reflection, DNS or delivery"
                    )
            assert not blocked and not errors
            context.close()
        browser.close()
    (output / "browser-checkpoint.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"Phase3 final browser checks passed:{len(report['checks'])} flow groups; "
        "no external requests/errors"
    )


if __name__ == "__main__":
    main()
