# Deployment

BranchVerse ships as **one image, one process**: `uvicorn` serves the built frontend
(`dist/`) and the API (`/api/v1`, `/health`) under a **single origin**.

That single-origin property is a hard requirement, not a preference. Sessions use an
HttpOnly cookie and the frontend calls same-origin `/api/v1`; splitting the frontend onto
a separate static host breaks login on modern browsers. Keep `/api/*` and `/health`
pointing at this service under the same HTTPS domain.

First deployment? [`deploy-checklist.md`](deploy-checklist.md) is the same material written
for someone who has not deployed anything before, with the one step that silently destroys
data called out.

## Local development is unchanged

`resolve_static_dir()` only mounts `dist/` when a built `index.html` exists. A clean
checkout has none, so `npm run dev` keeps using the Vite dev server and its `/api` proxy.
Building locally (`npm run build`) does make the API serve the frontend at `:8000` — that
is the production behaviour, exercising it locally is intentional.

## Pinned dependencies and the generated lock

`server/requirements.txt` is a **generated lock**, not a file to edit by hand. It pins
`server/requirements.in` plus every transitive dependency, so the image, CI and a local
virtualenv resolve to one identical set. Editing the lock directly works until the next
regeneration silently reverts it.

Regenerate it after changing `requirements.in`:

```bash
pip install uv==0.12.3
uv pip compile server/requirements.in -o server/requirements.txt --universal --python-version 3.12
```

`--universal` is the part that matters, and `pip freeze` cannot replace it. This repository
is developed on Windows and deployed on Linux, while `uvicorn[standard]` pulls `uvloop` and
`httptools` on Linux only:

- a lock resolved for Linux alone lists `uvloop` unconditionally and then fails to install
  on a Windows development machine;
- a freeze taken on Windows omits `uvloop` entirely, so the image would quietly fall back
  to the slower pure-Python event loop.

`--universal` records that split as markers (`uvloop==0.22.1 ; sys_platform != 'win32'`) in
one file both platforms can install. CI regenerates the lock and fails if the result differs
from what is committed, so the two files cannot drift apart unnoticed.

## Option A — self-hosted Docker (compose + Caddy)

