import type { PublishRoute } from './dataSource'

/**
 * Durable publication queue.
 *
 * The server scopes idempotency keys to accounts and rejects changed content under an
 * existing key with 409 (see the publication paragraph in docs/architecture-v0.6.md). A
 * queued attempt is therefore an immutable payload plus the account it belongs to:
 * retrying repeats the same bytes under the same key, and editing the draft starts a new
 * attempt with a new key exactly as an online edit does.
 *
 * Nothing here touches storage or the network, so the retry rules can be tested directly.
 */

export type OutboxStatus = 'pending' | 'blocked'

export interface QueuedPublication {
  /** The account whose session may publish this. Keys do not travel between accounts. */
  accountId: string
  /** Identity of the entry, fixed for its lifetime; the server deduplicates on it. */
  idempotencyKey: string
  storyId: string
  parentId: string
  title: string
  choiceLabel: string
  body: string
  ending: boolean
  createdAt: string
  attempts: number
  lastAttemptAt: string | null
  status: OutboxStatus
  lastError: string
}

export type Outbox = QueuedPublication[]

const BASE_DELAY_MS = 5_000
const MAX_DELAY_MS = 5 * 60_000

/** Exponential backoff, capped. Attempts that never happened (0) are ready at once. */
export function retryDelayMs(attempts: number): number {
  if (attempts <= 0) return 0
  return Math.min(MAX_DELAY_MS, BASE_DELAY_MS * 2 ** (attempts - 1))
}

export type FailureKind = 'transient' | 'auth' | 'permanent'

/**
 * Decide whether retrying the same payload can ever succeed.
 *
 * A 409 means the server already holds this key with different content, and any other
 * 4xx means the request itself is unacceptable: repeating it changes nothing, so those
 * are surfaced instead of retried forever. 401 is neither - the session simply is not
 * there yet, and the queue must survive it untouched.
 */
export function classifyFailure(status: number | null): FailureKind {
  if (status === null) return 'transient'
  if (status === 401 || status === 403) return 'auth'
  if (status === 408 || status === 429 || status >= 500) return 'transient'
  return 'permanent'
}

export function isReady(entry: QueuedPublication, nowMs: number): boolean {
  if (entry.status !== 'pending') return false
  if (!entry.lastAttemptAt) return true
  const last = Date.parse(entry.lastAttemptAt)
  if (Number.isNaN(last)) return true
  return nowMs - last >= retryDelayMs(entry.attempts)
}

/**
 * Append unless the key is already queued.
 *
 * The composer reuses one key for one payload, so a second failed attempt at the same
 * content must not enqueue a second copy.
 */
export function queuePublication(outbox: Outbox, entry: QueuedPublication): Outbox {
  if (outbox.some((item) => item.idempotencyKey === entry.idempotencyKey)) return outbox
  return [...outbox, entry]
}

export function removePublication(outbox: Outbox, idempotencyKey: string): Outbox {
  return outbox.filter((entry) => entry.idempotencyKey !== idempotencyKey)
}

/** Manual retry: clear the backoff so the next flush picks the entry up immediately. */
export function revivePublication(outbox: Outbox, idempotencyKey: string): Outbox {
  return outbox.map((entry) =>
    entry.idempotencyKey === idempotencyKey
      ? { ...entry, status: 'pending' as const, lastAttemptAt: null, lastError: '' }
      : entry,
  )
}

export function recordAttempt(
  outbox: Outbox,
  idempotencyKey: string,
  outcome: { at: string; error?: string; blocked?: boolean },
): Outbox {
  return outbox.map((entry) =>
    entry.idempotencyKey === idempotencyKey
      ? {
          ...entry,
          attempts: entry.attempts + 1,
          lastAttemptAt: outcome.at,
          lastError: outcome.error ?? '',
          status: outcome.blocked ? ('blocked' as const) : entry.status,
        }
      : entry,
  )
}

/** Oldest first, so routes reach the server in the order they were composed. */
export function readyFor(outbox: Outbox, accountId: string, nowMs: number): QueuedPublication[] {
  return outbox.filter((entry) => entry.accountId === accountId && isReady(entry, nowMs))
}

/**
 * Entries belonging to somebody else. They are held rather than published: the key was
 * issued to a different account, so sending it now would either be rejected or, worse,
 * attribute the route to the wrong author.
 */
export function heldForOtherAccounts(outbox: Outbox, accountId: string | null): QueuedPublication[] {
  return outbox.filter((entry) => entry.accountId !== accountId)
}

export function countPending(outbox: Outbox): number {
  return outbox.length
}

/** One place that knows the entry shape, so callers never assemble it field by field. */
export function createQueuedPublication(input: {
  accountId: string
  idempotencyKey: string
  route: PublishRoute
  createdAt: string
}): QueuedPublication {
  return {
    accountId: input.accountId,
    idempotencyKey: input.idempotencyKey,
    storyId: input.route.storyId,
    parentId: input.route.parentId,
    title: input.route.title,
    choiceLabel: input.route.choiceLabel,
    body: input.route.body,
    ending: input.route.ending ?? false,
    createdAt: input.createdAt,
    attempts: 0,
    lastAttemptAt: null,
    status: 'pending',
    lastError: '',
  }
}
