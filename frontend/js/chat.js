// A chat room: the Team room and each Personal room share this. Spec sections 7 and 10.
//
// The thread polls GET /rooms/{room}/messages every 2 seconds while the tab is
// visible, asking only for what changed since the last cursor. When scope_key
// changes (a level or the story day moved), hidden and restored text doesn't bump
// the cursor, so it reads everything again.
//
// Messages render into keyed nodes, and a node is only replaced when what it shows
// changed, so a poll doesn't close an open menu or move the reader's scroll.

import { renderAnswer, docCitationIds, PIN_KINDS, PIN_NAME } from './brief.js';

export const POLL_MS = 2000;
export const HIDDEN = 'Hidden: a source was un-shared';
export const THINKING = 'Co-X is thinking';

const PIN_TONE = { decision: 'good', fact: 'info', open: 'warn' };
const MEMBER_KEYS = new Set(['rina', 'theo', 'ishan', 'dalia', 'peter']);

/* ---------- Pure render helpers ---------- */

function clock(ts) {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
}

function avatar(ui, m) {
  const key = m.kind === 'cox' ? 'cox' : MEMBER_KEYS.has(m.author) ? m.author : 'other';
  return `<span class="av av-${key}" aria-hidden="true">${ui.esc(ui.initials(m.author_name || ui.memberName(m.author)))}</span>`;
}

// Who may delete: the author, the owner of a personal room, the person who asked
// for a Co-X answer, or the admin in the team room. The server checks again.
// Cited chunks, fetched once each. `map` holds id -> chunk, or null when it couldn't be read.
// reset() drops everything, nulls included, and bumps the epoch so reads that started
// before it are ignored when they land.
export function createChunkCache() {
  const map = new Map();
  const fetching = new Set();
  let epoch = 0;
  return {
    map,
    // A token to settle with, or null when the id is cached or already being fetched.
    begin(id) {
      if (map.has(id) || fetching.has(id)) return null;
      fetching.add(id);
      return epoch;
    },
    // Store the result. Returns { applied, idle }: applied is false for a stale token;
    // idle is true when nothing else is in flight.
    settle(id, token, value) {
      if (token !== epoch) return { applied: false, idle: false };
      fetching.delete(id);
      map.set(id, value);
      return { applied: true, idle: !fetching.size };
    },
    reset() { map.clear(); fetching.clear(); epoch++; },
  };
}

export function canDelete(m, { me, room, askerOf }) {
  if (!me || m.kind === 'system') return false;
  if (m.author === me.member_key) return true;
  if (!me.is_admin && room === 'personal:' + me.member_key) return true;
  if (m.kind === 'cox' && askerOf(m) === me.member_key) return true;
  return !!me.is_admin && room === 'team';
}

export function canPin(m) {
  return m.kind !== 'system' && m.status === 'done' && !m.hidden;
}

function pinMenu(ui, m, pin) {
  const label = pin ? `Pinned: ${PIN_NAME[pin.kind] || pin.kind}` : 'Pin';
  return `<details class="pinmenu">
    <summary class="btn sm${pin ? ' on' : ''}" aria-label="${ui.esc(pin ? `${label}. Change the pin` : 'Pin this message')}">${ui.icon('pin')}${ui.esc(label)}</summary>
    <div class="pinopts" role="group" aria-label="Pin as">
      ${PIN_KINDS.map(([k, name]) => `<button class="segbtn" type="button" data-pin-kind="${k}" data-msg-id="${ui.esc(m.id)}" aria-pressed="${pin?.kind === k}">${ui.esc(name)}</button>`).join('')}
    </div>
  </details>`;
}

function newsCard(ui, n) {
  const href = ui.safeUrl(n.link);
  const headline = href
    ? `<a class="news-h" href="${ui.esc(href)}" target="_blank" rel="noopener noreferrer">${ui.esc(n.headline)}</a>`
    : `<span class="news-h">${ui.esc(n.headline)}</span>`;
  const meta = [n.company, n.publisher, n.date ? ui.timeLabel(n.date) : ''].filter(Boolean).map(ui.esc).join(' · ');
  const inside = Array.isArray(n.inside) && n.inside.length
    ? `<ul class="news-in">${n.inside.map((q) => `<li><span>${ui.esc(q.quote)}</span>${ui.chunkButton(q.chunk_id, `${q.title}${q.owner_name ? ' · ' + q.owner_name : ''}`, { quote: q.quote, room: 'team' })}</li>`).join('')}</ul>`
    : `<p class="muted">${ui.esc(n.nothing_internal || 'Nothing internal on this yet')}</p>`;
  return `<div class="newscard">
    <div class="row">${ui.chip(n.label || n.tag, n.tag === 'Real' ? 'info' : 'warn')}<span class="muted">${meta}</span></div>
    ${headline}
    <span class="eyebrow">From inside Refoldly</span>
    ${inside}
  </div>`;
}

