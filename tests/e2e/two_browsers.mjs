// Two people, two browsers, one team room. Boots the real backend offline on a temp
// folder with known test codes (port 8198 by default, never 8000 or 8010), signs
// Theo in one browser context and Peter in another, and checks what the audience
// watches: a message reaches the other person within 4 seconds, an un-shared
// source hides the answer for both and re-sharing brings it back, and HTML in a
// message shows as text. Also saves Team and Personal screenshots.
//
//   npm run test:two-browsers        (needs: npm install, npx playwright install chromium)
//   HEADED=1 npm run test:two-browsers

import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { chromium } from 'playwright';

const ROOT = resolve(import.meta.dirname, '..', '..');
const PORT = Number(process.env.TWO_PORT || 8198);
const BASE = `http://127.0.0.1:${PORT}`;
const SHOTS = join(ROOT, 'test-results', 'e2e');
mkdirSync(SHOTS, { recursive: true });

const HIDDEN = 'Hidden: a source was un-shared';
const QUESTION = 'What did the fee model assume about conversion?';
const ANSWER_BIT = 'holds conversion flat';   // a sentence from Peter's fee model narrative
const COLLECTION = 'fin-fee-model';             // Peter's, Private at the start
const XSS = '<img src=x onerror=alert(1)>';

// Known test codes. The server only ever sees their hashes.
const CODES = { theo: 'e2e-two-theo-5170', peter: 'e2e-two-peter-2264' };
const sha = (s) => createHash('sha256').update(s).digest('hex');
const hashes = Object.entries(CODES).map(([k, c]) => `${k}:${sha(c)}`).join(',');

const storage = mkdtempSync(join(tmpdir(), 'cox-two-'));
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
  // A 401 before joining is expected; Chrome logs it as a console error.
  page.on('console', (m) => {
    if (m.type() === 'error' && !/status of 401/.test(m.text())) problems.push(`${who} console: ${m.text()}`);
  });
  page.on('response', (r) => { if (r.status() >= 500) problems.push(`${who} HTTP ${r.status()} ${r.url()}`); });
  page.on('dialog', (d) => { problems.push(`${who} dialog fired: ${d.type()} ${d.message()}`); d.dismiss().catch(() => {}); });
}

async function signIn(page, code) {
  await page.goto(`${BASE}/app/`);
  await page.locator('form.join-form input[name="code"]').fill(code);
  await page.locator('form.join-form button[type="submit"]').click();
  await page.locator('#rail .navbtn').first().waitFor({ timeout: 8000 });
}

async function open(page, view) {
  await page.goto(`${BASE}/app/#${view}`);
  await page.locator(`main [data-view="${view}"]`).waitFor();
}

async function say(page, text) {
  const box = page.locator('[data-composer] textarea');
  await box.fill(text);
  await box.press('Enter');
}

async function setLevel(page, level) {
  const row = page.locator(`[data-collection-row="${COLLECTION}"]`);
  await row.locator(`[data-level="${level}"]`).click();
  await row.locator(`[data-level="${level}"][aria-pressed="true"]`).waitFor({ timeout: 5000 });
}

