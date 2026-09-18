import { describe, expect, it } from 'vitest'
import { useComposer } from './useComposer'
import type { StoryNode } from '../types'

const node: StoryNode = {
  id: 'child', storyId: 'world', parentId: 'root', title: 'Child', choiceLabel: 'Board',
  body: '', author: 'Owner', kind: 'canon', likes: 0, createdAt: '', viewerHasLiked: false,
}
const elsewhere: StoryNode = { ...node, id: 'other' }

describe('useComposer', () => {
  it('builds the payload from the draft and the node it grows from', () => {
    const composer = useComposer()
    composer.show({ storyId: 'world', node })
    Object.assign(composer.draft, { title: 'Later train', choiceLabel: 'Board', body: 'Body' })
    expect(composer.incomplete()).toBe(false)
    expect(composer.route()).toEqual({
      title: 'Later train', choiceLabel: 'Board', body: 'Body', ending: false,
      storyId: 'world', parentId: 'child',
    })
  })

  it('treats whitespace as empty, which is the rule both apps used to state separately', () => {
    const composer = useComposer()
    composer.show({ storyId: 'world', node })
    Object.assign(composer.draft, { title: '   ', choiceLabel: 'Board', body: 'Body' })
    expect(composer.incomplete()).toBe(true)
    expect(composer.route()).toBeNull()
  })

  it('has nothing to publish before a target is chosen', () => {
    const composer = useComposer()
    Object.assign(composer.draft, { title: 'Later train', choiceLabel: 'Board', body: 'Body' })
    expect(composer.route()).toBeNull()
  })

  it('discards a draft that belonged to a different node', () => {
    const composer = useComposer()
    composer.show({ storyId: 'world', node })
    Object.assign(composer.draft, { title: 'Draft', choiceLabel: 'Board', body: 'Body' })
    composer.show({ storyId: 'world', node: elsewhere })
    expect(composer.draft.title).toBe('')
  })

  it('keeps the draft when the same target is reopened, so a failed attempt is not lost', () => {
    const composer = useComposer()
    composer.show({ storyId: 'world', node })
    Object.assign(composer.draft, { title: 'Draft', choiceLabel: 'Board', body: 'Body' })
    composer.show({ storyId: 'world', node })
    expect(composer.draft.title).toBe('Draft')
  })

  it('seeds the draft when a caller opens it to edit existing content', () => {
    const composer = useComposer()
    composer.show({ storyId: 'world', node }, { title: 'Existing', choiceLabel: 'Board', body: 'Body', ending: true })
    expect(composer.draft.title).toBe('Existing')
    expect(composer.draft.ending).toBe(true)
  })

  it('clears everything on close, so the next open cannot inherit a stale draft', () => {
    const composer = useComposer()
    composer.show({ storyId: 'world', node })
    Object.assign(composer.draft, { title: 'Draft', choiceLabel: 'Board', body: 'Body' })
    composer.hide()
    expect(composer.open.value).toBe(false)
    expect(composer.target.value).toBeNull()
    expect(composer.draft.title).toBe('')
    expect(composer.route()).toBeNull()
  })
})
