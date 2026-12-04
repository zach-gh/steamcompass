"""Actual Chromium normal/demo workflows, authored data and blocked external routing."""

import json
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from steamcompass.database import Database
from steamcompass.demo_facts import seed_facts
from steamcompass.demo_personal import seed_personal
from steamcompass.demo_prices import seed_prices
from steamcompass.design_demo import seed
from tools.check_browser import ORIGIN, PROJECT, ratio, server


def main():
    output = PROJECT / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-4-evidence")
    output.mkdir(exist_ok=True)
    report = {
        "checks": [],
        "screenshots": [],
        "external_requests": 0,
        "browser_errors": 0,
        "scope": "Authored synthetic Phase4, normal and demo, no provider calls",
        "contrast": {
            "body": ratio("#e5edf3", "#0d141e"),
            "muted": ratio("#a5b6c7", "#131e2b"),
            "button": ratio("#0d2332", "#5db4e3"),
            "focus": ratio("#a2d9fa", "#131e2b"),
        },
    }
    assert min(report["contrast"].values()) >= 4.5
    with TemporaryDirectory(prefix="sc-phase4-browser-") as temp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        for normal in (True, False):
            db = Database(Path(temp) / f"browser-{normal}.sqlite3")
            password = secrets.token_urlsafe(32) + " synthetic"
            seed(db, password)
            seed_facts(db)
            seed_prices(db)
            seed_personal(db, password)
            context = browser.new_context(reduced_motion="reduce")
            blocked, errors = [], []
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
                        ("/?profile=1", "overview"),
                        ("/backlog?profile=1", "backlog"),
                        ("/devices?profile=1", "devices"),
                        ("/discover?profile=1&device=1&retained=yes", "discover"),
                        ("/discover?profile=1&device=1&retained=yes&pick=yes", "random"),
                        ("/library/3000000?profile=1&device=1", "detail"),
                        ("/discover?profile=1&mode=online_coop", "no-candidates"),
                        ("/devices?profile=2", "empty-devices"),
                    ):
                        page.goto(ORIGIN + route)
                        expect(page.locator("h1")).to_be_visible()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                            name
                        )
                        filename = f"{'normal' if normal else 'demo'}-{name}-{label}.png"
                        page.screenshot(path=str(output / filename), animations="disabled")
                        report["screenshots"].append(filename)
                        if name == "detail":
                            page.get_by_role(
                                "heading", name="Your backlog preferences"
                            ).scroll_into_view_if_needed()
                            filename = f"{'normal' if normal else 'demo'}-preferences-{label}.png"
                            page.screenshot(path=str(output / filename), animations="disabled")
                            report["screenshots"].append(filename)
                        if name == "discover":
                            expect(
                                page.get_by_text(
                                    "Personally confirmed on this device", exact=False
                                ).first
                            ).to_be_visible()
                        if name == "random":
                            expect(
                                page.get_by_role("region", name="Random selection")
                            ).to_be_visible()
                    page.goto(ORIGIN + "/backlog?profile=1")
                    page.get_by_label("Search", exact=True).fill("Signal")
                    page.get_by_role("button", name="Apply filters", exact=True).click()
                    expect(page.get_by_text("1 matching applications", exact=False)).to_be_visible()
                    page.get_by_label("Name for these filters").fill("Browser " + label)
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and "/saved-searches?" in r.url
                    ) as saved:
                        page.get_by_role("button", name="Save current search", exact=True).click()
                    assert saved.value.status == 303, (saved.value.status, saved.value.text()[:120])
                    page.wait_for_url(ORIGIN + "/backlog?profile=1")
                    expect(page.get_by_text("Browser " + label, exact=True)).to_be_visible()
                    page.get_by_text("Browser " + label, exact=True).click()
                    page.get_by_role("link", name="Apply saved search", exact=True).last.click()
                    expect(page.get_by_label("Search", exact=True)).to_have_value("Signal")
                    page.goto(ORIGIN + "/library/3000000?profile=1&device=1")
                    page.get_by_label("Manual status").select_option("completed")
                    page.get_by_label("Normal playthrough (minutes)", exact=True).fill("600")
                    page.get_by_role("button", name="Save backlog preferences", exact=True).click()
                    expect(page.get_by_label("Manual status")).to_have_value("completed")
                    page.get_by_label("Notes for this profile").fill(
                        "Authored browser note " + label
                    )
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and "/notes?" in r.url
                    ):
                        page.get_by_role("button", name="Save notes", exact=True).click()
                    expect(page.get_by_label("Notes for this profile")).to_have_value(
                        "Authored browser note " + label
                    )
                    expect(
                        page.get_by_label("Normal playthrough (minutes)", exact=True)
                    ).to_have_value("600")
                    page.get_by_label("My assessment").select_option("works")
                    page.get_by_role("button", name="Save personal experience", exact=True).click()
                    expect(page.get_by_label("My assessment")).to_have_value("works")
                    rule = page.locator('form[action*="/compatibility-rule?"]')
                    rule.locator('input[name="enabled"]').check()
                    rule.get_by_role("button").click()
                    expect(
                        page.locator('form[action*="/compatibility-rule?"] input[name="enabled"]')
                    ).to_be_checked()
                    page.goto(ORIGIN + "/discover?profile=1&device=3&uncertainty=explore")
                    expect(
                        page.get_by_text("Streaming execution host:", exact=False)
                    ).to_be_visible()
                    page.goto(ORIGIN + "/devices?profile=1")
                    host_form = (
                        page.locator('form[action*="/devices?"]')
                        .filter(has=page.locator('input[name="id"][value="1"]'))
                        .first
                    )
                    host_form.get_by_label("Device name", exact=True).fill(
                        "Aurora renamed " + label
                    )
                    host_form.get_by_role("button", name="Save device", exact=True).click()
                    expect(
                        page.get_by_role("heading", name="Aurora renamed " + label, exact=True)
                    ).to_be_visible()
                    page.goto(ORIGIN + "/devices?profile=2")
                    create = page.locator("form").filter(
                        has=page.get_by_role("button", name="Create device", exact=True)
                    )
                    create.get_by_label("Device name", exact=True).fill("Browser unknown " + label)
                    create.get_by_role("button", name="Create device", exact=True).click()
                    expect(
                        page.get_by_role("heading", name="Browser unknown " + label, exact=True)
                    ).to_be_visible()
                    page.keyboard.press("Tab")
                    assert page.locator(":focus").count() == 1
                    report["checks"].append(
                        f"{'normal' if normal else 'demo'} {label}: filters, saved search, "
                        "status, manual estimates, HTMX notes, personal experience, "
                        "compatibility opt-in, "
                        "streaming host, device rename/create, keyboard, overflow, "
                        "random population"
                    )
                # Ordinary navigation/forms remain functional with JavaScript disabled.
                fallback = browser.new_context(java_script_enabled=False)
                fallback.route(
                    "**/*",
                    lambda route, blocked=blocked: (
                        route.continue_()
                        if route.request.url.startswith(ORIGIN + "/")
                        else (blocked.append("blocked"), route.abort())
                    ),
                )
                plain = fallback.new_page()
                plain.goto(ORIGIN + "/login")
                plain.get_by_label("Username", exact=True).fill("explorer")
                plain.get_by_label("Password", exact=True).fill(password)
                plain.get_by_role("button", name="Sign in", exact=True).click()
                plain.goto(ORIGIN + "/backlog?profile=1")
                plain.get_by_label("Search", exact=True).fill("Signal")
                plain.get_by_role("button", name="Apply filters", exact=True).click()
                expect(plain.get_by_text("1 matching applications", exact=False)).to_be_visible()
                fallback.close()
            assert not blocked and not errors
            report["external_requests"] += len(blocked)
            report["browser_errors"] += len(errors)
            context.close()
        browser.close()
    (
        output
        / ("phase4-browser.json" if os.environ.get("SC_PHASE4_EVIDENCE_DIR") else "browser.json")
    ).write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "screenshots": len(report["screenshots"]),
                "checks": len(report["checks"]),
                "external_requests": 0,
                "browser_errors": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
