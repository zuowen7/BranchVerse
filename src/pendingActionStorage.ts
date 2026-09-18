import type { PendingAction } from './types'
import { readRaw, removeRaw, writeRaw } from './storageGuard'

/**
 * What the reader asked for just before an account flow interrupted them.
 *
 * sessionStorage, and deliberately not localStorage: this is an intention formed in one tab - "I
 * was pressing publish on this node" - and it stops being true when the tab does. Keeping it for
 * good would mean opening BranchVerse tomorrow and being asked to resume a request nobody
 * remembers making. `docs/account-flow-v0.10.md` section 7.2 draws the same line.
 *
 * A payload that does not validate is dropped rather than migrated: unlike the outbox there is
 * nothing here worth rescuing, because the reader can simply do the thing again.
 */

const STORAGE_KEY = 'branchverse:pending-action:v1'

function isPendingAction(value: unknown): value is PendingAction {
  if (!value || typeof value !== 'object') return false
  const action = value as Partial<PendingAction> & { type?: unknown }
  if (action.type === 'publish') return true
  return (
    action.type === 'like' &&
    typeof action.storyId === 'string' && action.storyId !== '' &&
    typeof action.nodeId === 'string' && action.nodeId !== '' &&
    typeof action.enabled === 'boolean'
  )
}

export function loadPendingAction(): PendingAction | null {
  const { raw, available } = readRaw(STORAGE_KEY, sessionStorage)
  if (!available || !raw) return null
  try {
    const parsed: unknown = JSON.parse(raw)
    return isPendingAction(parsed) ? parsed : null
  } catch {
    return null
  }
}

export function savePendingAction(action: PendingAction | null): void {
  if (action === null) {
    removeRaw(STORAGE_KEY, sessionStorage)
    return
  }
  writeRaw(STORAGE_KEY, action, sessionStorage)
}
