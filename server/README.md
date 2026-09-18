# BranchVerse Community API v0.6

FastAPI + SQLite backend for the first shared-community prototype.

```bash
cd server
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000/docs` for Swagger UI. Documentation routes are controlled by
`BRANCHVERSE_DOCS_ENABLED`; when it is `0`, `/docs`, `/redoc` and `/openapi.json` do not
exist. Startup is refused if documentation is enabled while `BRANCHVERSE_COOKIE_SECURE=1`.

The database defaults to `server/data/branchverse.db`; the two demo stories are seeded when the database is empty.

Public registration uses an HttpOnly session cookie. Set `BRANCHVERSE_SESSION_SECRET` to a long random value before sharing the server, and use `BRANCHVERSE_COOKIE_SECURE=1` behind HTTPS. Browsing remains public; publishing and likes require a logged-in account, and publishing additionally requires a confirmed email address wherever verification is on.

Run tests with:

```bash
cd server
python -m pytest -q
```

Environment variables:

- `BRANCHVERSE_DB_PATH`
- `BRANCHVERSE_CORS_ORIGINS`
- `BRANCHVERSE_SEED_DEMO=0` to disable seed data
- `BRANCHVERSE_SESSION_SECRET` for hashing session tokens; changing it invalidates existing sessions
- `BRANCHVERSE_COOKIE_SECURE=1` for HTTPS deployments (`0` for local HTTP)
- `BRANCHVERSE_DOCS_ENABLED=0` to remove `/docs`, `/redoc` and `/openapi.json`; required whenever `BRANCHVERSE_COOKIE_SECURE=1`
- `BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS` / `BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS` for the auth throttle (`0` attempts disables it)
- `BRANCHVERSE_TRUST_PROXY=1` to key the throttle on the right-most `X-Forwarded-For` entry; only behind exactly one trusted proxy
- `BRANCHVERSE_BOT_CHECK=off|turnstile|geetest` for the registration bot check, with `BRANCHVERSE_TURNSTILE_SECRET` or the `BRANCHVERSE_GEETEST_CAPTCHA_ID`/`BRANCHVERSE_GEETEST_CAPTCHA_KEY` pair behind it
- `BRANCHVERSE_REQUIRE_VERIFIED_EMAIL` to force the publishing gate on or off; by default it follows `BRANCHVERSE_COOKIE_SECURE`
- `BRANCHVERSE_RESEND_API_KEY` and `BRANCHVERSE_MAIL_FROM` for mail delivery; without a key the link is printed to the log instead
- `BRANCHVERSE_PUBLIC_URL` for the origin verification links point at
- `BRANCHVERSE_VERIFY_TOKEN_TTL_MINUTES` for how long a confirmation link stays valid (default 1440)

Startup is refused on an unsafe combination rather than warned about: HTTPS with the
placeholder secret, HTTPS with documentation enabled, a wildcard CORS origin, or an
unusable throttle budget. See [security hardening notes](../docs/security-hardening.md).

The backend reads process environment variables. From the repository root, for example:

```powershell
$env:BRANCHVERSE_SESSION_SECRET = 'replace-with-a-long-random-secret'
$env:BRANCHVERSE_COOKIE_SECURE = '0'
cd server
python -m uvicorn app.main:app --reload --port 8000
```

On macOS/Linux use `export BRANCHVERSE_SESSION_SECRET='...'` and `export BRANCHVERSE_COOKIE_SECURE=0`. Omit `BRANCHVERSE_DB_PATH` to use the default repository database; an explicitly configured relative path resolves from the shell's current directory.

## Access and publication

