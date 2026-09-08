from fastapi import APIRouter, Depends, Request, status

from ..schemas import EventIn, NodeOut
from .dependencies import current_user, optional_user, viewer_id

router = APIRouter(prefix="/api/v1", tags=["interactions"])


@router.put("/nodes/{node_id}/reactions/like", response_model=NodeOut)
def like(node_id: str, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.interactions.set_like(node_id, user["id"], True)


@router.delete("/nodes/{node_id}/reactions/like", response_model=NodeOut)
def unlike(node_id: str, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.interactions.set_like(node_id, user["id"], False)


@router.post("/events", status_code=status.HTTP_202_ACCEPTED)
def record_event(payload: EventIn, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.interactions.record_event(payload, viewer_id(user))
