// Data tab, end to end. Boots the real backend offline on a temp folder with known test
// codes (port 8190 by default, never 8000, 8010 or 8011) and checks: the tab loads for all
// five people, Ishan sees a breakdown chart and Theo doesn't, moving the day 9 to 13 redraws
// a chart without a reload, and Customize adds, removes and re-draws a chart, and the layout
// survives a reload and goes back to the default on admin reset. The break dashboard: on day
// 13 the Break section is on top for Ishan with a split chart and for Theo without one, Home's
// banner links to it, day 12 hides it and day 13 shows the same build again. Saves screenshots.
//
//   npm run test:data        (needs: npm install, npx playwright install chromium)

import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { chromium } from 'playwright';

const ROOT = resolve(import.meta.dirname, '..', '..');
const PORT = Number(process.env.DATA_PORT || 8190);
const BASE = `http://127.0.0.1:${PORT}`;
const SHOTS = join(ROOT, 'test-results', 'e2e');
mkdirSync(SHOTS, { recursive: true });

const ROLES = ['rina', 'theo', 'ishan', 'dalia', 'peter'];
const CODES = Object.fromEntries([...ROLES, 'admin'].map((r) => [r, `e2e-data-${r}-5521`]));
const sha = (s) => createHash('sha256').update(s).digest('hex');
const hashes = Object.entries(CODES).map(([k, c]) => `${k}:${sha(c)}`).join(',');
const SPLIT_IDS = ['02_checkout_completion_by_app_version', '03_paused_versus_live_group', '04_where_buyers_quit'];

const storage = mkdtempSync(join(tmpdir(), 'cox-data-'));
const server = spawn(join(ROOT, '.venv/bin/uvicorn'), ['app.main:app', '--port', String(PORT)], {
  cwd: ROOT,
  env: { ...process.env, COX_PROVIDER: 'offline', COX_STORAGE: storage, COX_CODE_HASHES: hashes, PYTHONWARNINGS: 'ignore' },
  stdio: ['ignore', 'pipe', 'pipe'],
});
let serverLog = '';
server.stdout.on('data', (d) => (serverLog += d));
server.stderr.on('data', (d) => (serverLog += d));

const results = [];
const problems = [];
const expect = (cond, msg) => { if (!cond) throw new Error(msg); };

async function waitForServer() {
  for (let i = 0; i < 120; i++) {
    try { if ((await fetch(`${BASE}/health`)).ok) return; } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error('server did not start\n' + serverLog);
}

async function step(name, fn) {
  try { await fn(); results.push(['PASS', name]); }
  catch (e) { results.push(['FAIL', name, e.message.split('\n')[0]]); }
}

function watch(page, who) {
  page.on('pageerror', (e) => problems.push(`${who} pageerror: ${e.message}`));
  page.on('console', (m) => {
    if (m.type() === 'error' && !/status of 401/.test(m.text())) problems.push(`${who} console: ${m.text()}`);
  });
  page.on('response', (r) => { if (r.status() >= 500) problems.push(`${who} HTTP ${r.status()} ${r.url()}`); });
  page.on('dialog', (d) => { problems.push(`${who} dialog fired: ${d.type()}`); d.dismiss().catch(() => {}); });
}

async function signIn(page, code) {
  await page.goto(`${BASE}/app/`);
  await page.locator('form.join-form input[name="code"]').fill(code);
  await page.locator('form.join-form button[type="submit"]').click();
  await page.locator('#rail .navbtn').first().waitFor({ timeout: 8000 });
}

const setDay = (page, day) => page.evaluate(async (d) => {
  const r = await fetch('/day', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ day: d }) });
  if (!r.ok) throw new Error('day ' + r.status);
}, day);

// Every visible widget has finished loading (a chart, a table or a no-rows note).
async function openData(page) {
  await page.goto(`${BASE}/app/#data`);
  await page.locator('main [data-view="data"] [data-dwidget]').first().waitFor({ timeout: 8000 });
  await page.waitForFunction(() => {
    const cards = [...document.querySelectorAll('[data-dwidget]')];
    return cards.length && cards.every((c) => !c.querySelector('.loading'));
  }, null, { timeout: 8000 });
}

// The Data tab with its Break section finished (offline it's the saved queries).
async function openBreak(page) {
  await openData(page);
  await page.locator('[data-break][data-status="ready"]').waitFor({ timeout: 12000 });
  await page.waitForFunction(() => [...document.querySelectorAll('[data-bwidget]')].every((c) => !c.querySelector('.loading')), null, { timeout: 8000 });
}

const widgetIds = (page) => page.locator('[data-dwidget]').evaluateAll((els) => els.map((e) => e.dataset.dwidget));
const points = (page, id) => page.locator(`[data-dwidget="${id}"] [data-points]`).getAttribute('data-points');

