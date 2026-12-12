// Production HTML/JS + actual Python WebAPI + temporary JsonStore, with no live messages.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

async function main() {
  const host = spawn(process.env.ANIME_TEST_PYTHON || 'python', ['-u', path.join(__dirname, 'management_hierarchy_host.py')], { windowsHide: true });
  const lines = createInterface({ input: host.stdout });
  const startup = new Promise((resolve, reject) => {
    lines.once('line', line => { try { resolve(JSON.parse(line)); } catch (error) { reject(error); } });
    host.once('error', reject);
    host.once('exit', code => reject(new Error(`Local API host exited: ${code}`)));
  });
  host.stderr.on('data', data => process.stderr.write(data));
  let browser;
  const errors = [], results = [];
  const output = process.env.ANIME_LAYOUT_OUTPUT;
  if (output) fs.mkdirSync(output, { recursive: true });
  try {
    const connection = await startup;
    console.log('Local production API and temporary store ready.');
    browser = await chromium.launch({ headless: true, ...(process.env.ANIME_BROWSER_EXECUTABLE ? { executablePath: process.env.ANIME_BROWSER_EXECUTABLE } : {}) });
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    page.setDefaultTimeout(10000);
    page.on('pageerror', error => errors.push(error.message));
    const control = async data => {
      const response = await page.request.post(connection.control + 'control', { data });
      assert.equal(response.status(), 200);
    };
    const state = async () => (await page.request.get(connection.control + 'state')).json();
    const select = async (label, value) => {
      await page.getByRole('button', { name: label, exact: true }).click();
      await page.getByRole('option', { name: value, exact: true }).click();
    };
    const save = async id => {
      const response = page.waitForResponse(r => r.url().endsWith('/api/preferences') && r.request().method() === 'POST');
      await page.locator(id).click();
      assert.equal((await response).status(), 200);
    };
    // A transition removed with a closed <details> may leave its old finished
    // promise pending. Poll the current animations instead, with a timeout.
    const settle = () => page.waitForFunction(() => document.getAnimations().every(animation => animation.playState !== 'running'));
    await page.goto(connection.site);
    await page.locator('.anime-card').first().waitFor();
    await page.locator('.r5-source-details > summary').click();
    assert.equal(await page.locator('#source-status .src-row').count(), 4, 'all TV and movie sources must be rendered');
    const states = await page.locator('.src-state').allTextContents();
    assert.deepEqual(states.map(value => value.trim()), ['正常', '暂无数据', '失败', '部分成功']);
    assert.match(await page.locator('.src-heading').innerText(), /1 个来源正常.*2 项需关注/s);
    assert.match(await page.locator('.src-movie-group').innerText(), /147/);
    await page.locator('.src-issue > summary').first().click();
    assert.match(await page.locator('.src-error-description').first().innerText(), /服务暂时不可用.*HTTP 503/);
    assert.doesNotMatch(await page.locator('.src-error-description').first().innerText(), /<img src=x/);
    assert.equal(await page.locator('.src-raw-error').first().getAttribute('open'), null);
    await page.locator('.src-raw-error > summary').first().click();
    assert.match(await page.locator('.src-raw-error pre').first().innerText(), /<img src=x/);
    assert.equal(await page.locator('#source-status img').count(), 0, 'upstream error must be escaped');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('.r5-source-details').getAttribute('open'), null);
    assert.equal(await page.locator('.r5-source-details > summary').evaluate(el => el === document.activeElement), true);
    results.push('source statuses, complete counts, escaped error details and Escape/focus');
    console.log('Verified source states and error details.');

    await page.locator('#show-settings').click();
    for (let i = 0; i < 5; i++) {
      await page.locator('.r5-settings-tab').nth(i).click();
      assert.equal(await page.locator('.r5-settings-body > :visible').count(), 1);
      assert.equal(await page.locator('.r5-settings-tab[aria-current=true]').count(), 1);
    }
    await page.locator('.r5-settings-tab').first().click();
    await select('显示与推送时间', '日本时间');
    await save('#save-preferences');
    await control({ reload_store: true });
    await page.reload();
    await page.locator('#show-settings').click();
    assert.equal(await page.locator('#display-timezone').inputValue(), 'Asia/Tokyo');
    assert.equal((await state()).preferences.display_timezone, 'Asia/Tokyo');
    results.push('five settings categories and settings save/read-back from disk');
    console.log('Verified settings persistence.');

    await page.locator('#show-messages').click();
    assert.equal(await page.locator('.r5-template-item').count(), 22);
    for (const button of await page.locator('.r5-template-item').all()) {
      await button.click();
      const key = await button.getAttribute('data-template-key');
      assert.equal(await page.locator('.r5-active-template textarea').getAttribute('data-template-key'), key);
      assert.equal(await button.getAttribute('aria-current'), 'true');
      const variables = await page.locator('.r5-variables-aside .variable-chip').all();
      for (const variable of variables) assert.equal(await variable.getAttribute('data-template-key'), key);
    }
    const chooseTemplate = key => page.locator(`.r5-template-item[data-template-key="${key}"]`).click();
    await chooseTemplate('reminder_lead');
    let editor = page.locator('.r5-active-template textarea');
    await editor.fill('第一份正文');
    await editor.focus();
    await page.locator('.r5-variables-aside [data-variable="{title}"]').click();
    assert.equal(await editor.inputValue(), '第一份正文{title}');
    await chooseTemplate('test_message');
    await page.locator('.r5-active-template textarea').fill('第二份正文');
    await chooseTemplate('reminder_lead');
    assert.equal(await editor.inputValue(), '第一份正文{title}');
    await save('#save-message-templates');
    await control({ reload_store: true });
    await page.reload();
    await page.locator('#show-messages').click();
    await chooseTemplate('reminder_lead');
    assert.equal(await page.locator('.r5-active-template textarea').inputValue(), '第一份正文{title}');
    await chooseTemplate('test_message');
    assert.equal(await page.locator('.r5-active-template textarea').inputValue(), '第二份正文');
    await page.locator('.r5-active-template .reset-template').click();
    assert.notEqual(await page.locator('.r5-active-template textarea').inputValue(), '第二份正文');
    await page.locator('.r5-active-template textarea').fill('保存失败后应保留的草稿');
    await page.route('**/api/preferences', route => route.request().method() === 'POST'
      ? route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ error: '本地受控保存失败' }) }) : route.continue());
    await page.locator('#save-message-templates').click();
    await page.waitForFunction(() => document.querySelector('#save-status').textContent.includes('失败'));
    assert.equal(await page.locator('.r5-active-template textarea').inputValue(), '保存失败后应保留的草稿');
    assert.equal((await state()).preferences.message_templates.test_message, '第二份正文');
    await page.unroute('**/api/preferences');
    await save('#save-message-templates');
    results.push('22 templates, variable targets, unsaved edits, reset, persistence and failed-save draft retention');
    console.log('Verified all templates and save-failure behavior.');

    for (const theme of ['dark', 'light']) {
      if (await page.locator('html').getAttribute('data-theme') !== theme) await page.locator('#toggle-theme').click();
      for (const width of [1440, 834, 390, 360]) {
        await page.setViewportSize({ width, height: 900 });
        for (const view of ['settings', 'messages', 'catalog']) {
          console.log(`Checking ${theme}/${width}/${view}`);
          await page.locator(`#show-${view}`).click();
          if (view === 'catalog') {
            await page.locator('.r5-source-details > summary').click();
            await page.locator('#source-status').waitFor({ state: 'visible' });
            const box = await page.locator('#source-status').boundingBox();
            assert.ok(box.x >= -1 && box.x + box.width <= width + 1 && box.y >= -1 && box.y + box.height <= 901, JSON.stringify({ width, box }));
            if (output && [1440, 390].includes(width)) await page.screenshot({ path: path.join(output, `sources-${theme}-${width}.png`) });
            await page.locator('.src-close').click();
          } else if (view === 'messages') {
            assert.equal(await page.locator('.r5-template-directory').isVisible(), true);
            await chooseTemplate('command_usage');
            const position = await page.locator('.r5-template-item[aria-current=true]').evaluate(el => {
              const a = el.getBoundingClientRect(), b = el.closest('nav').getBoundingClientRect();
              return { top: a.top >= b.top, bottom: a.bottom <= b.bottom };
            });
            assert.deepEqual(position, { top: true, bottom: true });
          }
          await settle();
          assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `${theme}/${width}/${view}`);
          if (output && [1440, 390].includes(width)) {
            if (view === 'messages') await chooseTemplate('reminder_lead');
            await page.evaluate(() => window.scrollTo(0, 0));
            await page.screenshot({ path: path.join(output, `${view}-${theme}-${width}.png`) });
          }
        }
      }
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    if (await page.locator('html').getAttribute('data-theme') !== 'dark') await page.locator('#toggle-theme').click();
    for (const [status, count, label] of [['ok', 221, '正常'], ['empty', 0, '暂无数据']]) {
      await control({ source_status: { bangumi: { status: 'ok', count: 293 } }, movie_source_status: {
        bangumi: { status, count, error: '' },
      } });
      await page.reload();
      await page.locator('.r5-source-details > summary').click();
      assert.deepEqual(await page.locator('.src-state').allTextContents(), ['正常', label]);
      assert.equal(await page.locator('.src-attention-dot, .src-issue').count(), 0);
      if (output) await page.screenshot({ path: path.join(output, `sources-${status}-dark-1440.png`) });
    }
    const monthlyError = '部分月份获取失败：2027-10：HTTP 503；2027-11：TimeoutError: request timeout';
    await control({ movie_source_status: { bangumi: { status: 'ok', count: 221, error: monthlyError } } });
    await page.reload();
    await page.locator('.r5-source-details > summary').click();
    assert.equal(await page.locator('.src-movie-group .src-state').innerText(), '部分成功');
    assert.equal(await page.locator('.src-attention-dot').count(), 1);
    await page.locator('.src-issue > summary').click();
    const description = await page.locator('.src-error-description').innerText();
    assert.match(description, /2027年10月、2027年11月/);
    assert.match(description, /请求超时/);
    assert.match(description, /服务暂时不可用.*HTTP 503/);
    if (output) await page.screenshot({ path: path.join(output, 'sources-partial-dark-1440.png') });
    await page.locator('.src-raw-error > summary').click();
    assert.equal(await page.locator('.src-raw-error pre').innerText(), monthlyError);
    await page.setViewportSize({ width: 360, height: 900 });
    await settle();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    const expandedBox = await page.locator('#source-status').boundingBox();
    assert.ok(expandedBox.x >= -1 && expandedBox.x + expandedBox.width <= 361, JSON.stringify(expandedBox));
    await page.locator('.src-raw-error pre').scrollIntoViewIfNeeded();
    const rawBox = await page.locator('.src-raw-error pre').boundingBox();
    assert.ok(rawBox.y >= expandedBox.y && rawBox.y + rawBox.height <= expandedBox.y + expandedBox.height + 1, JSON.stringify({ expandedBox, rawBox }));
    if (output) await page.screenshot({ path: path.join(output, 'sources-partial-raw-dark-360.png') });
    await control({ movie_source_status: { bangumi: { status: 'error', count: 0, error: 'HTTP 503' } } });
    await page.reload();
    await page.locator('.r5-source-details > summary').click();
    assert.equal(await page.locator('.src-movie-group .src-state').innerText(), '失败');
    assert.equal(await page.locator('.src-issue').count(), 1);
    results.push('empty months never warn, all-empty is no data, genuine failures stay partial/failed with Chinese reasons and expandable originals');
    const monthlyUrls = ['09', '10', '11', '12'].map(month => `https://raw.githubusercontent.com/bangumi-data/bangumi-data/master/data/items/2026/${month}.json`);
    const queryUrl = 'https://yuc.wiki/?year=2026&season=autumn';
    await control({ source_status: {
      bgmlist: { status: 'error', count: 0, error: 'monthly request failed', source_url: monthlyUrls.join(',') },
      yuc: { status: 'error', count: 0, error: 'request failed', source_url: queryUrl },
      bangumi: { status: 'error', count: 0, error: 'invalid source link', source_url: 'javascript:alert(1)' },
    }, movie_source_status: {} });
    await page.reload();
    await page.locator('.r5-source-details > summary').click();
    assert.deepEqual(await page.locator('.src-error-detail a').evaluateAll(links => links.map(link => link.href)), [...monthlyUrls, queryUrl]);
    results.push('separate bgmlist monthly links, intact query parameters and rejected unsafe URLs');
    await control({ source_status: { bangumi: { status: 'ok', count: 7 } }, movie_source_status: {} });
    await page.reload();
    await page.locator('.r5-source-details > summary').click();
    assert.equal(await page.locator('.src-row').count(), 1);
    assert.match(await page.locator('.src-count').innerText(), /7/);
    assert.equal(await page.locator('.src-attention-dot').count(), 0);
    await control({ source_status: {}, movie_source_status: {} });
    await page.reload();
    await page.locator('.r5-source-details > summary').click();
    assert.match(await page.locator('#source-status').innerText(), /尚未获取/);
    results.push('dark/light at 1440/834/390/360, scroll-to-selection, bounded source panel and live state updates');
    assert.deepEqual(errors, []);
    const report = { engine: 'Playwright', browser: browser.version(), results, errors };
    if (output) fs.writeFileSync(path.join(output, 'hierarchy-results.json'), JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report, null, 2));
  } catch (error) {
    console.error('Hierarchy check failed:', error);
    throw error;
  } finally {
    console.log('Closing test browser.');
    await browser?.close();
    console.log('Stopping local API host.');
    if (host.exitCode === null && host.signalCode === null) {
      const exited = once(host, 'exit');
      host.kill();
      await exited;
    }
    lines.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
