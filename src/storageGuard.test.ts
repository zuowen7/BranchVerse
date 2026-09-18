import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { preserveUnreadable, readRaw, removeRaw, writeRaw } from './storageGuard'

const KEY = 'branchverse:test:v1'
const recoveryKeys = () => Object.keys(localStorage).filter((name) => name.startsWith(`${KEY}:recovery:`))

/** Every helper reports failure instead of throwing, so the two stores can say what happened. */
function refuseWrites() {
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('quota') })
}

beforeEach(() => { localStorage.clear() })
afterEach(() => { vi.restoreAllMocks() })

describe('storageGuard', () => {
  it('round-trips a value and reports that it was stored', () => {
    expect(writeRaw(KEY, { a: 1 })).toBe(true)
    expect(readRaw(KEY)).toEqual({ raw: '{"a":1}', available: true })
  })

  it('reports an absent key without pretending storage was unavailable', () => {
    expect(readRaw(KEY)).toEqual({ raw: null, available: true })
  })

  it('returns false rather than throwing when the write is refused', () => {
    refuseWrites()
    expect(writeRaw(KEY, { a: 1 })).toBe(false)
    expect(preserveUnreadable(KEY, 'damaged')).toBe(false)
  })

  it('reports storage as unavailable rather than throwing when the read is refused', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('denied') })
    expect(readRaw(KEY)).toEqual({ raw: null, available: false })
  })

  it('puts an unreadable payload somewhere the next save cannot reach', () => {
    expect(preserveUnreadable(KEY, '{"broken"')).toBe(true)
    const preserved = recoveryKeys()
    expect(preserved).toHaveLength(1)
    expect(localStorage.getItem(preserved[0])).toBe('{"broken"')
    // The point of the recovery key: writing the store itself leaves the evidence alone.
    expect(writeRaw(KEY, { fresh: true })).toBe(true)
    expect(localStorage.getItem(preserved[0])).toBe('{"broken"')
  })

  it('removes only what it was asked to remove', () => {
    writeRaw(KEY, { a: 1 })
    writeRaw(`${KEY}:backup`, { b: 2 })
    expect(removeRaw(KEY)).toBe(true)
    expect(localStorage.getItem(KEY)).toBeNull()
    expect(localStorage.getItem(`${KEY}:backup`)).not.toBeNull()
  })
})
