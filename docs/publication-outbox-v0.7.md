# Durable publication outbox

Community publishing used to exist only in memory. A failed request kept the draft in the
composer and reused its idempotency key, but closing the tab lost the attempt, and nothing
ever retried on its own. `docs/architecture-v0.6.md` recorded that gap as "complete offline
sync ... intentionally deferred".

This milestone closes the **publication** half of that gap. Offline *reading* is still out of
scope: opening a story, choosing a route and liking all require the server.

## What is guaranteed

| Guarantee | How it holds |
| --- | --- |
| A route survives a reload | The attempt is written to `branchverse:outbox:v1` before the composer is touched again. |
| Retrying never duplicates a route | The entry keeps the idempotency key issued when the content was first composed, and the server deduplicates on it. |
| Editing starts a new route, not a second one | A changed payload gets a new key, and the entry this composer queued under the old key is dropped. |
| A queued route is never published as somebody else | Entries are scoped to the account that composed them; a different session holds them instead of sending them. |
| A refused route is not retried forever | 4xx other than 408/429 marks the entry `blocked` and stops the flush until a human acts. |
| A dead network is not hammered | Transient failures back off exponentially from 5s to 5min. |

## Why the payload is immutable

The server scopes keys to accounts and answers 409 when a key returns with different
content. A queue that let its payload drift would therefore produce either a conflict or,
worse, a route attributed to the wrong author. So a queued entry is a frozen snapshot: to
change the text, compose again.

## Where it lives

```text
src/domain/outbox.ts        pure queue rules - backoff, failure classification, account
                            scoping. No storage, no network, no DOM, so it is tested directly.
src/outboxStorage.ts        the versioned localStorage key, with unreadable payloads set
                            aside under a :recovery: key instead of being overwritten.
src/composables/useCommunity.ts
                            queues on a transient failure, flushes on load, on login and on
                            a connectivity change.
src/CommunityApp.vue        the pending list, with manual retry and discard, plus the
                            online/offline listeners and the 30s retry tick.
```

The queue is deliberately separate from `storage.ts`. That module owns the local-first solo
state; mixing the two would let a damaged outbox take the reading state down with it.

## Deliberately not included

- **Offline reading.** Needs a real cache of nodes, lineage and choices, and a story that
  changed on the server needs a merge rule. That is the other half of the deferred work.
- **The Background Sync API.** A service worker could retry with the tab closed, but it adds
  a build target and a second place that knows the API contract. The 30s tick is enough
  while publishing is a foreground action.
- **Editing a queued payload in place.** Conflicts with the 409 rule above.

## Verification

`npm test` covers the queue rules, the storage normalization and the integration: a
network-failed route is queued under its original key and published after a reload, another
account's entry is held, an expired session spends no attempt, a 409 blocks instead of
retrying, a transient failure backs off, an edit replaces rather than adds, and a route the
server rejected outright is never queued.
