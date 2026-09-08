import { ref } from 'vue'

interface ReaderPosition {
  currentNodeId: string
  path: string[]
}

/** Navigation is shared; fetching and persistence remain adapter responsibilities. */
export function useReader(initial: Partial<ReaderPosition> & { storyId?: string } = {}) {
  const storyId = ref(initial.storyId ?? '')
  const currentId = ref(initial.currentNodeId ?? '')
  const path = ref<string[]>(initial.path ? [...initial.path] : currentId.value ? [currentId.value] : [])

  function openStory(id: string, rootId: string, progress?: ReaderPosition) {
    storyId.value = id
    path.value = progress?.path.length ? [...progress.path] : rootId ? [rootId] : []
    currentId.value = path.value[path.value.length - 1] ?? ''
  }

  function visit(node: { id: string }) {
    const index = path.value.indexOf(node.id)
    path.value = index >= 0 ? path.value.slice(0, index + 1) : [...path.value, node.id]
    currentId.value = node.id
  }

  function back(): boolean {
    if (path.value.length <= 1) return false
    jump(path.value.length - 2)
    return true
  }

  function jump(index: number) {
    if (!Number.isInteger(index) || index < 0 || index >= path.value.length) return
    path.value = path.value.slice(0, index + 1)
    currentId.value = path.value[index]
  }

  function clear() {
    storyId.value = ''
    currentId.value = ''
    path.value = []
  }

  return { storyId, currentId, path, openStory, visit, back, jump, clear }
}
