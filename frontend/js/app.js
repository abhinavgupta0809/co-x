// Shell: rail, topbar, hash router and the global click handlers.
// Contract: docs/CONTRACT.md section 3.

import { api, setUnauthorizedHandler } from './api.js';
import * as ui from './ui.js';

const { esc, icon } = ui;

// Rail order is fixed: Home, Data, Team, Personal, Access, Competition, Draft, Topics, Sources.
// `scoped` views get a Team or Personal switch above them.
const VIEWS = [
  { id: 'home', label: 'Home', icon: 'home' },
  { id: 'data', label: 'Data', icon: 'data' },
  { id: 'team', label: 'Team', icon: 'team' },
  { id: 'personal', label: 'Personal', icon: 'personal' },
  { id: 'access', label: 'Access', icon: 'access' },
  { id: 'competition', label: 'Competition', icon: 'competition' },
  { id: 'draft', label: 'Draft', icon: 'draft' },
  { id: 'topics', label: 'Topics', icon: 'topics', scoped: true },
  { id: 'sources', label: 'Sources', icon: 'sources', scoped: true },
];
const DEFAULT_VIEW = 'home';
const DAY_MIN = 1;
const DAY_MAX = 30;

const $ = (s) => document.querySelector(s);

const state = {
  view: DEFAULT_VIEW,
  params: {},
  me: null,            // GET /me, or null when nobody has joined
  scope: null,         // 'team' | 'personal', for the scoped views
  status: null,
  backendDown: false,
  statusError: null,
  cleanup: null,
  mountToken: 0,
};

function currentRoom() {
  return ui.roomFor(state.scope, state.me);
}

/* ---------- theme: system / light / dark, saved in localStorage ---------- */

const THEMES = ['system', 'light', 'dark'];
const THEME_ICON = { system: 'monitor', light: 'sun', dark: 'moon' };
const THEME_NAME = { system: 'Match system', light: 'Light', dark: 'Dark' };

function nextTheme(t) {
  return THEMES[(THEMES.indexOf(t) + 1) % THEMES.length];
}

function savedTheme() {
  try {
    const t = localStorage.getItem('cox-theme');
    return t === 'light' || t === 'dark' ? t : 'system';
  } catch {
    return 'system';
  }
}

function applyTheme(t) {
  const root = document.documentElement;
  if (t === 'system') delete root.dataset.theme;
  else root.dataset.theme = t;
  try {
    if (t === 'system') localStorage.removeItem('cox-theme');
    else localStorage.setItem('cox-theme', t);
  } catch { /* storage blocked: the choice lasts for this page only */ }
}

/* ---------- routing ---------- */

function parseHash(hash = location.hash) {
  const raw = hash.replace(/^#/, '');
  const [path, query = ''] = raw.split('?');
  const id = VIEWS.some((v) => v.id === path) ? path : DEFAULT_VIEW;
  return { id, params: Object.fromEntries(new URLSearchParams(query)) };
}

function hashFor(id, params = {}) {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '')).toString();
  return '#' + id + (q ? '?' + q : '');
}

function navigate(id, params = {}) {
  const next = hashFor(id, params);
  if (location.hash === next) mountCurrent();
  else location.hash = next; // hashchange mounts it
}

/* ---------- rail + topbar ---------- */

function renderRail() {
  $('#rail').innerHTML = `<div class="railin"><div class="brand"><span class="mark" aria-hidden="true">CX</span><span>Co-X</span></div>
    ${VIEWS.map((v) => `<button class="navbtn" type="button" data-nav="${v.id}" aria-label="${v.label}" ${state.view === v.id ? 'aria-current="page"' : ''}>${icon(v.icon)}<span>${v.label}</span></button>`).join('')}
    <div class="railfoot"><span>Refoldly is a made-up company. Everything in this demo is simulated.</span></div></div>`;
}

const PROVIDER_ICON = { offline: 'plug', openai: 'spark' };

function providerChip(s) {
  const p = ui.providerInfo(s);
  const model = p.model ? ` · ${p.model}` : '';
  const extra = p.name === 'openai' ? `<span class="long">${esc(model)}</span>` : '';
  return `<span class="chip hide-sm ${p.tone}" title="${esc(p.blurb + model)}">${icon(PROVIDER_ICON[p.name] || 'warn')}${esc(p.label)}${extra}</span>`;
}

function dayControl() {
  const day = state.me?.day ?? 9;
  return `<label class="daybox" title="Story day. Moving it changes what everyone sees.">
      <span class="daylabel">Day <b data-day-label>${esc(ui.storyDate(day))}</b></span>
      <input type="range" name="day" min="${DAY_MIN}" max="${DAY_MAX}" step="1" value="${esc(day)}" aria-label="Story day" aria-valuetext="${esc(ui.storyDate(day))}" data-day>
    </label>`;
}

