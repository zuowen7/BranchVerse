"""The dual-stack listener.

This exists because getting it wrong is invisible until a deployment platform connects over the
other address family, and then the symptom points somewhere else entirely: an IPv4-only listener
made Railway's public domain answer 502 while its own IPv4 healthcheck passed, which reads as two
unrelated bugs rather than one.

The property under test is not "it binds" but "it accepts **both** families". Binding `::` is not
enough - inside a container `net.ipv6.bindv6only` defaults to 1, so `::` alone accepts IPv6 and
silently refuses IPv4, which trades one broken deployment for another.
"""

from __future__ import annotations

import socket

import pytest

from app.serve import dual_stack_socket


@pytest.fixture
def listening():
    sock = dual_stack_socket("::", 0)
    sock.listen(8)
    try:
        yield sock
    finally:
        sock.close()


def connect(family: int, address: tuple) -> bool:
    probe = socket.socket(family, socket.SOCK_STREAM)
    probe.settimeout(2)
    try:
        probe.connect(address)
        return True
    except OSError:
        return False
    finally:
        probe.close()


def test_it_accepts_ipv4(listening):
    """The platform's healthcheck arrives here. `--host ::` alone would fail this."""
    assert listening.getsockname()[1] != 0
    assert connect(socket.AF_INET, ("127.0.0.1", listening.getsockname()[1])) is True


def test_it_accepts_ipv6(listening):
    """The platform's edge connects here. `--host 0.0.0.0` would fail this."""
    assert connect(socket.AF_INET6, ("::1", listening.getsockname()[1])) is True


def test_the_socket_is_the_dual_stack_one(listening):
    """Stated directly as well as behaviourally, so a future edit cannot pass by accident on a
    machine whose sysctl happens to differ from the container's."""
    assert listening.family == socket.AF_INET6
    assert listening.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) == 0


def test_the_port_defaults_to_8000_for_local_runs(listening, monkeypatch):
    """The default is a fallback for `docker run` and the compose file, not the platform path."""
    from app.serve import DEFAULT_PORT, resolve_port

    monkeypatch.delenv("PORT", raising=False)
    assert DEFAULT_PORT == 8000
    assert resolve_port() == 8000


def test_the_port_comes_from_the_environment(monkeypatch):
    """The platform health-checks the port it injects, so the application has to use it - and it
    has to use that one rather than its own default."""
    from app.serve import resolve_port

    monkeypatch.setenv("PORT", "9123")
    assert resolve_port() == 9123


def test_a_nonsense_port_fails_loudly(monkeypatch):
    """Better than binding a port nobody will probe."""
    from app.serve import resolve_port

    monkeypatch.setenv("PORT", "not-a-port")
    with pytest.raises(ValueError):
        resolve_port()
