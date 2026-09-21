from fastapi import APIRouter, Depends, Request, status

from ..client_ip import resolve_client_ip
from ..errors import TooManyRequests
from ..schemas import EventIn, NodeOut
from .dependencies import current_user, optional_user, viewer_id

router = APIRouter(prefix="/api/v1", tags=["interactions"])


def _enforce_events_budget(request: Request) -> None:
    """Spend one unit of this client's event-reporting budget, or refuse.

    The endpoint is anonymous, so the client address is the only key there is. The reader UI
    treats telemetry as best-effort and swallows failures, so a 429 here never breaks reading -
    it only stops a loop from inflating play counts or filling the events table.
    """
    settings = request.app.state.settings
    client = resolve_client_ip(
        request, trust_proxy=settings.trust_proxy, behind_cloudflare=settings.behind_cloudflare
    )
    decision = request.app.state.events_limiter.check(f"events:{client}")
    if not decision.allowed:
        raise TooManyRequests(
            "too many events reported, try again later",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


@router.put("/nodes/{node_id}/reactions/like", response_model=NodeOut)
def like(node_id: str, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.interactions.set_like(node_id, user["id"], True)


@router.delete("/nodes/{node_id}/reactions/like", response_model=NodeOut)
def unlike(node_id: str, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.interactions.set_like(node_id, user["id"], False)


@router.post("/events", status_code=status.HTTP_202_ACCEPTED)
def record_event(payload: EventIn, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    """Accept one client-observed event.

    Idempotent on `EventIn.event_id`. A page that retries after a lost response is answered 202
    again and the replay is stored nowhere: the dedup is the partial unique index
    `events_event_id_unique`, not a set in this process, so it also holds across workers, across
    restarts and for a request that arrives twice at once. The response says which happened
    (`deduplicated`), but the status does not distinguish them - a duplicate event is not a
    failure the reader's page should have to handle, and telemetry is already best-effort here.
    """
    _enforce_events_budget(request)
    return request.app.state.interactions.record_event(payload, viewer_id(user))
