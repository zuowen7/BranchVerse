"""What may be an account name.

A handle is a login credential *and* a label that renders as `@handle`, which makes it a spoofing
surface as well as a validation rule. The tests below are therefore in two groups: what this
audience actually types (Chinese, Latin), and what looks identical to it (Cyrillic, Greek, bidi
controls) and is refused for that reason.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "a-long-enough-password"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "handle-test-secret")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")
    with TestClient(create_app(tmp_path / "handles.db", seed=False)) as open_client:
        yield open_client


def register(client, handle, **extra):
    return client.post("/api/v1/auth/register", json={
        "handle": handle, "display_name": "Reader", "password": PASSWORD, **extra,
    })


@pytest.mark.parametrize("handle", [
    "huaixu",          # the Latin form this used to require
    "槐序",             # and the form the reader actually wanted
    "李商隐",
    "槐序_2026",        # Chinese and Latin mixed, with each allowed symbol
    "reader.one",
    "reader-one",
    "reader_one",
    "读者A",
    "ab",
])
def test_a_handle_this_audience_types_is_accepted(client, handle):
    created = register(client, handle)

    assert created.status_code == 201, created.text
    assert created.json()["handle"] == handle


@pytest.mark.parametrize("handle, why", [
    ("lеo", "Cyrillic е, renders as @leo"),
    ("ⅼeo", "Roman numeral fifty, renders close to an l"),
    ("l\u200beo", "a zero-width space inside the name"),
    ("leo\u202Eoel", "a right-to-left override, which reorders the display"),
    ("ｌｅｏ", "fullwidth Latin, which normalises to leo in some contexts"),
    ("ρeter", "Greek rho"),
])
def test_a_handle_that_only_looks_like_another_one_is_refused(client, handle, why):
    """These are the impersonation cases. They are the reason this is a whitelist."""
    refused = register(client, handle)

    assert refused.status_code == 422, f"{why} was accepted: {refused.text}"


@pytest.mark.parametrize("handle", [
    "with space",
    "with@sign",
    "with/slash",
    "with:punct",
    "emoji🙂",
    "tab\there",
    "a",              # too short
    "x" * 33,         # too long
])
def test_a_handle_outside_the_shape_is_refused(client, handle):
    assert register(client, handle).status_code == 422


def test_the_refusal_explains_itself_in_chinese(client):
    """The failure this replaces told a Chinese reader, in English, to match an ASCII regex."""
    refused = register(client, "with space")

    message = refused.json()["detail"][0]["msg"]
    assert "中文" in message or "Handle" in message
    # And it is not the raw regex the browser used to show.
    assert "A-Za-z0-9" not in message


def test_a_cyrillic_handle_cannot_be_used_to_impersonate_a_latin_one(client):
    """The whole point: the two are different accounts, and the second cannot be created."""
    assert register(client, "leo").status_code == 201

    impostor = register(client, "lеo")  # Cyrillic е

    assert impostor.status_code == 422


def test_a_chinese_handle_can_sign_in(client):
    assert register(client, "槐序").status_code == 201
    client.cookies.clear()

    signed_in = client.post("/api/v1/auth/login", json={"identifier": "槐序", "password": PASSWORD})

    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["handle"] == "槐序"


def test_login_applies_the_same_rule_as_registration(client):
    """A shape login accepts but registration refuses would be two different ideas of what an
    account name is."""
    refused = client.post("/api/v1/auth/login", json={"identifier": "lеo", "password": PASSWORD})

    assert refused.status_code == 422


def test_surrounding_whitespace_is_trimmed_rather_than_refused(client):
    """A trailing space from a paste is a typo, not an attempted spoof."""
    created = register(client, "  槐序  ")

    assert created.status_code == 201, created.text
    assert created.json()["handle"] == "槐序"


def test_an_existing_latin_account_is_unaffected(client):
    """Nothing already in the database becomes invalid."""
    assert register(client, "legacy-owner").status_code == 201
    client.cookies.clear()
    signed_in = client.post("/api/v1/auth/login", json={"identifier": "legacy-owner", "password": PASSWORD})

    assert signed_in.status_code == 200


def test_the_display_name_can_be_left_out(client):
    """A handle already is the name, so the second field is optional rather than a repetition.

    The form no longer asks for it; the API still accepts it, for a name that differs.
    """
    created = client.post("/api/v1/auth/register", json={"handle": "槐序", "password": PASSWORD})

    assert created.status_code == 201, created.text
    assert created.json()["display_name"] == "槐序"


def test_a_supplied_display_name_is_still_used_and_trimmed(client):
    created = client.post("/api/v1/auth/register", json={
        "handle": "huaixu", "display_name": "  槐序  ", "password": PASSWORD,
    })

    assert created.status_code == 201
    assert created.json()["display_name"] == "槐序"


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_a_display_name_that_was_cleared_is_still_refused(client, blank):
    """Omitted and emptied are different intentions.

    Leaving the field out means "use my handle". Typing a name and then deleting it means the
    person expects to be told, so silently substituting the handle would let them believe a name
    had been stored.
    """
    refused = client.post("/api/v1/auth/register", json={
        "handle": "huaixu", "display_name": blank, "password": PASSWORD,
    })

    assert refused.status_code == 422, refused.text
    assert "显示名称" in refused.text
