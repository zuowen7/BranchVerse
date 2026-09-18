import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError, communityApiBase, createRemoteBranch, getCommunityUser, listRemoteNodes,
  loginCommunityUser, recordRemoteEvent, registerCommunityUser, requestVerificationEmail, verifyCommunityEmail,
} from './communityApi'

afterEach(() => vi.unstubAllGlobals())

describe('API boundary', () => {
  it('defaults to same-origin, sends cookies and preserves HTTP error status', async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ detail: 'Expired' }), { status: 401 }))
    vi.stubGlobal('fetch', fetcher)
    expect(communityApiBase).toBe('/api/v1')
    await expect(getCommunityUser()).rejects.toMatchObject({ status: 401, message: 'Expired' })
    expect(fetcher).toHaveBeenCalledWith('/api/v1/auth/me', expect.objectContaining({ credentials: 'include' }))
  })

  it('carries the server error code, because the form branches on it and not on prose', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'handle already exists', code: 'REGISTER_HANDLE_TAKEN' }), { status: 409 },
    )))
    await expect(registerCommunityUser({ handle: 'writer', displayName: 'W', password: 'a-long-password' }))
      .rejects.toMatchObject({ status: 409, code: 'REGISTER_HANDLE_TAKEN' })
  })

  it('omits the bot check entirely when there is nothing to send', async () => {
    const fetcher = vi.fn(async () => new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    await registerCommunityUser({ handle: 'writer', displayName: 'W', password: 'a-long-password' })
    const plain = JSON.parse((fetcher.mock.calls[0] as unknown as [string, RequestInit])[1].body as string)
    // An absent object is how a deployment with the gate off says "nothing was asked". Sending an
    // empty one instead would claim a check happened and produced nothing.
    expect(plain).not.toHaveProperty('bot_check')
    expect(plain.email).toBeNull()

    await registerCommunityUser({
      handle: 'writer', displayName: 'W', password: 'a-long-password', email: 'w@example.com',
      botCheck: { lot_number: 'lot', captcha_output: 'out', pass_token: 'pass', gen_time: '1' },
    })
    const checked = JSON.parse((fetcher.mock.calls[1] as unknown as [string, RequestInit])[1].body as string)
    expect(checked.bot_check).toEqual({ lot_number: 'lot', captcha_output: 'out', pass_token: 'pass', gen_time: '1' })
    expect(checked.email).toBe('w@example.com')
  })

  it('omits the display name when it is blank, instead of sending an empty one', async () => {
    const fetcher = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => new Response('{}'))
    vi.stubGlobal('fetch', fetcher)

    // The form no longer has the field, so it arrives empty. The server refuses an empty
    // display_name but fills in the handle when the field is absent, and those are deliberately
    // different answers - so this boundary has to omit rather than send ''.
    await registerCommunityUser({ handle: '槐序', displayName: '', password: 'a-long-password' })
    const omitted = JSON.parse(fetcher.mock.calls[0][1]?.body as string)
    expect(omitted).not.toHaveProperty('display_name')
    expect(omitted.handle).toBe('槐序')

    // A name that differs is still sent, and trimmed.
    await registerCommunityUser({ handle: 'huaixu', displayName: '  槐序  ', password: 'a-long-password' })
    const sent = JSON.parse(fetcher.mock.calls[1][1]?.body as string)
    expect(sent.display_name).toBe('槐序')
  })

  it('posts the hidden field as the form holds it, empty for every person', async () => {
    const fetcher = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => new Response('{}'))
    vi.stubGlobal('fetch', fetcher)

    await registerCommunityUser({ handle: 'writer', displayName: 'W', password: 'a-long-password' })
    const untouched = JSON.parse(fetcher.mock.calls[0][1]?.body as string)
    // Always present, and empty unless something filled every input it could find.
    expect(untouched.company_website).toBe('')

    await registerCommunityUser({ handle: 'writer', displayName: 'W', password: 'a-long-password', companyWebsite: 'https://spam.example.com' })
    const filled = JSON.parse(fetcher.mock.calls[1][1]?.body as string)
    expect(filled.company_website).toBe('https://spam.example.com')
  })

  it('keeps the two verification calls on their own routes', async () => {
    const fetcher = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    await requestVerificationEmail('reader@example.com')
    await verifyCommunityEmail('a-token')

    const body = (index: number) => JSON.parse(fetcher.mock.calls[index][1]?.body as string)
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/auth/request-verify-token')
    expect(body(0)).toEqual({ email: 'reader@example.com' })
    expect(fetcher.mock.calls[1][0]).toBe('/api/v1/auth/verify')
    expect(body(1)).toEqual({ token: 'a-token' })
  })

  it('reports validation text without echoing the invalid password input', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: [{ msg: 'Too short', input: 'secret' }] }), { status: 422 })))
    await expect(loginCommunityUser({ identifier: 'aa', password: 'secret' })).rejects.toEqual(new ApiError(422, 'Too short'))
  })

  it('sends the login credential as an identifier, because the server decides which one it is', async () => {
    const fetcher = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    await loginCommunityUser({ identifier: 'reader@example.com', password: 'a-long-password' })

    const init = (fetcher.mock.calls[0] as unknown as [string, RequestInit])[1]
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/auth/login')
    expect(JSON.parse(init.body as string)).toEqual({ identifier: 'reader@example.com', password: 'a-long-password' })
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
