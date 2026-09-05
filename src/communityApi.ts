const DEFAULT_API_BASE = 'http://127.0.0.1:8000/api/v1'

export const communityApiBase = (import.meta.env.VITE_BRANCHVERSE_API_URL || DEFAULT_API_BASE).replace(/\/$/, '')
const serviceBase = communityApiBase.replace(/\/api\/v1$/, '')

export type RemoteRouteKind = 'canon' | 'community' | 'personal'
export type RemoteRanking = 'hot' | 'newest' | 'canon'

export interface RemoteStory {
  id: string
  owner_id: string
  title: string
  subtitle: string
  description: string
  tags: string[]
  root_node_id: string | null
  visibility: 'public' | 'unlisted' | 'private'
  created_at: string
  updated_at: string
  node_count: number
  community_count: number
  plays: number
}

export interface RemoteNode {
  id: string
  story_id: string
  parent_id: string | null
  title: string
  choice_label: string
  body: string
  author_id: string
  kind: RemoteRouteKind
  ending: boolean
  branched_from_node_id: string | null
  branch_root_node_id: string | null
  branch_depth: number
  created_at: string
  likes: number
  plays: number
  completions: number
  hot_score: number
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${communityApiBase}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => null)
    throw new Error(detail?.detail || `BranchVerse API ${response.status}`)
  }
  return response.json() as Promise<T>
}

export async function checkCommunityApi(): Promise<boolean> {
  try {
    const response = await fetch(`${serviceBase}/health`)
    return response.ok && Boolean((await response.json()).ok)
  } catch {
    return false
  }
}

export function syncCreatorProfile(input: { id: string; handle: string; displayName: string; bio?: string }) {
  return request(`/users/${encodeURIComponent(input.id)}`, {
    method: 'PUT',
    body: JSON.stringify({ handle: input.handle, display_name: input.displayName, bio: input.bio ?? '' }),
  })
}

export function listRemoteStories(): Promise<RemoteStory[]> {
  return request('/stories')
}

export function listRemoteNodes(storyId: string, ranking: RemoteRanking = 'hot'): Promise<RemoteNode[]> {
  return request(`/stories/${encodeURIComponent(storyId)}/nodes?ranking=${ranking}`)
}

export function createRemoteBranch(input: {
  storyId: string
  parentId: string
  title: string
  choiceLabel: string
  body: string
  authorId: string
  ending?: boolean
}): Promise<RemoteNode> {
  return request(`/stories/${encodeURIComponent(input.storyId)}/nodes`, {
    method: 'POST',
    body: JSON.stringify({
      parent_id: input.parentId,
      title: input.title,
      choice_label: input.choiceLabel,
      body: input.body,
      author_id: input.authorId,
      kind: 'community',
      ending: input.ending ?? false,
    }),
  })
}

export function setRemoteLike(nodeId: string, userId: string, enabled: boolean): Promise<RemoteNode> {
  return request(`/nodes/${encodeURIComponent(nodeId)}/reactions/like`, {
    method: enabled ? 'PUT' : 'DELETE',
    body: JSON.stringify({ user_id: userId }),
  })
}

export function recordRemoteEvent(input: {
  userId?: string
  storyId: string
  nodeId?: string
  eventType: 'play' | 'complete' | 'branch_open' | 'branch_publish'
  sessionId?: string
}) {
  return request('/events', {
    method: 'POST',
    body: JSON.stringify({
      user_id: input.userId ?? null,
      story_id: input.storyId,
      node_id: input.nodeId ?? null,
      event_type: input.eventType,
      session_id: input.sessionId ?? null,
    }),
  })
}

export function getRemoteLineage(nodeId: string): Promise<{ node: RemoteNode; ancestors: RemoteNode[]; branch_root: RemoteNode | null }> {
  return request(`/nodes/${encodeURIComponent(nodeId)}/lineage`)
}