// One message as HTML. `ctx`: { ui, me, room, pin, chunks, askerOf, personal }.
export function renderMessage(m, ctx) {
  const { ui } = ctx;
  const id = ui.esc(m.id);
  if (m.kind === 'system') {
    return `<div class="msg-sys" data-msg="${id}" role="note"><span>${ui.esc(m.body)}</span></div>`;
  }
  const isCox = m.kind === 'cox';
  const mine = !isCox && ctx.me && m.author === ctx.me.member_key;
  const name = m.author_name || ui.memberName(m.author);
  let content;
  if (m.hidden) {
    content = `<p class="hidden-note">${ui.icon('access')}<span>${ui.esc(HIDDEN)}</span></p>`;
  } else if (isCox && m.status === 'pending') {
    content = `<p class="thinking-line"><span class="thinking" aria-hidden="true"><i></i><i></i><i></i></span><span>${ui.esc(THINKING)}</span></p>`;
  } else if (isCox && m.status !== 'done') {
    content = `<div class="msg-err" role="alert">${ui.icon('warn')}<span>${ui.esc(m.body || "Co-X couldn't answer that.")}</span>
      ${m.can_retry ? `<button class="btn sm" type="button" data-msg-act="retry" data-msg-id="${id}">${ui.icon('refresh')}Retry</button>` : ''}</div>`;
  } else if (isCox) {
    content = renderAnswer(ui, m, { room: ctx.room, chunks: ctx.chunks });
  } else if (m.news) {
    content = newsCard(ui, m.news);
  } else {
    content = `<div class="say">${ui.richText(m.body)}</div>`;
  }

  const acts = [];
  if (canPin(m)) acts.push(pinMenu(ui, m, ctx.pin));
  if (ctx.personal && isCox && m.status === 'done' && !m.hidden) {
    acts.push(`<button class="btn sm" type="button" data-msg-act="share" data-msg-id="${id}">${ui.icon('share')}Share to team</button>`);
  }
  if (canDelete(m, ctx)) {
    acts.push(`<button class="btn sm" type="button" data-msg-act="delete" data-msg-id="${id}" aria-label="Delete this message">${ui.icon('trash')}<span class="hide-xs">Delete</span></button>`);
  }
  const tags = [];
  if (mine) tags.push('<span class="you">you</span>');
  if (m.kind === 'share') tags.push(`<span class="tag">${ui.icon('share')}Shared from a personal room</span>`);

  return `<article class="msg msg-${ui.esc(m.kind)}${mine ? ' mine' : ''}${m.hidden ? ' is-hidden' : ''}" data-msg="${id}" data-status="${ui.esc(m.status)}">
    ${avatar(ui, m)}
    <div class="msg-main">
      <div class="msg-h"><b>${ui.esc(name)}</b>${tags.join('')}<time datetime="${ui.esc(m.created_at)}" title="${ui.esc(ui.timeLabel(m.created_at))}">${ui.esc(clock(m.created_at))}</time></div>
      ${content}
      ${acts.length ? `<div class="msg-acts">${acts.join('')}</div>` : ''}
    </div>
  </article>`;
}

function whoCard(ui, me) {
  const rows = ui.MEMBERS.map((p) => {
    const you = me && p.key === me.member_key;
    return `<li${you ? ' class="is-you"' : ''}><span class="av av-${p.key}" aria-hidden="true">${ui.esc(ui.initials(p.name))}</span>
      <span class="who-t"><b>${ui.esc(p.name)}</b><span class="muted">${ui.esc(p.title)}</span></span>${you ? '<span class="you">you</span>' : ''}</li>`;
  }).join('');
  return `<section class="card mini side-card" aria-labelledby="side-who"><h2 id="side-who">Who's here</h2>
    <ul class="who-list">${rows}</ul>
    ${me?.is_admin ? '<p class="muted small">You\'re signed in as the admin.</p>' : ''}</section>`;
}

