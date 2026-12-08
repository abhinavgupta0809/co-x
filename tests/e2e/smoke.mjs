// Browser smoke test: boots the real backend offline on a temp folder with known
// test codes, then walks the screens the way a person would. The prebuilt index
// loads at startup, so there's no ingest step. Fails on any page error, console
// error or 5xx, or if a step's expected content never shows up.
//
//   npm run test:e2e            (needs: npm install, npx playwright install chromium)
//   HEADED=1 npm run test:e2e   (watch it)

import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { chromium } from 'playwright';

const ROOT = resolve(import.meta.dirname, '..', '..');
const PORT = Number(process.env.SMOKE_PORT || 8199);
const BASE = `http://127.0.0.1:${PORT}`;
const SHOTS = join(ROOT, 'test-results', 'e2e');
mkdirSync(SHOTS, { recursive: true });

// Known test codes. The server only ever sees their hashes.
const CODES = { rina: 'e2e-code-rina-4821', admin: 'e2e-code-admin-7390' };
const sha = (s) => createHash('sha256').update(s).digest('hex');
const hashes = Object.entries(CODES).map(([k, c]) => `${k}:${sha(c)}`).join(',');

const storage = mkdtempSync(join(tmpdir(), 'cox-e2e-'));
const server = spawn(join(ROOT, '.venv/bin/uvicorn'), ['app.main:app', '--port', String(PORT)], {
  cwd: ROOT,
  env: { ...process.env, COX_PROVIDER: 'offline', COX_STORAGE: storage, COX_CODE_HASHES: hashes, PYTHONWARNINGS: 'ignore' },
  stdio: ['ignore', 'pipe', 'pipe'],
});
let serverLog = '';
server.stdout.on('data', d => (serverLog += d));
server.stderr.on('data', d => (serverLog += d));

const results = [];
const problems = [];

async function waitForServer() {
  for (let i = 0; i < 120; i++) {
    try { if ((await fetch(`${BASE}/health`)).ok) return; } catch {}
    await new Promise(r => setTimeout(r, 250));
  }
  throw new Error('server did not start\n' + serverLog);
}

async function step(name, fn) {
  try { await fn(); results.push(['PASS', name]); }
  catch (e) { results.push(['FAIL', name, e.message.split('\n')[0]]); }
}

const RAIL = ['Home', 'Data', 'Team', 'Personal', 'Access', 'Competition', 'Draft', 'Topics', 'Sources'];
const expect = (cond, msg) => { if (!cond) throw new Error(msg); };

