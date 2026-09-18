import type {
  CreatorProfile,
  NodeSignals,
  RankingMode,
  ReadingProgress,
  SavedState,
  StoryNode,
} from './types'
import { seedStories } from './data/catalog'
import { assertReadingGraph, normalizeRoutes } from './domain/routes'
import { preserveUnreadable, removeRaw, writeRaw } from './storageGuard'

const STORAGE_KEY = 'branchverse:mvp:v4'
const LEGACY_V3_KEY = 'branchverse:mvp:v3'
const LEGACY_V2_KEY = 'branchverse:mvp:v2'
const LEGACY_V1_KEY = 'branchverse:mvp:v1'
const DEFAULT_STORY = 'last-train'
let loadWarning = ''
let unreadableSnapshot: string | null = null

export function stateLoadWarning(): string {
  return loadWarning
}

function defaultProfile(): CreatorProfile {
  return {
    id: 'local-creator',
    handle: 'you',
    displayName: '你',
    bio: '正在 BranchVerse 上尝试写出另一种后来。',
    joinedAt: new Date().toISOString(),
  }
}

function emptyState(): SavedState {
  return {
    customNodes: [],
    likedNodeIds: [],
    progressByStory: {},
    activeStoryId: DEFAULT_STORY,
    profile: defaultProfile(),
    signals: {},
    rankingMode: 'hot',
  }
}

function normalizeProgress(value: unknown, fallbackStoryId = DEFAULT_STORY): ReadingProgress | null {
  if (!value || typeof value !== 'object') return null
  const candidate = value as Partial<ReadingProgress>
  if (typeof candidate.currentNodeId !== 'string' || !Array.isArray(candidate.path)) return null
  const path = candidate.path.filter((item): item is string => typeof item === 'string')
  if (!path.length) return null
  return {
    storyId: typeof candidate.storyId === 'string' ? candidate.storyId : fallbackStoryId,
    currentNodeId: candidate.currentNodeId,
    path,
    updatedAt: typeof candidate.updatedAt === 'string' ? candidate.updatedAt : new Date().toISOString(),
  }
}

function normalizeProfile(value: unknown): CreatorProfile {
  if (!value || typeof value !== 'object') return defaultProfile()
  const candidate = value as Partial<CreatorProfile>
  const fallback = defaultProfile()
  return {
    id: typeof candidate.id === 'string' && candidate.id ? candidate.id : fallback.id,
    handle: typeof candidate.handle === 'string' && candidate.handle ? candidate.handle : fallback.handle,
    displayName:
      typeof candidate.displayName === 'string' && candidate.displayName ? candidate.displayName : fallback.displayName,
    bio: typeof candidate.bio === 'string' ? candidate.bio : fallback.bio,
    joinedAt: typeof candidate.joinedAt === 'string' ? candidate.joinedAt : fallback.joinedAt,
  }
}

function normalizeSignals(value: unknown): Record<string, NodeSignals> {
  if (!value || typeof value !== 'object') return {}
  const result: Record<string, NodeSignals> = {}
  for (const [id, raw] of Object.entries(value as Record<string, unknown>)) {
    if (!raw || typeof raw !== 'object') continue
    const signal = raw as Partial<NodeSignals>
    result[id] = {
      plays: typeof signal.plays === 'number' && Number.isFinite(signal.plays) ? Math.max(0, signal.plays) : 0,
      completions:
        typeof signal.completions === 'number' && Number.isFinite(signal.completions)
          ? Math.max(0, signal.completions)
          : 0,
    }
  }
  return result
}

function normalizeNode(value: unknown): StoryNode {
  if (!value || typeof value !== 'object') throw new Error('本地路线结构不完整')
  const node = value as StoryNode
  if (typeof node.id !== 'string' || typeof node.title !== 'string' || typeof node.body !== 'string' ||
      typeof node.choiceLabel !== 'string' || typeof node.author !== 'string' ||
      (node.parentId !== null && typeof node.parentId !== 'string') ||
      !['canon', 'community', 'personal'].includes(node.kind)) throw new Error('本地路线结构不完整')
  return {
    ...node,
    storyId: node.storyId ?? DEFAULT_STORY,
  }
}

