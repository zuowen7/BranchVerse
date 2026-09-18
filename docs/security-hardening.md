# Security hardening: auth rate limiting and documentation exposure

Status: implemented in v0.6. Interface contract below is normative — the tests in
`server/tests/test_rate_limit.py`, `test_client_ip.py`, `test_docs_exposure.py` and
`test_config.py` encode it.

## 1. Goal

Two changes that a public deployment needs before it can be considered responsible:

1. **Throttle the account endpoints.** `POST /api/v1/auth/register` and
   `POST /api/v1/auth/login` are currently unthrottled.
2. **Stop publishing the API surface.** `/docs`, `/redoc` and `/openapi.json` are always
   served today.

## 2. Non-goals

- Distributed or cross-process limiting. The deployment runs a single uvicorn process
  (see `docs/deployment.md`); a shared counter would require Redis and is premature.
- Account lockout, moderation. Out of scope here. (Email verification and a bot check have
  since been added, in `docs/proposals/email-verification.md`; both are separate layers with
  their own tests, and neither replaces the throttle on this page.)
- Per-account throttling. This change throttles per client, not per handle.

## 3. Threat model

| Threat | Covered | Mechanism |
| --- | --- | --- |
| Password brute force against one account | Yes | Request throttle per client IP. |
| Credential stuffing across many accounts | Partly | One IP exhausts its budget regardless of which handle it probes. Distributed sources are not covered (non-goal). |
| Argon2 CPU exhaustion (unauthenticated DoS) | Yes | The check runs **before** `AuthService.login`, so a throttled request never reaches password verification. |
| Account enumeration by timing or error shape | Yes | Register and login are throttled under the same policy; responses stay `401 invalid handle or password` either way. |
| Account enumeration through the verification resend | Yes | `POST /api/v1/auth/request-verify-token` answers `202` whether the address is unknown, already confirmed, or waiting, so the answer carries no information. |
| Using the resend endpoint as a mail bomb | Yes | It spends the same auth throttle under its own action name, so it cannot be used to reset the login budget either. |
| Mass account creation (spam) | Yes | Register is throttled under the same policy. |
| API surface discovery from public docs | Yes | Swagger/ReDoc/OpenAPI become opt-in. |
| Client IP spoofing to evade the throttle | Yes | `X-Forwarded-For` is ignored unless `BRANCHVERSE_TRUST_PROXY=1`, and even then only the right-most hop is read. |

## 4. Design: rate limiting

### 4.1 Algorithm

A **sliding window log** per key: a deque of `monotonic()` timestamps.

Chosen over a fixed window because a fixed window allows a 2× burst across a boundary
(e.g. limit 10/minute permits 20 requests in a two-second span straddling the minute
tick). Chosen over a token bucket because the log makes `Retry-After` exact and the
refusal condition trivial to test.

Cost: memory is `limit` timestamps per key, which is bounded by configuration.

### 4.2 What counts

Every request reaching the endpoint **consumes one unit, including successful ones.**

Counting only failures would be friendlier to legitimate users, but it forces password
verification to run before the decision, which reinstates the Argon2 DoS above. Ordering
safety above per-user convenience is the deliberate trade here.

Requests rejected by body validation (`422`) never reach the endpoint and therefore do
not consume a unit. This is acceptable: producing a `422` costs no password hashing.

### 4.3 Failure mode

The limiter **fails closed**: exhausted budget produces `429`. It never raises on its own
account, and `BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS=0` disables it explicitly for local
work. A misconfigured limiter therefore cannot take the site down silently.

### 4.4 Memory bound

An attacker with many source addresses could otherwise grow the key table without limit.
The limiter tracks at most `max_keys` keys (default `10000`) and evicts the
least-recently-checked key when full. Eviction resets that key's budget, which is the
correct failure direction: a flood degrades the throttle, it does not exhaust the process.

### 4.5 Concurrency

FastAPI runs synchronous endpoints in a thread pool, so `check()` is guarded by a
`threading.Lock`. Without it, two concurrent attempts could both observe `len(window) ==
limit - 1` and both be allowed.

## 5. Design: client identity

Which address becomes a throttle key depends on how many proxies are in front, and getting it
wrong is silent: the limits keep working, they just stop meaning anything.

| `TRUST_PROXY` | `BEHIND_CLOUDFLARE` | Key comes from |
| --- | --- | --- |
| 0 | 0 | the socket peer; no header can influence it |
| 1 | 0 | the right-most `X-Forwarded-For` entry, which the single trusted hop appended |
| 1 | 1 | `CF-Connecting-IP`, falling back to the forwarded chain |

The middle row is the one that breaks when Cloudflare is added. Cloudflare appends its own
address, so it becomes the right-most entry and every visitor ends up behind one shared
budget — the site gets ten logins a minute in total. `BEHIND_CLOUDFLARE=1` reads the header
Cloudflare sets for the real client instead.

**The flag is a trust decision with a prerequisite.** A request that reaches the origin
without passing through Cloudflare can set `CF-Connecting-IP` itself and choose its own key,
which is indistinguishable from having no limit. Before turning it on, remove every path that
skips Cloudflare — most often the platform's own generated domain — or add a shared secret
header at the edge and require it here.

Startup refuses `BEHIND_CLOUDFLARE=1` with `TRUST_PROXY=0`, because the fallback would then be
the platform's edge rather than the visitor.

The throttle key is `"{action}:{client_ip}"`. Resolving the client IP correctly is the
part most likely to be wrong, in both directions:

```text
BRANCHVERSE_TRUST_PROXY=0 (default)
    key = request.client.host

BRANCHVERSE_TRUST_PROXY=1 and X-Forwarded-For present
    key = the RIGHT-MOST entry of X-Forwarded-For, if it parses as an IP
    otherwise fall back to request.client.host
```

