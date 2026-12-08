// The Team and Personal rooms' message rendering (frontend/js/chat.js, brief.js).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as ui from '../../frontend/js/ui.js';
import { renderMessage, canDelete, HIDDEN, THINKING } from '../../frontend/js/chat.js';
import { findClaimSources, indexEvidence, renderAnswer, citationKind } from '../../frontend/js/brief.js';

const theo = { member_key: 'theo', is_admin: false };
const base = { room: 'team', author: 'theo', author_name: 'Theo Marlowe', kind: 'person', status: 'done', day: 9, hidden: false, reply_to: null, shared_from: null, created_at: '2026-12-03T00:01:29+00:00', can_retry: false };
const ctx = (extra = {}) => ({ ui, me: theo, room: 'team', pin: null, chunks: new Map(), askerOf: () => null, personal: false, ...extra });

test('a person message is escaped and can be pinned', () => {
  const html = renderMessage({ ...base, id: 1, body: '<img src=x onerror=alert(1)>' }, ctx());
  assert.ok(!html.includes('<img'), html);
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'));
  assert.match(html, /data-pin-kind="decision"/);
});

test('a system line is a small centered note and is never pinnable', () => {
  const html = renderMessage({ ...base, id: 2, author: 'system', kind: 'system', body: 'Story day set to Nov 13 by Rina Castellan' }, ctx());
  assert.match(html, /class="msg-sys"/);
  assert.doesNotMatch(html, /data-pin-kind|data-msg-act/);
});

test('a hidden answer shows exactly the hidden line and nothing else from the answer', () => {
  const html = renderMessage({ ...base, id: 3, author: 'cox', author_name: 'Co-X', kind: 'cox', hidden: true, body: HIDDEN }, ctx());
  assert.ok(html.includes(`<span>${HIDDEN}</span>`));
  assert.doesNotMatch(html, /data-pin-kind|Context used/);
});

test('a pending answer says Co-X is thinking; an error card has Retry', () => {
  const pending = renderMessage({ ...base, id: 4, author: 'cox', kind: 'cox', status: 'pending', body: THINKING }, ctx());
  assert.ok(pending.includes(THINKING));
  assert.doesNotMatch(pending, /data-pin-kind/);
  const error = renderMessage({ ...base, id: 5, author: 'cox', kind: 'cox', status: 'error', body: 'Co-X took too long.', can_retry: true }, ctx());
  assert.match(error, /data-msg-act="retry"/);
  assert.match(error, /role="alert"/);
});

test('a finished answer shows sources, the Context used strip, and room-scoped chunk buttons', () => {
  const m = {
    ...base, id: 6, author: 'cox', author_name: 'Co-X', kind: 'cox', covered: true,
    body: 'The model holds conversion flat.',
    key_points: ['The model holds conversion flat and holds the item price flat, in all twelve months.'], risks: [], action_items: [],
    citations: [
      { id: 'rf-doc-05_chunk_0', label: 'documents/Fee_Model_Narrative.pdf', owner: 'peter', owner_name: 'Peter Lindqvist' },
      { id: 'data:payout_per_order', label: 'Data: payout per order, days 3 to 13', owner: null, owner_name: null },
      { id: 'pin-2', label: 'Decision: Rina Castellan', owner: null, owner_name: null },
    ],
    context_used: { sources: [{ owner: 'peter', name: 'Peter Lindqvist', count: 5 }], pins: 1, messages: 3, data: ['Data: payout per order, days 3 to 13'] },
  };
  const chunks = new Map([['rf-doc-05_chunk_0', { id: 'rf-doc-05_chunk_0', source_type: 'project_document', text: 'Notes. The model holds conversion flat and holds the item price flat, in all twelve months. End.', metadata: { title: 'Fee model narrative' } }]]);
  const html = renderMessage(m, ctx({ chunks }));
  assert.match(html, /Context used/);
  assert.match(html, /Peter Lindqvist <b>5<\/b>/);
  assert.match(html, /1 pin</);
  assert.match(html, /3 messages/);
  assert.match(html, /data-chunk="rf-doc-05_chunk_0" data-room="team"/);
  assert.match(html, /Fee model narrative · Peter/);
  assert.match(html, /class="claim-src"/, 'the key point gets a chip for the chunk it came from');
  assert.match(html, /cite-data/);
  assert.match(html, /cite-pin/);
});

test('Share to team only on finished answers in a personal room', () => {
  const m = { ...base, id: 7, room: 'personal:theo', author: 'cox', kind: 'cox', body: 'x', citations: [], context_used: null };
  assert.match(renderMessage(m, ctx({ room: 'personal:theo', personal: true })), /data-msg-act="share"/);
  assert.doesNotMatch(renderMessage(m, ctx()), /data-msg-act="share"/);
  assert.doesNotMatch(renderMessage({ ...m, hidden: true, body: HIDDEN }, ctx({ room: 'personal:theo', personal: true })), /data-msg-act="share"/);
});

