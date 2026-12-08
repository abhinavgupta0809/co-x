// Home: the signed-in person's dashboard and news cards on the current story day.
// Spec sections 8 and 10. Widgets arrive already ordered by the backend; the only
// thing this view decides is how to draw them and which news cards to show first.

export const NEWS_CAP = 5;
export const DAY_POLL_MS = 4000;

/* ---------- pure helpers (tested in tests/frontend/views.test.mjs) ---------- */

// Most relevant to this viewer first: full before brief, then cards whose first quote is the
// viewer's own document, then the best inside-half match score, then urgency, then newer date.
export function rankCards(cards) {
  const full = (c) => (c.level === 'full' ? 0 : 1);
  const own = (c) => (c.first_own ? 0 : 1);
  const score = (c) => Number(c.best_score) || 0;
  return [...(cards || [])].sort((a, b) =>
    full(a) - full(b)
    || own(a) - own(b)
    || score(b) - score(a)
    || (Number(b.urgency) || 0) - (Number(a.urgency) || 0)
    || String(b.date || '').localeCompare(String(a.date || '')));
}

const num = (v) => (v !== null && v !== '' && Number.isFinite(Number(v)) ? Number(v) : null);

// A small line chart as inline SVG. Every number goes through Number(), so nothing
// from the payload reaches the markup as text. Returns '' with fewer than two points.
export function sparkline(ui, values, { baseline = null, label = '' } = {}) {
  const pts = (Array.isArray(values) ? values : []).map(num).filter((v) => v !== null);
  if (pts.length < 2) return '';
  const base = num(baseline);
  const W = 132;
  const H = 36;
  const pad = 4;
  const all = base === null ? pts : [...pts, base];
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  const span = hi - lo || 1;
  const x = (i) => pad + (i * (W - pad * 2)) / (pts.length - 1);
  const y = (v) => H - pad - ((v - lo) / span) * (H - pad * 2);
  const line = pts.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const last = pts.length - 1;
  const baseLine = base === null ? '' : `<line class="sp-base" x1="${pad}" x2="${W - pad}" y1="${y(base).toFixed(1)}" y2="${y(base).toFixed(1)}"/>`;
  const aria = `${label ? label + ', ' : ''}last ${pts.length} days: ${pts.join(', ')}${base === null ? '' : `. Baseline ${Math.round(base * 10) / 10}`}`;
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${ui.esc(aria)}">${baseLine}<polyline class="sp-line" points="${line}"/><circle class="sp-dot" cx="${x(last).toFixed(1)}" cy="${y(pts[last]).toFixed(1)}" r="2.6"/></svg>`;
}

const SPLIT_TITLES = {
  steps: 'Where buyers quit',
  by_version: 'Completion by app version',
  fee_group: 'Completion by fee group',
  app_version: 'Completion by app version',
  platform: 'Completion by platform',
};

function splitTable(ui, key, rows) {
  const items = Object.entries(rows || {}).map(([name, v]) => {
    const pct = num(v?.pct);
    const n = num(v?.n);
    return `<li><span>${ui.esc(name)}</span><b>${pct === null ? '' : ui.esc(pct.toFixed(1)) + '%'}</b>${n === null ? '' : `<span class="muted">${ui.esc(n.toLocaleString('en-US'))}</span>`}</li>`;
  }).join('');
  return `<div class="wg-split"><div class="eyebrow">${ui.esc(SPLIT_TITLES[key] || key)}</div><ul>${items}</ul></div>`;
}

