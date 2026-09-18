"""What an account is, and what it is allowed to do.

Both answers are the server's, and the reason for sending them is that the client stops deriving
them from an `emailVerified` boolean. So these tests hold the contract from two ends: the states
and the four audited capability names, and - the one that actually matters - that the capability an
account is handed agrees with what the endpoint does when it is called anyway.

The gate is on by default here, because that is the deployment where the distinction exists.
`test_a_deployment_that_does_not_ask_for_confirmation_lets_the_same_account_publish` covers the
other one, where it deliberately does not.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.capabilities import CAPABILITY_NAMES, account_state_for, capabilities_for

PASSWORD = "a-long-enough-password"
ADDRESS = "writer@example.com"
NEW_STORY = {"id": "a-new-story", "title": "A new story", "subtitle": "", "description": "", "tags": []}
BRANCH = {"parent_id": "station", "title": "冲进雨里", "choice_label": "追出去", "body": "你越过安全线追了出去。", "kind": "community"}


class SpyMailer:
    """Stands in for the transport, and remembers the link it was asked to deliver."""

    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send_verification(self, to: str, link: str) -> None:
        self.sent.append((to, link))

    def token_for(self, to: str) -> str:
        for recipient, link in reversed(self.sent):
            if recipient == to:
                return link.partition("verify=")[2]
        raise AssertionError(f"no verification mail was sent to {to}")


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "capabilities-test-secret")
    monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", "off")
    monkeypatch.setenv("BRANCHVERSE_PUBLIC_URL", "https://stories.example.com")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")

    def factory(*, require_verified: str = "1"):
        monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", require_verified)
        app = create_app(tmp_path / "capabilities.db", seed=True)
        mailer = SpyMailer()
        app.state.mailer = mailer
        app.state.verification.mailer = mailer
        return app, mailer

    return factory


def register(client: TestClient, *, handle: str = "writer", email: str | None = ADDRESS):
    return client.post("/api/v1/auth/register", json={
        "handle": handle, "display_name": "Writer", "password": PASSWORD, "email": email,
    })


def test_a_new_account_is_told_it_is_waiting_for_confirmation(site):
    app, _ = site()

    with TestClient(app) as client:
        created = register(client)

    body = created.json()
    assert created.status_code == 201, created.text
    assert body["account_state"] == "verification-pending"
    assert body["capabilities"]["can_like"] is True
    assert body["capabilities"]["can_publish_route"] is False
    assert body["capabilities"]["can_derive_story"] is False
    assert body["capabilities"]["can_create_original_story"] is False


def test_confirming_the_address_makes_the_account_active_everywhere_it_is_asked(site):
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        confirmed = client.post("/api/v1/auth/verify", json={"token": mailer.token_for(ADDRESS)})
        current = client.get("/api/v1/auth/me")

    assert confirmed.status_code == 200, confirmed.text
    for body in (confirmed.json(), current.json()):
        assert body["account_state"] == "active"
        assert body["capabilities"]["can_publish_route"] is True
        assert body["capabilities"]["can_derive_story"] is True


def test_the_capability_set_is_exactly_the_four_audited_names(site):
    """`can_create_story` was two abilities wearing one name. It is not coming back, and a client
    that branched on it would be branching on nothing."""
    app, _ = site()

    with TestClient(app) as client:
        body = register(client).json()

    assert set(body["capabilities"]) == set(CAPABILITY_NAMES)
    assert "can_create_story" not in body["capabilities"]


def test_an_anonymous_request_is_refused_rather_than_described(site):
    """There is no guest account to describe: the answer is 401, not a body full of false."""
    app, _ = site()

    with TestClient(app) as client:
        refused = client.get("/api/v1/auth/me")

    assert refused.status_code == 401
    assert "capabilities" not in refused.json()


def test_the_capability_agrees_with_the_endpoints_that_enforce_it(site):
    """The point of sending `can_publish_route` is that the frontend stops recomputing it. That is
    only safe while it says the same thing the endpoint does - so both are asked the same question
    here, in the same breath."""
    app, _ = site()

    with TestClient(app) as client:
        unconfirmed = register(client).json()
        refused_branch = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)
        refused_story = client.post("/api/v1/stories", json=NEW_STORY)

    assert unconfirmed["capabilities"]["can_publish_route"] is False
    assert refused_branch.status_code == 403
    assert refused_story.status_code == 403
    assert refused_branch.json()["code"] == refused_story.json()["code"] == "EMAIL_NOT_VERIFIED"


def test_the_same_write_is_allowed_once_the_capability_says_so(site):
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for(ADDRESS)})
        allowed = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)

    assert allowed.status_code == 201, allowed.text


def test_a_deployment_that_does_not_ask_for_confirmation_lets_the_same_account_publish(site):
    """The state is about the account; the capability is about what this deployment will accept.

    They come apart exactly here, and deliberately: the account is still waiting for an address it
    was never asked for, while the endpoint that would refuse it is switched off. A capability that
    reported `false` to match a table instead of the endpoint would hide a button that works.
    """
    app, _ = site(require_verified="0")

    with TestClient(app) as client:
        body = register(client).json()
        published = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)

    assert body["account_state"] == "verification-pending"
    assert body["capabilities"]["can_publish_route"] is True
    assert published.status_code == 201, published.text


def test_an_account_with_no_address_is_active_and_may_publish(site):
    """Accounts that predate email registration are not "waiting" for anything: there is nothing
    for them to confirm, and calling them pending would demand the impossible."""
    app, _ = site(require_verified="0")

    with TestClient(app) as client:
        body = register(client, handle="legacy", email=None).json()
        published = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)

    assert body["account_state"] == "active"
    assert body["capabilities"]["can_publish_route"] is True
    assert published.status_code == 201, published.text


def test_a_guest_asked_directly_can_do_nothing_at_all(site):
    app, _ = site()

    assert account_state_for(None) == "guest"
    assert capabilities_for(None, app.state.settings) == dict.fromkeys(CAPABILITY_NAMES, False)


def test_creating_an_original_story_is_not_gated_on_the_creator_capability_yet(site):
    """A known gap, pinned rather than described.

    `can_create_original_story` is false for everyone, because there is no grant table to read
    until the Creator slice lands - while `POST /stories` is still open to any confirmed account.
    The two close together in that slice (docs/creator-system-v0.11.md, Slice 1), and this test is
    written to fail on the day they do, so the change cannot happen by accident and unremarked.
    """
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for(ADDRESS)})
        created = client.post("/api/v1/stories", json=NEW_STORY)
        me = client.get("/api/v1/auth/me").json()

    assert me["capabilities"]["can_create_original_story"] is False
    assert created.status_code == 201, created.text
