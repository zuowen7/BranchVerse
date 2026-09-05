import type { SavedState, StoryNode } from './types'

const STORAGE_KEY = 'branchverse:mvp:v1'

const emptyState: SavedState = {
  customNodes: [],
  likedNodeIds: [],
}

export function loadState(): SavedState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return structuredClone(emptyState)
    const parsed = JSON.parse(raw) as Partial<SavedState>
    return {
      customNodes: Array.isArray(parsed.customNodes) ? parsed.customNodes : [],
      likedNodeIds: Array.isArray(parsed.likedNodeIds) ? parsed.likedNodeIds : [],
    }
  } catch {
    return structuredClone(emptyState)
  }
}

export function saveState(state: SavedState): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
}

export function clearState(): void {
  localStorage.removeItem(STORAGE_KEY)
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
