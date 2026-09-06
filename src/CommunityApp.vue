<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  checkCommunityApi,
  createRemoteBranch,
  getCommunityUser,
  getRemoteLineage,
  listRemoteNodes,
  listRemoteStories,
  loginCommunityUser,
  logoutCommunityUser,
  recordRemoteEvent,
  registerCommunityUser,
  setRemoteLike,
  type CommunityUser,
  type RemoteNode,
  type RemoteRanking,
  type RemoteStory,
} from './communityApi'

const user = ref<CommunityUser | null>(null)
const authOpen = ref(false)
const authMode = ref<'login' | 'register'>('login')
const pendingAction = ref<'like' | 'publish' | null>(null)
const authDraft = reactive({ handle: '', displayName: '', password: '' })
const online = ref(false)
const busy = ref(true)
const message = ref('正在连接社区 API…')
const stories = ref<RemoteStory[]>([])
const activeStory = ref<RemoteStory | null>(null)
const nodes = ref<RemoteNode[]>([])
const currentId = ref<string | null>(null)
const path = ref<string[]>([])
const ranking = ref<RemoteRanking>('hot')
const composerOpen = ref(false)
const lineage = ref<{ ancestors: RemoteNode[]; branch_root: RemoteNode | null } | null>(null)
const draft = reactive({ title: '', choiceLabel: '', body: '', ending: false })

const nodeMap = computed(() => new Map(nodes.value.map((node) => [node.id, node])))
const current = computed(() => (currentId.value ? nodeMap.value.get(currentId.value) ?? null : null))
const children = computed(() => {
  if (!current.value) return []
  const candidates = nodes.value.filter((node) => node.parent_id === current.value?.id)
  if (ranking.value === 'newest') return candidates.sort((a, b) => b.created_at.localeCompare(a.created_at))
  if (ranking.value === 'canon') return candidates.sort((a, b) => Number(a.kind !== 'canon') - Number(b.kind !== 'canon') || b.hot_score - a.hot_score)
  return candidates.sort((a, b) => b.hot_score - a.hot_score)
})

async function bootstrap() {
  busy.value = true
  online.value = await checkCommunityApi()
  if (!online.value) {
    message.value = '社区 API 未启动。先运行 server，再刷新这个页面。'
    busy.value = false
    return
  }
  user.value = await getCommunityUser().catch(() => null)
  stories.value = await listRemoteStories()
  message.value = user.value ? `已登录：@${user.value.handle}` : '正在以访客身份浏览共享社区'
  busy.value = false
}

async function openStory(story: RemoteStory) {
  activeStory.value = story
  await refreshNodes()
  currentId.value = story.root_node_id
  path.value = story.root_node_id ? [story.root_node_id] : []
  lineage.value = null
  if (current.value) await recordVisit(current.value)
}

async function refreshNodes() {
  if (!activeStory.value) return
  nodes.value = await listRemoteNodes(activeStory.value.id, ranking.value)
}

async function recordVisit(node: RemoteNode) {
  await recordRemoteEvent({
    storyId: node.story_id,
    nodeId: node.id,
    eventType: 'play',
    sessionId: 'community-browser',
  }).catch(() => undefined)
  if (node.ending) {
    await recordRemoteEvent({
      storyId: node.story_id,
      nodeId: node.id,
      eventType: 'complete',
      sessionId: 'community-browser',
    }).catch(() => undefined)
  }
}

