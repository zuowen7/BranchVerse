"""Password recovery: the request half that must reveal nothing, and the reset half that must.

Two properties are being held down here, and they pull in opposite directions.

The request endpoint has to answer the same way for an address that exists and one that does not,
because any difference turns it into a way for a stranger to ask "does this person have an account
here?". The reset endpoint has to be strict in every direction at once - the token must be the
right kind, unspent, unexpired, and issued for the address it is being spent against - because a
password reset is the one action that hands over an account.

The token table is shared with verification on purpose (docs/account-flow-v0.10.md §9.3), so the
purpose separation is a real boundary rather than a naming convention: `purpose` has to be what
stops a verification link from resetting a password, and this file is what proves it does.
"""

from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.mailer import MailDeliveryError

PASSWORD = "correct-horse-battery"
NEW_PASSWORD = "a-completely-new-password"


class SpyMailer:
    """Records what would have been delivered, and can refuse to deliver it."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail = False

    def send_verification(self, to: str, link: str) -> None:
        if self.fail:
            raise MailDeliveryError("the provider is down")
        self.sent.append((to, link))

    def send_password_reset(self, to: str, link: str) -> None:
        if self.fail:
            raise MailDeliveryError("the provider is down")
        self.sent.append((to, link))

    def token_for(self, to: str, *, parameter: str = "reset-password") -> str:
        for recipient, link in reversed(self.sent):
            if recipient == to:
                return link.partition(f"{parameter}=")[2]
        raise AssertionError(f"no mail was sent to {to}")

    @property
    def count(self) -> int:
        return len(self.sent)


def register(client: TestClient, handle: str, email: str | None, password: str = PASSWORD) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"handle": handle, "display_name": handle.title(), "password": password, "email": email},
    )
    assert response.status_code == 201, response.text
    return response.json()


def spy(client: TestClient) -> SpyMailer:
    """Put a recording transport in front of the real one, on both references to it.

    The service holds its own reference, and the router holds the app's: replacing only one leaves
    a test reading an empty list and concluding the mail was never sent.
    """
    mailer = SpyMailer()
    client.app.state.mailer = mailer
    client.app.state.verification.mailer = mailer
    return mailer


def reset(client: TestClient, token: str, password: str = NEW_PASSWORD):
    return client.post("/api/v1/auth/reset-password", json={"token": token, "password": password})


def request_reset(client: TestClient, email: str):
    return client.post("/api/v1/auth/request-password-reset", json={"email": email})


# --- the request half: no enumeration -------------------------------------------------------


def test_an_unknown_address_is_answered_exactly_like_a_known_one(client):
    """Same status, and no mail: the answer is not a channel about who exists."""
    register(client, "known", "known@example.com")
    mailer = spy(client)

    known = request_reset(client, "known@example.com")
    unknown = request_reset(client, "nobody@example.com")

    assert known.status_code == 202
    assert unknown.status_code == 202
    assert mailer.count == 1
    assert mailer.sent[0][0] == "known@example.com"


def test_an_account_without_an_address_is_not_a_reset_target(client):
    """A legacy account has no address to send to, and inventing one is forbidden."""
    register(client, "legacy", None)
    mailer = spy(client)

    assert request_reset(client, "legacy@example.com").status_code == 202
    assert mailer.count == 0


def test_requesting_twice_leaves_exactly_one_working_link(client, db_path):
    """A second request retires the first, so an old link in an inbox is not a second key."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)

    request_reset(client, "writer@example.com")
    first = mailer.token_for("writer@example.com")
    request_reset(client, "writer@example.com")
    second = mailer.token_for("writer@example.com")

    assert first != second
    with sqlite3.connect(db_path) as conn:
        pending = conn.execute(
            "SELECT COUNT(*) FROM email_tokens WHERE purpose = 'reset' AND used_at IS NULL"
        ).fetchone()[0]
    assert pending == 1
    assert reset(client, first).status_code == 400
    assert reset(client, second).status_code == 204


def test_the_link_points_at_the_reset_route_not_at_verification(client):
    """The mail a reader receives has to land on the view that can actually spend the token."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)

    request_reset(client, "writer@example.com")

    link = mailer.sent[0][1]
    assert "reset-password=" in link
    assert "verify=" not in link


def test_a_mail_outage_does_not_change_the_answer_or_break_the_account(client):
    """The provider being down is not the reader's fault, and not news about their account."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    mailer.fail = True

    assert request_reset(client, "writer@example.com").status_code == 202

    mailer.fail = False
    assert client.post(
        "/api/v1/auth/login", json={"identifier": "writer@example.com", "password": PASSWORD}
    ).status_code == 200


