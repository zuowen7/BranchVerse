"""Signing in with an address, or with a handle.

v0.10 turns the login credential into an *identifier*: one field that accepts either the address
on the account or the handle, because a returning reader remembers one of the two and should not
have to work out which one this site wants. The lookup order and the refusal are policy, so they
are pinned here rather than left to a comment - an address is tried first, the handle second, and
every miss costs the same Argon2 work as a hit (see test_login_timing.py) so that response time
cannot be used to ask "does this person have an account here?".

What a handle may look like is still test_handle_rules.py's subject. This file is about which of
the two credentials the field is allowed to carry.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "a-long-enough-password"
ADDRESS = "reader@example.com"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "identifier-test-secret")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")
    with TestClient(create_app(tmp_path / "identifier.db", seed=False)) as open_client:
        yield open_client


def register(client, *, handle: str = "reader", email: str | None = ADDRESS):
    return client.post("/api/v1/auth/register", json={
        "handle": handle, "password": PASSWORD, "email": email,
    })


def login(client, identifier: str, password: str = PASSWORD):
    return client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})


def test_an_account_signs_in_with_the_address_it_registered(client):
    assert register(client).status_code == 201
    client.cookies.clear()

    signed_in = login(client, ADDRESS)

    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["handle"] == "reader"


def test_the_address_and_the_handle_reach_the_same_account(client):
    """Two credentials, one account: whichever the reader remembers must open the same door."""
    created = register(client).json()

    by_address = login(client, ADDRESS)
    by_handle = login(client, "reader")

    assert by_address.json()["id"] == by_handle.json()["id"] == created["id"]


def test_an_address_is_case_folded_the_way_registration_folds_it(client):
    """Registration lowercases the address, so signing in must too, or the account a reader just
    created would be unreachable from the keyboard they created it with."""
    assert register(client, email="Reader@Example.COM").status_code == 201
    client.cookies.clear()

    assert login(client, "reader@example.com").status_code == 200


def test_an_identifier_is_trimmed_rather_than_refused(client):
    """A space from a paste is a typo. This held for handles and has to keep holding for
    whatever the field now carries."""
    assert register(client).status_code == 201
    client.cookies.clear()

    assert login(client, "  reader@example.com  ").status_code == 200


def test_an_unknown_address_and_an_unknown_handle_are_refused_identically(client):
    """Any difference between the two answers - status, wording, code - turns the login form into
    a way to ask whether an address is registered here."""
    assert register(client).status_code == 201

    missing_address = login(client, "nobody@example.com")
    missing_handle = login(client, "nobody")

    assert missing_address.status_code == missing_handle.status_code == 401
    assert missing_address.json() == missing_handle.json()


def test_a_wrong_password_is_refused_the_same_way_whichever_identifier_was_used(client):
    assert register(client).status_code == 201

    wrong_for_address = login(client, ADDRESS, password="the-wrong-password")
    wrong_for_handle = login(client, "reader", password="the-wrong-password")

    assert wrong_for_address.status_code == wrong_for_handle.status_code == 401
    assert wrong_for_address.json() == wrong_for_handle.json()


def test_the_identifier_accepts_an_address_longer_than_a_handle_may_be(client):
    """A handle is capped at 32 characters and an address at 254. If the field kept the handle's
    bound, a reader with a long address could register and then never sign in."""
    long_address = "a" * 40 + "@example.com"
    assert register(client, email=long_address).status_code == 201
    client.cookies.clear()

    assert login(client, long_address).status_code == 200


def test_a_request_that_still_names_the_field_handle_signs_in_during_the_changeover(client):
    """The bundled frontend and this API ship in one process, so the only client still posting
    `handle` is a tab that loaded before the deploy. It keeps working until the alias is removed
    with the rest of the old login logic; `identifier` is the contract from here on.
    """
    assert register(client).status_code == 201
    client.cookies.clear()

    legacy = client.post("/api/v1/auth/login", json={"handle": "reader", "password": PASSWORD})

    assert legacy.status_code == 200, legacy.text


def test_the_identifier_field_is_what_the_endpoint_requires(client):
    """The alias above is a courtesy, not a second contract: a body with neither field is a
    payload the endpoint does not accept."""
    assert register(client).status_code == 201

    assert client.post("/api/v1/auth/login", json={"password": PASSWORD}).status_code == 422


# --- where the field's shape ends -----------------------------------------------------------


def test_an_address_may_be_exactly_as_long_as_an_address_may_be(client):
    """254 is the limit the register schema and the mail provider agree on, so an account created
    at the limit must be reachable at the limit."""
    address = "a" * (254 - len("@example.com")) + "@example.com"
    assert len(address) == 254
    assert register(client, email=address).status_code == 201
    client.cookies.clear()

    assert login(client, address).status_code == 200


def test_an_identifier_one_character_past_that_is_refused(client):
    """The pair matters: 254 accepted above, 255 refused here. One without the other proves
    nothing about where the boundary is."""
    assert login(client, "a" * (255 - len("@example.com")) + "@example.com").status_code == 422


def test_a_handle_shaped_identifier_keeps_the_handle_length_rule(client):
    """A handle is capped at 32 by registration, so login must not accept a 33rd character: a
    shape one endpoint accepts and the other refuses is two ideas of what a name is."""
    assert register(client, handle="h" * 32).status_code == 201
    client.cookies.clear()

    assert login(client, "h" * 32).status_code == 200
    assert login(client, "h" * 33).status_code == 422


def test_a_trimmed_identifier_is_measured_after_the_trim(client):
    """`  @  ` is one character once trimmed, which is shorter than any identifier may be - so the
    refusal comes from the length rule rather than from anything about the "@"."""
    assert login(client, "  @  ").status_code == 422


def test_an_address_is_not_held_to_the_handle_whitelist(client):
    """The whitelist exists so one *public* name cannot be drawn to look like another. An address
    is not a public name and its local part is not this platform's to restrict, so what is refused
    is a handle that only looks like another handle - not an address that contains such a letter.
    """
    address = "l\u0435o@example.com"  # Cyrillic е
    assert register(client, email=address).status_code == 201
    client.cookies.clear()

    assert login(client, address).status_code == 200


def test_a_body_carrying_both_field_names_is_read_as_the_identifier(client):
    """Precedence, pinned: during the changeover a body may carry both, and the canonical field is
    the one that decides. The other is ignored rather than merged or refused."""
    assert register(client).status_code == 201
    client.cookies.clear()

    signed_in = client.post("/api/v1/auth/login", json={
        "identifier": "reader", "handle": "somebody-else", "password": PASSWORD,
    })

    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["handle"] == "reader"


@pytest.mark.parametrize("identifier", [12345, ["reader"], {"name": "reader"}, None, True])
def test_an_identifier_that_is_not_text_is_refused(client, identifier):
    assert client.post("/api/v1/auth/login", json={
        "identifier": identifier, "password": PASSWORD,
    }).status_code == 422


def test_the_shortest_password_is_a_shape_question_rather_than_a_wrong_one(client):
    """8 characters is the shortest a password may be. An 8-character attempt against a longer
    password is therefore *shaped* correctly and fails on the password (401), while 7 never
    reaches the comparison at all (422). Conflating the two is how a form tells a reader their
    password is wrong when it was only too short."""
    assert register(client).status_code == 201

    assert login(client, ADDRESS, password="a" * 8).status_code == 401
    assert login(client, ADDRESS, password="a" * 7).status_code == 422
    assert login(client, ADDRESS, password="a" * 128).status_code == 401
    assert login(client, ADDRESS, password="a" * 129).status_code == 422
