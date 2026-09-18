"""A failed login costs the same whether or not the account exists.

Without this, the miss path returns before any hashing and answers measurably faster, which turns
response time into an oracle for "does this person have an account on this platform". The product
deliberately refuses to answer that question elsewhere - the verification resend replies 202
whatever the address - so it should not answer it here either, in a channel nobody reads until
somebody does.

Since v0.10 the login field is an identifier that may be either an address or a handle, so the
property has to hold for both ways of missing.

The assertion is on work done rather than on elapsed time. A timing assertion would be the honest
test of the property and an unreliable one in CI: the gap is tens of milliseconds against a
machine that is also running the rest of the suite, so it would flake and then be deleted.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services import auth as auth_module

PASSWORD = "a-long-enough-password"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "timing-test-secret")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")
    with TestClient(create_app(tmp_path / "timing.db", seed=False)) as open_client:
        yield open_client


@pytest.fixture
def verifications(monkeypatch):
    """Count Argon2 verifications without changing what they do.

    `PasswordHasher.verify` is a read-only attribute, so the whole hasher is swapped for a proxy
    that counts and delegates. Everything else still reaches the real one, so a change to the
    hashing itself would still show up here rather than being hidden by the fake.
    """
    calls: list[str] = []
    # Captured at class-definition time: after the monkeypatch, the module name resolves to the
    # proxy itself, so looking it up inside the method would recurse.
    real = auth_module.PASSWORD_HASHER

    class CountingHasher:
        def __getattr__(self, name):
            return getattr(real, name)

        def verify(self, hash_: str, password: str) -> bool:
            calls.append(hash_)
            return real.verify(hash_, password)

    monkeypatch.setattr(auth_module, "PASSWORD_HASHER", CountingHasher())
    return calls


def test_a_login_for_an_unknown_handle_still_does_the_hashing(client, verifications):
    client.post("/api/v1/auth/register", json={"handle": "real", "password": PASSWORD})

    refused = client.post("/api/v1/auth/login", json={"identifier": "nobody", "password": PASSWORD})

    assert refused.status_code == 401
    assert len(verifications) == 1, "the miss path skipped the work a real account would do"


def test_a_login_for_an_unknown_address_still_does_the_hashing(client, verifications):
    """The address lookup is a second way to miss, and it must not become the fast one."""
    client.post("/api/v1/auth/register", json={
        "handle": "real", "password": PASSWORD, "email": "real@example.com",
    })

    refused = client.post("/api/v1/auth/login", json={"identifier": "nobody@example.com", "password": PASSWORD})

    assert refused.status_code == 401
    assert len(verifications) == 1, "the miss path skipped the work a real account would do"


def test_the_two_paths_do_the_same_amount_of_work(client, verifications):
    """A wrong password against an existing handle and against a missing one must be
    indistinguishable by cost, because that is the comparison an attacker makes."""
    client.post("/api/v1/auth/register", json={"handle": "real", "password": PASSWORD})

    client.post("/api/v1/auth/login", json={"identifier": "real", "password": "the-wrong-password"})
    existing = len(verifications)

    client.post("/api/v1/auth/login", json={"identifier": "nobody", "password": "the-wrong-password"})
    missing = len(verifications) - existing

    assert existing == missing == 1


def test_the_dummy_hash_is_not_a_real_account(client):
    """It exists to be verified against and nothing else: no session, no account row."""
    assert client.post("/api/v1/auth/login", json={"identifier": "nobody", "password": PASSWORD}).status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401


def test_a_correct_login_still_works(client):
    """The obvious thing, checked because the branch above sits directly beside it."""
    client.post("/api/v1/auth/register", json={"handle": "real", "password": PASSWORD})
    client.cookies.clear()

    signed_in = client.post("/api/v1/auth/login", json={"identifier": "real", "password": PASSWORD})

    assert signed_in.status_code == 200
    assert signed_in.json()["handle"] == "real"
