"""PB-2. Guarded owner journey with no listener, live policy, service or provider.

Run PYTHONPATH=tests/network_guard:src:. python -m tools.check_pb_owner
with the development environment and an installed Playwright Chromium or Brave.
"""

import base64
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx2 as httpx
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from steamcompass import owner_https, owner_steam, web
from steamcompass.auth import Auth
from steamcompass.backlog import personal
from steamcompass.config import Settings
from steamcompass.database import Database
from steamcompass.demo_steam import respond
from tests.engine_support import Clock
from tests.test_owner_steam import KEY, SID
from tests.test_phase5_security import FORWARD, ORIGIN


def journey(page, db, settings, clock, calls):
    password = secrets.token_urlsafe(32)
    page.set_default_timeout(6000)
    page.goto(ORIGIN + "/setup")
    page.locator("#token").fill(Auth(db, clock=clock).issue_bootstrap())
    page.locator("#username").fill("explorer")
    page.locator("#password").fill(password)
    page.get_by_role("button", name="Create administrator").click()
    page.wait_for_url(ORIGIN + "/login")
    page.locator("#username").fill("explorer")
    page.locator("#password").fill(password)
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url(ORIGIN + "/onboarding")
    page.locator("input[name=privacy]").check()
    page.get_by_text("Optional: create a consenting Steam profile").click()
    page.locator("#steamid").fill(SID)
    page.locator("input[name=owner]").check()
    page.get_by_role("button", name="Finish local setup").click()
    page.wait_for_url(ORIGIN + "/")
    cookies = {x["name"] for x in page.context.cookies() if x["secure"] and x["httpOnly"]}
    assert {"__Host-sc_session", "__Host-sc_csrf"} <= cookies

    page.wait_for_load_state("networkidle")
    page.goto(ORIGIN + "/settings?profile=1")
    page.get_by_text("Steam sync & history").click()
    page.wait_for_url(ORIGIN + "/steam?profile=1")
    expect(page.locator("main")).to_contain_text("Manual requests only")
    page.get_by_text("Manage Steam key").click()
    page.wait_for_url(ORIGIN + "/credentials?profile=1")

    def save(button):
        with page.expect_response(
            lambda r: r.request.method == "POST" and r.url.endswith("/credentials?profile=1")
        ) as result:
            page.get_by_role("button", name=button).click()
        assert result.value.status == 200
        page.wait_for_load_state("networkidle")

    save("Initialize keyring")
    page.locator("input[name=secret]").fill(KEY)
    save("Replace credential")
    steam = page.get_by_role("heading", name="STEAM · api-key").locator("..")
    expect(steam).to_contain_text("Configured")
    assert KEY not in page.content()
    page.get_by_role("link", name="Steam sync →").click()
    page.wait_for_url(ORIGIN + "/steam?profile=1")
    assert SID not in page.content() and not calls
    owned, recent = page.locator("#owned"), page.locator("#recent")

    def layout():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.get_by_role("button", name="Save schedule")).to_have_count(0)

    def connect(area):
        area.locator("input[name=identity]").fill(SID)
        area.locator("input[name=registered]").check()
        area.locator("input[name=owner]").check()
        area.get_by_role("button", name="Connect & sync").press("Enter")
        expect(area).to_contain_text("Queued")

    def tick(count):
        clock.advance(5)
        flow = owner_steam.owner_worker(Database(db.path), settings)
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(flow.tick).result(timeout=15) == count
        page.wait_for_load_state("networkidle")
        page.reload()
        layout()

    layout()
    connect(owned)
    tick(1)
    expect(owned).to_contain_text("Complete")
    page.set_viewport_size({"width": 1280, "height": 800})
    connect(recent)
    tick(1)
    expect(recent).to_contain_text("Complete")
    page.wait_for_load_state("networkidle")
    page.goto(ORIGIN + "/library/4200001?profile=1")
    expect(page.locator("main")).to_contain_text("Glass Harbor")
    note = "Resume after the lighthouse"
    page.locator("#note").fill(note)
    page.get_by_role("button", name="Save notes").click()
    expect(page.locator("#notes input[name=revision]")).to_have_value("1")
    page.wait_for_load_state("networkidle")
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(ORIGIN + "/steam?profile=1")
    owned.get_by_role("button", name="Refresh owned games").click()
    expect(owned).to_contain_text("Queued")
    tick(1)
    expect(owned).to_contain_text("Temporary failure")
    with db.transaction() as c:
        edit = personal(c, 1, 4200001)
        assert edit["revision"] == 1 and edit["note"] == note
        assert tuple(
            c.execute(
                "SELECT total_minutes,recent_minutes FROM library WHERE appid=4200001"
            ).fetchone()
        ) == (87, 35)
    tick(0)
    owned.get_by_role("button", name="Refresh owned games").click()
    expect(owned).to_contain_text("Queued")
    tick(1)
    expect(owned).to_contain_text("Complete")
    recent.get_by_role("button", name="Revoke permission").click()
    expect(recent).to_contain_text("CONSENT REVOKED")
    expect(owned).to_contain_text("ACTIVE")
    owned.get_by_role("button", name="Refresh owned games").click()
    expect(owned).to_contain_text("Queued")
    page.get_by_text("Manage Steam key").click()
    save("Revoke encrypted credential")
    expect(steam).to_contain_text("Not configured")
    page.goto(ORIGIN + "/steam?profile=1")
    tick(0)
    expect(owned).not_to_contain_text("Queued")
    page.wait_for_load_state("networkidle")
    page.goto(ORIGIN + "/library/4200001?profile=1")
    expect(page.locator("#note")).to_have_value(note)
    assert calls == ["owned", "recent", "owned", "owned"]
    with db.transaction() as c:
        assert personal(c, 1, 4200001) == edit
        assert c.execute("SELECT count(*) FROM library").fetchone()[0] == 2
        assert (
            c.execute(
                "SELECT count(*) FROM sync_jobs WHERE state='cancelled' AND attempts=0"
            ).fetchone()[0]
            == 1
        )
        assert not c.execute("SELECT 1 FROM provider_activations WHERE enabled=1").fetchone()
        assert not c.execute("SELECT 1 FROM sync_schedules").fetchone()
        assert not c.execute(
            "SELECT 1 FROM provider_credentials WHERE ciphertext IS NOT NULL"
        ).fetchone()
        assert tuple(
            c.execute(
                "SELECT total_minutes,recent_minutes FROM library WHERE appid=4200001"
            ).fetchone()
        ) == (117, 35)
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not c.execute("PRAGMA foreign_key_check").fetchone()