function detailHtml(ui, w) {
  const d = w.detail;
  if (!d || typeof d !== 'object') return '';
  const { esc } = ui;
  const fmt = (n) => esc((num(n) ?? 0).toLocaleString('en-US'));
  if (w.id === 'revenue_at_risk') {
    return `<p class="muted">${fmt(d.orders)} orders lost x $${esc((num(d.fee_per_order) ?? 0).toFixed(2))} fee per order</p>`;
  }
  if (w.id === 'prd_assumption') {
    return `<p class="muted">${fmt(d.repriced)} of ${fmt(d.live_at_launch)} launch listings repriced. The plan said ${esc(d.planned)}.</p>`;
  }
  if (w.id === 'releases') {
    const since = d.live_since ? `Live since ${esc(ui.storyDate(d.live_since))}.` : '';
    const roll = d.fee_rollback_day ? ` Fee rollback ${esc(ui.storyDate(d.fee_rollback_day))}.` : '';
    return `<p class="muted">${since}${roll}</p>`;
  }
  if (w.id === 'who_owns_it' && Array.isArray(d.owners)) {
    return `<ul class="wg-owners">${d.owners.map((o) => `<li><span>${esc(ui.memberName(o.member))}</span><span class="muted">${esc(o.area)}</span>${o.linked ? ui.chip('shared', 'good') : ''}</li>`).join('')}</ul>`;
  }
  if (w.id === 'company_news' && Array.isArray(d.items)) {
    return `<ul class="wg-owners">${d.items.map((i) => `<li><span>${esc(i.headline)}</span>${ui.chip(i.tag || 'Simulated', 'warn')}</li>`).join('')}</ul>`;
  }
  if (w.id === 'data_checks') return '';
  // Anything shaped like { label: { pct, n } } is a split.
  const splits = Object.entries(d).filter(([, v]) => v && typeof v === 'object' && Object.values(v).every((r) => r && typeof r === 'object' && 'pct' in r));
  return splits.map(([k, rows]) => splitTable(ui, k, rows)).join('');
}

function quoteHtml(ui, q, room) {
  if (!q || !q.text) return '';
  const chunk = q.doc_id ? ui.chunkButton(q.chunk_id || `${q.doc_id}_chunk_0`, q.title || q.doc_id, { quote: q.text, room }) : '';
  return `<figure class="wg-quote"><blockquote>${ui.esc(q.text)}</blockquote><figcaption>${chunk}</figcaption></figure>`;
}

// "48.1% (-22.4%)" -> main "48.1%", note "-22.4%".
function splitText(text) {
  const m = /^(.*?)\s*\(([^()]*)\)$/.exec(String(text ?? ''));
  return m ? { main: m[1], note: m[2] } : { main: String(text ?? ''), note: '' };
}

export function widgetHtml(ui, w, index, { room } = {}) {
  const { esc } = ui;
  if (w.id === 'fees2_link') {
    return `<article class="card wg wg-link" data-widget="${esc(w.id)}" data-pos="${index + 1}">
      <div class="wg-top"><h2>${esc(w.title)}</h2></div>
      <p class="wg-main">${esc(w.text)}</p>
      <div class="row"><button class="btn primary" type="button" data-nav="draft">${ui.icon('draft')}Open the draft</button></div>
    </article>`;
  }
  const { main, note } = splitText(w.text);
  const change = num(w.change);
  const changeChip = change === null ? '' : `<span class="chip plain" title="Against the days 3 to 9 baseline">${change > 0 ? '+' : ''}${esc(change)}%</span>`;
  const noteHtml = note && change === null ? `<span class="muted wg-note">${esc(note)}</span>` : '';
  return `<article class="card wg" data-widget="${esc(w.id)}" data-pos="${index + 1}">
    <div class="wg-top"><span class="wg-n" aria-hidden="true">${index + 1}</span><h2>${esc(w.title)}</h2>${changeChip}</div>
    <div class="wg-row"><p class="wg-main">${esc(main)}</p>${noteHtml}${sparkline(ui, w.spark, { baseline: w.baseline, label: w.title })}</div>
    ${detailHtml(ui, w)}
    ${quoteHtml(ui, w.quote, room)}
  </article>`;
}

