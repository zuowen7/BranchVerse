"""Client address resolution for rate-limit keys.

Kept separate from the routers so the trust decision is one small, testable function
rather than an inline header read that is easy to get subtly wrong.
"""

from __future__ import annotations

from ipaddress import ip_address

from fastapi import Request

UNKNOWN_CLIENT = "unknown"


def resolve_client_ip(request: Request, *, trust_proxy: bool = False, behind_cloudflare: bool = False) -> str:
    """Return the address a rate-limit key should be built from.

    The three topologies differ in more than spelling:

    - neither flag: the socket peer is authoritative and no header can influence it.
    - ``trust_proxy``: exactly one reverse proxy sits in front and appends
      ``X-Forwarded-For``. The *right-most* entry wins, because that is the only one the
      trusted hop actually vouched for; everything before it is attacker-controlled.
    - ``behind_cloudflare``: a Cloudflare proxy sits in front of that one, so the right-most
      entry is now Cloudflare's own address. Keying on it would hand every visitor a single
      shared budget - the whole site gets ten logins a minute. Cloudflare's
      ``CF-Connecting-IP`` carries the real client, so it wins when it is present and
      well-formed.

    ``behind_cloudflare`` is only safe while the origin has no path that skips Cloudflare.
    A request that reaches the app directly can set that header itself and choose its own
    key, which is the same as having no limit at all. See docs/security-hardening.md.
    """
    if behind_cloudflare:
        connecting = _as_address(request.headers.get("cf-connecting-ip"))
        if connecting is not None:
            return connecting
    if trust_proxy:
        forwarded = _last_forwarded_address(request.headers.get("x-forwarded-for"))
        if forwarded is not None:
            return forwarded
    client = getattr(request, "client", None)
    return client.host if client is not None else UNKNOWN_CLIENT


def _as_address(value: str | None) -> str | None:
    """One address, or None. A header that is not an address cannot become a key."""
    if not value:
        return None
    try:
        return str(ip_address(value.strip()))
    except ValueError:
        return None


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
