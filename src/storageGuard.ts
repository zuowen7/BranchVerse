/**
 * The localStorage discipline both stores share.
 *
 * Two things must not be re-derived per store: an unreadable payload is never overwritten by
 * the next save, and a storage exception never reaches the UI as a crash. Duplicating a
 * safety behaviour is how one copy quietly drifts and loses data the other would have kept.
 *
 * The *load* shape deliberately stays with each store. `storage.ts` walks a legacy key chain
 * and runs migrations; the outbox reads one key. Forcing those together would be an
 * abstraction built from one example each, which is worse than the duplication.
 */

function recoveryKey(key: string): string {
  return `${key}:recovery:${crypto.randomUUID()}`
}

/** False when storage refused the write, so the caller can say the evidence was not kept. */
export function preserveUnreadable(key: string, raw: string): boolean {
  try {
    localStorage.setItem(recoveryKey(key), raw)
    return true
  } catch {
    return false
  }
}

export function readRaw(key: string): { raw: string | null; available: boolean } {
  try {
    return { raw: localStorage.getItem(key), available: true }
  } catch {
    return { raw: null, available: false }
  }
}

export function writeRaw(key: string, value: unknown): boolean {
  try {
    localStorage.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false
  }
}

export function removeRaw(key: string): boolean {
  try {
    localStorage.removeItem(key)
    return true
  } catch {
    return false
  }
}