function normalizeState(value: unknown): SavedState {
  const parsed = (value && typeof value === 'object' ? value : {}) as Omit<Partial<SavedState>, 'rankingMode'> & {
    progress?: ReadingProgress | null
    rankingMode?: string
  }
  const progressByStory: Record<string, ReadingProgress> = {}
  if (parsed.progressByStory && typeof parsed.progressByStory === 'object') {
    for (const [storyId, raw] of Object.entries(parsed.progressByStory)) {
      const progress = normalizeProgress(raw, storyId)
      if (progress) progressByStory[storyId] = progress
    }
  }
  const legacyProgress = normalizeProgress(parsed.progress, DEFAULT_STORY)
  if (legacyProgress && !progressByStory[DEFAULT_STORY]) progressByStory[DEFAULT_STORY] = legacyProgress

  const rankingMode: RankingMode =
    parsed.rankingMode === 'new' ? 'newest' :
    parsed.rankingMode === 'newest' || parsed.rankingMode === 'canon' || parsed.rankingMode === 'hot'
      ? parsed.rankingMode
      : 'hot'

  return {
    customNodes: Array.isArray(parsed.customNodes) ? parsed.customNodes.map(normalizeNode) : [],
    likedNodeIds: Array.isArray(parsed.likedNodeIds)
      ? parsed.likedNodeIds.filter((item): item is string => typeof item === 'string')
      : [],
    progressByStory,
    activeStoryId: typeof parsed.activeStoryId === 'string' ? parsed.activeStoryId : DEFAULT_STORY,
    profile: normalizeProfile(parsed.profile),
    signals: normalizeSignals(parsed.signals),
    rankingMode,
  }
}

export function loadState(): SavedState {
  loadWarning = ''
  unreadableSnapshot = null
  try {
    for (const key of [STORAGE_KEY, LEGACY_V3_KEY, LEGACY_V2_KEY, LEGACY_V1_KEY]) {
      const raw = localStorage.getItem(key)
      if (!raw) continue
      try {
        const migrated = normalizeState(JSON.parse(raw))
        const seeds = seedStories.flatMap((story) => story.nodes)
        const combined = [...seeds, ...migrated.customNodes]
        try {
          assertReadingGraph(combined)
          const corrected = normalizeRoutes(combined)
          migrated.customNodes = corrected.slice(seeds.length)
        } catch {
          // Keep damaged components intact; the studio can surface them for repair.
          migrated.customNodes = normalizeRoutes(combined, false).slice(seeds.length)
          loadWarning = '发现本地路线连接异常，原数据已保留，可在创作台检查并导出。'
          return migrated
        }
        if (key !== STORAGE_KEY) {
          try {
            // Never delete or overwrite the original during an upgrade.
            if (localStorage.getItem(`${key}:backup`) === null) localStorage.setItem(`${key}:backup`, raw)
            saveState(migrated)
          } catch {
            loadWarning = '本地升级尚未保存，旧数据仍保留。请释放浏览器存储空间后重试。'
          }
        }
        return migrated
      } catch {
        if (key === STORAGE_KEY) unreadableSnapshot = raw
        loadWarning = '部分本地存档无法读取，原始数据仍保留，未覆盖旧存档。'
      }
    }
    return emptyState()
  } catch {
    loadWarning = '浏览器暂不允许读取本地存档。'
    return emptyState()
  }
}

export function saveState(state: SavedState): void {
  if (unreadableSnapshot !== null) {
    // Do not overwrite an unreadable current-version file while falling back to
    // an older version. A failed recovery backup must also prevent the new write.
    preserveUnreadable(STORAGE_KEY, unreadableSnapshot)
    unreadableSnapshot = null
  }
  // Throws on purpose: the migration path below relies on a failed write being visible so it
  // can tell the user the upgrade was not saved and the old snapshot is still intact.
  if (!writeRaw(STORAGE_KEY, state)) throw new Error('本地存档写入失败')
}

export function clearState(): void {
  unreadableSnapshot = null
  for (const key of [STORAGE_KEY, LEGACY_V3_KEY, LEGACY_V2_KEY, LEGACY_V1_KEY]) {
    removeRaw(key)
    removeRaw(`${key}:backup`)
  }
}

export function createNode(input: {
  storyId: string
  parent: StoryNode
  title: string
  choiceLabel: string
  body: string
  profile: CreatorProfile
}): StoryNode {
  const id = `community-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
  return {
    id,
    storyId: input.storyId,
    parentId: input.parent.id,
    title: input.title.trim(),
    choiceLabel: input.choiceLabel.trim(),
    body: input.body.trim(),
    author: input.profile.displayName,
    authorId: input.profile.id,
    kind: 'community',
    likes: 0,
    plays: 0,
    completions: 0,
    createdAt: new Date().toISOString(),
    provenance: {
      branchedFromNodeId: input.parent.id,
      branchedFromAuthorId: input.parent.authorId,
      branchedFromBranchRootId:
        input.parent.provenance?.branchRootId ?? (input.parent.kind !== 'canon' ? input.parent.id : undefined),
      branchRootId: id,
      depth: (input.parent.provenance?.depth ?? (input.parent.kind === 'canon' ? 0 : 1)) + 1,
    },
  }
}
