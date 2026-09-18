"""The one place a timestamp is produced.

It lives in its own module because three services need it and none of them owns it: `auth` writes
account and session times, `verification` writes token expiry, and `stories` and `interactions`
write publication and event times. Having a second copy in `verification` was not a bug, but a
second spelling of one rule is how two spellings become two behaviours - and this repository's own
review checklist names "two sets of time functions" as the example of exactly that.

Every timestamp is UTC. Nothing here reads a local clock, so a deployment's timezone cannot change
what a stored time means.
"""

from __future__ import annotations

from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
