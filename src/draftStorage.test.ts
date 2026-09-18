import { beforeEach, describe, expect, it } from 'vitest'
import { clearDraft, draftLoadWarning, loadDraft, saveDraft, type SavedDraft } from './draftStorage'
import { loadPendingAction, savePendingAction } from './pendingActionStorage'

/** The keys are part of the contract with a reader's already-open tab, so they are pinned. */
const DRAFT_KEY = 'branchverse:composer:draft:v1'
const PENDING_KEY = 'branchverse:pending-action:v1'

const draft: SavedDraft = {
  storyId: 'world', nodeId: 'child', title: '最后一班列车', choiceLabel: '追出去',
  body: '你越过安全线追了出去。', ending: false, updatedAt: '2026-09-18T00:00:00.000Z',
}

beforeEach(() => {
  sessionStorage.clear()
})

describe('the draft a reader was writing', () => {
  it('comes back exactly as it was left', () => {
    saveDraft(draft)

    expect(loadDraft()).toEqual(draft)
  })

  it('is nothing at all when nothing was written', () => {
    expect(loadDraft()).toBeNull()
    expect(draftLoadWarning()).toBe('')
  })

  it('is ignored when it does not say which node it was written on', () => {
    // Without a target there is no node to reopen it on, and a draft with no home is not a draft.
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ ...draft, nodeId: '' }))

    expect(loadDraft()).toBeNull()
  })

  it('sets an unreadable payload aside rather than destroying it', () => {
    sessionStorage.setItem(DRAFT_KEY, '{not json')

    expect(loadDraft()).toBeNull()
    const recovery = Object.keys(sessionStorage).filter(key => key.startsWith(`${DRAFT_KEY}:recovery:`))
    expect(recovery).toHaveLength(1)
    expect(sessionStorage.getItem(recovery[0])).toBe('{not json')
  })

  it('is removed rather than emptied', () => {
    saveDraft(draft)

    clearDraft()

    expect(sessionStorage.getItem(DRAFT_KEY)).toBeNull()
    expect(loadDraft()).toBeNull()
  })

  it('goes to the tab, not to the browser: it is not kept for tomorrow', () => {
    saveDraft(draft)

    // The reasoning in the module: a draft is an intention about one node in one sitting. The
    // property that follows from it is that nothing lands in localStorage.
    expect(localStorage.getItem(DRAFT_KEY)).toBeNull()
  })
})

describe('the request an account flow interrupted', () => {
  it('survives a reload as a publish', () => {
    savePendingAction({ type: 'publish' })

    expect(loadPendingAction()).toEqual({ type: 'publish' })
  })

  it('survives a reload with the node a like was aimed at', () => {
    savePendingAction({ type: 'like', storyId: 'world', nodeId: 'child', enabled: true })

    expect(loadPendingAction()).toEqual({ type: 'like', storyId: 'world', nodeId: 'child', enabled: true })
  })

  it('is gone once it has been consumed', () => {
    savePendingAction({ type: 'publish' })

    savePendingAction(null)

    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull()
    expect(loadPendingAction()).toBeNull()
  })

  it('is ignored when it does not name an action this build knows', () => {
    sessionStorage.setItem(PENDING_KEY, JSON.stringify({ type: 'like', storyId: 'world' }))

    expect(loadPendingAction()).toBeNull()
  })

  it('is ignored when the payload is not readable at all', () => {
    sessionStorage.setItem(PENDING_KEY, 'not json')

    expect(loadPendingAction()).toBeNull()
  })
})
