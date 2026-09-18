import { describe, expect, it } from 'vitest'
import {
  classifyFailure,
  createQueuedPublication,
  heldForOtherAccounts,
  isReady,
  queuePublication,
  readyFor,
  recordAttempt,
  removePublication,
  retryDelayMs,
  revivePublication,
  type QueuedPublication,
} from './outbox'
import type { PublishRoute } from './dataSource'

const route: PublishRoute = { storyId: 'world', parentId: 'root', title: 'Later train', choiceLabel: 'Board', body: 'Body', ending: false }
const at = (iso: string) => Date.parse(iso)

function queued(key: string, accountId = 'reader', createdAt = '2026-01-01T00:00:00.000Z'): QueuedPublication {
  return createQueuedPublication({ accountId, idempotencyKey: key, route, createdAt })
}

describe('outbox retry policy', () => {
  it('backs off exponentially and caps the wait', () => {
    expect(retryDelayMs(0)).toBe(0)
    expect(retryDelayMs(1)).toBe(5_000)
    expect(retryDelayMs(2)).toBe(10_000)
    expect(retryDelayMs(3)).toBe(20_000)
    expect(retryDelayMs(50)).toBe(5 * 60_000)
  })

  it.each([
    [null, 'transient'], [429, 'transient'], [500, 'transient'], [503, 'transient'], [408, 'transient'],
    [401, 'auth'], [403, 'auth'],
    [400, 'permanent'], [409, 'permanent'], [422, 'permanent'],
  ] as const)('classifies status %s as %s', (status, kind) => {
    expect(classifyFailure(status)).toBe(kind)
  })

  it('holds a failed entry until its backoff elapses, then releases it', () => {
    const failed = recordAttempt([queued('k')], 'k', { at: '2026-01-01T00:00:00.000Z', error: '离线' })
    expect(failed[0].attempts).toBe(1)
    expect(failed[0].lastError).toBe('离线')
    expect(isReady(failed[0], at('2026-01-01T00:00:00.000Z'))).toBe(false)
    expect(isReady(failed[0], at('2026-01-01T00:00:04.999Z'))).toBe(false)
    expect(isReady(failed[0], at('2026-01-01T00:00:05.000Z'))).toBe(true)
  })

  it('never retries a blocked entry, and a manual retry clears the block', () => {
    const blocked = recordAttempt([queued('k')], 'k', { at: '2026-01-01T00:00:00.000Z', error: '冲突', blocked: true })
    expect(blocked[0].status).toBe('blocked')
    expect(isReady(blocked[0], at('2030-01-01T00:00:00.000Z'))).toBe(false)
    expect(readyFor(blocked, 'reader', at('2030-01-01T00:00:00.000Z'))).toEqual([])

    const revived = revivePublication(blocked, 'k')
    expect(revived[0].status).toBe('pending')
    expect(isReady(revived[0], at('2030-01-01T00:00:00.000Z'))).toBe(true)
  })
})

describe('outbox queue', () => {
  it('keeps one entry per key so a repeated failure cannot duplicate the route', () => {
    const once = queuePublication([], queued('k'))
    const twice = queuePublication(once, queued('k'))
    expect(twice).toHaveLength(1)
    expect(twice).toBe(once)
  })

  it('snapshots the payload, so editing the draft afterwards cannot change what was queued', () => {
    const draft: PublishRoute = { ...route }
    const entry = createQueuedPublication({ accountId: 'reader', idempotencyKey: 'k', route: draft, createdAt: '' })
    draft.body = '改过之后'
    draft.title = '改过之后'
    expect(entry.body).toBe('Body')
    expect(entry.title).toBe('Later train')
  })

  it('removes only the addressed entry', () => {
    const both = queuePublication(queuePublication([], queued('a')), queued('b'))
    expect(removePublication(both, 'a').map(e => e.idempotencyKey)).toEqual(['b'])
  })

  it('returns entries oldest first, so routes reach the server in the order they were written', () => {
    let outbox = queuePublication([], queued('a', 'reader', '2026-01-01T00:00:00.000Z'))
    outbox = queuePublication(outbox, queued('b', 'reader', '2026-01-02T00:00:00.000Z'))
    outbox = queuePublication(outbox, queued('c', 'reader', '2026-01-03T00:00:00.000Z'))
    expect(readyFor(outbox, 'reader', at('2026-06-01T00:00:00.000Z')).map(e => e.idempotencyKey)).toEqual(['a', 'b', 'c'])
  })

  it('never hands one account the keys issued to another', () => {
    let outbox = queuePublication([], queued('mine', 'reader'))
    outbox = queuePublication(outbox, queued('theirs', 'someone-else'))
    expect(readyFor(outbox, 'reader', at('2026-06-01T00:00:00.000Z')).map(e => e.idempotencyKey)).toEqual(['mine'])
    expect(heldForOtherAccounts(outbox, 'reader').map(e => e.idempotencyKey)).toEqual(['theirs'])
    // Signed out: everything is held, because nothing can be attributed.
    expect(heldForOtherAccounts(outbox, null)).toHaveLength(2)
    expect(readyFor(outbox, 'someone-else', at('2026-06-01T00:00:00.000Z')).map(e => e.idempotencyKey)).toEqual(['theirs'])
  })
})
