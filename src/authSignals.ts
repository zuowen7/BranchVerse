/**
 * The one thing a tab cannot find out by itself: that a confirmation link was followed somewhere
 * else.
 *
 * The link in a verification mail opens wherever the mail client decides - a new tab, another
 * browser, a phone - and the tab that is waiting has no way to notice. So the tab that *does*
 * notice says so out loud, through every channel that might be listening:
 *
 *   BroadcastChannel   the direct line between tabs of the same origin
 *   storage event      the fallback, and the one that survives a browser without the channel
 *   window focus       the only one that works across devices: the reader comes back to the tab
 *                      and it asks again, once, because they are looking at it
 *
 * The reason is passed to the handler because the three are not equally informative. A message
 * from another tab is news. Focus is not news at all - it happens every time somebody alt-tabs -
 * so the caller is expected to treat it more cheaply; see `refreshAccountFromSignal`.
 *
 * Nothing here polls. `docs/account-flow-v0.10.md` section 8.4 is explicit that these three are
 * the whole mechanism, and a timer would be the thing that makes the reader's laptop warm.
 */

export const AUTH_SIGNAL_KEY = 'branchverse:auth-signal:v1'
const CHANNEL_NAME = 'branchverse:auth'

export type AuthSignalReason = 'signal' | 'focus'

export interface AuthSignals {
  /** Tell the other tabs that this one just confirmed an address. */
  announce(): void
  /** Call `handler` when another tab announces, or when this window is focused again. */
  subscribe(handler: (reason: AuthSignalReason) => void): () => void
}

export function createAuthSignals(): AuthSignals {
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(CHANNEL_NAME) : null
  const listeners = new Set<(reason: AuthSignalReason) => void>()
  let listening = false

  const notify = (reason: AuthSignalReason) => {
    for (const listener of [...listeners]) listener(reason)
  }
  const onMessage = () => notify('signal')
  const onStorage = (event: StorageEvent) => {
    if (event.key === AUTH_SIGNAL_KEY) notify('signal')
  }
  const onFocus = () => notify('focus')

  function start() {
    if (listening) return
    listening = true
    channel?.addEventListener('message', onMessage)
    window.addEventListener('storage', onStorage)
    window.addEventListener('focus', onFocus)
  }

  function stop() {
    listening = false
    channel?.removeEventListener('message', onMessage)
    window.removeEventListener('storage', onStorage)
    window.removeEventListener('focus', onFocus)
  }

  return {
    announce() {
      // Both, not either: the channel is faster, and the storage write is what a browser without
      // one hears. A failure of either is not worth reporting - the tab that announced is already
      // showing the reader the confirmed state.
      channel?.postMessage({ at: Date.now() })
      try {
        localStorage.setItem(AUTH_SIGNAL_KEY, JSON.stringify({ at: Date.now() }))
      } catch {
        // Storage full or blocked. The channel above may still have delivered it.
      }
    },
    subscribe(handler) {
      listeners.add(handler)
      start()
      return () => {
        listeners.delete(handler)
        if (listeners.size === 0) stop()
      }
    },
  }
}
