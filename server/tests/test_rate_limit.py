from __future__ import annotations

import threading
from dataclasses import FrozenInstanceError

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.rate_limit import RateLimitDecision, RateLimitPolicy, SlidingWindowLimiter

WRONG_CREDENTIALS = {"identifier": "nobody", "password": "wrong-password"}
GOOD_PASSWORD = "correct-horse-battery"


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.value = start

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def limiter(limit: int = 3, window: int = 60, **kwargs) -> tuple[SlidingWindowLimiter, FakeClock]:
    clock = FakeClock()
    return SlidingWindowLimiter(RateLimitPolicy(limit=limit, window_seconds=window), clock=clock, **kwargs), clock


def test_allows_exactly_the_configured_number_of_attempts():
    subject, _ = limiter(limit=3)

    decisions = [subject.check("client-a") for _ in range(3)]

    assert [decision.allowed for decision in decisions] == [True, True, True]
    assert [decision.remaining for decision in decisions] == [2, 1, 0]


def test_denies_the_attempt_after_the_budget_is_spent():
    subject, _ = limiter(limit=3)
    for _ in range(3):
        subject.check("client-a")

    decision = subject.check("client-a")

    assert decision.allowed is False
    assert decision.remaining == 0


def test_retry_after_stays_inside_the_window_and_is_never_zero():
    subject, clock = limiter(limit=1, window=60)
    subject.check("client-a")

    at_once = subject.check("client-a")
    clock.advance(59)
    nearly_expired = subject.check("client-a")

    assert 1 <= at_once.retry_after_seconds <= 60
    assert at_once.retry_after_seconds == 60
    assert nearly_expired.retry_after_seconds == 1


def test_an_allowed_decision_never_asks_the_client_to_wait():
    subject, _ = limiter(limit=3)

    assert subject.check("client-a").retry_after_seconds == 0


def test_budget_recovers_only_once_the_oldest_attempt_leaves_the_window():
    subject, clock = limiter(limit=1, window=60)
    subject.check("client-a")

    clock.advance(59.999)
    assert subject.check("client-a").allowed is False

    # Exactly one window after the recorded attempt, the entry is out of scope.
    clock.advance(0.001)
    assert subject.check("client-a").allowed is True


def test_keys_are_isolated_from_each_other():
    subject, _ = limiter(limit=1)

    assert subject.check("client-a").allowed is True
    assert subject.check("client-b").allowed is True
    assert subject.check("client-a").allowed is False
    assert subject.check("client-b").allowed is False


def test_a_disabled_policy_never_refuses():
    subject, _ = limiter(limit=0)

    decisions = [subject.check("client-a") for _ in range(50)]

    assert all(decision.allowed for decision in decisions)
    assert subject.tracked_keys == 0


def test_tracked_keys_never_exceed_the_capacity():
    subject, _ = limiter(limit=5, max_keys=2)

    for index in range(50):
        subject.check(f"client-{index}")

    assert subject.tracked_keys == 2


def test_eviction_drops_the_least_recently_used_key_first():
    subject, _ = limiter(limit=5, max_keys=2)

    assert subject.check("a").remaining == 4
    assert subject.check("b").remaining == 4
    # Touching `a` makes `b` the least recently used entry.
    assert subject.check("a").remaining == 3

    # Adding `c` must evict `b`, not `a`.
    assert subject.check("c").remaining == 4

    # `a` survived with its history intact: two earlier checks plus this one.
    assert subject.check("a").remaining == 2
    # `b` was evicted, so it restarts from a full budget.
    assert subject.check("b").remaining == 4


def test_concurrent_attempts_admit_exactly_the_limit():
    subject, _ = limiter(limit=50, window=60)
    admitted: list[int] = []
    admitted_lock = threading.Lock()
    barrier = threading.Barrier(200)

    def attempt() -> None:
        barrier.wait()
        if subject.check("shared").allowed:
            with admitted_lock:
                admitted.append(1)

    threads = [threading.Thread(target=attempt) for _ in range(200)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(admitted) == 50


def test_decision_is_a_plain_immutable_record():
    """Naming the exception rather than catching bare `Exception`.

    The check is that the decision cannot be mutated after the limiter has returned it, and
    `FrozenInstanceError` says exactly that. Asserting `Exception` would also pass if the
    assignment raised a `TypeError` from a typo, which is a different problem wearing the same
    green tick.
    """
    decision = RateLimitDecision(allowed=True, remaining=1, retry_after_seconds=0)

    with pytest.raises(FrozenInstanceError):
        decision.allowed = False  # type: ignore[misc]


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    def factory(*, attempts=3, window=60, trust_proxy=False):
        monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
        monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "rate-limit-test-secret")
        monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", str(attempts))
        monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS", str(window))
        monkeypatch.setenv("BRANCHVERSE_TRUST_PROXY", "1" if trust_proxy else "0")
        return create_app(tmp_path / "rate-limit.db", seed=True)

    return factory