function sourcesCard(ui, access, { personal }) {
  const title = personal ? 'What Co-X can read here' : 'Shared with the team';
  const blurb = personal
    ? 'Everything shared with the team, plus your private collections. Change these on the Access screen.'
    : 'Co-X reads these collections in this room, by person. Nobody\'s private collections.';
  let body;
  if (!access) body = '<div class="loading"><span class="spin" aria-hidden="true"></span>Loading…</div>';
  else if (access.error) body = `<p class="muted">${ui.esc(access.error)}</p>`;
  else {
    const byOwner = new Map();
    for (const c of access.collections || []) {
      if (!byOwner.has(c.owner)) byOwner.set(c.owner, []);
      byOwner.get(c.owner).push(c);
    }
    const order = [...ui.MEMBERS.map((p) => p.key), ...[...byOwner.keys()].filter((k) => !MEMBER_KEYS.has(k))];
    const groups = order.filter((k) => byOwner.has(k)).map((k) => `<li><div class="src-who"><span class="av av-${MEMBER_KEYS.has(k) ? ui.esc(k) : 'other'}" aria-hidden="true">${ui.esc(ui.initials(ui.memberName(k)))}</span><b>${ui.esc(ui.memberName(k))}</b><span class="muted">${byOwner.get(k).length}</span></div>
        <ul class="src-cols">${byOwner.get(k).map((c) => `<li>${ui.esc(c.name)}${c.level === 'private' ? ui.chip('Private', 'warn') : ''}</li>`).join('')}</ul></li>`).join('');
    body = groups ? `<ul class="src-list">${groups}</ul>` : '<p class="muted">Nothing is shared here yet.</p>';
  }
  return `<section class="card mini side-card" aria-labelledby="side-src"><div><h2 id="side-src">${ui.esc(title)}</h2><p class="muted small">${ui.esc(blurb)}</p></div>${body}</section>`;
}

function pinsCard(ui, pins) {
  const list = pins.length
    ? `<ul class="pin-list">${pins.map((p) => `<li><button class="pin-item" type="button" data-goto="${ui.esc(p.message_id)}">
        <span class="row">${ui.chip(PIN_NAME[p.kind] || p.kind, PIN_TONE[p.kind] || 'plain')}<span class="muted small">${ui.esc(p.author_name || '')}${p.pinned_by_name ? ', pinned by ' + ui.esc(p.pinned_by_name) : ''}</span></span>
        <span class="pin-text">${ui.esc(p.text)}</span></button></li>`).join('')}</ul>`
    : '<p class="muted small">Nothing pinned yet. Pin a message as a Decision, Fact or Open question and Co-X keeps it in mind.</p>';
  return `<section class="card mini side-card" aria-labelledby="side-pins"><div><h2 id="side-pins">Pins</h2><p class="muted small">Co-X reads every pin here (newest 20) when it answers.</p></div>${list}</section>`;
}

/* ---------- The room ---------- */

const COPY = {
  team: {
    title: 'Team room',
    sub: 'Everyone sees this thread. Co-X answers when someone writes @Co-X, and it reads only what people have shared with the team.',
    placeholder: 'Message the team',
    hint: 'Write @Co-X to ask Co-X. Enter sends, Shift+Enter adds a line.',
    empty: 'No messages yet. Say hello, or ask Co-X something with @Co-X.',
  },
  personal: {
    title: 'Personal room',
    sub: "Only you see this room. Co-X answers every message here from what's shared with the team plus your private collections. Share an answer when the team should see it.",
    placeholder: 'Ask Co-X',
    hint: 'Co-X answers every message here. Enter sends, Shift+Enter adds a line.',
    empty: "Ask Co-X anything. It reads what's shared with the team and your private collections.",
  },
};

