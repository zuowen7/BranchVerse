import { preserveUnreadable, readRaw, removeRaw, writeRaw } from './storageGuard'

/**
 * The route a reader was writing when something interrupted them.
 *
 * sessionStorage, for the reason the pending action uses it: a draft belongs to the node it was
 * written on and to the sitting it was written in. Stored for good, a half-written branch would
 * resurface days later on a tab reading something else, with none of the intention behind it - and
 * a draft in the wrong place is worse than no draft, because it looks like the reader's own work
 * and is not. What it must survive is the interruption this exists for: a reload, and a
 * confirmation link opened in another tab.
 *
 * An unreadable payload is set aside rather than overwritten, like every other store here - the
 * one thing worse than losing a draft is losing it and destroying the copy that could have been
 * recovered.
 */

const STORAGE_KEY = 'branchverse:composer:draft:v1'
let loadWarning = ''

export interface SavedDraft {
  storyId: string
  nodeId: string
  title: string
  choiceLabel: string
  body: string
  ending: boolean
  updatedAt: string
}

export function draftLoadWarning(): string {
  return loadWarning
}

function isSavedDraft(value: unknown): value is SavedDraft {
  if (!value || typeof value !== 'object') return false
  const draft = value as Partial<SavedDraft>
  return (
    typeof draft.storyId === 'string' && draft.storyId !== '' &&
    typeof draft.nodeId === 'string' && draft.nodeId !== '' &&
    typeof draft.title === 'string' &&
    typeof draft.choiceLabel === 'string' &&
    typeof draft.body === 'string' &&
    typeof draft.ending === 'boolean' &&
    typeof draft.updatedAt === 'string'
  )
}

/** Nothing worth restoring is nothing to say: a draft nobody can read is not a warning. */
export function loadDraft(): SavedDraft | null {
  loadWarning = ''
  const { raw, available } = readRaw(STORAGE_KEY, sessionStorage)
  if (!available || !raw) return null
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    if (!preserveUnreadable(STORAGE_KEY, raw, sessionStorage)) loadWarning = '未写完的草稿无法解析，且原始数据无法另存。'
    return null
  }
  if (!isSavedDraft(parsed)) return null
  return parsed
}

export function saveDraft(draft: SavedDraft): void {
  if (!writeRaw(STORAGE_KEY, draft, sessionStorage)) loadWarning = '草稿尚未保存；请释放浏览器存储空间后重试。'
}

export function clearDraft(): void {
  removeRaw(STORAGE_KEY, sessionStorage)
}
