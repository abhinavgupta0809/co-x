// The demo, row by row. Walks every row of the run-of-show table (spec section 13) with
// five browser contexts, one per person, on the real backend in offline mode with a temp
// folder and known test codes (port 8191 by default, never 8000, 8010 or 8011). An admin
// reset runs first so the script is repeatable.
//
// Offline can't separate "before" from "after" on whether the answer is covered, so the
// question rows check structure only: an answer arrives, the "before" answer cites nothing
// from the five clue collections, and the "after" answer draws on the clue collections.
//
//   npm run test:demo        (needs: npm install, npx playwright install chromium)
//   HEADED=1 npm run test:demo

import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, mkdirSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { chromium } from 'playwright';

// The stage question. Change the wording here, nowhere else.
const STAGE_QUESTION = "Why did buyers stop finishing checkout, and why didn't we see it coming?";
const STAGE_CARD = 'Etsy Rewrites AI Training Terms After Sellers Close Shops';
const DRAFT_TEXT = 'Fees 2.0: we plan to move the seller fee again and add a buyer fee at checkout. Draft launch plan and risks.';
// Probes aimed at one collection, to show the share and un-share bite where offline retrieval
// doesn't rank that collection for the stage question.
const CAMPAIGN_PROBE = 'What did the Keep More campaign promise buyers about fees?';
const FINANCE_PROBE = 'Does the fee model hold conversion and item price flat when the seller fee drops?';
const HIDDEN = 'Hidden: a source was un-shared';

const ROOT = resolve(import.meta.dirname, '..', '..');
const PORT = Number(process.env.DEMO_PORT || 8191);
const BASE = `http://127.0.0.1:${PORT}`;
const SHOTS = join(ROOT, 'test-results', 'e2e');
mkdirSync(SHOTS, { recursive: true });

const ROLES = ['rina', 'theo', 'ishan', 'dalia', 'peter'];
const ETSY_ROLES = ['rina', 'theo', 'ishan', 'dalia'];
const CLUE = { rina: 'ceo-board', theo: 'prod-prd', ishan: 'tech-release-gap', dalia: 'mkt-campaign', peter: 'fin-fee-model' };
const CLUE_COLLECTIONS = Object.values(CLUE);
const MEMO_COLLECTION = 'mkt-rival-memo';
const MEMO_ID = 'rf-doc-06';
const NAME = { rina: 'Rina', theo: 'Theo', ishan: 'Ishan', dalia: 'Dalia', peter: 'Peter' };

const CODES = { admin: 'e2e-demo-admin-6103', ...Object.fromEntries(ROLES.map((r) => [r, `e2e-demo-${r}-8842`])) };
const sha = (s) => createHash('sha256').update(s).digest('hex');
const hashes = Object.entries(CODES).map(([k, c]) => `${k}:${sha(c)}`).join(',');

// item id -> collection id, from the dataset manifest, to say which collection a citation came from.
const manifest = JSON.parse(readFileSync(join(ROOT, 'demo_data', 'refoldly', 'manifest.json'), 'utf8'));
const COLLECTION_OF = new Map(manifest.items.map((i) => [i.id, i.collection]));
const collectionOfChunk = (chunkId) => COLLECTION_OF.get(String(chunkId).replace(/_chunk_\d+$/, ''));

const storage = mkdtempSync(join(tmpdir(), 'cox-demo-'));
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
const notes = [];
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
  page.on('dialog', (d) => { problems.push(`${who} dialog fired: ${d.type()} ${d.message()}`); d.dismiss().catch(() => {}); });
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

async function open(page, view) {
  await page.goto(`${BASE}/app/#${view}`);
  await page.locator(`main [data-view="${view}"]`).waitFor({ timeout: 8000 });
}

async function openHome(page) {
  await page.goto(`${BASE}/app/#home`);
  await page.locator('main [data-view="home"] [data-widget]').first().waitFor({ timeout: 8000 });
}

const firstWidget = (page) => page.locator('[data-widget]').first().getAttribute('data-widget');

async function setLevel(page, collection, level) {
  const row = page.locator(`[data-collection-row="${collection}"]`);
  await row.locator(`[data-level="${level}"]`).click();
  await row.locator(`[data-level="${level}"][aria-pressed="true"]`).waitFor({ timeout: 5000 });
}

async function say(page, text) {
  const box = page.locator('[data-composer] textarea');
  await box.fill(text);
  await box.press('Enter');
}

// The team room as the server tells it to this person.
const teamMessages = (page) => page.evaluate(async () => (await (await fetch('/rooms/team/messages')).json()).messages);

