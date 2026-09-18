"""The account chain as one path, across the modules that hold it together.

Each piece has its own unit tests; these are the seams between them, which is where the failures
that unit tests cannot see live. Specifically:

- a refused publication must leave **nothing** behind - not a node, not a consumed idempotency key -
  because the reader is about to retry the same request once their address is confirmed. A key
  burned by a refusal would turn "try again after confirming" into "this key was already used for
  different content", which is both wrong and unexplainable to the person reading it.
- the capability the frontend is handed and the answer the endpoint gives must change at the same
  moment, since the frontend's whole reason for being told is to stop deciding for itself.

The tests walk the same order a reader does: register, be refused, confirm, publish, read.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "a-long-enough-password"
ADDRESS = "writer@example.com"
BRANCH = {
    "parent_id": "station", "title": "冲进雨里", "choice_label": "追出去",
    "body": "你越过安全线追了出去。", "kind": "community",
}
KEY = "attempt-key-from-an-interrupted-publish"


class SpyMailer:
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
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "account-flow-integration-secret")
    monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", "off")
    monkeypatch.setenv("BRANCHVERSE_PUBLIC_URL", "https://stories.example.com")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "1")
    app = create_app(tmp_path / "account-flow.db", seed=True)
    mailer = SpyMailer()
    app.state.mailer = mailer
    app.state.verification.mailer = mailer
    return app, mailer


def register(client: TestClient):
    return client.post("/api/v1/auth/register", json={
        "handle": "writer", "display_name": "Writer", "password": PASSWORD, "email": ADDRESS,
    })


def publish(client: TestClient, **overrides):
    return client.post(
        "/api/v1/stories/last-train/nodes",
        json={**BRANCH, **overrides},
        headers={"Idempotency-Key": KEY},
    )


def node_count(client: TestClient) -> int:
    return len(client.get("/api/v1/stories/last-train/nodes").json())


def test_a_publication_refused_for_an_unconfirmed_address_leaves_nothing_behind(site):
    """The reader is going to press the same button again after confirming. The refusal has to be
    about permission only - no node, and above all no idempotency key spent on an attempt that
    never happened."""
    app, _ = site

    with TestClient(app) as client:
        register(client)
        before = node_count(client)
        refused = publish(client)
        after = node_count(client)

    assert refused.status_code == 403
    assert refused.json()["code"] == "EMAIL_NOT_VERIFIED"
    assert after == before, "the refused publication created a node"


def test_the_same_key_still_publishes_once_the_address_is_confirmed(site):
    """The continuation of the test above, and the reason it matters: the key the composer
    generated before the interruption is the key it will send afterwards."""
    app, mailer = site

    with TestClient(app) as client:
        register(client)
        assert publish(client).status_code == 403

        confirmed = client.post("/api/v1/auth/verify", json={"token": mailer.token_for(ADDRESS)})
        accepted = publish(client)
        repeated = publish(client)

    assert confirmed.json()["capabilities"]["can_publish_route"] is True
    assert accepted.status_code == 201, accepted.text
    # The same key, sent twice, is one route: this is the property the outbox's retry depends on.
    assert repeated.status_code == 201
    assert repeated.json()["id"] == accepted.json()["id"]


def test_the_chain_from_registration_to_a_route_anyone_can_read(site):
    app, mailer = site

    with TestClient(app) as client:
        created = register(client)
        waiting = client.get("/api/v1/auth/me").json()
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for(ADDRESS)})
        active = client.get("/api/v1/auth/me").json()
        published = publish(client)
        client.cookies.clear()
        read = client.get(f"/api/v1/nodes/{published.json()['id']}")

    assert created.json()["account_state"] == "verification-pending"
    assert waiting["capabilities"]["can_publish_route"] is False
    assert active["account_state"] == "active"
    assert active["capabilities"]["can_publish_route"] is True
    assert published.status_code == 201
    # Reading is the primary act and needs no account at all.
    assert read.status_code == 200
    assert read.json()["body"] == BRANCH["body"]
    assert read.json()["kind"] == "community"


def test_the_address_that_was_confirmed_is_enough_to_sign_in_with_afterwards(site):
    """Three modules in one path: the identifier login, the verification that confirmed the
    address, and the capabilities that follow from it."""
    app, mailer = site

    with TestClient(app) as client:
        register(client)
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for(ADDRESS)})
        client.post("/api/v1/auth/logout")

        signed_in = client.post("/api/v1/auth/login", json={"identifier": ADDRESS, "password": PASSWORD})
        current = client.get("/api/v1/auth/me").json()

    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["account_state"] == "active"
    assert signed_in.json()["capabilities"]["can_publish_route"] is True
    assert current["capabilities"]["can_publish_route"] is True


def test_a_reader_with_no_account_is_refused_the_write_and_told_nothing_about_an_account(site):
    """The anonymous boundary of the same endpoint: 401 for the write, and the public reads beside
    it keep working, because reading is what this platform is for."""
    app, _ = site

    with TestClient(app) as client:
        refused = publish(client)
        catalog = client.get("/api/v1/stories")
        node = client.get("/api/v1/nodes/ask-stay")

    assert refused.status_code == 401
    assert "capabilities" not in refused.json()
    assert catalog.status_code == 200
    assert node.status_code == 200
