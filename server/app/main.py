from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware

from .config import load_settings
from .database import Database
from .repository import Repository
from .schemas import EventIn, LineageOut, LoginIn, NodeCreate, NodeOut, RankingMode, RegisterIn, StoryCreate, StoryOut, UserOut
from .seed import seed_demo


def create_app(database_path: Path | str | None = None, seed: bool | None = None) -> FastAPI:
    settings = load_settings()
    db = Database(database_path or settings.database_path)
    db.initialize()
    repository = Repository(db)
    if settings.seed_demo if seed is None else seed:
        seed_demo(repository)

    app = FastAPI(
        title="BranchVerse Community API",
        version="0.4.0",
        description="Minimal server-backed community layer for branching stories.",
    )
    app.state.repository = repository
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "branchverse-api", "version": "0.4.0"}

    def optional_user(request: Request) -> dict | None:
        return repository.user_for_session(request.cookies.get("branchverse_session"), settings.session_secret)

    def current_user(user: dict | None = Depends(optional_user)) -> dict:
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="login required")
        return user

    def set_session_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            key="branchverse_session",
            value=token,
            max_age=30 * 24 * 60 * 60,
            httponly=True,
            samesite="lax",
            secure=settings.cookie_secure,
            path="/",
        )

    @app.post("/api/v1/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
    def register(payload: RegisterIn, response: Response) -> dict:
        try:
            user = repository.register_user(payload)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        set_session_cookie(response, repository.create_session(user["id"], settings.session_secret))
        return user

    @app.post("/api/v1/auth/login", response_model=UserOut)
    def login(payload: LoginIn, response: Response) -> dict:
        user = repository.authenticate(payload.handle, payload.password)
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid handle or password")
        set_session_cookie(response, repository.create_session(user["id"], settings.session_secret))
        return user

    @app.post("/api/v1/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(request: Request, response: Response) -> Response:
        repository.revoke_session(request.cookies.get("branchverse_session"), settings.session_secret)
        response.delete_cookie("branchverse_session", path="/")
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

    @app.get("/api/v1/auth/me", response_model=UserOut)
    def me(user: dict = Depends(current_user)) -> dict:
        return user

    @app.get("/api/v1/stories", response_model=list[StoryOut])
    def list_stories() -> list[dict]:
        return repository.list_stories()

    @app.post("/api/v1/stories", response_model=StoryOut, status_code=status.HTTP_201_CREATED)
    def create_story(payload: StoryCreate) -> dict:
        try:
            return repository.create_story(payload)
        except ValueError as exc:
            raise HTTPException(status_code=409 if "exists" in str(exc) else 400, detail=str(exc)) from exc

    @app.get("/api/v1/stories/{story_id}", response_model=StoryOut)
    def get_story(story_id: str) -> dict:
        story = repository.get_story(story_id)
        if not story:
            raise HTTPException(status_code=404, detail="story not found")
        return story

    @app.get("/api/v1/stories/{story_id}/nodes", response_model=list[NodeOut])
    def list_nodes(story_id: str, parent_id: str | None = Query(default=None), ranking: RankingMode = Query(default="hot"), user: dict | None = Depends(optional_user)) -> list[dict]:
        if not repository.get_story(story_id):
            raise HTTPException(status_code=404, detail="story not found")
        return repository.list_nodes(story_id, parent_id, ranking, user["id"] if user else None)

    @app.post("/api/v1/stories/{story_id}/nodes", response_model=NodeOut, status_code=status.HTTP_201_CREATED)
    def create_node(story_id: str, payload: NodeCreate, user: dict = Depends(current_user)) -> dict:
        try:
            return repository.create_node(story_id, payload, user["id"])
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409 if "already exists" in str(exc) else 400, detail=str(exc)) from exc

    @app.get("/api/v1/nodes/{node_id}", response_model=NodeOut)
    def get_node(node_id: str, user: dict | None = Depends(optional_user)) -> dict:
        node = repository.get_node(node_id, user["id"] if user else None)
        if not node:
            raise HTTPException(status_code=404, detail="node not found")
        return node

    @app.get("/api/v1/nodes/{node_id}/lineage", response_model=LineageOut)
    def get_lineage(node_id: str, user: dict | None = Depends(optional_user)) -> dict:
        lineage = repository.lineage(node_id, user["id"] if user else None)
        if not lineage:
            raise HTTPException(status_code=404, detail="node not found")
        return lineage

    @app.put("/api/v1/nodes/{node_id}/reactions/like", response_model=NodeOut)
    def like_node(node_id: str, user: dict = Depends(current_user)) -> dict:
        try:
            return repository.set_like(node_id, user["id"], True)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/v1/nodes/{node_id}/reactions/like", response_model=NodeOut)
    def unlike_node(node_id: str, user: dict = Depends(current_user)) -> dict:
        try:
            return repository.set_like(node_id, user["id"], False)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/events", status_code=status.HTTP_202_ACCEPTED)
    def record_event(payload: EventIn, user: dict | None = Depends(optional_user)) -> dict:
        try:
            return repository.record_event(payload, user["id"] if user else None)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app


app = create_app()
