# Proposal: email registration and verification

Status: designed, not implemented. Slices listed at the end.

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

`{BRANCHVERSE_PUBLIC_URL}/verify?token=...` — a frontend route that reads the token and calls
the API. The token stays out of the API's own logs and referrers.

## Slices

1. **Schema and mailer.** Migration, `Mailer` protocol, both backends, settings and validation,
   tests. No endpoint changes, so no behaviour change: a self-contained commit.
2. **Endpoints and gate.** Registration takes an email and sends; resend; verify; publishing
   and story creation require a verified address.
3. **Frontend.** Email field, verification route, and a standing "verify your address" notice
   with a resend button.
4. **Deployment.** Resend settings in `.env.example`, the deploy checklist, and the SPF/DKIM
   records the sending domain needs — without those, the mail arrives in spam and the feature
   is indistinguishable from broken.
