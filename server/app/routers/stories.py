from fastapi import APIRouter, Depends, Header, Query, Request, status

from ..errors import Forbidden, TooManyRequests
from ..schemas import (
    BranchPolicyIn,
    CreatorMeOut,
    DerivationPolicyIn,
    LineageOut,
    NodeCreate,
    NodeOut,
    OriginalStoryCreate,
    RankingMode,
    ReaderOut,
    StoryDeriveIn,
    StoryLineageOut,
    StoryOut,
    StoryPatchIn,
)
from ..services.capabilities import account_state_for, capabilities_for, may_publish_routes
from ..services.creator import CreatorService
from .dependencies import current_user, optional_user, viewer_id

router = APIRouter(prefix="/api/v1", tags=["stories"])


def _creator_service(request: Request) -> CreatorService:
    """The grant policy, built from the repository the application already holds.

    Constructed per request rather than stored on `app.state`: it owns no state of its own, and the
    only thing that would be cached is a grant that can be revoked between two requests.
    """
    return CreatorService(request.app.state.repository)


def _require_publish_capability(request: Request, user: dict) -> None:
    """Refuse a publication from an account that may not publish yet.

    The decision is `may_publish_routes` - the same predicate the `can_publish_route` capability is
    built from - so the button a reader is shown and the door the server opens cannot drift apart.
    See app/services/capabilities.py for why an account with no address at all is let through, and
    why an unconfirmed one is let through on a deployment that does not ask for confirmation.

    With BRANCHVERSE_REQUIRE_VERIFIED_EMAIL off this is inert, which is how local development and
    a fresh clone work with no mail account anywhere.
    """
    if may_publish_routes(user, request.app.state.settings):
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


def _require_creator(request: Request, user: dict) -> None:
    """Refuse a new Original Story from an account without an open creator grant.

    Ordered after `_require_publish_capability` on purpose: "confirm your address" is something the
    caller can act on, while "you are not a Creator" is not, so an account that fails both is told
    the one it can fix. The predicate is the same one behind the `can_create_original_story`
    capability, so what the frontend was told and what this door does cannot disagree.
    """
    if _creator_service(request).is_creator(user["id"]):
        return
    raise Forbidden(
        "creating a new story requires an active creator grant",
        code="CREATOR_REQUIRED",
    )


@router.get("/stories", response_model=list[StoryOut])
def list_stories(request: Request, user: dict | None = Depends(optional_user)) -> list[dict]:
    return request.app.state.stories.list_stories(viewer_id(user))


@router.get("/studio/stories", response_model=list[StoryOut])
def list_owned_stories(request: Request, user: dict = Depends(current_user)) -> list[dict]:
    """Every Story this account owns, drafts and archived ones included - the Studio list."""
    return request.app.state.stories.list_owned_stories(user["id"])


@router.get("/creator/me", response_model=CreatorMeOut)
def creator_me(request: Request, user: dict = Depends(current_user)) -> dict:
    """Whether this account may start a new Original Story, and the grant that decides it.

    Grouped with the authoring surface rather than in a router of its own: it is the identity side
    of the same question `POST /stories` answers, and a client deciding whether to offer that button
    needs both from one place. No address and no session data is part of the answer.
    """
    grant = _creator_service(request).active_grant(user["id"])
    return {
        "user_id": user["id"],
        "handle": user["handle"],
        "is_creator": grant is not None,
        "account_state": account_state_for(user),
        "capabilities": capabilities_for(user, request.app.state.settings, is_creator=grant is not None),
        "grant": grant,
    }


@router.post("/stories", response_model=StoryOut, status_code=status.HTTP_201_CREATED)
def create_story(payload: OriginalStoryCreate, request: Request, user: dict = Depends(current_user)) -> dict:
    """Start an Original Story.

    Creator only, and it begins as a draft: nothing here puts a Story in front of a reader. The id
    is generated by the server, so the request body has none to send.
    """
    _require_publish_capability(request, user)
    _require_creator(request, user)
    _enforce_publish_budget(request, user)
    return request.app.state.stories.create_original_story(payload, user["id"])


@router.get("/stories/{story_id}", response_model=StoryOut)
def get_story(story_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.get_story(story_id, viewer_id(user))


@router.patch("/stories/{story_id}", response_model=StoryOut)
def update_story(story_id: str, payload: StoryPatchIn, request: Request, user: dict = Depends(current_user)) -> dict:
    """Owner-only metadata edit. Lifecycle and derivation fields are not in the body's vocabulary."""
    return request.app.state.stories.update_story_metadata(story_id, payload, user["id"])


@router.post("/stories/{story_id}/publish", response_model=StoryOut)
def publish_story(story_id: str, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.stories.publish_story(story_id, user["id"])


@router.post("/stories/{story_id}/archive", response_model=StoryOut)
def archive_story(story_id: str, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.stories.archive_story(story_id, user["id"])


@router.patch("/stories/{story_id}/branch-policy", response_model=StoryOut)
def set_branch_policy(story_id: str, payload: BranchPolicyIn, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.stories.set_branch_policy(story_id, payload, user["id"])


@router.patch("/stories/{story_id}/derivation-policy", response_model=StoryOut)
def set_derivation_policy(story_id: str, payload: DerivationPolicyIn, request: Request, user: dict = Depends(current_user)) -> dict:
    return request.app.state.stories.set_derivation_policy(story_id, payload, user["id"])


@router.get("/stories/{story_id}/lineage", response_model=StoryLineageOut)
def story_lineage(story_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.story_lineage(story_id, viewer_id(user))


@router.post("/stories/{story_id}/derive", response_model=StoryOut, status_code=status.HTTP_201_CREATED)
def derive_story(story_id: str, payload: StoryDeriveIn, request: Request, user: dict = Depends(current_user)) -> dict:
    """Open a Variant Story from a node of an existing one.

    An active member may do this without a creator grant - that is the whole point of separating
    "start a Story from nothing" from "take an existing line somewhere else" - and the Story-level
    permissions are checked in the service, against the source Story and the source node.

    It spends the same publishing budget as the other two write paths, so neither endpoint can be
    used to dodge the other's throttle.
    """
    _require_publish_capability(request, user)
    _enforce_publish_budget(request, user)
    return request.app.state.stories.derive_variant_story(story_id, payload, user["id"])


@router.get("/stories/{story_id}/reader/{node_id}", response_model=ReaderOut)
def reader(story_id: str, node_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.reader(story_id, node_id, viewer_id(user))


@router.get("/stories/{story_id}/nodes", response_model=list[NodeOut])
def list_nodes(story_id: str, request: Request, parent_id: str | None = Query(default=None), ranking: RankingMode = Query(default="hot"), user: dict | None = Depends(optional_user)) -> list[dict]:
    return request.app.state.stories.list_nodes(story_id, parent_id, ranking, viewer_id(user))


@router.post("/stories/{story_id}/nodes", response_model=NodeOut, status_code=status.HTTP_201_CREATED)
def create_node(story_id: str, payload: NodeCreate, request: Request, idempotency_key: str | None = Header(default=None), user: dict = Depends(current_user)) -> dict:
    _require_publish_capability(request, user)
    _enforce_publish_budget(request, user)
    return request.app.state.stories.create_node(story_id, payload, user["id"], idempotency_key)


@router.get("/nodes/{node_id}", response_model=NodeOut)
def get_node(node_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.get_node(node_id, viewer_id(user))


@router.get("/nodes/{node_id}/lineage", response_model=LineageOut)
def get_lineage(node_id: str, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.stories.lineage(node_id, viewer_id(user))
