"Protected local browser foundation; no provider dispatch or automatic migration."

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from steamcompass.activation import ActivationRefused
from steamcompass.alerts import Alerts
from steamcompass.auth import (
    Auth,
    AuthBusy,
    AuthError,
    CSRFRejected,
    PasswordPolicy,
    ReauthenticationRequired,
    Session,
    SessionRequired,
    digest,
)
from steamcompass.backlog import STATUSES, Backlog, personal
from steamcompass.backlog import Query as BacklogQuery
from steamcompass.browser_security import protect
from steamcompass.compatibility_alerts import CompatibilityAlerts
from steamcompass.config import ConfigError, Settings, database_path
from steamcompass.credentials import CredentialError, ProtectedVault, Vault
from steamcompass.dashboard import create_local_profile, overview_data
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.demo_steam import respond
from steamcompass.devices import (
    ASSESSMENTS,
    ENUMS,
    NUMBERS,
    STRINGS,
    Devices,
    execution,
    experience,
    get_device,
    stamp,
)
from steamcompass.file_import import FileImports
from steamcompass.jobs import GuardDenied
from steamcompass.library import (
    Browse,
    GameMissing,
    browse_data,
    context,
    detail_snapshot,
    save_note,
)
from steamcompass.library_import import LibraryImport
from steamcompass.notification_settings import NotificationSettings
from steamcompass.ntfy import Destination
from steamcompass.operations import Operations
from steamcompass.owner_steam import OwnerWorkflow
from steamcompass.price_jobs import PriceJobs
from steamcompass.price_store import detail as price_detail
from steamcompass.qualification_reader import QualificationReader, ReaderRefused
from steamcompass.recommendations import Query as DiscoverQuery
from steamcompass.recommendations import Recommendations
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Actor, Store
from steamcompass.steam_workflow import LIBRARY, SteamWorkflow
from steamcompass.stewardship import CONSENT_SCOPES, NOTICE_VERSION, Stewardship
from steamcompass.wishlist import Query, Wishlist, app_id, parse_import, target

ROOT = Path(__file__).parent
COOKIE = "sc_session"  # Explicit production mode selects __Host- names below.
CSRF = "sc_csrf"


