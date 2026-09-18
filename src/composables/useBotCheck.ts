import { readonly, ref, type Ref } from 'vue'
import type { BotCheckAnswer } from '../communityApi'

/**
 * The GeeTest v4 widget, on its own terms.
 *
 * Three details from the vendor's documentation decide this implementation, and two would be
 * easy to get wrong:
 *
 * 1. **Initialize while the page loads, not when the form opens.** The vendor is explicit that a
 *    late initialization cannot collect the behavioural data the decision is based on, and that
 *    it fails as *invalid* rather than as an error. So `initGeetest4` runs when the community app
 *    mounts and the widget is only *shown* later, on submit.
 *
 * 2. **`product: 'bind'`.** The register form lives in a modal, and `bind` exists for exactly
 *    that: instead of `appendTo` rendering a button into the page flow, the submit handler calls
 *    `showCaptcha()` and the registration continues in `onSuccess`. `float` and `popup` both
 *    expect to own a visible element.
 *
 * 3. **`reset()` after a refused verification.** `getValidate()` returns a spent answer, and a
 *    second submission with it is refused - correctly. Without a reset the next attempt is
 *    guaranteed to fail, which looks like "registration is broken" rather than "try once more".
 *
 * A missing `captchaId` is not an error: the widget simply never becomes ready, which is what
 * local development and a backend with `BRANCHVERSE_BOT_CHECK=off` both want.
 */

/** The slice of the vendor's API this file uses. Declared rather than `any`, so a typo in a
 *  callback name is a compile error instead of a silently dead handler. */
interface GeetestCaptcha {
  onSuccess(handler: () => void): void
  onClose(handler: () => void): void
  onError(handler: () => void): void
  getValidate(): BotCheckAnswer | false | undefined
  showCaptcha(): void
  reset?(): void
}

interface GeetestGlobal {
  initGeetest4(options: Record<string, unknown>, callback: (captcha: GeetestCaptcha) => void): void
}

export interface BotCheckOptions {
  captchaId?: string
  /** Injected so a test can drive the widget without a network or a vendor script. */
  loadScript?: (src: string) => Promise<GeetestGlobal>
  language?: string
}

export const GEETEST_SCRIPT_SRC = 'https://static.geetest.com/v4/gt4.js'
const SCRIPT_LOAD_TIMEOUT_MS = 10_000
const DEFAULT_LANGUAGE = 'zho'

/**
 * The hidden field's name, in one place, because it has to match on both sides.
 *
 * The server refuses a registration that fills it (`RegisterIn.company_website`). It is named
 * and labelled like a plausible field on purpose: scripts that target registration forms fill
 * every input they find, and look for `website`/`url`/`company`. A field named `honeypot` is
 * one they have been told to skip.
 */
export const HONEYPOT_FIELD = 'company_website'

/** Attach the vendor script once per page, however many times it is asked for. */
let geetestScript: Promise<GeetestGlobal> | null = null

function loadGeetestScript(src: string = GEETEST_SCRIPT_SRC): Promise<GeetestGlobal> {
  if (geetestScript) return geetestScript
  geetestScript = new Promise<GeetestGlobal>((resolve, reject) => {
    const existing = (window as unknown as { initGeetest4?: GeetestGlobal['initGeetest4'] }).initGeetest4
    if (existing) {
      resolve({ initGeetest4: existing })
      return
    }
    const script = document.createElement('script')
    script.src = src
    script.async = true
    const timer = window.setTimeout(() => {
      // A visitor whose network cannot reach the vendor keeps a working form: the backend decides
      // what an absent answer means, and its rule is that a provider outage is not the visitor's
      // problem. Reporting it lets the form say so honestly instead of hanging.
      reject(new Error('verification widget timed out'))
    }, SCRIPT_LOAD_TIMEOUT_MS)
    script.onload = () => {
      window.clearTimeout(timer)
      const loaded = (window as unknown as { initGeetest4?: GeetestGlobal['initGeetest4'] }).initGeetest4
      if (loaded) resolve({ initGeetest4: loaded })
      else reject(new Error('verification widget loaded without initGeetest4'))
    }
    script.onerror = () => {
      window.clearTimeout(timer)
      reject(new Error('verification widget could not be loaded'))
    }
    document.head.appendChild(script)
  })
  return geetestScript
}

/** Test seam: forget the memoized script so the next initialization re-attempts it. */
export function resetGeetestScript(): void {
  geetestScript = null
}

export interface BotCheck {
  ready: Ref<boolean>
  problem: Ref<string>
  /** True while the widget is on screen, so the form can disable its own button. */
  pending: Ref<boolean>
  /** Show the widget, and hand the widget's answer to `send` once it arrives. */
  submit(send: (answer: BotCheckAnswer | null) => Promise<void>): Promise<void>
  /** Throw away the spent answer, so the next attempt can succeed. */
  reset(): void
  cancel(): void
}

export function createBotCheck(options: BotCheckOptions = {}): BotCheck {
  const captchaId = options.captchaId ?? ''
  const language = options.language ?? DEFAULT_LANGUAGE
  const loadScript = options.loadScript ?? loadGeetestScript
  const ready = ref(false)
  const problem = ref('')
  const pending = ref(false)
  let captcha: GeetestCaptcha | null = null
  let send: ((answer: BotCheckAnswer | null) => Promise<void>) | null = null
  // Whether an answer has been handed to `getValidate()`. Only that spends it, so only that
  // needs a reset; a widget the visitor simply closed is still usable.
  let spent = false

  function finish(answer: BotCheckAnswer | null, { consumed = false } = {}) {
    const deliver = send
    // Cleared before the await: a double submit must not deliver twice, and `finish` can be
    // reached from both onSuccess and onClose within one interaction.
    send = null
    pending.value = false
    spent = consumed
    if (deliver) void deliver(answer)
  }

  // Started here, at construction, which the app does while it mounts. See note 1 above.
  if (captchaId) {
    void loadScript(GEETEST_SCRIPT_SRC).then((vendor) => {
      vendor.initGeetest4({ captchaId, product: 'bind', language }, (instance) => {
        captcha = instance
        ready.value = true
        instance.onSuccess(() => {
          const answer = instance.getValidate()
          // `getValidate()` is typed as possibly empty. Treating "nothing" as "no answer" keeps
          // the server as the only thing that decides whether an absent answer is acceptable.
          finish(answer && typeof answer === 'object' ? answer : null, { consumed: true })
        })
        instance.onClose(() => finish(null))
        instance.onError(() => {
          problem.value = '验证组件加载失败，请刷新页面后重试。'
          finish(null)
        })
      })
    }).catch((error: unknown) => {
      problem.value = error instanceof Error ? error.message : '验证组件加载失败，请刷新页面后重试。'
    })
  }

  return {
    ready: readonly(ready) as Ref<boolean>,
    problem,
    pending,
    async submit(deliver) {
      if (!ready.value || !captcha) {
        problem.value = '验证组件还没有准备好，请稍候再试。'
        return
      }
      problem.value = ''
      pending.value = true
      send = deliver
      captcha.showCaptcha()
    },
    reset() {
      if (!spent) return
      spent = false
      captcha?.reset?.()
    },
    cancel() {
      // The visitor closed the form while the widget was open: nothing to deliver, and the
      // answer that arrives later belongs to an attempt nobody is waiting for.
      send = null
      pending.value = false
    },
  }
}
