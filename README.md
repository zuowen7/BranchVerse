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

**v0.5 — local-first product + authenticated community preview**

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
- server-authoritative provenance, likes, plays and completions;
- shared community preview at `/?mode=community`;
- GitHub Actions for both web build and API tests.

## Run the original local-first product

Requirements: Node.js 20+ and npm.

```bash
npm install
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
http://localhost:5173/?mode=community
```

Swagger UI is available at `http://127.0.0.1:8000/docs`.

The backend database defaults to `server/data/branchverse.db`. Two demo story worlds are seeded automatically on an empty database.

Community v0.5 supports public account registration. Readers may browse without an account; publishing a route and liking require login. Set `BRANCHVERSE_SESSION_SECRET` to a long random value before sharing the service, and set `BRANCHVERSE_COOKIE_SECURE=1` when serving over HTTPS.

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

In v0.4 those remix fields are derived on the server. Clients cannot claim a fake branch root or depth.

## Repository structure

```text
src/
  App.vue               # original local-first product
  CommunityApp.vue      # server-backed two-user preview
  communityApi.ts       # typed API boundary
  community.css
  data/
  platform.ts
  storage.ts
  storyTools.ts
server/
  app/
    main.py
    repository.py
    database.py
    schemas.py
    seed.py
    config.py
  tests/
  requirements.txt
docs/
  references.md
  platform-v0.3.md
  backend-v0.4.md
```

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

The next milestone is to harden community sync:

- real authentication/session ownership;
- offline outbox + retry/idempotency;
- creator pages and follows;
- moderation/content permissions;
- versioned edits instead of mutable branch text;
- PostgreSQL migrations when SQLite becomes a constraint.

AI-assisted branch drafting, character/world knowledge bases, image/audio generation and interactive video should come after the two-user community loop is validated.
