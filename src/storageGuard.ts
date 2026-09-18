/**
 * The browser-storage discipline every store shares.
 *
 * Two things must not be re-derived per store: an unreadable payload is never overwritten by
 * the next save, and a storage exception never reaches the UI as a crash. Duplicating a
 * safety behaviour is how one copy quietly drifts and loses data the other would have kept.
 *
 * Which storage is a per-store decision rather than a shared one, so it is a parameter: the
 * outbox and the local-first state outlive the tab (localStorage), while an intention formed in
 * one tab - a queued publish, a draft - belongs to that sitting (sessionStorage).
 *
 * The *load* shape deliberately stays with each store. `storage.ts` walks a legacy key chain
 * and runs migrations; the outbox reads one key. Forcing those together would be an
 * abstraction built from one example each, which is worse than the duplication.
 */

function recoveryKey(key: string): string {
  return `${key}:recovery:${crypto.randomUUID()}`
}

/** False when storage refused the write, so the caller can say the evidence was not kept. */
export function preserveUnreadable(key: string, raw: string, store: Storage = localStorage): boolean {
  try {
    store.setItem(recoveryKey(key), raw)
    return true
  } catch {
    return false
  }
}

export function readRaw(key: string, store: Storage = localStorage): { raw: string | null; available: boolean } {
  try {
    return { raw: store.getItem(key), available: true }
  } catch {
    return { raw: null, available: false }
  }
}

export function writeRaw(key: string, value: unknown, store: Storage = localStorage): boolean {
  try {
    store.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false
  }
}

export function removeRaw(key: string, store: Storage = localStorage): boolean {
  try {
    store.removeItem(key)
    return true
  } catch {
    return false
  }
}
