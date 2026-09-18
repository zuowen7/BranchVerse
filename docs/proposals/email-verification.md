# Proposal: email registration and verification

Status: **implemented** for slices 1–4 (provider seam and GeeTest, schema and mailer, endpoints
and gate, frontend). Slice 5 (deployment records) and slice 6 (honeypot) remain open, and the
sections below that describe them are still proposals rather than descriptions.

Three things were decided differently from the first draft while building it, and each is
recorded where it happened:

- **The baseline is skipped on a database that already has its tables.** Adding an index on
  `users(email)` to `SCHEMA` gave every existing deployment `no such column: email` at startup,
  because migration 1 applies `SCHEMA` and `SCHEMA` moves forward with each release. Found by
  running the upgrade against a real v0.5 file rather than by reading the code.
- **The verification link is `/?mode=community&verify=...`, not `/verify?...`.** The frontend is a
  single page served at `/`, so a path segment would need server rewrite rules and would 404 on
  any static host that resolves paths before the app loads.
- **Whether publishing waits for a confirmed address is derived from the deployment** rather than
  being always on: on wherever `COOKIE_SECURE=1`, off locally, overridable with
  `BRANCHVERSE_REQUIRE_VERIFIED_EMAIL`. Otherwise a fresh clone could not publish a route without
  a mail account.

## What the reference implementations do

