> **Historical architecture snapshot.** Current architecture is `docs/architecture.md`; long-term extension rules are `docs/architecture-evolution.md`.

# v0.6: one narrative foundation

## Boundaries

Keep Vue 3/TypeScript/Vite, a single FastAPI application and SQLite. The local reader and community reader keep their layouts and entry URLs but share `useReader`, `RouteChoices`, `ComposerFields` and the camelCase `StoryDataSource` model. Local storage, legacy normalization and API snake_case conversion live behind adapters. Local simulated counters never merge into server-authoritative counts.

Backend `routers/{auth,stories,interactions}` handle transport; corresponding services handle sessions, access and business rules; `repository.py` contains SQL-only repositories sharing explicit service-owned transactions. Business errors carry HTTP status independently of their message. Importing the application does not create a database: lifespan startup performs migrations and seeding.

## Narrative contract

Every creation currently starts an independent route containing one node. Official → A → B means:

| Node | Reading parent | Creation source | Route root | Creation depth |
| --- | --- | --- | --- | --- |
| Official | null | null | null | 0 |
| A | Official | Official | A | 1 |
| B | A | A | B | 2 |

Migration changes only those provenance fields, never prose, node IDs, author IDs or reading edges. Local imports derive metadata from reading parents instead of trusting old provenance. Broken imports fail before mutation; damaged stored components remain available for export and repair with a visible warning.

Both adapters use `hot`, `newest`, `canon`. Hot score is rounded to three decimals:

```text
4 * likes + 1.2 * plays + 3 * completions
+ 20 * completions / max(1, plays)
+ 12 / sqrt(max(0, ageHours) + 4)
```

Official-first ranking uses hot score within each group. Equal scores/times use ascending node ID. `newest` compares actual timestamps. The shared JSON fixture fixes both the data and clock for cross-language tests.

## Reading and writing

Community navigation requests the current node, direct choices with `parent_id`, and lineage; it does not reload every story node. Counters for a result set are grouped in one SQL query. Public catalog statistics and every node/lineage/interaction path respect story and personal-content visibility.

Creation and likes require a server session. HTTP errors retain their status. A 401 opens login without clearing draft, reading position or the pending action. Successful login resumes the exact action against its original node; canceling login clears it. Like intent is explicit (enable/disable), avoiding a second toggle after refreshing server state.

Publication sends an idempotency key tied to the current payload. A failed network request can be retried with the same key. Editing the draft starts a new attempt. The server scopes keys to accounts, rejects changed content under an existing key with 409, and writes node + publication event + retry record atomically. Once publication succeeds, a later read failure does not trigger another publication.

## Storage and deployment

SQLite migrations are ordered and transactional, with pre-upgrade backups and failure-on-invalid-data. Local storage uses `branchverse:mvp:v4`; v1–v3 and `branchverse.story` version 1 remain readable, with old storage retained during upgrade. There is no local/cloud synchronization in this milestone; publications gained a durable retry queue afterwards, in [publication-outbox-v0.7.md](publication-outbox-v0.7.md).

The default frontend API path is same-origin `/api/v1`. Vite proxies `/api` and `/health` to port 8000 locally. In deployment, an HTTPS reverse proxy should expose the same paths on the frontend domain. Backend settings are process environment variables; use a stable secret and Secure cookies in production.

## Acceptance

- API tests retain the original seven cases and cover ownership, visibility on all paths, personal ancestry, publication replay/conflict/rollback, lifecycle, migration backups/content preservation and bounded metric query count.
- Frontend tests cover shared navigation/components, local migration/import, matching narrative/ranking fixtures, login continuation and cancellation, session-expired drafts, stable publication retries and direct-link reading.
- CI runs `npm ci`, `npm test`, production build and the API suite.
- Browser acceptance should use `http://localhost:5173/?mode=community` to verify same-origin HttpOnly cookies, reading, register/login, likes after reload, publishing, and logout restrictions. Use an isolated test database, not real user content.

World simulation, characters/factions, revision history, AI, multimedia, offline reading synchronization and new personal-route authoring are intentionally deferred. Queueing a publication until the network returns is no longer on that list.