def main():
    clock, calls, errors = Clock(), [], []
    policy = owner_https.OwnerPolicy("synthetic-browser", clock() + 86400)
    assert owner_https.reviewed_policy() is None

    async def resolve():
        return "192.0.2.1"

    class Offline:
        def __init__(self, **kwargs):
            assert kwargs["verify"] and not kwargs["trust_env"] and not kwargs["retries"]

        async def handle_async_request(self, request):
            assert request.url.host == "192.0.2.1" and request.headers["x-webapi-key"] == KEY
            assert KEY not in str(request.url)
            item = respond(request)
            calls.append("owned" if "GetOwnedGames" in request.url.path else "recent")
            if len(calls) == 3:
                return httpx.Response(503)
            if len(calls) == 4:
                data = item.json()
                data["response"]["games"][0]["playtime_forever"] = 117
                item = httpx.Response(200, json=data)
            return httpx.Response(200, headers=item.headers, stream=httpx.ByteStream(item.content))

        async def aclose(self):
            pass

    with (
        TemporaryDirectory(prefix="sc-pb2-") as tmp,
        patch.object(owner_https, "_address", resolve),
        patch.object(httpx, "AsyncHTTPTransport", Offline),
        patch.object(owner_https, "reviewed_policy", lambda: policy),
        patch.object(web, "Auth", lambda db: Auth(db, clock=clock)),
        patch.object(owner_steam, "Auth", lambda db: Auth(db, clock=clock)),
        sync_playwright() as pw,
    ):
        db = Database(Path(tmp) / "owner.sqlite3")
        db.initialize()
        keys = Path(tmp) / "keys"
        keys.mkdir(mode=0o700)
        settings = Settings(
            database_path=db.path,
            credential_directory=keys,
            runtime_mode="production",
            canonical_origin=ORIGIN,
            trusted_proxy="127.0.0.1",
            steam_enabled=True,
            storage_countries="Example",
        )
        brave = "/opt/brave-origin-bin/brave"
        browser = pw.chromium.launch(
            executable_path=brave if Path(brave).is_file() else None,
            env={"HOME": tmp, "PATH": os.defpath},
            args=["--host-resolver-rules=MAP * ~NOTFOUND", "--disable-background-networking"],
        )
        with TestClient(
            web.create_app(settings), client=("127.0.0.1", 1), follow_redirects=False
        ) as client:

            def bridge(event):
                try:
                    dispatch(event)
                except Exception:
                    errors.append("bridge failed")
                    raise

            def dispatch(event):
                request = event["request"]
                rid = event["requestId"]
                if not request["url"].startswith(ORIGIN + "/"):
                    errors.append("unexpected request")
                    cdp.send(
                        "Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"}
                    )
                    return
                client.cookies.clear()
                headers = {
                    k.lower(): v for k, v in request["headers"].items() if not k.startswith(":")
                }
                # CDP pauses before the browser adds Sec-Fetch-*. Model only
                # this test page's same-origin top-level form navigation.
                if request["method"] == "POST" and headers.get("origin") == "null":
                    assert event["resourceType"] == "Document" and page.url.startswith(ORIGIN + "/")
                    headers.update(
                        {
                            "sec-fetch-site": "same-origin",
                            "sec-fetch-mode": "navigate",
                            "sec-fetch-dest": "document",
                        }
                    )
                response = client.request(
                    request["method"],
                    request["url"].replace("https:", "http:", 1),
                    headers=headers | FORWARD,
                    content=request.get("postData", "").encode(),
                )
                if response.status_code >= 400:
                    errors.append((request["method"], response.status_code))
                cdp.send(
                    "Fetch.fulfillRequest",
                    {
                        "requestId": rid,
                        "responseCode": response.status_code,
                        "responseHeaders": [
                            {"name": k, "value": v} for k, v in response.headers.multi_items()
                        ],
                        "body": base64.b64encode(response.content).decode(),
                    },
                )

            context = browser.new_context(
                viewport={"width": 1440, "height": 900},
                service_workers="block",
                offline=True,
                reduced_motion="reduce",
            )
            page = context.new_page()
            cdp = context.new_cdp_session(page)
            cdp.on("Fetch.requestPaused", bridge)
            cdp.send("Fetch.enable")
            page.on("pageerror", lambda _: errors.append("browser error"))
            journey(page, db, settings, clock, calls)
            page.wait_for_load_state("networkidle")
            cdp.detach()
            assert not errors, errors
            print(f"PB-2 owner journey passed, Chromium {browser.version}, three layouts, offline.")
        browser.close()
    assert owner_https.reviewed_policy() is None


if __name__ == "__main__":
    main()
