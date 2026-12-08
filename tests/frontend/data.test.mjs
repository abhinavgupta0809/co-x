// Data tab pure helpers: chart choice, series, bars, layout edits and escaping.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as ui from '../../frontend/js/ui.js';
import {
  addWidget, addableQueries, barRows, breakCardHtml, breakHtml, builtLabel, chartFor, chartOptions,
  dataHtml, dayLabel, fmt, lineSeries, moveWidget, removeWidget, setChart, widgetHtml, MAX_SERIES,
} from '../../frontend/js/views/data.js';

const byDay = {
  id: '01', title: 'Payout per order', sql: 'SELECT 1', split: false, day: 13,
  columns: ['order_date', 'orders', 'payout_per_order'], kinds: ['date', 'number', 'number'],
  rows: [['2026-11-12', 400, 41.5], ['2026-11-13', 380, 40.25]], chart_hint: 'line', default_chart: 'line', y: 'payout_per_order',
};
const byVersion = {
  ...byDay, id: '02', split: true, title: 'By version',
  columns: ['session_date', 'app_version', 'completion_pct'], kinds: ['date', 'text', 'number'], y: 'completion_pct',
  rows: [['2026-11-12', '4.1', 62], ['2026-11-12', '4.2', 60], ['2026-11-13', '4.1', 61], ['2026-11-13', '4.2', 31]],
};
const byGroup = {
  ...byDay, id: '03', title: 'Groups', columns: ['fee_group', 'policy_name', 'starts'], kinds: ['text', 'text', 'number'],
  rows: [['A', 'Split Fees', 10], ['B', 'Classic', 12]], chart_hint: 'bar', default_chart: 'bar', y: null,
};
const single = { ...byDay, id: '06', columns: ['a', 'b'], kinds: ['number', 'number'], rows: [[1, 2]], chart_hint: 'table', default_chart: 'table' };

test('numbers and days read plainly', () => {
  assert.equal(fmt(1234), '1,234');
  assert.equal(fmt(41.256), '41.26');
  assert.equal(fmt(null), '');
  assert.equal(fmt(-0), '0');
  assert.equal(fmt('4.2'), '4.2');
  assert.equal(dayLabel('2026-11-03'), 'Nov 3');
  assert.equal(dayLabel('2026-11-13 09:00:00'), 'Nov 13');
  assert.equal(dayLabel('Baseline'), 'Baseline');
});

test('chart options follow the shape of the result', () => {
  assert.deepEqual(chartOptions(byDay), ['line', 'bar', 'table']);
  assert.deepEqual(chartOptions(byGroup), ['bar', 'table']);
  assert.deepEqual(chartOptions(single), ['table']);
  // No rows yet: the saved query's usual chart decides.
  assert.deepEqual(chartOptions({ ...byDay, rows: [], kinds: [], chart_hint: 'table' }), ['line', 'bar', 'table']);
  assert.equal(chartFor({ chart: 'line' }, byGroup), 'bar');
  assert.equal(chartFor({ chart: 'table' }, byGroup), 'table');
});

test('a text column after the day splits a line into series', () => {
  const { xs, series, y } = lineSeries(byVersion);
  assert.deepEqual(xs, ['2026-11-12', '2026-11-13']);
  assert.deepEqual(series.map((s) => s.name), ['4.1', '4.2']);
  assert.equal(series[1].points.get('2026-11-13'), 31);
  assert.equal(y, 'completion_pct');
  const one = lineSeries(byDay);
  assert.equal(one.series.length, 1);
  assert.equal(one.series[0].points.get('2026-11-13'), 40.25, 'y is the named column, not the first number');
});

test('more than eight series keep the first eight and say so', () => {
  const rows = Array.from({ length: 10 }, (_, i) => ['2026-11-01', `t${i}`, i]).concat(Array.from({ length: 10 }, (_, i) => ['2026-11-02', `t${i}`, i]));
  const s = lineSeries({ ...byVersion, rows });
  assert.equal(s.series.length, MAX_SERIES);
  assert.equal(s.dropped, 2);
});

