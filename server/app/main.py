from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .botcheck import BotCheckOutcome
from .config import load_settings
from .database import Database
from .errors import BusinessError
from .geetest import verify_geetest
from .logging_setup import configure_logging
from .mailer import build_mailer
from .repository import Repository
from .routers import auth, interactions, stories
from .seed import seed_demo
from .services.auth import AuthService
from .services.backups import backup_loop
from .services.interactions import InteractionService
from .services.rate_limit import RateLimitPolicy, SlidingWindowLimiter
from .services.stories import StoryService
from .services.verification import VerificationService
from .turnstile import verify_turnstile
from .version import __version__


class FrontendStaticFiles(StaticFiles):
    """Serve assets normally and fall back to the SPA shell for navigations.

    ``StaticFiles(html=True)`` only resolves directory indexes; client-side routes such as
    ``/story/demo/read/node`` are not files or directories.  Keep the fallback deliberately
    narrow so missing assets and API/documentation paths remain ordinary 404s.
    """

    _reserved_prefixes = ("/api", "/health", "/docs", "/openapi.json")

    def __init__(self, directory: str | os.PathLike[str], *, index_file: Path, **kwargs):
        super().__init__(directory=directory, html=True, **kwargs)
        self.index_file = index_file

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or not self._is_navigation(scope):
                raise
            return FileResponse(self.index_file)

    @classmethod
    def _is_navigation(cls, scope) -> bool:
        if scope.get("method") not in {"GET", "HEAD"}:
            return False
        path = unquote(scope.get("path", "/"))
        if any(path == prefix or path.startswith(prefix + "/") for prefix in cls._reserved_prefixes):
            return False
        # A final extension identifies an asset (including missing assets), not a SPA route.
        return "." not in path.rstrip("/").rsplit("/", 1)[-1]


def resolve_static_dir() -> Path | None:
    """Locate a built frontend directory, if one is deployed alongside the API.

    Production images ship `dist/` next to the package. A repository checkout has it at
    the project root. When neither exists the API stays API-only, so local development
    and tests keep using the Vite dev server with its `/api` proxy.
    """
    here = Path(__file__).resolve()
    candidates: list[Path] = []
    configured = os.getenv("BRANCHVERSE_STATIC_DIR")
    if configured:
        candidates.append(Path(configured).expanduser())
    # The package directory and the two levels above it: `server/app` -> `server` ->
    # repository root in a checkout, or `/app` in the image. Slicing the parents
    # avoids the IndexError that a bare `parents[2]` raises on a shallow path.
    candidates.extend(parent / "dist" for parent in list(here.parents)[:3])
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def build_bot_check(settings):
    """Choose the verifier once, at startup, so the router dispatches on nothing.

    Each branch returns the same signature, which is why adding GeeTest cost a module rather
    than a change to the register route.
    """
    if settings.bot_check == "turnstile":
        return lambda payload, *, remote_ip=None: verify_turnstile(
            payload.token if payload else None,
            secret=settings.turnstile_secret,
            remote_ip=remote_ip,
        )
    if settings.bot_check == "geetest":
        return lambda payload, *, remote_ip=None: verify_geetest(
            lot_number=payload.lot_number if payload else None,
            captcha_output=payload.captcha_output if payload else None,
            pass_token=payload.pass_token if payload else None,
            gen_time=payload.gen_time if payload else None,
            captcha_id=settings.geetest_captcha_id,
            captcha_key=settings.geetest_captcha_key,
        )
    # Validation refuses every other value, so this is the "off" case and the router never
    # reaches it.
    return lambda payload, *, remote_ip=None: BotCheckOutcome.VERIFIED