**Why right-most.** Caddy's `reverse_proxy` *appends* the connection's IP to any incoming
`X-Forwarded-For`. A client sending `X-Forwarded-For: 9.9.9.9` therefore produces
`9.9.9.9, <real-peer>`. Reading the left-most entry — the common mistake — would hand
budget evasion to the attacker. Only the entry the trusted proxy itself observed is
trustworthy, and that is the last one.

**Why the IP parse check.** A non-IP value falls back to the socket peer instead of
becoming a key, so arbitrary attacker-controlled strings cannot enter the key space.

**Why it is off by default.** With the flag off, no header can influence the key at all.
Turning it on is only correct when exactly one trusted proxy sits in front and appends
the header. Adding a second hop requires revisiting this rule.

**Failure mode it prevents.** Deployed behind Caddy with the flag off, every request
resolves to the proxy's container IP, so the whole site shares one budget and legitimate
users lock each other out after `limit` attempts in a window. The image therefore sets
`BRANCHVERSE_TRUST_PROXY=1`.

## 6. Design: documentation exposure

`docs_url`, `redoc_url` and `openapi_url` are set to `None` when
`BRANCHVERSE_DOCS_ENABLED` is false, so the routes do not exist rather than 403: there is
nothing to fingerprint.

Because "remember to turn it off" is not a control, `validate_settings` **refuses to
start** when `BRANCHVERSE_COOKIE_SECURE=1` (i.e. an HTTPS deployment) is combined with
docs enabled. This mirrors the existing placeholder-secret gate. Developers keep Swagger
locally, where `cookie_secure` is false.

## 7. Configuration interface

| Variable | Type | Default | Meaning |
| --- | --- | --- | --- |
| `BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS` | int ≥ 0 | `10` | Requests allowed per window per client. `0` disables throttling. |
| `BRANCHVERSE_AUTH_RATE_LIMIT_WINDOW_SECONDS` | int ≥ 1 | `60` | Window length in seconds. |
| `BRANCHVERSE_TRUST_PROXY` | bool | `0` | Read the right-most `X-Forwarded-For` entry. |
| `BRANCHVERSE_DOCS_ENABLED` | bool | `1` | Serve `/docs`, `/redoc`, `/openapi.json`. |

Boolean parsing accepts `1/true/yes`; anything else is false.

Startup is refused (`ConfigurationError`) when:

- `BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS` is negative;
- `BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS > 0` and the window is not ≥ 1;
- `BRANCHVERSE_COOKIE_SECURE=1` and docs are enabled;
- the session secret is still the built-in placeholder while `COOKIE_SECURE=1`;
- `BRANCHVERSE_CORS_ORIGINS` contains `*`.

## 8. HTTP interface

### Limited endpoints

`POST /api/v1/auth/register`, `POST /api/v1/auth/login`.

Each action keeps its own budget: exhausting `login` does not block `register`.

Unchanged endpoints: `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, and every
read/act path under `/api/v1/stories`, `/api/v1/nodes`, `/api/v1/events`.

### Denial response

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 42
Content-Type: application/json

{"detail": "too many attempts, try again later"}
```

`Retry-After` is always an integer ≥ 1: the whole seconds until the oldest in-window
attempt leaves the window. A `0` would invite an immediate retry that is still refused.

No `X-RateLimit-*` headers are sent. They would tell an attacker exactly how much budget
remains; the client learns only "refused, wait N".

### Errors that are not throttling

| Case | Status | Body |
| --- | --- | --- |
| Duplicate handle | `409` | `{"detail": "handle already exists"}` |
| Wrong password / unknown handle | `401` | `{"detail": "invalid handle or password"}` |
| Invalid body | `422` | FastAPI validation detail, no unit consumed |

## 9. Observability

Denials are ordinary `429` responses in the access log. There is no separate counter yet;
adding structured logging and metrics is tracked in `docs/deployment.md` as a launch item.

## 10. Test strategy

| Level | File | Covers |
| --- | --- | --- |
| Unit | `test_rate_limit.py` | Window arithmetic with an injected clock, disable switch, key isolation, LRU eviction, `Retry-After` bounds |
| Boundary | `test_rate_limit.py` | Exactly-at-limit, `limit + 1`, zero-second window rejection, exact expiry instants |
| Concurrency | `test_rate_limit.py` | N threads racing one key admit exactly `limit` |
| Unit | `test_client_ip.py` | Header ignored when untrusted, right-most hop selection, spoofed leading entries, non-IP fallback, missing header |
| Integration | `test_rate_limit.py` | Real `TestClient` traffic through the wired app: `429` plus `Retry-After`, budget isolation per IP, `422` not consuming |
| Integration | `test_docs_exposure.py` | Routes absent when disabled, present when enabled, API unaffected |
| Config | `test_config.py` | Every refusal rule and every accepted value |
| End-to-end | `test_rate_limit.py` | register → me → logout → login → exhaust → `429` → public browsing unaffected |

## 11. Known limitations

- Per-process only. A future multi-worker or multi-instance deployment must move the
  counter to shared storage, at the same time as the Postgres migration.
- Budgets reset on restart. Restarting is therefore a throttle reset; acceptable while
  the API is not under sustained attack.
- Distributed sources are not mitigated. Referenced IPs from many machines each get a
  full budget. A real defense needs a WAF or a shared, reputation-aware limiter.
- No account lockout. A single targeted account can still be probed from many addresses.
- The publishing budget is keyed by account, so registering more accounts multiplies it.
  Registration is itself throttled per address, which bounds that at the cost of nothing more
  than patience. Only a reputation-aware limiter or a WAF closes it properly.
- The publishing budget shares the auth limiter's process-local weakness: it resets on restart
  and would need shared storage before a multi-instance deployment.
