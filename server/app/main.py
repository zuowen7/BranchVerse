from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import load_settings
from .database import Database
from .errors import BusinessError
from .repository import Repository
from .routers import auth, interactions, stories
from .seed import seed_demo
from .services.auth import AuthService
from .services.interactions import InteractionService
from .services.stories import StoryService


def create_app(database_path: Path | str | None = None, seed: bool | None = None) -> FastAPI:
    settings = load_settings()
    db = Database(database_path or settings.database_path)
    repository = Repository(db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.initialize()
        if settings.seed_demo if seed is None else seed:
            seed_demo(repository)
        yield

    app = FastAPI(
        title="BranchVerse Community API",
        version="0.6.0",
        description="Minimal server-backed community layer for branching stories.",
        lifespan=lifespan,
    )
    app.state.repository = repository
    app.state.settings = settings
    app.state.auth = AuthService(repository, settings.session_secret)
    app.state.stories = StoryService(repository)
    app.state.interactions = InteractionService(repository, app.state.stories)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key"],
    )

    @app.exception_handler(BusinessError)
    async def business_error(request: Request, exc: BusinessError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic's raw input may contain passwords; keep useful locations/messages only.
        details = [{"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "branchverse-api", "version": "0.6.0"}

    app.include_router(auth.router)
    app.include_router(stories.router)
    app.include_router(interactions.router)
    return app


app = create_app()
