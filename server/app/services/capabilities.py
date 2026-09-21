"""What an account is, and what that lets it do - decided once, in one place.

Two answers live here because they are one decision seen from two sides: the state the account is
in, and what the state permits. The frontend renders those answers instead of deriving them, which
is the whole reason for sending them: the day a role, a suspension or a moderation rule arrives,
none of them is something an `emailVerified` boolean can express, and a client that inferred
permissions from one would be wrong in a way nobody notices until somebody publishes what they
should not have been able to.

`can_publish_route` is deliberately not spelled "the address is confirmed". On a deployment that
does not require confirmation - local development, CI, a fresh clone - an unconfirmed account
publishes perfectly well, and a capability that disagreed with the endpoint enforcing it would be
a second, quieter rule. So the capability and the endpoint call the same predicate below.

The capability names are part of the API. They are also the audited ones: `can_create_story` was
two different abilities wearing one name, and is not coming back. See
docs/architecture-audit-2026-09-18.md section 1.1.
"""

from __future__ import annotations

from ..config import Settings
from ..schemas import AccountState

# Pinned by tests in both languages: the frontend branches on these keys.
CAPABILITY_NAMES = (
    "can_like",
    "can_publish_route",
    "can_derive_story",
    "can_create_original_story",
)


def account_state_for(user: dict | None) -> AccountState:
    """Which of the three states this account is in.

    An account with no address at all counts as active. Those predate email registration, there is
    nothing for them to confirm, and calling them pending would demand something they cannot do -
    which is also why they publish today (see `may_publish_routes`).
    """
    if user is None:
        return "guest"
    if user.get("email") is None:
        return "active"
    return "active" if user.get("email_verified_at") is not None else "verification-pending"


def may_publish_routes(user: dict | None, settings: Settings) -> bool:
    """May this account put something in front of other people?

    The predicate behind `POST /stories` and `POST /stories/{id}/nodes`, and behind the capability
    those endpoints answer to. An account with no address is let through for the same reason it is
    called active: there is nothing it could confirm, and requiring an address would have stranded
    every author who predates the requirement.
    """
    if user is None:
        return False
    if not settings.require_verified_email:
        return True
    if user.get("email") is None:
        return True
    return user.get("email_verified_at") is not None


def capabilities_for(user: dict | None, settings: Settings, *, is_creator: bool = False) -> dict[str, bool]:
    """Every capability, for every caller, including the guest.

    `is_creator` is passed in rather than looked up here, because this module answers "what does
    this state permit" and holds no database. The caller that owns the grant table reads it and
    hands the answer over; that a Creator *is* a grant and not an account state is the reason the
    parameter exists at all (docs/creator-system-v0.11.md section 3).

    `can_create_original_story` is `is_creator AND may_write`, not `is_creator` alone. The endpoint
    it describes refuses an unconfirmed account before it ever asks about the grant, so a capability
    that said true in that case would be telling the frontend to show a button that cannot work -
    which is exactly the drift this module exists to prevent. See `may_publish_routes`.

    `can_derive_story` is the same predicate as `can_publish_route` because they are the same
    account requirement: an active member may continue inside a Story and may open a Variant of one.
    The two names stay separate because the Story-level policies behind them are independent.
    """
    state = account_state_for(user)
    may_write = may_publish_routes(user, settings)
    return {
        "can_like": state != "guest",
        "can_publish_route": may_write,
        "can_derive_story": may_write,
        "can_create_original_story": bool(is_creator) and may_write,
    }
