"""Render corrected scope labels with synthetic data only; no live qualification calls."""

import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from steamcompass.database import Database
from steamcompass.design_demo import seed
from tools.check_browser import ORIGIN, PROJECT, server
from tools.phase2b_support import metadata


def main():
    output = PROJECT / "docs/phase-2b-qualification"
    report = {"screenshots": [], "external_requests": 0, "scope_checks": []}
    blocked = []
    errors = []
    with TemporaryDirectory(prefix="sc-scope-browser-") as temp, sync_playwright() as pw:
        db = Database(Path(temp) / "synthetic.sqlite3")
        secret = secrets.token_urlsafe(32) + " synthetic"
        seed(db, secret)
        metadata(db)
        browser = pw.chromium.launch()
        context = browser.new_context(reduced_motion="reduce")

        def route(r):
            if r.request.url.startswith(ORIGIN + "/"):
                r.continue_()
            else:
                blocked.append("blocked")
                r.abort()

        context.route("**/*", route)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append("browser error"))
        with server(db.path, normal=True):
            page.goto(ORIGIN + "/login")
            page.get_by_label("Username", exact=True).fill("explorer")
            page.get_by_label("Password", exact=True).fill(secret)
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.wait_for_url(ORIGIN + "/")
            for state in ("steam-only", "incompatible"):
                if state == "incompatible":
                    with db.transaction(write=True) as c:
                        c.execute(
                            "UPDATE game_enrichment SET review_scope='purchase_type=1' "
                            "WHERE appid=3000001"
                        )
                for width, height, label in (
                    (1440, 900, "desktop"),
                    (1280, 800, "handheld"),
                    (390, 844, "mobile"),
                ):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto(ORIGIN + "/library/3000001?profile=1")
                    scope = page.locator("p.muted").filter(has_text="Review scope:")
                    text = scope.inner_text()
                    assert (
                        ("Steam purchases only" in text)
                        if state == "steam-only"
                        else ("unqualified scope" in text)
                    )
                    assert "all purchases" not in text.lower()
                    scope.scroll_into_view_if_needed()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    name = f"scope-{state}-{label}.png"
                    page.screenshot(path=str(output / name), animations="disabled")
                    report["screenshots"].append(name)
                    report["scope_checks"].append(state + " " + label)
        browser.close()
    assert not blocked and not errors
    report["browser_errors"] = len(errors)
    (output / "browser.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