function renderTopbar() {
  const v = VIEWS.find((x) => x.id === state.view);
  const s = state.status;
  const theme = savedTheme();
  const next = nextTheme(theme);
  let chips = '';
  if (state.backendDown) {
    chips = `<span class="chip bad" title="${esc(state.statusError || '')}">${icon('warn')}Backend offline</span>
      <button class="iconbtn sm" type="button" data-act="retry" aria-label="Check the backend again" title="Check again">${icon('refresh')}</button>`;
  } else if (s) {
    chips = providerChip(s);
  }
  const who = state.me
    ? `<span class="chip plain who" title="${esc(state.me.title)}">${icon('personal')}<span>${esc(state.me.name)}</span></span>
       <button class="iconbtn" type="button" data-act="leave" aria-label="Leave the demo" title="Leave">${icon('leave')}</button>`
    : '';
  $('#topbar').innerHTML = `<div class="crumb">${esc(v?.label || '')}</div>
    <div class="tb-right">${state.me ? dayControl() : ''}${chips}${who}
      <button class="iconbtn" type="button" data-act="theme" aria-label="Theme: ${THEME_NAME[theme]}. Switch to ${THEME_NAME[next]}." title="Theme: ${THEME_NAME[theme]}">${icon(THEME_ICON[theme])}</button>
    </div>`;
}

function scopeBar() {
  const date = ui.storyDate(state.me?.day ?? 9);
  const room = state.scope === 'team' || state.me?.is_admin ? 'the team room' : 'your personal room';
  const switcher = state.me?.is_admin
    ? ''
    : ui.segmented([['team', 'Team'], ['personal', 'Personal']], state.scope, 'data-scope', 'Which room to read');
  return `<div class="scopebar">${switcher}<span class="muted">Showing what Co-X can read in ${esc(room)} on ${esc(date)}.</span></div>`;
}

/* ---------- session and status ---------- */

async function refreshStatus() {
  try {
    state.status = await api.status(currentRoom());
    state.backendDown = false;
    state.statusError = null;
  } catch (err) {
    state.status = null;
    // A 401 means the session ended; the unauthorized handler already showed Join.
    state.backendDown = err?.status !== 401 && err?.status !== 403;
    state.statusError = err?.detail || String(err);
  }
  renderTopbar();
  return state.status;
}

function setJoinMode(on) {
  $('.app').dataset.mode = on ? 'join' : 'app';
}

async function showJoin() {
  state.me = null;
  state.scope = null;   // the next person in this tab starts on their own default
  state.mountToken++;
  if (typeof state.cleanup === 'function') {
    try { state.cleanup(); } catch (e) { console.error(e); }
  }
  state.cleanup = null;
  ui.closeDrawer();
  setJoinMode(true);
  renderRail();
  renderTopbar();
  const main = $('#main');
  main.innerHTML = '';
  const el = document.createElement('div');
  el.className = 'view view-in';
  el.dataset.view = 'join';
  main.append(el);
  const mod = await import('./views/join.js');
  await mod.default.mount(el, { api, ui, onJoined: start });
}

// Load who I am. Resolves to false (and shows Join) when there's no session.
async function loadMe() {
  try {
    state.me = await api.me();
  } catch (err) {
    if (err?.status === 401) return false;
    state.me = null;
    state.backendDown = true;
    state.statusError = err?.detail || String(err);
    throw err;
  }
  if (!state.scope) state.scope = state.me.is_admin ? 'team' : 'personal';
  return true;
}

async function start() {
  try {
    if (!(await loadMe())) { await showJoin(); return; }
  } catch (err) {
    setJoinMode(false);
    renderRail();
    renderTopbar();
    $('#main').innerHTML = viewError("Can't reach the backend", err);
    return;
  }
  setJoinMode(false);
  await mountCurrent();
}

/* ---------- mounting views ---------- */

function viewError(title, err) {
  return ui.errorCard({ title, body: err?.message ? `${err.message}` : '' });
}