1. Create `.env` next to `docker-compose.yml`:

   ```bash
   DOMAIN=stories.example.com
   BRANCHVERSE_SESSION_SECRET=<long random value>
   BRANCHVERSE_SEED_DEMO=1
   ```

   Generate the secret with either of these — never reuse the dev placeholder:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   # or: openssl rand -base64 48
   ```

2. Point the `DOMAIN` DNS A record at the host, then:

   ```bash
   docker compose up -d --build
   ```

   Caddy obtains and renews the TLS certificate automatically.

3. Verify:

   ```bash
   curl https://stories.example.com/health
   ```

The container runs as uid `10001`, never root. Docker seeds a fresh named volume with the
image's ownership, so this works out of the box; a volume left behind by an earlier
root-owned build must be recreated (`docker compose down -v`) or chowned. Testing the image
locally over plain HTTP needs `BRANCHVERSE_COOKIE_SECURE=0`, otherwise the browser refuses
to store the session cookie.

`docker compose ps` reports health from the image's `HEALTHCHECK`, and Caddy waits for it
before starting, so traffic never reaches a half-initialised database.

## Option B — Railway / Render

Both detect the `Dockerfile` automatically.

- **Volume (mandatory).** Mount a persistent disk at `/app/data`. Without it the
  filesystem is ephemeral and every deploy or restart wipes accounts, stories and likes.
  Render calls this a Disk, Railway a Volume.
- **Environment.** Set `BRANCHVERSE_SESSION_SECRET` (long random),
  `BRANCHVERSE_COOKIE_SECURE=1`, and optionally `BRANCHVERSE_SEED_DEMO=0`.
- **Port.** The container listens on `$PORT`, defaulting to `8000`. Leave it alone unless the
  platform says otherwise — see the note below, which is the one that costs a deploy to learn.

The image is the same one you would run yourself, so moving between self-hosting and a
managed platform later costs nothing but a volume copy.

CI builds the image and smoke-tests it on every push (`.github/workflows/build.yml`), so a
Dockerfile that stopped building fails in CI rather than during your first deploy.

### Three things that only break on a platform, never locally

All three cost a deploy each to discover, and none can be reproduced with local Docker. They are
recorded here so the next deployment does not pay for them again.

**1. Railway rejects a Dockerfile containing `VOLUME`.** It reports only
`Dockerfile failed validation`, without naming the line, and the build step fails in about two
seconds. The instruction has been removed from the image, and it was never earning its keep:
`docker-compose.yml` declares the named volume explicitly and a platform mounts its own, so what
`VOLUME` actually did was create a silent anonymous volume on a bare `docker run`.

**2. The listener must follow `$PORT` and accept both address families.** These are one entry
because they present as the same confusing failure and were fixed in the same place.

Railway injects a `PORT`, per [its healthcheck docs](https://docs.railway.com/deployments/healthchecks):

> Railway will inject a `PORT` environment variable that your application should listen on. This
> variable's value is also used when performing health checks on your deployments.

And its edge reaches the service over IPv6 — the network log shows connections to
`fd12:0:b:0:2000::f:8000`. So an image that binds a fixed port, or binds IPv4 only
(`--host 0.0.0.0`), fails in a way that contradicts itself: **the platform's own healthcheck
passes while the public domain answers 502**, and not one request reaches the application log.
Each half alone looks like a different bug.

`app/serve.py` now builds the listening socket explicitly with `IPV6_V6ONLY` cleared. Binding
`::` is *not* sufficient and was measured failing: inside a container `net.ipv6.bindv6only`
defaults to `1`, so `::` accepts IPv6 and silently refuses IPv4 — trading a broken public domain
for a broken healthcheck. Both families are asserted in `server/tests/test_serve.py` rather than
assumed, because the behaviour depends on a sysctl that differs between a developer's machine and
a container.

**3. A volume mounts root-owned, so the non-root user cannot write to it.** The image runs as
uid 10001 and mounts the database at `/app/data`. On a platform the mounted volume is owned by
root, so `uid 10001` cannot create or open the SQLite file: the process crashes during startup,
the container exits, and the platform reports it as a *healthcheck* failure - which points at
networking rather than at permissions. Railway's own diagnosis says it exactly:

> The app runs as non-root user 10001, but Railway mounts the attached volume at /app/data as
> root, so the container cannot open its SQLite database file at startup and crashes, causing the
> healthcheck to time out.

The fix Railway documents is to set `RAILWAY_RUN_UID=0`, which starts the container as root so it
can write to the volume. That is a real trade - the process is no longer unprivileged - and it is
worth knowing why it is nonetheless the right call here: the volume is root-owned *by the
platform's design*, and the alternative is an entrypoint that starts as root, chowns the volume,
and drops privileges, which buys isolation only in a threat model (multi-tenant data plus code
execution inside the container) that this deployment does not have yet.

Locally this does **not** reproduce: Docker seeds a fresh named volume with the ownership of that
path in the image, so `uid 10001` works and no variable is needed. Local success is not evidence
about a platform here.

## Building the image behind a restricted network

Two failure modes show up on networks where Docker Hub is blocked or DNS-polluted. Both are
local machine settings — the repository needs no changes for either.

- **Base image metadata cannot be resolved.** Those failures surface as `auth.docker.io`
  timeouts, `Bad Gateway` responses, or connections to an unrelated IP. Add registry mirrors
  to Docker Desktop's `daemon.json` (`~/.docker/daemon.json` on Windows):

  ```json
  {
    "registry-mirrors": [
      "https://docker.m.daocloud.io",
      "https://docker.1ms.run",
      "https://hub.rat.dev"
    ]
  }
  ```

  Restart Docker Desktop, then confirm the mirrors appear under `Registry Mirrors` in
  `docker info`. Do **not** rewrite the `FROM` lines to mirror URLs as a workaround: CI runs
  on an unrestricted runner and would inherit it, and the pinned base images would drift.

- **`docker-credential-desktop not found in %PATH%`.** Docker Desktop's credential helper is
  on the GUI process's `PATH`, which a `docker build` started from a terminal does not always
  inherit. Removing the `"credsStore"` key from `~/.docker/config.json` makes Docker use
  file-based credentials instead, which is sufficient for anonymous pulls of public images.
  Restore the key if you later push to a private registry.

A passing `docker pull` is not evidence the build will work: pulls and build-time metadata
resolution do not go through the same process. Verify with an actual
`docker build -t branchverse:local .` after changing either setting.

## Environment variables

| Variable | Default | Notes |
| --- | --- | --- |
| `BRANCHVERSE_DB_PATH` | `/app/data/branchverse.db` | Put it inside the mounted volume. |
| `BRANCHVERSE_STATIC_DIR` | auto-detected | Explicitly `/app/dist` in the image. |
| `BRANCHVERSE_SESSION_SECRET` | dev placeholder | **Must** be set in production. Changing it invalidates all sessions. |
| `BRANCHVERSE_COOKIE_SECURE` | `0` | Set `1` behind HTTPS. |
| `BRANCHVERSE_CORS_ORIGINS` | localhost origins | Only needed for a separate API origin; list exact origins, never a wildcard. |
| `BRANCHVERSE_SEED_DEMO` | `1` | Set `0` to skip demo stories on a fresh database. |
| `BRANCHVERSE_DOCS_ENABLED` | `1` | Set `0` to remove `/docs`, `/redoc` and `/openapi.json`. **Required** with `COOKIE_SECURE=1`. |
| `BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS` | `10` | Per-client attempts on register/login. `0` disables throttling. |
| `BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS` | `60` | Length of the throttling window. |
| `BRANCHVERSE_TRUST_PROXY` | `0` | Key the throttle on the right-most `X-Forwarded-For` entry. Set `1` behind exactly one trusted proxy. |

The backend reads process environment variables; it does not load the root `.env`.
Vite reads the root `.env` for `VITE_BRANCHVERSE_API_URL`, which should stay `/api/v1`.

## Startup fails on unsafe configuration

`validate_settings()` refuses to boot instead of warning, because a warning is easy to
ignore and a crash is not:

- **HTTPS with the placeholder secret.** `BRANCHVERSE_COOKIE_SECURE=1` combined with the
  built-in `BRANCHVERSE_SESSION_SECRET` aborts startup. A publicly known signing key lets
  anyone forge a session.
- **HTTPS with public documentation.** `COOKIE_SECURE=1` combined with docs enabled aborts
  startup; the API surface should not be free reconnaissance. The shipped image sets
  `BRANCHVERSE_DOCS_ENABLED=0` for this reason.
- **Wildcard CORS with credentials.** A `*` entry in `BRANCHVERSE_CORS_ORIGINS` aborts
  startup, because credentialed requests are always enabled.
- **An unusable throttle budget.** A negative attempt count, a non-numeric value, or a
  zero-length window while throttling is on.

All are evaluated at import time, so a misconfigured container exits immediately rather
than serving traffic. Local development with `BRANCHVERSE_COOKIE_SECURE=0` is unaffected.

## Auth throttling

Register and login are limited per client address and answer `429` with `Retry-After`
once the budget is spent. Two deployment details matter:

- **Set `BRANCHVERSE_TRUST_PROXY=1` behind a proxy.** With it off, every visitor appears to
  come from the proxy's address and shares one budget, so legitimate users lock each other
  out. With it on, the right-most `X-Forwarded-For` entry is used, because a proxy appends
  the connection it observed.
- **The counter is per process and resets on restart.** Restarting the container is
  therefore also a throttle reset. Acceptable at this scale; a multi-instance deployment
  must move the counter to shared storage.

The full threat model, interface contract and known limitations are in
[security-hardening.md](security-hardening.md).

## Persistence and backups

The database is a single SQLite file in WAL mode. `Database.initialize()` backs it up
before applying migrations, but that is **not** a substitute for scheduled backups.

```bash
docker compose exec -T branchverse python -c \
  "import sqlite3; sqlite3.connect('/app/data/branchverse.db').backup(sqlite3.connect('/tmp/backup.db'))" \
  && docker compose cp branchverse:/tmp/backup.db "./branchverse-$(date +%Y%m%dT%H%M%S).db"
