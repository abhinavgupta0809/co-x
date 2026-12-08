// Frontend API client seam (docs/CONTRACT.md section 3, `api.js`).
// Every test goes through createApi() with a stubbed fetchImpl. Nothing reaches the network.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApi, ApiError } from '../../frontend/js/api.js';

// A stub fetch that records each call and answers with a canned response.
function stubFetch({ status = 200, body = {} } = {}) {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url, init });
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => body,
      text: async () => JSON.stringify(body),
    };
  };
  return { fetchImpl, calls };
}

test('health() GETs /health on the base URL and returns the parsed body', async () => {
  const { fetchImpl, calls } = stubFetch({ body: { status: 'healthy' } });
  const api = createApi({ baseUrl: 'http://127.0.0.1:8101', fetchImpl });

  const result = await api.health();

  assert.deepEqual(result, { status: 'healthy' });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'http://127.0.0.1:8101/health');
  assert.equal(calls[0].init.method ?? 'GET', 'GET');
});

// Routes, methods and bodies come from docs/CONTRACT.md section 2.
const ROUTES = [
  ['status', [], 'GET', '/status', undefined],
  ['status', ['team'], 'GET', '/status?room=team', undefined],
  ['join', ['abc 123'], 'POST', '/join', { code: 'abc 123' }],
  ['leave', [], 'POST', '/leave', undefined],
  ['me', [], 'GET', '/me', undefined],
  ['setDay', [13], 'POST', '/day', { day: 13 }],
  ['reset', [], 'POST', '/admin/reset', undefined],
  ['collections', [], 'GET', '/collections', undefined],
  ['setLevel', ['finance-fee-model', 'team'], 'PUT', '/collections/finance-fee-model/level', { level: 'team' }],
  ['access', ['team'], 'GET', '/access/team', undefined],
  ['access', ['personal:rina'], 'GET', '/access/personal%3Arina', undefined],
  ['activity', [], 'GET', '/activity', undefined],
  ['chunks', [], 'GET', '/chunks', undefined],
  ['chunks', ['personal:theo'], 'GET', '/chunks?room=personal%3Atheo', undefined],
  ['chunk', ['slack-006_chunk_0'], 'GET', '/chunks/slack-006_chunk_0', undefined],
  ['chunk', ['c1', 'team'], 'GET', '/chunks/c1?room=team', undefined],
  ['graph', [], 'GET', '/graph', undefined],
  ['graph', ['team'], 'GET', '/graph?room=team', undefined],
  // Chat (docs/CONTRACT.md section 2, Chat).
  ['messages', ['team'], 'GET', '/rooms/team/messages?after=0', undefined],
  ['messages', ['personal:theo', 17], 'GET', '/rooms/personal%3Atheo/messages?after=17', undefined],
  ['post', ['team', '@Co-X hi'], 'POST', '/rooms/team/messages', { text: '@Co-X hi' }],
  ['pin', [12, 'decision'], 'POST', '/messages/12/pin', { kind: 'decision' }],
  ['share', [12], 'POST', '/messages/12/share', undefined],
  ['deleteMessage', [12], 'DELETE', '/messages/12', undefined],
  ['dashboard', [], 'GET', '/dashboard', undefined],
  ['news', ['personal:rina'], 'GET', '/news?room=personal%3Arina', undefined],
  ['shareNews', ['rn-1'], 'POST', '/news/rn-1/share', undefined],
  ['competition', [], 'GET', '/competition', undefined],
  ['finder', ['Fees 2.0'], 'POST', '/finder', { text: 'Fees 2.0' }],
  ['retry', [12], 'POST', '/messages/12/retry', undefined],
];