async function mountCurrent() {
  if (!state.me) return showJoin();
  const { id, params } = parseHash();
  const def = VIEWS.find((v) => v.id === id);
  state.view = id;
  state.params = params;
  const token = ++state.mountToken;
  setJoinMode(false);
  renderRail();
  renderTopbar();
  ui.closeDrawer();

  if (typeof state.cleanup === 'function') {
    try { state.cleanup(); } catch (e) { console.error(e); }
  }
  state.cleanup = null;

  const main = $('#main');
  main.innerHTML = '';
  if (def.scoped) main.insertAdjacentHTML('beforeend', scopeBar());
  const el = document.createElement('div');
  el.className = 'view view-in';
  el.dataset.view = id;
  el.innerHTML = '<div class="loading"><span class="spin" aria-hidden="true"></span>Loading…</div>';
  main.append(el);

  // Keep the story day current (someone else may have moved it), then read status for this room.
  try { state.me = await api.me(); } catch (err) { if (err?.status === 401) return; }
  if (token !== state.mountToken) return;
  renderTopbar();
  await refreshStatus();
  if (token !== state.mountToken) return;

  const label = def.label;
  let mod;
  try {
    mod = await import(`./views/${id}.js`);
  } catch (err) {
    console.error(err);
    if (token === state.mountToken) el.innerHTML = viewError(`The ${label} view didn't load`, err);
    return;
  }
  if (token !== state.mountToken) return;
  const view = mod?.default;
  if (!view || typeof view.mount !== 'function') {
    el.innerHTML = viewError(`The ${label} view didn't load`, new Error('The module has no default export with a mount() function.'));
    return;
  }

  const ctx = {
    api, ui, params, status: state.status, navigate, refreshStatus,
    me: state.me, room: currentRoom(), scope: state.scope,
    // Views that change the day-dependent or level-dependent world call this to redraw the shell.
    refreshMe: async () => { state.me = await api.me(); renderTopbar(); return state.me; },
  };
  try {
    el.innerHTML = '';
    const cleanup = await view.mount(el, ctx);
    if (token === state.mountToken) state.cleanup = cleanup;
    else if (typeof cleanup === 'function') cleanup();
  } catch (err) {
    console.error(err);
    if (token === state.mountToken) el.innerHTML = viewError(`The ${label} view hit an error`, err);
  }
}

/* ---------- global actions ---------- */

async function changeDay(input) {
  const day = Number(input.value);
  if (!Number.isInteger(day) || day === state.me?.day) return;
  input.disabled = true;
  try {
    await api.setDay(day);
    state.me = { ...state.me, day };
    ui.toast(`Story day is ${ui.storyDate(day)}.`);
  } catch (err) {
    if (err?.status !== 401) ui.toast(`Couldn't change the day: ${err?.detail || err}`);
  }
  await mountCurrent();
  $('#topbar [data-day]')?.focus();
}

async function leave() {
  try { await api.leave(); } catch { /* already out */ }
  state.scope = null;
  history.replaceState(null, '', location.pathname);
  await showJoin();
}

document.addEventListener('click', (e) => {
  const t = e.target instanceof Element ? e.target : null;
  if (!t) return;

  const nav = t.closest('[data-nav]');
  if (nav) { navigate(nav.dataset.nav); return; }

  const scope = t.closest('[data-scope]');
  if (scope) {
    if (state.scope !== scope.dataset.scope) {
      state.scope = scope.dataset.scope;
      mountCurrent();
    }
    return;
  }

  const chunk = t.closest('[data-chunk]');
  if (chunk) {
    e.preventDefault();
    ui.openChunk(chunk.dataset.chunk, { highlight: chunk.dataset.quote, room: chunk.dataset.room || currentRoom() });
    return;
  }

  const entity = t.closest('[data-entity]');
  if (entity) {
    e.preventDefault();
    navigate('topics', { entity: entity.dataset.entity });
    return;
  }

  const act = t.closest('[data-act]');
  if (!act) return;
  const a = act.dataset.act;
  if (a === 'retry') { e.preventDefault(); if (state.me) mountCurrent(); else start(); }
  else if (a === 'leave') { e.preventDefault(); leave(); }
  else if (a === 'theme') {
    const next = nextTheme(savedTheme());
    applyTheme(next);
    renderTopbar();
    ui.toast(`Theme: ${THEME_NAME[next]}.`);
    $('#topbar [data-act="theme"]')?.focus();
  }
});

// The slider label follows the thumb; the day is set when the thumb is let go.
document.addEventListener('input', (e) => {
  const t = e.target;
  if (t instanceof Element && t.matches('[data-day]')) {
    const label = ui.storyDate(t.value);
    $('[data-day-label]').textContent = label;
    t.setAttribute('aria-valuetext', label);
  }
});
document.addEventListener('change', (e) => {
  const t = e.target;
  if (t instanceof Element && t.matches('[data-day]')) changeDay(t);
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && ui.isDrawerOpen()) {
    ui.closeDrawer();
    e.preventDefault();
  }
});

window.addEventListener('hashchange', () => {
  mountCurrent();
  window.scrollTo(0, 0);
});

// Any 401 after boot means the session ended.
setUnauthorizedHandler(() => { if (state.me) showJoin(); });

start();
