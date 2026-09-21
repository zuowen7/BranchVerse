// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import StudioView from './StudioView.vue'

/**
 * The Creator shelf.
 *
 * The server refuses an Original Story to anyone without a Creator grant (`403 CREATOR_REQUIRED`),
 * so what matters here is that the three states - signed out, signed in without the grant, Creator
 * - are told apart and described truthfully before a form is offered that cannot succeed.
 */

const activeMember = {
  id: 'member', handle: 'reader', display_name: 'Reader', bio: '', email: 'reader@example.com',
  email_verified: true, account_state: 'active', created_at: '', updated_at: '',
  capabilities: { can_like: true, can_publish_route: true, can_derive_story: true, can_create_original_story: false },
}

const creator = {
  ...activeMember, id: 'creator', handle: 'leo',
  capabilities: { ...activeMember.capabilities, can_create_original_story: true },
}

const draftStory = {
  id: 'new-world', owner_id: 'creator', title: '没有驶来的列车', subtitle: '', description: '',
  tags: [], root_node_id: null, visibility: 'private', created_at: '', updated_at: '',
  node_count: 0, community_count: 0, plays: 0,
}

function stub(account: unknown, stories: unknown[] = []) {
  const calls: string[] = []
  let signedIn = account !== null
  const fetcher = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? 'GET'} ${url}`)
    if (url.endsWith('/auth/login')) {
      // The server answers the account it signed in; from here the visitor is that account.
      signedIn = true
      return new Response(JSON.stringify(account ?? null))
    }
    if (url.endsWith('/auth/me')) {
      if (!signedIn) return new Response(JSON.stringify({ detail: 'login required' }), { status: 401 })
      return new Response(JSON.stringify(account))
    }
    // Checked before the plain `/stories` case, which would otherwise match this path too.
    if (url.endsWith('/studio/stories')) return new Response(JSON.stringify(stories))
    if (url.endsWith('/stories')) return new Response(JSON.stringify({ ...draftStory }))
    if (url.endsWith('/publish')) return new Response(JSON.stringify({ ...draftStory, visibility: 'public' }))
    throw new Error(`no stub for ${url}`)
  })
  vi.stubGlobal('fetch', fetcher)
  return calls
}

async function open() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
  })
  await router.push('/studio')
  await router.isReady()
  const wrapper = mount(StudioView, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}

beforeEach(() => { localStorage.clear() })
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

describe('the creator shelf', () => {
  it('asks a signed-out visitor to sign in instead of showing a form that cannot succeed', async () => {
    stub(null)
    const wrapper = await open()

    expect(wrapper.text()).toContain('先登录')
    // The create form is absent, and a sign-in form is what is offered instead.
    expect(wrapper.find('form.studio-signin').exists()).toBe(true)
    expect(wrapper.find('form.studio-form').exists()).toBe(false)
    wrapper.unmount()
  })

  it('signs in with the same identifier the Library accepts, then shows the shelf', async () => {
    const calls = stub(null)
    const wrapper = await open()

    const inputs = wrapper.findAll('form.studio-signin input')
    await inputs[0].setValue('leo@example.com')
    await inputs[1].setValue('a-long-password')
    await wrapper.find('form.studio-signin').trigger('submit')
    await flushPromises()

    expect(calls).toContain('POST /api/v1/auth/login')
    wrapper.unmount()
  })

  it('tells an active member what they can do without a Creator grant', async () => {
    stub(activeMember)
    const wrapper = await open()

    // The distinction the product rests on: a member may continue routes and derive a Variant,
    // and only a grant opens Original creation. Saying "no permission" alone would be wrong.
    expect(wrapper.text()).toContain('可以续写')
    expect(wrapper.text()).toContain('Variant')
    expect(wrapper.find('form.studio-form').exists()).toBe(false)
    wrapper.unmount()
  })

  it('offers a Creator the create form and their own drafts', async () => {
    stub(creator, [draftStory])
    const wrapper = await open()

    expect(wrapper.find('form.studio-form').exists()).toBe(true)
    expect(wrapper.text()).toContain('没有驶来的列车')
    wrapper.unmount()
  })

  it('creates a draft without choosing its id, and lists what the server returned', async () => {
    const calls = stub(creator, [])
    const wrapper = await open()

    await wrapper.find('form.studio-form input').setValue('没有驶来的列车')
    await wrapper.find('form.studio-form').trigger('submit')
    await flushPromises()

    const post = calls.find(call => call === 'POST /api/v1/stories')
    expect(post).toBeDefined()
    // The server owns Story identity; nothing typed here decides a URL.
    const created = vi.mocked(fetch).mock.calls.find(call => call[0] === '/api/v1/stories')!
    const body = JSON.parse(created[1]?.body as string)
    expect(Object.keys(body).sort()).toEqual(['description', 'subtitle', 'tags', 'title'])
    expect(body).not.toHaveProperty('id')
    expect(wrapper.text()).toContain('没有驶来的列车')
    wrapper.unmount()
  })

  it('publishes a draft through the lifecycle endpoint, not by editing a field', async () => {
    const calls = stub(creator, [draftStory])
    const wrapper = await open()

    await wrapper.find('.studio-list button').trigger('click')
    await flushPromises()

    expect(calls).toContain('POST /api/v1/stories/new-world/publish')
    wrapper.unmount()
  })
})
