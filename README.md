# BranchVerse

> From fixed stories to personalized story worlds.

BranchVerse is a local-first prototype for community-driven interactive storytelling. Readers play stories like visual novels, creators can branch from any narrative node, and every community branch preserves where it came from.

The product idea is a **story platform**, not just another visual-novel editor:

```text
shared canon
   │
   ├── community route A
   │      ├── route A1
   │      └── route A2
   │
   └── community route B
          └── personal continuation
```

Most users only need to **watch / read / choose**. A smaller creator group extends the graph.

## Current status

**v0.8 — paper interface, durable writing, deployable releases**

The repository includes:

- multi-story catalog with independent reading progress;
- Galgame-style story playback;
- canonical and community routes;
- “create from here” from any narrative node;
- creator identity and branch provenance;
- route ranking and interaction signals;
- visual story graph and creator workbench;
- portable `branchverse.story` JSON;
- FastAPI + SQLite community backend;
- public registration and server-owned password sessions;
- email confirmation and password recovery (single-use, hashed, TTL'd tokens; a reset revokes every
  existing session);
- server-authoritative provenance, likes, plays and completions;
- shared community preview at `/?mode=community`;
- a formal Library and Reader at `/` and `/story/:storyId/read/:nodeId`, with shareable node
  links and a production fallback that serves the app shell for any front-end route;
- a Creator Studio at `/studio` for starting Original Stories, and CLI-gated Creator grants;
- shared reader navigation, route choices and composer controls;
- versioned, backed-up data migrations and retry-safe publication;
- a durable publication outbox: a route that could not be sent waits in local storage and
  retries under its original idempotency key, across reloads and sign-ins;
- per-client throttling on registration and login, with `Retry-After`;
- Swagger, ReDoc and OpenAPI exposure under explicit configuration;
- single-image deployment: Dockerfile, compose + Caddy, and a CI image smoke test;
- GitHub Actions for frontend tests, production build, API tests and the container.

## Run the original local-first product

Requirements: Node.js 22+ and npm.

```bash
npm ci
npm run dev
```

Open the Vite URL normally, for example `http://localhost:5173/`.

## Run the shared-community preview

Start the API in a second terminal:

```bash
cd server
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Then open:

```text
http://localhost:5173/
```

That is the Library. A story opens at `/story/<storyId>`, and the node a reader is on is part of
the address (`/story/<storyId>/read/<nodeId>`), so a node can be linked and reloaded. The
local-first product moved to `/lab`; the old `?mode=community` form still works, because that is
what verification and password-reset mail already sent.

Swagger UI is available at `http://127.0.0.1:8000/docs` for local work. Set
`BRANCHVERSE_DOCS_ENABLED=0` to remove `/docs`, `/redoc` and `/openapi.json`; that is
mandatory once `BRANCHVERSE_COOKIE_SECURE=1`, and startup is refused if both are set.

The backend database defaults to `server/data/branchverse.db`. Two demo story worlds are seeded automatically on an empty database.

Readers may browse public stories without an account; publishing a route and liking require login. Starting a brand-new **Original Story** additionally requires a Creator grant, which is how the first creators are invited rather than a role anyone can claim — normal members may continue any published route and derive a **Variant** from a node whose story allows it. Grant and revoke with `python -m app.scripts.grant_creator --handle <handle> --note invite` (see [docs/creator-system-v0.11.md](docs/creator-system-v0.11.md)). A new Story begins as a private draft and appears in the catalogue only after it is published. Set `BRANCHVERSE_SESSION_SECRET` to a long random value before sharing the service, and set `BRANCHVERSE_COOKIE_SECURE=1` when serving over HTTPS. Sessions last 30 days.

Registration and login are throttled per client address — 10 attempts per 60 seconds by default — and answer `429` with a `Retry-After` header once the budget is spent. Tune or disable with `BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS` and `BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS`; behind a reverse proxy set `BRANCHVERSE_TRUST_PROXY=1` so the throttle keys on the real client rather than on the proxy. See [security hardening notes](docs/security-hardening.md).

The frontend defaults to same-origin `/api/v1`. Vite proxies `/api` and `/health` to `http://127.0.0.1:8000`, so a page opened at `localhost:5173` keeps its session cookie on `localhost`. Remove an old absolute `VITE_BRANCHVERSE_API_URL` override to use this default. For deployment, serve the frontend and reverse-proxy those two paths under the same HTTPS domain. Explicit API URL and CORS configuration remain supported; browsers may restrict cookies across different sites.