let browser;
try {
  await waitForServer();
  browser = await chromium.launch({ headless: !process.env.HEADED });
  const pages = {};
  for (const r of ROLES) {
    const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
    pages[r] = await ctx.newPage();
    watch(pages[r], r);
  }

  await step('Five people sign in, each in their own browser', async () => {
    for (const r of ROLES) await signIn(pages[r], CODES[r]);
  });

  await step('The Data rail item sits after Home', async () => {
    const labels = await pages.rina.locator('#rail .navbtn').evaluateAll((els) => els.map((e) => e.getAttribute('aria-label')));
    expect(labels[0] === 'Home' && labels[1] === 'Data', `rail starts ${labels.slice(0, 3).join(', ')}`);
  });

  await step('Day 9: the Data tab loads for all five, tagged Simulated data', async () => {
    await setDay(pages.rina, 9);
    for (const r of ROLES) {
      const p = pages[r];
      await p.locator('#rail [data-nav="data"]').click();
      await openData(p);
      const ids = await widgetIds(p);
      // Theo's third default (09, reprices since the Nov 10 launch) is offered from day 10.
      expect(ids.length >= 2, `${r} has ${ids.length} charts`);
      const late = await p.locator('main [data-view="data"]').innerText();
      expect(!/rebate|paus|Nov (1\d|2\d|30)\b/i.test(late), `${r} sees a later event on day 9`);
      expect(await p.locator('.ph .chip', { hasText: 'Simulated data' }).isVisible(), `${r} has no Simulated data tag`);
      expect((await p.locator('.dw .err, .dw-empty', { hasText: /didn't|Breakdowns/ }).count()) === 0, `${r} has a chart that failed`);
    }
  });

  await step('Ishan sees a breakdown chart; Theo, Rina and Dalia never do', async () => {
    expect((await pages.ishan.locator('[data-dwidget][data-split="true"]').count()) > 0, 'Ishan has no split chart');
    expect((await pages.peter.locator('[data-dwidget][data-split="true"]').count()) > 0, 'Peter has no split chart');
    for (const r of ['theo', 'rina', 'dalia']) {
      const p = pages[r];
      expect((await p.locator('[data-dwidget][data-split="true"]').count()) === 0, `${r} has a split chart`);
      await p.locator('[data-dw-customize]').click();
      const offered = await p.locator('[data-dw-add-select] option').evaluateAll((els) => els.map((e) => e.value));
      expect(!offered.some((id) => SPLIT_IDS.includes(id)), `${r} is offered a split query`);
      const cols = await p.locator('[data-dt-tables] .dt-cols').allInnerTexts();
      expect(!cols.join(' ').match(/\b(app_version|fee_group|abandoned_step|platform)\b/), `${r} sees a split column`);
      await p.locator('[data-dw-customize]').click();
    }
    // Through the browser's cookies but not its console: a 403 here is the point.
    const status = (await pages.theo.request.get(`${BASE}/data/query/${SPLIT_IDS[0]}`)).status();
    expect(status === 403, `Theo got ${status} for a split query`);
  });

  await step('Moving the day 9 to 13 redraws a chart without a reload', async () => {
    const p = pages.theo;
    await openData(p);
    expect((await points(p, '07_break_alert')) === '9', `day 9 chart has ${await points(p, '07_break_alert')} points`);
    await p.evaluate(() => { window.__noReload = 'same page'; });
    await setDay(pages.rina, 13);
    await p.waitForFunction(() => document.querySelector('[data-dwidget="07_break_alert"] [data-points]')?.dataset.points === '13', null, { timeout: 12000 });
    expect((await p.evaluate(() => window.__noReload)) === 'same page', 'the page reloaded');
    expect(/Nov 13/.test(await p.locator('.ph .sub').innerText()), 'the header did not follow the day');
  });

  const SIZES = { '1360': { width: 1360, height: 900 }, '390': { width: 390, height: 844 } };
  await step('Screenshots: Data (Ishan, Theo) on day 13 at 1360 and 390, light and dark, no sideways scroll', async () => {
    for (const scheme of ['light', 'dark']) {
      for (const [w, sz] of Object.entries(SIZES)) {
        for (const who of ['ishan', 'theo']) {
          const p = pages[who];
          await p.emulateMedia({ colorScheme: scheme });
          await p.setViewportSize(sz);
          await openData(p);
          await p.waitForTimeout(400);
          await p.screenshot({ path: join(SHOTS, `data-${who}-${w}-${scheme}.png`), fullPage: true });
          const wide = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
          expect(wide <= 1, `${who} at ${w}px ${scheme} scrolls sideways by ${wide}px`);
        }
      }
    }
    for (const who of ['ishan', 'theo']) {
      await pages[who].emulateMedia({ colorScheme: 'light' });
      await pages[who].setViewportSize(SIZES['1360']);
    }
  });

  await step('Day 13: the Break section is on top, with a split chart for Ishan and none for Theo', async () => {
    for (const who of ['ishan', 'theo']) await openBreak(pages[who]);
    const ishan = pages.ishan;
    const theo = pages.theo;
    expect((await ishan.locator('[data-break] [data-bwidget][data-split="true"]').count()) > 0, 'Ishan has no split chart in the Break section');
    const theoCards = await theo.locator('[data-break] [data-bwidget]').count();
    expect(theoCards > 0, 'Theo has no break charts');
    expect((await theo.locator('[data-break] [data-bwidget][data-split="true"]').count()) === 0, 'Theo has a split chart in the Break section');
    expect(!/app_version|abandoned_step/.test(await theo.locator('[data-break]').innerText()), 'Theo sees a breakdown column');
    // Offline, so the saved queries, said plainly, each with its SQL.
    expect((await theo.locator('[data-break] [data-bwidget] .chip', { hasText: 'Saved query' }).count()) === theoCards, 'a card does not say Saved query');
    expect((await theo.locator('[data-break] [data-bwidget] details.dw-sql').count()) === theoCards, 'a card has no SQL block');
    expect(/Offline/.test(await theo.locator('[data-break] .brk-note').innerText()), 'no offline note');
    const above = await theo.evaluate(() => !!(document.querySelector('[data-break]').compareDocumentPosition(document.querySelector('[data-dw-grid]')) & Node.DOCUMENT_POSITION_FOLLOWING));
    expect(above, 'the Break section is not above the charts');
    expect((await theo.locator('[data-bwidget="07_break_alert"] [data-points]').getAttribute('data-points')) === '13', 'the break chart runs past or short of the story day');
  });

  await step("Home's banner links to the Break section", async () => {
    const p = pages.theo;
    await p.goto(`${BASE}/app/#home`);
    await p.locator('.banner [data-break-link]').click();
    await p.locator('[data-break][data-status="ready"]').waitFor({ timeout: 12000 });
    expect(/#data/.test(p.url()), `went to ${p.url()}`);
  });

  await step('Screenshots: the Break section (Ishan, Theo) on day 13 at 1360, light and dark', async () => {
    for (const scheme of ['light', 'dark']) {
      for (const who of ['ishan', 'theo']) {
        const p = pages[who];
        await p.emulateMedia({ colorScheme: scheme });
        await p.setViewportSize(SIZES['1360']);
        await openBreak(p);
        await p.waitForTimeout(400);
        // A full-page capture clipped to the section, so the sticky top bar doesn't cover a tall one.
        const box = await p.locator('[data-break]').evaluate((e) => { const r = e.getBoundingClientRect(); return { x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height }; });
        await p.screenshot({ path: join(SHOTS, `break-${who}-1360-${scheme}.png`), fullPage: true, clip: box });
        const wide = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(wide <= 1, `${who} ${scheme} scrolls sideways by ${wide}px`);
      }
    }
    for (const who of ['ishan', 'theo']) await pages[who].emulateMedia({ colorScheme: 'light' });
  });

  await step('Day 12 hides the Break section; back on 13 it shows the same build', async () => {
    const p = pages.theo;
    await openBreak(p);
    const built = await p.locator('[data-break]').getAttribute('data-built');
    await p.evaluate(() => { window.__noReload = 'same page'; });
    await setDay(pages.rina, 12);
    await p.waitForFunction(() => /Nov 12/.test(document.querySelector('.ph .sub')?.textContent || '') && !document.querySelector('[data-break]'), null, { timeout: 12000 });
    await setDay(pages.rina, 13);
    await p.locator('[data-break][data-status="ready"]').waitFor({ timeout: 12000 });
    expect((await p.locator('[data-break]').getAttribute('data-built')) === built, 'the break dashboard was built again');
    expect((await p.evaluate(() => window.__noReload)) === 'same page', 'the page reloaded');
  });

  await step('Customize: add a chart, remove one, switch a chart type, and it all survives a reload', async () => {
    const p = pages.theo;
    await openData(p);
    const before = await widgetIds(p);
    expect(before.includes('05_tickets_by_topic') && !before.includes('11_refunds_by_reason'), `start ${before}`);
    await p.locator('[data-dw-customize]').click();
    await p.waitForTimeout(400);
    await p.screenshot({ path: join(SHOTS, 'data-theo-customize-1360-light.png'), fullPage: true });
    await p.setViewportSize(SIZES['390']);
    await p.waitForTimeout(400);
    await p.screenshot({ path: join(SHOTS, 'data-theo-customize-390-light.png'), fullPage: true });
    const wide = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(wide <= 1, `Customize at 390px scrolls sideways by ${wide}px`);
    await p.setViewportSize(SIZES['1360']);

    let saved = p.waitForResponse((r) => r.url().endsWith('/data/layout') && r.request().method() === 'PUT');
    await p.locator('[data-dw-add-select]').selectOption('11_refunds_by_reason');
    await p.locator('[data-dw-add]').click();
    expect((await saved).ok(), 'adding did not save');
    await p.locator('[data-dwidget="11_refunds_by_reason"] [data-points], [data-dwidget="11_refunds_by_reason"] .dw-empty').first().waitFor({ timeout: 8000 });

    saved = p.waitForResponse((r) => r.url().endsWith('/data/layout') && r.request().method() === 'PUT');
    await p.locator('[data-dwidget="05_tickets_by_topic"] [data-dw-remove]').click();
    expect((await saved).ok(), 'removing did not save');
    expect((await p.locator('[data-dwidget="05_tickets_by_topic"]').count()) === 0, 'the removed chart is still there');

    saved = p.waitForResponse((r) => r.url().endsWith('/data/layout') && r.request().method() === 'PUT');
    await p.locator('[data-dwidget="07_break_alert"] [data-dw-chart="table"]').click();
    expect((await saved).ok(), 'the chart switch did not save');
    expect((await p.locator('[data-dwidget="07_break_alert"]').getAttribute('data-chart')) === 'table', 'chart did not switch');
    expect((await p.locator('[data-dwidget="07_break_alert"] table').count()) === 1, 'no table drawn');

    saved = p.waitForResponse((r) => r.url().endsWith('/data/layout') && r.request().method() === 'PUT');
    await p.locator('[data-dwidget="11_refunds_by_reason"] [data-dw-move="-1"]').click();
    expect((await saved).ok(), 'moving did not save');

    const after = await widgetIds(p);
    await p.reload();
    await openData(p);
    const reloaded = await widgetIds(p);
    expect(JSON.stringify(reloaded) === JSON.stringify(after), `after reload ${reloaded} vs ${after}`);
    expect(reloaded.includes('11_refunds_by_reason') && !reloaded.includes('05_tickets_by_topic'), `reloaded ${reloaded}`);
    expect(reloaded.indexOf('11_refunds_by_reason') === reloaded.length - 2, 'the move did not stick');
    expect((await p.locator('[data-dwidget="07_break_alert"]').getAttribute('data-chart')) === 'table', 'chart type did not stick');
    await p.waitForTimeout(400);
    await p.screenshot({ path: join(SHOTS, 'data-theo-customized-1360-light.png'), fullPage: true });
  });

  await step('Admin reset brings the default layout back', async () => {
    const ctx = await browser.newContext();
    const admin = await ctx.newPage();
    watch(admin, 'admin');
    await signIn(admin, CODES.admin);
    const status = await admin.evaluate(async () => (await fetch('/admin/reset', { method: 'POST' })).status);
    expect(status === 200, `reset ${status}`);
    await admin.goto(`${BASE}/app/#data`);
    await admin.locator('main [data-view="data"] .empty').waitFor({ timeout: 8000 });
    // Theo's page is still open: the reset changes the scope key, so it reads everything again.
    const p = pages.theo;
    await p.evaluate(() => { window.__noReload = 'same page'; });
    await p.waitForFunction(() => !!document.querySelector('[data-dwidget="05_tickets_by_topic"]'), null, { timeout: 12000 });
    expect((await p.evaluate(() => window.__noReload)) === 'same page', 'the page reloaded');
    const ids = await widgetIds(p);
    expect(ids.includes('05_tickets_by_topic') && !ids.includes('11_refunds_by_reason'), `after reset ${ids}`);
    expect((await p.locator('[data-dwidget="07_break_alert"]').getAttribute('data-chart')) === 'line', 'chart type not reset');
    await ctx.close();
  });

  await step('no page errors, console errors, 5xx or dialogs', async () => {
    if (problems.length) throw new Error(problems.join(' | '));
  });
} catch (e) {
  results.push(['FAIL', 'setup', e.message]);
} finally {
  await browser?.close();
  server.kill();
}

for (const [s, name, why] of results) console.log(`${s}  ${name}${why ? `\n      ${why}` : ''}`);
if (problems.length) console.log('\nProblems seen:\n  ' + problems.join('\n  '));
console.log(`\nScreenshots: ${SHOTS}`);
const failed = results.filter((r) => r[0] === 'FAIL').length;
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
