> **Historical document.** This records the v0.4 backend milestone. Current backend truth is `docs/architecture.md` plus tests.

# v0.4 — real community backend

v0.3 modeled multi-story content, local creator identity, branch provenance and ranking signals in the browser. v0.4 moves the shared state that must be authoritative onto a server while keeping the original local-first demo intact.

## Server-authoritative invariants

The backend computes these values instead of trusting the client:

- `branched_from_node_id`
- `branch_root_node_id`
- `branch_depth`
- reaction counts
- play/completion counts
- hot score

A client submits only the intended parent, content, author id and route kind. This prevents fabricated remix ancestry.

## Stack

- FastAPI
- SQLite
- Pydantic
- pytest
- Vue community preview at `/?mode=community`

SQLite is deliberate: the current goal is to validate two-user community behavior, not operate a large social network. The repository layer can later move to PostgreSQL without changing branch semantics.

## API surface

- `GET /health`
- `PUT /api/v1/users/{id}`
- `GET|POST /api/v1/stories`
- `GET /api/v1/stories/{id}`
- `GET|POST /api/v1/stories/{id}/nodes`
- `GET /api/v1/nodes/{id}`
- `GET /api/v1/nodes/{id}/lineage`
- `PUT|DELETE /api/v1/nodes/{id}/reactions/like`
- `POST /api/v1/events`

## First real two-user test

1. Start API on one machine or LAN-accessible host.
2. Open `/?mode=community` in two browsers.
3. Give each browser a different handle.
4. User A creates a branch.
5. User B refreshes the story, enters A's branch, likes it, then creates a child branch.
6. Check `/api/v1/nodes/{child}/lineage`: the server should preserve A → B ancestry.

## Important limitations

This is still a prototype. It intentionally lacks:

- production authentication/session ownership;
- permissions and moderation;
- revision history for edits;
- offline outbox/retry/idempotency;
- database migrations;
- creator pages and follows;
- revenue accounting;
- AI/video generation.

The next milestone should harden identity and sync semantics before adding generative media.
