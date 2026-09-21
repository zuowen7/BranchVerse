"""Operator commands for the Creator grants.

`python -m app.scripts.grant_creator --handle 槐序 --note invite`
`python -m app.scripts.revoke_creator --handle 槐序`

They live here rather than behind HTTP endpoints for the same reason account deletion does: an
endpoint would need its own authentication, its own rate limiting and its own threat model, to be
used a handful of times during an invite-only beta, while a shell on the server is already the
strongest credential in the system (docs/creator-system-v0.11.md section 3.3).

Both commands run migrations first, so they work against a database the application has not started
yet, and they are safe to re-run: granting twice keeps one open grant, and revoking when there is
nothing open changes nothing.
"""