function insideHtml(ui, card, room) {
  const { esc } = ui;
  const inside = Array.isArray(card.inside) ? card.inside : [];
  if (!inside.length) return `<p class="muted nc-none">Nothing internal on this yet</p>`;
  return `<div class="nc-inside"><div class="eyebrow">Why you</div>
    <ul>${inside.map((i) => `<li>${i.own ? ui.chip('Yours', 'info') : ''}
      <span class="nc-q">${esc(i.quote)}</span>
      ${ui.chunkButton(i.chunk_id || `${i.doc_id}_chunk_0`, i.title || i.doc_id, { quote: i.quote, room })}</li>`).join('')}</ul></div>`;
}

export function newsCardHtml(ui, card, { room } = {}) {
  const { esc } = ui;
  const real = card.tag === 'Real';
  const full = card.level === 'full';
  const href = real ? ui.safeUrl(card.link) : null;
  const tag = ui.chip(real ? (card.label || `Real, saved ${ui.timeLabel(card.saved)}`) : 'Simulated', real ? 'info' : 'warn');
  const meta = [card.company, card.publisher, ui.timeLabel(card.date)].filter(Boolean).map(esc).join(' · ');
  const link = href ? `<a class="nc-link" href="${esc(href)}" target="_blank" rel="noopener noreferrer">Read at ${esc(card.publisher || 'the publisher')}</a>` : '';
  const body = full
    ? `${card.summary ? `<p>${esc(card.summary)}</p>` : ''}
       ${card.outside_line ? `<p class="nc-out"><span class="eyebrow">Outside</span> ${esc(card.outside_line)}</p>` : ''}
       ${insideHtml(ui, card, room)}
       ${card.can_share === false ? '' : `<div class="row"><button class="btn sm" type="button" data-share-news="${esc(card.id)}">${ui.icon('share')}Share to team</button></div>`}`
    : '';
  return `<article class="card nc nc-${full ? 'full' : 'brief'}" data-news="${esc(card.id)}" data-tag="${esc(card.tag)}" data-level="${esc(card.level)}">
    <div class="row between">${tag}${full ? '' : '<span class="muted nc-lvl">Brief</span>'}</div>
    <h3>${esc(card.headline)}</h3>
    <p class="muted nc-meta">${meta}</p>
    ${link}
    ${body}
  </article>`;
}

export function newsColumnHtml(ui, cards, { showAll = false, room } = {}) {
  const ranked = rankCards(cards);
  const shown = showAll ? ranked : ranked.slice(0, NEWS_CAP);
  const toggle = ranked.length > NEWS_CAP
    ? `<button class="link" type="button" data-news-toggle aria-expanded="${showAll}">${showAll ? `Show the top ${NEWS_CAP}` : `Show all ${ranked.length}`}</button>`
    : '';
  const list = shown.length
    ? shown.map((c) => newsCardHtml(ui, c, { room })).join('')
    : `<div class="card mini"><p class="muted">No news for you today.</p></div>`;
  return `<div class="row between"><h2 class="sech">In the news</h2>${toggle}</div>${list}`;
}

export function homeHtml(ui, { dash, cards, newsError = '', showAll = false, room }) {
  const banner = dash.alert && dash.banner
    ? `<div class="banner" role="status">${ui.icon('warn')}<span><b>${ui.esc(dash.banner)}</b>${dash.banner_note ? ' ' + ui.esc(dash.banner_note) : ''}</span><button class="link banner-link" type="button" data-nav="data" data-break-link>See the break dashboard</button></div>`
    : '';
  const widgets = (dash.widgets || []).map((w, i) => widgetHtml(ui, w, i, { room })).join('');
  const news = newsError
    ? `<h2 class="sech">In the news</h2>${ui.errorCard({ title: "Couldn't load the news", body: newsError, retry: false })}`
    : newsColumnHtml(ui, cards, { showAll, room });
  return `<div class="ph"><div><h1>Home</h1><p class="sub">Your numbers and news for ${ui.esc(ui.storyDate(dash.day))}. What's on top changes when something breaks.</p></div></div>
    ${banner}
    <div class="home-grid"><div class="home-widgets" data-widgets>${widgets}</div><aside class="home-news" data-news-col aria-label="In the news">${news}</aside></div>`;
}

