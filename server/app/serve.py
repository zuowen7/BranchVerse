"""Start the API on a genuinely dual-stack socket.

Neither of uvicorn's obvious addresses is enough here:

- `--host 0.0.0.0` binds IPv4 only. Railway's edge resolves the service to an IPv6 address and
  connects over it, so an IPv4-only listener refuses the connection: the public domain answers
  502 while the platform's own IPv4 healthcheck passes, which is a contradictory pair of
  symptoms that took a network log to explain.
- `--host ::` looks like the fix, and is on a host with the Linux default
  `net.ipv6.bindv6only=0`. Inside a container that default is usually `1`, so `::` accepts IPv6
  and silently drops IPv4 - which would break the healthcheck instead.

So the socket is built here with `IPV6_V6ONLY` explicitly cleared, which makes one listening
socket accept both families on every kernel configuration. `uvicorn.Server` is then handed that
socket, so the choice is made in one place rather than depending on a sysctl neither this
repository nor a deployment platform controls.

PORT is honoured, because the platform health-checks the value it injects.
"""

from __future__ import annotations

import os
import socket

import uvicorn

from .logging_setup import configure_logging

DEFAULT_PORT = 8000


def dual_stack_socket(host: str, port: int) -> socket.socket:
    """One listening socket that accepts IPv4 and IPv6.

    `IPV6_V6ONLY` cleared is the whole point: with it set, IPv4 connections are refused
    outright, and the value differs between a developer's machine and a container.
    """
    sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    sock.bind((host, port))
    sock.set_inheritable(True)
    return sock


def resolve_port() -> int:
    """The port to listen on. A non-numeric value fails loudly rather than binding a port that
    nothing will probe."""
    raw = os.environ.get("PORT", str(DEFAULT_PORT)).strip()
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"PORT must be an integer, got {raw!r}") from exc


def main() -> None:
    # The application's own records need a handler before anything else runs: uvicorn configures
    # only its own loggers, and the console mailer's verification link is an INFO record.
    # See app/logging_setup.py.
    configure_logging()
    port = resolve_port()
    host = os.environ.get("HOST", "::")
    config = uvicorn.Config("app.main:app", host=host, port=port, log_level="info")
    uvicorn.Server(config).run(sockets=[dual_stack_socket(host, port)])


if __name__ == "__main__":
    main()