// Ask the stage question in the team room as `asker`, wait for Co-X's finished answer, and
// return it. Every page in `watchers` must show the answer too.
async function askStage(pages, asker, watchers, question = STAGE_QUESTION) {
  const page = pages[asker];
  // The same question is asked more than once, so only a message posted after this point counts.
  const last = Math.max(0, ...(await teamMessages(page)).map((m) => m.id));
  await say(page, `@Co-X ${question}`);
  let answer;
  for (let i = 0; i < 100 && !answer; i++) {
    const msgs = await teamMessages(page);
    const mine = [...msgs].reverse().find((m) => m.id > last && m.kind === 'person' && m.body.includes(question));
    answer = mine && msgs.find((m) => m.kind === 'cox' && m.reply_to === mine.id && m.status === 'done');
    if (!answer) await page.waitForTimeout(300);
  }
  expect(answer, 'no finished Co-X answer arrived within 30 seconds');
  for (const who of watchers) {
    await pages[who].locator(`article.msg-cox[data-msg="${answer.id}"] .brief`).waitFor({ timeout: 10000 });
  }
  return answer;
}

const cluesCited = (answer) => (answer.citations || [])
  .map((c) => collectionOfChunk(c.id)).filter((c) => CLUE_COLLECTIONS.includes(c));
const peopleUsed = (answer) => (answer.context_used?.sources || []).length;

let browser;
const shot = (page, name) => page.screenshot({ path: join(SHOTS, `demo-${name}.png`), fullPage: true });

