<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { demoStory, seedNodes } from './data/demoStory'
import { clearState, createNode, loadState, saveState } from './storage'
import type { SavedState, StoryNode } from './types'

type Screen = 'home' | 'reader' | 'tree'

const saved = reactive<SavedState>(loadState())
const screen = ref<Screen>('home')
const currentId = ref(demoStory.rootId)
const path = ref<string[]>([demoStory.rootId])
const composerOpen = ref(false)
const toast = ref('')
const draft = reactive({ title: '', choiceLabel: '', body: '', author: '你' })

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
const treeNodes = computed(() => {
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

function likes(node: StoryNode) {
  return node.likes + (saved.likedNodeIds.includes(node.id) ? 1 : 0)
}

function kindLabel(node: StoryNode) {
  return node.kind === 'canon' ? '官方路线' : node.kind === 'personal' ? '私人路线' : '社区路线'
}

function start() {
  currentId.value = demoStory.rootId
  path.value = [demoStory.rootId]
  screen.value = 'reader'
}

function visit(node: StoryNode) {
  const index = path.value.indexOf(node.id)
  path.value = index >= 0 ? path.value.slice(0, index + 1) : [...path.value, node.id]
  currentId.value = node.id
  screen.value = 'reader'
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function back() {
  if (path.value.length <= 1) {
    screen.value = 'home'
    return
  }
  path.value = path.value.slice(0, -1)
  currentId.value = path.value[path.value.length - 1]
}

function jump(index: number) {
  path.value = path.value.slice(0, index + 1)
  currentId.value = path.value[index]
}

function openComposer() {
  Object.assign(draft, { title: '', choiceLabel: '', body: '', author: '你' })
  composerOpen.value = true
}

function publish() {
  if (!draft.title.trim() || !draft.choiceLabel.trim() || !draft.body.trim()) {
    notify('路线名、选择文案和剧情都要填写。')
    return
  }
  const node = createNode({
    parentId: current.value.id,
    title: draft.title,
    choiceLabel: draft.choiceLabel,
    body: draft.body,
    author: draft.author,
  })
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

function reset() {
  if (!window.confirm('清除本机创建的路线和点赞记录？')) return
  saved.customNodes.splice(0)
  saved.likedNodeIds.splice(0)
  clearState()
  start()
  notify('本地数据已重置。')
}

function notify(message: string) {
  toast.value = message
  window.setTimeout(() => {
    if (toast.value === message) toast.value = ''
  }, 2200)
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
        <button v-if="screen !== 'home'" type="button" @click="screen = 'home'">首页</button>
      </nav>
    </header>

    <section v-if="screen === 'home'" class="home wrap">
      <div class="hero">
        <span class="eyebrow">INTERACTIVE STORY WORLD</span>
        <h1>每个故事，<br />都可以从这里分叉。</h1>
        <p>像玩 Galgame 一样看故事。沿官方主线、探索社区路线，或者在任何剧情节点亲手写一个不同的后来。</p>
        <div class="actions">
          <button class="primary" type="button" @click="start">开始体验 Demo</button>
          <button class="ghost" type="button" @click="screen = 'tree'">查看剧情地图</button>
        </div>
      </div>

      <button class="story-card" type="button" @click="start">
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
          </div>
        </div>
      </button>

      <div class="principles">
        <article><b>01</b><h3>先玩，再创作</h3><p>大多数人只需要做选择，写作不是入场券。</p></article>
        <article><b>02</b><h3>任意节点改写</h3><p>不喜欢这个走向？从当前剧情直接开一条新路线。</p></article>
        <article><b>03</b><h3>共享主线，私人世界</h3><p>保留 canon，也允许社区和个人无限扩展。</p></article>
      </div>
    </section>

    <section v-else-if="screen === 'reader'" class="reader">
      <div class="reader-head wrap">
        <button class="round" type="button" @click="back">←</button>
        <div><b>{{ demoStory.title }}</b><small>{{ path.length - 1 }} 次选择</small></div>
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

        <button class="create" type="button" @click="openComposer"><strong>＋</strong><span><b>从这里创造新路线</b><small>给这个故事写一个不同的发展。</small></span></button>

        <div class="trail"><small>你走过的路线</small><div><template v-for="(node, index) in pathNodes" :key="node.id"><button type="button" @click="jump(index)">{{ node.title }}</button><span v-if="index < pathNodes.length - 1">›</span></template></div></div>
      </article>
    </section>

    <section v-else class="tree wrap-narrow">
      <div class="tree-title"><span class="eyebrow">STORY GRAPH</span><h1>剧情地图</h1><p>官方主线只是其中一条。每一次分叉都可以继续被别人扩写。</p><button type="button" @click="reset">重置本地数据</button></div>
      <div class="tree-list">
        <button v-for="item in treeNodes" :key="item.node.id" :class="['tree-node', item.node.kind, { active: item.node.id === currentId }]" :style="{ paddingLeft: `${20 + item.depth * 24}px` }" type="button" @click="visit(item.node)">
          <i></i><span><b>{{ item.node.title }}</b><small>{{ kindLabel(item.node) }} · {{ item.node.author }}</small></span><em>♥ {{ likes(item.node) }}</em>
        </button>
      </div>
    </section>

    <div v-if="composerOpen" class="overlay" @click.self="composerOpen = false">
      <form class="composer" @submit.prevent="publish">
        <div class="modal-head"><div><small>CREATE FROM HERE</small><h2>从“{{ current.title }}”开始改写</h2></div><button type="button" @click="composerOpen = false">×</button></div>
        <label><span>路线名</span><input v-model="draft.title" maxlength="32" placeholder="例如：她没有上车" /></label>
        <label><span>玩家看到的选择</span><input v-model="draft.choiceLabel" maxlength="48" placeholder="例如：冲过去叫住她" /></label>
        <label><span>接下来发生什么？</span><textarea v-model="draft.body" maxlength="1200" rows="8" placeholder="写下这条路线的第一段剧情……"></textarea><small>{{ draft.body.length }} / 1200</small></label>
        <label><span>署名</span><input v-model="draft.author" maxlength="24" /></label>
        <p class="note">MVP 暂存在浏览器 localStorage；后续接后端后即可成为真正的社区分支。</p>
        <button class="primary full" type="submit">发布路线并进入</button>
      </form>
    </div>

    <transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></transition>
  </main>
</template>
