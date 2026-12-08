// Data: the signed-in person's charts over Refoldly's database (Simulated), as it stood on the
// story day. The backend runs saved queries against day-filtered views; this view only draws
// them and keeps the person's layout: which charts, in what order, drawn how. While the break
// alert is on, a Break section on top shows the queries Co-X wrote about it (or saved ones).

export const DAY_POLL_MS = 4000;
export const BREAK_POLL_MS = 2000;
export const MAX_SERIES = 8;
export const MAX_BARS = 40;
export const MAX_TABLE_ROWS = 100;
const CHART_NAMES = { line: 'Line', bar: 'Bar', table: 'Table' };

/* ---------- pure helpers (tested in tests/frontend/data.test.mjs) ---------- */

const num = (v) => (v !== null && v !== '' && typeof v !== 'boolean' && Number.isFinite(Number(v)) ? Number(v) : null);

export function fmt(v) {
  const n = num(v);
  if (n === null) return v === null || v === undefined ? '' : String(v);
  if (n === 0) return '0';   // SQLite's ROUND can give -0.0
  return Number.isInteger(n) ? n.toLocaleString('en-US') : n.toLocaleString('en-US', { maximumFractionDigits: 2 });
}

// "2026-11-13" or "2026-11-13 09:00:00" -> "Nov 13". Anything else comes back as given.
export function dayLabel(v) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v ?? ''));
  if (!m) return String(v ?? '');
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  return `${months[Number(m[2]) - 1] || m[2]} ${Number(m[3])}`;
}

// Which charts make sense for a result: a day first column can be a line, a category a bar,
// and anything is a table. With no rows, the saved query's usual hint decides.
export function chartOptions(result) {
  const kinds = Array.isArray(result?.kinds) ? result.kinds : [];
  const hint = kinds.length ? result.chart_hint : (result?.default_chart || result?.chart_hint);
  if (hint === 'line') return ['line', 'bar', 'table'];
  if (hint === 'bar') return ['bar', 'table'];
  return ['table'];
}

export function chartFor(widget, result) {
  const options = chartOptions(result);
  return options.includes(widget?.chart) ? widget.chart : options[0];
}

function yIndex(result) {
  const kinds = result.kinds || [];
  const named = (result.columns || []).indexOf(result.y);
  if (named > 0 && kinds[named] === 'number') return named;
  return kinds.findIndex((k, i) => i > 0 && k === 'number');
}

// Text columns after the first one split a line into series (app version, topic, reason).
function groupIndexes(result) {
  return (result.kinds || []).map((k, i) => (i > 0 && k === 'text' ? i : -1)).filter((i) => i >= 0);
}

// { xs: [date...], series: [{ name, points: Map(x -> y) }], dropped, y }
export function lineSeries(result) {
  const rows = Array.isArray(result?.rows) ? result.rows : [];
  const yi = yIndex(result);
  if (yi < 0) return { xs: [], series: [], dropped: 0, y: null };
  const groups = groupIndexes(result);
  const xs = [...new Set(rows.map((r) => String(r[0])))].sort();
  const byName = new Map();
  for (const r of rows) {
    const name = groups.length ? groups.map((g) => (r[g] === null ? 'none' : String(r[g]))).join(', ') : result.columns[yi];
    if (!byName.has(name)) byName.set(name, new Map());
    const y = num(r[yi]);
    if (y !== null) byName.get(name).set(String(r[0]), y);
  }
  const all = [...byName.entries()].map(([name, points]) => ({ name, points }));
  return { xs, series: all.slice(0, MAX_SERIES), dropped: Math.max(0, all.length - MAX_SERIES), y: result.columns[yi] };
}

// [{ label, value }]: a category per row, or for a day-by-group result the latest day's groups.
export function barRows(result) {
  const rows = Array.isArray(result?.rows) ? result.rows : [];
  const kinds = result?.kinds || [];
  const yi = yIndex(result);
  if (yi < 0) return [];
  const groups = groupIndexes(result);
  let picked = rows;
  let labelOf = (r) => [0, ...groups].map((i) => (r[i] === null ? 'none' : (kinds[i] === 'date' ? dayLabel(r[i]) : String(r[i])))).join(', ');
  if (kinds[0] === 'date' && groups.length) {
    const last = rows.reduce((m, r) => (String(r[0]) > m ? String(r[0]) : m), '');
    picked = rows.filter((r) => String(r[0]) === last);
    labelOf = (r) => groups.map((i) => (r[i] === null ? 'none' : String(r[i]))).join(', ');
  } else if (kinds[0] === 'date') {
    picked = rows.slice(-MAX_BARS);
  }
  return picked.slice(0, MAX_BARS).map((r) => ({ label: labelOf(r), value: num(r[yi]) }));
}