`.env.example` documents both frontend and backend settings. Vite reads a root `.env` automatically; the backend reads process environment variables, not that file. See [server/README.md](server/README.md) for shell examples and migration recovery.

Unlisted stories do not appear in the catalog and can be opened at `/story/STORY_ID` (optionally
`/story/STORY_ID/read/NODE_ID`, or the older `/?mode=community&story=STORY_ID&node=NODE_ID`).
Private stories are visible only to their owner. Existing personal routes are visible only to
their author, subject to story access; new personal routes are not enabled.

## Why provenance matters

A normal branching-story engine only needs:

```text
parent node -> child node
```

A community platform also needs:

```text
who authored this branch?
which node did it branch from?
was the source already another community branch?
what is the branch root/depth?
```

Each creation is an independent one-node route. For official → A → B, A's route root is A and B's is B; B's creation source is A and its depth is 2. `parent_id` connects reading choices, `branched_from_node_id` records the creation source, and `branch_root_node_id` identifies that route's first node. Local creation, import, migrations and server publication share this rule.

Existing IDs, prose, authors, likes and reading progress are preserved. Backend migration runs at startup, backs up existing databases first, and rolls back/stops on invalid data. Local v1–v3 storage and version-1 `branchverse.story` files remain supported; the new local state uses v4, retaining the original storage and backup during upgrade.

## Repository structure

```text
src/
  main.ts               # mounts the router
  router.ts             # public URLs: library, story, node, verify, reset, /lab
  routerPaths.ts        # path/query -> reader position, and the legacy shapes
  App.vue               # local-first product, reached at /lab
  CommunityApp.vue      # server-backed Library and Reader
  communityApi.ts       # typed API boundary
  community.css
  adapters/             # local storage and API domain adapters
  composables/          # shared navigation and community session workflow
  components/           # shared choice list and composer fields
  domain/               # route rules, outbox rules and the data-source contract
  data/
  outboxStorage.ts      # durable queue of community routes not yet accepted by the server
  storage.ts
server/
  app/
    main.py
    repository.py
    database.py
    schemas.py
    seed.py
    config.py
    routers/            # auth, stories, interactions HTTP boundaries
    services/           # access policies, sessions, route rules and transactions
  tests/
  requirements.txt
docs/
  references.md
  platform-v0.3.md
  backend-v0.4.md
  architecture-v0.6.md
  deployment.md
  security-hardening.md
```

## Verify

```bash
npm test
npm run build
cd server
python -m pytest -q
```

The Python and TypeScript rule tests use `tests/fixtures/narrative-contract.json` as the same ancestry/ranking fixture. See [v0.6 architecture and acceptance notes](docs/architecture-v0.6.md).

## Product principles

1. **Play first, create second.** Writing is not an entry requirement.
2. **Shared canon remains important.** Personalization should not erase common cultural context.
3. **Branch from any meaningful node.**
4. **Preserve provenance.** Community remix needs attribution.
5. **Make authoritative data authoritative.** Remix ancestry and global metrics belong on the server.
6. **Authoring must be testable.** Edit → validate → play should be one short loop.
7. **AI is optional creator leverage, not mandatory playback UX.**
8. **Video comes after the text/community loop works.**

## Open-source references

We studied interaction and architecture patterns in ink/Inky, Twine, Monologue, Tuesday JS, and Go Flow. BranchVerse is not a fork of those projects; source code was not copied. See [docs/references.md](docs/references.md).

## Next

The implemented product is currently v0.8. The next work is deliberately staged rather than one
large rewrite:

1. **v0.10 account flow** — make verification a real account state and resume blocked actions
   cleanly.
2. **v0.11 text platform** — turn the community preview into the formal Library/Reader product,
   then add the audited Creator/Variant Story foundation.
3. **v0.12 reader experience** — add continuous immersive reading, search, Story Map and Story
   Lineage on top of the same narrative data.

Before implementing those plans, use:

- `docs/architecture.md` for what exists now;
- `docs/architecture-audit-2026-09-18.md` for known plan corrections;
- `docs/architecture-evolution.md` for extension/maintainability boundaries.

The project intentionally stays a FastAPI + SQLite modular monolith while that is sufficient.
PostgreSQL, external search, object storage, workers, AI orchestration and multimodal playback are
migration paths, not current dependencies. They should be introduced only when a validated feature
or measured operational constraint requires them.

AI-assisted drafting, character/world knowledge bases, image/audio generation and interactive
video remain after the text/community loop is validated.
