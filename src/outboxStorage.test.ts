import { beforeEach, describe, expect, it } from 'vitest'
import { createQueuedPublication } from './domain/outbox'
import { clearOutbox, loadOutbox, outboxLoadWarning, saveOutbox } from './outboxStorage'

const KEY = 'branchverse:outbox:v1'
const route = { storyId: 'world', parentId: 'root', title: 'Later train', choiceLabel: 'Board', body: 'Body', ending: false }

const entry = (key: string) =>
  createQueuedPublication({ accountId: 'reader', idempotencyKey: key, route, createdAt: '2026-01-01T00:00:00.000Z' })

const recoveryKeys = () => Object.keys(localStorage).filter(name => name.startsWith(`${KEY}:recovery:`))

beforeEach(() => {
  localStorage.clear()
  clearOutbox()
})

describe('outbox storage', () => {
  it('round-trips a queue', () => {
    saveOutbox([entry('a'), entry('b')])
    expect(loadOutbox().map(item => item.idempotencyKey)).toEqual(['a', 'b'])
    expect(outboxLoadWarning()).toBe('')
  })

  it('treats an absent queue as empty rather than damaged', () => {
    expect(loadOutbox()).toEqual([])
    expect(outboxLoadWarning()).toBe('')
    expect(recoveryKeys()).toEqual([])
  })

  it('sets unparseable data aside instead of overwriting the only copy', () => {
    localStorage.setItem(KEY, '{not json')
    expect(loadOutbox()).toEqual([])
    expect(outboxLoadWarning()).not.toBe('')
    const preserved = recoveryKeys()
    expect(preserved).toHaveLength(1)
    expect(localStorage.getItem(preserved[0])).toBe('{not json')
  })

  it('sets a non-array payload aside', () => {
    localStorage.setItem(KEY, JSON.stringify({ entries: [] }))
    expect(loadOutbox()).toEqual([])
    expect(recoveryKeys()).toHaveLength(1)
  })

  it('keeps every entry that still validates when one is damaged', () => {
    const good = entry('good')
    localStorage.setItem(KEY, JSON.stringify([good, { idempotencyKey: 'broken' }, { ...entry('partial'), attempts: 'many' }]))
    const loaded = loadOutbox()
    expect(loaded.map(item => item.idempotencyKey)).toEqual(['good'])
    expect(outboxLoadWarning()).not.toBe('')
    expect(recoveryKeys()).toHaveLength(1)
  })

  it('refuses an entry with an empty account, which could never be safely published', () => {
    localStorage.setItem(KEY, JSON.stringify([{ ...entry('orphan'), accountId: '' }]))
    expect(loadOutbox()).toEqual([])
    expect(recoveryKeys()).toHaveLength(1)
  })
})