let browser;
try {
  await waitForServer();
  browser = await chromium.launch({ headless: !process.env.HEADED });
  const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', e => problems.push(`pageerror: ${e.message}`));
  // A 401 is expected before joining and after the session ends; Chrome logs it as a console error.
  // Home asks for /data/break on a break day, so that one can land just after the cookies are cleared.
  page.on('console', m => {
    if (m.type() === 'error' && !/status of 401/.test(m.text())) problems.push(`console: ${m.text()}`);
  });
  page.on('response', r => {
    if (r.status() >= 500) problems.push(`HTTP ${r.status()} ${r.url()}`);
    else if (r.status() === 401 && !/\/(me|join|status|day|collections|access|activity|chunks|graph|rooms|data\/break)/.test(new URL(r.url()).pathname)) problems.push(`HTTP 401 ${r.url()}`);
  });
  const main = page.locator('main');
  const drawer = page.locator('#drawer .drawer');
  const joinWith = async (code) => {
    await page.locator('form.join-form input[name="code"]').fill(code);
    await page.locator('form.join-form button[type="submit"]').click();
  };
  const shoot = (name, opts = {}) => page.screenshot({ path: join(SHOTS, `${name}.png`), ...opts });
  const room = () => page.locator('[data-room-card="team"]');

  await step('Join shows first, and a wrong code is refused', async () => {
    await page.goto(`${BASE}/app/`);
    await page.locator('form.join-form').waitFor({ timeout: 10000 });
    expect(!(await page.locator('#rail').isVisible()), 'rail should be hidden before joining');
    await joinWith('not-a-real-code');
    await page.locator('#join-msg:not([hidden])').waitFor({ timeout: 5000 });
    expect(/didn't work/.test(await page.locator('#join-msg').innerText()), 'expected the wrong-code message');
    await page.waitForTimeout(500);
    await shoot('join-1360-light');
  });

  await step('Joining with a code opens the shell: rail order, name, day control', async () => {
    await joinWith(CODES.rina);
    await page.locator('#rail .navbtn').first().waitFor({ timeout: 8000 });
    const labels = await page.locator('#rail .navbtn').evaluateAll(els => els.map(e => e.getAttribute('aria-label')));
    expect(JSON.stringify(labels) === JSON.stringify(RAIL), `rail was ${labels.join(', ')}`);
    await page.locator('#topbar', { hasText: 'Rina Castellan' }).waitFor();
    expect((await page.locator('[data-day-label]').innerText()) === 'Nov 9', 'day should open on Nov 9');
    await main.getByRole('heading', { name: 'Home', level: 1 }).waitFor();
    await main.locator('[data-widget]').first().waitFor({ timeout: 8000 });
    expect(!/Orion|Ingest/i.test(await page.locator('body').innerText()), 'ingest or Orion copy is still showing');
  });

  await step('Competition and Draft mount', async () => {
    await page.locator('#rail [data-nav="competition"]').click();
    await main.getByRole('heading', { name: 'Competition', level: 1 }).waitFor({ timeout: 5000 });
    await main.locator('[data-company]').first().waitFor({ timeout: 5000 });
    await page.locator('#rail [data-nav="draft"]').click();
    await main.getByRole('heading', { name: 'Draft', level: 1 }).waitFor({ timeout: 5000 });
    await main.locator('[data-draft]').waitFor();
  });

  await step('Team and Personal rooms mount with a composer and the context panel', async () => {
    await page.locator('#rail [data-nav="team"]').click();
    await main.getByRole('heading', { name: 'Team room' }).waitFor({ timeout: 5000 });
    await main.locator('[data-composer] textarea').waitFor();
    await main.getByRole('heading', { name: "Who's here" }).waitFor();
    await main.getByRole('heading', { name: 'Shared with the team' }).waitFor();
    await main.getByRole('heading', { name: 'Pins' }).waitFor();
    await main.locator('.thread-empty, [data-thread] .msg, [data-thread] .msg-sys').first().waitFor({ timeout: 5000 });
    await page.locator('#rail [data-nav="personal"]').click();
    await main.getByRole('heading', { name: 'Personal room' }).waitFor({ timeout: 5000 });
    await main.getByRole('heading', { name: 'What Co-X can read here' }).waitFor();
    expect(!(await main.locator('[data-mention]').count()), 'the personal room needs no @Co-X hint');
  });

  let target;   // a collection Rina owns that is at Team
  await step('Access lists my collections and what Co-X can read in each room', async () => {
    await page.locator('#rail [data-nav="access"]').click();
    await main.getByRole('heading', { name: 'My collections' }).waitFor({ timeout: 8000 });
    await main.getByRole('heading', { name: 'What Co-X can read here' }).waitFor();
    await main.getByRole('heading', { name: 'Activity' }).waitFor();
    await room().waitFor();
    await page.locator('[data-room-card="personal:rina"]').waitFor();
    const rows = await main.locator('[data-collection-row]').count();
    expect(rows >= 2, `expected a few collections, saw ${rows}`);
    const teamRow = main.locator('[data-collection-row]').filter({ has: page.locator('[data-level="team"][aria-pressed="true"]') }).first();
    target = (await teamRow.locator('b').innerText()).trim();
    expect(target, 'Rina should own at least one team-level collection');
    expect((await room().innerText()).includes(target), 'the team room should list a Team collection');
    await shoot('access-1360-light', { fullPage: true });
  });

  await step('Changing a level updates "What Co-X can read here" and the activity log', async () => {
    const row = main.locator('[data-collection-row]').filter({ hasText: target }).first();
    await row.locator('[data-level="off"]').click();
    await row.locator('[data-level="off"][aria-pressed="true"]').waitFor({ timeout: 5000 });
    await page.waitForFunction((t) => !document.querySelector('[data-room-card="team"]').innerText.includes(t), target, { timeout: 5000 });
    expect(!(await page.locator('[data-room-card="personal:rina"]').innerText()).includes(target), 'an Off collection should leave the personal room too');
    await main.getByText(/changed .* from Team to Off/).first().waitFor({ timeout: 5000 });
    // Back to Team.
    const again = main.locator('[data-collection-row]').filter({ hasText: target }).first();
    await again.locator('[data-level="team"]').click();
    await page.waitForFunction((t) => document.querySelector('[data-room-card="team"]').innerText.includes(t), target, { timeout: 5000 });
  });

  await step('The day control sets the story day and posts a line to the team room', async () => {
    await page.locator('[data-day]').evaluate((el) => {
      el.value = '13';
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    });
    // The label moves with the thumb; wait for the server to have the new day.
    await page.waitForFunction(async () => (await (await fetch('/me')).json()).day === 13, null, { timeout: 5000 });
    await page.locator('#toast', { hasText: 'Story day is Nov 13' }).waitFor({ timeout: 5000 });
    const lines = await page.evaluate(async () => {
      const r = await (await fetch('/rooms/team/messages')).json();
      return r.messages.filter(m => m.kind === 'system').map(m => m.body);
    });
    expect(lines.includes('Story day set to Nov 13 by Rina Castellan'), `system line missing: ${JSON.stringify(lines)}`);
    expect((await page.evaluate(async () => (await (await fetch('/me')).json()).day)) === 13, '/me should say day 13');
    await page.locator('#rail [data-nav="team"]').click();
    const line = main.locator('[data-thread] .msg-sys', { hasText: 'Story day set to Nov 13 by Rina Castellan' });
    await line.waitFor({ timeout: 5000 });
    expect(!(await line.locator('[data-pin-kind], details.pinmenu').count()), 'a system line should not be pinnable');
  });

  let teamCount;
  await step('Topics has a Team or Personal switch and shows the graph', async () => {
    await page.locator('#rail [data-nav="topics"]').click();
    await main.locator('.scopebar .seg').waitFor({ timeout: 8000 });
    expect(await main.locator('.scopebar [data-scope="personal"][aria-pressed="true"]').count() === 1, 'members start on Personal');
    await main.locator('[data-entity]').first().waitFor({ timeout: 10000 });
    await main.locator('.scopebar [data-scope="team"]').click();
    await main.locator('.scopebar [data-scope="team"][aria-pressed="true"]').waitFor();
    await main.getByText(/in the team room/).waitFor();
    await main.locator('[data-entity]').first().waitFor({ timeout: 10000 });
    await shoot('topics-1360-light', { fullPage: true });
  });

  await step('Sources lists chunks and follows the Team or Personal switch', async () => {
    await page.locator('#rail [data-nav="sources"]').click();
    await main.locator('[data-chunk]').first().waitFor({ timeout: 10000 });
    teamCount = await main.locator('[data-chunk]').count();   // still on Team from Topics
    expect(teamCount >= 3, `expected a few chunks, saw ${teamCount}`);
    await main.locator('.scopebar [data-scope="personal"]').click();
    await main.getByText(/your personal room/).waitFor();
    await main.locator('[data-chunk]').first().waitFor({ timeout: 10000 });
    const personal = await main.locator('[data-chunk]').count();
    expect(personal >= teamCount, `personal (${personal}) should include everything in team (${teamCount})`);
    await shoot('sources-1360-light', { fullPage: true });
  });

  await step('A chunk opens in the drawer, and #sources?chunk=<id> opens it directly', async () => {
    const id = await main.locator('[data-chunk]').first().getAttribute('data-chunk');
    await main.locator('[data-chunk]').first().click();
    await drawer.getByText(/\w{4,}/).first().waitFor({ timeout: 5000 });
    await page.keyboard.press('Escape');
    await page.goto(`${BASE}/app/#sources?chunk=${encodeURIComponent(id)}`);
    await drawer.locator('.ctext').waitFor({ timeout: 8000 });
    await page.keyboard.press('Escape');
  });

  const SIZES = { '1360': { width: 1360, height: 900 }, '390': { width: 390, height: 844 } };
  await step('Phone width and dark mode render each screen without horizontal scroll', async () => {
    for (const scheme of ['light', 'dark']) {
      await page.emulateMedia({ colorScheme: scheme });
      for (const [w, size] of Object.entries(SIZES)) {
        await page.setViewportSize(size);
        for (const view of ['access', 'topics', 'sources', 'team', 'personal']) {
          await page.goto(`${BASE}/app/#${view}`);
          await page.locator(`main [data-view="${view}"]`).waitFor();
          await page.waitForFunction((v) => !document.querySelector(`[data-view="${v}"] .loading`) && !document.querySelector('[aria-busy="true"]'), view, { timeout: 10000 });
          // Team and Personal with real content are shot by two_browsers.mjs; these are the near-empty rooms.
          await shoot(`${['team', 'personal'].includes(view) ? 'smoke-' : ''}${view}-${w}-${scheme}`, { fullPage: true });
          const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
          const culprit = wide > 1 ? await page.evaluate(() => [...document.querySelectorAll('main *')].filter(e => e.getBoundingClientRect().right > window.innerWidth + 1).slice(0, 3).map(e => e.tagName + '.' + e.className).join(', ')) : '';
          expect(wide <= 1, `${view} at ${w}px ${scheme} scrolls sideways by ${wide}px (${culprit})`);
        }
      }
    }
    await page.setViewportSize(SIZES['390']);
    await page.goto(`${BASE}/app/#access`);
    await page.locator('#topbar [data-day]').waitFor();
  });

  await step('Leave goes back to Join, and an ended session shows Join', async () => {
    await page.locator('#topbar [data-act="leave"]').click();
    await page.locator('form.join-form').waitFor({ timeout: 5000 });
    await page.waitForTimeout(500);   // let the view fade-in finish
    await shoot('join-390-dark');
    await joinWith(CODES.rina);
    await page.locator('#rail .navbtn').first().waitFor({ timeout: 8000 });
    // Home fires /dashboard and /news as soon as the rail shows. Let them land first: a 401 on
    // either one (cookies cleared mid-flight) shows Join early, hides the rail, and the click
    // below then waits for a button that is gone.
    await main.locator('[data-widget]').first().waitFor({ timeout: 8000 });
    await context.clearCookies();
    await page.locator('#rail [data-nav="access"]').click();
    await page.locator('form.join-form').waitFor({ timeout: 5000 });
  });

  await step('The admin has no personal room and can reset', async () => {
    await page.emulateMedia({ colorScheme: 'light' });
    await page.setViewportSize(SIZES['1360']);
    await joinWith(CODES.admin);
    await page.locator('#topbar', { hasText: 'Admin' }).waitFor({ timeout: 8000 });
    await page.goto(`${BASE}/app/#access`);
    await main.getByText(/doesn't own any collections/).waitFor({ timeout: 8000 });
    await main.getByRole('button', { name: 'Reset demo' }).waitFor();
    expect(!(await page.locator('[data-room-card="personal:admin"]').count()), 'admin should have no personal room card');
    await page.goto(`${BASE}/app/#personal`);
    await main.locator('[data-admin-note]', { hasText: "doesn't have a personal room" }).waitFor({ timeout: 5000 });
    expect(!(await main.locator('[data-composer]').count()), 'admin personal should have no composer');
    await page.goto(`${BASE}/app/#access`);
    await main.getByRole('button', { name: 'Reset demo' }).waitFor({ timeout: 8000 });
    page.once('dialog', d => d.accept());
    await main.getByRole('button', { name: 'Reset demo' }).click();
    await page.waitForFunction(() => document.querySelector('[data-day-label]')?.textContent === 'Nov 9', null, { timeout: 5000 });
    await page.goto(`${BASE}/app/#topics`);
    await main.locator('.scopebar').waitFor();
    expect(!(await main.locator('.scopebar [data-scope]').count()), 'admin has only the team room, so no switch');
  });

  await step('no page errors, console errors or 5xx', async () => {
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
const failed = results.filter(r => r[0] === 'FAIL').length;
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