# --- the reset half: the token is the whole authority ---------------------------------------


def test_a_valid_reset_changes_the_password_and_spends_the_token(client):
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    request_reset(client, "writer@example.com")
    token = mailer.token_for("writer@example.com")

    assert reset(client, token).status_code == 204
    assert client.post(
        "/api/v1/auth/login", json={"identifier": "writer@example.com", "password": NEW_PASSWORD}
    ).status_code == 200
    assert reset(client, token).status_code == 400


def test_the_old_password_stops_working(client):
    """The whole point: the credential that was exposed is no longer a credential."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    request_reset(client, "writer@example.com")

    reset(client, mailer.token_for("writer@example.com"))

    assert client.post(
        "/api/v1/auth/login", json={"identifier": "writer@example.com", "password": PASSWORD}
    ).status_code == 401


def test_a_reset_revokes_every_existing_session(client, clients):
    """A reset is also the answer to "somebody else is in my account"."""
    register(client, "writer", "writer@example.com")
    # Two signed-in devices: the one that asks for the reset, and the one that must be thrown out.
    first = clients()
    assert first.post(
        "/api/v1/auth/login", json={"identifier": "writer@example.com", "password": PASSWORD}
    ).status_code == 200
    other = clients()
    assert other.post(
        "/api/v1/auth/login", json={"identifier": "writer@example.com", "password": PASSWORD}
    ).status_code == 200
    assert other.get("/api/v1/auth/me").status_code == 200

    mailer = spy(client)
    request_reset(client, "writer@example.com")
    assert reset(client, mailer.token_for("writer@example.com")).status_code == 204

    assert first.get("/api/v1/auth/me").status_code == 401
    assert other.get("/api/v1/auth/me").status_code == 401


def test_resetting_does_not_sign_the_reader_in(client):
    """Recommended by §9.2: send them back to the login form rather than minting a session."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    request_reset(client, "writer@example.com")
    reset(client, mailer.token_for("writer@example.com"))

    assert client.get("/api/v1/auth/me").status_code == 401


def test_an_expired_token_is_refused(client, db_path):
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    request_reset(client, "writer@example.com")
    token = mailer.token_for("writer@example.com")

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE email_tokens SET expires_at = '2000-01-01T00:00:00+00:00' WHERE purpose = 'reset'")

    assert reset(client, token).status_code == 400
    assert client.post(
        "/api/v1/auth/login", json={"identifier": "writer@example.com", "password": PASSWORD}
    ).status_code == 200


def test_a_token_for_another_address_cannot_reset_this_account(client, db_path):
    """The token carries the address it was issued for, so an address change invalidates it."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    request_reset(client, "writer@example.com")
    token = mailer.token_for("writer@example.com")

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE users SET email = 'moved@example.com' WHERE handle = 'writer'")

    assert reset(client, token).status_code == 400


def test_a_nonsense_token_is_refused_without_a_database_lookup_surprise(client):
    """A wrong token and a blank one are the same answer: this link is not valid.

    A blank token passes the schema's length bound - "   " is three characters - and is refused by
    the service once trimmed, which is the right place for it: the shape of a token is not
    something the request model should be guessing at.
    """
    assert reset(client, "not-a-real-token").status_code == 400
    assert reset(client, "   ").status_code == 400


def test_a_short_password_is_refused_before_the_token_is_spent(client):
    """A rejected password must not burn the link the reader is holding."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    request_reset(client, "writer@example.com")
    token = mailer.token_for("writer@example.com")

    assert reset(client, token, "short").status_code == 422
    assert reset(client, token).status_code == 204


# --- purpose isolation: the two flows share a table, not an authority ------------------------


def test_a_verification_token_cannot_reset_a_password(client):
    """The single-use token table is shared, so `purpose` is the boundary that matters."""
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    assert client.post("/api/v1/auth/request-verify-token", json={"email": "writer@example.com"}).status_code == 202

    verification_token = mailer.token_for("writer@example.com", parameter="verify")

    assert reset(client, verification_token).status_code == 400
    assert client.post(
        "/api/v1/auth/login", json={"identifier": "writer@example.com", "password": PASSWORD}
    ).status_code == 200


def test_a_reset_token_cannot_verify_an_address(client):
    register(client, "writer", "writer@example.com")
    mailer = spy(client)
    request_reset(client, "writer@example.com")
    token = mailer.token_for("writer@example.com")

    assert client.post("/api/v1/auth/verify", json={"token": token}).status_code == 400