export function lineChart(ui, result) {
  const { esc } = ui;
  const { xs, series, dropped, y } = lineSeries(result);
  const values = series.flatMap((s) => [...s.points.values()]);
  if (xs.length < 2 || !values.length) return barChart(ui, result);
  const W = 600;
  const H = 180;
  // A line shows change, so it fits the data rather than starting at zero. The labels say where it sits.
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = hi - lo || 1;
  const xAt = (i) => (i * W) / (xs.length - 1);
  const yAt = (v) => H - ((v - lo) / span) * H;
  const lines = series.map((s, si) => {
    const pts = xs.map((x, i) => (s.points.has(x) ? `${xAt(i).toFixed(1)},${yAt(s.points.get(x)).toFixed(1)}` : null)).filter(Boolean);
    return `<polyline class="dl-line s${si + 1}" points="${pts.join(' ')}" vector-effect="non-scaling-stroke"/>`;
  }).join('');
  // One invisible band per day: hovering it names that day's values.
  const band = W / xs.length;
  const hits = xs.map((x, i) => {
    const tip = [dayLabel(x), ...series.filter((s) => s.points.has(x)).map((s) => `${s.name}: ${fmt(s.points.get(x))}`)].join('\n');
    return `<rect class="dl-hit" x="${Math.max(0, xAt(i) - band / 2).toFixed(1)}" y="0" width="${band.toFixed(1)}" height="${H}"><title>${esc(tip)}</title></rect>`;
  }).join('');
  const grid = [0, 0.5, 1].map((f) => `<line class="dl-grid" x1="0" x2="${W}" y1="${(H * f).toFixed(1)}" y2="${(H * f).toFixed(1)}" vector-effect="non-scaling-stroke"/>`).join('');
  const label = `${result.title || ''}: ${y} by day, ${dayLabel(xs[0])} to ${dayLabel(xs[xs.length - 1])}, ${series.length} series`;
  const legend = series.length > 1
    ? `<ul class="dl-legend">${series.map((s, si) => `<li><span class="sw s${si + 1}" aria-hidden="true"></span>${esc(s.name)}</li>`).join('')}</ul>`
    : '';
  const more = dropped ? `<p class="muted dw-note">Showing ${MAX_SERIES} of ${MAX_SERIES + dropped} series. Switch to Table for all of them.</p>` : '';
  return `<figure class="dl" data-points="${xs.length}">
    <div class="dl-y muted"><span>${esc(fmt(hi))}</span><span>${esc(fmt(lo))}</span></div>
    <svg class="dl-plot" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(label)}">${grid}${lines}${hits}</svg>
    <div class="dl-x muted"><span>${esc(dayLabel(xs[0]))}</span><span class="dl-yname">${esc(y)}</span><span>${esc(dayLabel(xs[xs.length - 1]))}</span></div>
    ${legend}${more}
  </figure>`;
}

export function barChart(ui, result) {
  const { esc } = ui;
  const rows = barRows(result);
  const values = rows.map((r) => r.value).filter((v) => v !== null);
  if (!rows.length || !values.length) return tableHtml(ui, result);
  const hi = Math.max(0, ...values);
  const lo = Math.min(0, ...values);
  const span = hi - lo || 1;
  const yi = yIndex(result);
  const items = rows.map((r) => {
    const v = r.value ?? 0;
    const width = (Math.abs(v) / span) * 100;
    const left = ((Math.min(v, 0) - lo) / span) * 100;
    const tip = esc(`${r.label}: ${fmt(r.value)}`);
    return `<li><span class="db-label" title="${tip}">${esc(r.label)}</span><span class="db-track" title="${tip}"><span class="db-bar" style="left:${left.toFixed(2)}%;width:${width.toFixed(2)}%"></span></span><span class="db-val">${esc(fmt(r.value))}</span></li>`;
  }).join('');
  return `<figure class="db" data-bars="${rows.length}"><figcaption class="muted">${esc(result.columns[yi])}</figcaption><ul>${items}</ul></figure>`;
}