/* ---------- the view ---------- */

export default {
  id: 'home',
  label: 'Home',
  icon: 'home',

  async mount(el, ctx) {
    const { api, ui, me } = ctx;
    if (me?.is_admin) {
      el.innerHTML = `<div class="ph"><div><h1>Home</h1></div></div>${ui.emptyState({ title: 'The admin has no dashboard', body: 'Join as one of the five people to see a dashboard and news. The admin can still use Access and Competition.' })}`;
      return undefined;
    }
    const room = `personal:${me.member_key}`;
    const st = { alive: true, day: me.day, showAll: false, token: 0, cards: [], dash: null, newsError: '', timer: null, scopeKey: null };

    function draw(flash) {
      if (!st.alive || !st.dash) return;
      el.innerHTML = homeHtml(ui, { dash: st.dash, cards: st.cards, newsError: st.newsError, showAll: st.showAll, room });
      if (flash) el.querySelector('[data-widgets]')?.classList.add('reflow');
    }

    async function load(flash = false) {
      const token = ++st.token;
      const [d, n] = await Promise.allSettled([api.dashboard(), api.news(room)]);
      if (!st.alive || token !== st.token) return;
      if (d.status === 'rejected') {
        if (!st.dash) el.innerHTML = ui.errorCard({ title: "Couldn't load your dashboard", body: d.reason?.detail || String(d.reason) });
        return;
      }
      st.dash = d.value;
      st.day = d.value.day;
      // On a break day, ask for the break dashboard so Co-X starts writing it before anyone opens Data.
      if (d.value.alert) api.dataBreak?.().catch(() => {});
      st.cards = n.status === 'fulfilled' ? n.value.cards || [] : [];
      st.newsError = n.status === 'rejected' ? n.reason?.detail || String(n.reason) : '';
      draw(flash);
    }

    // The room's scope_key changes when what I can read changes (anyone shares, un-shares or
    // hides something) or the story day moves. A read after a cursor nobody has reached
    // returns no messages, so this is one small call.
    async function scopeKeyNow() {
      try { return (await api.messages(room, 2 ** 31 - 1)).scope_key ?? null; } catch { return null; }
    }

    // Someone (or another tab) moved the story day or the access: read again, no reload.
    async function checkDay() {
      if (!st.alive || document.hidden) return;
      try {
        const [m, key] = await Promise.all([api.me(), scopeKeyNow()]);
        if (!st.alive) return;
        const keyMoved = key !== null && st.scopeKey !== null && key !== st.scopeKey;
        if (key !== null) st.scopeKey = key;
        if (m.day !== st.day || keyMoved) {
          if (m.day !== st.day) ctx.refreshMe?.().catch(() => {});
          await load(true);
        }
      } catch { /* the next tick tries again */ }
    }

    async function share(btn) {
      btn.disabled = true;
      try {
        await api.shareNews(btn.dataset.shareNews);
        ui.toast('Posted to the team room.');
      } catch (err) {
        ui.toast(err?.status === 429 ? err.detail : `Couldn't share that: ${err?.detail || err}`);
      } finally {
        btn.disabled = false;
      }
    }

    function onClick(e) {
      const t = e.target instanceof Element ? e.target : null;
      if (!t) return;
      if (t.closest('[data-news-toggle]')) {
        st.showAll = !st.showAll;
        draw(false);
        el.querySelector('[data-news-toggle]')?.focus();
        return;
      }
      const btn = t.closest('[data-share-news]');
      if (btn) share(btn);
    }

    el.addEventListener('click', onClick);
    // Started together, key first, so the dashboard is never older than the key it's compared with.
    const keyAtStart = scopeKeyNow();
    await load();
    st.scopeKey = await keyAtStart;
    st.timer = setInterval(checkDay, DAY_POLL_MS);
    return () => {
      st.alive = false;
      clearInterval(st.timer);
      el.removeEventListener('click', onClick);
    };
  },
};
