// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

/**
 * The public entry, end to end through the real router.
 *
 * Two promises are being held down, and neither is visible from a unit test:
 *
 *   1. A stranger opening `/` sees a story site - not "PREVIEW", not "API ONLINE", not a hint that
 *      there is another, local version of the product behind a link (docs/text-platform-v0.11.md
 *      §30: 正式 UI 不出现 API / SQLite / UUID / provenance 字段名).
 *   2. A deep link is a real address: `/story/:id/read/:node` opens that Node, and moving through
 *      the story rewrites the address bar so the reader can share where they are.
 */

const story = {
  id: 'last-train', owner_id: 'owner', title: '末班列车', subtitle: '', description: '雨夜的站台。',
  tags: ['雨夜'], root_node_id: 'station', visibility: 'public', created_at: '', updated_at: '',
  node_count: 3, community_count: 0, plays: 4,
}

const station = {
  id: 'station', story_id: 'last-train', parent_id: null, title: '雨夜的站台', choice_label: '',
  body: '你在空荡的站台上等一列不知何时到站的车。', author_id: 'owner', kind: 'canon', ending: false,
  branched_from_node_id: null, branch_root_node_id: null, branch_depth: 0, created_at: '',
  likes: 1, plays: 4, completions: 0, hot_score: 1, viewer_has_liked: false,
}

const board = { ...station, id: 'board-train', parent_id: 'station', title: '上车', choice_label: '上车', body: '车门开了。' }

const readerBody = {
  story, current_node: station, choices: [board], lineage: [], branch_root: null,
  authors: [{ id: 'owner', handle: 'leo', display_name: 'Leo', bio: '' }],
}

function stubApi() {
  // Keyed by the endpoint plus its query string, because that is what the reader sends: the
  // catalogue, one aggregate reader request per node, and telemetry.
  const routes: Record<string, unknown> = {
    '/stories': [story],
    '/stories/last-train': story,
    '/stories/last-train/reader/station': readerBody,
    '/stories/last-train/reader/board-train': { ...readerBody, current_node: board, choices: [] },
    '/stories/last-train/nodes': [board],
    '/nodes/station/lineage': { node: station, ancestors: [], branch_root: null },
  }
  const fetcher = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url: string) => {
    if (url.endsWith('/health')) return new Response(JSON.stringify({ ok: true }))
    if (url.endsWith('/auth/me')) return new Response(JSON.stringify({ detail: 'login required' }), { status: 401 })
    if (url.startsWith('/api/v1/events')) return new Response('{}')
    const path = url.replace(/^\/api\/v1/, '').split('?')[0]
    if (path in routes) return new Response(JSON.stringify(routes[path]))
    throw new Error(`no stub for ${url}`)
  })
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}

async function openAt(path: string) {
  const { default: CommunityApp } = await import('./CommunityApp.vue')
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: CommunityApp }],
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(CommunityApp, { global: { plugins: [router] } })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  stubApi()
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

describe('a stranger opening the library', () => {
  it('is told what this site is, in plain language', async () => {
    const { wrapper } = await openAt('/')
    const text = wrapper.text()

    expect(text).toContain('末班列车')
    expect(text).toContain('开始阅读')
    for (const jargon of ['PREVIEW', 'API ONLINE', 'API OFFLINE', 'SQLite', '本地 Demo', 'SERVER-BACKED']) {
      expect(text).not.toContain(jargon)
    }
    wrapper.unmount()
  })

  it('does not offer the local lab as a navigation choice', async () => {
    const { wrapper } = await openAt('/')
    const links = wrapper.findAll('a').map(link => link.attributes('href') ?? '')
    expect(links.some(href => href.includes('/lab'))).toBe(false)
    wrapper.unmount()
  })
})

describe('a shared node link', () => {
  it('opens that node with its byline, not the account id', async () => {
    const { wrapper } = await openAt('/story/last-train/read/station')

    expect(wrapper.text()).toContain('雨夜的站台')
    expect(wrapper.text()).toContain('@leo')
    expect(wrapper.text()).not.toContain('@owner')
    wrapper.unmount()
  })

  it('rewrites the address bar as the reader chooses, so where they are is shareable', async () => {
    const { wrapper, router } = await openAt('/story/last-train/read/station')
    const choice = wrapper.findAll('.remote-choice button, .remote-choice')
    expect(choice.length).toBeGreaterThan(0)

    await wrapper.findAll('button').find(button => button.text().includes('上车'))!.trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/story/last-train/read/board-train')
    wrapper.unmount()
  })
})
