import { reactive, ref } from 'vue'
import { apiStorySource, communityAuth } from '../adapters/apiStorySource'
import { ApiError, checkCommunityApi } from '../communityApi'
import type { PublishRoute, StoryDataSource, StoryLineage } from '../domain/dataSource'
import type { CreatorProfile, RankingMode, StoryMeta, StoryNode } from '../types'
import { useReader } from './useReader'

type PendingAction =
  | { type: 'like'; storyId: string; nodeId: string; enabled: boolean }
  | { type: 'compose'; storyId: string; node: StoryNode }
  | { type: 'publish' }

interface Dependencies {
  source: StoryDataSource & { getStory(id: string): Promise<StoryMeta> }
  auth: typeof communityAuth
  health: () => Promise<boolean>
  newKey: () => string
}

export function useCommunity(dependencies: Partial<Dependencies> = {}) {
  const { source, auth, health, newKey } = {
    source: apiStorySource, auth: communityAuth, health: checkCommunityApi,
    newKey: () => crypto.randomUUID(), ...dependencies,
  }
  const reader = useReader()
  const user = ref<CreatorProfile | null>(null)
  const online = ref(false)
  const busy = ref(true)
  const navigating = ref(false)
  const publishing = ref(false)
  const liking = ref(false)
  const authBusy = ref(false)
  const authOpen = ref(false)
  const authMode = ref<'login' | 'register'>('login')
  const authError = ref('')
  const message = ref('正在连接社区…')
  const authDraft = reactive({ handle: '', displayName: '', password: '' })
  const stories = ref<StoryMeta[]>([])
  const activeStory = ref<StoryMeta | null>(null)
  const current = ref<StoryNode | null>(null)
  const children = ref<StoryNode[]>([])
  const lineage = ref<StoryLineage | null>(null)
  const ranking = ref<RankingMode>('hot')
  const composerOpen = ref(false)
  const composerError = ref('')
  const composerContext = ref<{ storyId: string; node: StoryNode } | null>(null)
  const draft = reactive({ title: '', choiceLabel: '', body: '', ending: false })
  const pendingAction = ref<PendingAction | null>(null)
  const sessionId = newKey()
  let generation = 0
  let publishAttempt: { signature: string; key: string } | null = null

  const errorText = (error: unknown) => error instanceof Error ? error.message : '操作失败，请稍后重试。'

  function clearViewer() {
    if (current.value) current.value = { ...current.value, viewerHasLiked: false }
    children.value = children.value.map(node => ({ ...node, viewerHasLiked: false }))
  }

  function requestLogin(action: PendingAction | null = null) {
    pendingAction.value = action
    authMode.value = 'login'
    authError.value = ''
    authOpen.value = true
  }

  function cancelLogin() {
    if (authBusy.value) return
    pendingAction.value = null
    authOpen.value = false
    authError.value = ''
    authDraft.password = ''
  }

  function failed(error: unknown, action?: PendingAction) {
    message.value = errorText(error)
    if (error instanceof ApiError && error.status === 401) {
      user.value = null
      clearViewer()
      requestLogin(action ?? null)
      message.value = '登录已失效，请重新登录；阅读位置和草稿已保留。'
    }
  }

  async function read(storyId: string, nodeId: string) {
    const [node, choices, origin] = await Promise.all([
      source.getNode(storyId, nodeId), source.listChoices(storyId, nodeId, ranking.value), source.getLineage(storyId, nodeId),
    ])
    return { node, choices, origin }
  }

  function apply(data: Awaited<ReturnType<typeof read>>) {
    current.value = data.node
    children.value = data.choices
    lineage.value = data.origin
  }

  async function recordVisit(node: StoryNode, storyId: string) {
    try {
      await source.events({ storyId, nodeId: node.id, eventType: 'play', sessionId })
      if (node.ending) await source.events({ storyId, nodeId: node.id, eventType: 'complete', sessionId })
    } catch { /* Reading remains available when telemetry cannot be delivered. */ }
  }

  async function refreshCurrent() {
    if (!activeStory.value || !reader.currentId.value) return
    const token = ++generation
    navigating.value = true
    try {
      const data = await read(activeStory.value.id, reader.currentId.value)
      if (token === generation) apply(data)
    } finally { if (token === generation) navigating.value = false }
  }

  async function openStory(story: StoryMeta, nodeId = story.rootId) {
    if (!nodeId) { message.value = '这个故事尚未发布开篇。'; return }
    const token = ++generation
    navigating.value = true
    try {
      const data = await read(story.id, nodeId)
      if (token !== generation) return
      activeStory.value = story
      reader.openStory(story.id, nodeId)
      apply(data)
      void recordVisit(data.node, story.id)
    } catch (error) { failed(error) }
    finally { if (token === generation) navigating.value = false }
  }

  async function visit(node: StoryNode, backwards = false) {
    if (!activeStory.value) return
    const storyId = activeStory.value.id
    const token = ++generation
    navigating.value = true
    try {
      const data = await read(storyId, node.id)
      if (token !== generation) return
      if (backwards) reader.back()
      else reader.visit(data.node)
      apply(data)
      void recordVisit(data.node, storyId)
    } catch (error) { failed(error) }
    finally { if (token === generation) navigating.value = false }
  }

  async function back() {
    const id = reader.path.value[reader.path.value.length - 2]
    if (id && current.value) await visit({ ...current.value, id }, true)
  }

  function closeStory() {
    generation++
    activeStory.value = null
    current.value = null
    children.value = []
    lineage.value = null
    navigating.value = false
    reader.clear()
  }

  async function changeRanking(mode: RankingMode) {
    if (navigating.value) return
    ranking.value = mode
    if (!activeStory.value || !current.value) return
    const token = ++generation
    try {
      const choices = await source.listChoices(activeStory.value.id, current.value.id, mode)
      if (token === generation) children.value = choices
    } catch (error) { failed(error) }
  }

  async function performLike(action: Extract<PendingAction, { type: 'like' }>) {
    if (!user.value) { requestLogin(action); return }
    if (liking.value) return
    liking.value = true
    try {
      const updated = await source.like(action.storyId, action.nodeId, action.enabled)
      if (current.value?.id === updated.id) current.value = updated
      children.value = children.value.map(node => node.id === updated.id ? updated : node)
    } catch (error) { failed(error, action) }
    finally { liking.value = false }
  }

  async function toggleLike(node: StoryNode) {
    if (!activeStory.value || navigating.value) return
    await performLike({ type: 'like', storyId: activeStory.value.id, nodeId: node.id, enabled: !node.viewerHasLiked })
  }

  function openComposer(context = activeStory.value && current.value ? { storyId: activeStory.value.id, node: current.value } : null) {
    if (!context || navigating.value) return
    if (!user.value) { requestLogin({ type: 'compose', ...context }); return }
    if (composerContext.value?.node.id !== context.node.id) {
      Object.assign(draft, { title: '', choiceLabel: '', body: '', ending: false })
      publishAttempt = null
    }
    composerContext.value = context
    composerError.value = ''
    composerOpen.value = true
    void Promise.resolve(source.events({ storyId: context.storyId, nodeId: context.node.id, eventType: 'branch_open', sessionId })).catch(() => undefined)
  }

  async function publishBranch() {
    if (!composerContext.value || publishing.value) return
    if (!draft.title.trim() || !draft.choiceLabel.trim() || !draft.body.trim()) {
      composerError.value = '路线名、选择文案和正文都需要填写。'
      return
    }
    if (!user.value) { requestLogin({ type: 'publish' }); return }
    const input: PublishRoute = { ...draft, storyId: composerContext.value.storyId, parentId: composerContext.value.node.id }
    const signature = JSON.stringify(input)
    if (publishAttempt?.signature !== signature) publishAttempt = { signature, key: newKey() }
    publishing.value = true
    composerError.value = ''
    let created: StoryNode
    try {
      created = await source.publish(input, publishAttempt.key)
    } catch (error) {
      composerError.value = errorText(error)
      failed(error, { type: 'publish' })
      return
    } finally { publishing.value = false }
    // A refresh failure after a confirmed publication must not send another publication.
    composerOpen.value = false
    composerContext.value = null
    publishAttempt = null
    Object.assign(draft, { title: '', choiceLabel: '', body: '', ending: false })
    message.value = `已发布共享路线：${created.title}`
    await visit(created)
  }

  async function submitAuth() {
    if (authBusy.value) return
    authBusy.value = true
    authError.value = ''
    authDraft.handle = authDraft.handle.trim().replace(/^@/, '')
    try {
      user.value = authMode.value === 'register' ? await auth.register(authDraft) : await auth.login(authDraft)
    } catch (error) {
      authError.value = errorText(error)
      return
    } finally { authBusy.value = false }
    authOpen.value = false
    authDraft.password = ''
    message.value = `已登录：@${user.value.handle}`
    const action = pendingAction.value
    pendingAction.value = null
    try { await refreshCurrent() }
    catch (error) {
      failed(error, action ?? undefined)
      if (error instanceof ApiError && error.status === 401) return
    }
    if (action?.type === 'like') await performLike(action)
    if (action?.type === 'compose') openComposer(action)
    if (action?.type === 'publish') await publishBranch()
  }

  async function logout() {
    try {
      await auth.logout()
      user.value = null
      pendingAction.value = null
      clearViewer()
      message.value = '已退出登录。'
      try { await refreshCurrent() } catch { closeStory() }
    } catch (error) { failed(error) }
  }

  async function bootstrap(search = '') {
    busy.value = true
    try {
      online.value = await health()
      if (!online.value) { message.value = '社区服务未启动，请先启动后端，再刷新页面。'; return }
      try { user.value = await auth.me() }
      catch (error) { if (!(error instanceof ApiError && error.status === 401)) throw error }
      stories.value = await source.listStories()
      message.value = user.value ? `已登录：@${user.value.handle}` : '正在以访客身份浏览共享社区'
      const params = new URLSearchParams(search)
      const storyId = params.get('story')
      if (storyId) {
        const story = await source.getStory(storyId)
        await openStory(story, params.get('node') || story.rootId)
      }
    } catch (error) { failed(error) }
    finally { busy.value = false }
  }

  return {
    user, online, busy, navigating, publishing, liking, authBusy, authOpen, authMode, authError, authDraft,
    message, stories, activeStory, current, children, lineage, ranking, composerOpen, composerError, composerContext,
    draft, pendingAction, currentId: reader.currentId, path: reader.path,
    bootstrap, openStory, closeStory, visit, back, changeRanking, toggleLike, openComposer, publishBranch,
    requestLogin, cancelLogin, submitAuth, logout,
  }
}
