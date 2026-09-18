import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AUTH_SIGNAL_KEY, createAuthSignals } from './authSignals'

/**
 * The three channels, one at a time.
 *
 * jsdom has no BroadcastChannel, which makes the fallback the default here and the channel
 * something a test has to provide - which is the right way round: the fallback is what runs for a
 * reader whose browser lacks the channel, and it must not be the untested path.
 */

beforeEach(() => {
  localStorage.clear()
})

describe('how one tab tells another the account changed', () => {
  it('says nothing until somebody is listening', () => {
    const signals = createAuthSignals()
    const heard: string[] = []

    window.dispatchEvent(new Event('focus'))

    expect(heard).toEqual([])
    expect(signals).toBeDefined()
  })

  it('answers a window that comes back into focus', () => {
    const signals = createAuthSignals()
    const heard: string[] = []
    signals.subscribe(reason => heard.push(reason))

    window.dispatchEvent(new Event('focus'))

    expect(heard).toEqual(['focus'])
  })

  it('answers another tab that wrote the signal key', () => {
    const signals = createAuthSignals()
    const heard: string[] = []
    signals.subscribe(reason => heard.push(reason))

    window.dispatchEvent(new StorageEvent('storage', { key: AUTH_SIGNAL_KEY }))

    expect(heard).toEqual(['signal'])
  })

  it('ignores a storage event about something else entirely', () => {
    const signals = createAuthSignals()
    const heard: string[] = []
    signals.subscribe(reason => heard.push(reason))

    window.dispatchEvent(new StorageEvent('storage', { key: 'branchverse:outbox:v1' }))

    expect(heard).toEqual([])
  })

  it('stops listening once the last subscriber has gone', () => {
    const signals = createAuthSignals()
    const heard: string[] = []
    const stop = signals.subscribe(reason => heard.push(reason))

    stop()
    window.dispatchEvent(new Event('focus'))

    expect(heard).toEqual([])
  })

  it('tells every subscriber, and keeps telling the one that stayed', () => {
    const signals = createAuthSignals()
    const first: string[] = []
    const second: string[] = []
    const stopFirst = signals.subscribe(reason => first.push(reason))
    signals.subscribe(reason => second.push(reason))

    window.dispatchEvent(new Event('focus'))
    stopFirst()
    window.dispatchEvent(new Event('focus'))

    expect(first).toEqual(['focus'])
    expect(second).toEqual(['focus', 'focus'])
  })

  it('tells a subscriber that arrives after the window is already being watched', () => {
    const signals = createAuthSignals()
    signals.subscribe(() => undefined)
    const late: string[] = []
    signals.subscribe(reason => late.push(reason))

    window.dispatchEvent(new StorageEvent('storage', { key: AUTH_SIGNAL_KEY }))

    expect(late).toEqual(['signal'])
  })

  it('announces on the channel when the browser has one, and in storage either way', () => {
    const posted: unknown[] = []
    class FakeChannel {
      addEventListener = vi.fn()
      removeEventListener = vi.fn()
      postMessage = (message: unknown) => posted.push(message)
    }
    vi.stubGlobal('BroadcastChannel', FakeChannel)

    try {
      createAuthSignals().announce()
    } finally {
      vi.unstubAllGlobals()
    }

    expect(posted).toHaveLength(1)
    expect(localStorage.getItem(AUTH_SIGNAL_KEY)).not.toBeNull()
  })

  it('announces in storage alone when there is no channel to post on', () => {
    createAuthSignals().announce()

    expect(localStorage.getItem(AUTH_SIGNAL_KEY)).not.toBeNull()
  })
})