export function mountRoom(el, ctx, { room, kind }) {
  const { ui, api, me } = ctx;
  const personal = kind === 'personal';
  const copy = COPY[kind];

  el.innerHTML = `<div class="chat chat-${kind}">
    <div class="ph"><div><h1>${ui.esc(copy.title)}</h1><p class="sub">${ui.esc(copy.sub)}</p></div></div>
    <div class="chatgrid">
      <section class="card chatmain" aria-label="${ui.esc(copy.title)}">
        <div class="chat-status" data-chat-status role="status" hidden></div>
        <div class="thread" data-thread role="log" aria-label="Messages" tabindex="0"><div class="loading"><span class="spin" aria-hidden="true"></span>Loading…</div></div>
        <form class="composer" data-composer>
          <div class="composer-row">
            <textarea name="text" rows="1" maxlength="4000" placeholder="${ui.esc(copy.placeholder)}" aria-label="${ui.esc(copy.placeholder)}" aria-describedby="composer-hint"></textarea>
            <button class="btn primary" type="submit" aria-label="Send">${ui.icon('send')}<span class="hide-xs">Send</span></button>
          </div>
          <p class="composer-hint" id="composer-hint">${personal ? '' : `<button class="mention-btn" type="button" data-mention>@Co-X</button>`}<span>${ui.esc(copy.hint)}</span></p>
        </form>
      </section>
      <aside class="chatside" aria-label="Room context">
        ${personal ? '' : whoCard(ui, me)}
        <div data-side-pins>${pinsCard(ui, [])}</div>
        <div data-side-sources>${sourcesCard(ui, null, { personal })}</div>
      </aside>
    </div>
  </div>`;

  const thread = el.querySelector('[data-thread]');
  const statusEl = el.querySelector('[data-chat-status]');
  const form = el.querySelector('[data-composer]');
  const input = form.querySelector('textarea');
  const sendBtn = form.querySelector('button[type="submit"]');
  const sourcesEl = el.querySelector('[data-side-sources]');
  const pinsEl = el.querySelector('[data-side-pins]');

  const st = {
    alive: true,
    loaded: false,
    msgs: new Map(),       // id -> message
    pins: [],
    cursor: 0,
    scopeKey: null,
    day: me?.day ?? null,
    chunks: createChunkCache(),
    nodes: new Map(),      // id -> { sig, node }
    timer: null,
    inFlight: false,
    pinsSig: '',
    sending: false,
    epoch: 0,              // bumped by every local change, so a poll that started before it is dropped
  };

  const askerOf = (m) => st.msgs.get(m.reply_to)?.author;

  /* ----- render ----- */

  function nearBottom() {
    return thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80;
  }

  function scrollToBottom() {
    thread.scrollTop = thread.scrollHeight;
  }

  function renderThread({ forceBottom = false } = {}) {
    const stick = forceBottom || nearBottom();
    const pinByMsg = new Map(st.pins.map((p) => [p.message_id, p]));
    const ids = [...st.msgs.keys()].sort((a, b) => a - b);
    if (!ids.length) {
      st.nodes.clear();
      thread.innerHTML = `<div class="thread-empty">${ui.icon(personal ? 'personal' : 'team', 'ic empty-ic')}<p>${ui.esc(copy.empty)}</p></div>`;
      return;
    }
    if (!st.nodes.size) thread.innerHTML = '';   // the empty note, the spinner or an error card
    const keep = new Set(ids);
    for (const [id, { node }] of st.nodes) {
      if (!keep.has(id)) { node.remove(); st.nodes.delete(id); }
    }
    let i = 0;
    for (const id of ids) {
      const m = st.msgs.get(id);
      const pin = pinByMsg.get(id) || null;
      const cited = m.kind === 'cox' && m.status === 'done' && !m.hidden ? docCitationIds(m) : [];
      const sig = JSON.stringify([m, pin?.kind, cited.map((c) => st.chunks.map.has(c))]);
      let entry = st.nodes.get(id);
      if (!entry || entry.sig !== sig) {
        const tpl = document.createElement('template');
        tpl.innerHTML = renderMessage(m, { ui, me, room, pin, chunks: st.chunks.map, askerOf, personal }).trim();
        const node = tpl.content.firstElementChild;
        if (entry) entry.node.replaceWith(node);
        entry = { sig, node };
        st.nodes.set(id, entry);
      }
      const at = thread.children[i];
      if (at !== entry.node) thread.insertBefore(entry.node, at || null);
      i++;
    }
    if (stick) scrollToBottom();
  }

  function renderPins() {
    const sig = JSON.stringify(st.pins);
    if (sig === st.pinsSig) return;
    st.pinsSig = sig;
    pinsEl.innerHTML = pinsCard(ui, st.pins);
  }

  function render(opts) {
    if (!st.alive) return;
    renderThread(opts);
    renderPins();
    fetchCitedChunks();
  }

  function setStatus(text) {
    statusEl.hidden = !text;
    statusEl.textContent = text || '';
  }

  /* ----- cited chunks: fetched once each, so claims get their source chips ----- */

  function fetchCitedChunks() {
    for (const m of st.msgs.values()) {
      if (m.kind !== 'cox' || m.status !== 'done' || m.hidden) continue;
      for (const id of docCitationIds(m)) {
        const token = st.chunks.begin(id);
        if (token === null) continue;
        api.chunk(id, room)
          .then((c) => c, () => null)
          .then((c) => { const r = st.chunks.settle(id, token, c); if (r.idle && st.alive) renderThread(); });
      }
    }
  }

  /* ----- sources panel ----- */

  async function loadAccess() {
    let data;
    try {
      data = await api.access(room);
    } catch (err) {
      if (err?.status === 401) return;
      data = { error: "Couldn't load what Co-X can read here." };
    }
    if (st.alive) sourcesEl.innerHTML = sourcesCard(ui, data, { personal });
  }

  /* ----- polling ----- */

  function upsert(list) {
    for (const m of list || []) {
      if (!m || m.id == null) continue;
      if (m.status === 'deleted') st.msgs.delete(m.id);
      else st.msgs.set(m.id, m);
    }
  }

  function apply(data, full) {
    if (full) st.msgs = new Map();
    upsert(data.messages);
    st.pins = Array.isArray(data.pins) ? data.pins : [];
    st.cursor = Number(data.cursor) || 0;
    const scopeChanged = st.scopeKey !== null && st.scopeKey !== data.scope_key;
    st.scopeKey = data.scope_key;
    // A level or day change can restore an answer whose chunks were cached as unreadable
    // (null) while it was hidden. Drop the cache so they're fetched again before render.
    if (scopeChanged) st.chunks.reset();
    if (data.day != null && data.day !== st.day) {
      st.day = data.day;
      ctx.refreshMe?.().catch(() => {});   // someone moved the story day: keep the topbar honest
    }
    return scopeChanged;
  }

  function schedule(ms = POLL_MS) {
    clearTimeout(st.timer);
    st.timer = null;
    if (st.alive && !document.hidden) st.timer = setTimeout(poll, ms);
  }

  async function poll() {
    if (!st.alive || st.inFlight) return;
    if (document.hidden) { clearTimeout(st.timer); st.timer = null; return; }
    st.inFlight = true;
    const epoch = st.epoch;
    let stale = false;
    try {
      const after = st.loaded ? st.cursor : 0;
      let data = await api.messages(room, after);
      let full = after === 0;
      if (st.alive && st.scopeKey !== null && data.scope_key !== st.scopeKey && !full) {
        // A level or the day moved: hidden and restored text doesn't bump the cursor.
        data = await api.messages(room, 0);
        full = true;
      }
      if (!st.alive) return;
      // Something was posted, pinned or retried while this read was in flight:
      // the read may predate it, so drop it and read again now. The cursor didn't move.
      if (epoch !== st.epoch) { stale = true; return; }
      const first = !st.loaded;
      const scopeChanged = apply(data, full);
      st.loaded = true;
      setStatus('');
      render({ forceBottom: first });
      if (scopeChanged) loadAccess();
    } catch (err) {
      if (err?.status === 401) { st.alive = false; return; }   // the shell shows Join
      if (!st.alive) return;
      if (!st.loaded) {
        thread.innerHTML = ui.errorCard({ title: "Couldn't load this room", body: err?.detail || String(err) });
      }
      setStatus("Can't reach Co-X right now. Trying again.");
    } finally {
      st.inFlight = false;
      schedule(stale ? 50 : POLL_MS);
    }
  }

  function onVisibility() {
    if (document.hidden) { clearTimeout(st.timer); st.timer = null; }
    else poll();
  }

  /* ----- sending ----- */

  function autogrow() {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 160) + 'px';
  }

  async function send() {
    const text = input.value.trim();
    if (!text || st.sending) return;
    st.sending = true;
    sendBtn.disabled = true;
    try {
      const res = await api.post(room, text);
      if (!st.alive) return;
      st.epoch++;
      upsert([res.message, res.reply]);
      input.value = '';
      autogrow();
      render({ forceBottom: true });
    } catch (err) {
      if (err?.status !== 401) ui.toast(err?.detail || "Couldn't send that.");
    } finally {
      st.sending = false;
      sendBtn.disabled = false;
      if (st.alive) input.focus();
    }
  }

  /* ----- actions ----- */

  function openSharePreview(m) {
    const drawer = ui.openDrawer(`<div><div class="eyebrow">Share to team</div><h2>Post this answer to the team room?</h2></div>
      <p class="muted">It posts as your message, without its source links. If it used someone else's collection and they un-share it, it's hidden for everyone again. You can delete it any time.</p>
      <div class="share-preview">${ui.richText(m.body)}</div>
      <div class="row"><button class="btn primary" type="button" data-share-confirm>${ui.icon('share')}Post to team</button>
      <button class="btn" type="button" data-share-cancel>Cancel</button></div>`);
    if (!drawer) return;
    drawer.onclick = async (e) => {
      const t = e.target instanceof Element ? e.target : null;
      if (t?.closest('[data-share-cancel]')) { ui.closeDrawer(); return; }
      const ok = t?.closest('[data-share-confirm]');
      if (!ok || ok.disabled) return;
      ok.disabled = true;
      try {
        await api.share(m.id);
        ui.closeDrawer();
        ui.toast('Posted to the team room.');
      } catch (err) {
        ok.disabled = false;
        if (err?.status !== 401) ui.toast(err?.detail || "Couldn't share that.");
      }
    };
  }

  async function act(name, id) {
    const m = st.msgs.get(id);
    if (!m) return;
    try {
      if (name === 'retry') {
        const res = await api.retry(id);
        st.epoch++;
        upsert([res.message]);
        render();
      } else if (name === 'delete') {
        if (!window.confirm('Delete this message for everyone?')) return;
        await api.deleteMessage(id);
        st.epoch++;
        st.msgs.delete(id);
        st.pins = st.pins.filter((p) => p.message_id !== id);
        render();
        ui.toast('Deleted.');
      } else if (name === 'share') {
        openSharePreview(m);
      }
    } catch (err) {
      if (err?.status !== 401) ui.toast(err?.detail || "That didn't work.");
    }
  }

  async function pinAs(id, kind, btn) {
    btn.closest('details')?.removeAttribute('open');
    try {
      const res = await api.pin(id, kind);
      st.epoch++;
      st.pins = [res.pin, ...st.pins.filter((p) => p.message_id !== id)];
      render();
      ui.toast(`Pinned as ${PIN_NAME[kind] || kind}.`);
    } catch (err) {
      if (err?.status !== 401) ui.toast(err?.detail || "Couldn't pin that.");
    }
  }

  function goTo(id) {
    const node = st.nodes.get(id)?.node;
    if (!node) return;
    node.scrollIntoView({ block: 'center', behavior: 'smooth' });
    node.classList.remove('flash');
    void node.offsetWidth;
    node.classList.add('flash');
  }

  function onClick(e) {
    const t = e.target instanceof Element ? e.target : null;
    if (!t) return;
    const pinBtn = t.closest('[data-pin-kind]');
    if (pinBtn) { pinAs(Number(pinBtn.dataset.msgId), pinBtn.dataset.pinKind, pinBtn); return; }
    const a = t.closest('[data-msg-act]');
    if (a) { act(a.dataset.msgAct, Number(a.dataset.msgId)); return; }
    const go = t.closest('[data-goto]');
    if (go) { goTo(Number(go.dataset.goto)); return; }
    if (t.closest('[data-mention]')) {
      if (!/@co-x\b/i.test(input.value)) input.value = '@Co-X ' + input.value.replace(/^\s+/, '');
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
      autogrow();
    }
  }

  // Only one pin menu open at a time.
  function onToggle(e) {
    const d = e.target;
    if (d instanceof HTMLDetailsElement && d.classList.contains('pinmenu') && d.open) {
      el.querySelectorAll('details.pinmenu[open]').forEach((o) => { if (o !== d) o.open = false; });
    }
  }

  function onKeydown(e) {
    if (e.target === input && e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  }

  function onSubmit(e) {
    e.preventDefault();
    send();
  }

  el.addEventListener('click', onClick);
  el.addEventListener('toggle', onToggle, true);
  form.addEventListener('submit', onSubmit);
  input.addEventListener('keydown', onKeydown);
  input.addEventListener('input', autogrow);
  document.addEventListener('visibilitychange', onVisibility);

  loadAccess();
  poll();

  return () => {
    st.alive = false;
    clearTimeout(st.timer);
    el.removeEventListener('click', onClick);
    el.removeEventListener('toggle', onToggle, true);
    document.removeEventListener('visibilitychange', onVisibility);
  };
}
