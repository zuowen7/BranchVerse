import { reactive, ref } from 'vue'
import type { PublishRoute, RouteDraft } from '../domain/dataSource'
import type { StoryNode } from '../types'

/** Where a new route is being attached: the story, and the node it grows from. */
export interface ComposerTarget {
  storyId: string
  node: StoryNode
}

const EMPTY: RouteDraft = { title: '', choiceLabel: '', body: '', ending: false }

/**
 * The draft lifecycle both apps share: what is being written, whether it is complete, and
 * when it is cleared.
 *
 * What publishing *means* is deliberately not here. The local product writes to
 * localStorage synchronously and can edit an existing node in place; the community app
 * posts with an idempotency key behind a login gate and can queue the result. Those halves
 * have nothing in common, and pretending otherwise would put a branch on the transport in
 * the middle of the one rule that must not vary: a draft is complete when all three fields
 * have content, and both apps must agree about that.
 */
export function useComposer() {
  const open = ref(false)
  const target = ref<ComposerTarget | null>(null)
  const error = ref('')
  const busy = ref(false)
  const draft = reactive<RouteDraft>({ ...EMPTY })

  function clear() {
    Object.assign(draft, EMPTY)
  }

  /** Opens on a target, discarding a draft that belonged to a different one. */
  function show(next: ComposerTarget, seed?: Partial<RouteDraft>) {
    if (target.value?.node.id !== next.node.id || target.value.storyId !== next.storyId) clear()
    if (seed) Object.assign(draft, seed)
    target.value = next
    error.value = ''
    open.value = true
  }

  function hide() {
    open.value = false
    target.value = null
    error.value = ''
    clear()
  }

  function incomplete(): boolean {
    return !draft.title.trim() || !draft.choiceLabel.trim() || !draft.body.trim()
  }

  /** The payload to send, or null when there is nothing complete to send. */
  function route(): PublishRoute | null {
    if (!target.value || incomplete()) return null
    return { ...draft, storyId: target.value.storyId, parentId: target.value.node.id }
  }

  return { open, target, error, busy, draft, show, hide, clear, incomplete, route }
}
