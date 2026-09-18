"""The outcome contract every bot check shares.

Providers differ in transport, not in meaning: a widget hands the browser some opaque fields,
the server asks the provider what they mean, and the answer is one of these four. Keeping the
contract here means the router, the error codes and the boundary tests never learn which
provider is configured.

The fourth outcome is the one worth reading twice. ``DEGRADED`` means the provider could not be
reached, and the caller **allows** the registration. That is the vendor's own recommendation for
GeeTest, whose sample catches every exception and returns success. It is affordable here because
the email layer still stands between an account and publishing; see
docs/proposals/email-verification.md, which also records what it costs.
"""

from __future__ import annotations

from enum import Enum


class BotCheckOutcome(Enum):
    #: The provider said yes.
    VERIFIED = "verified"
    #: The provider said no.
    REJECTED = "rejected"
    #: The token was already spent; a fresh widget run fixes it.
    DUPLICATE = "duplicate"
    #: The provider could not be reached. Allowed through, and logged as an error by the
    #: verifier so the outage is visible rather than silent.
    DEGRADED = "degraded"
