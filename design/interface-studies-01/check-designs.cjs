const { chromium } = require('C:/Users/21671/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true });
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const screenshots = path.join(__dirname, 'screenshots');
  fs.mkdirSync(screenshots, { recursive: true });
  try {
    const variants = process.argv.length > 2 ? process.argv.slice(2) : ['paper', 'cinema', 'library'];
    for (const variant of variants) {
      for (const [device, viewport] of [['desktop', { width: 1440, height: 1000 }], ['mobile', { width: 390, height: 844 }]]) {
        await page.setViewportSize(viewport);
        for (const screen of ['home', 'reader', 'ending']) {
          const response = await page.goto(`http://127.0.0.1:5187/${variant}.html?screen=${screen}`, { waitUntil: 'networkidle' });
          assert.equal(response.status(), 200);
          await page.locator(`[data-screen="${screen}"]`).waitFor({ state: 'visible' });
          assert.equal(await page.locator('[data-screen]:visible').count(), 1);
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
          assert.equal(overflow, false, `${variant}/${device}/${screen}: horizontal overflow`);
          await page.screenshot({ path: path.join(screenshots, `${variant}-${screen}-${device}.png`), fullPage: true });
        }
        await page.goto(`http://127.0.0.1:5187/${variant}.html?screen=reader`, { waitUntil: 'networkidle' });
        const font = page.locator('[data-action="font"]:visible').first();
        await font.click();
        assert.equal(await font.getAttribute('aria-pressed'), 'true');
        const mapButton = page.locator('[data-action="map"]:visible').first();
        await mapButton.click();
        const map = page.locator('[data-route-map]:visible');
        if (await map.count()) {
          await page.keyboard.press('Escape');
          assert.equal(await page.locator('[data-route-map]:visible').count(), 0, 'Escape closes map');
        }
        const choice = page.locator('[data-screen="reader"] [data-choice="stay"]');
        await choice.click();
        await page.locator('[data-screen="ending"]').waitFor({ state: 'visible' });
        assert.equal(await page.locator('[data-screen="ending"] [data-ending-title]').first().innerText(), '把话说完');
        await page.locator('[data-screen="ending"] [data-action="rewrite"]').first().click();
        await page.locator('dialog').waitFor({ state: 'visible' });
        await page.locator('dialog input[name="title"]').fill('我的另一个答案');
        await page.locator('dialog input[name="choice"]').fill('把信交给她');
        await page.locator('dialog textarea').fill('雨还在下，这一次你把信交给了她。');
        await page.locator('dialog button[type="submit"]').click();
        assert.equal(await page.locator('.prototype-draft-preview h3').innerText(), '我的另一个答案');
        await page.keyboard.press('Escape');
        assert.equal(await page.locator('dialog').isVisible(), false);
      }
      for (const width of [360, 768, 1024]) {
        await page.setViewportSize({ width, height: 844 });
        for (const choice of ['depart', 'stay', 'together']) {
          await page.goto(`http://127.0.0.1:5187/${variant}.html?screen=ending&choice=${choice}`);
          assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false, `${variant}/${width}/${choice}: ending overflow`);
        }
      }
      console.log(`PASS ${variant}: 3 screens × desktop/mobile, no overflow, choices and rewrite preview`);
    }
    await page.setViewportSize({ width: 1600, height: 1000 });
    await page.goto('http://127.0.0.1:5187/');
    for (const variant of variants) {
      await page.locator(`[data-variant="${variant}"]`).click();
      await page.locator('button[data-screen="reader"]').click();
      await page.locator('button[data-device="mobile"]').click();
      await page.frameLocator('iframe').locator('[data-screen="reader"]').waitFor({ state: 'visible' });
      await page.frameLocator('iframe').locator('[data-choice="stay"]').click();
      await page.waitForFunction(() => document.querySelector('button[data-screen="ending"]').getAttribute('aria-pressed') === 'true');
    }
    await page.locator('[data-variant="paper"]').click();
    await page.locator('button[data-screen="home"]').click();
    await page.locator('button[data-device="desktop"]').click();
    await page.frameLocator('iframe').locator('[data-screen="home"]').waitFor({ state: 'visible' });
    await page.screenshot({ path: path.join(screenshots, 'comparison-workbench.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false, 'Comparison shell: mobile horizontal overflow');
    if (variants.length === 3) {
      await page.setViewportSize({ width: 1800, height: 810 });
      await page.goto('http://127.0.0.1:5187/overview.html', { waitUntil: 'networkidle' });
      assert.equal(await page.locator('img').evaluateAll(images => images.every(img => img.complete && img.naturalWidth > 0)), true);
      await page.screenshot({ path: path.join(screenshots, 'three-directions.png'), fullPage: true });
    }
    assert.deepEqual(errors, [], 'No page JavaScript errors');
    console.log('PASS comparison shell, device modes and frame/page navigation sync');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
