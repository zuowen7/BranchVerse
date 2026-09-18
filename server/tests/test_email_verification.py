"""Mail delivery and the email verification flow.

Two things are being held down here. The mailer contract, because a transport that silently
sends nothing looks exactly like one that works. And the flow's promises: a resend that reveals
nothing about who has an account, a link that works exactly once, and a gate that stops
publishing without stopping reading.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import ConfigurationError, load_settings
from app.mailer import MailDeliveryError, ResendMailer, verification_link
from app.main import create_app

REGISTRATION = {"handle": "writer", "display_name": "Writer", "bio": "", "password": "a-long-enough-password"}
STORY = {"id": "new-story", "title": "A new story", "subtitle": "", "description": "", "tags": []}
BRANCH = {"parent_id": "station", "title": "冲进雨里", "choice_label": "追出去", "body": "你越过安全线追了出去。", "kind": "community"}


class SpyMailer:
    """Stands in for a transport, and remembers what it was asked to deliver."""

    def __init__(self):
        self.sent: list[tuple[str, str]] = []
        self.fail = False

    def send_verification(self, to: str, link: str) -> None:
        if self.fail:
            raise MailDeliveryError("the provider is down")
        self.sent.append((to, link))

    def token_for(self, to: str) -> str:
        for recipient, link in reversed(self.sent):
            if recipient == to:
                return link.partition("verify=")[2]
        raise AssertionError(f"no verification mail was sent to {to}")

    def last_token(self) -> str:
        return self.sent[-1][1].partition("verify=")[2]


@pytest.fixture
def site(tmp_path, monkeypatch):
    """An app whose mail never leaves the process, with the gate on by default."""
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "email-verification-test-secret")
    monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", "off")
    monkeypatch.setenv("BRANCHVERSE_PUBLIC_URL", "https://stories.example.com")
    # Off unless a test asks for it: the throttle has its own file, and a test that has to count
    # requests to stay under an unrelated budget is testing two things at once.
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")

    def factory(*, require_verified="1", fail_mail=False, **env):
        monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", require_verified)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        app = create_app(tmp_path / "email.db", seed=True)
        mailer = SpyMailer()
        mailer.fail = fail_mail
        app.state.mailer = mailer
        app.state.verification.mailer = mailer
        return app, mailer

    return factory


def register(client: TestClient, handle="writer", email="writer@example.com", password="a-long-enough-password"):
    return client.post("/api/v1/auth/register", json={**REGISTRATION, "handle": handle, "email": email, "password": password})


# --- the mailer contract -------------------------------------------------------------------


class FakeResponse:
    def __init__(self, status_code=200, text="{}"):
        self.status_code = status_code
        self.text = text


def test_the_resend_mailer_posts_the_provider_contract():
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse()

    ResendMailer(api_key="re-key", sender="BranchVerse <hi@example.com>", post=post).send_verification(
        "reader@example.com", "https://stories.example.com/?verify=abc"
    )

    url, kwargs = calls[0]
    assert url == "https://api.resend.com/emails"
    assert kwargs["headers"]["Authorization"] == "Bearer re-key"
    assert kwargs["json"]["from"] == "BranchVerse <hi@example.com>"
    assert kwargs["json"]["to"] == ["reader@example.com"]
    # The link has to be in the body, or the mail arrives with nothing to click.
    assert "https://stories.example.com/?verify=abc" in kwargs["json"]["text"]


def test_a_refused_send_is_an_error_the_caller_can_see():
    """A silent failure here means every account is unverifiable and nobody finds out."""
    with pytest.raises(MailDeliveryError):
        ResendMailer(api_key="re-key", sender="hi@example.com", post=lambda *a, **k: FakeResponse(403, "domain not verified")).send_verification("reader@example.com", "link")


def test_an_unreachable_provider_is_an_error_rather_than_a_clean_send():
    def post(*args, **kwargs):
        raise OSError("connection reset")

    with pytest.raises(MailDeliveryError):
        ResendMailer(api_key="re-key", sender="hi@example.com", post=post).send_verification("reader@example.com", "link")


@pytest.mark.parametrize("public_url", ["https://stories.example.com", "https://stories.example.com/"])
def test_the_link_is_a_single_page_url_carrying_the_token(public_url):
    link = verification_link(public_url, "tok123")

    assert link == "https://stories.example.com/?mode=community&verify=tok123"
    assert "//?mode" not in link


# --- registering with an address -----------------------------------------------------------


def test_a_registration_with_an_address_sends_one_link_and_starts_unconfirmed(site):
    app, mailer = site()

    with TestClient(app) as client:
        created = register(client)

    assert created.status_code == 201, created.text
    assert created.json()["email"] == "writer@example.com"
    assert created.json()["email_verified"] is False
    assert [recipient for recipient, _ in mailer.sent] == ["writer@example.com"]
    assert "https://stories.example.com/?mode=community&verify=" in mailer.sent[0][1]


def test_the_stored_address_is_normalised(site):
    """Two spellings of one address must not become two accounts."""
    app, mailer = site()

    with TestClient(app) as client:
        created = register(client, email="  Writer@Example.COM  ")

    assert created.json()["email"] == "writer@example.com"
    assert mailer.sent[0][0] == "writer@example.com"


def test_one_address_cannot_hold_two_accounts(site):
    app, _ = site()

    with TestClient(app) as client:
        assert register(client, handle="first").status_code == 201
        second = register(client, handle="second")

    assert second.status_code == 409
    assert second.json()["code"] == "REGISTER_EMAIL_TAKEN"


def test_a_mail_outage_does_not_lose_the_account(site):
    """The account is real; the reader recovers through the resend endpoint."""
    app, _ = site(fail_mail=True)

    with TestClient(app) as client:
        created = register(client)
        session = client.get("/api/v1/auth/me")

    assert created.status_code == 201
    assert session.status_code == 200
    assert session.json()["handle"] == "writer"


def test_an_address_is_required_when_the_deployment_asks_for_one(site):
    app, mailer = site(require_verified="1")

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/register", json=REGISTRATION)
        still_refused = client.get("/api/v1/auth/me")

    assert refused.status_code == 400
    assert refused.json()["code"] == "REGISTER_EMAIL_REQUIRED"
    # Refused before the account exists: an account that can never publish is a dead end.
    assert still_refused.status_code == 401
    assert mailer.sent == []


def test_an_address_is_optional_when_the_deployment_does_not(site):
    """Local development registers and publishes with no mail account anywhere."""
    app, mailer = site(require_verified="0")

    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json=REGISTRATION)
        published = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)

    assert created.status_code == 201
    assert created.json()["email"] is None
    assert published.status_code == 201
    assert mailer.sent == []


# --- the resend endpoint -------------------------------------------------------------------


@pytest.mark.parametrize("address", ["writer@example.com", "nobody@example.com"])
def test_a_resend_answers_the_same_thing_whoever_asks(site, address):
    """The endpoint must not become a way to ask "does this person have an account here?"."""
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        mailer.sent.clear()
        answer = client.post("/api/v1/auth/request-verify-token", json={"email": address})

    assert answer.status_code == 202
    assert answer.content == b""


def test_a_resend_sends_a_new_link_to_a_known_unconfirmed_account(site):
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        first = mailer.token_for("writer@example.com")
        client.post("/api/v1/auth/request-verify-token", json={"email": "writer@example.com"})

    second = mailer.token_for("writer@example.com")
    assert second != first


def test_resending_retires_the_previous_link(site):
    """One outstanding link per address: an older link must stop working."""
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        stale = mailer.token_for("writer@example.com")
        client.post("/api/v1/auth/request-verify-token", json={"email": "writer@example.com"})
        clicked_stale = client.post("/api/v1/auth/verify", json={"token": stale})
        clicked_fresh = client.post("/api/v1/auth/verify", json={"token": mailer.token_for("writer@example.com")})

    assert clicked_stale.status_code == 400
    # "Already confirmed" rather than "bad token": an older link is retired the same way a spent
    # one is, and the reader is told the same useful thing - this link is finished, ask for
    # another. Splitting the two would mean recording why each token was closed.
    assert clicked_stale.json()["code"] == "VERIFY_ALREADY_VERIFIED"
    assert clicked_fresh.status_code == 200, clicked_fresh.text


def test_a_resend_for_a_confirmed_address_sends_nothing(site):
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for("writer@example.com")})
        mailer.sent.clear()
        answer = client.post("/api/v1/auth/request-verify-token", json={"email": "writer@example.com"})

    assert answer.status_code == 202
    assert mailer.sent == []


# --- spending a link -----------------------------------------------------------------------


def test_a_link_confirms_the_address_exactly_once(site):
    app, mailer = site()

    with TestClient(app) as client:
        created = register(client)
        token = mailer.token_for("writer@example.com")
        first = client.post("/api/v1/auth/verify", json={"token": token})
        second = client.post("/api/v1/auth/verify", json={"token": token})

    assert first.status_code == 200
    assert first.json()["email_verified"] is True
    assert first.json()["id"] == created.json()["id"]
    # Distinguishable from a wrong token, because a double-click is not an attack.
    assert second.status_code == 400
    assert second.json()["code"] == "VERIFY_ALREADY_VERIFIED"


def test_an_unknown_token_is_refused_with_its_own_code(site):
    app, _ = site()

    with TestClient(app) as client:
        refused = client.post("/api/v1/auth/verify", json={"token": "not-a-real-token"})

    assert refused.status_code == 400
    assert refused.json()["code"] == "VERIFY_BAD_TOKEN"


def test_an_expired_link_is_refused(site, tmp_path):
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        token = mailer.token_for("writer@example.com")
        # The mail arrived late, which is the ordinary way a link expires.
        with sqlite3.connect(tmp_path / "email.db") as conn:
            conn.execute("UPDATE email_tokens SET expires_at = '2000-01-01T00:00:00+00:00'")
        refused = client.post("/api/v1/auth/verify", json={"token": token})

    assert refused.status_code == 400
    assert refused.json()["code"] == "VERIFY_BAD_TOKEN"


def test_the_token_is_not_stored_anywhere(site, tmp_path):
    """A leaked backup must not hand over working links."""
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        token = mailer.token_for("writer@example.com")
        with sqlite3.connect(tmp_path / "email.db") as conn:
            stored = [row[0] for row in conn.execute("SELECT token_hash FROM email_tokens")]

    assert stored and token not in stored
    assert len(stored[0]) == 64  # sha256 hex


def test_a_link_cannot_confirm_an_address_it_was_not_issued_for(site, tmp_path):
    """Changing an address invalidates a link sent to the old one."""
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        token = mailer.token_for("writer@example.com")
        with sqlite3.connect(tmp_path / "email.db") as conn:
            conn.execute("UPDATE users SET email = 'moved@example.com' WHERE handle = 'writer'")
        refused = client.post("/api/v1/auth/verify", json={"token": token})

    assert refused.status_code == 400
    assert refused.json()["code"] == "VERIFY_BAD_TOKEN"


def test_the_session_reflects_a_confirmed_address_without_signing_in_again(site):
    app, mailer = site()

    with TestClient(app) as client:
        register(client)
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for("writer@example.com")})
        session = client.get("/api/v1/auth/me")

    assert session.json()["email_verified"] is True


def test_a_stranger_confirming_an_address_does_not_gain_that_session(site):
    """Following a link is not signing in as the account it belongs to."""
    app, mailer = site()

    with TestClient(app) as owner:
        register(owner)
        token = mailer.token_for("writer@example.com")

    with TestClient(app) as stranger:
        confirmed = stranger.post("/api/v1/auth/verify", json={"token": token})
        session = stranger.get("/api/v1/auth/me")

    assert confirmed.status_code == 200
    assert session.status_code == 401


# --- what the gate does and does not stop ---------------------------------------------------


def test_an_unconfirmed_account_can_read_but_not_publish(site):
    app, _ = site(require_verified="1")

    with TestClient(app) as client:
        register(client)
        reading = client.get("/api/v1/stories")
        node = client.get("/api/v1/nodes/ask-stay")
        branch = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)
        story = client.post("/api/v1/stories", json=STORY)

    assert reading.status_code == 200 and reading.json()
    assert node.status_code == 200
    assert branch.status_code == 403
    assert branch.json()["code"] == "EMAIL_NOT_VERIFIED"
    assert story.status_code == 403
    assert story.json()["code"] == "EMAIL_NOT_VERIFIED"


def test_a_confirmed_account_publishes(site):
    app, mailer = site(require_verified="1")

    with TestClient(app) as client:
        register(client)
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for("writer@example.com")})
        branch = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)

    assert branch.status_code == 201, branch.text
    assert branch.json()["author_id"]


def test_a_refused_publication_does_not_spend_the_publishing_budget(site):
    """The gate runs before the throttle, so a refusal costs the reader nothing."""
    app, mailer = site(require_verified="1", BRANCHVERSE_PUBLISH_RATE_LIMIT_ATTEMPTS="1")

    with TestClient(app) as client:
        register(client)
        refused = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)
        client.post("/api/v1/auth/verify", json={"token": mailer.token_for("writer@example.com")})
        allowed = client.post("/api/v1/stories/last-train/nodes", json=BRANCH)

    assert refused.status_code == 403
    assert allowed.status_code == 201, allowed.text


def test_an_account_that_predates_email_registration_is_not_locked_out(site, tmp_path):
    """A v0.5 account has no address, and there is nothing it could confirm.

    Requiring one would strand every existing author on the day the gate shipped. What the gate
    asks is whether a *collected* address is still unconfirmed - not whether one exists.

    The account is made the ordinary way and then given a legacy row's shape, which is what the
    migration leaves behind: correct password, no address.
    """
    app, _ = site(require_verified="0")

    with TestClient(app) as client:
        assert register(client, handle="old", email="old@example.com").status_code == 201
        assert client.post("/api/v1/stories/last-train/nodes", json=BRANCH).status_code == 201
        with sqlite3.connect(tmp_path / "email.db") as conn:
            conn.execute("UPDATE users SET email = NULL, email_verified_at = NULL WHERE handle = 'old'")
        # The same deployment with the gate on, as a real HTTPS one would be.
        app.state.settings = replace(app.state.settings, require_verified_email=True)
        session = client.post("/api/v1/auth/login", json={"identifier": "old", "password": "a-long-enough-password"})
        published = client.post("/api/v1/stories/last-train/nodes", json={**BRANCH, "title": "继续"})

    assert session.status_code == 200
    assert session.json()["email"] is None and session.json()["email_verified"] is False
    assert published.status_code == 201, published.text


# --- configuration --------------------------------------------------------------------------


def test_a_secure_deployment_without_a_mail_credential_refuses_to_start(tmp_path, monkeypatch):
    """Otherwise registration succeeds, no mail arrives, and nothing is ever verifiable."""
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "1")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "a-long-random-production-secret")
    monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", "0")
    monkeypatch.setenv("BRANCHVERSE_RESEND_API_KEY", "")

    with pytest.raises(ConfigurationError, match="RESEND_API_KEY"):
        create_app(tmp_path / "nomail.db", seed=False)


def test_a_secure_deployment_without_a_sender_refuses_to_start(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "1")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "a-long-random-production-secret")
    monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", "0")
    monkeypatch.setenv("BRANCHVERSE_RESEND_API_KEY", "re-key")
    monkeypatch.setenv("BRANCHVERSE_MAIL_FROM", "")

    with pytest.raises(ConfigurationError, match="MAIL_FROM"):
        create_app(tmp_path / "nofrom.db", seed=False)


def test_verification_can_be_turned_off_on_a_secure_deployment(tmp_path, monkeypatch):
    """The escape hatch is explicit, so it is a decision rather than a forgotten variable."""
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "1")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "a-long-random-production-secret")
    monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")

    settings = load_settings()

    assert settings.require_verified_email is False
    assert settings.resend_api_key == ""