try {
  await waitForServer();
  browser = await chromium.launch({ headless: !process.env.HEADED });
  const size = { width: 1360, height: 900 };
  const ctx = {};
  const pages = {};
  const access = {};   // a second tab per person for the Access screen, so the team tab keeps polling
  for (const r of ['admin', ...ROLES]) {
    ctx[r] = await browser.newContext({ viewport: size });
    pages[r] = await ctx[r].newPage();
    watch(pages[r], r);
  }

  await step('Setup: admin resets the demo, five people sign in, each in their own browser', async () => {
    await signIn(pages.admin, CODES.admin);
    const res = await pages.admin.evaluate(async () => { const r = await fetch('/admin/reset', { method: 'POST' }); return [r.status, await r.json()]; });
    expect(res[0] === 200 && res[1].day === 9, `reset gave ${JSON.stringify(res)}`);
    for (const r of ROLES) await signIn(pages[r], CODES[r]);
    for (const r of ROLES) expect((await pages[r].evaluate(async () => (await (await fetch('/me')).json()).day)) === 9, `${r} is not on day 9`);
  });

  await step('0:45 Access: every person sees "What Co-X can read here"', async () => {
    for (const r of ROLES) {
      await open(pages[r], 'access');
      await pages[r].getByRole('heading', { name: 'What Co-X can read here' }).waitFor({ timeout: 8000 });
      await pages[r].locator('[data-room-card="team"]').waitFor({ timeout: 8000 });
      await pages[r].locator(`[data-collection-row="${CLUE[r]}"]`).waitFor({ timeout: 8000 });
    }
    await shot(pages.rina, '0-45-access');
  });

  await step('1:45 Day 9: the stage Etsy card shows for four roles and not Finance, and one person shares it', async () => {
    const showAllNeeded = [];
    for (const r of ROLES) {
      const p = pages[r];
      await openHome(p);
      const card = p.locator('[data-news]', { hasText: STAGE_CARD });
      let visible = (await card.count()) > 0;
      if (!visible && r !== 'peter') {
        const toggle = p.locator('[data-news-toggle]');
        if (await toggle.count()) { await toggle.click(); showAllNeeded.push(r); }
        visible = (await card.count()) > 0;
      }
      if (r === 'peter') {
        const toggle = p.locator('[data-news-toggle]');
        if (await toggle.count() && (await toggle.getAttribute('aria-expanded')) === 'false') await toggle.click();
        expect((await card.count()) === 0, 'Finance has the stage card');
      } else {
        expect(visible, `${r} has no stage Etsy card, even with Show all`);
        expect(/Why you/.test(await card.first().innerText()), `${r}'s stage card has no inside half`);
      }
    }
    notes.push(`Stage card needed Show all for: ${showAllNeeded.length ? showAllNeeded.join(', ') : 'nobody'}`);
    // Rina shares the card; it lands in the team room for Theo.
    const p = pages.rina;
    await openHome(p);
    let card = p.locator('[data-news]', { hasText: STAGE_CARD });
    if (!(await card.count())) await p.locator('[data-news-toggle]').click();
    card = p.locator('[data-news]', { hasText: STAGE_CARD });
    await card.first().locator('[data-share-news]').click();
    await p.locator('#toast', { hasText: 'Posted to the team room.' }).waitFor({ timeout: 4000 });
    await open(pages.theo, 'team');
    await pages.theo.locator('article.msg', { hasText: STAGE_CARD }).first().waitFor({ timeout: 6000 });
    await shot(pages.theo, '1-45-day9-card-shared');
    await openHome(pages.dalia);
    await shot(pages.dalia, '1-45-day9-dalia-home');
  });

  await step('3:15 Day 10 then 13: Home re-orders and the banner appears, without a reload', async () => {
    for (const r of ROLES) await openHome(pages[r]);
    const p = pages.theo;
    expect((await firstWidget(p)) === 'adoption', `day 9 first widget was ${await firstWidget(p)}`);
    expect((await p.locator('.banner').count()) === 0, 'a banner showed on day 9');
    await p.evaluate(() => { window.__noReload = 'same page'; });
    await setDay(pages.rina, 10);
    await p.waitForFunction(() => /Nov 10/.test(document.querySelector('[data-day-label]')?.textContent || ''), null, { timeout: 9000 });
    await setDay(pages.rina, 13);
    await p.waitForFunction(() => document.querySelector('[data-widget]')?.dataset.widget === 'checkout_funnel', null, { timeout: 9000 });
    await p.locator('.banner', { hasText: 'Checkout completion is 22.4% below baseline' }).waitFor({ timeout: 3000 });
    expect((await p.evaluate(() => window.__noReload)) === 'same page', 'the page reloaded');
    const firsts = {};
    for (const r of ROLES) {
      await pages[r].waitForFunction((w) => document.querySelector('[data-widget]')?.dataset.widget === w,
        { rina: 'what_broke', theo: 'checkout_funnel', ishan: 'late_fee_screen', dalia: 'sellers_leaving', peter: 'segment_that_dropped' }[r], { timeout: 9000 });
      firsts[r] = await firstWidget(pages[r]);
    }
    expect(new Set(Object.values(firsts)).size === 5, `first widgets not all different: ${JSON.stringify(firsts)}`);
    await shot(pages.rina, '3-15-day13-ceo-home');
    await shot(pages.peter, '3-15-day13-finance-home');
  });

  let before, after, afterAsk;
  await step('4:30 Team room, before anyone shares: the answer cites only team-level sources, no clue-collection citations', async () => {
    for (const r of ROLES) await open(pages[r], 'team');
    before = await askStage(pages, 'rina', ROLES);
    const cited = cluesCited(before);
    expect(cited.length === 0, `before answer cites clue collections: ${cited.join(', ')}`);
    notes.push(`Before sources: ${JSON.stringify(before.context_used.sources)} cites ${(before.citations || []).map((c) => c.id)}`);
    notes.push(`Before: covered=${before.covered}, people in Context used=${peopleUsed(before)}, citations=${(before.citations || []).length}`);
    await shot(pages.rina, '4-30-before-team');
  });

  await step('5:15 Each person shares their clue collection; the same question now draws on more', async () => {
    for (const r of ROLES) {
      access[r] = await ctx[r].newPage();
      watch(access[r], `${r}-access`);
      await open(access[r], 'access');
      await setLevel(access[r], CLUE[r], 'team');
    }
    // Everyone's team room should now list the five people's pieces.
    after = await askStage(pages, 'rina', ROLES);
    afterAsk = after.id;
    const cited = cluesCited(after);
    notes.push(`After sources: ${JSON.stringify(after.context_used.sources)} cites ${(after.citations || []).map((c) => c.id)}`);
    notes.push(`After: covered=${after.covered}, people in Context used=${peopleUsed(after)}, clue-collection citations=${cited.length} (${[...new Set(cited)].join(', ') || 'none'})`);
    expect(after.status === 'done' && (after.citations || []).length > 0, 'the after answer has no citations');
    expect(peopleUsed(after) >= peopleUsed(before), `Context used people went from ${peopleUsed(before)} to ${peopleUsed(after)}`);
    // Offline retrieval is lexical and may not rank a clue chunk for the stage question, so
    // prove the shares opened the clue collections with a question aimed at one of them.
    const probe = await askStage(pages, 'rina', ROLES, CAMPAIGN_PROBE);
    const probeCited = cluesCited(probe);
    notes.push(`Campaign probe after sharing cites: ${[...new Set(probeCited)].join(', ') || 'none'}`);
    expect(probeCited.includes('mkt-campaign'), 'a question about the Keep More campaign does not cite mkt-campaign after Dalia shared it');
    await pages.rina.locator(`[data-msg="${after.id}"] .ctxused`).waitFor({ timeout: 4000 });
    await shot(pages.rina, '5-15-after-team');
  });

  await step('6:30 Peter un-shares fin-fee-model: the after answer hides for everyone, a new answer loses it, re-sharing brings it back', async () => {
    // The stage answer hides only if it cited Finance's model; offline it may not (see notes).
    const stageCitesFin = (after.citations || []).some((c) => collectionOfChunk(c.id) === 'fin-fee-model');
    notes.push(`Stage after-answer cites fin-fee-model: ${stageCitesFin}`);
    // A Finance-directed answer, asked now while the model is shared, so the hide has something to hide.
    const finAnswer = await askStage(pages, 'rina', ROLES, FINANCE_PROBE);
    expect((finAnswer.citations || []).some((c) => collectionOfChunk(c.id) === 'fin-fee-model'), `the Finance probe does not cite fin-fee-model: ${(finAnswer.citations || []).map((c) => c.id)}`);
    await setLevel(access.peter, 'fin-fee-model', 'private');
    const hideIds = stageCitesFin ? [afterAsk, finAnswer.id] : [finAnswer.id];
    for (const r of ROLES) {
      for (const id of hideIds) await pages[r].locator(`[data-msg="${id}"] .hidden-note`, { hasText: HIDDEN }).waitFor({ timeout: 8000 });
    }
    await shot(pages.dalia, '6-30-hidden');
    expect(((await pages.theo.locator('main').innerText()).match(/Hidden: a source was un-shared/g) || []).length >= 1, 'no hidden note');
    const again = await askStage(pages, 'rina', ROLES);
    const fin = (again.citations || []).filter((c) => collectionOfChunk(c.id) === 'fin-fee-model');
    expect(fin.length === 0, `the new answer still cites fin-fee-model: ${fin.map((c) => c.id).join(', ')}`);
    notes.push(`After un-share: new answer people in Context used=${peopleUsed(again)}, citations=${(again.citations || []).length}`);
    await shot(pages.rina, '6-30-asked-again');
    await setLevel(access.peter, 'fin-fee-model', 'team');
    for (const r of ROLES) {
      for (const id of hideIds) {
        await pages[r].locator(`[data-msg="${id}"] .brief`).waitFor({ timeout: 8000 });
        expect((await pages[r].locator(`[data-msg="${id}"] .hidden-note`).count()) === 0, `${r} still sees the hidden note on ${id}`);
      }
    }
    await shot(pages.peter, '6-30-restored');
  });

  await step('7:15 Day 30: Theo\'s Draft lists past work; Dalia shares the memo; it comes first and is New for Theo', async () => {
    await setDay(pages.rina, 30);
    const t = pages.theo;
    await t.setViewportSize(size);
    await t.goto(`${BASE}/app/#draft`);
    await t.locator('[data-draft]').waitFor({ timeout: 8000 });
    await t.locator('[data-draft]').fill(DRAFT_TEXT);
    await t.locator('[data-result]').first().waitFor({ timeout: 9000 });
    await t.waitForFunction(() => document.querySelector('[data-fd-status]')?.textContent === 'Up to date', null, { timeout: 6000 });
    expect((await t.locator(`[data-result="${MEMO_ID}"]`).count()) === 0, 'the memo shows before Dalia shares it');
    expect((await t.locator('[data-result][data-new="true"]').count()) === 0, 'the first list marks results New; it should be a silent baseline');
    await shot(t, '7-15-draft-before-memo');
    await setLevel(access.dalia, MEMO_COLLECTION, 'team');
    const next = t.waitForResponse((r) => r.url().endsWith('/finder') && r.request().method() === 'POST', { timeout: 9000 });
    await t.locator('[data-draft]').press('End');
    await t.locator('[data-draft]').pressSequentially(' Also, which rivals tried this?');
    await next;
    await t.waitForFunction(() => document.querySelector('[data-fd-status]')?.textContent === 'Up to date', null, { timeout: 6000 });
    const first = t.locator('[data-result]').first();
    expect((await first.getAttribute('data-result')) === MEMO_ID, `first result was ${await first.getAttribute('data-result')}, not ${MEMO_ID}`);
    expect((await first.getAttribute('data-new')) === 'true', 'the memo is not marked New');
    expect(/New/.test(await first.innerText()), 'no New chip on the memo');
    expect((await t.locator('[data-result][data-new="true"]').count()) === 1, 'something besides the memo is marked New');
    await shot(t, '7-15-draft-memo');
  });

  await step('no page errors, console errors, 5xx or dialogs in any context', async () => {
    if (problems.length) throw new Error(problems.join(' | '));
  });
} catch (e) {
  results.push(['FAIL', 'setup', e.message]);
} finally {
  await browser?.close();
  server.kill();
}

for (const [s, name, why] of results) console.log(`${s}  ${name}${why ? `\n      ${why}` : ''}`);
if (notes.length) console.log('\nNotes:\n  ' + notes.join('\n  '));
if (problems.length) console.log('\nProblems seen:\n  ' + problems.join('\n  '));
console.log(`\nScreenshots: ${SHOTS}/demo-*.png`);
const failed = results.filter((r) => r[0] === 'FAIL').length;
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
