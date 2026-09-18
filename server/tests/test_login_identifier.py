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