def test_login_is_refused_with_retry_after_once_the_budget_is_spent(app_factory):
    with TestClient(app_factory(attempts=3)) as client:
        for _ in range(3):
            assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS).status_code == 401

        response = client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS)

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert response.json()["detail"]


def test_register_and_login_keep_separate_budgets(app_factory):
    with TestClient(app_factory(attempts=2)) as client:
        for index in range(2):
            created = client.post("/api/v1/auth/register", json={
                "handle": f"reader{index}", "display_name": "Reader", "bio": "", "password": GOOD_PASSWORD,
            })
            assert created.status_code == 201

        exhausted = client.post("/api/v1/auth/register", json={
            "handle": "reader9", "display_name": "Reader", "bio": "", "password": GOOD_PASSWORD,
        })
        still_allowed = client.post("/api/v1/auth/login", json={"identifier": "reader0", "password": GOOD_PASSWORD})

    assert exhausted.status_code == 429
    assert still_allowed.status_code == 200


def test_a_successful_login_also_consumes_the_budget(app_factory):
    with TestClient(app_factory(attempts=1)) as client:
        client.post("/api/v1/auth/register", json={
            "handle": "reader", "display_name": "Reader", "bio": "", "password": GOOD_PASSWORD,
        })
        assert client.post("/api/v1/auth/login", json={"identifier": "reader", "password": GOOD_PASSWORD}).status_code == 200

        assert client.post("/api/v1/auth/login", json={"identifier": "reader", "password": GOOD_PASSWORD}).status_code == 429


def test_a_login_by_address_spends_the_same_budget_as_one_by_handle(app_factory):
    """The identifier has an address lookup and a handle lookup behind it. Neither may become a
    way around the throttle, which is the whole reason the check runs before the password work."""
    with TestClient(app_factory(attempts=1)) as client:
        client.post("/api/v1/auth/register", json={
            "handle": "reader", "display_name": "Reader", "bio": "", "password": GOOD_PASSWORD,
            "email": "reader@example.com",
        })
        by_address = client.post("/api/v1/auth/login", json={"identifier": "reader@example.com", "password": GOOD_PASSWORD})
        by_handle = client.post("/api/v1/auth/login", json={"identifier": "reader", "password": GOOD_PASSWORD})

    assert by_address.status_code == 200
    assert by_handle.status_code == 429


def test_a_rejected_payload_does_not_consume_the_budget(app_factory):
    with TestClient(app_factory(attempts=2)) as client:
        for _ in range(5):
            invalid = client.post("/api/v1/auth/login", json={"identifier": "x", "password": "short"})
            assert invalid.status_code == 422

        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS).status_code == 401
        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS).status_code == 401
        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS).status_code == 429


def test_forwarded_addresses_get_independent_budgets(app_factory):
    origin = {"X-Forwarded-For": "203.0.113.7"}
    other_origin = {"X-Forwarded-For": "203.0.113.8"}

    with TestClient(app_factory(attempts=1, trust_proxy=True)) as client:
        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS, headers=origin).status_code == 401
        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS, headers=origin).status_code == 429
        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS, headers=other_origin).status_code == 401


def test_a_spoofed_forwarded_header_cannot_evade_an_untrusted_proxy(app_factory):
    with TestClient(app_factory(attempts=1, trust_proxy=False)) as client:
        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS, headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 401
        # A different header value must not buy a second budget.
        assert client.post("/api/v1/auth/login", json=WRONG_CREDENTIALS, headers={"X-Forwarded-For": "203.0.113.8"}).status_code == 429


def test_reading_and_logging_out_are_never_throttled(app_factory):
    with TestClient(app_factory(attempts=1)) as client:
        for _ in range(5):
            assert client.get("/api/v1/stories").status_code == 200

        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post("/api/v1/auth/logout").status_code == 204


def test_end_to_end_account_journey_survives_throttling(app_factory):
    credentials = {"identifier": "journey", "password": GOOD_PASSWORD}

    with TestClient(app_factory(attempts=3)) as client:
        registration = client.post("/api/v1/auth/register", json={
            "handle": "journey", "display_name": "Journey", "bio": "reading", "password": GOOD_PASSWORD,
        })
        assert registration.status_code == 201
        assert client.get("/api/v1/auth/me").json()["handle"] == "journey"
        assert client.post("/api/v1/auth/logout").status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401

        for _ in range(3):
            assert client.post("/api/v1/auth/login", json=credentials).status_code == 200
        assert client.post("/api/v1/auth/login", json=credentials).status_code == 429

        # Throttling an account endpoint must not disturb public reading.
        assert client.get("/api/v1/stories").status_code == 200
