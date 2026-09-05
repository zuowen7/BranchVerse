<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { demoStory, seedNodes } from './data/demoStory'
import { clearState, createNode, loadState, saveState } from './storage'
import { createProject, parseProject, validateStory } from './storyTools'
import type { SavedState, StoryNode, ValidationIssue } from './types'

type Screen = 'home' | 'reader' | 'tree' | 'studio'
type GraphItem = { node: StoryNode; depth: number; x: number; y: number }

const initialSaved = loadState()
const initialNodeIds = new Set([...seedNodes, ...initialSaved.customNodes].map((node) => node.id))
const initialPath = initialSaved.progress?.path.filter((id) => initialNodeIds.has(id)) ?? []
const startingPath = initialPath.length ? initialPath : [demoStory.rootId]

const saved = reactive<SavedState>(initialSaved)
const screen = ref<Screen>('home')
const currentId = ref(startingPath[startingPath.length - 1])
const path = ref<string[]>(startingPath)
const composerOpen = ref(false)
const editingId = ref<string | null>(null)
const toast = ref('')
const importInput = ref<HTMLInputElement | null>(null)
const draft = reactive({ title: '', choiceLabel: '', body: '', author: '你', ending: false })

const allNodes = computed(() => [...seedNodes, ...saved.customNodes])
const nodeMap = computed(() => new Map(allNodes.value.map((node) => [node.id, node])))
const current = computed(() => nodeMap.value.get(currentId.value) ?? seedNodes[0])
const children = computed(() =>
  allNodes.value
    .filter((node) => node.parentId === current.value.id)
    .sort((a, b) => (a.kind === 'canon' ? -1 : b.kind === 'canon' ? 1 : likes(b) - likes(a))),
)
const pathNodes = computed(() => path.value.map((id) => nodeMap.value.get(id)).filter(Boolean) as StoryNode[])
const communityCount = computed(() => allNodes.value.filter((node) => node.kind === 'community').length)
const endingCount = computed(() => allNodes.value.filter((node) => node.ending).length)
const validationIssues = computed(() => validateStory(demoStory, allNodes.value))
const issueCount = computed(() => validationIssues.value.filter((issue) => issue.level !== 'info').length)
const customNodes = computed(() => [...saved.customNodes].sort((a, b) => b.createdAt.localeCompare(a.createdAt)))
const canResume = computed(() => Boolean(saved.progress && saved.progress.path.length > 1))