test('bars: a day-by-group result shows the latest day per group', () => {
  assert.deepEqual(barRows(byVersion), [{ label: '4.1', value: 61 }, { label: '4.2', value: 31 }]);
  assert.deepEqual(barRows(byGroup), [{ label: 'A, Split Fees', value: 10 }, { label: 'B, Classic', value: 12 }]);
  assert.deepEqual(barRows(byDay).map((b) => b.label), ['Nov 12', 'Nov 13']);
});

test('a widget draws its chart, its day and a Breakdown chip for split queries', () => {
  const html = widgetHtml(ui, { query_id: '02', chart: 'line' }, byVersion);
  assert.match(html, /data-dwidget="02"/);
  assert.match(html, /data-split="true"/);
  assert.match(html, /Breakdown/);
  assert.match(html, /data-points="2"/);
  assert.match(html, /Through Nov 13/);
  assert.doesNotMatch(widgetHtml(ui, { query_id: '01', chart: 'line' }, byDay), /Breakdown/);
  assert.match(widgetHtml(ui, { query_id: '01', chart: 'bar' }, byDay), /data-bars="2"/);
  assert.match(widgetHtml(ui, { query_id: '01', chart: 'table' }, byDay), /<table/);
  assert.match(widgetHtml(ui, { query_id: '02', chart: 'line' }, { ...byVersion, rows: [], kinds: [] }), /No rows up to Nov 13/);
});

