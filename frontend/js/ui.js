// Shared render helpers. Contract: docs/CONTRACT.md section 3, `ui.js`.
// Everything except toast, openDrawer, closeDrawer and openChunk is a pure string builder.

import { api } from './api.js';

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

export function esc(s) {
  if (s === null || s === undefined) return '';
  return String(s).replace(/[&<>"']/g, (c) => ESC[c]);
}

// Same stroke icons as the Vaults artifact (24px grid, 2px round stroke).
const svg = (paths, cls = 'ic') =>
  `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;

const ICONS = {
  ask: '<path d="M4 5h16v11H9l-5 4z"/>',
  topics: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="12" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8.5 6h4a3 3 0 0 1 3 3v.5M8.5 18h4a3 3 0 0 0 3-3v-.5"/>',
  sources: '<path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0zM12 17v5"/>',
  plug: '<path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0zM12 17v5"/>',
  doc: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
  spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"/>',
  send: '<path d="M4 12l16-8-6 17-3-7z"/>',
  warn: '<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17.5v.1"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.3-4.9L4 8"/><path d="M4 3v5h5"/><path d="M4 13a8 8 0 0 0 14.3 4.9L20 16"/><path d="M20 21v-5h-5"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
  home: '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/>',
  team: '<circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2.5"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 14.2c2.8 0 5 1.9 5 5.3"/>',
  personal: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-3.9 3.1-7 7-7s7 3.1 7 7"/>',
  access: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  competition: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  data: '<ellipse cx="12" cy="5.5" rx="7" ry="2.5"/><path d="M5 5.5v13c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-13"/><path d="M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>',
  draft: '<path d="M4 20l1-4L16.5 4.5a2 2 0 0 1 3 3L8 19z"/><path d="M14.5 6.5l3 3"/>',
  leave: '<path d="M10 4H5v16h5"/><path d="M15 8l4 4-4 4M19 12H9"/>',
  // Extra names the shell uses for the theme toggle.
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  // Chat (Team and Personal).
  pin: '<path d="M9 3h6l-1 6 4 4H6l4-4z"/><path d="M12 13v8"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  share: '<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 13v7h14v-7"/>',
};

export function icon(name, cls = 'ic') {
  const paths = ICONS[name];
  return paths ? svg(paths, cls) : '';
}

// source_type -> [css suffix, letter, readable name]
const SOURCES = {
  slack_message: ['slack', 'S', 'Slack'],
  email: ['email', 'E', 'Email'],
  meeting: ['meeting', 'M', 'Meeting'],
  document: ['pdf', 'D', 'Document'],
  meeting_transcript: ['meeting', 'M', 'Meeting'],
  project_document: ['pdf', 'P', 'PDF'],
  supplier_document: ['docx', 'W', 'Word doc'],
};

// The five people at Refoldly (fictional), in rail order. Used to name a collection's
// owner and for the Team room's "Who's here" list. Fixed, like the dataset.
export const MEMBERS = Object.freeze([
  { key: 'rina', name: 'Rina Castellan', title: 'CEO' },
  { key: 'theo', name: 'Theo Marlowe', title: 'VP Product' },
  { key: 'ishan', name: 'Ishan Veras', title: 'VP Tech' },
  { key: 'dalia', name: 'Dalia Okafor', title: 'VP Marketing' },
  { key: 'peter', name: 'Peter Lindqvist', title: 'VP Data and Finance' },
]);
const MEMBER_NAMES = { ...Object.fromEntries(MEMBERS.map((m) => [m.key, m.name])), admin: 'Admin', cox: 'Co-X' };

export function memberName(key) {
  return MEMBER_NAMES[key] || key || '';
}

// Two letters for an avatar: "Rina Castellan" -> "RC", "Co-X" -> "CX".
export function initials(name) {
  const parts = String(name || '').split(/[\s-]+/).filter(Boolean);
  return ((parts[0]?.[0] || '') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase() || '?';
}

// A link target only if it's http or https. Anything else (javascript:, data:, relative) is null.
export function safeUrl(url) {
  if (typeof url !== 'string' || !/^https?:\/\//i.test(url.trim())) return null;
  try {
    const u = new URL(url.trim());
    return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : null;
  } catch {
    return null;
  }
}

// Escape text, turn http(s) URLs into links, and mark "@Co-X" mentions. Returns HTML.
const URL_RE = /\bhttps?:\/\/[^\s<>"']+/gi;
const TRAILING = /[.,;:!?)\]]+$/;
function markMentions(escaped) {
  return escaped.replace(/@co-x\b/gi, (m) => `<span class="mention">${m}</span>`);
}
export function richText(text) {
  const s = text === null || text === undefined ? '' : String(text);
  let out = '';
  let last = 0;
  for (const m of s.matchAll(URL_RE)) {
    let raw = m[0];
    const trail = raw.match(TRAILING)?.[0] || '';
    if (trail) raw = raw.slice(0, -trail.length);
    const href = safeUrl(raw);
    out += markMentions(esc(s.slice(last, m.index)));
    out += href
      ? `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(raw)}</a>`
      : esc(raw);
    last = m.index + raw.length;
  }
  return out + markMentions(esc(s.slice(last)));
}

// The room name for a scope switch value.
export function roomFor(scope, me) {
  return scope === 'personal' && me && !me.is_admin ? 'personal:' + me.member_key : 'team';
}

export function storyDate(day) {
  return `Nov ${Number(day)}`;
}

// The source types in display order (Slack, email, meetings, PDF, Word).
export const SOURCE_ORDER = Object.freeze(Object.keys(SOURCES));

// What the active provider means, for chips and cards. Every field is plain text, so escape on output.
//   providerInfo(status) -> { name, model, tone, label, blurb }
//   name: 'offline' | 'openai' | the raw provider string | 'unknown' when status is null
//   tone: 'warn' for offline, 'good' for openai, 'bad' for anything else or a null status
export function providerInfo(status) {
  const name = status?.provider || 'unknown';
  const model = status?.model || '';
  if (name === 'offline') {
    return { name, model, tone: 'warn', label: 'Offline mode', blurb: 'Rules-based, with no language model. Answers only quote sentences from the sources.' };
  }
  if (name === 'openai') {
    return { name, model, tone: 'good', label: 'OpenAI', blurb: 'Chat answers use the language model. Everything else is computed.' };
  }
  if (!status) {
    return { name, model, tone: 'bad', label: 'Backend offline', blurb: "Co-X can't reach the backend, so the provider isn't known." };
  }
  return { name, model, tone: 'bad', label: `Unknown provider: ${name}`, blurb: "The backend reported a provider this app doesn't recognize." };
}

export function sourceName(sourceType) {
  return SOURCES[sourceType]?.[2] ?? (sourceType ? String(sourceType).replace(/_/g, ' ') : 'Source');
}

export function sourceBadge(sourceType) {
  const s = SOURCES[sourceType];
  if (!s) return `<span class="sb s-other" title="${esc(sourceName(sourceType))}">?</span>`;
  return `<span class="sb s-${s[0]}" title="${esc(s[2])}">${s[1]}</span>`;
}

const TONES = new Set(['good', 'warn', 'bad', 'info', 'plain']);

export function chip(text, tone = 'plain') {
  const t = TONES.has(tone) ? tone : 'plain';
  return `<span class="chip ${t}">${esc(text)}</span>`;
}

// `room` sets which room the drawer reads the chunk in (the shell's Team or Personal switch otherwise).
export function chunkButton(chunkId, label, { sourceType, quote, cited, room } = {}) {
  const attrs = [`class="srcbtn${cited ? ' cited' : ''}"`, `type="button"`, `data-chunk="${esc(chunkId)}"`];
  if (room) attrs.push(`data-room="${esc(room)}"`);
  if (quote) attrs.push(`data-quote="${esc(quote)}"`);
  attrs.push(`title="${esc(cited ? 'Cited source: ' : 'Open source: ')}${esc(label || chunkId)}"`);
  return `<button ${attrs.join(' ')}>${sourceType ? sourceBadge(sourceType) : ''}<span>${esc(label || chunkId)}</span></button>`;
}

export function emptyState({
  title = 'Nothing here yet',
  body = '',
} = {}) {
  return `<div class="card empty">${icon('doc', 'ic empty-ic')}<h2>${esc(title)}</h2>${body ? `<p class="muted">${esc(body)}</p>` : ''}</div>`;
}

// A segmented choice: options are [value, label]; the current one has aria-pressed="true".
// `attr` is the data attribute that carries the value, e.g. 'data-scope'.
export function segmented(options, current, attr, label) {
  return `<div class="seg" role="group" aria-label="${esc(label)}">${options.map(([v, l]) =>
    `<button class="segbtn" type="button" ${attr}="${esc(v)}" aria-pressed="${v === current}">${esc(l)}</button>`).join('')}</div>`;
}

// Stand-in for a screen that a later build fills in.
export function comingSoon(title, note = 'Coming in the next build') {
  return `<div class="ph"><div><h1>${esc(title)}</h1></div></div>
    <div class="card empty">${icon('spark', 'ic empty-ic')}<h2>${esc(note)}</h2></div>`;
}

// Extra helper (not in the contract): the error card views show when a call fails.
export function errorCard({ title = 'Something went wrong', body = '', retry = true } = {}) {
  const btn = retry ? `<button class="btn" type="button" data-act="retry">${icon('refresh')}Try again</button>` : '';
  return `<div class="card empty err" role="alert">${icon('warn', 'ic empty-ic')}<h2>${esc(title)}</h2>${body ? `<p class="muted">${esc(body)}</p>` : ''}${btn}</div>`;
}

// Extra helper (not in the contract): a readable timestamp, or the raw value if it doesn't parse.
// A date-only "YYYY-MM-DD" is a calendar date, so it's read as local midnight. new Date() would
// read it as UTC midnight and show the day before anywhere west of UTC.
export function timeLabel(ts) {
  if (!ts) return '';
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ts).trim());
  const d = dateOnly ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3])) : new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts);
  const hasTime = /T\d|\d:\d/.test(String(ts));
  const opts = { year: 'numeric', month: 'short', day: 'numeric' };
  if (hasTime) Object.assign(opts, { hour: 'numeric', minute: '2-digit' });
  return d.toLocaleString(undefined, opts);
}

/* ---------- DOM helpers ---------- */

let toastTimer;
export function toast(message) {
  let el = document.getElementById('toast');
  if (!el) {
    el = document.createElement('div');
    el.id = 'toast';
    el.className = 'toast';
    el.setAttribute('role', 'status');
    document.body.append(el);
  }
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3200);
}

let lastFocus = null;
let drawerToken = 0;

function drawerHost() {
  let host = document.getElementById('drawer');
  if (!host) {
    host = document.createElement('div');
    host.id = 'drawer';
    document.body.append(host);
  }
  return host;
}

export function openDrawer(html) {
  const host = drawerHost();
  const open = host.querySelector('.drawer');
  if (open) {
    // Already open: swap the content only, so focus and scroll position on the frame stay put.
    open.querySelector('.drawer-body').innerHTML = html;
    open.scrollTop = 0;
    return open;
  }
  lastFocus = document.activeElement;
  host.innerHTML = `<div class="scrim in" data-drawer-close></div>
    <aside class="drawer in" role="dialog" aria-modal="true" aria-label="Details" tabindex="-1">
      <button class="x" type="button" data-drawer-close aria-label="Close details">${icon('x')}<span>Close</span></button>
      <div class="drawer-body">${html}</div>
    </aside>`;
  host.querySelectorAll('[data-drawer-close]').forEach((b) => b.addEventListener('click', closeDrawer));
  host.querySelector('.drawer .x')?.focus({ preventScroll: true });
  document.body.classList.add('drawer-open');
  return host.querySelector('.drawer');
}

export function closeDrawer() {
  drawerToken++;
  const host = document.getElementById('drawer');
  if (!host || !host.firstChild) return false;
  host.innerHTML = '';
  document.body.classList.remove('drawer-open');
  if (lastFocus && document.contains(lastFocus)) lastFocus.focus({ preventScroll: true });
  lastFocus = null;
  return true;
}

export function isDrawerOpen() {
  return !!document.querySelector('#drawer .drawer');
}

// Wrap the first match of `highlight` in <mark>. Exact (case-insensitive) first,
// then a whitespace-tolerant match, since evidence quotes can differ in spacing.
function markText(text, highlight) {
  const q = (highlight || '').trim();
  if (!q) return { html: esc(text), found: false };
  let start = text.toLowerCase().indexOf(q.toLowerCase());
  let len = q.length;
  if (start < 0) {
    const pattern = q.split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+');
    const m = new RegExp(pattern, 'i').exec(text);
    if (m) { start = m.index; len = m[0].length; }
  }
  if (start < 0) return { html: esc(text), found: false };
  return {
    html: esc(text.slice(0, start)) + '<mark>' + esc(text.slice(start, start + len)) + '</mark>' + esc(text.slice(start + len)),
    found: true,
  };
}

function chunkMeta(c) {
  const bits = [`<span class="row" style="gap:6px">${sourceBadge(c.source_type)}<span>${esc(sourceName(c.source_type))}</span></span>`];
  if (c.author) bits.push(`<span>${esc(c.author)}</span>`);
  if (c.timestamp) bits.push(`<time datetime="${esc(c.timestamp)}">${esc(timeLabel(c.timestamp))}</time>`);
  return `<div class="cmeta">${bits.join('<span class="dot-sep" aria-hidden="true">·</span>')}</div>`;
}

export async function openChunk(chunkId, { highlight, room } = {}) {
  const token = ++drawerToken;
  openDrawer(`<div class="eyebrow">Source</div><h2>Loading source…</h2><p class="muted mono">${esc(chunkId)}</p>`);
  // openDrawer doesn't bump the token, so a newer openChunk or a close wins the race.
  let c;
  try {
    c = await api.chunk(chunkId, room);
  } catch (err) {
    if (token !== drawerToken) return;
    const missing = err?.status === 404;
    openDrawer(`<div class="eyebrow">Source</div><h2>${missing ? "This source isn't in the index" : "Couldn't load this source"}</h2>
      <p class="muted">${esc(missing ? "It either doesn't exist or isn't shared with this room." : err?.detail || 'The backend did not answer.')}</p>
      <p class="muted mono">${esc(chunkId)}</p>`);
    return;
  }
  if (token !== drawerToken) return;
  const { html, found } = markText(c.text || '', highlight);
  const quoteNote = highlight && !found
    ? `<div class="quote-miss"><span class="eyebrow">Quoted passage</span><p>${esc(highlight)}</p><span class="muted">This exact wording isn't in the chunk text, so nothing is highlighted below.</span></div>`
    : '';
  const meta = c.metadata && typeof c.metadata === 'object' ? Object.entries(c.metadata).filter(([, v]) => v !== null && v !== '' && typeof v !== 'object') : [];
  const drawer = openDrawer(`<div><div class="eyebrow">Source</div><h2>${esc(c.label || c.id)}</h2></div>
    ${chunkMeta(c)}
    ${quoteNote}
    <div class="ctext">${html}</div>
    <div class="cfoot"><span class="mono">${esc(c.id)}</span>${c.source ? `<span class="muted">${esc(c.source)}</span>` : ''}</div>
    ${meta.length ? `<details class="cmeta-more"><summary>Metadata</summary><dl>${meta.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl></details>` : ''}`);
  drawer?.querySelector('mark')?.scrollIntoView({ block: 'center' });
}