def create_app(
    settings: Settings | None = None,
    *,
    _concept: bool = False,
    _qualification: QualificationReader | None = None,
) -> FastAPI:
    settings = settings or Settings()
    production = settings.runtime_mode == "production"
    if _qualification is not None:
        if (
            production
            or _concept
            or type(_qualification) is not QualificationReader
            or settings.steam_enabled
            or any(
                x is not None
                for x in (
                    settings.credential_directory,
                    settings.steam_key_file,
                    settings.itad_key_file,
                    settings.ntfy_token_file,
                    settings.backup_directory,
                )
            )
        ):
            raise ReaderRefused()
        _qualification.check(database_path(settings))
    if production:
        if _concept:
            raise ConfigError("synthetic demo cannot run in production mode")
        from steamcompass.credentials import directory

        try:
            assert settings.credential_directory is not None
            with (
                directory(settings.credential_directory),
                directory(database_path(settings).parent),
            ):
                pass
        except CredentialError:
            raise ConfigError("production protected storage unavailable") from None

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        from steamcompass.maintenance import service_lock

        # No schema creation/migration. Every serving process participates in the
        # offline replacement boundary, including an initially empty development app.
        database_path(settings).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with service_lock(database_path(settings)):
            try:
                yield
            finally:
                files.close()

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)
    database = Database(database_path(settings))
    auth = Auth(database)
    store = Store(database, _qualification=_qualification)
    stewardship = Stewardship(store, auth)
    templates = Jinja2Templates(directory=ROOT / "templates")

    def utc_date(value: Any) -> str:
        if value is None:
            return "Unknown"
        try:
            return datetime.fromtimestamp(float(value), UTC).strftime("%d %b %Y · %H:%M UTC")
        except (ValueError, TypeError, OverflowError):
            return "Unknown"

    templates.env.filters["utc_date"] = utc_date
    app.state.auth = auth
    app.state.concept = _concept
    # Names prevent accidental demo/normal collisions, not malicious same-host services.
    cookie = f"sc_demo_{settings.port}_session" if _concept else COOKIE
    csrf_cookie = f"sc_demo_{settings.port}_csrf" if _concept else CSRF
    if production:
        cookie, csrf_cookie = "__Host-sc_session", "__Host-sc_csrf"
    app.state.session_cookie = cookie
    app.state.csrf_cookie = csrf_cookie
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.middleware("http")
    async def security(request: Request, call_next: Any) -> Response:
        async def available(current: Request) -> Response:
            try:
                with database.transaction() as c:
                    held = c.execute("SELECT maintenance FROM operation_state").fetchone()[0]
                if held and current.url.path != "/health":
                    return PlainTextResponse(
                        "Maintenance review required; local operator action", 503
                    )
            except DatabaseError:
                pass  # Routes retain their initialization/status responses.
            return cast(Response, await call_next(current))

        if _qualification is not None:
            try:
                with _qualification.request():
                    import re

                    if request.method != "GET" or not re.fullmatch(
                        r"/(?:health|library(?:/[0-9]+)?|games/[0-9]+|discover|static/[a-zA-Z0-9_./-]+)",
                        request.url.path,
                    ):
                        return PlainTextResponse("Finite read route refused", 403)
                    return await protect(request, available, port=settings.port, settings=settings)
            except ReaderRefused:
                return PlainTextResponse(
                    "Finite licensed reader unavailable; no cache selected", 503
                )
        return await protect(request, available, port=settings.port, settings=settings)

    @app.exception_handler(DatabaseError)
    async def database_error(request: Request, exc: DatabaseError) -> Response:
        return PlainTextResponse(
            "Database " + exc.state.value + "; trusted host action required", 503
        )

    def problem(request: Request, title: str, detail: str, status: int) -> Response:
        response = templates.TemplateResponse(
            request,
            "problem.html",
            {"title": title, "detail": detail, "concept": _concept},
            status_code=status,
        )
        if request.headers.get("hx-request") == "true":
            response.headers.update({"HX-Retarget": "body", "HX-Reswap": "innerHTML"})
        return response

    @app.exception_handler(AuthError)
    async def capacity_error(request: Request, exc: AuthError) -> Response:
        return problem(
            request,
            "Please try again shortly",
            "Authentication capacity or temporary attempt limits are in effect.",
            429,
        )

    @app.exception_handler(SessionRequired)
    async def expired(request: Request, exc: SessionRequired) -> Response:
        reason = exc.reason if exc.reason in ("revoked", "missing", "expired") else "expired"
        response = RedirectResponse("/login?state=" + reason, 303)
        response.delete_cookie(cookie, secure=production, httponly=True, samesite="lax")
        response.delete_cookie(csrf_cookie, secure=production, httponly=True, samesite="lax")
        return response

    @app.exception_handler(ReauthenticationRequired)
    async def recent_required(request: Request, exc: ReauthenticationRequired) -> Response:
        return RedirectResponse("/reauth", 303)

    @app.exception_handler(CSRFRejected)
    async def csrf_denied(request: Request, exc: CSRFRejected) -> Response:
        return problem(
            request,
            "Request could not be verified",
            "Reload the page and submit again. No action was replayed.",
            403,
        )

    @app.exception_handler(AccessDenied)
    async def denied(request: Request, exc: AccessDenied) -> Response:
        return problem(
            request, "Access denied", "Your account does not have access to this resource.", 403
        )

    @app.exception_handler(ValidationError)
    async def invalid_library(request: Request, exc: ValidationError) -> Response:
        path = request.url.path
        message = "Choose valid filters and a page size from 1 to 100."
        if path == "/library/import":
            message = (
                "Preview again from Library. Use version 1 CSV or JSON with unique AppIDs, "
                "up to 100 games and 15,000 encoded bytes. Confirm the unchanged preview "
                "within ten minutes."
            )
        elif path == "/privacy/export":
            message = (
                "Check your profile and format. If a plain download is too large, choose "
                "compressed JSON. For long histories, reopen Privacy and download separate parts. "
                "If history changed, restart the set. If limits persist, contact your operator. "
                "No partial download was sent."
            )
        elif path.startswith("/wishlist"):
            message = (
                "Review the AppID, import schema or USD target (at most two decimal places). "
                "Set a target before enabling its rule. Reload if the record changed."
            )
        elif path == "/notifications":
            message = (
                "Use an invented HTTPS .example destination, approved connect addresses "
                "and confirmed restricted-topic scope. Reload if its revision changed."
            )
        elif path == "/backlog-bulk":
            message = (
                "Select games on this page and choose a status. If a record changed, "
                "reload the backlog and select again. No changes were saved."
            )
        elif path.startswith("/backlog/"):
            message = (
                "Review your status, tags and duration estimates. Use up to 20 tags, "
                "each at most 32 characters. Reload if your preferences changed."
            )
        elif path == "/discover":
            message = (
                "Choose a valid device and filters. Use 1 to 1,440 minutes per session "
                "and narrow the search to at most 20,000 applications."
            )
        elif path.startswith("/devices") or path.endswith("/experience"):
            message = "Review the device and its settings. Reload if the device changed."
        elif path == "/saved-searches":
            message = "Check the search name and filters. Each profile can save up to 50 searches."
        elif path == "/operations":
            message = "Choose a maintenance interval between 1 and 168 hours."
        return problem(request, "Check the submitted values", message, 400)

    @app.exception_handler(GameMissing)
    async def missing_game(request: Request, exc: GameMissing) -> Response:
        return problem(
            request,
            "Game unavailable",
            "No game is available in this profile at this address.",
            404,
        )

    @app.exception_handler(CredentialError)
    async def credential_failure(request: Request, exc: CredentialError) -> Response:
        return problem(
            request,
            "Protected credential operation unavailable",
            "Check protected storage, recent authentication and synthetic-only restrictions.",
            400,
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def session(request: Request) -> Session:
        return auth.resolve(request.cookies.get(cookie, ""))

    def page(
        request: Request,
        view: str,
        *,
        s: Session | None = None,
        error: str = "",
        status: int = 200,
        **data: Any,
    ) -> Response:
        csrf = request.cookies.get(csrf_cookie, "")
        issue = False
        try:
            auth.check_csrf(csrf, csrf, s)
        except AccessDenied:
            if s:
                raise
            csrf = auth.csrf()
            issue = True
        response = templates.TemplateResponse(
            request,
            view + ".html",
            {
                "csrf": csrf,
                "s": s,
                "error": error,
                "concept": _concept,
                "production": production,
                "storage_countries": settings.storage_countries,
                "backup_copies": settings.backup_copies,
                "owner_build": steam.available("owned") if production else False,
                "licensed_notice": _qualification.notice() if _qualification else None,
                **data,
            },
            status_code=status,
        )
        if issue:
            response.set_cookie(
                csrf_cookie,
                csrf,
                httponly=True,
                secure=production,
                samesite="lax",
                path="/",
                max_age=1800,
            )
        return response

    async def form(
        request: Request, *, private: bool = False
    ) -> tuple[dict[str, str], Session | None]:
        # A full backlog page can submit 100 selections plus CSRF and status.
        max_fields = 102 if request.url.path == "/backlog-bulk" else 20
        parsed = await request.form(max_fields=max_fields, max_files=0, max_part_size=16384)
        if len(parsed.multi_items()) != len(parsed) or any(
            not isinstance(v, str) for v in parsed.values()
        ):
            raise CSRFRejected()
        data = {k: str(v) for k, v in parsed.items()}
        if private and (
            not request.cookies.get(csrf_cookie)
            or not secrets.compare_digest(
                digest(request.cookies.get(csrf_cookie, "")), digest(data.get("csrf", ""))
            )
        ):
            raise CSRFRejected()
        s = await run_in_threadpool(session, request) if private else None
        await run_in_threadpool(
            auth.check_csrf, request.cookies.get(csrf_cookie, ""), data.get("csrf", ""), s
        )
        return data, s

    def source(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    @app.get("/setup")
    def setup(request: Request) -> Response:
        if auth.initialized():
            return RedirectResponse("/login", 303)
        return page(request, "auth", mode="setup")

    def already_signed_in(request: Request) -> bool:
        if request.cookies.get(cookie):
            try:
                session(request)
                return True
            except AccessDenied:
                pass
        return False

    @app.get("/login")
    def login_page(request: Request) -> Response:
        if already_signed_in(request):
            return RedirectResponse("/", 303)
        if not auth.initialized():
            return RedirectResponse("/setup", 303)
        state = request.query_params.get("state", "")
        messages = {
            "missing": "Sign in to access your local installation.",
            "expired": "Your session has expired. Sign in again.",
            "revoked": "Your session was revoked. Sign in again.",
            "changed": "Your account changed. Sign in again.",
        }
        return page(request, "auth", mode="login", notice=messages.get(state, ""))

    @app.get("/activate")
    def activation_page(request: Request) -> Response:
        if already_signed_in(request):
            return RedirectResponse("/", 303)
        if not auth.initialized():
            raise AccessDenied()
        return page(request, "auth", mode="activate")

    @app.post("/setup")
    @app.post("/login")
    @app.post("/activate")
    async def authentication(request: Request) -> Response:
        data, _ = await form(request)
        mode = request.url.path[1:]
        try:
            if mode == "setup":
                await run_in_threadpool(
                    auth.bootstrap,
                    data.get("token", ""),
                    data.get("username", ""),
                    data.get("password", ""),
                    source(request),
                )
                return RedirectResponse("/login", 303)
            if mode == "activate":
                await run_in_threadpool(
                    auth.activate, data.get("token", ""), data.get("password", ""), source(request)
                )
                return RedirectResponse("/login", 303)
            token, csrf = await run_in_threadpool(
                auth.login,
                data.get("username", ""),
                data.get("password", ""),
                source(request),
                request.cookies.get(cookie, ""),
            )
            response = RedirectResponse("/", 303)
            response.set_cookie(
                cookie,
                token,
                httponly=True,
                secure=production,
                samesite="lax",
                path="/",
                max_age=604800,
            )
            response.set_cookie(
                csrf_cookie,
                csrf,
                httponly=True,
                secure=production,
                samesite="lax",
                path="/",
                max_age=604800,
            )
            return response
        except AuthBusy:
            raise
        except (AuthError, PasswordPolicy) as exc:
            message = (
                str(exc)
                if mode != "login"
                else "Unable to sign in. Check your details or try again later."
            )
            return await run_in_threadpool(
                page, request, "auth", mode=mode, error=message, status=400
            )

    @app.post("/logout")
    async def logout(request: Request) -> Response:
        await form(request, private=True)
        await run_in_threadpool(auth.logout, request.cookies.get(cookie, ""))
        response = RedirectResponse("/login", 303)
        response.delete_cookie(cookie, secure=production, httponly=True, samesite="lax")
        response.delete_cookie(csrf_cookie, secure=production, httponly=True, samesite="lax")
        return response

    def overview(request: Request) -> Response:
        session(request)
        data = overview_data(
            store, auth, request.cookies.get(cookie, ""), request.query_params.get("profile")
        )
        if not data.pop("onboarding") and data["s"].role == "admin":
            return RedirectResponse("/onboarding", 303)
        return page(request, "overview", **data)

    @app.get("/")
    def index(request: Request) -> Response:
        # Preserve absent-instance health-only root behavior; no implicit creation/migration.
        state = database.status()
        if state == DatabaseState.ABSENT:
            return PlainTextResponse("Database absent; trusted host initialization required", 404)
        if state != DatabaseState.INITIALIZED:
            raise DatabaseError(state)
        if not auth.initialized():
            return RedirectResponse("/setup", 303)
        if not request.cookies.get(cookie):
            return RedirectResponse("/login", 303)
        return overview(request)

    @app.get("/onboarding")
    def onboarding(request: Request) -> Response:
        s = session(request)
        if s.role != "admin":
            raise AccessDenied()
        return page(request, "onboarding", s=s)

    @app.post("/onboarding")
    async def finish_onboarding(request: Request) -> Response:
        data, _ = await form(request, private=True)
        if data.get("privacy") != "yes":
            raise AccessDenied()

        def finish() -> None:
            with database.transaction(write=True) as c:
                s = auth._session(c, request.cookies.get(cookie, ""), recent=True, admin=True)
                if c.execute("SELECT onboarding FROM auth_state").fetchone()[0]:
                    raise AccessDenied()
                sid = data.get("steamid", "")
                if sid:
                    pid = create_local_profile(c, sid, data.get("owner") == "yes", auth.clock())
                    if data.get("assign") == "yes":
                        c.execute("INSERT INTO profile_assignments VALUES(?,?)", (s.user_id, pid))
                c.execute("UPDATE auth_state SET onboarding=1")

        try:
            await run_in_threadpool(finish)
        except ValueError:
            raise AccessDenied() from None
        return RedirectResponse(
            "/login" if data.get("steamid") and data.get("assign") == "yes" else "/", 303
        )

    def browse_query(request: Request) -> Browse:
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise ValidationError("duplicate library parameters")
        return Browse.parse(request.query_params)

    @app.get("/library")
    def library_page(request: Request) -> Response:
        session(request)
        data = browse_data(
            store,
            auth,
            request.cookies.get(cookie, ""),
            request.query_params.get("profile"),
            browse_query(request),
        )
        return page(request, "library", **data)

    imports = LibraryImport(store, auth)
    files = FileImports(imports)

    @app.post("/library/import/file")
    async def import_file(request: Request) -> Response:
        if _concept or len(request.query_params.multi_items()) != 1:
            raise AccessDenied()
        pid = wish_profile(request)
        values, _ = await form(request, private=True)
        try:
            reply = await run_in_threadpool(
                files.handle, request.cookies.get(cookie, ""), pid, values
            )
        except ValueError:
            return JSONResponse({"error": "invalid"}, 400)
        return JSONResponse(reply, 409 if "error" in reply else 200)

    @app.api_route("/library/import", methods=["GET", "POST"])
    async def library_import(request: Request) -> Response:
        if _concept or len(request.query_params.multi_items()) != 1:
            raise AccessDenied()
        pid = wish_profile(request)
        values = None
        if request.method == "POST":
            values, _ = await form(request, private=True)
        data = await run_in_threadpool(imports.review, request.cookies.get(cookie, ""), pid, values)
        return page(request, "library_import", **data)

    @app.get("/library/{appid}")
    def game_page(request: Request, appid: int) -> Response:
        session(request)
        if not 1 <= appid <= 2**32 - 1:
            raise GameMissing()
        with detail_snapshot(
            store,
            auth,
            request.cookies.get(cookie, ""),
            request.query_params.get("profile"),
            appid,
            browse_query(request),
        ) as (data, c):
            backlog.authorize(c, request.cookies.get(cookie, ""), data["pid"])
            data["personal"] = personal(c, data["pid"], appid)
            data["estimate"] = c.execute(
                "SELECT * FROM completion_estimates WHERE appid=?", (appid,)
            ).fetchone()
            data["estimate_stale"] = bool(
                data["estimate"] and auth.clock() - data["estimate"]["retrieved"] > 30 * 86400
            )
            data["statuses"] = STATUSES
            data["devices"] = [
                dict(r)
                for r in c.execute(
                    "SELECT id,name FROM devices WHERE profile_id=? ORDER BY id LIMIT 32",
                    (data["pid"],),
                )
            ]
            data.update(device=None, experience=None, assessments=ASSESSMENTS)
            did = request.query_params.get("device")
            if did:
                device = get_device(c, data["pid"], number(did))
                data.update(
                    device=device,
                    experience=experience(c, data["pid"], appid, device),
                    device_stamp=stamp(device, execution(c, data["pid"], device)),
                    compatibility_rule=c.execute(
                        "SELECT * FROM compatibility_rules WHERE profile_id=? "
                        "AND appid=? AND device_id=?",
                        (data["pid"], appid, device["id"]),
                    ).fetchone(),
                )
                from steamcompass.recommendations import assess, community_projection

                ev = community_projection(
                    c,
                    data["pid"],
                    execution(c, data["pid"], device),
                    data["evaluated_at"],
                    appids=[appid],
                    _qualification=_qualification,
                ).get(appid)
                data["selected_evidence"] = ev
                data["selected_suitability"] = assess(
                    dict(data["experience"]),
                    ev,
                    data["device_stamp"],
                    _licensed=bool(
                        _qualification
                        and not _qualification.manifest["source"]["identity"].startswith(
                            ("synthetic:", "authored:")
                        )
                    ),
                )[0]
        return page(request, "game", **data)

    @app.post("/library/{appid}/notes")
    async def game_notes(request: Request, appid: int) -> Response:
        data, _ = await form(request, private=True)
        browse_query(request)
        selected = request.query_params.get("profile", "")
        if not selected.isascii() or not selected.isdecimal() or len(selected) > 10:
            raise AccessDenied()
        if "revision" in data:
            await run_in_threadpool(
                backlog.edit,
                request.cookies.get(cookie, ""),
                int(selected),
                appid,
                number(data["revision"], zero=True),
                {"note": data.get("note", "")},
            )
        else:
            # Retained pre-Phase4 client contract; current forms always carry a revision.
            await run_in_threadpool(
                save_note,
                store,
                auth,
                request.cookies.get(cookie, ""),
                int(selected),
                appid,
                data.get("note", ""),
            )
        return RedirectResponse(game_location(request, appid, int(selected)), 303)

    compatibility_alerts = CompatibilityAlerts(store, auth)
    backlog = Backlog(store, auth)
    devices = Devices(store, auth)
    recommendations = Recommendations(store, auth)

    def personal_profile(request: Request) -> int:
        # Reject duplicate profile and filter identities before parsing any mutation.
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise ValidationError("duplicate personal query parameters")
        return wish_profile(request)

    def game_location(request: Request, aid: int, pid: int, did: int | None = None) -> str:
        raw_device = request.query_params.get("device")
        if did is None and raw_device:
            did = number(raw_device)
        return (
            f"/library/{aid}?"
            + browse_query(request).query(pid)
            + (f"&device={did}" if did is not None else "")
        )

    def number(raw: str, *, zero: bool = False) -> int:
        from steamcompass.records import integer

        if not raw.isascii() or not raw.isdecimal() or len(raw) > 19:
            raise ValidationError("invalid personal revision or identity")
        return integer(int(raw), minimum=0 if zero else 1)

    def personal_query(request: Request) -> BacklogQuery:
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise ValidationError("duplicate personal query parameters")
        return BacklogQuery.parse(request.query_params)

    @app.get("/backlog")
    def backlog_page(request: Request) -> Response:
        session(request)
        q = personal_query(request)
        sid = request.query_params.get("search")
        return page(
            request,
            "backlog",
            **backlog.browse(
                request.cookies.get(cookie, ""),
                request.query_params.get("profile"),
                q,
                number(sid) if sid else None,
            ),
        )

    @app.post("/backlog/{appid}")
    async def backlog_edit(request: Request, appid: int) -> Response:
        browse_query(request)
        values, _ = await form(request, private=True)
        pid = personal_profile(request)
        annotations = {
            "status": values.get("status", "unclassified"),
            "priority": number(values.get("priority", "0"), zero=True),
            "excluded": values.get("excluded", "") == "yes",
            "tags": values.get("tags", "").split(",") if values.get("tags") else [],
        }
        for field in ("session_minutes", "quick_minutes", "normal_minutes", "full_minutes"):
            annotations[field] = number(values[field]) if values.get(field) else None
        await run_in_threadpool(
            backlog.edit,
            request.cookies.get(cookie, ""),
            pid,
            appid,
            number(values.get("revision", ""), zero=True),
            annotations,
        )
        return RedirectResponse(game_location(request, appid, pid), 303)

    @app.post("/backlog-bulk")
    async def backlog_bulk(request: Request) -> Response:
        values, _ = await form(request, private=True)
        pid = personal_profile(request)
        query = personal_query(request)
        # Unique checkbox names retain duplicate-field rejection. No filter matches
        # are inferred, and the prior explicit AppID:revision format remains usable.
        fields = values.keys() - {"csrf", "status"}
        if fields == {"selected"}:
            raw = values["selected"]
            if len(raw) > 4096:
                raise ValidationError("selection too large")
            pairs = [pair.partition(":") for pair in raw.split(",")]
            selected = [(number(aid), number(revision, zero=True)) for aid, _, revision in pairs]
        else:
            if len(fields) > 100 or any(not k.startswith("select_") for k in fields):
                raise ValidationError("invalid selection")
            selected = [
                (number(k.removeprefix("select_")), number(values[k], zero=True)) for k in fields
            ]
        await run_in_threadpool(
            backlog.bulk,
            request.cookies.get(cookie, ""),
            pid,
            selected,
            {"status": values.get("status", "")},
        )
        return RedirectResponse(query.url(pid), 303)

    @app.post("/saved-searches")
    async def saved_search(request: Request) -> Response:
        values, _ = await form(request, private=True)
        pid = personal_profile(request)
        sid = number(values["id"]) if values.get("id") else None
        await run_in_threadpool(
            backlog.save_search,
            request.cookies.get(cookie, ""),
            pid,
            values.get("name", ""),
            personal_query(request),
            sid,
            number(values.get("revision", "0"), zero=True),
            values.get("action") == "delete",
        )
        return RedirectResponse(f"/backlog?profile={pid}", 303)

    @app.get("/devices")
    def device_page(request: Request) -> Response:
        session(request)
        personal_query(request)
        return page(
            request,
            "devices",
            **devices.listing(request.cookies.get(cookie, ""), request.query_params.get("profile")),
        )

    @app.post("/devices")
    async def device_edit(request: Request) -> Response:
        # Devices have bounded optional fields beyond the ordinary twenty-field form.
        values, _ = await device_form(request)
        pid = personal_profile(request)
        did = number(values["id"]) if values.get("id") else None
        revision = number(values.get("revision", "0"), zero=True)
        context_revision = number(values.get("context_revision", "0"), zero=True)
        if values.get("action") == "delete":
            if did is None or values.get("confirm") != "yes":
                raise ValidationError("confirm explicit device deletion")
            await run_in_threadpool(
                devices.delete,
                request.cookies.get(cookie, ""),
                pid,
                did,
                revision,
                context_revision,
            )
        else:
            spec: dict[str, Any] = {key: values.get(key, "unknown") for key in ENUMS}
            spec.update({key: values.get(key, "") for key in STRINGS})
            spec.update({key: number(values[key]) if values.get(key) else None for key in NUMBERS})
            await run_in_threadpool(
                devices.put,
                request.cookies.get(cookie, ""),
                pid,
                values.get("name", ""),
                values.get("kind", ""),
                spec,
                number(values["host_id"]) if values.get("host_id") else None,
                did,
                revision,
                context_revision,
            )
        return RedirectResponse(f"/devices?profile={pid}", 303)

    async def device_form(request: Request) -> tuple[dict[str, str], Session | None]:
        parsed = await request.form(max_fields=40, max_files=0, max_part_size=4096)
        if len(parsed.multi_items()) != len(parsed) or any(
            not isinstance(v, str) for v in parsed.values()
        ):
            raise CSRFRejected()
        values = {k: str(v) for k, v in parsed.items()}
        resolved = await run_in_threadpool(session, request)
        await run_in_threadpool(
            auth.check_csrf, request.cookies.get(csrf_cookie, ""), values.get("csrf", ""), resolved
        )
        return values, resolved

    @app.post("/library/{appid}/experience")
    async def device_experience(request: Request, appid: int) -> Response:
        browse_query(request)
        values, _ = await form(request, private=True)
        pid = personal_profile(request)
        did = number(values.get("device", ""))
        await run_in_threadpool(
            devices.observe,
            request.cookies.get(cookie, ""),
            pid,
            appid,
            did,
            number(values.get("device_revision", "")),
            number(values.get("context_revision", "")),
            number(values.get("revision", ""), zero=True),
            values.get("assessment", ""),
            values.get("note", ""),
            values.get("observed") or None,
            values.get("stamp", ""),
        )
        return RedirectResponse(game_location(request, appid, pid, did), 303)

    @app.post("/library/{appid}/compatibility-rule")
    async def compatibility_rule(request: Request, appid: int) -> Response:
        browse_query(request)
        values, _ = await form(request, private=True)
        pid = personal_profile(request)
        did = number(values.get("device", ""))
        await run_in_threadpool(
            compatibility_alerts.configure,
            request.cookies.get(cookie, ""),
            pid,
            appid,
            did,
            values.get("enabled") == "yes",
            number(values.get("revision", ""), zero=True),
            number(values.get("personal_revision", ""), zero=True),
            values.get("stamp", ""),
        )
        return RedirectResponse(game_location(request, appid, pid, did), 303)

    @app.get("/discover")
    def discover_page(request: Request) -> Response:
        session(request)
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise ValidationError("duplicate discovery query parameters")
        if request.query_params.get("pick", "") not in ("", "yes"):
            raise ValidationError("invalid random selection policy")
        return page(
            request,
            "discover",
            **recommendations.browse(
                request.cookies.get(cookie, ""),
                request.query_params.get("profile"),
                DiscoverQuery.parse(request.query_params),
                pick=request.query_params.get("pick") == "yes",
            ),
        )

    wishes = Wishlist(store, auth)

    def wish_query(request: Request) -> Query:
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise ValidationError("duplicate wishlist parameters")
        return Query.parse(request.query_params)

    def wish_profile(request: Request) -> int:
        raw = request.query_params.get("profile", "")
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 10 or int(raw) < 1:
            raise AccessDenied()
        return int(raw)

    @app.get("/wishlist")
    def wishlist_page(request: Request) -> Response:
        session(request)
        return page(
            request,
            "wishlist",
            **wishes.browse(
                request.cookies.get(cookie, ""),
                request.query_params.get("profile"),
                wish_query(request),
            ),
        )

    @app.post("/wishlist")
    async def wishlist_add(request: Request) -> Response:
        data, _ = await form(request, private=True)
        pid = wish_profile(request)
        aid = app_id(data.get("appid", ""))
        values = {"name": data["name"]} if data.get("name") else {}
        await run_in_threadpool(wishes.add, request.cookies.get(cookie, ""), pid, aid, values)
        return RedirectResponse(f"/wishlist/{aid}?profile={pid}", 303)

    @app.get("/wishlist/import")
    def wishlist_import_page(request: Request) -> Response:
        session(request)
        data = wishes.browse(
            request.cookies.get(cookie, ""), request.query_params.get("profile"), Query(size=1)
        )
        return page(request, "wishlist_import", **data, preview=None, body="", format="json")

    @app.post("/wishlist/import")
    async def wishlist_import(request: Request) -> Response:
        data, _ = await form(request, private=True)
        pid = wish_profile(request)
        body, format = data.get("body", ""), data.get("format", "")
        rows = parse_import(body.encode("utf-8"), format)
        if data.get("intent") == "commit":
            await run_in_threadpool(wishes.commit, request.cookies.get(cookie, ""), pid, rows)
            return RedirectResponse(f"/wishlist?profile={pid}", 303)
        result = wishes.browse(request.cookies.get(cookie, ""), str(pid), Query(size=1))
        return page(
            request, "wishlist_import", **result, preview=len(rows), body=body, format=format
        )

    @app.get("/wishlist/{appid}")
    def wishlist_detail(request: Request, appid: int) -> Response:
        session(request)
        data = wishes.detail(
            request.cookies.get(cookie, ""), request.query_params.get("profile"), appid
        )
        data["browse_params"] = wish_query(request).params(data["pid"])
        data["pricing"] = price_detail(
            store, auth, request.cookies.get(cookie, ""), data["pid"], appid
        )
        data["pricing"]["now"] = auth.clock()
        chart = [
            dict(minor=r["offer"].price.minor, observed=r["offer"].observed)
            for r in reversed(data["pricing"]["observations"])
            if r["offer"].qualifies(r["offer"].retrieved)
        ][-30:]
        first = min([p["observed"] for p in chart] + [auth.clock()])
        last = max([p["observed"] for p in chart] + [first])
        data["pricing"].update(
            chart=chart,
            chart_first=first,
            chart_last=last,
            chart_span=max(1, last - first),
            chart_max=max([p["minor"] for p in chart] + [data["w"]["target_minor"] or 0, 1]),
        )
        with database.transaction() as c:
            current = auth._session(c, request.cookies.get(cookie, ""))
            store._authorize(c, Actor(current.user_id, store._authority), data["pid"])
            data["rules"] = [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM price_rules WHERE profile_id=? AND appid=?", (data["pid"], appid)
                )
            ]
        return page(request, "wishlist_detail", **data)

    @app.post("/wishlist/{appid}")
    async def wishlist_edit(request: Request, appid: int) -> Response:
        data, _ = await form(request, private=True)
        pid = wish_profile(request)
        params = wish_query(request).params(pid)
        raw = data.get("revision", "")
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
            raise ValidationError("invalid wishlist revision")
        token = request.cookies.get(cookie, "")
        if data.get("intent") == "remove":
            if data.get("confirm") != "yes":
                raise ValidationError("confirm wishlist removal")
            await run_in_threadpool(wishes.remove, token, pid, appid, int(raw))
            return RedirectResponse(f"/wishlist?{params}", 303)
        values = {
            "name": data.get("name") or None,
            "note": data.get("note", ""),
            "target_minor": target(data.get("target", "")),
            "currency": data.get("currency", "USD"),
            "tracking": data.get("tracking") == "on",
            "alerts": data.get("alerts") == "on",
        }
        await run_in_threadpool(wishes.edit, token, pid, appid, int(raw), values)
        return RedirectResponse(f"/wishlist/{appid}?{params}", 303)

    alerts = Alerts(store, auth)
    credential_files = {}
    for provider, slot, path in [
        ("steam", "api-key", settings.steam_key_file),
        ("itad", "api-key", settings.itad_key_file),
        ("ntfy", "bearer", settings.ntfy_token_file),
    ]:
        if path is not None:
            credential_files[provider, slot] = path
    vault_type = ProtectedVault if production else Vault
    vault = vault_type(
        database,
        auth,
        settings.credential_directory or database.path.with_suffix(".synthetic-keys"),
        credential_files,
    )

    steam: SteamWorkflow = (
        OwnerWorkflow(store, auth, vault, settings)
        if isinstance(vault, ProtectedVault)
        else SteamWorkflow(
            store,
            auth,
            vault,
            respond
            if _concept and settings.credential_directory and not credential_files
            else None,
        )
    )

    @app.get("/steam")
    def steam_page(request: Request) -> Response:
        token = request.cookies.get(cookie, "")
        with database.transaction() as c:
            data = context(c, store, auth, token, request.query_params.get("profile"))
            if _concept and "appid" in request.query_params and data["s"].role == "admin":
                aid = app_id(request.query_params["appid"])
                if c.execute(
                    "SELECT 1 FROM library WHERE profile_id=? AND appid=?", (data["pid"], aid)
                ).fetchone():
                    data["prefill"] = aid
        if data["pid"]:
            data.update(steam.status(token, data["pid"]))
        return page(request, "steam", **data)

    @app.post("/steam")
    async def steam_control(request: Request) -> Response:
        data, _ = await form(request, private=True)
        pid = personal_profile(request)
        token = request.cookies.get(cookie, "")
        intent, kind = data.get("intent"), data.get("kind", "")
        try:
            if isinstance(steam, OwnerWorkflow) and intent in ("grant", "revoke"):
                await run_in_threadpool(
                    steam.authorize,
                    token,
                    pid,
                    kind,
                    intent == "grant",
                    data.get("owner") == "yes",
                    data.get("confirmation", ""),
                    identity=data.get("identity", ""),
                    registered=data.get("registered") == "yes",
                )
            elif intent in ("grant", "revoke"):
                await run_in_threadpool(
                    steam.authorize,
                    token,
                    pid,
                    kind,
                    intent == "grant",
                    data.get("owner") == "yes",
                    data.get("confirmation", ""),
                )
            elif intent == "refresh":
                aid = None if kind in LIBRARY else app_id(data.get("appid", ""))
                await run_in_threadpool(steam.request, token, pid, kind, appid=aid)
            elif intent == "schedule" and kind in LIBRARY:
                await run_in_threadpool(
                    steam.request, token, pid, kind, hours=number(data.get("hours", ""), zero=True)
                )
            else:
                raise ValidationError("unknown operation")
        except (ActivationRefused, GuardDenied, CredentialError, ValidationError):
            return problem(
                request,
                "Steam check unavailable",
                "Check profile consent, the matching account, key and library AppID. "
                "Schedules accept 0 to 168 hours. If the queue is full, wait and retry. "
                "Your library is unchanged.",
                409,
            )
        prefill = ""
        if kind in ("reviews", "achievements") and data.get("appid"):
            raw = data["appid"]
            if raw.isascii() and raw.isdecimal() and len(raw) <= 10:
                prefill = f"&appid={raw}"
        return RedirectResponse(f"/steam?profile={pid}{prefill}#{kind}", status_code=303)

    @app.post("/wishlist/{appid}/rules")
    async def price_rule(request: Request, appid: int) -> Response:
        data, _ = await form(request, private=True)
        pid = wish_profile(request)
        params = wish_query(request).params(pid)
        raw = data.get("revision", "")
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
            raise ValidationError("invalid wishlist revision")
        rule_raw = data.get("rule_revision", "0")
        if not rule_raw.isascii() or not rule_raw.isdecimal() or len(rule_raw) > 10:
            raise ValidationError("invalid rule revision")
        await run_in_threadpool(
            alerts.configure,
            request.cookies.get(cookie, ""),
            pid,
            appid,
            data.get("kind", ""),
            data.get("enabled") == "on",
            int(raw),
            int(rule_raw),
        )
        return RedirectResponse(f"/wishlist/{appid}?{params}", 303)

    @app.get("/alerts")
    def alerts_page(request: Request) -> Response:
        session(request)
        q = wish_query(request)
        data = wishes.browse(
            request.cookies.get(cookie, ""), request.query_params.get("profile"), Query(size=1)
        )
        result = (
            alerts.page(
                request.cookies.get(cookie, ""),
                data["pid"],
                q.page,
                request.query_params.get("unread") == "yes",
            )
            if data["pid"]
            else dict(events=[], count=0, unread_count=0, page_number=1, unread_only=False)
        )
        data.update(result)
        return page(request, "alerts", **data)

    @app.post("/alerts/read")
    async def alert_read(request: Request) -> Response:
        data, _ = await form(request, private=True)
        pid = wish_profile(request)
        page_number = wish_query(request).page
        unread_only = request.query_params.get("unread") == "yes"
        await run_in_threadpool(
            alerts.mark,
            request.cookies.get(cookie, ""),
            pid,
            data.get("event") or None,
            data.get("read") == "yes",
        )
        location = f"/alerts?profile={pid}"
        if unread_only:
            location += "&unread=yes"
        if page_number > 1:
            location += f"&page={page_number}"
        return RedirectResponse(location, 303)

    notification_settings = NotificationSettings(store, auth, vault)

    @app.get("/notifications")
    def notification_settings_page(request: Request) -> Response:
        token = request.cookies.get(cookie, "")
        status = notification_settings.status(token)
        return page(
            request,
            "notification_settings",
            s=auth.resolve(token),
            pid=None,
            delivery_status=status,
        )

    @app.post("/notifications")
    async def notification_settings_change(request: Request) -> Response:
        data, _ = await form(request, private=True)
        if not _concept:
            raise CredentialError("destination entry disabled outside synthetic demo")
        revision = data.get("revision", "")
        if not revision.isascii() or not revision.isdecimal() or len(revision) > 10:
            raise ValidationError("invalid destination revision")
        addresses = tuple(a.strip() for a in data.get("addresses", "").split(","))
        destination = Destination(
            data.get("destination", ""), addresses, restricted=data.get("restricted") == "yes"
        )
        await run_in_threadpool(
            notification_settings.stage,
            request.cookies.get(cookie, ""),
            data.get("csrf", ""),
            destination,
            int(revision),
        )
        return RedirectResponse("/notifications", 303)

    @app.get("/credentials")
    def credentials_page(request: Request) -> Response:
        token = request.cookies.get(cookie, "")
        rows = vault.status(token, include_conditional=True)
        pid = (
            personal_profile(request)
            if (_concept or production) and "profile" in request.query_params
            else None
        )
        return page(request, "credentials", s=auth.resolve(token), pid=pid, statuses=rows)

    @app.post("/credentials")
    async def credentials_change(request: Request) -> Response:
        data, _ = await form(request, private=True)
        pid = (
            personal_profile(request)
            if (_concept or production) and "profile" in request.query_params
            else None
        )
        # Real entry is never exercised by initial engineering verification. Storage
        # capability is restricted to the explicit HTTPS deployment boundary.
        if not (_concept or production):
            raise CredentialError("entry requires explicit protected HTTPS mode")
        token = request.cookies.get(cookie, "")
        if data.get("intent") == "initialize":
            await run_in_threadpool(vault.initialize, token, data.get("csrf", ""))
        elif data.get("intent") == "rotate":
            await run_in_threadpool(vault.rotate, token, data.get("csrf", ""))
        elif data.get("intent") == "revoke":
            await run_in_threadpool(
                vault.revoke,
                token,
                data.get("csrf", ""),
                data.get("provider", ""),
                data.get("identity", ""),
            )
        elif data.get("intent") == "replace":
            await run_in_threadpool(
                vault.replace,
                token,
                data.get("csrf", ""),
                data.get("provider", ""),
                data.get("identity", ""),
                data.get("secret", ""),
            )
        else:
            raise CredentialError("unsupported operation")
        return RedirectResponse(f"/credentials?profile={pid}" if pid else "/credentials", 303)

    def _privacy_accounts(token: str) -> list[Any]:
        with database.transaction() as c:
            current = auth._session(c, token)
            if current.role != "admin":
                return []
            return list(c.execute("SELECT id,username FROM app_users ORDER BY username LIMIT 1000"))

    @app.get("/privacy")
    def privacy_page(request: Request) -> Response:
        token = request.cookies.get(cookie, "")
        data = overview_data(store, auth, token, request.query_params.get("profile"))
        data.pop("onboarding")
        with database.transaction() as c:
            consent = (
                [
                    dict(r)
                    for r in c.execute(
                        "SELECT scope,status,changed_at,notice_version FROM profile_consent "
                        "WHERE profile_id=?",
                        (data["pid"],),
                    )
                ]
                if data["pid"]
                else []
            )
        data["consent_scopes"] = CONSENT_SCOPES
        return page(
            request,
            "privacy",
            **data,
            consents=consent,
            export_parts=stewardship.parts(token, data["pid"]) if data["pid"] else ("", 0),
            notice_version=NOTICE_VERSION,
            account_choices=[dict(r) for r in _privacy_accounts(token)],
        )

    @app.post("/privacy/export")
    async def export_personal(request: Request) -> Response:
        data, _ = await form(request, private=True)
        pid = app_id(data.get("profile", ""))
        kind = data.get("format", "json")
        part = None
        filename = "personal-data"
        plan = data.get("plan", "")
        if "part" in data or "plan" in data:
            raw = data.get("part", "")
            if not (plan and raw.isascii() and raw.isdecimal() and len(raw) <= 5):
                raise ValidationError("invalid download part")
            part = int(raw)
        body = await run_in_threadpool(
            stewardship.export, request.cookies.get(cookie, ""), pid, kind, plan=plan, part=part
        )
        if part is not None:
            filename += f"-{plan[:10]}-part-{part}"
        return Response(
            body,
            media_type={
                "json": "application/json",
                "csv": "text/csv",
                "json.gz": "application/gzip",
            }[kind],
            headers={"Content-Disposition": 'attachment; filename="' + filename + "." + kind + '"'},
        )

    @app.post("/privacy/consent")
    async def consent_personal(request: Request) -> Response:
        data, _ = await form(request, private=True)
        pid = app_id(data.get("profile", ""))
        await run_in_threadpool(
            stewardship.consent,
            request.cookies.get(cookie, ""),
            pid,
            data.get("scope", ""),
            data.get("grant") == "yes",
            data.get("owner") == "yes",
        )
        return RedirectResponse(f"/privacy?profile={pid}", 303)

    @app.post("/privacy/delete")
    async def delete_personal(request: Request) -> Response:
        data, _ = await form(request, private=True)
        target_id = app_id(data.get("target", ""))
        await run_in_threadpool(
            stewardship.delete,
            request.cookies.get(cookie, ""),
            data.get("kind", ""),
            target_id,
            data.get("confirmation", ""),
        )
        return RedirectResponse("/privacy", 303)

    @app.post("/operations")
    async def configure_operations(request: Request) -> Response:
        data, _ = await form(request, private=True)
        hours = app_id(data.get("hours", ""))
        operations = Operations(database, settings.backup_directory)
        await run_in_threadpool(
            operations.configure,
            request.cookies.get(cookie, ""),
            data.get("kind", ""),
            data.get("enabled") == "yes",
            hours,
        )
        return RedirectResponse("/settings", 303)

    @app.get("/settings")
    @app.get("/profiles")
    def settings_page(request: Request) -> Response:
        session(request)
        data = overview_data(
            store, auth, request.cookies.get(cookie, ""), request.query_params.get("profile")
        )
        data.pop("onboarding")
        data["pricing_jobs"] = (
            PriceJobs(store, vault).status(Actor(data["s"].user_id, store._authority), data["pid"])
            if data["pid"]
            else []
        )
        with database.transaction() as c:
            data["maintenance_jobs"] = (
                [
                    dict(r)
                    for r in c.execute(
                        "SELECT kind,enabled,cadence,due,last_attempt,last_success,outcome "
                        "FROM maintenance_schedules"
                    )
                ]
                if data["s"].role == "admin"
                else []
            )
            data["backup_history"] = (
                [
                    dict(r)
                    for r in c.execute(
                        "SELECT origin,attempted,completed,outcome,retention_state "
                        "FROM backup_history "
                        "ORDER BY attempted DESC,id DESC LIMIT 5"
                    )
                ]
                if data["s"].role == "admin"
                else []
            )
        data["backup_copies"] = settings.backup_copies
        return page(request, "settings", **data, profile_page=request.url.path == "/profiles")

    @app.post("/profiles")
    async def add_profile(request: Request) -> Response:
        data, _ = await form(request, private=True)

        def add() -> int:
            with database.transaction(write=True) as c:
                auth._session(c, request.cookies.get(cookie, ""), recent=True, admin=True)
                return create_local_profile(
                    c, data.get("steamid", ""), data.get("owner") == "yes", auth.clock()
                )

        try:
            pid = await run_in_threadpool(add)
        except ValueError:
            raise AccessDenied() from None
        return RedirectResponse(f"/profiles?profile={pid}", 303)

    @app.get("/reauth")
    def reauth_page(request: Request) -> Response:
        return page(request, "reauth", s=session(request))

    @app.post("/reauth")
    async def reauth_submit(request: Request) -> Response:
        data, s = await form(request, private=True)
        try:
            await run_in_threadpool(
                auth.reauthenticate,
                request.cookies.get(cookie, ""),
                data.get("password", ""),
                source(request),
            )
        except AuthBusy:
            raise
        except AuthError:
            return await run_in_threadpool(
                page,
                request,
                "reauth",
                s=s,
                error="Password could not be confirmed. Check it or try again later.",
                status=400,
            )
        return RedirectResponse("/account", 303)

    @app.get("/account")
    @app.get("/admin")
    def accounts(request: Request) -> Response:
        s = session(request)
        admin = request.url.path == "/admin"
        if admin and s.role != "admin":
            raise AccessDenied()
        with database.transaction() as c:
            auth._session(c, request.cookies.get(cookie, ""), admin=admin)
            users = (
                [
                    dict(r)
                    for r in c.execute(
                        "SELECT id,username,role,enabled FROM app_users ORDER BY id LIMIT 100"
                    )
                ]
                if admin
                else []
            )
            profiles = (
                [r[0] for r in c.execute("SELECT id FROM steam_profiles ORDER BY id LIMIT 100")]
                if admin
                else []
            )
        return page(
            request, "account", s=s, admin=admin, users=users, profiles=profiles, activation=""
        )

    def target_id(value: str) -> int:
        if not value.isascii() or not value.isdecimal() or len(value) > 19:
            raise ValueError()
        number = int(value)
        if not 1 <= number < 2**63:
            raise ValueError()
        return number

    @app.post("/account")
    @app.post("/admin")
    async def account_change(request: Request) -> Response:
        data, s = await form(request, private=True)
        assert s is not None
        if request.url.path == "/admin" and s.role != "admin":
            raise AccessDenied()
        token = request.cookies.get(cookie, "")
        action = data.get("action", "")
        activation = ""
        try:
            if action == "reauth":
                await run_in_threadpool(
                    auth.reauthenticate, token, data.get("password", ""), source(request)
                )
            elif action == "password":
                await run_in_threadpool(auth.change_password, token, data.get("password", ""))
                return RedirectResponse("/login", 303)
            elif action == "invite":
                activation = await run_in_threadpool(
                    auth.invite, token, data.get("username", ""), data.get("role", "standard")
                )
            elif action == "reissue":
                activation = await run_in_threadpool(
                    auth.reissue, token, target_id(data.get("user", "0"))
                )
            elif action == "manage":
                if data.get("enabled") not in ("yes", "no"):
                    raise ValueError()
                await run_in_threadpool(
                    auth.manage,
                    token,
                    target_id(data.get("user", "0")),
                    data.get("role", ""),
                    data.get("enabled") == "yes",
                )
            elif action == "assign":
                if data.get("grant") not in ("yes", "no"):
                    raise ValueError()
                await run_in_threadpool(
                    auth.assign,
                    token,
                    target_id(data.get("user", "0")),
                    target_id(data.get("profile", "0")),
                    data.get("grant") == "yes",
                )
            elif action == "revoke":
                await run_in_threadpool(
                    auth.revoke, token, target_id(data.get("user", str(s.user_id)))
                )
            else:
                raise AuthError()
        except AuthBusy:
            raise
        except (AuthError, PasswordPolicy, ValueError):
            return problem(
                request,
                "Change could not be applied",
                "Check your inputs or try again later. Your permissions were rechecked.",
                400,
            )
        if activation:
            return await run_in_threadpool(page, request, "activation", s=s, activation=activation)
        try:
            await run_in_threadpool(auth.resolve, token)
        except SessionRequired:
            return RedirectResponse("/login?state=changed", 303)
        return RedirectResponse("/account" if request.url.path == "/account" else "/admin", 303)

    return app
