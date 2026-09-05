import type { ReadingProgress, SavedState, StoryNode } from './types'

const STORAGE_KEY = 'branchverse:mvp:v2'
const LEGACY_STORAGE_KEY = 'branchverse:mvp:v1'

const emptyState: SavedState = {
  customNodes: [],
  likedNodeIds: [],
  progress: null,
}

function normalizeProgress(value: unknown): ReadingProgress | null {
  if (!value || typeof value !== 'object') return null
  const candidate = value as Partial<ReadingProgress>
  if (typeof candidate.currentNodeId !== 'string' || !Array.isArray(candidate.path)) return null
  const path = candidate.path.filter((item): item is string => typeof item === 'string')
  if (!path.length) return null
  return {
    currentNodeId: candidate.currentNodeId,
    path,
    updatedAt: typeof candidate.updatedAt === 'string' ? candidate.updatedAt : new Date().toISOString(),
  }
}

function normalizeState(value: unknown): SavedState {
  const parsed = (value && typeof value === 'object' ? value : {}) as Partial<SavedState>
  return {
    customNodes: Array.isArray(parsed.customNodes) ? parsed.customNodes : [],
    likedNodeIds: Array.isArray(parsed.likedNodeIds)
      ? parsed.likedNodeIds.filter((item): item is string => typeof item === 'string')
      : [],
    progress: normalizeProgress(parsed.progress),
  }
}

export function loadState(): SavedState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) return normalizeState(JSON.parse(raw))

    const legacyRaw = localStorage.getItem(LEGACY_STORAGE_KEY)
    if (!legacyRaw) return structuredClone(emptyState)

    const migrated = normalizeState(JSON.parse(legacyRaw))
    localStorage.setItem(STORAGE_KEY, JSON.stringify(migrated))
    return migrated
  } catch {
    return structuredClone(emptyState)
  }
}

export function saveState(state: SavedState): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
}

export function clearState(): void {
  localStorage.removeItem(STORAGE_KEY)
  localStorage.removeItem(LEGACY_STORAGE_KEY)
}

export function createNode(input: {
  parentId: string
  title: string
  choiceLabel: string
  body: string
  author: string
}): StoryNode {
  const id = `community-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
  return {
    id,
    parentId: input.parentId,
    title: input.title.trim(),
    choiceLabel: input.choiceLabel.trim(),
    body: input.body.trim(),
    author: input.author.trim() || '匿名创作者',
    kind: 'community',
    likes: 0,
    createdAt: new Date().toISOString(),
  }
}