const treeRows = computed(() => {
  const rows: Array<{ node: StoryNode; depth: number }> = []
  const walk = (id: string, depth: number) => {
    const node = nodeMap.value.get(id)
    if (!node) return
    rows.push({ node, depth })
    allNodes.value
      .filter((item) => item.parentId === id)
      .sort((a, b) => (a.kind === 'canon' ? -1 : b.kind === 'canon' ? 1 : likes(b) - likes(a)))
      .forEach((child) => walk(child.id, depth + 1))
  }
  walk(demoStory.rootId, 0)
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

function kindLabel(node: StoryNode) {
  return node.kind === 'canon' ? '官方路线' : node.kind === 'personal' ? '私人路线' : '社区路线'
}

function issueFor(nodeId: string): ValidationIssue | undefined {
  return validationIssues.value.find((issue) => issue.nodeId === nodeId && issue.level !== 'info')
}

function persistProgress() {
  saved.progress = {
    currentNodeId: currentId.value,
    path: [...path.value],
    updatedAt: new Date().toISOString(),
  }
  saveState(saved)
}

function start() {
  currentId.value = demoStory.rootId
  path.value = [demoStory.rootId]
  screen.value = 'reader'
  persistProgress()
}

function resume() {
  const progress = saved.progress
  if (!progress) return start()
  const safePath = progress.path.filter((id) => nodeMap.value.has(id))
  if (!safePath.length) return start()
  path.value = safePath
  currentId.value = safePath[safePath.length - 1]
  screen.value = 'reader'
  persistProgress()
}

function visit(node: StoryNode) {
  const index = path.value.indexOf(node.id)
  path.value = index >= 0 ? path.value.slice(0, index + 1) : [...path.value, node.id]
  currentId.value = node.id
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

function openComposer(node?: StoryNode) {
  if (node && node.kind !== 'canon' && saved.customNodes.some((item) => item.id === node.id)) {
    editingId.value = node.id
    Object.assign(draft, {
      title: node.title,
      choiceLabel: node.choiceLabel,
      body: node.body,
      author: node.author,
      ending: Boolean(node.ending),
    })
  } else {
    editingId.value = null
    Object.assign(draft, { title: '', choiceLabel: '', body: '', author: '你', ending: false })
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
    node.author = draft.author.trim() || '匿名创作者'
    node.ending = draft.ending
    saveState(saved)
    composerOpen.value = false
    notify('路线修改已保存。')
    return
  }

  const node = createNode({
    parentId: current.value.id,
    title: draft.title,
    choiceLabel: draft.choiceLabel,
    body: draft.body,
    author: draft.author,
  })
  node.ending = draft.ending
  saved.customNodes.push(node)
  saveState(saved)
  composerOpen.value = false
  notify('新路线已接入剧情树。')
  visit(node)
}

function toggleLike(node: StoryNode) {
  const index = saved.likedNodeIds.indexOf(node.id)
  index >= 0 ? saved.likedNodeIds.splice(index, 1) : saved.likedNodeIds.push(node.id)
  saveState(saved)
}

function descendantCustomIds(rootId: string) {
  const ids = new Set<string>([rootId])
  let changed = true
  while (changed) {
    changed = false
    for (const node of saved.customNodes) {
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
  if (path.value.some((id) => ids.has(id))) {
    currentId.value = demoStory.rootId
    path.value = [demoStory.rootId]
  }
  persistProgress()
  notify('自定义路线已删除。')
}

function exportStory() {
  const payload = JSON.stringify(createProject(demoStory, allNodes.value), null, 2)
  const blob = new Blob([payload], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${demoStory.id}.branchverse.json`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
  notify('故事 JSON 已导出。')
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
    if (project.meta.id !== demoStory.id) throw new Error('当前 MVP 只能导入同一个故事的分支文件')

    const seedIds = new Set(seedNodes.map((node) => node.id))
    const imported = project.nodes.filter((node) => !seedIds.has(node.id))
    const allowedIds = new Set([...seedIds, ...imported.map((node) => node.id)])
    const safeImported = imported.filter((node) => node.parentId && allowedIds.has(node.parentId))
    const merged = new Map(saved.customNodes.map((node) => [node.id, node]))
    safeImported.forEach((node) => merged.set(node.id, node))
    saved.customNodes = [...merged.values()]
    saveState(saved)
    notify(`已导入 ${safeImported.length} 条自定义路线。`)
  } catch (error) {
    notify(error instanceof Error ? error.message : '导入失败。')
  }
}

function goToIssue(issue: ValidationIssue) {
  if (!issue.nodeId) return
  const node = nodeMap.value.get(issue.nodeId)
  if (node) visit(node)
}

function reset() {
  if (!window.confirm('清除本机创建的路线、点赞和阅读进度？')) return
  saved.customNodes = []
  saved.likedNodeIds = []
  saved.progress = null
  clearState()
  currentId.value = demoStory.rootId
  path.value = [demoStory.rootId]
  screen.value = 'home'
  notify('本地数据已重置。')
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
        <button v-if="screen !== 'home'" type="button" @click="screen = 'home'">首页</button>
      </nav>
    </header>

    <section v-if="screen === 'home'" class="home wrap">
      <div class="hero">
        <span class="eyebrow">INTERACTIVE STORY WORLD</span>
        <h1>每个故事，<br />都可以从这里分叉。</h1>
        <p>像玩 Galgame 一样看故事。沿官方主线、探索社区路线，或者在任何剧情节点亲手写一个不同的后来。</p>
        <div class="actions">
          <button class="primary" type="button" @click="start">重新开始 Demo</button>
          <button v-if="canResume" class="ghost resume" type="button" @click="resume">继续上次路线</button>
          <button class="ghost" type="button" @click="screen = 'tree'">查看剧情地图</button>
        </div>
      </div>

      <button class="story-card" type="button" @click="canResume ? resume() : start()">
        <div class="cover"><span>LAST<br />TRAIN</span></div>
        <div class="story-info">
          <small>精选互动故事</small>
          <h2>{{ demoStory.title }}</h2>
          <p>{{ demoStory.description }}</p>
          <div class="tags"><span v-for="tag in demoStory.tags" :key="tag">{{ tag }}</span></div>
          <div class="stats">
            <span><b>{{ allNodes.length }}</b>剧情节点</span>
            <span><b>{{ communityCount }}</b>社区路线</span>
            <span><b>{{ endingCount }}</b>已知结局</span>
            <span><b>{{ issueCount }}</b>待检查项</span>
          </div>
        </div>
      </button>

      <div class="principles">
        <article><b>01</b><h3>先玩，再创作</h3><p>大多数人只需要做选择，写作不是入场券。</p></article>
        <article><b>02</b><h3>任意节点改写</h3><p>不喜欢这个走向？从当前剧情直接开一条新路线。</p></article>
        <article><b>03</b><h3>写完立刻试玩</h3><p>创作和体验不分家，改完剧情马上从当前节点验证。</p></article>
      </div>
    </section>

    <section v-else-if="screen === 'reader'" class="reader">
      <div class="reader-head wrap">
        <button class="round" type="button" @click="back">←</button>
        <div><b>{{ demoStory.title }}</b><small>{{ path.length - 1 }} 次选择 · 自动保存</small></div>
        <button class="round" type="button" @click="screen = 'tree'">⌘</button>
      </div>

      <div class="scene"><div class="rain"></div><div class="city"></div><span>CHAPTER {{ String(path.length).padStart(2, '0') }}</span></div>

      <article class="chapter wrap-narrow">
        <div class="meta">
          <span :class="['route', current.kind]">{{ kindLabel(current) }}</span>
          <span>by {{ current.author }}</span>
          <button :class="{ liked: saved.likedNodeIds.includes(current.id) }" type="button" @click="toggleLike(current)">♥ {{ likes(current) }}</button>
        </div>
        <h1>{{ current.title }}</h1>
        <div class="body"><p v-for="paragraph in current.body.split('\n\n')" :key="paragraph">{{ paragraph }}</p></div>

        <section v-if="children.length" class="choices">
          <div class="section-title"><div><small>YOUR CHOICE</small><h2>接下来呢？</h2></div><span>{{ children.length }} 条路线</span></div>
          <button v-for="node in children" :key="node.id" :class="['choice', node.kind]" type="button" @click="visit(node)">
            <span class="arrow">{{ node.kind === 'canon' ? '→' : '↗' }}</span>
            <span><b>{{ node.choiceLabel }}</b><small>{{ kindLabel(node) }} · {{ node.author }} · ♥ {{ likes(node) }}</small></span>
            <i>›</i>
          </button>
        </section>
        <section v-else class="ending"><small>CURRENT ENDING</small><h2>这条路线暂时走到这里。</h2><p>它不一定非得结束。你可以从这里接着写。</p></section>

        <button class="create" type="button" @click="openComposer()"><strong>＋</strong><span><b>从这里创造新路线</b><small>写完会直接进入新路线，立刻试玩。</small></span></button>

        <div class="trail"><small>你走过的路线</small><div><template v-for="(node, index) in pathNodes" :key="node.id"><button type="button" @click="jump(index)">{{ node.title }}</button><span v-if="index < pathNodes.length - 1">›</span></template></div></div>
      </article>
    </section>

    <section v-else-if="screen === 'tree'" class="tree wrap">
      <div class="tree-title">
        <span class="eyebrow">STORY GRAPH</span>
        <h1>剧情地图</h1>
        <p>像 Twine/对话树编辑器一样从全局看故事结构。点击任意节点即可从那里试玩。</p>
        <div class="tree-summary"><span>{{ allNodes.length }} nodes</span><span>{{ validationIssues.length }} checks</span><button type="button" @click="screen = 'studio'">打开创作台 →</button></div>
      </div>

      <div class="graph-shell">
        <div class="graph-scroll">
          <div class="graph-canvas" :style="{ width: `${graphWidth}px`, height: `${graphHeight}px` }">
            <svg class="graph-lines" :width="graphWidth" :height="graphHeight" aria-hidden="true">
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
              <span class="node-route">{{ kindLabel(item.node) }}</span>
              <b>{{ item.node.title }}</b>
              <small>{{ item.node.author }} · ♥ {{ likes(item.node) }}</small>
              <em v-if="issueFor(item.node.id)">!</em>
            </button>
          </div>
        </div>
      </div>
    </section>

    <section v-else class="studio wrap">
      <div class="studio-title">
        <div><span class="eyebrow">CREATOR WORKBENCH</span><h1>创作台</h1><p>把“写剧情”和“调试剧情”放在同一个工作流里：检查结构、导入导出、编辑自定义路线，再从任意节点立即试玩。</p></div>
        <div class="studio-actions"><button class="primary" type="button" @click="exportStory">导出故事 JSON</button><button class="ghost" type="button" @click="openImport">导入 JSON</button><input ref="importInput" class="hidden-input" type="file" accept="application/json,.json" @change="importStory" /></div>
      </div>

      <div class="studio-grid">
        <section class="panel validation-panel">
          <div class="panel-head"><div><small>STORY CHECKS</small><h2>结构检查</h2></div><span :class="{ clean: issueCount === 0 }">{{ issueCount === 0 ? '通过' : `${issueCount} 项` }}</span></div>
          <p class="panel-copy">参考互动叙事编辑器的即时检查思路，在写作阶段提前暴露断链、孤立节点和未标记结局。</p>
          <div v-if="validationIssues.length" class="issue-list">
            <button v-for="issue in validationIssues" :key="`${issue.code}-${issue.nodeId ?? 'story'}`" :class="['issue', issue.level]" type="button" @click="goToIssue(issue)">
              <i></i><span><b>{{ issue.message }}</b><small>{{ issue.code }}<template v-if="issue.nodeId"> · {{ issue.nodeId }}</template></small></span><em v-if="issue.nodeId">›</em>
            </button>
          </div>
          <div v-else class="empty-state"><b>没有发现结构问题。</b><span>当前故事树可以继续扩写。</span></div>
        </section>

        <section class="panel data-panel">
          <div class="panel-head"><div><small>PORTABLE STORY DATA</small><h2>故事数据</h2></div><span>schema v1</span></div>
          <p class="panel-copy">导出的文件包含故事元数据和完整节点树，后续可以作为后端 API、社区同步或其他引擎适配的中间格式。</p>
          <dl class="data-stats"><div><dt>总节点</dt><dd>{{ allNodes.length }}</dd></div><div><dt>本地创作</dt><dd>{{ saved.customNodes.length }}</dd></div><div><dt>结局</dt><dd>{{ endingCount }}</dd></div></dl>
          <div class="panel-buttons"><button type="button" @click="exportStory">导出 JSON</button><button type="button" @click="openImport">合并导入</button></div>
        </section>
      </div>

      <section class="panel routes-panel">
        <div class="panel-head"><div><small>YOUR BRANCHES</small><h2>本地创作路线</h2></div><span>{{ customNodes.length }} 条</span></div>
        <div v-if="customNodes.length" class="route-table">
          <article v-for="node in customNodes" :key="node.id" class="route-row">
            <div class="route-main"><span class="route community">社区路线</span><div><b>{{ node.title }}</b><small>从 {{ node.parentId ? nodeMap.get(node.parentId)?.title ?? node.parentId : '根节点' }} 分叉 · {{ new Date(node.createdAt).toLocaleString() }}</small></div></div>
            <div class="route-buttons"><button type="button" @click="visit(node)">试玩</button><button type="button" @click="openComposer(node)">编辑</button><button class="danger" type="button" @click="removeCustomBranch(node)">删除</button></div>
          </article>
        </div>
        <div v-else class="empty-state"><b>你还没有写自己的路线。</b><span>先进入 Demo，在任意剧情节点点“从这里创造新路线”。</span><button type="button" @click="start">去试玩并创作 →</button></div>
      </section>

      <button class="reset-link" type="button" @click="reset">清除全部本地数据</button>
    </section>

    <div v-if="composerOpen" class="overlay" @click.self="composerOpen = false">
      <form class="composer" @submit.prevent="publish">
        <div class="modal-head"><div><small>{{ editingId ? 'EDIT ROUTE' : 'CREATE FROM HERE' }}</small><h2>{{ editingId ? '编辑自定义路线' : `从“${current.title}”开始改写` }}</h2></div><button type="button" @click="composerOpen = false">×</button></div>
        <label><span>路线名</span><input v-model="draft.title" maxlength="32" placeholder="例如：她没有上车" /></label>
        <label><span>玩家看到的选择</span><input v-model="draft.choiceLabel" maxlength="48" placeholder="例如：冲过去叫住她" /></label>
        <label><span>接下来发生什么？</span><textarea v-model="draft.body" maxlength="1600" rows="8" placeholder="写下这条路线的第一段剧情……"></textarea><small>{{ draft.body.length }} / 1600</small></label>
        <label><span>署名</span><input v-model="draft.author" maxlength="24" /></label>
        <label class="check"><input v-model="draft.ending" type="checkbox" /><span>把这个节点标记为一个结局</span></label>
        <p class="note">当前版本仍使用浏览器 localStorage。导出 JSON 可以把故事树带走或交给其他人继续加工。</p>
        <button class="primary full" type="submit">{{ editingId ? '保存修改' : '发布路线并进入' }}</button>
      </form>
    </div>

    <transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></transition>
  </main>
</template>