export function tableHtml(ui, result) {
  const { esc } = ui;
  const columns = result?.columns || [];
  const rows = Array.isArray(result?.rows) ? result.rows : [];
  const kinds = result?.kinds || [];
  const shown = rows.slice(0, MAX_TABLE_ROWS);
  const head = columns.map((c, i) => `<th scope="col" class="${kinds[i] === 'number' ? 'n' : ''}">${esc(c)}</th>`).join('');
  const body = shown.map((r) => `<tr>${r.map((v, i) => `<td class="${kinds[i] === 'number' ? 'n' : ''}">${esc(fmt(v))}</td>`).join('')}</tr>`).join('');
  const more = rows.length > shown.length ? `<p class="muted dw-note">Showing ${shown.length} of ${rows.length} rows.</p>` : '';
  return `<div class="dt-scroll" data-table-rows="${rows.length}"><table class="dt"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>${more}`;
}

export function chartHtml(ui, widget, result) {
  const rows = Array.isArray(result?.rows) ? result.rows : [];
  if (!rows.length) return `<p class="muted dw-empty">No rows up to ${ui.esc(ui.storyDate(result?.day))}.</p>`;
  const chart = chartFor(widget, result);
  if (chart === 'line') return lineChart(ui, result);
  if (chart === 'bar') return barChart(ui, result);
  return tableHtml(ui, result);
}

function controlsHtml(ui, widget, result, index, count) {
  const { esc, icon } = ui;
  const options = chartOptions(result);
  const current = chartFor(widget, result);
  const seg = options.length > 1 ? ui.segmented(options.map((o) => [o, CHART_NAMES[o]]), current, 'data-dw-chart', 'Chart type') : '';
  return `<div class="dw-controls row">
    <button class="btn sm" type="button" data-dw-move="-1" ${index === 0 ? 'disabled' : ''} aria-label="Move up">Up</button>
    <button class="btn sm" type="button" data-dw-move="1" ${index === count - 1 ? 'disabled' : ''} aria-label="Move down">Down</button>
    <button class="btn sm dw-remove" type="button" data-dw-remove>${icon('trash')}Remove</button>
    ${seg}
  </div>`;
}

export function widgetHtml(ui, widget, result, { editing = false, index = 0, count = 1, error = '' } = {}) {
  const { esc } = ui;
  const title = result?.title || widget.title || widget.query_id;
  const split = result?.split ? ui.chip('Breakdown', 'info') : '';
  const chart = result ? chartFor(widget, result) : widget.chart;
  const rows = Array.isArray(result?.rows) ? result.rows.length : 0;
  const meta = result ? `Through ${esc(ui.storyDate(result.day))} · ${esc(fmt(rows))} row${rows === 1 ? '' : 's'}${result.truncated ? ' (first 500)' : ''}` : '';
  const body = error
    ? `<p class="muted dw-empty">${esc(error)}</p>`
    : result ? chartHtml(ui, widget, result) : '<div class="loading"><span class="spin" aria-hidden="true"></span>Loading…</div>';
  return `<article class="card dw" data-dwidget="${esc(widget.query_id)}" data-chart="${esc(chart)}" data-split="${result?.split ? 'true' : 'false'}">
    <div class="dw-top"><h2>${esc(title)}</h2>${split}</div>
    ${meta ? `<p class="muted dw-meta">${meta}</p>` : ''}
    ${editing && result ? controlsHtml(ui, widget, result, index, count) : ''}
    ${body}
    ${result?.sql ? `<details class="dw-sql"><summary>SQL</summary><pre>${esc(result.sql)}</pre></details>` : ''}
  </article>`;
}

/* ---------- the break dashboard (tested in tests/frontend/data.test.mjs) ---------- */

