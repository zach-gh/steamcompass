"""Focused actual Chromium checks: synthetic v3, no-JS navigation, opaque sandbox."""

import json
import os
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from steamcompass.community import cache_path
from steamcompass.database import Database
from steamcompass.demo_facts import seed_facts
from steamcompass.demo_personal import seed_personal
from steamcompass.design_demo import seed
from steamcompass.proton_outcomes import Answer, SyntheticObservation, build_synthetic
from tools.check_browser import ORIGIN, PROJECT, server


def main():
    output = PROJECT / os.environ.get("SC_PHASE4_EVIDENCE_DIR", "docs/phase-4-semantic-evidence")
    output.mkdir(exist_ok=True)
    report = {"checks": [], "screenshots": [], "external_requests": 0, "browser_errors": 0}
    with TemporaryDirectory(prefix="sc-semantic-browser-") as temp, sync_playwright() as pw:
        db = Database(Path(temp) / "synthetic.sqlite3")
        password = secrets.token_urlsafe(32) + " synthetic"
        seed(db, password)
        seed_facts(db)
        seed_personal(db, password)
        with db.transaction(write=True) as c:
            c.execute("DELETE FROM device_experience")
        build_synthetic(
            [
                SyntheticObservation(
                    3000000,
                    int(time.time()) - 100 + i,
                    install=Answer.YES,
                    menu=Answer.YES,
                    start=Answer.YES,
                    configured=Answer.YES,
                    untinkered=Answer.UNKNOWN,
                )
                for i in range(3)
            ],
            cache_path(db.path),
        )
        browser = pw.chromium.launch()
        for normal in (True, False):
            for js in (True, False):
                context = browser.new_context(java_script_enabled=js, reduced_motion="reduce")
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
                metadata_file = Path(temp) / "metadata.jsonl"
                metadata_file.unlink(missing_ok=True)
                os.environ["SC_BROWSER_METADATA_EVIDENCE"] = str(metadata_file)
                with server(db.path, normal=normal):
                    page.goto(ORIGIN + "/login")
                    page.get_by_label("Username", exact=True).fill("explorer")
                    page.get_by_label("Password", exact=True).fill(password)
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and "/login" in r.url
                    ) as login:
                        page.get_by_role("button", name="Sign in").click()
                    assert login.value.status == (200 if js else 303)
                    page.wait_for_url(ORIGIN + "/")
                    page.goto(ORIGIN + "/library/3000000?profile=1&device=1")
                    answers = page.get_by_text("Report answers and qualification counts")
                    expect(answers).to_be_visible()
                    answers.press("Enter")
                    expect(page.get_by_text("configured: favorable", exact=False)).to_be_visible()
                    expect(
                        page.get_by_text("untinkered: insufficient", exact=False)
                    ).to_be_visible()
                    if normal and js:
                        for width, height, label in ((1440, 900, "desktop"), (390, 844, "mobile")):
                            page.set_viewport_size({"width": width, "height": height})
                            page.get_by_text(
                                "configured: favorable", exact=False
                            ).scroll_into_view_if_needed()
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                            filename = f"v3-questions-{label}.png"
                            page.screenshot(path=str(output / filename), animations="disabled")
                            report["screenshots"].append(filename)
                    page.get_by_label("Notes for this profile").fill(
                        "Authored semantic browser note"
                    )
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and "/notes?" in r.url
                    ) as saved:
                        page.get_by_role("button", name="Save notes", exact=True).click()
                    assert saved.value.status == (200 if js else 303)
                    page.wait_for_load_state("networkidle")
                    expect(page.get_by_label("Notes for this profile")).to_have_value(
                        "Authored semantic browser note"
                    )
                    csrf = page.locator('form[action*="/notes?"] input[name="csrf"]').input_value()
                    # An opaque sandbox with a valid copied CSRF is still rejected at
                    # the perimeter. The copied token never enters an artifact.
                    form = (
                        f'<form method="post" action="{ORIGIN}/library/3000000/notes?profile=1">'
                        f'<input name="csrf" value="{csrf}"><input name="revision" value="0">'
                        "<button>Sandbox submit</button></form>"
                    )
                    page.locator("body").evaluate(
                        "(body, form) => { const f=document.createElement('iframe'); "
                        "f.sandbox='allow-forms'; f.srcdoc=form; body.append(f); }",
                        form,
                    )
                    with page.expect_response(
                        lambda r: r.request.method == "POST" and "/notes?" in r.url
                    ) as rejected:
                        page.frame_locator("iframe").get_by_role(
                            "button", name="Sandbox submit"
                        ).click()
                    assert rejected.value.status == 403
                    report["checks"].append(
                        {
                            "normal": normal,
                            "javascript": js,
                            "login": login.value.status,
                            "notes": saved.value.status,
                            "opaque_sandbox": 403,
                        }
                    )
                os.environ.pop("SC_BROWSER_METADATA_EVIDENCE", None)
                observed = [json.loads(line) for line in metadata_file.read_text().splitlines()]
                posts = [r for r in observed if r["path"].endswith("/notes")]
                assert posts[-1]["status"] == 403
                report.setdefault("sandbox_metadata", []).append(posts[-1]["metadata"])
                if not js:
                    assert posts[-2]["metadata"] == {
                        "origin": ["null"],
                        "sec-fetch-site": ["same-origin"],
                        "sec-fetch-mode": ["navigate"],
                        "sec-fetch-dest": ["document"],
                    }, posts[-2]["metadata"]
                    report.setdefault("no_js_metadata", []).append(posts[-2]["metadata"])
                assert not blocked and not errors
                context.close()
        browser.close()
    (output / "browser.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
