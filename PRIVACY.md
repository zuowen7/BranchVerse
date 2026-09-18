# Privacy notice

**Status: a factual description, not legal advice.** Every claim below was written by reading
this repository's code, and each one names where it comes from so you can check it. It has not
been reviewed by a lawyer. Two placeholders are marked **[FILL IN]** and must be completed by
whoever operates the deployment; nothing else here should need editing.

This is written for a **single-operator community preview**. If BranchVerse is ever operated by
an organisation, or offered to people in a jurisdiction with statutory privacy obligations, have
it reviewed before relying on it.

---

## What is stored, and why

| What | Why it exists | Where it lives |
| --- | --- | --- |
| Handle, display name, biography | To show who wrote a route | `users` table |
| Email address | To confirm the account is reachable, and to send a confirmation link | `users.email` |
| Password | To sign in. Stored only as an **Argon2 hash**, never as text | `auth_accounts.password_hash` |
| Session token | To keep you signed in. Stored only as an **HMAC hash** | `sessions.token_hash` |
| Confirmation link token | To confirm the address once. Stored only as a **SHA-256 hash**, single-use, expires | `email_tokens.token_hash` |
| Routes you publish, likes, and reading events (`play`, `complete`, `branch_open`) | The product itself: the story tree, and the counts shown on each route | `nodes`, `reactions`, `events` |
| A queue of your own unsent routes | Only if you published while offline. It is in your **browser's local storage**, not on the server | your browser |

Reading events record a random per-visit id and, when you are signed in, your account id. They
produce the visit counts on each route. They are not used to build a profile of you, and there
is no analytics or advertising code in this repository.

## What is not collected

No tracking or advertising cookies. No third-party analytics. No IP addresses are stored: the
client address is used **in memory** to count requests against a rate limit and is never written
to the database. See `server/app/client_ip.py` and `server/app/services/rate_limit.py`.

## Who else sees it

- **The mail provider** (Resend, configured with `BRANCHVERSE_RESEND_API_KEY`) receives the
  email address and the message body, because it delivers the confirmation mail. If no key is
  configured, no mail is sent anywhere and the link is only written to the server's own log.
- **The bot-check provider** (GeeTest, when `BRANCHVERSE_BOT_CHECK=geetest`) receives a challenge
  answer that your browser produced, and the client address, to decide whether the submission
  came from a person. Turnstile does the same when selected.
- **Whoever operates the server** can read the database, and therefore every stored row. Backups
  are copies of the same database and are kept in the same place by default.

Nothing is sold, and nothing is shared with anyone else.

## How long it is kept

- **Confirmation tokens** expire (default 24 hours, `BRANCHVERSE_VERIFY_TOKEN_TTL_MINUTES`) and
  are single-use. A used or superseded one stops working immediately.
- **Sessions** last 30 days, and expired ones are deleted the next time a session is created.
- **Accounts, routes, likes and events** are kept until you ask for them to be removed. There is
  no automatic deletion, and no expiry.
- **Backups** are written every 6 hours, the newest 8 are kept, so a deleted row can survive in
  a backup for roughly two days.

## Deleting your data

There is **no self-service deletion** in this version. To have an account and its content
removed, contact **[FILL IN: contact address]** with the handle you registered.

The operator deletes it with one command (`python -m scripts.delete_account <handle>`), which
removes outright:

- the email address, so nothing can be mailed to you again;
- the password hash, so the account cannot be signed into — there is no "forgot password" that
  could restore it;
- every session, signing you out everywhere;
- every unused confirmation link;
- every like you left.

It **keeps the routes and stories you published**, with the author name replaced by an
anonymised one (`@deleted`, "已注销作者"). This is not a way of holding on to your data: it is
the only version of deletion that does not break other people's stories. A route is a node in a
tree, and other people's routes branch from it, so removing it would either fail outright or
leave their routes hanging off a node that no longer exists. Its text stays because their story
depends on the node being there. If you want the text removed as well, say so in your request
and the operator can replace the body of those routes with a note.

**Backups are the exception.** The service copies the database every 6 hours and keeps the
newest 8, so a deleted row can survive in a backup for roughly two days before it rolls over.
Backups are never restored selectively; see `docs/deployment.md`.

## Children

This service is not directed at children, and no age is collected or verified.

## Where the data is

The database is a single SQLite file on the machine that runs the service, at the path set by
`BRANCHVERSE_DB_PATH` (`/app/data/branchverse.db` in the provided image). It is not distributed
across regions and does not leave that machine except through the providers listed above and any
backup copies the operator makes.

## Changes

If what is stored changes, this file has to change with it — it describes the code, so a change
to the code that is not reflected here makes this file wrong rather than merely out of date.

---

**[FILL IN: operator name]** · **[FILL IN: contact address]**
