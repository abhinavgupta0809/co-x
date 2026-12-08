// ui.js pure helpers: dates, links and message text.
import { test } from 'node:test';
import assert from 'node:assert/strict';

// A US time zone, where reading "2026-11-13" as UTC midnight shows Nov 12.
process.env.TZ = 'America/New_York';
const ui = await import('../../frontend/js/ui.js');

test('timeLabel reads a date-only string as a local calendar date', () => {
  const label = ui.timeLabel('2026-11-13');
  assert.match(label, /13/);
  assert.doesNotMatch(label, /12/);
  assert.doesNotMatch(label, /\d:\d/, 'a date-only value has no clock time');
});

test('timeLabel keeps the time for a full timestamp, and the raw value when it does not parse', () => {
  assert.match(ui.timeLabel('2026-11-06T08:50:00-05:00'), /8:50/);
  assert.equal(ui.timeLabel('not a date'), 'not a date');
  assert.equal(ui.timeLabel(''), '');
});

test('safeUrl allows http and https only', () => {
  assert.equal(ui.safeUrl('https://example.com/a?b=1'), 'https://example.com/a?b=1');
  assert.equal(ui.safeUrl('http://example.com'), 'http://example.com/');
  for (const bad of ['javascript:alert(1)', 'JAVASCRIPT:alert(1)', 'data:text/html,<b>x</b>', '/relative', '//evil.example', 'ftp://x.example', '', null, 42]) {
    assert.equal(ui.safeUrl(bad), null, String(bad));
  }
});

test('richText escapes HTML, links http(s) URLs and marks @Co-X', () => {
  const html = ui.richText('<img src=x onerror=alert(1)> see https://example.com/x. @Co-X javascript:alert(1)');
  assert.ok(!html.includes('<img'), html);
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'), html);
  assert.ok(html.includes('<a href="https://example.com/x" target="_blank" rel="noopener noreferrer">https://example.com/x</a>.'), html);
  assert.ok(html.includes('<span class="mention">@Co-X</span>'), html);
  assert.ok(!/href="javascript/i.test(html), html);
});

test('richText does not let a URL break out of its attribute', () => {
  const html = ui.richText('https://example.com/"onmouseover="alert(1)');
  assert.ok(!html.includes('"onmouseover'), html);
});

test('chunkButton carries the room for the drawer', () => {
  assert.match(ui.chunkButton('c1', 'Label', { room: 'team' }), /data-room="team"/);
  assert.doesNotMatch(ui.chunkButton('c1', 'Label'), /data-room/);
});
