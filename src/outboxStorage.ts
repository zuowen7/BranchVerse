import type { Outbox, QueuedPublication } from './domain/outbox'

/**
 * Community publications that have not reached the server yet.
 *
 * Kept apart from `storage.ts` on purpose: that module owns the local-first solo state,
 * while this one only ever holds in-flight community writes. Mixing them would mean a
 * damaged outbox could take the reading state down with it.
 */

const STORAGE_KEY = 'branchverse:outbox:v1'
let loadWarning = ''

export function outboxLoadWarning(): string {
  return loadWarning
}

function isQueued(value: unknown): value is QueuedPublication {
  if (!value || typeof value !== 'object') return false
  const entry = value as Partial<QueuedPublication>
  return (
    typeof entry.accountId === 'string' && entry.accountId !== '' &&
    typeof entry.idempotencyKey === 'string' && entry.idempotencyKey !== '' &&
    typeof entry.storyId === 'string' &&
    typeof entry.parentId === 'string' &&
    typeof entry.title === 'string' &&
    typeof entry.choiceLabel === 'string' &&
    typeof entry.body === 'string' &&
    typeof entry.ending === 'boolean' &&
    typeof entry.createdAt === 'string' &&
    typeof entry.attempts === 'number' && Number.isFinite(entry.attempts) && entry.attempts >= 0 &&
    (entry.lastAttemptAt === null || typeof entry.lastAttemptAt === 'string') &&
    (entry.status === 'pending' || entry.status === 'blocked') &&
    typeof entry.lastError === 'string'
  )
}

/**
 * Read the queue. A payload that cannot be trusted is set aside rather than dropped, and a
 * partially damaged queue keeps every entry that still validates.
 */
export function loadOutbox(): Outbox {
  loadWarning = ''
  let raw: string | null = null
  try {
    raw = localStorage.getItem(STORAGE_KEY)
  } catch {
    loadWarning = '浏览器暂不允许读取待发布队列。'
    return []
  }
  if (!raw) return []
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    preserve(raw)
    loadWarning = '待发布队列无法解析，原始数据已另存，未覆盖。'
    return []
  }
  if (!Array.isArray(parsed)) {
    preserve(raw)
    loadWarning = '待发布队列结构异常，原始数据已另存。'
    return []
  }
  const entries = parsed.filter(isQueued)
  if (entries.length !== parsed.length) {
    preserve(raw)
    loadWarning = '待发布队列中有条目无法读取，原始数据已另存。'
  }
  return entries
}

/** Keep the unreadable copy under its own key so a later save cannot destroy the evidence. */
function preserve(raw: string): void {
  try {
    localStorage.setItem(`${STORAGE_KEY}:recovery:${crypto.randomUUID()}`, raw)
  } catch {
    loadWarning = '待发布队列异常，且原始数据无法另存。'
  }
}

export function saveOutbox(outbox: Outbox): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(outbox))
  } catch {
    loadWarning = '待发布队列尚未保存；请释放浏览器存储空间后重试。'
  }
}

export function clearOutbox(): void {
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch {
    loadWarning = '待发布队列无法清除。'
  }
}
