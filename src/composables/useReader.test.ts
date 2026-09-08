import { describe, expect, it } from 'vitest'
import { useReader } from './useReader'

describe('shared reader navigation', () => {
  it('resumes a copied path, revisits ancestors and changes stories without sharing trail state', () => {
    const original = ['station', 'a']
    const reader = useReader()
    reader.openStory('train', 'station', { currentNodeId: 'a', path: original })
    reader.visit({ id: 'b' })
    expect(reader.path.value).toEqual(['station', 'a', 'b'])
    expect(original).toEqual(['station', 'a'])
    reader.visit({ id: 'a' })
    expect(reader.path.value).toEqual(['station', 'a'])
    expect(reader.back()).toBe(true)
    expect(reader.currentId.value).toBe('station')
    expect(reader.back()).toBe(false)
    reader.openStory('moon', 'signal')
    expect(reader.storyId.value).toBe('moon')
    expect(reader.path.value).toEqual(['signal'])
    reader.jump(-1)
    reader.jump(10)
    expect(reader.currentId.value).toBe('signal')
    reader.clear()
    expect(reader.path.value).toEqual([])
    expect(reader.currentId.value).toBe('')
  })
})
