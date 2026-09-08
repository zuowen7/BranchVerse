import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, communityApiBase, createRemoteBranch, getCommunityUser, listRemoteNodes, loginCommunityUser, recordRemoteEvent } from './communityApi'

afterEach(() => vi.unstubAllGlobals())

describe('API boundary', () => {
  it('defaults to same-origin, sends cookies and preserves HTTP error status', async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ detail: 'Expired' }), { status: 401 }))
    vi.stubGlobal('fetch', fetcher)
    expect(communityApiBase).toBe('/api/v1')
    await expect(getCommunityUser()).rejects.toMatchObject({ status: 401, message: 'Expired' })
    expect(fetcher).toHaveBeenCalledWith('/api/v1/auth/me', expect.objectContaining({ credentials: 'include' }))
  })

  it('reports validation text without echoing the invalid password input', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: [{ msg: 'Too short', input: 'secret' }] }), { status: 422 })))
    await expect(loginCommunityUser({ handle: 'aa', password: 'secret' })).rejects.toEqual(new ApiError(422, 'Too short'))
  })

  it('requests only direct children for navigation', async () => {
    const fetcher = vi.fn(async () => new Response('[]'))
    vi.stubGlobal('fetch', fetcher)
    await listRemoteNodes('world', 'hot', 'parent id')
    expect(fetcher).toHaveBeenCalledWith('/api/v1/stories/world/nodes?ranking=hot&parent_id=parent+id', expect.anything())
  })

  it('sends stable publication key and never submits an author or event user', async () => {
    const fetcher = vi.fn(async () => new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    await createRemoteBranch({ storyId: 's', parentId: 'p', title: 'T', choiceLabel: 'C', body: 'B' }, 'attempt-key')
    const init = (fetcher.mock.calls[0] as unknown as [string, RequestInit])[1]
    expect(init.headers).toMatchObject({ 'Idempotency-Key': 'attempt-key' })
    expect(JSON.parse(init.body as string)).not.toHaveProperty('author_id')
    await recordRemoteEvent({ storyId: 's', nodeId: 'p', eventType: 'play' })
    const eventInit = (fetcher.mock.calls[1] as unknown as [string, RequestInit])[1]
    expect(JSON.parse(eventInit.body as string)).not.toHaveProperty('user_id')
  })
})
