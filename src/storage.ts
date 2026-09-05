import type {
  CreatorProfile,
  NodeSignals,
  RankingMode,
  ReadingProgress,
  SavedState,
  StoryNode,
} from './types'

const STORAGE_KEY = 'branchverse:mvp:v3'
const LEGACY_V2_KEY = 'branchverse:mvp:v2'
const LEGACY_V1_KEY = 'branchverse:mvp:v1'
const DEFAULT_STORY = 'last-train'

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

function normalizeNode(node: StoryNode): StoryNode {
  return {
    ...node,
    storyId: node.storyId ?? DEFAULT_STORY,
  }
}

function normalizeState(value: unknown): SavedState {
  const parsed = (value && typeof value === 'object' ? value : {}) as Partial<SavedState> & {
    progress?: ReadingProgress | null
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
    parsed.rankingMode === 'new' || parsed.rankingMode === 'canon' || parsed.rankingMode === 'hot'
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
  try {
    const current = localStorage.getItem(STORAGE_KEY)
    if (current) return normalizeState(JSON.parse(current))

    for (const key of [LEGACY_V2_KEY, LEGACY_V1_KEY]) {
      const raw = localStorage.getItem(key)
      if (!raw) continue
      const migrated = normalizeState(JSON.parse(raw))
      localStorage.setItem(STORAGE_KEY, JSON.stringify(migrated))
      return migrated
    }
    return emptyState()
  } catch {
    return emptyState()
  }
}

export function saveState(state: SavedState): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
}

export function clearState(): void {
  localStorage.removeItem(STORAGE_KEY)
  localStorage.removeItem(LEGACY_V2_KEY)
  localStorage.removeItem(LEGACY_V1_KEY)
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
