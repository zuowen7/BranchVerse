export type RouteKind = 'canon' | 'community' | 'personal'
export type RankingMode = 'hot' | 'newest' | 'canon'

/** The account's own state, as opposed to what it may do. `guest` is a request with no session. */
export type AccountState = 'guest' | 'verification-pending' | 'active'

/**
 * What the server says this account may do.
 *
 * Sent rather than worked out here: which actions a confirmation, a role or a suspension gates is
 * a server rule, and a client that recomputed it would hold a copy that goes stale silently. The
 * names are the wire's, not camelCased, for the same reason - they are a contract, not a detail.
 */
export interface Capabilities {
  can_like: boolean
  can_publish_route: boolean
  can_derive_story: boolean
  can_create_original_story: boolean
}

export interface CreatorProfile {
  id: string
  handle: string
  displayName: string
  bio: string
  joinedAt: string
  /** Absent on accounts that predate email registration, and where the address is optional. */
  email?: string | null
  /** Whether publishing is allowed yet. False for an account waiting on a confirmation link. */
  emailVerified?: boolean
  /** Absent on the local-first profile, which has no server behind it to ask. */
  accountState?: AccountState
  capabilities?: Capabilities
}

export interface BranchProvenance {
  branchedFromNodeId: string
  branchedFromAuthorId?: string
  branchedFromBranchRootId?: string
  branchRootId: string
  depth: number
}

export interface NodeSignals {
  plays: number
  completions: number
}

export interface StoryNode {
  id: string
  storyId?: string
  parentId: string | null
  title: string
  choiceLabel: string
  body: string
  author: string
  authorId?: string
  kind: RouteKind
  likes: number
  plays?: number
  completions?: number
  createdAt: string
  ending?: boolean
  provenance?: BranchProvenance
  viewerHasLiked?: boolean
  hotScore?: number
}

export interface StoryMeta {
  id: string
  title: string
  subtitle: string
  description: string
  tags: string[]
  rootId: string
  creator?: string
  releaseLabel?: string
  ownerId?: string
  visibility?: 'public' | 'unlisted' | 'private'
  nodeCount?: number
  communityCount?: number
  plays?: number
}

export interface StoryBundle {
  meta: StoryMeta
  nodes: StoryNode[]
}

export interface ReadingProgress {
  storyId: string
  currentNodeId: string
  path: string[]
  updatedAt: string
}

/**
 * Something a reader asked for just before an account flow interrupted them.
 *
 * Named here rather than inside the composable because a store has to be able to hold it: the
 * intention is written to sessionStorage so a reload or a confirmation link cannot lose it
 * (docs/account-flow-v0.10.md section 7.2). `compose` is deliberately absent - writing needs no
 * account, so there is nothing for a sign-in to release.
 */
export type PendingAction =
  | { type: 'like'; storyId: string; nodeId: string; enabled: boolean }
  | { type: 'publish' }

export interface SavedState {
  customNodes: StoryNode[]
  likedNodeIds: string[]
  progressByStory: Record<string, ReadingProgress>
  activeStoryId: string
  profile: CreatorProfile
  signals: Record<string, NodeSignals>
  rankingMode: RankingMode
}

export interface StoryProject {
  schema: 'branchverse.story'
  version: 1
  exportedAt: string
  meta: StoryMeta
  nodes: StoryNode[]
}

export type ValidationLevel = 'error' | 'warning' | 'info'

export interface ValidationIssue {
  level: ValidationLevel
  code: string
  message: string
  nodeId?: string
}