test('delete is offered to the author, the asker of an answer, the room owner and the admin in team', () => {
  const room = 'team';
  const other = { ...base, id: 8, author: 'rina' };
  const answer = { ...base, id: 9, author: 'cox', kind: 'cox', reply_to: 1 };
  assert.equal(canDelete({ ...base, id: 1 }, { me: theo, room, askerOf: () => null }), true);
  assert.equal(canDelete(other, { me: theo, room, askerOf: () => null }), false);
  assert.equal(canDelete(answer, { me: theo, room, askerOf: () => 'theo' }), true);
  assert.equal(canDelete(answer, { me: theo, room, askerOf: () => 'rina' }), false);
  assert.equal(canDelete(other, { me: theo, room: 'personal:theo', askerOf: () => null }), true);
  assert.equal(canDelete(other, { me: { member_key: 'admin', is_admin: true }, room, askerOf: () => null }), true);
});

test('a shared news card links only http(s) and escapes its text', () => {
  const news = { tag: 'Real', label: 'Real, saved Nov 25', company: 'Etsy', publisher: 'PYMNTS', date: '2026-11-24', headline: '<b>Etsy</b> revises AI terms', link: 'javascript:alert(1)', inside: [], nothing_internal: 'Nothing internal on this yet' };
  const html = renderMessage({ ...base, id: 10, body: 'Shared news: x', news }, ctx());
  assert.doesNotMatch(html, /href="javascript/i);
  assert.ok(html.includes('&lt;b&gt;Etsy&lt;/b&gt;'));
  assert.ok(html.includes('Nothing internal on this yet'));
  assert.match(renderMessage({ ...base, id: 11, body: 'x', news: { ...news, link: 'https://example.com/etsy' } }, ctx()), /href="https:\/\/example.com\/etsy"/);
});

test('claim matching finds the exact quote and never guesses', () => {
  const indexed = indexEvidence([{ chunk_id: 'c1', text: 'He said:  \u201Cwe ship   on Friday\u201D and left.' }]);
  const hits = findClaimSources('"we ship on Friday" and left.', indexed);
  assert.equal(hits.length, 1);
  assert.equal(hits[0].quote, '\u201Cwe ship   on Friday\u201D and left.');
  assert.deepEqual(findClaimSources('Something nobody wrote down at all.', indexed), []);
  assert.deepEqual(findClaimSources('short', indexed), []);
});

test('citation kinds', () => {
  assert.equal(citationKind('data:orders'), 'data');
  assert.equal(citationKind('pin-3'), 'pin');
  assert.equal(citationKind('rf-doc-05_chunk_0'), 'doc');
});

test('an answer that nothing covers is muted and shows its text as is', () => {
  const html = renderAnswer(ui, { body: 'Nothing shared with this room covers that.', covered: false, citations: [], key_points: [], risks: [], action_items: [], context_used: { sources: [], pins: 0, messages: 0, data: [] } }, { room: 'team', chunks: new Map() });
  assert.match(html, /brief uncovered/);
  assert.ok(html.includes('Nothing shared with this room covers that.'));
  assert.match(html, /0 pins/);
});

test('chunk cache: a scope change drops every cached entry, nulls included', async () => {
  const { createChunkCache } = await import('../../frontend/js/chat.js');
  const cache = createChunkCache();
  const a = cache.begin('a');
  const b = cache.begin('b');
  assert.equal(cache.begin('a'), null, 'already fetching');
  cache.settle('a', a, { id: 'a' });
  cache.settle('b', b, null);          // unreadable while the source was hidden
  assert.equal(cache.map.get('b'), null);
  assert.equal(cache.begin('a'), null, 'cached');
  cache.reset();
  assert.equal(cache.map.size, 0);
  assert.notEqual(cache.begin('b'), null, 'the null entry is fetched again');
});

test('chunk cache: a read that started before the reset is ignored when it lands', async () => {
  const { createChunkCache } = await import('../../frontend/js/chat.js');
  const cache = createChunkCache();
  const old = cache.begin('a');
  cache.reset();
  const fresh = cache.begin('a');
  assert.notEqual(fresh, null);
  assert.deepEqual(cache.settle('a', old, null), { applied: false, idle: false });
  assert.equal(cache.map.has('a'), false, 'the stale null must not be cached');
  assert.deepEqual(cache.settle('a', fresh, { id: 'a' }), { applied: true, idle: true });
  assert.deepEqual(cache.map.get('a'), { id: 'a' });
});
