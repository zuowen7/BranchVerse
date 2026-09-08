from __future__ import annotations

from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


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
