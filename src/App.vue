<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { seedStories } from './data/catalog'
import { branchDepth, branchLineage, directForkCount, nodeSignals, nodeStoryId, rankNodes, storyNodes } from './platform'
import { clearState, createNode, loadState, saveState } from './storage'
import { createProject, parseProject, validateStory } from './storyTools'
import type {
  RankingMode,
  SavedState,
  StoryBundle,
  StoryNode,
  ValidationIssue,
} from './types'

type Screen = 'home' | 'reader' | 'tree' | 'studio'
type GraphItem = { node: StoryNode; depth: number; x: number; y: number }

const saved = reactive<SavedState>(loadState())

function bundleFor(storyId: string): StoryBundle {
  return seedStories.find((item) => item.meta.id === storyId) ?? seedStories[0]
}

function nodesFor(storyId: string): StoryNode[] {
  return storyNodes(bundleFor(storyId), saved.customNodes)
}

function safeProgress(storyId: string) {
  const bundle = bundleFor(storyId)
  const ids = new Set(nodesFor(storyId).map((node) => node.id))
  const progress = saved.progressByStory[storyId]
  if (!progress) return { currentNodeId: bundle.meta.rootId, path: [bundle.meta.rootId] }
  const path = progress.path.filter((id) => ids.has(id))
  if (!path.length) return { currentNodeId: bundle.meta.rootId, path: [bundle.meta.rootId] }
  return { currentNodeId: path[path.length - 1], path }
}

const initialStoryId = seedStories.some((item) => item.meta.id === saved.activeStoryId)
  ? saved.activeStoryId
  : seedStories[0].meta.id
const initialProgress = safeProgress(initialStoryId)

const screen = ref<Screen>('home')
const activeStoryId = ref(initialStoryId)
const currentId = ref(initialProgress.currentNodeId)
const path = ref<string[]>(initialProgress.path)
const composerOpen = ref(false)
const editingId = ref<string | null>(null)
const toast = ref('')
const importInput = ref<HTMLInputElement | null>(null)
const draft = reactive({ title: '', choiceLabel: '', body: '', ending: false })
const profileDraft = reactive({
  displayName: saved.profile.displayName,
  handle: saved.profile.handle,
  bio: saved.profile.bio,
})

const activeBundle = computed(() => bundleFor(activeStoryId.value))
const activeMeta = computed(() => activeBundle.value.meta)
const allNodes = computed(() => storyNodes(activeBundle.value, saved.customNodes))
const nodeMap = computed(() => new Map(allNodes.value.map((node) => [node.id, node])))
const current = computed(() => nodeMap.value.get(currentId.value) ?? activeBundle.value.nodes[0])
const children = computed(() =>
  rankNodes(
    allNodes.value.filter((node) => node.parentId === current.value.id),
    saved.rankingMode,
    saved.likedNodeIds,
    saved.signals,
  ),
)
const pathNodes = computed(() => path.value.map((id) => nodeMap.value.get(id)).filter(Boolean) as StoryNode[])
const currentLineage = computed(() => branchLineage(current.value, nodeMap.value))
const currentForkSource = computed(() => forkSource(current.value))
const validationIssues = computed(() => validateStory(activeMeta.value, allNodes.value))
const issueCount = computed(() => validationIssues.value.filter((issue) => issue.level !== 'info').length)
const customNodes = computed(() =>
  saved.customNodes
    .filter((node) => nodeStoryId(node) === activeStoryId.value)
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt)),
)
const canResume = computed(() => (saved.progressByStory[activeStoryId.value]?.path.length ?? 0) > 1)

const treeRows = computed(() => {
  const rows: Array<{ node: StoryNode; depth: number }> = []
  const visited = new Set<string>()
  const walk = (id: string, depth: number) => {
    if (visited.has(id)) return
    const node = nodeMap.value.get(id)
    if (!node) return
    visited.add(id)
    rows.push({ node, depth })
    rankNodes(
      allNodes.value.filter((item) => item.parentId === id),
      saved.rankingMode,
      saved.likedNodeIds,
      saved.signals,
    ).forEach((child) => walk(child.id, depth + 1))
  }
  walk(activeMeta.value.rootId, 0)
  return rows
})

