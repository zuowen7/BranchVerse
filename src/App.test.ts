// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.vue'

beforeEach(() => { localStorage.clear(); vi.spyOn(window, 'scrollTo').mockImplementation(() => {}) })
afterEach(() => vi.restoreAllMocks())

describe('local reader with shared controls', () => {
  it('reads, creates a route, resumes it after reload and retains authoring field limits', async () => {
    const app = mount(App)
    await app.get('.catalog-cover').trigger('click')
    const rootTitle = app.get('.chapter h1').text()
    await app.get('.choice').trigger('click')
    expect(app.get('.chapter h1').text()).not.toBe(rootTitle)
    await app.get('.reader-head .round').trigger('click')
    expect(app.get('.chapter h1').text()).toBe(rootTitle)
    await app.get('.create').trigger('click')
    const inputs = app.findAll('.composer input')
    expect(inputs[0].attributes('maxlength')).toBe('32')
    expect(inputs[1].attributes('maxlength')).toBe('48')
    expect(app.get('.composer textarea').attributes('maxlength')).toBe('1200')
    await inputs[0].setValue('My independent route')
    await inputs[1].setValue('Take another path')
    await app.get('.composer textarea').setValue('An entirely new beginning.')
    await app.get('.composer').trigger('submit')
    expect(app.get('.chapter h1').text()).toBe('My independent route')
    app.unmount()
    const reloaded = mount(App)
    await reloaded.get('.hero .primary').trigger('click')
    expect(reloaded.get('.chapter h1').text()).toBe('My independent route')
    expect(reloaded.findAll('.trail button')).toHaveLength(2)
    reloaded.unmount()
  })
})