// "2026-12-02T20:41:00+00:00" -> "Dec 2, 8:41 PM" in the viewer's time zone. '' if it isn't a time.
export function builtLabel(iso, timeZone) {
  const d = new Date(String(iso ?? ''));
  if (!iso || Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', ...(timeZone ? { timeZone } : {}) });
}

// One query in the Break section: its chart, who wrote it, and its SQL. Everything from the
// model (title, SQL, column names, values) is escaped; the source and split flags only pick a class.
export function breakCardHtml(ui, item) {
  const { esc } = ui;
  const cox = item?.source === 'cox';
  const widget = { query_id: String(item?.id ?? ''), chart: item?.chart };
  const rows = Array.isArray(item?.rows) ? item.rows.length : 0;
  const meta = `Through ${esc(ui.storyDate(item?.day))} · ${esc(fmt(rows))} row${rows === 1 ? '' : 's'}${item?.truncated ? ' (first 500)' : ''}`;
  const body = item?.error ? `<p class="muted dw-empty">${esc(item.error)}</p>` : chartHtml(ui, widget, item);
  return `<article class="card dw brk-card" data-bwidget="${esc(widget.query_id)}" data-source="${cox ? 'cox' : 'saved'}" data-split="${item?.split ? 'true' : 'false'}" data-chart="${esc(item?.error ? 'none' : chartFor(widget, item))}">
    <div class="dw-top"><h3>${esc(item?.title)}</h3>${item?.split ? ui.chip('Breakdown', 'info') : ''}</div>
    <p class="brk-tags">${ui.chip(cox ? 'Written by Co-X' : 'Saved query', cox ? 'good' : 'plain')}<span class="muted dw-meta">${meta}</span></p>
    ${body}
    <details class="dw-sql"><summary>SQL</summary><pre>${esc(item?.sql)}</pre></details>
  </article>`;
}

// The Break section at the top of the Data tab while the alert is on. '' when it's off.
export function breakHtml(ui, brk, { timeZone } = {}) {
  if (!brk || brk.on !== true) return '';
  const { esc } = ui;
  const start = esc(ui.storyDate(brk.start_day));
  const title = `<h2 id="brk-h">${ui.icon('warn')}<span>${esc(brk.banner || 'Checkout completion is below baseline')}</span></h2>`;
  if (brk.status !== 'ready') {
    return `<section class="brk" data-break data-status="building" aria-labelledby="brk-h">
      <div class="brk-head">${title}</div>
      <div class="loading" role="status"><span class="spin" aria-hidden="true"></span>Co-X is building this</div>
    </section>`;
  }
  const items = Array.isArray(brk.items) ? brk.items : [];
  const built = builtLabel(brk.built_at, timeZone);
  const sub = brk.written_by === 'cox'
    ? `Co-X wrote these queries for the break that started on ${start}.${built ? ` Built ${esc(built)}.` : ''} Each one runs again on the story day.`
    : `The break started on ${start}${built ? `. Built ${esc(built)}` : ''}.`;
  const note = brk.note ? `<p class="brk-note">${esc(brk.note)}</p>` : '';
  const cards = items.length
    ? `<div class="dw-grid brk-grid">${items.map((i) => breakCardHtml(ui, i)).join('')}</div>`
    : `<p class="muted">No charts for this break.</p>`;
  return `<section class="brk" data-break data-status="ready" data-written-by="${brk.written_by === 'cox' ? 'cox' : 'saved'}" data-built="${esc(brk.built_at)}" aria-labelledby="brk-h">
    <div class="brk-head">${title}<p class="muted brk-sub">${sub}</p>${note}</div>
    ${cards}
  </section>`;
}

export function addableQueries(catalog, layout) {
  const shown = new Set((layout || []).filter((w) => !w.hidden).map((w) => w.query_id));
  return (catalog?.queries || []).filter((q) => !shown.has(q.id));
}

function addPanelHtml(ui, catalog, layout) {
  const { esc } = ui;
  const options = addableQueries(catalog, layout);
  if (!options.length) return `<div class="card dw-add"><p class="muted">Every saved query is already on your page.</p></div>`;
  return `<div class="card dw-add"><label class="dw-add-label" for="dw-add-select">Add a chart</label>
    <div class="row"><select id="dw-add-select" data-dw-add-select>${options.map((q) => `<option value="${esc(q.id)}">${esc(q.title)}</option>`).join('')}</select>
    <button class="btn primary sm" type="button" data-dw-add>Add</button></div>
    <p class="muted dw-note">Changes save as you make them, for you only.</p></div>`;
}

function tablesHtml(ui, catalog) {
  const { esc } = ui;
  const tables = catalog?.tables || [];
  if (!tables.length) return '';
  const items = tables.map((t) => `<li class="dt-t"><div class="row between"><b class="mono">${esc(t.name)}</b><span class="muted">${esc(fmt(t.rows))} rows</span></div>
    ${t.about ? `<p class="muted">${esc(t.about)}</p>` : ''}
    <p class="dt-cols">${t.columns.map((c) => `<span class="mono" title="${esc(c.description || '')}">${esc(c.name)}</span>`).join(' ')}</p></li>`).join('');
  return `<details class="card dt-tables" data-dt-tables><summary>The ${tables.length} tables on ${esc(ui.storyDate(catalog.day))}</summary>
    <p class="muted dw-note">Rows dated after the story day are left out. Status columns show the state on the story day.</p>
    <ul>${items}</ul></details>`;
}

export function dataHtml(ui, { day, layout, results = {}, errors = {}, catalog, editing = false, brk = null }) {
  const { esc, icon } = ui;
  const visible = (layout || []).filter((w) => !w.hidden);
  const widgets = visible.map((w, i) => widgetHtml(ui, w, results[w.query_id], { editing, index: i, count: visible.length, error: errors[w.query_id] })).join('');
  const empty = visible.length ? '' : ui.emptyState({ title: 'No charts on your page', body: 'Use Customize to add one from the saved queries.' });
  return `<div class="ph"><div><h1>Data</h1><p class="sub">Refoldly's database as it stood on ${esc(ui.storyDate(day))}. Every chart stops at the story day.</p></div>
      <div class="row">${ui.chip('Simulated data', 'warn')}<button class="btn${editing ? ' primary' : ''}" type="button" data-dw-customize aria-pressed="${editing}">${icon(editing ? 'check' : 'draft')}${editing ? 'Done' : 'Customize'}</button></div></div>
    ${breakHtml(ui, brk)}
    ${editing ? addPanelHtml(ui, catalog, layout) : ''}
    <div class="dw-grid" data-dw-grid>${widgets}</div>${empty}
    ${tablesHtml(ui, catalog)}`;
}

/* ---------- layout edits (pure: each returns a new list) ---------- */

export function moveWidget(layout, queryId, step) {
  const list = [...layout];
  const visible = list.filter((w) => !w.hidden);
  const at = visible.findIndex((w) => w.query_id === queryId);
  const to = at + step;
  if (at < 0 || to < 0 || to >= visible.length) return list;
  const a = list.indexOf(visible[at]);
  const b = list.indexOf(visible[to]);
  [list[a], list[b]] = [list[b], list[a]];
  return list;
}

export function removeWidget(layout, queryId) {
  return layout.map((w) => (w.query_id === queryId ? { ...w, hidden: true } : w));
}

export function addWidget(layout, query) {
  const rest = layout.filter((w) => w.query_id !== query.id);
  return [...rest, { query_id: query.id, chart: query.chart_hint || 'table', hidden: false }];
}

export function setChart(layout, queryId, chart) {
  return layout.map((w) => (w.query_id === queryId ? { ...w, chart } : w));
}

/* ---------- the view ---------- */

export default {
  id: 'data',
  label: 'Data',
  icon: 'data',

  async mount(el, ctx) {
    const { api, ui, me } = ctx;
    if (me?.is_admin) {
      el.innerHTML = `<div class="ph"><div><h1>Data</h1></div><div class="row">${ui.chip('Simulated data', 'warn')}</div></div>${ui.emptyState({ title: 'The admin has no Data page', body: 'Join as one of the five people to see their charts.' })}`;
      return undefined;
    }
    const room = `personal:${me.member_key}`;
    const st = { alive: true, day: me.day, token: 0, layout: [], catalog: null, results: {}, errors: {}, editing: false, timer: null, scopeKey: null, brk: null, brkTimer: null, shown: 0 };

    function draw() {
      if (!st.alive) return;
      const focus = document.activeElement?.closest?.('[data-dwidget]')?.dataset.dwidget;
      el.innerHTML = dataHtml(ui, { day: st.day, layout: st.layout, results: st.results, errors: st.errors, catalog: st.catalog, editing: st.editing, brk: st.brk });
      if (focus) el.querySelector(`[data-dwidget="${CSS.escape(focus)}"] button`)?.focus({ preventScroll: true });
    }

    async function fetchOne(id, token) {
      try {
        const r = await api.dataQuery(id);
        if (!st.alive || token !== st.token) return;
        st.results[id] = r;
        delete st.errors[id];
      } catch (err) {
        if (!st.alive || token !== st.token) return;
        st.errors[id] = err?.detail || String(err);
      }
    }

    // The break dashboard: hidden with no alert, "Co-X is building this" while it's written
    // (asked again every 2 seconds), then its charts. A failed read just hides it.
    async function loadBreak(token) {
      clearTimeout(st.brkTimer);
      let brk = null;
      try { brk = await api.dataBreak(); } catch { brk = null; }
      if (!st.alive || token !== st.token) return;
      st.brk = brk;
      if (st.shown === token) draw();   // before the layout arrives, load() draws it
      if (brk?.on && brk.status !== 'ready') st.brkTimer = setTimeout(() => loadBreak(token), BREAK_POLL_MS);
    }

    async function load() {
      const token = ++st.token;
      loadBreak(token);
      const [cat, lay] = await Promise.allSettled([api.dataCatalog(), api.dataLayout()]);
      if (!st.alive || token !== st.token) return;
      if (lay.status === 'rejected') {
        el.innerHTML = ui.errorCard({ title: "Couldn't load your Data page", body: lay.reason?.detail || String(lay.reason) });
        return;
      }
      st.catalog = cat.status === 'fulfilled' ? cat.value : null;
      st.day = st.catalog?.day ?? st.day;
      st.layout = lay.value.widgets || [];
      st.results = {};
      st.errors = {};
      st.shown = token;
      draw();
      await Promise.all(st.layout.filter((w) => !w.hidden).map((w) => fetchOne(w.query_id, token)));
      if (st.alive && token === st.token) draw();
    }

    async function save(next) {
      const before = st.layout;
      st.layout = next;
      draw();
      try {
        st.layout = (await api.saveDataLayout(next)).widgets;
      } catch (err) {
        st.layout = before;
        ui.toast(`Couldn't save that: ${err?.detail || err}`);
      }
      draw();
    }

    async function scopeKeyNow() {
      try { return (await api.messages(room, 2 ** 31 - 1)).scope_key ?? null; } catch { return null; }
    }

    // Someone moved the story day, or an admin reset changed the scope key: read everything again.
    async function checkDay() {
      if (!st.alive || document.hidden) return;
      try {
        const [m, key] = await Promise.all([api.me(), scopeKeyNow()]);
        if (!st.alive) return;
        const keyMoved = key !== null && st.scopeKey !== null && key !== st.scopeKey;
        if (key !== null) st.scopeKey = key;
        if (m.day !== st.day || keyMoved) {
          if (m.day !== st.day) ctx.refreshMe?.().catch(() => {});
          st.day = m.day;
          await load();
        }
      } catch { /* the next tick tries again */ }
    }

    function onClick(e) {
      const t = e.target instanceof Element ? e.target : null;
      if (!t) return;
      if (t.closest('[data-dw-customize]')) {
        st.editing = !st.editing;
        draw();
        el.querySelector('[data-dw-customize]')?.focus();
        return;
      }
      if (t.closest('[data-dw-add]')) {
        const id = el.querySelector('[data-dw-add-select]')?.value;
        const q = st.catalog?.queries?.find((x) => x.id === id);
        if (!q) return;
        save(addWidget(st.layout, q)).then(() => fetchOne(q.id, st.token)).then(draw);
        return;
      }
      const card = t.closest('[data-dwidget]');
      if (!card) return;
      const id = card.dataset.dwidget;
      const move = t.closest('[data-dw-move]');
      if (move) { save(moveWidget(st.layout, id, Number(move.dataset.dwMove))); return; }
      if (t.closest('[data-dw-remove]')) { save(removeWidget(st.layout, id)); return; }
      const chart = t.closest('[data-dw-chart]');
      if (chart) save(setChart(st.layout, id, chart.dataset.dwChart));
    }

    el.addEventListener('click', onClick);
    const keyAtStart = scopeKeyNow();
    await load();
    st.scopeKey = await keyAtStart;
    st.timer = setInterval(checkDay, DAY_POLL_MS);
    return () => {
      st.alive = false;
      clearInterval(st.timer);
      clearTimeout(st.brkTimer);
      el.removeEventListener('click', onClick);
    };
  },
};
