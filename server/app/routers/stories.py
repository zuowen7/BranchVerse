from fastapi import APIRouter, Depends, Header, Query, Request, status

from ..errors import Forbidden, TooManyRequests
from ..schemas import LineageOut, NodeCreate, NodeOut, RankingMode, StoryCreate, StoryOut
from .dependencies import current_user, optional_user, viewer_id

router = APIRouter(prefix="/api/v1", tags=["stories"])


def _require_verified_email(request: Request, user: dict) -> None:
    """Refuse a publication from an account whose address is not confirmed yet.

    Only the writes wait. Reading is the primary act on this platform and needs no identity at
    all, so this gate sits on publishing a route and creating a story - the two actions that put
    something in front of other people.

    An account with no address at all is let through. Those are the accounts that predate email
    registration, and there is nothing they could confirm: requiring one would strand every
    existing author on the day this shipped, and the addresses the gate exists to check are the
    ones collected at registration since.

    With BRANCHVERSE_REQUIRE_VERIFIED_EMAIL off this is inert, which is how local development and
    a fresh clone work with no mail account anywhere.
    """
    if not request.app.state.settings.require_verified_email:
        return
    if user.get("email") is None:
        return
    if user.get("email_verified_at") is not None:
        return
    raise Forbidden(
        "confirm your email address before publishing: check your inbox, or ask for a new link",
        code="EMAIL_NOT_VERIFIED",
    )


def _enforce_publish_budget(request: Request, user: dict) -> None:
    """Spend one unit of this account's publishing budget, or refuse.

    Runs before any write, so a refused request never reaches the database. Keyed by account
    rather than address on purpose: the gap was a signed-in account publishing in a loop, and
    an address key would punish everyone behind one NAT. Both write endpoints spend the same
    budget, so neither can be used to dodge the other.
    """
    decision = request.app.state.publish_limiter.check(user["id"])
    if not decision.allowed:
        raise TooManyRequests(
            "too many routes published, try again later",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


@router.get("/stories", response_model=list[StoryOut])
def list_stories(request: Request, user: dict | None = Depends(optional_user)) -> list[dict]:
    return request.app.state.stories.list_stories(viewer_id(user))


@router.post("/stories", response_model=StoryOut, status_code=status.HTTP_201_CREATED)
def create_story(payload: StoryCreate, request: Request, user: dict = Depends(current_user)) -> dict:
    _require_verified_email(request, user)
    _enforce_publish_budget(request, user)
    return request.app.state.stories.create_story(payload, user["id"])


@router.get("/stories/{story_id}", response_model=StoryOut)
def get_story(story_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.get_story(story_id, viewer_id(user))


@router.get("/stories/{story_id}/nodes", response_model=list[NodeOut])
def list_nodes(story_id: str, request: Request, parent_id: str | None = Query(default=None), ranking: RankingMode = Query(default="hot"), user: dict | None = Depends(optional_user)) -> list[dict]:
    return request.app.state.stories.list_nodes(story_id, parent_id, ranking, viewer_id(user))


@router.post("/stories/{story_id}/nodes", response_model=NodeOut, status_code=status.HTTP_201_CREATED)
def create_node(story_id: str, payload: NodeCreate, request: Request, idempotency_key: str | None = Header(default=None), user: dict = Depends(current_user)) -> dict:
    _require_verified_email(request, user)
    _enforce_publish_budget(request, user)
    return request.app.state.stories.create_node(story_id, payload, user["id"], idempotency_key)


@router.get("/nodes/{node_id}", response_model=NodeOut)
def get_node(node_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.get_node(node_id, viewer_id(user))


@router.get("/nodes/{node_id}/lineage", response_model=LineageOut)
def get_lineage(node_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.lineage(node_id, viewer_id(user))