test('everything from the payload is escaped', () => {
  const evil = { ...byGroup, title: '<img src=x onerror=1>', sql: '<script>', rows: [['<b>', 'x', 1], ['y', 'z', 2]] };
  for (const chart of ['bar', 'table']) {
    const html = widgetHtml(ui, { query_id: '"><x', chart }, evil);
    assert.doesNotMatch(html, /<img|<script|<b>|"><x/);
  }
});

test('the page says Simulated data and offers Customize', () => {
  const html = dataHtml(ui, { day: 13, layout: [{ query_id: '01', chart: 'line', hidden: false }], results: { '01': byDay }, catalog: { day: 13, queries: [], tables: [] } });
  assert.match(html, /Simulated data/);
  assert.match(html, /data-dw-customize/);
  assert.doesNotMatch(html, /data-dw-remove/);
  const editing = dataHtml(ui, { day: 13, layout: [{ query_id: '01', chart: 'line', hidden: false }], results: { '01': byDay }, catalog: { day: 13, queries: [{ id: '05', title: 'Tickets' }], tables: [] }, editing: true });
  assert.match(editing, /data-dw-remove/);
  assert.match(editing, /data-dw-add-select/);
  assert.match(editing, /Tickets/);
  assert.doesNotMatch(html + editing, /\u2014/, 'no em dashes in copy');
});

test('layout edits return new lists and keep hidden widgets in place', () => {
  const lay = [{ query_id: 'a', chart: 'line', hidden: false }, { query_id: 'b', chart: 'bar', hidden: true }, { query_id: 'c', chart: 'table', hidden: false }];
  assert.deepEqual(moveWidget(lay, 'c', -1).map((w) => w.query_id), ['c', 'b', 'a']);
  assert.deepEqual(moveWidget(lay, 'a', -1), lay);
  assert.equal(removeWidget(lay, 'a')[0].hidden, true);
  assert.equal(lay[0].hidden, false, 'the input is untouched');
  const added = addWidget(lay, { id: 'b', chart_hint: 'line' });
  assert.deepEqual(added.map((w) => [w.query_id, w.hidden]), [['a', false], ['c', false], ['b', false]]);
  assert.equal(setChart(lay, 'a', 'table')[0].chart, 'table');
  assert.deepEqual(addableQueries({ queries: [{ id: 'a' }, { id: 'b' }, { id: 'd' }] }, lay).map((q) => q.id), ['b', 'd']);
});

/* ---------- the break dashboard ---------- */

const coxItem = {
  ...byDay, id: 'cox-1', title: 'Completion <img src=x onerror=alert(1)> by day', sql: "SELECT '<b>' AS x",
  source: 'cox', tag: 'Written by Co-X', chart: 'line', split: false,
};
const coxSplit = { ...byVersion, id: 'cox-2', source: 'cox', tag: 'Written by Co-X', chart: 'line' };
const savedItem = { ...byDay, id: '07_break_alert', title: 'Break alert', source: 'saved', tag: 'Saved query', chart: 'line' };
const ready = {
  on: true, status: 'ready', day: 13, start_day: 13, banner: 'Checkout completion is 22.4% below baseline',
  written_by: 'cox', built_at: '2026-12-02T20:41:00+00:00', note: null, items: [coxItem, coxSplit],
};

test('no alert, no Break section', () => {
  assert.equal(breakHtml(ui, null), '');
  assert.equal(breakHtml(ui, { on: false, day: 12 }), '');
  assert.doesNotMatch(dataHtml(ui, { day: 12, layout: [], brk: { on: false, day: 12 } }), /data-break/);
});

test('while Co-X writes, the section says so', () => {
  const html = breakHtml(ui, { on: true, status: 'building', day: 13, start_day: 13, banner: 'B' });
  assert.match(html, /data-status="building"/);
  assert.match(html, /Co-X is building this/);
  assert.doesNotMatch(html, /data-bwidget/);
});

test('a ready break shows each chart, its SQL, its tag and the build time', () => {
  const html = breakHtml(ui, ready, { timeZone: 'UTC' });
  assert.match(html, /data-status="ready"/);
  assert.match(html, /Checkout completion is 22.4% below baseline/);
  assert.match(html, /Co-X wrote these queries for the break that started on Nov 13\. Built Dec 2, 8:41 PM\. Each one runs again on the story day\./);
  assert.equal((html.match(/data-bwidget=/g) || []).length, 2);
  assert.equal((html.match(/Written by Co-X/g) || []).length, 2);
  assert.match(html, /<details class="dw-sql"><summary>SQL<\/summary>/);
  assert.match(html, /data-bwidget="cox-2" data-source="cox" data-split="true"/);
  assert.match(html, /Breakdown/);
  assert.doesNotMatch(html, /\u2014/);
});

test('everything the model wrote is escaped', () => {
  const html = breakCardHtml(ui, coxItem);
  assert.doesNotMatch(html, /<img/);
  assert.doesNotMatch(html, /<b>/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /SELECT &#39;&lt;b&gt;&#39; AS x|SELECT &#x27;&lt;b&gt;&#x27; AS x|SELECT '&lt;b&gt;' AS x/);
  const weird = breakCardHtml(ui, { ...coxItem, id: '"><script>', source: '"><x', split: '"><y' });
  assert.doesNotMatch(weird, /<script>|<x|<y/);
});

test('saved queries say so, with the reason', () => {
  const html = breakHtml(ui, { ...ready, written_by: 'saved', note: 'Offline, so these are the saved queries closest to this break.', items: [savedItem] }, { timeZone: 'UTC' });
  assert.match(html, /Saved query/);
  assert.doesNotMatch(html, /Written by Co-X/);
  assert.match(html, /Offline, so these are the saved queries closest to this break\./);
  assert.match(html, /The break started on Nov 13\. Built Dec 2, 8:41 PM\./);
});

test('a query that failed on this day says so instead of a chart', () => {
  const html = breakCardHtml(ui, { ...coxItem, rows: [], error: "This query didn't run on this story day." });
  assert.match(html, /didn&#39;t run|didn't run/);
  assert.match(html, /data-chart="none"/);
});

test('the Break section sits above the charts', () => {
  const html = dataHtml(ui, { day: 13, layout: [], brk: ready });
  assert.ok(html.indexOf('data-break') > 0 && html.indexOf('data-break') < html.indexOf('data-dw-grid'));
});

test('build times read plainly', () => {
  assert.equal(builtLabel('2026-12-02T20:41:00+00:00', 'UTC'), 'Dec 2, 8:41 PM');
  assert.equal(builtLabel('nope'), '');
  assert.equal(builtLabel(null), '');
});