Read from [fastapi-users' route contract](https://fastapi-users.github.io/fastapi-users/11.0/usage/routes/),
which is the closest open-source equivalent to this stack. Five things are worth copying
exactly, and one is worth deliberately not copying.

**1. The resend endpoint always answers 202.** `POST /request-verify-token` returns `202
Accepted` whether or not the address exists, is active, or is already verified. Anything else
turns the endpoint into a way to ask "does this person have an account here?" — a question a
story platform should not answer for strangers.

**2. Errors are machine-readable codes, not prose.** `REGISTER_USER_ALREADY_EXISTS`,
`VERIFY_USER_BAD_TOKEN`, `VERIFY_USER_ALREADY_VERIFIED`. The frontend needs to branch on these,
and branching on displayed text is how translations break behaviour.

**3. The verification token is short-lived, single-use, and carries the address it was issued
for.** Verifying checks that the token's address is still the user's current one, so changing
an address invalidates a token sent to the old one.

**4. Hash the token at rest.** [nhost's fix](https://github.com/nhost/nhost/pull/4421) is the
pattern: "hash email OTP, make it single-use, and shorten its TTL". A verification token is a
password with a short life. A leaked backup, a SQL injection, or a stolen disk must not hand
over working links, for the same reason password hashes are hashed.

**5. Sending mail is a rate-limited action.** The resend endpoint makes the server send email
to an address a stranger chose. Left unthrottled it is an email-bombing tool pointed at
whoever the attacker names.

**The part not to copy: blocking login until verified.** fastapi-users answers
`LOGIN_USER_NOT_VERIFIED` and refuses the session. This product's first principle is play
first, create second: reading is the primary act and needs no identity. So verification gates
the **writes** — publishing a route and creating a story — and nothing else.

## Design

### Schema (v1 → v2, one migration)

```sql
ALTER TABLE users ADD COLUMN email TEXT;                    -- null for accounts that predate this
ALTER TABLE users ADD COLUMN email_verified_at TEXT;

CREATE UNIQUE INDEX users_email_unique ON users(email) WHERE email IS NOT NULL;

CREATE TABLE email_tokens (
  token_hash TEXT PRIMARY KEY,   -- sha256 of the token; the token itself is never stored
  user_id    TEXT NOT NULL,
  purpose    TEXT NOT NULL,      -- 'verify' now, 'reset' later
  email      TEXT NOT NULL,      -- the address this token was issued for
  expires_at TEXT NOT NULL,
  used_at    TEXT,
  created_at TEXT NOT NULL
);
```

A partial unique index rather than a NOT NULL column: existing rows have no address, and
inventing one would be a lie. New registrations require an address at the schema-adjacent
layer instead.

`purpose` exists now so password reset does not need a second table later.

### Endpoints

| Route | Request | Responses |
| --- | --- | --- |
| `POST /api/v1/auth/register` | `handle`, `display_name`, `password`, `email` | `201`; `409 REGISTER_EMAIL_TAKEN`; `409 REGISTER_HANDLE_TAKEN` |
| `POST /api/v1/auth/request-verify-token` | `email` | always `202`, throttled |
| `POST /api/v1/auth/verify` | `token` | `200`; `400 VERIFY_BAD_TOKEN`; `400 VERIFY_ALREADY_VERIFIED` |

`request-verify-token` spends the auth throttle under a third action name, so a resend cannot
be used to reset the login budget.

### Mail delivery

```python
class Mailer(Protocol):
    def send_verification(self, to: str, link: str) -> None: ...
```

- `ConsoleMailer` — prints the link. The default, so local development needs no account and
  works offline.
- `ResendMailer` — `POST https://api.resend.com/emails` with `BRANCHVERSE_RESEND_API_KEY`.

Settings: `BRANCHVERSE_RESEND_API_KEY`, `BRANCHVERSE_MAIL_FROM`, `BRANCHVERSE_PUBLIC_URL` (the
origin the verification link points at).

**Startup refusal, matching the existing ones:** an HTTPS deployment with no mailer configured
refuses to start. Otherwise registration succeeds, no mail arrives, and every account is
permanently unverifiable — a failure that looks like success. This is the same reasoning as the
existing refusals for a placeholder secret and public API docs.

**A failed send does not fail the registration.** The account exists and is real; the user
retries through the resend endpoint. Failing the registration would let a mail outage silently
discard sign-ups.

### The verification link

`{BRANCHVERSE_PUBLIC_URL}/?mode=community&verify=...` — the community page reads the token and
calls the API. A query parameter rather than a path, because the frontend is a single page served
at `/`: a path segment needs server rewrite rules and 404s on any static host that resolves paths
before the app loads. The token is never part of the path, so it stays out of the API's own
request logs and out of any referrer derived from the URL's path.

## Bot registration

Email verification proves an address is real. It does not prove a person is behind it: a script
with a working inbox satisfies it. These are two different gates and neither replaces the other.

Layered, cheapest first:

| Layer | Stops | Cost |
| --- | --- | --- |
| **Turnstile** on the form | Scripted submission | Free, unlimited verifications, no user interaction for most visitors |
| **Email verification** | Scripts without a working inbox | The mailer from the section above |
| **Disposable-address blocking** | The cheap version of the above | A list to maintain |
| **The existing register throttle** | Volume from one address | Already built |
| **A honeypot field** | Naive bots that fill every input | A hidden input and one comparison |

`fastapi-users` does not cover this, because it is not an auth-flow concern — it is a
form-abuse concern, and Cloudflare is the right place to solve it.

### Why this changes the order of work

Turnstile **does not require the domain to be proxied through Cloudflare**
([plans](https://developers.cloudflare.com/turnstile/plans/index.md)). It is a widget on one
form plus a server-side check, available on the free plan with unlimited verifications. So bot
protection can land before the Cloudflare proxy work, rather than after it — and it is worth
doing before the proxy, because registration is the endpoint that bots actually target.

Turnstile's own clickjacking, origin, and pre-clearance handling is documented separately; the
integration here is the three steps Cloudflare documents: create a widget, add the client
snippet, **validate the token on the server**
([Cloudflare's guide](https://developers.cloudflare.com/use-cases/solutions/protect-sensitive-forms-fraud-abuse/)).

### The design decisions that matter

**An unreachable provider allows the registration, loudly.** A timeout, a DNS failure, a
non-200 or an unparseable body is the provider's problem, not the visitor's, so it does not
become their problem. The rule has one shape for both providers and is spelled out under
"Reaching the provider" below: a request that carries no valid token is still refused, because
that path reaches the provider and the provider says no. The addition to the vendor's own
behaviour is that ours logs and counts the event, so an outage is visible rather than silent.

**The token is single-use and short-lived.** A replayed token must be refused, and the error
must be distinguishable from a wrong token so a legitimate double-submit does not read as an
attack.

**Server-side only.** The widget is decoration until the server verifies the token against
Cloudflare with the secret key. A client that reports success is reporting nothing.

**Honeypot is worth adding even with Turnstile.** It costs one hidden input and catches the
cheapest bots before they consume a Turnstile verification.

### What none of this stops

A funded attacker can pay a human to solve challenges, or rent a captcha farm. Every layer here
raises the cost of a fake account; none makes it infinite. The realistic goal is that a fake
account costs more than it is worth on a story platform, and that the register endpoint cannot
be used as a free bulk-email or storage primitive.


## Provider choice: GeeTest, not Turnstile

Turnstile was the wrong default for this product's audience. Cloudflare's own status page carries
recurring incidents for mainland China traffic — [challenge pages failing in
China](https://www.cloudflarestatus.com/incidents/p9yqc6m0n8vs), [China visitors unable to
complete challenges](https://www.cloudflarestatus.com/incidents/rz0j479qms4q), [increased
challenge failures on China
Network](https://www.cloudflarestatus.com/incidents/p4zq3cvcc9rh). A visitor whose browser cannot
load the widget never produces a token, and a missing token is a refusal, so **Turnstile behind a
fail-closed gate locks out the primary audience**. That is why Chinese sites use GeeTest or a
cloud vendor's slider rather than reCAPTCHA, and it is the same reason here.

GeeTest v4 server-side validation, from the [vendor's API
reference](https://docs.geetest.com/BehaviorVerification/apirefer/api/server/):

```text
POST http://gcaptcha4.geetest.com/validate?captcha_id={captcha_id}
Content-Type: application/x-www-form-urlencoded

lot_number, captcha_output, pass_token, gen_time, sign_token
sign_token = HMAC-SHA256(key=captcha_key, message=lot_number).hexdigest()

-> {"result": "success" | "fail", "reason": "...", "captcha_args": {...}}
```

The four-outcome contract carries over unchanged, so the router, the error codes and the boundary
tests do not. Only the transport differs.

### Reaching the provider: fail open, as the vendor does

GeeTest's own Python sample catches every exception and returns `success`, with the comment that
the business flow must not be blocked by a timeout. **This design follows it.**

An earlier draft of this document argued for failing closed, on the grounds that an attacker who
can degrade the verifier would be granted unlimited registration. Re-reading the vendor's sample
shows that argument was overstated, because the two paths are separate:

| The request | What GeeTest does | Outcome |
| --- | --- | --- |
| no token, or a forged one | reachable, answers `fail` | **refused** |
| the call itself fails: timeout, non-200, unparseable body | never answers | **allowed** |

So the bypass requires GeeTest's own service to be down, which a visitor does not control. Making
that happen from outside means making the server's outbound calls time out, which is a harder and
much louder attack than the one the earlier draft described.

What fail-open costs, stated plainly: during a GeeTest outage, registration is unguarded, and the
email layer is what bounds the damage — an account that slips through still cannot publish until
its address is verified. That bounding is the reason this is affordable here and would not be on
a product where the bot check is the only gate.

**One addition to the vendor's code: it must not be silent.** Their sample assigns `success` and
says nothing. Ours logs at ERROR and counts the occurrence, so a provider outage is visible in the
logs and in whatever alerting exists rather than quietly disabling the gate. The behaviour the
visitor sees is identical; the difference is whether anyone finds out.


### Enablement

`BRANCHVERSE_BOT_CHECK` selects the provider: `off` (default), `turnstile`, or `geetest`.
`off` keeps local development and CI working with no account anywhere. With `geetest`,
`BRANCHVERSE_GEETEST_CAPTCHA_ID` and `BRANCHVERSE_GEETEST_CAPTCHA_KEY` are required — a
half-configured provider refuses at startup rather than accepting everything, because that
failure is silent.

**GeeTest's signup wants a site URL, so it cannot be set up before the site exists.** Its
developer registration form requires 邮箱 / 所属区域 / 站点网址, and there is no URL to give until
something is deployed. That makes it the one piece of this feature that has to come *after* a
first deploy, which is worth knowing before planning the work: a free platform URL
(`*.up.railway.app`) is enough, a custom domain is not required.

It also means shipping without it is a supported path rather than a gap. Order the layers by
cost, and the first three are already there and need no provider account at all: the honeypot
(zero cost), email confirmation, and the registration throttle. The bot check is the fourth,
and switching it on later is a config change — `off` to `geetest` plus the two values — with no
code change, because the provider seam was built for exactly that.

### The browser side

From the [web integration
guide](https://docs.geetest.com/BehaviorVerification/deploy/client/web) and the [web API
reference](https://docs.geetest.com/BehaviorVerification/apirefer/api/web). Three details decide
the implementation, and two would be easy to get wrong.

**Initialize at page load, not when the modal opens.** The vendor is explicit: the captcha has
to be initialized while the page is loading, "otherwise the verification shall not be able to
detect user's behavioral data of how they operate on the page, resulting in invalid
verification". Initialising it when someone clicks "register" throws away the behaviour the
decision is based on, and it fails as *invalid* rather than as an error. So `initGeetest4` runs
when the community app mounts, and the widget is only *shown* later.

**Use `product: 'bind'`.** The register form lives in a modal, and `bind` exists for exactly
that: instead of `appendTo` rendering a button into the page, the submit handler calls
`captchaObj.showCaptcha()` and submission continues in `onSuccess`. `float` and `popup` both
expect to own a visible element in the flow.

```js
initGeetest4({ captchaId, product: 'bind', language: 'zho' }, (captcha) => {
  captcha.onSuccess(() => submit(captcha.getValidate()))   // {lot_number, captcha_output, pass_token, gen_time}
  captcha.onClose(() => showMessage('需要完成验证才能注册'))
  captcha.onError(() => showMessage('验证组件加载失败，请刷新后重试'))
})
```

**`reset()` after a refused verification.** `getValidate()` returns a spent token; a second
submit with it is refused, correctly. When the server answers `BOT_CHECK_FAILED` or
`BOT_CHECK_EXPIRED`, the form calls `captcha.reset()` before letting anyone try again, or the
next attempt is guaranteed to fail.

The `captchaId` is public and arrives as `VITE_GEETEST_CAPTCHA_ID`. A missing one is not an
error: the widget simply does not render, which is what local development and a deployment with
`BRANCHVERSE_BOT_CHECK=off` both want.

**Login does not get a captcha.** It is already throttled per address and per account and spends
Argon2 on every attempt, so a challenge on every login would tax every returning reader to slow
down an attack that is already slow. If credential stuffing ever shows up in the logs, the
honest response is a challenge *after* failures, not before the first one.



## Slices

The bot check now waits for the provider seam, since shipping Turnstile alone would have
locked out the audience it was meant to protect.

1. **Provider seam and GeeTest.** Rename the outcome contract to something provider-neutral,
   add `geetest.py` behind it, select with `BRANCHVERSE_BOT_CHECK`, and port the boundary tests
   so both providers are held to the same table. Turnstile stays for overseas traffic.
   **Done.**
2. **Schema and mailer.** Migration, `Mailer` protocol, both backends, settings and validation,
   tests. No endpoint changes, so no behaviour change: a self-contained commit. **Done** — and
   the upgrade test came first, which is how the baseline bug above was found.
3. **Endpoints and gate.** Registration takes an email and sends; resend; verify; publishing
   and story creation require a verified address. **Done.**
4. **Frontend.** Email field, the GeeTest widget on the register form, verification route, and a
   standing "verify your address" notice with a resend button. **Done**, with the widget
   initialized at page load as the vendor requires.
5. **Deployment.** Resend settings in `.env.example`, the deploy checklist, and the SPF/DKIM
   records the sending domain needs — without those, the mail arrives in spam and the feature
   is indistinguishable from broken. **Done**: `docs/deploy-checklist.md` step 3.5.
6. **Honeypot.** One hidden input, one comparison, after the above works. **Done**, and it runs
   before the provider check, so a trapped submission never spends a verification the provider
   meters. It is silent to the caller on purpose: the refusal is worded and coded exactly like a
   failed provider check, so a script cannot learn which field gave it away. The difference
   lives in the log.
7. **Account deletion.** Not on the original list, and it should have been: collecting an address
   creates an obligation to be able to remove it. `python -m scripts.delete_account <handle>`
   removes the address, the password, every session, every confirmation link and every like, and
   *anonymises* the routes rather than deleting them — other people's routes branch from those
   nodes, so removing them would break stories that are not the deleted person's. See
   `PRIVACY.md`.