- Auth: `POST /api/v1/auth/register`, `/login`, `/logout`; `GET /api/v1/auth/me`. Register and login are throttled per client address and answer `429` with `Retry-After` once the budget is spent — including on success, and before any password hashing. Logout, `me` and every story/node/event route are never throttled.
- Email confirmation: `POST /api/v1/auth/request-verify-token` and `/verify`. Registration takes an optional `email`; when this deployment asks for a confirmed address it is required, and the refusal is `400 REGISTER_EMAIL_REQUIRED`. A taken address is `409 REGISTER_EMAIL_TAKEN`. The resend endpoint always answers `202` whatever the address, so it cannot be used to ask whether someone has an account here, and it spends the auth throttle under its own action name so a resend cannot reset the login budget. `/verify` needs no session, which is what lets a link be followed from a mail client on any device. Refusals carry `VERIFY_BAD_TOKEN` or `VERIFY_ALREADY_VERIFIED`; both mean "ask for a new link", and they are distinct so a double-submit does not read as an attack.
- What confirmation gates: publishing a route and creating a story (`403 EMAIL_NOT_VERIFIED`). Reading, liking and the catalog never wait for it — reading is the primary act on this platform and needs no identity.
- Account responses carry `email` and `email_verified`. `email_verified` is a boolean derived from the stored timestamp, so a client never has to decide what "confirmed" means.
- Registration carries a hidden field (`company_website`) that no person can see or fill. A submission that fills it is refused with the same wording and code as a failed provider check, so a script cannot learn which field gave it away; the refusal is logged, and it never reaches the provider, so it does not spend a metered verification. Inert while `BRANCHVERSE_BOT_CHECK=off`.
- Deleting an account is a command rather than a route: `python -m scripts.delete_account <handle>` from `server/`. An endpoint would need its own authentication, rate limiting and threat model to be used a few times a year, and a shell on the server is already the strongest credential here. It removes the address, the password hash, the sessions, the confirmation tokens and the likes, and *anonymises* the account's routes to a `@deleted` author instead of deleting them: `nodes.parent_id` is `ON DELETE RESTRICT` and is what navigation, lineage and the choice lists are built on, so removing a node would break the routes that branch from it. What stays and what goes is written out in [PRIVACY.md](../PRIVACY.md).
- Story creation requires login; the owner comes from the session. Only that owner may create official nodes.
- Catalog lists public stories only. Unlisted stories allow direct links; private stories require their owner. Node reads, lineage, likes and events share the same access policy. Personal nodes and their hidden ancestry cannot leak through public descendants.
- `POST /api/v1/stories/{id}/nodes` accepts an optional `Idempotency-Key` (1–128 characters). Same account/key/content returns the original node; changed content returns 409. Publication and the server-generated publication event commit together.
- Client `/events` only accepts `play`, `complete`, `branch_open`. Counters represent visits, not distinct readers. Client bodies never decide owner, author or event user identity.
- `GET /api/v1/stories/{id}/nodes?parent_id={nodeId}&ranking=hot` fetches direct choices. `newest` and `canon` are the other ranking names. Counters use a grouped query, not a query per node.

The frontend uses `/api/v1` and Vite's proxy by default. For production, forward `/api/*` and `/health` unchanged to this service under the frontend's HTTPS domain. Leave `/api/v1` as the frontend base, enable Secure cookies, and configure exact trusted CORS origins if you intentionally use a separate API origin. Do not configure wildcard origins with credentials.

## Database upgrades and recovery

Initialization, ordered migrations and optional demo seeding run only during application startup. `schema_migrations` records completed versions. Existing v0.5 data needs no reset: pending migrations create a consistent SQLite backup named `branchverse.db.backup-<UTC timestamp>.sqlite3` next to the database, then change schema/provenance in a transaction. Unchanged node IDs, authors, content, reactions, accounts and sessions are retained. Invalid graphs or foreign keys abort startup and roll back; no anomalous rows are silently deleted.

Two properties of this upgrade path are load-bearing and easy to break:

- The **baseline is skipped when its tables already exist**. The baseline applies `SCHEMA`, and `SCHEMA` moves forward with every release, so running it over an older database would build today's indexes on yesterday's columns and refuse to start. Migrations upgrade existing data; the baseline only creates it.
- A skipped baseline is **not recorded**, so a v0.5 upgrade starts its history at 2 rather than claiming a migration that never ran. A history is valid if it is contiguous and starts at 1 or 2.

Adding a column to `SCHEMA` is not enough on its own: it also needs a migration, and `test_a_fresh_database_and_an_upgraded_one_end_up_identical` exists to catch the case where the two paths drift.

Keep backups private: they contain account hashes and content. To recover, stop every API process, retain a copy of the current database and any `-wal`/`-shm` files, then restore the selected backup to the configured database path in a clean directory. Do not mix an older database with a newer WAL. Restore the v0.5 application too if reverting the upgrade itself. For an invalid legacy graph, repair the explicitly reported data in a copy and retry; do not delete the live database as a workaround.

This remains a local/small-group preview, not a full production identity platform: password recovery, address changes, OAuth, moderation and roles remain outside this version.
