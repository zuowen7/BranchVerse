import type { AccountState, Capabilities } from './types'

const DEFAULT_API_BASE = '/api/v1'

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
  /** The author's lifecycle, which is not the same thing as who may read it. Drafts are excluded
   *  from the public catalogue by the server; `visibility` is the separate audience question. */
  status?: 'draft' | 'published' | 'archived'
  derivation_kind?: 'original' | 'variant'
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
  viewer_has_liked: boolean
}

export interface RemoteAuthor {
  id: string
  handle: string
  display_name: string
  bio: string
}

export interface RemoteReader {
  story: RemoteStory
  current_node: RemoteNode
  choices: RemoteNode[]
  lineage: RemoteNode[]
  branch_root: RemoteNode | null
  authors: RemoteAuthor[]
}

export interface CommunityUser {
  id: string
  handle: string
  display_name: string
  bio: string
  email: string | null
  email_verified: boolean
  account_state: AccountState
  capabilities: Capabilities
  created_at: string
  updated_at: string
}

/**
 * What the bot-check widget produced, in the shape the server's BotCheckIn accepts.
 *
 * One nested object rather than provider fields spread across the registration body: the form
 * never learns which provider is in play, so swapping GeeTest for something else does not
 * change this type.
 */
export interface BotCheckAnswer {
  token?: string
  lot_number?: string
  captcha_output?: string
  pass_token?: string
  gen_time?: string
}

export class ApiError extends Error {
  /** The server's machine-readable code, when it sent one. The form branches on this rather
   *  than on the message, because branching on displayed prose is how translations break. */
  public readonly code: string | null