for (const [name, args, method, path, body] of ROUTES) {
  test(`${name}(${args.map((a) => JSON.stringify(a)).join(', ')}) sends ${method} ${path}`, async () => {
    const { fetchImpl, calls } = stubFetch({ body: { ok: true } });
    const api = createApi({ baseUrl: 'http://127.0.0.1:8101', fetchImpl });

    const result = await api[name](...args);

    assert.deepEqual(result, { ok: true });
    assert.equal(calls[0].url, `http://127.0.0.1:8101${path}`);
    assert.equal(calls[0].init.method ?? 'GET', method);
    if (body === undefined) assert.equal(calls[0].init.body, undefined);
    else {
      assert.deepEqual(JSON.parse(calls[0].init.body), body);
      assert.equal(new Headers(calls[0].init.headers).get('content-type'), 'application/json');
    }
  });
}

test('a 401 calls onUnauthorized once and still rejects with ApiError 401', async () => {
  const { fetchImpl } = stubFetch({ status: 401, body: { detail: 'Join with your code first.' } });
  const seen = [];
  const api = createApi({ fetchImpl, onUnauthorized: (err) => seen.push(err) });

  await assert.rejects(api.me(), { name: 'ApiError', status: 401, detail: 'Join with your code first.' });
  assert.equal(seen.length, 1);
  assert.equal(seen[0].status, 401);
});

test('a wrong join code (401 from /join) does not trigger onUnauthorized', async () => {
  const { fetchImpl } = stubFetch({ status: 401, body: { detail: "That code didn't work." } });
  let called = 0;
  const api = createApi({ fetchImpl, onUnauthorized: () => { called++; } });

  await assert.rejects(api.join('nope'), { status: 401, detail: "That code didn't work." });
  assert.equal(called, 0);
});

test('other errors (403, 500) do not trigger onUnauthorized', async () => {
  for (const status of [403, 404, 500]) {
    const { fetchImpl } = stubFetch({ status, body: { detail: 'x' } });
    let called = 0;
    const api = createApi({ fetchImpl, onUnauthorized: () => { called++; } });
    await assert.rejects(api.me());
    assert.equal(called, 0);
  }
});

test('chunk(id) URL-encodes ids that carry reserved characters', async () => {
  const { fetchImpl, calls } = stubFetch();
  const api = createApi({ fetchImpl });

  await api.chunk('meeting 2026/11 #2.txt_chunk_0');

  assert.equal(calls[0].url, '/chunks/meeting%202026%2F11%20%232.txt_chunk_0');
});

test('a 404 from chunk(id) rejects with ApiError status 404', async () => {
  const { fetchImpl } = stubFetch({ status: 404, body: { detail: 'Chunk not found: nope' } });
  const api = createApi({ fetchImpl });

  await assert.rejects(api.chunk('nope'), { name: 'ApiError', status: 404, detail: 'Chunk not found: nope' });
});

test('a network failure rejects with ApiError status 0, not a raw TypeError', async () => {
  const fetchImpl = async () => {
    throw new TypeError('fetch failed');
  };
  const api = createApi({ fetchImpl });

  await assert.rejects(api.status(), (err) => {
    assert.ok(err instanceof ApiError);
    assert.equal(err.status, 0);
    assert.equal(typeof err.detail, 'string');
    assert.ok(err.detail.length > 0);
    return true;
  });
});

test('a 422 validation error (FastAPI list detail) becomes a readable ApiError', async () => {
  const body = { detail: [{ loc: ['body', 'code'], msg: 'Code must not be blank', type: 'value_error' }] };
  const { fetchImpl } = stubFetch({ status: 422, body });
  const api = createApi({ fetchImpl });

  await assert.rejects(api.join('   '), { name: 'ApiError', status: 422, detail: 'Code must not be blank' });
});

test('a 500 with a non-JSON body still rejects with ApiError status 500', async () => {
  const fetchImpl = async () => ({
    ok: false,
    status: 500,
    json: async () => { throw new SyntaxError('Unexpected token I'); },
  });
  const api = createApi({ fetchImpl });

  await assert.rejects(api.graph(), (err) => err instanceof ApiError && err.status === 500 && err.detail.length > 0);
});
