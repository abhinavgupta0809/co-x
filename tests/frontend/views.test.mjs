// Home, Competition and Draft pure helpers: ranking, sparklines, news cards, finder badges.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as ui from '../../frontend/js/ui.js';
import { homeHtml, rankCards, sparkline, newsCardHtml, newsColumnHtml, widgetHtml, NEWS_CAP } from '../../frontend/js/views/home.js';
import { newsItemHtml, sortNews, companyHtml } from '../../frontend/js/views/competition.js';
import { rememberNew, chunkIdFromLink, panelHtml } from '../../frontend/js/views/draft.js';

const card = (o) => ({ id: 'x', tag: 'Real', label: 'Real, saved Dec 2', saved: '2026-12-02', date: '2026-12-01', company: 'Etsy', headline: 'H', publisher: 'P', link: 'https://e.example/a', summary: 'S', level: 'full', urgency: 1, inside: [], ...o });

test('rankCards with no relevance fields falls back to urgency then date', () => {
  const ranked = rankCards([
    card({ id: 'brief3', level: 'brief', urgency: 3 }),
    card({ id: 'full1old', urgency: 1, date: '2026-11-01' }),
    card({ id: 'full3', urgency: 3, date: '2026-11-13' }),
    card({ id: 'full1new', urgency: 1, date: '2026-12-01' }),
  ]).map((c) => c.id);
  assert.deepEqual(ranked, ['full3', 'full1new', 'full1old', 'brief3']);
});

test('rankCards: full first, then own first quote, then best match, then urgency, then date', () => {
  const ranked = rankCards([
    card({ id: 'brief', level: 'brief', first_own: true, best_score: 0.9 }),
    card({ id: 'urgent', first_own: false, best_score: 0.9, urgency: 3 }),
    card({ id: 'ownLow', first_own: true, best_score: 0.2 }),
    card({ id: 'ownHigh', first_own: true, best_score: 0.5 }),
    card({ id: 'ownHighNew', first_own: true, best_score: 0.5, date: '2026-12-02' }),
  ]).map((c) => c.id);
  assert.deepEqual(ranked, ['ownHighNew', 'ownHigh', 'ownLow', 'urgent', 'brief']);
});

test('the banner links to the break dashboard', () => {
  const dash = { day: 13, alert: true, banner: 'B', banner_note: null, widgets: [] };
  assert.match(homeHtml(ui, { dash, cards: [], room: 'r' }), /data-nav="data" data-break-link>See the break dashboard</);
  assert.doesNotMatch(homeHtml(ui, { dash: { ...dash, alert: false, banner: null }, cards: [], room: 'r' }), /data-break-link/);
});

test('the banner shows the backend note as given', () => {
  const dash = { day: 14, alert: true, banner: 'B', banner_note: null, widgets: [] };
  assert.doesNotMatch(homeHtml(ui, { dash, cards: [], room: 'r' }), /15% line/);
  assert.match(homeHtml(ui, { dash: { ...dash, banner_note: 'First day past the 15% line.' }, cards: [], room: 'r' }), /First day past the 15% line\./);
});