def create_app(database_path: Path | str | None = None, seed: bool | None = None) -> FastAPI:
    settings = load_settings()
    db = Database(database_path or settings.database_path)
    repository = Repository(db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.initialize()
        # The argument wins when it is given, otherwise the setting decides. Spelled out rather
        # than as `settings.seed_demo if seed is None else seed`, which is correct and costs the
        # reader a stop to work out which of the two conditions binds.
        should_seed = settings.seed_demo if seed is None else seed
        if should_seed:
            seed_demo(repository)
        backups = asyncio.create_task(backup_loop(db))
        try:
            yield
        finally:
            # Cancel and collect, so a cancelled backup cannot surface as an unhandled task
            # error after shutdown.
            backups.cancel()
            with suppress(asyncio.CancelledError):
                await backups

    # Documentation routes are absent rather than forbidden when disabled, so there is
    # nothing left to fingerprint. See docs/security-hardening.md.
    app = FastAPI(
        title="BranchVerse Community API",
        version=__version__,
        description="Minimal server-backed community layer for branching stories.",
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    if not settings.docs_enabled:
        @app.get("/redoc", include_in_schema=False)
        def _hidden_redoc():
            from fastapi import HTTPException
            raise HTTPException(status_code=404)

    app.state.repository = repository
    app.state.settings = settings
    # Injected rather than imported by the router, so a test can decide the outcome without a
    # network, the same way the rate limiter takes an injected clock.
    app.state.bot_check = build_bot_check(settings)
    app.state.auth = AuthService(repository, settings.session_secret)
    app.state.mailer = build_mailer(settings)
    app.state.verification = VerificationService(
        repository,
        app.state.mailer,
        public_url=settings.public_url,
        ttl_minutes=settings.verify_token_ttl_minutes,
        reset_ttl_minutes=settings.reset_token_ttl_minutes,
    )
    app.state.stories = StoryService(repository)
    app.state.interactions = InteractionService(repository, app.state.stories)
    app.state.auth_limiter = SlidingWindowLimiter(
        RateLimitPolicy(
            limit=settings.auth_rate_limit_attempts,
            window_seconds=settings.auth_rate_limit_window_seconds,
        )
    )
    # Keyed by account, not address: the gap was a signed-in account publishing in a loop, and
    # an address key would punish everyone behind one NAT. The two write endpoints share this
    # budget so neither can be used to dodge the other.
    app.state.publish_limiter = SlidingWindowLimiter(
        RateLimitPolicy(
            limit=settings.publish_rate_limit_attempts,
            window_seconds=settings.publish_rate_limit_window_seconds,
        )
    )
    # The events endpoint accepts anonymous writes, so the client address is the only key
    # available. Unthrottled it was a metric-inflation and table-filling tool aimed at public
    # stories; throttled it stays generous for a reader moving through nodes.
    app.state.events_limiter = SlidingWindowLimiter(
        RateLimitPolicy(
            limit=settings.events_rate_limit_attempts,
            window_seconds=settings.events_rate_limit_window_seconds,
        )
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key"],
    )

    @app.exception_handler(BusinessError)
    async def business_error(request: Request, exc: BusinessError) -> JSONResponse:
        # `headers` carries `Retry-After` for throttled requests.
        content: dict[str, object] = {"detail": str(exc)}
        if exc.code:
            content["code"] = exc.code
        return JSONResponse(
            status_code=exc.status_code,
            content=content,
            headers=exc.headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic's raw input may contain passwords; keep useful locations/messages only.
        details = [{"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "branchverse-api", "version": __version__}

    app.include_router(auth.router)
    app.include_router(stories.router)
    app.include_router(interactions.router)

    # Mounted last so the API routers above always win; only the remaining paths
    # fall through to the single-page frontend.
    static_dir = resolve_static_dir()
    if static_dir is not None:
        app.mount(
            "/",
            FrontendStaticFiles(directory=str(static_dir), index_file=static_dir / "index.html"),
            name="frontend",
        )

    return app


# Configured here as well as in `serve`, because this module is the entry point uvicorn is pointed
# at in local development (`uvicorn app.main:app`). Without it the application's own records have
# no handler and anything below WARNING is dropped - see app/logging_setup.py.
configure_logging()

app = create_app()
