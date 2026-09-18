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

  it('keeps a draft whose fields the reader emptied', () => {
    // Emptied is not the same as absent: a reader who cleared the body and reloaded should find
    // the other two fields where they left them, not an empty form.
    const emptied = { ...draft, choiceLabel: '', body: '' }

    saveDraft(emptied)

    expect(loadDraft()).toEqual(emptied)
  })

  it('refuses a draft that says something the wrong shape about ending', () => {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ ...draft, ending: 'false' }))

    expect(loadDraft()).toBeNull()
  })

  it('refuses a draft with no timestamp, which is how a stale one would be recognised', () => {
    const { updatedAt: _dropped, ...withoutTimestamp } = draft
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(withoutTimestamp))

    expect(loadDraft()).toBeNull()
  })

  it('does not refuse a payload for carrying a field this build does not know', () => {
    // Nothing here strips it: a newer tab may have written it, and a reader's own words are not
    // this build's to throw away. What matters is that every field it does need still reads back,
    // and the caller copies the fields it uses one by one rather than spreading the payload on.
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ ...draft, mood: 'tense' }))

    expect(loadDraft()).toMatchObject(draft)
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

  it('is refused when the like it names does not say whether it was on or off', () => {
    sessionStorage.setItem(PENDING_KEY, JSON.stringify({ type: 'like', storyId: 'world', nodeId: 'child', enabled: 'yes' }))

    expect(loadPendingAction()).toBeNull()
  })

  it('is refused when it names nothing at all', () => {
    for (const payload of ['{}', '[]', 'null', '"publish"']) {
      sessionStorage.setItem(PENDING_KEY, payload)
      expect(loadPendingAction()).toBeNull()
    }
  })

  it('does not refuse a request for carrying a field this build does not know', () => {
    sessionStorage.setItem(PENDING_KEY, JSON.stringify({ type: 'publish', tabId: 'x' }))

    expect(loadPendingAction()).toMatchObject({ type: 'publish' })
  })
})
