import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createBotCheck, resetGeetestScript } from './useBotCheck'
import type { BotCheckAnswer } from '../communityApi'

/**
 * The vendor contract, held down.
 *
 * The important assertion in this file is the first one: the widget is initialized while the app
 * mounts, not when the form opens. The vendor is explicit that a late initialization cannot
 * collect the behavioural data the decision is based on, and that it fails as *invalid* rather
 * than as an error - which is the kind of bug that gets misdiagnosed for weeks.
 */

const ANSWER: BotCheckAnswer = {
  lot_number: 'a1b2c3', captcha_output: 'out', pass_token: 'pass', gen_time: '1726000000',
}

function fakeVendor() {
  const captcha = {
    onSuccess: vi.fn<(handler: () => void) => void>(),
    onClose: vi.fn<(handler: () => void) => void>(),
    onError: vi.fn<(handler: () => void) => void>(),
    getValidate: vi.fn((): BotCheckAnswer | false => ANSWER),
    showCaptcha: vi.fn(),
    reset: vi.fn(),
  }
  const initGeetest4 = vi.fn((_options: Record<string, unknown>, callback: (captcha: unknown) => void) => callback(captcha))
  const loadScript = vi.fn(async () => ({ initGeetest4 }))
  return { captcha, initGeetest4, loadScript }
}

/** The callback the widget would fire. */
function handler(captcha: ReturnType<typeof fakeVendor>['captcha'], name: 'onSuccess' | 'onClose' | 'onError') {
  const calls = captcha[name].mock.calls as [() => void][]
  const call = calls[calls.length - 1]
  if (!call) throw new Error(`${name} was never registered`)
  return call[0]
}

async function ready(botCheck: ReturnType<typeof createBotCheck>) {
  await vi.waitFor(() => expect(botCheck.ready.value).toBe(true))
}

beforeEach(() => {
  resetGeetestScript()
  vi.restoreAllMocks()
})

describe('the GeeTest widget', () => {
  it('initializes while the page loads, not when the form opens', async () => {
    const vendor = fakeVendor()

    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })

    // Nothing has been submitted, no form is open, and the widget is already initialized.
    expect(vendor.loadScript).toHaveBeenCalledTimes(1)
    await ready(botCheck)
    expect(vendor.initGeetest4).toHaveBeenCalledWith(
      // `bind` and not float/popup: the register form lives in a modal, and `bind` exists for
      // exactly that - showCaptcha() on submit rather than a button rendered into the page.
      { captchaId: 'an-id', product: 'bind', language: 'zho' },
      expect.any(Function),
    )
  })

  it('does nothing at all without a captcha id', async () => {
    const vendor = fakeVendor()

    const botCheck = createBotCheck({ loadScript: vendor.loadScript })

    expect(vendor.loadScript).not.toHaveBeenCalled()
    expect(botCheck.ready.value).toBe(false)
    // Local development and a backend with the bot check off both want precisely this.
  })

  it('hands the widget answer to the submission', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    await ready(botCheck)

    const send = vi.fn(async () => undefined)
    await botCheck.submit(send)
    expect(vendor.captcha.showCaptcha).toHaveBeenCalledTimes(1)
    expect(send).not.toHaveBeenCalled()

    handler(vendor.captcha, 'onSuccess')()

    await vi.waitFor(() => expect(send).toHaveBeenCalledWith(ANSWER))
  })

  it('submits nothing when the visitor closes the widget', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    await ready(botCheck)
    const send = vi.fn(async () => undefined)
    await botCheck.submit(send)

    handler(vendor.captcha, 'onClose')()

    await vi.waitFor(() => expect(botCheck.pending.value).toBe(false))
    expect(send).toHaveBeenCalledWith(null)
    // Closing is not a refusal: the backend still decides, and only it knows whether an absent
    // answer is acceptable in this deployment.
  })

  it('says so rather than hanging when the widget cannot be shown yet', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    // Not awaited: the widget has not finished initializing.
    const send = vi.fn(async () => undefined)

    await botCheck.submit(send)

    expect(send).not.toHaveBeenCalled()
    expect(botCheck.problem.value).toContain('还没有准备好')
  })

  it('delivers one answer per interaction, however many callbacks fire', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    await ready(botCheck)
    const send = vi.fn(async () => undefined)
    await botCheck.submit(send)

    handler(vendor.captcha, 'onSuccess')()
    handler(vendor.captcha, 'onClose')()

    await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(1))
    expect(send).toHaveBeenCalledWith(ANSWER)
  })

  it('resets a spent answer, so the next attempt is not guaranteed to fail', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    await ready(botCheck)
    await botCheck.submit(vi.fn(async () => undefined))
    handler(vendor.captcha, 'onSuccess')()
    await vi.waitFor(() => expect(botCheck.pending.value).toBe(false))

    botCheck.reset()

    expect(vendor.captcha.reset).toHaveBeenCalledTimes(1)
  })

  it('does not reset an answer that was never spent', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    await ready(botCheck)
    await botCheck.submit(vi.fn(async () => undefined))
    handler(vendor.captcha, 'onClose')()
    await vi.waitFor(() => expect(botCheck.pending.value).toBe(false))

    botCheck.reset()

    // Nothing was consumed, so there is nothing to throw away.
    expect(vendor.captcha.reset).not.toHaveBeenCalled()
  })

  it('reports a vendor failure instead of failing silently', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    await ready(botCheck)
    const send = vi.fn(async () => undefined)
    await botCheck.submit(send)

    handler(vendor.captcha, 'onError')()

    await vi.waitFor(() => expect(send).toHaveBeenCalledWith(null))
    expect(botCheck.problem.value).toContain('验证组件加载失败')
  })

  it('reports a script that cannot be reached, and stays usable', async () => {
    const botCheck = createBotCheck({
      captchaId: 'an-id',
      loadScript: async () => { throw new Error('verification widget could not be loaded') },
    })

    await vi.waitFor(() => expect(botCheck.problem.value).toContain('could not be loaded'))
    expect(botCheck.ready.value).toBe(false)
  })

  it('drops an answer for an attempt the visitor abandoned', async () => {
    const vendor = fakeVendor()
    const botCheck = createBotCheck({ captchaId: 'an-id', loadScript: vendor.loadScript })
    await ready(botCheck)
    const send = vi.fn(async () => undefined)
    await botCheck.submit(send)

    botCheck.cancel()
    handler(vendor.captcha, 'onSuccess')()

    await new Promise(resolve => setTimeout(resolve, 0))
    expect(send).not.toHaveBeenCalled()
  })
})