async function visit(node: RemoteNode) {
  const existing = path.value.indexOf(node.id)
  path.value = existing >= 0 ? path.value.slice(0, existing + 1) : [...path.value, node.id]
  currentId.value = node.id
  await recordVisit(node)
  lineage.value = node.kind === 'canon'
    ? null
    : await getRemoteLineage(node.id)
        .then((result) => ({ ancestors: result.ancestors, branch_root: result.branch_root }))
        .catch(() => null)
  await refreshNodes()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function toggleLike(node: RemoteNode) {
  if (!user.value) return requireLogin('like')
  const enabled = !node.viewer_has_liked
  const updated = await setRemoteLike(node.id, enabled)
  nodes.value = nodes.value.map((item) => (item.id === updated.id ? updated : item))
}

function openComposer() {
  if (!user.value) return requireLogin('publish')
  Object.assign(draft, { title: '', choiceLabel: '', body: '', ending: false })
  composerOpen.value = true
  if (current.value && activeStory.value) {
    recordRemoteEvent({
      storyId: activeStory.value.id,
      nodeId: current.value.id,
      eventType: 'branch_open',
    }).catch(() => undefined)
  }
}

async function publishBranch() {
  if (!activeStory.value || !current.value) return
  if (!draft.title.trim() || !draft.choiceLabel.trim() || !draft.body.trim()) {
    message.value = '路线名、选择文案和正文都需要填写。'
    return
  }
  try {
    const created = await createRemoteBranch({
      storyId: activeStory.value.id,
      parentId: current.value.id,
      title: draft.title,
      choiceLabel: draft.choiceLabel,
      body: draft.body,
      ending: draft.ending,
    })
    await recordRemoteEvent({
      storyId: activeStory.value.id,
      nodeId: created.id,
      eventType: 'branch_publish',
    }).catch(() => undefined)
    composerOpen.value = false
    await refreshNodes()
    message.value = `已发布共享分支：${created.title}`
    await visit(created)
  } catch (error) {
    message.value = error instanceof Error ? error.message : '发布失败，请稍后重试。'
  }
}

function requireLogin(action: 'like' | 'publish') {
  pendingAction.value = action
  authMode.value = 'login'
  authOpen.value = true
  message.value = '请先登录社区账号。'
}

async function submitAuth() {
  authDraft.handle = authDraft.handle.trim().replace(/^@/, '')
  try {
    user.value = authMode.value === 'register'
      ? await registerCommunityUser(authDraft)
      : await loginCommunityUser(authDraft)
    authOpen.value = false
    message.value = `已登录：@${user.value.handle}`
    const action = pendingAction.value
    pendingAction.value = null
    await refreshNodes()
    if (action === 'publish') openComposer()
    if (action === 'like' && current.value) await toggleLike(current.value)
  } catch (error) {
    message.value = error instanceof Error ? error.message : '登录失败，请稍后重试。'
  }
}

async function logout() {
  await logoutCommunityUser()
  user.value = null
  message.value = '已退出登录。'
  await refreshNodes()
}

async function changeRanking(mode: RemoteRanking) {
  ranking.value = mode
  await refreshNodes()
}

onMounted(() => {
  bootstrap().catch((error: unknown) => {
    online.value = false
    message.value = error instanceof Error ? error.message : '社区 API 连接失败'
    busy.value = false
  })
})
</script>

<template>
  <main class="community-page">
    <header class="community-nav">
      <a href="/">← 本地 Demo</a>
      <strong>BranchVerse Community v0.5</strong>
      <span :class="['api-status', { online }]">{{ online ? '● API Online' : '○ API Offline' }}</span>
    </header>

    <section class="community-shell">
      <div class="community-hero">
        <span>SERVER-BACKED COMMUNITY PREVIEW</span>
        <h1>现在，两台电脑可以<br />真的 fork 同一棵故事树。</h1>
        <p>用户、分支来源、点赞、试玩与完读都写进 SQLite。关掉浏览器再打开，社区数据仍然存在。</p>
        <div class="community-message">{{ message }}</div>
      </div>

      <section v-if="busy" class="community-panel">正在加载…</section>

      <template v-else-if="online">
        <section class="community-panel identity-panel">
          <div><small>COMMUNITY ACCOUNT</small><h2>{{ user ? `@${user.handle}` : '访客浏览' }}</h2></div>
          <p v-if="user">{{ user.display_name }} · 已登录</p>
          <p v-else>登录后即可发布路线和点赞。</p>
          <button v-if="user" type="button" @click="logout">退出登录</button>
          <button v-else type="button" @click="authOpen = true; authMode = 'login'">登录或注册</button>
        </section>

        <section v-if="!activeStory" class="story-browser">
          <article v-for="story in stories" :key="story.id" class="remote-story-card">
            <span>{{ story.tags.join(' · ') }}</span>
            <h2>{{ story.title }}</h2>
            <p>{{ story.description }}</p>
            <div><b>{{ story.node_count }}</b> 节点 · <b>{{ story.community_count }}</b> 社区路线 · <b>{{ story.plays }}</b> 次试玩</div>
            <button type="button" @click="openStory(story)">进入共享故事 →</button>
          </article>
        </section>

        <section v-else-if="current" class="remote-reader">
          <div class="reader-toolbar">
            <button type="button" @click="activeStory = null; currentId = null; path = []">← 作品库</button>
            <span>{{ activeStory.title }}</span>
            <span>{{ path.length - 1 }} 次选择</span>
          </div>

          <article class="remote-chapter">
            <div class="remote-meta">
              <span>{{ current.kind === 'canon' ? '官方路线' : `社区 D${current.branch_depth}` }}</span>
              <span>@{{ current.author_id }}</span>
              <span>▶ {{ current.plays }}</span>
              <button type="button" :class="{ liked: current.viewer_has_liked }" @click="toggleLike(current)">♥ {{ current.likes }}</button>
            </div>
            <h1>{{ current.title }}</h1>
            <div v-if="current.kind !== 'canon'" class="remote-lineage">
              <b>Provenance</b>
              <span>branched from {{ current.branched_from_node_id }}</span>
              <span>branch root {{ current.branch_root_node_id }}</span>
              <span v-if="lineage">{{ lineage.ancestors.length }} 个可追溯上游节点</span>
            </div>
            <p v-for="paragraph in current.body.split('\n\n')" :key="paragraph">{{ paragraph }}</p>
          </article>

          <section class="remote-choices">
            <div class="remote-choice-head">
              <h2>{{ children.length ? '接下来呢？' : '这条路线暂时结束' }}</h2>
              <div>
                <button :class="{ active: ranking === 'hot' }" type="button" @click="changeRanking('hot')">热门</button>
                <button :class="{ active: ranking === 'newest' }" type="button" @click="changeRanking('newest')">最新</button>
                <button :class="{ active: ranking === 'canon' }" type="button" @click="changeRanking('canon')">官方优先</button>
              </div>
            </div>
            <button v-for="node in children" :key="node.id" class="remote-choice" type="button" @click="visit(node)">
              <span>{{ node.kind === 'canon' ? '→' : '↗' }}</span>
              <div><b>{{ node.choice_label }}</b><small>{{ node.title }} · @{{ node.author_id }} · ♥ {{ node.likes }} · ▶ {{ node.plays }}</small></div>
              <em>›</em>
            </button>
            <button class="remote-create" type="button" @click="openComposer">＋ 从这里发布共享路线</button>
          </section>
        </section>
      </template>
    </section>

    <div v-if="composerOpen" class="community-overlay" @click.self="composerOpen = false">
      <form class="community-composer" @submit.prevent="publishBranch">
        <button class="close" type="button" @click="composerOpen = false">×</button>
        <small>CREATE SERVER BRANCH</small>
        <h2>从「{{ current?.title }}」分叉</h2>
        <p>来源关系由服务端计算，客户端无法伪造 branch root 或 depth。</p>
        <label>路线名<input v-model="draft.title" maxlength="120" /></label>
        <label>玩家看到的选择<input v-model="draft.choiceLabel" maxlength="160" /></label>
        <label>正文<textarea v-model="draft.body" rows="8" maxlength="12000"></textarea></label>
        <label class="ending-check"><input v-model="draft.ending" type="checkbox" />这是一个结局</label>
        <button class="publish" type="submit">发布到共享数据库</button>
      </form>
    </div>

    <div v-if="authOpen" class="community-overlay" @click.self="authOpen = false">
      <form class="community-composer auth-form" @submit.prevent="submitAuth">
        <button class="close" type="button" @click="authOpen = false">×</button>
        <small>COMMUNITY ACCOUNT</small>
        <h2>{{ authMode === 'login' ? '登录社区' : '创建社区账号' }}</h2>
        <p>账号密码只用于确认你的作者身份。</p>
        <label>Handle<input v-model="authDraft.handle" minlength="2" maxlength="32" required /></label>
        <label v-if="authMode === 'register'">显示名称<input v-model="authDraft.displayName" maxlength="64" required /></label>
        <label>密码<input v-model="authDraft.password" type="password" minlength="8" maxlength="128" required /></label>
        <button class="publish" type="submit">{{ authMode === 'login' ? '登录' : '注册并登录' }}</button>
        <button class="auth-switch" type="button" @click="authMode = authMode === 'login' ? 'register' : 'login'">
          {{ authMode === 'login' ? '没有账号？创建一个' : '已有账号？去登录' }}
        </button>
      </form>
    </div>
  </main>
</template>
