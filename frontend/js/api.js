// HTTP client for the Co-X backend. Contract: docs/CONTRACT.md section 3.

export class ApiError extends Error {
  constructor(message, { status = 0, detail = message } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

// FastAPI sends `detail` as a string for HTTPException and as a list of
// {loc, msg} objects for a 422 validation error. Turn either into one line.
function detailText(detail) {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map((d) => d?.msg ?? String(d)).join('; ');
  return '';
}

async function readBody(res) {
  try {
    return await res.json();
  } catch {
    return null;
  }
}

function withRoom(path, room) {
  return room ? `${path}?room=${encodeURIComponent(room)}` : path;
}

// onUnauthorized(err) runs on any 401 except a wrong join code, so the shell can show Join.
export function createApi({ baseUrl = '', fetchImpl = globalThis.fetch, onUnauthorized = null } = {}) {
  async function request(method, path, body) {
    const init = { method };
    if (body !== undefined) {
      init.headers = { 'Content-Type': 'application/json' };
      init.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetchImpl(baseUrl + path, init);
    } catch (err) {
      const detail = `Can't reach the Co-X backend (${err?.message || 'network error'}).`;
      throw new ApiError(detail, { status: 0, detail });
    }
    const data = await readBody(res);
    if (!res.ok) {
      const detail = detailText(data?.detail) || `Request failed with status ${res.status}`;
      const err = new ApiError(detail, { status: res.status, detail });
      if (res.status === 401 && path !== '/join' && typeof onUnauthorized === 'function') onUnauthorized(err);
      throw err;
    }
    return data;
  }

  return {
    health: () => request('GET', '/health'),
    // Session and story day.
    join: (code) => request('POST', '/join', { code }),
    leave: () => request('POST', '/leave'),
    me: () => request('GET', '/me'),
    setDay: (day) => request('POST', '/day', { day }),
    reset: () => request('POST', '/admin/reset'),
    // Access.
    collections: () => request('GET', '/collections'),
    setLevel: (id, level) => request('PUT', '/collections/' + encodeURIComponent(id) + '/level', { level }),
    access: (room) => request('GET', '/access/' + encodeURIComponent(room)),
    activity: () => request('GET', '/activity'),
    // Content, read in one room ("team" or "personal:<key>"). No room means the caller's default.
    status: (room) => request('GET', withRoom('/status', room)),
    chunks: (room) => request('GET', withRoom('/chunks', room)),
    chunk: (id, room) => request('GET', withRoom('/chunks/' + encodeURIComponent(id), room)),
    graph: (room) => request('GET', withRoom('/graph', room)),
    // Chat. A room is "team" or "personal:<key>"; after is the cursor from the last read (0 reads all).
    messages: (room, after = 0) => request('GET', '/rooms/' + encodeURIComponent(room) + '/messages?after=' + encodeURIComponent(Number(after) || 0)),
    post: (room, text) => request('POST', '/rooms/' + encodeURIComponent(room) + '/messages', { text }),
    pin: (id, kind) => request('POST', '/messages/' + encodeURIComponent(id) + '/pin', { kind }),
    share: (id) => request('POST', '/messages/' + encodeURIComponent(id) + '/share'),
    deleteMessage: (id) => request('DELETE', '/messages/' + encodeURIComponent(id)),
    retry: (id) => request('POST', '/messages/' + encodeURIComponent(id) + '/retry'),
    // Home, Competition and Draft.
    dashboard: () => request('GET', '/dashboard'),
    news: (room) => request('GET', withRoom('/news', room)),
    shareNews: (id) => request('POST', '/news/' + encodeURIComponent(id) + '/share'),
    competition: () => request('GET', '/competition'),
    finder: (text) => request('POST', '/finder', { text }),
    // Data tab: saved queries on the story day, and my layout of them.
    dataCatalog: () => request('GET', '/data/catalog'),
    dataQuery: (id) => request('GET', '/data/query/' + encodeURIComponent(id)),
    dataLayout: () => request('GET', '/data/layout'),
    saveDataLayout: (widgets) => request('PUT', '/data/layout', { widgets }),
    // The break dashboard: { on: false } with no alert, else building or ready.
    dataBreak: () => request('GET', '/data/break'),
  };
}

let unauthorizedHandler = null;
export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

export const api = createApi({ onUnauthorized: (err) => unauthorizedHandler?.(err) });
