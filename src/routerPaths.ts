/**
 * The public URL shape, in one place.
 *
 * URLs are the product's addressing scheme: a Story and a Node are things a reader links to,
 * shares, and reloads onto. Keeping the translation between a route and a reader position here -
 * rather than inside a component - means the shape can be tested without mounting anything, and
 * the old `?mode=community&story=...` links keep resolving through the same code path they are
 * migrated by.
 *
 * See docs/text-platform-v0.11.md §3.1.
 */

export interface RouteLocation {
  path: string
  query?: Record<string, unknown> | string
}

export type ParsedQuery = Record<string, string>

export function parseQuery(search: string): ParsedQuery {
  const query: ParsedQuery = {}
  for (const [key, value] of new URLSearchParams(search)) query[key] = value
  return query
}

/**
 * Where the reader is, from the path first and the query second.
 *
 * The path is authoritative once a link has been shared in the new shape; the query parameters are
 * what a link mailed before the router existed still carries. Both are read so an already-sent
 * verification or reset mail keeps working for the length of its token's life, which is the
 * compatibility window docs/architecture-audit-2026-09-18.md §2.13 requires.
 */
export function readerTarget(route: RouteLocation): { storyId: string | null; nodeId: string | null } {
  const params = routeParams(route)
  const query = typeof route.query === 'string' ? parseQuery(route.query) : queryValues(route.query)
  const storyId = params.storyId ?? query.story ?? null
  const nodeId = params.nodeId ?? query.node ?? null
  return { storyId: storyId || null, nodeId: nodeId || null }
}

/** A token from either the current route's query or a raw search string. */
export function tokenFrom(search: string, ...names: string[]): string | null {
  const query = parseQuery(search)
  for (const name of names) {
    const value = query[name]
    if (value) return value
  }
  return null
}

/** The canonical, shareable location of one Node inside one Story. */
export function readerPath(storyId: string, nodeId: string): string {
  return `/story/${encodeURIComponent(storyId)}/read/${encodeURIComponent(nodeId)}`
}

/** The shareable location of a Story's opening, before a reader has chosen anything. */
export function storyPath(storyId: string): string {
  return `/story/${encodeURIComponent(storyId)}`
}

function routeParams(route: RouteLocation): { storyId: string | null; nodeId: string | null } {
  const match = /^\/story\/([^/]+)(?:\/read\/([^/]+))?/.exec(route.path)
  if (!match) return { storyId: null, nodeId: null }
  return {
    storyId: decodeURIComponent(match[1]),
    nodeId: match[2] ? decodeURIComponent(match[2]) : null,
  }
}

function queryValues(query: Record<string, unknown> | undefined): ParsedQuery {
  if (!query) return {}
  const result: ParsedQuery = {}
  for (const [key, value] of Object.entries(query)) {
    if (typeof value === 'string') result[key] = value
    else if (Array.isArray(value) && typeof value[0] === 'string') result[key] = value[0]
  }
  return result
}
