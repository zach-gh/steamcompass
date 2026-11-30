"Protected local browser foundation; no provider dispatch or automatic migration."

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from steamcompass.auth import Auth, AuthError, PasswordPolicy, Session
from steamcompass.browser_security import protect
from steamcompass.config import Settings, database_path
from steamcompass.database import Database, DatabaseError, DatabaseState
from steamcompass.records import steamid
from steamcompass.repository import AccessDenied, Actor, Store

ROOT = Path(__file__).parent
COOKIE = "sc_session"  # Only verified loopback HTTP is implemented; HTTPS remains gated.
CSRF = "sc_csrf"


def create_app(settings: Settings | None = None, *, _concept: bool = False) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    database = Database(database_path(settings))
    auth = Auth(database)
    store = Store(database)
    templates = Jinja2Templates(directory=ROOT / "templates")
    app.state.auth = auth
    app.state.concept = _concept
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.middleware("http")
    async def security(request: Request, call_next: Any) -> Response:
        return await protect(request, call_next, port=settings.port)

    @app.exception_handler(DatabaseError)
    async def database_error(request: Request, exc: DatabaseError) -> Response:
        return PlainTextResponse(
            "Database " + exc.state.value + "; trusted host action required", 503
        )

    @app.exception_handler(AuthError)
    async def capacity_error(request: Request, exc: AuthError) -> Response:
        return PlainTextResponse("Authentication capacity unavailable; try later", 429)

    @app.exception_handler(AccessDenied)
    async def denied(request: Request, exc: AccessDenied) -> Response:
        return PlainTextResponse("Access denied; sign in or reauthenticate", 403)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def session(request: Request) -> Session:
        return auth.resolve(request.cookies.get(COOKIE, ""))

    def page(
        request: Request,
        view: str,
        *,
        s: Session | None = None,
        error: str = "",
        status: int = 200,
        **data: Any,
    ) -> Response:
        csrf = request.cookies.get(CSRF, "")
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
            {"csrf": csrf, "s": s, "error": error, "concept": _concept, **data},
            status_code=status,
        )
        if issue:
            response.set_cookie(CSRF, csrf, httponly=True, samesite="lax", path="/", max_age=1800)
        return response

    async def form(
        request: Request, *, private: bool = False
    ) -> tuple[dict[str, str], Session | None]:
        s = await run_in_threadpool(session, request) if private else None
        parsed = await request.form(max_fields=20, max_files=0, max_part_size=16384)
        if len(parsed.multi_items()) != len(parsed) or any(
            not isinstance(v, str) for v in parsed.values()
        ):
            raise AccessDenied()
        data = {k: str(v) for k, v in parsed.items()}
        await run_in_threadpool(
            auth.check_csrf, request.cookies.get(CSRF, ""), data.get("csrf", ""), s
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
        if request.cookies.get(COOKIE):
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
        return page(request, "auth", mode="login")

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
                request.cookies.get(COOKIE, ""),
            )
            response = RedirectResponse("/", 303)
            response.set_cookie(
                COOKIE, token, httponly=True, samesite="lax", path="/", max_age=604800
            )
            response.set_cookie(CSRF, csrf, httponly=True, samesite="lax", path="/", max_age=604800)
            return response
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
        await run_in_threadpool(auth.logout, request.cookies.get(COOKIE, ""))
        response = RedirectResponse("/login", 303)
        response.delete_cookie(COOKIE)
        response.delete_cookie(CSRF)
        return response

    def overview(request: Request) -> Response:
        s = session(request)
        with database.transaction() as c:
            # Session and profile checks share this read snapshot. Browser IDs never mint actors.
            s = auth._session(c, request.cookies.get(COOKIE, ""))
            actor = Actor(s.user_id, store._authority)
            profiles = c.execute(
                (
                    "SELECT p.id FROM steam_profiles p WHERE ?='admin' OR EXISTS(SELECT 1 FROM "
                    "profile_assignments a WHERE a.profile_id=p.id AND a.user_id=?) ORDER BY "
                    "p.id LIMIT 100"
                ),
                (s.role, s.user_id),
            ).fetchall()
            selected = request.query_params.get("profile")
            if selected is not None and (
                not selected.isascii() or not selected.isdecimal() or len(selected) > 10
            ):
                raise AccessDenied()
            pid = int(selected) if selected else (profiles[0][0] if profiles else None)
            games: list[dict[str, Any]] = []
            count = known = recorded = 0
            if pid is not None:
                store._authorize(c, actor, pid)
                count, known, recorded = c.execute(
                    (
                        "SELECT count(*),count(total_minutes),coalesce(sum(CASE WHEN "
                        "recent_minutes>0 THEN 1 ELSE 0 END),0) FROM library WHERE profile_id=?"
                    ),
                    (pid,),
                ).fetchone()
                games = [
                    dict(r)
                    for r in c.execute(
                        (
                            "SELECT coalesce(pg.name,g.name,'Untitled local game') AS "
                            "name,l.total_minutes,l.recent_minutes,l.source,l.observed_at "
                            "FROM library "
                            "l JOIN games g USING(appid) LEFT JOIN profile_games pg ON "
                            "pg.profile_id=l.profile_id AND pg.appid=l.appid "
                            "WHERE l.profile_id=? ORDER "
                            "BY coalesce(l.recent_minutes,-1) DESC,l.appid LIMIT 4"
                        ),
                        (pid,),
                    )
                ]
            complete = bool(c.execute("SELECT onboarding FROM auth_state").fetchone()[0])
        if not complete and s.role == "admin":
            return RedirectResponse("/onboarding", 303)
        return page(
            request,
            "overview" if _concept else "foundation",
            s=s,
            profiles=[r[0] for r in profiles],
            pid=pid,
            games=games,
            count=count,
            known=known,
            recorded=recorded,
        )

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
        if not request.cookies.get(COOKIE):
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
                s = auth._session(c, request.cookies.get(COOKIE, ""), recent=True, admin=True)
                if c.execute("SELECT onboarding FROM auth_state").fetchone()[0]:
                    raise AccessDenied()
                sid = data.get("steamid", "")
                if sid:
                    steamid(sid)
                    if data.get("owner") != "yes":
                        raise AccessDenied()
                    pid = c.execute(
                        "INSERT INTO steam_profiles(steamid) VALUES(?)", (sid,)
                    ).lastrowid
                    c.execute(
                        (
                            "INSERT INTO profile_consent "
                            "VALUES(?,'local.profile','granted',?,'privacy-v1','owner-confirmed-browser'"
                            ")"
                        ),
                        (pid, str(auth.clock())),
                    )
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

    @app.get("/account")
    @app.get("/admin")
    def accounts(request: Request) -> Response:
        s = session(request)
        admin = request.url.path == "/admin"
        if admin and s.role != "admin":
            raise AccessDenied()
        with database.transaction() as c:
            auth._session(c, request.cookies.get(COOKIE, ""), admin=admin)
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
        token = request.cookies.get(COOKIE, "")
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
            elif action == "manage":
                await run_in_threadpool(
                    auth.manage,
                    token,
                    target_id(data.get("user", "0")),
                    data.get("role", ""),
                    data.get("enabled") == "yes",
                )
            elif action == "assign":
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
        except (AuthError, PasswordPolicy, ValueError):
            return PlainTextResponse(
                "Operation rejected; check inputs and recent reauthentication", 400
            )
        if activation:
            return await run_in_threadpool(page, request, "activation", s=s, activation=activation)
        return RedirectResponse("/account" if request.url.path == "/account" else "/admin", 303)

    return app
