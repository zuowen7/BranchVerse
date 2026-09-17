"""Client address resolution for rate-limit keys.

Kept separate from the routers so the trust decision is one small, testable function
rather than an inline header read that is easy to get subtly wrong.
"""

from __future__ import annotations

from ipaddress import ip_address

from fastapi import Request

UNKNOWN_CLIENT = "unknown"


def resolve_client_ip(request: Request, *, trust_proxy: bool = False) -> str:
    """Return the address a rate-limit key should be built from.

    With ``trust_proxy`` off, the socket peer is authoritative and no header can
    influence it. With it on, the right-most ``X-Forwarded-For`` entry wins: a reverse
    proxy *appends* the connection it observed, so the last entry is the only one the
    trusted hop actually vouched for and the leading ones are attacker-controlled.
    """
    if trust_proxy:
        forwarded = _last_forwarded_address(request.headers.get("x-forwarded-for"))
        if forwarded is not None:
            return forwarded
    client = getattr(request, "client", None)
    return client.host if client is not None else UNKNOWN_CLIENT


def _last_forwarded_address(header: str | None) -> str | None:
    if not header:
        return None
    for entry in reversed(header.split(",")):
        candidate = entry.strip()
        if not candidate:
            continue
        try:
            return str(ip_address(candidate))
        except ValueError:
            # A non-address cannot become a key, and anything earlier in the chain is
            # unverified. Fall back to the socket peer instead of trusting it.
            return None
    return None