```

Two deliberate choices here. Use SQLite's backup API rather than copying the file, because
it captures the `-wal`/`-shm` state correctly. And stage the copy outside `/app/data`, so a
backup never shares a disk with the database it is meant to protect. Move the result to
storage on another machine.

## SQLite limits you are accepting

- **One writer at a time.** `Database.transaction()` uses `BEGIN IMMEDIATE` with a 10s
  timeout. Extra processes turn concurrency into `database is locked` errors, which is
  why the image pins `--workers 1`.
- **No horizontal scaling.** Multiple instances cannot share this file. Scaling out means
  moving to a managed Postgres first (see below).
- **Keep the volume on local disk.** WAL is unreliable on network filesystems such as NFS.

## Before a public launch

This is a community preview, not a production identity platform. Decide explicitly on:

- **Registration is open, and publishing waits for a confirmed address.** With
  `BRANCHVERSE_COOKIE_SECURE=1` the publishing gate is on by default, so the deployment needs a
  working mail credential (`BRANCHVERSE_RESEND_API_KEY`) and a sending domain with SPF and DKIM
  records — without those, mail lands in spam, nobody can confirm, and nobody can publish, while
  every log line still says the registration succeeded. Startup is refused when verification is on
  and no credential is present, because that failure is otherwise silent. Setting
  `BRANCHVERSE_REQUIRE_VERIFIED_EMAIL=0` is the explicit way to launch without mail.
  Still missing: password recovery, changing an address, moderation and roles.
- **The bot check is opt-in and its two halves must agree.** `BRANCHVERSE_BOT_CHECK` selects
  `off`, `turnstile` or `geetest`; the frontend widget appears only when `VITE_GEETEST_CAPTCHA_ID`
  is set at build time. A widget with the backend at `off` asks the visitor for a puzzle that
  decides nothing, and `off` with a widget configured means registration is unguarded. GeeTest is
  the default recommendation rather than Turnstile because Cloudflare's challenge pages fail for
  mainland China traffic, which is where a large share of this product's readers will be
  ([reasoning](proposals/email-verification.md#provider-choice-geetest-not-turnstile)).
- **Publishing is throttled per account, not per address.** Route creation and story creation
  share one budget (default 20 per 5 minutes), keyed by account id, so neither endpoint
  can be used to dodge the other and a shared NAT is not punished. What this does *not* stop:
  someone registering many accounts to multiply their budget, which is bounded only by the
  registration throttle, the bot check and whatever the edge provider does.
- **Backups are scheduled but local.** The service copies the database every 6 hours and
  keeps the newest 8, using SQLite's online backup API so a live write cannot tear the copy.
  A restore is proven in `server/tests/test_backups.py`. What is *not* solved: the copies sit
  on the same volume, so they survive a bad write or corruption and not the loss of the disk.
  Off-site copies are still an open decision.
- **Monitoring.** Alert on `/health` and on volume free space. During a mail outage every other
  signal stays green — registrations succeed and the API is healthy — so alert on send failures
  too, or the first symptom is readers who cannot publish.

The image already runs as a non-root user, throttles the account endpoints, hides the API
documentation, and refuses to start on an unsafe configuration — enforced rather than left
to discipline.

## Migrating to a managed Postgres (the L2 step)

This is the real architectural boundary, and it is larger than a config change.
`server/app/database.py` opens raw `sqlite3` connections, and the schema in `SCHEMA`
plus the functions in `MIGRATIONS` use SQLite-specific DDL (`AUTOINCREMENT`, `PRAGMA`
statements, `executescript` splitting on `;`). Expect to touch, at minimum:

- `Database.connect()` / `Database.transaction()` — connection and transaction handling;
- `SCHEMA` and `MIGRATIONS` — DDL and the backup/migration transaction logic;
- `Repository` — any query relying on SQLite behaviour;
- the startup migration path, which assumes a local file it can copy.

Until then, one instance plus a backed-up SQLite file is the honest ceiling.