let browser;
try {
  await waitForServer();
  browser = await chromium.launch({ headless: !process.env.HEADED });
  const size = { width: 1360, height: 900 };
  const ctxTheo = await browser.newContext({ viewport: size });
  const ctxPeter = await browser.newContext({ viewport: size });
  const theo = await ctxTheo.newPage();
  const peter = await ctxPeter.newPage();
  watch(theo, 'theo');
  watch(peter, 'peter');
  let peterAccess;
  let answerId;

  await step('Two people sign in, each in their own browser, and open the team room', async () => {
    await signIn(theo, CODES.theo);
    await signIn(peter, CODES.peter);
    await open(theo, 'team');
    await open(peter, 'team');
    await theo.locator('[data-composer] textarea').waitFor();
    await theo.locator('.who-list li.is-you', { hasText: 'Theo Marlowe' }).waitFor();
    await peter.locator('.who-list li.is-you', { hasText: 'Peter Lindqvist' }).waitFor();
    expect((await theo.locator('.who-list li').count()) === 5, "Who's here should list the five people");
    expect(/@Co-X/.test(await theo.locator('.composer-hint').innerText()), 'the composer should say @Co-X asks Co-X');
  });

  await step("A message from one person shows up in the other's browser within 4 seconds", async () => {
    const text = 'Morning, checking the fee numbers before standup';
    await say(theo, text);
    await theo.locator('article.msg-person .say', { hasText: text }).waitFor({ timeout: 4000 });
    const t0 = Date.now();
    await peter.locator('article.msg-person .say', { hasText: text }).waitFor({ timeout: 4000 });
    const ms = Date.now() - t0;
    expect(ms <= 4000, `took ${ms} ms`);
    // A team message without @Co-X gets no reply.
    await theo.waitForTimeout(500);
    expect((await theo.locator('article.msg-cox').count()) === 0, 'Co-X answered a message that did not mention it');
  });

  await step('Peter shares his fee model on Access, Theo asks @Co-X, and both see the answer', async () => {
    peterAccess = await ctxPeter.newPage();
    watch(peterAccess, 'peter-access');
    await open(peterAccess, 'access');
    await setLevel(peterAccess, 'team');
    await peter.locator('[data-side-sources]', { hasText: 'Data and Finance: fee model' }).waitFor({ timeout: 6000 });
    await say(theo, `@Co-X ${QUESTION}`);
    for (const page of [theo, peter]) {
      await page.locator('article.msg-cox[data-status="done"] .brief', { hasText: ANSWER_BIT }).waitFor({ timeout: 20000 });
    }
    answerId = await theo.locator('article.msg-cox[data-status="done"]', { hasText: ANSWER_BIT }).last().getAttribute('data-msg');
    expect(answerId, 'the answer should carry its message id');
    const strip = await peter.locator(`[data-msg="${answerId}"] .ctxused`).innerText();
    expect(/Peter Lindqvist/.test(strip) && /pins?/.test(strip) && /messages?/.test(strip), `Context used strip: ${strip}`);
    expect((await peter.locator(`[data-msg="${answerId}"] .cites [data-chunk][data-room="team"]`).count()) > 0, 'cited sources should open in the team room');
  });

  await step('Peter pins the answer as a Fact and Theo sees the pin', async () => {
    const node = peter.locator(`[data-msg="${answerId}"]`);
    await node.locator('details.pinmenu > summary').click();
    await node.locator('[data-pin-kind="fact"]').click();
    await peter.locator('.pin-list .pin-item', { hasText: ANSWER_BIT }).waitFor({ timeout: 4000 });
    await theo.locator('.pin-list .pin-item', { hasText: ANSWER_BIT }).waitFor({ timeout: 4000 });
  });

  await step('Peter un-shares the collection: the answer shows "Hidden: a source was un-shared" in both browsers', async () => {
    await setLevel(peterAccess, 'private');
    for (const page of [theo, peter]) {
      const node = page.locator(`[data-msg="${answerId}"]`);
      await node.locator('.hidden-note', { hasText: HIDDEN }).waitFor({ timeout: 6000 });
      expect(!(await node.innerText()).includes(ANSWER_BIT), 'hidden answer still shows its text');
      expect((await node.locator('details.pinmenu').count()) === 0, 'a hidden answer should not be pinnable');
      await page.waitForFunction((bit) => !document.querySelector('.pin-list')?.innerText.includes(bit), ANSWER_BIT, { timeout: 4000 });
    }
    expect(!(await theo.locator('main').innerText()).includes(ANSWER_BIT), 'the answer text is still somewhere on the page');
    await theo.screenshot({ path: join(SHOTS, 'team-hidden-1360-light.png') });
  });

  await step('Re-sharing brings the answer and its pin back in both browsers', async () => {
    await setLevel(peterAccess, 'team');
    for (const page of [theo, peter]) {
      await page.locator(`[data-msg="${answerId}"] .brief`, { hasText: ANSWER_BIT }).waitFor({ timeout: 6000 });
      await page.locator('.pin-list .pin-item', { hasText: ANSWER_BIT }).waitFor({ timeout: 4000 });
      // The restored answer gets its source chips back too, without leaving the room.
      await page.locator(`[data-msg="${answerId}"] .cites [data-chunk]`).first().waitFor({ timeout: 6000 });
    }
  });

  await step('HTML in a message shows as text, and no dialog fires', async () => {
    await say(theo, XSS);
    for (const page of [theo, peter]) {
      const bubble = page.locator('article.msg-person .say').filter({ hasText: XSS });
      await bubble.waitFor({ timeout: 4000 });
      expect((await bubble.innerText()).trim() === XSS, `shown as: ${await bubble.innerText()}`);
      expect((await page.locator('[data-thread] img').count()) === 0, 'an <img> made it into the thread');
    }
    await theo.waitForTimeout(500);
    expect(!problems.some((p) => /dialog fired/.test(p)), 'a dialog fired');
  });

  await step('In a personal room Co-X answers without @Co-X, and Share to team posts it', async () => {
    await open(theo, 'personal');
    await say(theo, QUESTION);
    await theo.locator('article.msg-cox[data-status="done"] .brief', { hasText: ANSWER_BIT }).waitFor({ timeout: 20000 });
    await theo.locator('article.msg-cox [data-msg-act="share"]').last().click();
    await theo.locator('#drawer .share-preview', { hasText: ANSWER_BIT }).waitFor({ timeout: 4000 });
    await theo.locator('#drawer [data-share-confirm]').click();
    await theo.locator('#toast', { hasText: 'Posted to the team room.' }).waitFor({ timeout: 4000 });
    await peter.locator('article.msg-share .say', { hasText: ANSWER_BIT }).waitFor({ timeout: 4000 });
  });

  await step('Polling stops when the tab is hidden and starts again when it shows', async () => {
    const reads = [];
    const onReq = (r) => { if (/\/rooms\/team\/messages/.test(r.url())) reads.push(Date.now()); };
    await peter.evaluate(() => {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await peter.waitForTimeout(300);     // let a read already in flight finish
    peter.on('request', onReq);
    await peter.waitForTimeout(4500);
    expect(reads.length === 0, `polled ${reads.length} times while hidden`);
    await peter.evaluate(() => {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await peter.waitForTimeout(1000);
    peter.off('request', onReq);
    expect(reads.length >= 1, 'did not poll again once visible');
  });

  const SIZES = { '1360': { width: 1360, height: 900 }, '390': { width: 390, height: 844 } };
  await step('Team and Personal at 1360 and 390, light and dark, with no sideways scroll', async () => {
    for (const scheme of ['light', 'dark']) {
      await theo.emulateMedia({ colorScheme: scheme });
      for (const [w, sz] of Object.entries(SIZES)) {
        await theo.setViewportSize(sz);
        for (const view of ['team', 'personal']) {
          await open(theo, view);
          await theo.locator('[data-thread] article.msg').first().waitFor({ timeout: 8000 });
          await theo.waitForFunction(() => !document.querySelector('[data-side-sources] .loading'), null, { timeout: 8000 });
          await theo.waitForTimeout(400);
          await theo.screenshot({ path: join(SHOTS, `${view}-${w}-${scheme}.png`), fullPage: true });
          const wide = await theo.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
          expect(wide <= 1, `${view} at ${w}px ${scheme} scrolls sideways by ${wide}px`);
        }
      }
    }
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