test('the news column shows the top 5 and a Show all toggle', () => {
  const cards = Array.from({ length: 8 }, (_, i) => card({ id: `n${i}`, headline: `H${i}`, urgency: 8 - i }));
  const top = newsColumnHtml(ui, cards, { showAll: false });
  assert.equal((top.match(/data-news="/g) || []).length, NEWS_CAP);
  assert.match(top, /Show all 8/);
  const all = newsColumnHtml(ui, cards, { showAll: true });
  assert.equal((all.match(/data-news="/g) || []).length, 8);
  assert.doesNotMatch(newsColumnHtml(ui, cards.slice(0, 3)), /data-news-toggle/);
});

test('a real card shows its saved date and a safe link; a simulated card shows Simulated and no link', () => {
  const real = newsCardHtml(ui, card({}));
  assert.match(real, /data-tag="Real"/);
  assert.match(real, /Real, saved Dec 2/);
  assert.match(real, /href="https:\/\/e\.example\/a"/);
  const sim = newsCardHtml(ui, card({ tag: 'Simulated', label: 'Simulated', link: 'https://x.example/y' }));
  assert.match(sim, /data-tag="Simulated"/);
  assert.match(sim, />Simulated</);
  assert.doesNotMatch(sim, /href=/);
  const bad = newsCardHtml(ui, card({ link: 'javascript:alert(1)' }));
  assert.doesNotMatch(bad, /javascript:/);
});

test('a full card with nothing internal says so; a brief card is headline and link only', () => {
  assert.match(newsCardHtml(ui, card({ inside: [] })), /Nothing internal on this yet/);
  const brief = newsCardHtml(ui, card({ level: 'brief' }));
  assert.doesNotMatch(brief, /Share to team|Nothing internal|<p>S<\/p>/);
  assert.match(brief, /<h3>H<\/h3>/);
});

test('news text is escaped', () => {
  const html = newsCardHtml(ui, card({ headline: '<img src=x onerror=alert(1)>', outside_line: '<b>x</b>' }));
  assert.doesNotMatch(html, /<img|<b>x/);
});

test('sparkline is an accessible inline SVG with escaped numbers', () => {
  const svg = sparkline(ui, [61.8, 62.1, 62.0, 59.8, 56.5, 54.2, 48.1], { baseline: 62, label: 'What broke' });
  assert.match(svg, /^<svg[^>]*role="img"[^>]*aria-label="What broke, last 7 days: 61\.8/);
  assert.match(svg, /<polyline/);
  assert.equal(sparkline(ui, [1], {}), '');
  assert.equal(sparkline(ui, null, {}), '');
  const evil = sparkline(ui, ['<script>', 1, 2], {});
  assert.doesNotMatch(evil, /script/);
});

test('widgets render value, change and splits; the Fees 2.0 link opens Draft', () => {
  const html = widgetHtml(ui, { id: 'late_fee_screen', title: 'Late fee screen', text: '4.2 43.6%, 4.1 60.5%', value: 43.6, change: null, spark: null, detail: { by_version: { '4.2': { pct: 43.6, n: 653 } } }, quote: null }, 0, {});
  assert.match(html, /data-widget="late_fee_screen"/);
  assert.match(html, /4\.2<\/span><b>43\.6%/);
  const link = widgetHtml(ui, { id: 'fees2_link', title: 'Fees 2.0 link', text: 'Fees 2.0: draft' }, 0, {});
  assert.match(link, /data-nav="draft"/);
});

test('competition news items carry the Real tag, saved date and a safe link', () => {
  const html = newsItemHtml(ui, { id: 'a', tag: 'Real', saved: '2026-12-02', date: '2026-12-01', headline: 'Etsy thing', publisher: 'P', link: 'https://e.example', summary: 's' });
  assert.match(html, /Real, saved/);
  assert.match(html, /href="https:\/\/e\.example\/"/);
  assert.deepEqual(sortNews([{ date: '2026-11-01', id: 1 }, { date: '2026-12-01', id: 2 }]).map((n) => n.id), [2, 1]);
});

test('the New badge keeps the first response is_new for the session', () => {
  const seen = new Map();
  assert.equal(rememberNew(seen, 'theo:memo', true), true);
  assert.equal(rememberNew(seen, 'theo:memo', false), true, 'a later call must not drop the badge');
  assert.equal(rememberNew(seen, 'theo:old', false), false);
  assert.equal(rememberNew(seen, 'theo:old', true), false);
});

test('finder results show New, outcome, owner, and open the chunk from the link', () => {
  assert.equal(chunkIdFromLink('/app/#sources?chunk=rf-doc-30_chunk_0', 'rf-doc-30'), 'rf-doc-30_chunk_0');
  const html = panelHtml(ui, [{ id: 'rf-doc-30', title: 'Rival memo', outcome: 'worked', owner: 'dalia', link: '/app/#sources?chunk=rf-doc-30_chunk_0', is_new: true }], { room: 'personal:theo', key: 'theo-test' });
  assert.match(html, />New</);
  assert.match(html, /Worked/);
  assert.match(html, /Dalia Okafor/);
  assert.doesNotMatch(html, /href="\/app/);
  assert.match(html, /data-chunk="rf-doc-30_chunk_0" data-room="personal:theo"/);
  assert.match(panelHtml(ui, [], { room: 'r', key: 'k' }), /Nothing in your past work/);
});

test('competition card shows the Android rating, the shown-reviews label, a safe link and escapes everything', () => {
  const html = companyHtml(ui, {
    company: 'Etsy<b>',
    android: { rating: 4.8, review_count_text: '2.21M reviews', link: 'https://play.google.com/store/apps/details?id=com.etsy.android', fetched: '2026-12-02',
      reviews: [{ stars: 4, date: '2026-04-11', text: '<img src=x onerror=alert(1)>' }] },
    news: [{ id: 'n', tag: 'Real', saved: '2026-12-02', date: '2026-12-01', headline: 'H', publisher: 'P', link: 'javascript:alert(1)', summary: 's' }],
  });
  assert.match(html, /Real, saved/);
  assert.match(html, /2\.21M reviews/);
  assert.match(html, /Reviews Google shows on the public page, not a sample/);
  assert.match(html, /href="https:\/\/play\.google\.com\/store\/apps\/details\?id=com\.etsy\.android"/);
  assert.doesNotMatch(html, /<img|<b>|href="javascript/);
  assert.doesNotMatch(html, /%/);
});

test('competition card with no Android data says so and shows no reviews label', () => {
  const none = companyHtml(ui, { company: 'Depop', android: null, news: [] });
  assert.match(none, /No Android rating saved/);
  assert.doesNotMatch(none, /not a sample/);
  const nulled = companyHtml(ui, { company: 'Depop', android: { rating: null, reviews: [] }, news: [] });
  assert.match(nulled, /No Android rating saved/);
});