const graphItems = computed<GraphItem[]>(() =>
  treeRows.value.map((item, index) => ({
    ...item,
    x: 28 + item.depth * 260,
    y: 24 + index * 104,
  })),
)
const graphMap = computed(() => new Map(graphItems.value.map((item) => [item.node.id, item])))
const graphWidth = computed(() => Math.max(760, ...graphItems.value.map((item) => item.x + 238)))
const graphHeight = computed(() => Math.max(360, graphItems.value.length * 104 + 48))
const graphEdges = computed(() =>
  graphItems.value.flatMap((item) => {
    if (!item.node.parentId) return []
    const parent = graphMap.value.get(item.node.parentId)
    return parent ? [{ from: parent, to: item }] : []
  }),
)

function likes(node: StoryNode) {
  return node.likes + (saved.likedNodeIds.includes(node.id) ? 1 : 0)
}

function signals(node: StoryNode) {
  return nodeSignals(node, saved.signals)
}

function kindLabel(node: StoryNode) {
  return node.kind === 'canon' ? '官方路线' : node.kind === 'personal' ? '私人路线' : '社区路线'
}

function authorLabel(node: StoryNode) {
  return node.authorId === saved.profile.id ? saved.profile.displayName : node.author
}

function storyStats(bundle: StoryBundle) {
  const nodes = storyNodes(bundle, saved.customNodes)
  return {
    nodes: nodes.length,
    community: nodes.filter((node) => node.kind === 'community').length,
    endings: nodes.filter((node) => node.ending).length,
    custom: saved.customNodes.filter((node) => nodeStoryId(node) === bundle.meta.id).length,
  }
}

function storyHasProgress(storyId: string) {
  return (saved.progressByStory[storyId]?.path.length ?? 0) > 1
}

function storyCoverClass(storyId: string) {
  return storyId === 'lunar-echo' ? 'lunar-cover' : 'train-cover'
}

function formatNumber(value: number) {
  return new Intl.NumberFormat('zh-CN', { notation: value > 9999 ? 'compact' : 'standard' }).format(value)
}

function persistProgress() {
  saved.activeStoryId = activeStoryId.value
  saved.progressByStory[activeStoryId.value] = {
    storyId: activeStoryId.value,
    currentNodeId: currentId.value,
    path: [...path.value],
    updatedAt: new Date().toISOString(),
  }
  saveState(saved)
}

function resetStoryPosition(storyId: string) {
  const bundle = bundleFor(storyId)
  activeStoryId.value = storyId
  currentId.value = bundle.meta.rootId
  path.value = [bundle.meta.rootId]
}

