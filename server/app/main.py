from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware

from .config import load_settings
from .database import Database
from .repository import Repository
from .schemas import EventIn, LineageOut, NodeCreate, NodeOut, RankingMode, ReactionIn, StoryCreate, StoryOut, UserOut, UserUpsert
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
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "branchverse-api", "version": "0.4.0"}

    @app.put("/api/v1/users/{user_id}", response_model=UserOut)
    def upsert_user(user_id: str, payload: UserUpsert) -> dict:
        try:
            return repository.upsert_user(user_id, payload)
        except Exception as exc:
            if "UNIQUE constraint failed: users.handle" in str(exc):
                raise HTTPException(status_code=409, detail="handle already exists") from exc
            raise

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
    def list_nodes(story_id: str, parent_id: str | None = Query(default=None), ranking: RankingMode = Query(default="hot")) -> list[dict]:
        if not repository.get_story(story_id):
            raise HTTPException(status_code=404, detail="story not found")
        return repository.list_nodes(story_id, parent_id, ranking)

    @app.post("/api/v1/stories/{story_id}/nodes", response_model=NodeOut, status_code=status.HTTP_201_CREATED)
    def create_node(story_id: str, payload: NodeCreate) -> dict:
        try:
            return repository.create_node(story_id, payload)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409 if "already exists" in str(exc) else 400, detail=str(exc)) from exc

    @app.get("/api/v1/nodes/{node_id}", response_model=NodeOut)
    def get_node(node_id: str) -> dict:
        node = repository.get_node(node_id)
        if not node:
            raise HTTPException(status_code=404, detail="node not found")
        return node

    @app.get("/api/v1/nodes/{node_id}/lineage", response_model=LineageOut)
    def get_lineage(node_id: str) -> dict:
        lineage = repository.lineage(node_id)
        if not lineage:
            raise HTTPException(status_code=404, detail="node not found")
        return lineage

    @app.put("/api/v1/nodes/{node_id}/reactions/like", response_model=NodeOut)
    def like_node(node_id: str, payload: ReactionIn) -> dict:
        try:
            return repository.set_like(node_id, payload.user_id, True)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/v1/nodes/{node_id}/reactions/like", response_model=NodeOut)
    def unlike_node(node_id: str, payload: ReactionIn) -> dict:
        try:
            return repository.set_like(node_id, payload.user_id, False)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/events", status_code=status.HTTP_202_ACCEPTED)
    def record_event(payload: EventIn) -> dict:
        try:
            return repository.record_event(payload)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app


app = create_app()