  constructor(public readonly status: number, message: string, code: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${communityApiBase}${path}`, {
    ...init,
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => null)
    const message = typeof detail?.detail === 'string' ? detail.detail
      : Array.isArray(detail?.detail) ? detail.detail.map((item: { msg?: string }) => item.msg || '输入无效').join('；')
      : `社区服务请求失败（${response.status}）`
    throw new ApiError(response.status, message, typeof detail?.code === 'string' ? detail.code : null)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export async function checkCommunityApi(): Promise<boolean> {
  try {
    const response = await fetch(`${serviceBase}/health`, { credentials: 'include' })
    return response.ok && Boolean((await response.json()).ok)
  } catch {
    return false
  }
}

export function registerCommunityUser(input: { handle: string; displayName?: string; password: string; email?: string; botCheck?: BotCheckAnswer | null; companyWebsite?: string }) {
  const displayName = (input.displayName ?? '').trim()
  return request<CommunityUser>('/auth/register', {
    method: 'POST',
    body: JSON.stringify({
      handle: input.handle,
      // Omitted rather than sent empty, because the server treats those two differently: leaving it
      // out means "use the handle", while an empty value is refused as a name somebody cleared.
      // Sending '' would turn the form's own blank field into an error.
      ...(displayName ? { display_name: displayName } : {}),
      password: input.password,
      email: input.email || null,
      // The hidden field, posted exactly as the form holds it: empty for every person, and
      // something else only for whatever filled every input. The server decides what that means.
      company_website: input.companyWebsite ?? '',
      // Omitted entirely when there is nothing to send: the server decides whether a check is
      // required, and an absent object is how a deployment with the gate off says "nothing asked".
      ...(input.botCheck ? { bot_check: input.botCheck } : {}),
    }),
  })
}

/** Sign in with either credential on the account: the address or the handle.
 *
 *  One field rather than two, and the server works out which it was given - see LoginIn on the
 *  server for why the client is not the one deciding. */
export function loginCommunityUser(input: { identifier: string; password: string }) {
  return request<CommunityUser>('/auth/login', { method: 'POST', body: JSON.stringify({ identifier: input.identifier, password: input.password }) })
}

/** Ask for another verification link. The server answers 202 whether or not the address exists,
 *  so there is nothing to branch on here beyond "the request was accepted". */
export function requestVerificationEmail(email: string) {
  return request<void>('/auth/request-verify-token', { method: 'POST', body: JSON.stringify({ email }) })
}

export function requestPasswordReset(email: string) {
  return request<void>('/auth/request-password-reset', { method: 'POST', body: JSON.stringify({ email }) })
}

export function resetCommunityPassword(token: string, password: string) {
  return request<void>('/auth/reset-password', { method: 'POST', body: JSON.stringify({ token, password }) })
}

export function verifyCommunityEmail(token: string) {
  return request<CommunityUser>('/auth/verify', { method: 'POST', body: JSON.stringify({ token }) })
}

export function logoutCommunityUser() {
  return request<void>('/auth/logout', { method: 'POST' })
}

export function getCommunityUser() {
  return request<CommunityUser>('/auth/me')
}

export function listRemoteStories(): Promise<RemoteStory[]> {
  return request('/stories')
}

export function getRemoteStory(storyId: string): Promise<RemoteStory> {
  return request(`/stories/${encodeURIComponent(storyId)}`)
}

/**
 * Start a new Original Story, which only an active Creator may do.
 *
 * No id is sent: the server owns Story identity, so a title cannot be squatted with a slug and two
 * creators cannot collide on one. The result is a draft, and a draft is not public until it is
 * published - see docs/creator-system-v0.11.md §10.1.
 */
export function createRemoteStory(input: {
  title: string
  subtitle?: string
  description?: string
  tags?: string[]
}): Promise<RemoteStory> {
  return request('/stories', {
    method: 'POST',
    body: JSON.stringify({
      title: input.title,
      subtitle: input.subtitle ?? '',
      description: input.description ?? '',
      tags: input.tags ?? [],
    }),
  })
}

/** Start a Variant Story from one node of a Story that allows derivation. */
export function deriveRemoteStory(sourceStoryId: string, input: {
  sourceNodeId: string
  title: string
  subtitle?: string
  description?: string
  tags?: string[]
}): Promise<RemoteStory> {
  return request(`/stories/${encodeURIComponent(sourceStoryId)}/derive`, {
    method: 'POST',
    body: JSON.stringify({
      source_node_id: input.sourceNodeId,
      title: input.title,
      subtitle: input.subtitle ?? '',
      description: input.description ?? '',
      tags: input.tags ?? [],
    }),
  })
}

export function getRemoteReader(storyId: string, nodeId: string): Promise<RemoteReader> {
  return request(`/stories/${encodeURIComponent(storyId)}/reader/${encodeURIComponent(nodeId)}`)
}

/** The Stories this account owns, including drafts the public catalogue must not show. */
export function listStudioStories(): Promise<RemoteStory[]> {
  return request('/studio/stories')
}

/** Change a Story's own metadata. Ownership is checked on the server, not here. */
export function updateRemoteStory(storyId: string, input: {
  title?: string
  subtitle?: string
  description?: string
  tags?: string[]
}): Promise<RemoteStory> {
  return request(`/stories/${encodeURIComponent(storyId)}`, {
    method: 'PATCH',
    body: JSON.stringify(input),
  })
}

/** Make a draft public. Publishing is a lifecycle step, not a field edit. */
export function publishRemoteStory(storyId: string): Promise<RemoteStory> {
  return request(`/stories/${encodeURIComponent(storyId)}/publish`, { method: 'POST' })
}

export function getRemoteNode(nodeId: string): Promise<RemoteNode> {
  return request(`/nodes/${encodeURIComponent(nodeId)}`)
}

export function listRemoteNodes(storyId: string, ranking: RemoteRanking = 'hot', parentId?: string): Promise<RemoteNode[]> {
  const query = new URLSearchParams({ ranking })
  if (parentId !== undefined) query.set('parent_id', parentId)
  return request(`/stories/${encodeURIComponent(storyId)}/nodes?${query}`)
}

export function createRemoteBranch(input: {
  storyId: string
  parentId: string
  title: string
  choiceLabel: string
  body: string
  ending?: boolean
}, idempotencyKey: string): Promise<RemoteNode> {
  return request(`/stories/${encodeURIComponent(input.storyId)}/nodes`, {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    body: JSON.stringify({
      parent_id: input.parentId,
      title: input.title,
      choice_label: input.choiceLabel,
      body: input.body,
      kind: 'community',
      ending: input.ending ?? false,
    }),
  })
}

export function setRemoteLike(nodeId: string, enabled: boolean): Promise<RemoteNode> {
  return request(`/nodes/${encodeURIComponent(nodeId)}/reactions/like`, {
    method: enabled ? 'PUT' : 'DELETE',
  })
}

export function recordRemoteEvent(input: {
  storyId: string
  nodeId?: string
  eventType: 'play' | 'complete' | 'branch_open' | 'choice_select' | 'story_open' | 'draft_started' | 'route_backtrack'
  sessionId?: string
  eventId?: string
}) {
  return request('/events', {
    method: 'POST',
    body: JSON.stringify({
      story_id: input.storyId,
      node_id: input.nodeId ?? null,
      event_type: input.eventType,
      session_id: input.sessionId ?? null,
      // Omitted rather than sent empty: the server reads a blank key as "no key", and sending one
      // would make every anonymous report collide on the same value.
      ...(input.eventId ? { event_id: input.eventId } : {}),
    }),
  })
}

export function getRemoteLineage(nodeId: string): Promise<{ node: RemoteNode; ancestors: RemoteNode[]; branch_root: RemoteNode | null }> {
  return request(`/nodes/${encodeURIComponent(nodeId)}/lineage`)
}
