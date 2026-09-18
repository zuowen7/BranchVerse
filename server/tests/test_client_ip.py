from __future__ import annotations

from app.client_ip import resolve_client_ip

SOCKET_PEER = "10.0.0.1"


class StubClient:
    def __init__(self, host: str) -> None:
        self.host = host


class StubRequest:
    def __init__(
        self,
        forwarded_for: str | None = None,
        host: str | None = SOCKET_PEER,
        cf_connecting_ip: str | None = None,
    ) -> None:
        self.headers = {} if forwarded_for is None else {"x-forwarded-for": forwarded_for}
        if cf_connecting_ip is not None:
            self.headers["cf-connecting-ip"] = cf_connecting_ip
        self.client = None if host is None else StubClient(host)


def test_the_socket_peer_is_used_when_proxies_are_not_trusted():
    request = StubRequest(forwarded_for="203.0.113.7")

    assert resolve_client_ip(request, trust_proxy=False) == SOCKET_PEER


def test_the_forwarded_address_is_used_when_proxies_are_trusted():
    request = StubRequest(forwarded_for="203.0.113.7")

    assert resolve_client_ip(request, trust_proxy=True) == "203.0.113.7"


def test_the_rightmost_entry_wins_because_a_proxy_appends():
    # Caddy appends the connection it observed to whatever the client sent, so the
    # attacker-controlled leading entries must be ignored.
    request = StubRequest(forwarded_for="9.9.9.9, 198.51.100.1, 203.0.113.9")

    assert resolve_client_ip(request, trust_proxy=True) == "203.0.113.9"


def test_surrounding_whitespace_is_tolerated():
    request = StubRequest(forwarded_for="  9.9.9.9 ,   203.0.113.7   ")

    assert resolve_client_ip(request, trust_proxy=True) == "203.0.113.7"


def test_a_non_address_entry_falls_back_to_the_socket_peer():
    request = StubRequest(forwarded_for="9.9.9.9, not-an-address")

    assert resolve_client_ip(request, trust_proxy=True) == SOCKET_PEER


def test_an_empty_header_falls_back_to_the_socket_peer():
    assert resolve_client_ip(StubRequest(forwarded_for=""), trust_proxy=True) == SOCKET_PEER
    assert resolve_client_ip(StubRequest(forwarded_for="   "), trust_proxy=True) == SOCKET_PEER
    assert resolve_client_ip(StubRequest(forwarded_for=",,"), trust_proxy=True) == SOCKET_PEER


def test_a_missing_header_falls_back_to_the_socket_peer():
    assert resolve_client_ip(StubRequest(), trust_proxy=True) == SOCKET_PEER


def test_an_absent_socket_peer_has_a_stable_placeholder():
    assert resolve_client_ip(StubRequest(host=None), trust_proxy=True) == "unknown"
    assert resolve_client_ip(StubRequest(host=None), trust_proxy=False) == "unknown"


def test_ipv6_addresses_are_normalised():
    request = StubRequest(forwarded_for="2001:DB8::1")

    assert resolve_client_ip(request, trust_proxy=True) == "2001:db8::1"


def test_the_trusted_decision_does_not_mutate_the_request():
    request = StubRequest(forwarded_for="203.0.113.7")

    resolve_client_ip(request, trust_proxy=True)
    resolve_client_ip(request, trust_proxy=True)

    assert request.headers["x-forwarded-for"] == "203.0.113.7"


def test_without_the_cloudflare_flag_every_visitor_shares_one_key():
    """The failure the flag exists to prevent, stated as the behaviour it replaces.

    Cloudflare appends its own address, so it becomes the right-most entry and the whole
    site ends up behind one budget.
    """
    request = StubRequest(forwarded_for="203.0.113.7, 172.71.0.9", cf_connecting_ip="203.0.113.7")

    assert resolve_client_ip(request, trust_proxy=True) == "172.71.0.9"


def test_the_cloudflare_header_wins_when_the_flag_is_on():
    request = StubRequest(forwarded_for="203.0.113.7, 172.71.0.9", cf_connecting_ip="203.0.113.7")

    assert resolve_client_ip(request, trust_proxy=True, behind_cloudflare=True) == "203.0.113.7"


def test_the_cloudflare_header_is_ignored_when_the_flag_is_off():
    """Otherwise anyone could pick their own rate-limit key by sending the header."""
    request = StubRequest(forwarded_for="198.51.100.1", cf_connecting_ip="9.9.9.9")

    assert resolve_client_ip(request, trust_proxy=True) == "198.51.100.1"


def test_a_malformed_cloudflare_header_falls_back_to_the_forwarded_chain():
    request = StubRequest(forwarded_for="203.0.113.7", cf_connecting_ip="not-an-address")

    assert resolve_client_ip(request, trust_proxy=True, behind_cloudflare=True) == "203.0.113.7"


def test_a_missing_cloudflare_header_falls_back_to_the_socket_peer():
    request = StubRequest(host=SOCKET_PEER)

    assert resolve_client_ip(request, trust_proxy=False, behind_cloudflare=True) == SOCKET_PEER


def test_cloudflare_addresses_are_normalised_too():
    request = StubRequest(cf_connecting_ip="2001:DB8::7")

    assert resolve_client_ip(request, trust_proxy=True, behind_cloudflare=True) == "2001:db8::7"
