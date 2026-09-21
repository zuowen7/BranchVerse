from __future__ import annotations

from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient

from app.database import Database
from app.main import create_app
from app.repository import Repository
from app.services.creator import CreatorService


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def clients(db_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "branchverse-test-session-secret")
    with ExitStack() as stack:
        def factory(**kwargs):
            return stack.enter_context(TestClient(create_app(db_path, seed=True), **kwargs))

        yield factory


@pytest.fixture
def client(clients):
    return clients()


@pytest.fixture
def creator_grant():
    """Make an account a Creator, the way the operator CLI does.

    Tests about Story lifecycle are not tests about how a grant is issued, so they need a way to
    arrange one that does not go through the HTTP API. This deliberately calls the same service the
    CLI calls rather than inserting a row, so what the tests arrange is what an invitation actually
    produces.
    """

    def grant(database_path, handle: str, *, note: str = "test", granted_by: str | None = None) -> dict:
        service = CreatorService(Repository(Database(database_path)))
        account = service.require_account(handle)
        grant_row, _created = service.grant(account["id"], granted_by=granted_by, note=note)
        return grant_row

    return grant