function openStory(storyId: string, resumePreferred = false) {
  activeStoryId.value = storyId
  saved.activeStoryId = storyId
  if (resumePreferred && saved.progressByStory[storyId]) {
    const progress = safeProgress(storyId)
    currentId.value = progress.currentNodeId
    path.value = progress.path
  } else {
    resetStoryPosition(storyId)
  }
  screen.value = 'reader'
  persistProgress()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function resume() {
  openStory(activeStoryId.value, true)
}

function visit(node: StoryNode) {
  const index = path.value.indexOf(node.id)
  path.value = index >= 0 ? path.value.slice(0, index + 1) : [...path.value, node.id]
  currentId.value = node.id
  const signal = saved.signals[node.id] ?? { plays: 0, completions: 0 }
  signal.plays += 1
  if (node.ending) signal.completions += 1
  saved.signals[node.id] = signal
  screen.value = 'reader'
  persistProgress()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function back() {
  if (path.value.length <= 1) {
    screen.value = 'home'
    return
  }
  path.value = path.value.slice(0, -1)
  currentId.value = path.value[path.value.length - 1]
  persistProgress()
}

function jump(index: number) {
  path.value = path.value.slice(0, index + 1)
  currentId.value = path.value[index]
  persistProgress()
}

function setRanking(mode: RankingMode) {
  saved.rankingMode = mode
  saveState(saved)
}

function openComposer(node?: StoryNode) {
  const editable = node && saved.customNodes.some((item) => item.id === node.id)
  if (node && editable) {
    editingId.value = node.id
    Object.assign(draft, {
      title: node.title,
      choiceLabel: node.choiceLabel,
      body: node.body,
      ending: Boolean(node.ending),
    })
  } else {
    editingId.value = null
    Object.assign(draft, { title: '', choiceLabel: '', body: '', ending: false })
  }
  composerOpen.value = true
}

function publish() {
  if (!draft.title.trim() || !draft.choiceLabel.trim() || !draft.body.trim()) {
    notify('路线名、选择文案和剧情都要填写。')
    return
  }

  if (editingId.value) {
    const node = saved.customNodes.find((item) => item.id === editingId.value)
    if (!node) return
    node.title = draft.title.trim()
    node.choiceLabel = draft.choiceLabel.trim()
    node.body = draft.body.trim()
    node.ending = draft.ending
    node.author = saved.profile.displayName
    node.authorId = saved.profile.id
    saveState(saved)
    composerOpen.value = false
    notify('路线修改已保存。')
    return
  }

  const node = createNode({
    storyId: activeStoryId.value,
    parent: current.value,
    title: draft.title,
    choiceLabel: draft.choiceLabel,
    body: draft.body,
    profile: saved.profile,
  })
  node.ending = draft.ending
  saved.customNodes.push(node)
  saveState(saved)
  composerOpen.value = false
  notify('新路线已发布到本地社区图。')
  visit(node)
}

function toggleLike(node: StoryNode) {
  const index = saved.likedNodeIds.indexOf(node.id)
  index >= 0 ? saved.likedNodeIds.splice(index, 1) : saved.likedNodeIds.push(node.id)
  saveState(saved)
}

function saveProfile() {
  const displayName = profileDraft.displayName.trim()
  const handle = profileDraft.handle.trim().replace(/^@/, '').replace(/[^a-zA-Z0-9_-]/g, '')
  if (!displayName || !handle) {
    notify('昵称和 handle 不能为空。')
    return
  }
  saved.profile.displayName = displayName
  saved.profile.handle = handle
  saved.profile.bio = profileDraft.bio.trim()
  for (const node of saved.customNodes) {
    if (node.authorId === saved.profile.id) node.author = displayName
  }
  saveState(saved)
  notify('创作者身份已保存。')
}

function issueFor(nodeId: string): ValidationIssue | undefined {
  return validationIssues.value.find((issue) => issue.nodeId === nodeId && issue.level !== 'info')
}

function goToIssue(issue: ValidationIssue) {
  if (!issue.nodeId) return
  const node = nodeMap.value.get(issue.nodeId)
  if (node) visit(node)
}

function descendantCustomIds(rootId: string) {
  const ids = new Set<string>([rootId])
  let changed = true
  while (changed) {
    changed = false
    for (const node of customNodes.value) {
      if (node.parentId && ids.has(node.parentId) && !ids.has(node.id)) {
        ids.add(node.id)
        changed = true
      }
    }
  }
  return ids
}

function removeCustomBranch(node: StoryNode) {
  const ids = descendantCustomIds(node.id)
  if (!window.confirm(`删除“${node.title}”及其 ${Math.max(0, ids.size - 1)} 条后续自定义路线？`)) return

  saved.customNodes = saved.customNodes.filter((item) => !ids.has(item.id))
  saved.likedNodeIds = saved.likedNodeIds.filter((id) => !ids.has(id))
  for (const id of ids) delete saved.signals[id]
  if (path.value.some((id) => ids.has(id))) {
    resetStoryPosition(activeStoryId.value)
  }
  persistProgress()
  notify('自定义路线已删除。')
}

function exportStory() {
  const payload = JSON.stringify(createProject(activeMeta.value, allNodes.value), null, 2)
  const blob = new Blob([payload], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${activeMeta.value.id}.branchverse.json`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
  notify('当前故事 JSON 已导出。')
}

function openImport() {
  importInput.value?.click()
}

async function importStory(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return

  try {
    const project = parseProject(await file.text())
    if (project.meta.id !== activeStoryId.value) throw new Error('故事 ID 与当前作品不一致')

    const seedIds = new Set(activeBundle.value.nodes.map((node) => node.id))
    const imported = project.nodes
      .filter((node) => !seedIds.has(node.id))
      .map((node) => ({ ...node, storyId: activeStoryId.value }))
    const allowedIds = new Set([...seedIds, ...imported.map((node) => node.id)])
    const safeImported = imported.filter((node) => node.parentId && allowedIds.has(node.parentId))
    const currentStoryNodes = new Map(customNodes.value.map((node) => [node.id, node]))
    safeImported.forEach((node) => currentStoryNodes.set(node.id, node))
    const otherStories = saved.customNodes.filter((node) => nodeStoryId(node) !== activeStoryId.value)
    saved.customNodes = [...otherStories, ...currentStoryNodes.values()]
    saveState(saved)
    notify(`已导入 ${safeImported.length} 条社区路线。`)
  } catch (error) {
    notify(error instanceof Error ? error.message : '导入失败。')
  }
}

function resetAll() {
  if (!window.confirm('清除所有故事的本地路线、点赞、身份和阅读进度？')) return
  clearState()
  const fresh = loadState()
  Object.assign(saved, fresh)
  Object.assign(profileDraft, {
    displayName: fresh.profile.displayName,
    handle: fresh.profile.handle,
    bio: fresh.profile.bio,
  })
  resetStoryPosition(fresh.activeStoryId)
  screen.value = 'home'
  notify('本地数据已全部重置。')
}

function forkSource(node: StoryNode) {
  if (node.provenance?.branchedFromNodeId) return nodeMap.value.get(node.provenance.branchedFromNodeId)
  return node.parentId ? nodeMap.value.get(node.parentId) : undefined
}

function edgePath(from: GraphItem, to: GraphItem) {
  const x1 = from.x + 214
  const y1 = from.y + 36
  const x2 = to.x
  const y2 = to.y + 36
  const curve = Math.max(44, (x2 - x1) * 0.48)
  return `M ${x1} ${y1} C ${x1 + curve} ${y1}, ${x2 - curve} ${y2}, ${x2} ${y2}`
}

function notify(message: string) {
  toast.value = message
  window.setTimeout(() => {
    if (toast.value === message) toast.value = ''
  }, 2400)
}
</script>

<template>
  <main class="app">
    <header class="topbar">
      <button class="brand" type="button" @click="screen = 'home'">
        <i></i><span>BranchVerse</span>
      </button>
      <nav>
        <button type="button" @click="screen = 'tree'">剧情地图</button>
        <button type="button" @click="screen = 'studio'">创作台</button>
        <button class="identity-link" type="button" @click="screen = 'studio'">@{{ saved.profile.handle }}</button>
      </nav>
    </header>

    <section v-if="screen === 'home'" class="home wrap">
      <div class="hero">
        <span class="eyebrow">COMMUNITY STORY PLATFORM · v0.3</span>
        <h1>同一个世界，<br />不止一种后来。</h1>
        <p>主线负责让所有人拥有共同故事，社区分支负责把“如果这里不一样呢？”真正变成可以继续玩的路线。</p>
        <div class="actions">
          <button class="primary" type="button" @click="openStory(saved.activeStoryId, storyHasProgress(saved.activeStoryId))">
            {{ storyHasProgress(saved.activeStoryId) ? '继续上次故事' : '开始体验' }}
          </button>
          <button class="ghost" type="button" @click="screen = 'studio'">进入创作台</button>
        </div>
      </div>

      <div class="catalog-head">
        <div>
          <small>STORY CATALOG</small>
          <h2>选择一个故事世界</h2>
        </div>
        <span>{{ seedStories.length }} 个可玩 Demo</span>
      </div>

      <div class="catalog-grid">
        <article v-for="bundle in seedStories" :key="bundle.meta.id" class="catalog-card">
          <button class="catalog-cover" :class="storyCoverClass(bundle.meta.id)" type="button" @click="openStory(bundle.meta.id, storyHasProgress(bundle.meta.id))">
            <span>{{ bundle.meta.releaseLabel }}</span>
            <strong>{{ bundle.meta.title }}</strong>
            <em>{{ bundle.meta.subtitle }}</em>
          </button>
          <div class="catalog-copy">
            <div class="catalog-meta">
              <span v-for="tag in bundle.meta.tags" :key="tag">{{ tag }}</span>
            </div>
            <p>{{ bundle.meta.description }}</p>
            <div class="catalog-stats">
              <span><b>{{ storyStats(bundle).nodes }}</b>节点</span>
              <span><b>{{ storyStats(bundle).community }}</b>社区路线</span>
              <span><b>{{ storyStats(bundle).endings }}</b>结局</span>
              <span><b>{{ storyStats(bundle).custom }}</b>我的分支</span>
            </div>
            <div class="catalog-actions">
              <button class="primary" type="button" @click="openStory(bundle.meta.id, false)">从头开始</button>
              <button v-if="storyHasProgress(bundle.meta.id)" class="ghost" type="button" @click="openStory(bundle.meta.id, true)">继续阅读</button>
            </div>
          </div>
        </article>
      </div>

      <div class="principles">
        <article><b>01</b><h3>作品是世界，不是单线文件</h3><p>每个故事拥有自己的节点、路线、进度和社区分支。</p></article>
        <article><b>02</b><h3>每条分支都有来源</h3><p>保留从哪个节点、哪位作者的路线分出来的 provenance。</p></article>
        <article><b>03</b><h3>热门不是只看点赞</h3><p>路线排序综合点赞、试玩、完读和新鲜度，为未来推荐系统留接口。</p></article>
      </div>
    </section>

    <section v-else-if="screen === 'reader'" class="reader">
      <div class="reader-head wrap">
        <button class="round" type="button" @click="back">←</button>
        <div><b>{{ activeMeta.title }}</b><small>{{ path.length - 1 }} 次选择 · 自动保存</small></div>
        <button class="round" type="button" @click="screen = 'tree'">⌘</button>
      </div>

      <div class="scene" :class="{ lunar: activeStoryId === 'lunar-echo' }">
        <div class="rain"></div><div class="city"></div>
        <span>{{ activeStoryId === 'lunar-echo' ? 'LUNAR SIGNAL' : 'CHAPTER' }} {{ String(path.length).padStart(2, '0') }}</span>
      </div>

      <article class="chapter wrap-narrow">
        <div class="meta">
          <span :class="['route', current.kind]">{{ kindLabel(current) }}</span>
          <span>by {{ authorLabel(current) }}</span>
          <span>▶ {{ formatNumber(signals(current).plays) }}</span>
          <button :class="{ liked: saved.likedNodeIds.includes(current.id) }" type="button" @click="toggleLike(current)">♥ {{ formatNumber(likes(current)) }}</button>
        </div>
        <h1>{{ current.title }}</h1>

        <div v-if="current.kind !== 'canon'" class="provenance-card">
          <div>
            <small>BRANCH PROVENANCE</small>
            <b>第 {{ branchDepth(current) }} 代社区分支</b>
          </div>
          <p v-if="currentForkSource">
            从「<button type="button" @click="visit(currentForkSource)">{{ currentForkSource.title }}</button>」分叉
            <span v-if="current.provenance?.branchedFromBranchRootId">· 延续其他社区 branch</span>
          </p>
          <p v-if="currentLineage.length">可追溯 {{ currentLineage.length }} 个上游节点 · 当前节点已有 {{ directForkCount(current, allNodes) }} 条直接再分叉</p>
        </div>

        <div class="body"><p v-for="paragraph in current.body.split('\n\n')" :key="paragraph">{{ paragraph }}</p></div>

        <section v-if="children.length" class="choices">
          <div class="section-title">
            <div><small>YOUR CHOICE</small><h2>接下来呢？</h2></div>
            <span>{{ children.length }} 条路线</span>
          </div>
          <div class="ranking-bar">
            <span>路线排序</span>
            <button :class="{ active: saved.rankingMode === 'hot' }" type="button" @click="setRanking('hot')">热门</button>
            <button :class="{ active: saved.rankingMode === 'new' }" type="button" @click="setRanking('new')">最新</button>
            <button :class="{ active: saved.rankingMode === 'canon' }" type="button" @click="setRanking('canon')">官方优先</button>
          </div>
          <button v-for="node in children" :key="node.id" :class="['choice', node.kind]" type="button" @click="visit(node)">
            <span class="arrow">{{ node.kind === 'canon' ? '→' : '↗' }}</span>
            <span>
              <b>{{ node.choiceLabel }}</b>
              <small>{{ kindLabel(node) }} · {{ authorLabel(node) }} · ♥ {{ formatNumber(likes(node)) }} · ▶ {{ formatNumber(signals(node).plays) }}</small>
            </span>
            <i>›</i>
          </button>
        </section>
        <section v-else class="ending"><small>CURRENT ENDING</small><h2>这条路线暂时走到这里。</h2><p>结局也可以成为新的 branch point。</p></section>

        <button class="create" type="button" @click="openComposer()"><strong>＋</strong><span><b>从这里创造新路线</b><small>以 @{{ saved.profile.handle }} 的身份，从当前节点分叉。</small></span></button>

        <div class="trail"><small>你走过的路线</small><div><template v-for="(node, index) in pathNodes" :key="node.id"><button type="button" @click="jump(index)">{{ node.title }}</button><span v-if="index < pathNodes.length - 1">›</span></template></div></div>
      </article>
    </section>

    <section v-else-if="screen === 'tree'" class="tree wrap">
      <div class="tree-title">
        <span class="eyebrow">STORY GRAPH · {{ activeMeta.title }}</span>
        <h1>剧情地图</h1>
        <p>节点之间是剧情关系；社区节点额外记录“从谁的哪条路线分出来”。这层 provenance 是以后做作者收益、转载链路和热门分支治理的基础。</p>
        <div class="tree-summary">
          <span>{{ allNodes.length }} 节点</span>
          <span>{{ customNodes.length }} 我的分支</span>
          <span>{{ issueCount }} 待检查项</span>
          <button type="button" @click="screen = 'home'">切换故事</button>
        </div>
      </div>
      <div class="graph-shell">
        <div class="graph-scroll">
          <div class="graph-canvas" :style="{ width: `${graphWidth}px`, height: `${graphHeight}px` }">
            <svg class="graph-lines" :width="graphWidth" :height="graphHeight">
              <path v-for="edge in graphEdges" :key="`${edge.from.node.id}-${edge.to.node.id}`" :d="edgePath(edge.from, edge.to)" />
            </svg>
            <button
              v-for="item in graphItems"
              :key="item.node.id"
              :class="['graph-node', item.node.kind, { active: item.node.id === currentId, warned: issueFor(item.node.id) }]"
              :style="{ left: `${item.x}px`, top: `${item.y}px` }"
              type="button"
              @click="visit(item.node)"
            >
              <span class="node-route">{{ kindLabel(item.node) }} · D{{ branchDepth(item.node) }}</span>
              <b>{{ item.node.title }}</b>
              <small>{{ authorLabel(item.node) }} · ♥ {{ formatNumber(likes(item.node)) }}</small>
              <em v-if="issueFor(item.node.id)">!</em>
            </button>
          </div>
        </div>
      </div>
    </section>

    <section v-else class="studio wrap">
      <div class="studio-title">
        <div>
          <span class="eyebrow">CREATOR WORKBENCH · {{ activeMeta.title }}</span>
          <h1>创作台</h1>
          <p>现在开始把“个人随手改写”变成“有身份、有来源、可携带”的社区创作对象。</p>
        </div>
        <div class="studio-actions">
          <button class="ghost" type="button" @click="screen = 'tree'">剧情地图</button>
          <button class="ghost" type="button" @click="exportStory">导出 JSON</button>
          <button class="ghost" type="button" @click="openImport">导入 JSON</button>
          <input ref="importInput" class="hidden-input" type="file" accept=".json,application/json" @change="importStory" />
        </div>
      </div>

      <div class="studio-grid platform-studio-grid">
        <section class="panel profile-panel">
          <div class="panel-head"><div><small>CREATOR IDENTITY</small><h2>本地创作者身份</h2></div><span>@{{ saved.profile.handle }}</span></div>
          <p class="panel-copy">以后接账号系统时，branch 的 authorId 和 provenance 可以直接映射到服务端用户。</p>
          <label><span>昵称</span><input v-model="profileDraft.displayName" maxlength="28" /></label>
          <label><span>Handle</span><div class="handle-input"><i>@</i><input v-model="profileDraft.handle" maxlength="24" /></div></label>
          <label><span>简介</span><textarea v-model="profileDraft.bio" rows="3" maxlength="120"></textarea></label>
          <button class="primary" type="button" @click="saveProfile">保存身份</button>
          <div class="creator-stats">
            <span><b>{{ saved.customNodes.filter((node) => node.authorId === saved.profile.id).length }}</b>已发布分支</span>
            <span><b>{{ saved.likedNodeIds.length }}</b>本地点赞</span>
            <span><b>{{ Object.values(saved.signals).reduce((sum, item) => sum + item.plays, 0) }}</b>本地试玩</span>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head"><div><small>STORY HEALTH</small><h2>结构检查</h2></div><span :class="{ clean: issueCount === 0 }">{{ issueCount ? `${issueCount} 项` : '通过' }}</span></div>
          <p class="panel-copy">检查断链、孤立节点、未标记结局、跨故事节点和 provenance 不一致。</p>
          <div v-if="validationIssues.length" class="issue-list">
            <button v-for="issue in validationIssues.slice(0, 8)" :key="`${issue.code}-${issue.nodeId ?? 'story'}`" :class="['issue', issue.level]" type="button" @click="goToIssue(issue)">
              <i></i><span><b>{{ issue.message }}</b><small>{{ issue.code }}</small></span><em>›</em>
            </button>
          </div>
          <div v-else class="empty-state"><b>没有发现结构问题</b><span>当前 story graph 可从根节点完整到达。</span></div>
        </section>
      </div>

      <section class="panel routes-panel">
        <div class="panel-head">
          <div><small>MY BRANCHES</small><h2>{{ activeMeta.title }} · 我的社区路线</h2></div>
          <span>{{ customNodes.length }} 条</span>
        </div>
        <p class="panel-copy">每条新路线保留 parent、authorId、branchRootId 和上游 branch 来源。未来可以据此展示“谁 fork 了谁”。</p>
        <div v-if="customNodes.length" class="route-table">
          <div v-for="node in customNodes" :key="node.id" class="route-row provenance-row">
            <div class="route-main">
              <span class="branch-depth">D{{ branchDepth(node) }}</span>
              <div>
                <b>{{ node.title }}</b>
                <small>
                  从 {{ forkSource(node)?.title ?? '未知节点' }} 分叉 · @{{ node.authorId === saved.profile.id ? saved.profile.handle : node.authorId ?? 'legacy' }}
                  · {{ directForkCount(node, allNodes) }} 个直接后继
                </small>
              </div>
            </div>
            <div class="route-buttons">
              <button type="button" @click="visit(node)">试玩</button>
              <button type="button" @click="openComposer(node)">编辑</button>
              <button class="danger" type="button" @click="removeCustomBranch(node)">删除</button>
            </div>
          </div>
        </div>
        <div v-else class="empty-state"><b>这个故事还没有你的分支</b><span>先玩到一个你想改变的节点，再点“从这里创造新路线”。</span><button type="button" @click="openStory(activeStoryId, true)">去玩故事</button></div>
      </section>

      <section class="panel platform-note">
        <div class="panel-head"><div><small>PLATFORM LAYER</small><h2>v0.3 已经补上的平台语义</h2></div><span>Local-first</span></div>
        <div class="platform-points">
          <article><b>Multi-story</b><p>多个 story bundle 独立保存节点与阅读进度。</p></article>
          <article><b>Identity</b><p>社区节点不再只存作者字符串，而是带稳定 authorId。</p></article>
          <article><b>Provenance</b><p>新 branch 记录来源节点、来源 branch root 与分支深度。</p></article>
          <article><b>Ranking</b><p>热门排序综合点赞、试玩、完读率和时间新鲜度。</p></article>
        </div>
        <button class="reset-link" type="button" @click="resetAll">清空全部本地数据</button>
      </section>
    </section>

    <div v-if="composerOpen" class="overlay" @click.self="composerOpen = false">
      <form class="composer" @submit.prevent="publish">
        <div class="modal-head"><div><small>{{ editingId ? 'EDIT BRANCH' : 'CREATE BRANCH' }}</small><h2>{{ editingId ? '编辑社区路线' : `从“${current.title}”开始分叉` }}</h2></div><button type="button" @click="composerOpen = false">×</button></div>
        <div v-if="!editingId" class="composer-provenance">
          <span>作者 @{{ saved.profile.handle }}</span>
          <span>来源 {{ current.title }}</span>
          <span>预计深度 D{{ branchDepth(current) + 1 }}</span>
        </div>
        <label><span>路线名</span><input v-model="draft.title" maxlength="32" placeholder="例如：她没有上车" /></label>
        <label><span>玩家看到的选择</span><input v-model="draft.choiceLabel" maxlength="48" placeholder="例如：冲过去叫住她" /></label>
        <label><span>接下来发生什么？</span><textarea v-model="draft.body" maxlength="1200" rows="8" placeholder="写下这条路线的第一段剧情……"></textarea><small>{{ draft.body.length }} / 1200</small></label>
        <label class="check"><input v-model="draft.ending" type="checkbox" /><span>这是一个结局节点</span></label>
        <p class="note">当前仍是 local-first MVP。身份、互动量和 provenance 都已进入数据模型，下一步可直接换成后端持久化。</p>
        <button class="primary full" type="submit">{{ editingId ? '保存修改' : '发布路线并进入' }}</button>
      </form>
    </div>

    <transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></transition>
  </main>
</template>
