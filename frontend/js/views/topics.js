// Topics view: every entity in the knowledge graph, its 1-hop neighborhood,
// and each relationship with the quote and source chunk it came from.
//
// Interface for the shell: the default export, mount(el, ctx).
// The named exports (indexGraph, egoLayout, egoSvg) are an internal seam:
// pure functions with no DOM, kept exported so they can be checked in node.

const KNOWN_TYPES = [
  'person', 'project', 'organization', 'supplier', 'product', 'component',
  'meeting', 'decision', 'task', 'date', 'risk', 'event',
];

const MAX_RING = 24;          // neighbors drawn on the ring; the rest fold into "+N more"
const EDGE_LABEL_MAX = 12;    // above this many neighbors, edge labels move into tooltips
const RADIAL_LABEL_MIN = 11;  // from this many neighbors, node labels turn radial
const ROWS_PER_GROUP = 25;    // relationship rows shown before "Show more"

/** CSS-safe slug for an entity type. Unknown types share one color. */
export function typeSlug(type) {
  const s = String(type || '').toLowerCase().replace(/[^a-z]/g, '');
  if (s === 'organisation') return 'organization';
  return KNOWN_TYPES.includes(s) ? s : 'other';
}

function truncate(s, n) {
  const str = String(s ?? '');
  return str.length > n ? str.slice(0, n - 1).trimEnd() + '…' : str;
}

/**
 * Normalize a GET /graph payload into lookups.
 * Tolerates relationships that point at entities missing from `nodes`.
 */
export function indexGraph(graph) {
  const byId = new Map();
  for (const n of graph?.nodes || []) {
    if (n == null || n.id == null) continue;
    const id = String(n.id);
    byId.set(id, {
      id,
      entity_type: n.entity_type || 'Unknown',
      description: n.description || '',
      degree: Number.isFinite(n.degree) ? n.degree : 0,
    });
  }
  const rels = [];
  const out = new Map();
  const inc = new Map();
  const push = (m, k, v) => { if (!m.has(k)) m.set(k, []); m.get(k).push(v); };
  (graph?.relationships || []).forEach((r, i) => {
    if (!r || r.source == null || r.target == null) return;
    const rel = {
      id: r.id ?? i,
      source: String(r.source),
      target: String(r.target),
      relationship: r.relationship || 'RELATED_TO',
      evidence: r.evidence || '',
      source_chunk_id: r.source_chunk_id || '',
      confidence: typeof r.confidence === 'number' ? r.confidence : null,
    };
    for (const id of [rel.source, rel.target]) {
      if (!byId.has(id)) byId.set(id, { id, entity_type: 'Unknown', description: '', degree: 0, synthetic: true });
    }
    rels.push(rel);
    push(out, rel.source, rel);
    push(inc, rel.target, rel);
  });
  // Synthetic nodes get a degree from the edges we saw.
  for (const n of byId.values()) {
    if (n.synthetic) n.degree = (out.get(n.id)?.length || 0) + (inc.get(n.id)?.length || 0);
  }
  const nodes = [...byId.values()].sort((a, b) => b.degree - a.degree || a.id.localeCompare(b.id));
  const counts = new Map();
  for (const n of nodes) counts.set(n.entity_type, (counts.get(n.entity_type) || 0) + 1);
  const typeCounts = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  return { nodes, byId, rels, out, inc, typeCounts };
}

/**
 * Pure layout for the ego graph of `centerId`.
 * Returns plain numbers and strings; egoSvg turns it into markup.
 */
export function egoLayout(index, centerId, { width = 720 } = {}) {
  const center = index.byId.get(centerId);
  if (!center) return null;

  // Group every edge touching the center by its other end.
  const groups = new Map();
  const selfLoops = [];
  const add = (rel, other, dir) => {
    if (!groups.has(other)) groups.set(other, { id: other, out: [], in: [] });
    groups.get(other)[dir].push(rel.relationship);
  };
  for (const r of index.out.get(centerId) || []) {
    if (r.target === centerId) selfLoops.push(r.relationship);
    else add(r, r.target, 'out');
  }
  for (const r of index.inc.get(centerId) || []) {
    if (r.source !== centerId) add(r, r.source, 'in');
  }

  let list = [...groups.values()].map(g => {
    const node = index.byId.get(g.id);
    const names = [...new Set([...g.out, ...g.in])];
    return {
      id: g.id,
      type: node?.entity_type || 'Unknown',
      slug: typeSlug(node?.entity_type),
      degree: node?.degree || 0,
      edgeCount: g.out.length + g.in.length,
      dir: g.out.length && g.in.length ? 'both' : g.out.length ? 'out' : 'in',
      relNames: names,
    };
  });

  // Keep the most connected neighbors when there are too many to draw.
  let hidden = 0;
  if (list.length > MAX_RING) {
    list.sort((a, b) => b.edgeCount - a.edgeCount || b.degree - a.degree || a.id.localeCompare(b.id));
    hidden = list.length - (MAX_RING - 1);
    list = list.slice(0, MAX_RING - 1);
  }
  // Cluster by type around the ring so colors read as groups.
  list.sort((a, b) => a.slug.localeCompare(b.slug) || a.id.localeCompare(b.id));

  const slots = list.length + (hidden ? 1 : 0);
  const radial = slots >= RADIAL_LABEL_MIN;
  const showEdgeLabels = slots <= EDGE_LABEL_MAX;
  const height = slots === 0 ? 200 : radial ? width : Math.round(width * 0.68);
  const cx = width / 2;
  const cy = height / 2;
  const labelRoom = radial ? 150 : 60; // radial labels are ~18 chars long
  const R = slots === 0 ? 0 : Math.max(90, Math.min(cx, cy) - labelRoom);
  const rc = 16;
  const rn = slots > 16 ? 8 : 11;

  const place = (i) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / Math.max(slots, 1);
    return { a, x: cx + R * Math.cos(a), y: cy + R * Math.sin(a), cos: Math.cos(a), sin: Math.sin(a) };
  };
  const round = (v) => Math.round(v * 10) / 10;

  const neighbors = list.map((n, i) => {
    const p = place(i);
    const deg = (p.a * 180) / Math.PI;
    const leftSide = p.cos < -0.01;
    // Node label: radial (rotated) for crowded rings, horizontal otherwise.
    const lx = p.x + (rn + 6) * p.cos;
    const ly = p.y + (rn + 6) * p.sin;
    const label = radial
      ? { x: round(lx), y: round(ly), rotate: round(leftSide ? deg + 180 : deg), anchor: leftSide ? 'end' : 'start', baseline: 'middle' }
      : {
          x: round(lx),
          y: round(ly + (Math.abs(p.sin) > 0.85 ? (p.sin > 0 ? 8 : -2) : 4)),
          rotate: 0,
          anchor: Math.abs(p.cos) < 0.3 ? 'middle' : p.cos > 0 ? 'start' : 'end',
          baseline: 'auto',
        };
    // Edge endpoints stop at the node circles so arrowheads show.
    const x1 = cx + (rc + 3) * p.cos, y1 = cy + (rc + 3) * p.sin;
    const x2 = p.x - (rn + 3) * p.cos, y2 = p.y - (rn + 3) * p.sin;
    const ex = cx + R * 0.56 * p.cos, ey = cy + R * 0.56 * p.sin;
    const edgeText = n.relNames.length > 1 ? `${truncate(n.relNames[0], 16)} +${n.relNames.length - 1}` : truncate(n.relNames[0], 20);
    return {
      ...n,
      x: round(p.x), y: round(p.y), r: rn,
      text: truncate(n.id, radial ? 18 : 22),
      label,
      edge: {
        x1: round(x1), y1: round(y1), x2: round(x2), y2: round(y2),
        lx: round(ex), ly: round(ey),
        // Keep edge text upright: flip on the left half.
        rotate: round(leftSide ? deg + 180 : deg),
        text: edgeText,
        multi: n.edgeCount > 1,
      },
    };
  });

  let more = null;
  if (hidden) {
    const p = place(list.length);
    more = { count: hidden, x: round(p.x), y: round(p.y), r: rn, lx: round(p.x + (rn + 6) * p.cos), ly: round(p.y + (rn + 6) * p.sin + 4), anchor: Math.abs(p.cos) < 0.3 ? 'middle' : p.cos > 0 ? 'start' : 'end' };
  }

  return {
    width, height,
    center: { id: center.id, type: center.entity_type, slug: typeSlug(center.entity_type), x: cx, y: cy, r: rc, text: truncate(center.id, 28) },
    neighbors, more, selfLoops, showEdgeLabels, radial,
    total: groups.size,
  };
}

/** Markup for an egoLayout result. `esc` is ui.esc. */
export function egoSvg(L, esc) {
  if (!L) return '';
  const c = L.center;
  const arrows = `<defs>
    <marker id="tv-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M0,1 L10,5 L0,9 z" class="tv-arrowhead"/></marker>
  </defs>`;

  const edges = L.neighbors.map(n => {
    const e = n.edge;
    const start = n.dir === 'in' || n.dir === 'both' ? ' marker-start="url(#tv-arrow)"' : '';
    const end = n.dir === 'out' || n.dir === 'both' ? ' marker-end="url(#tv-arrow)"' : '';
    const title = `${n.dir === 'in' ? `${n.id} → ${c.id}` : n.dir === 'out' ? `${c.id} → ${n.id}` : `${c.id} ↔ ${n.id}`}: ${n.relNames.join(', ')}`;
    const label = L.showEdgeLabels
      ? `<text class="tv-elabel" x="${e.lx}" y="${e.ly}" transform="rotate(${e.rotate} ${e.lx} ${e.ly})" text-anchor="middle" dy="-4">${esc(e.text)}</text>`
      : '';
    return `<g class="tv-edge${e.multi ? ' multi' : ''}"><title>${esc(title)}</title><line x1="${e.x1}" y1="${e.y1}" x2="${e.x2}" y2="${e.y2}"${start}${end}/>${label}</g>`;
  }).join('');

  const nodes = L.neighbors.map(n => {
    const lb = n.label;
    const rot = lb.rotate ? ` transform="rotate(${lb.rotate} ${lb.x} ${lb.y})"` : '';
    const base = lb.baseline === 'middle' ? ' dominant-baseline="middle"' : '';
    return `<g class="tv-n t-${n.slug}" data-entity="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(`${n.id}, ${n.type}. ${n.relNames.join(', ')}`)}">
      <title>${esc(`${n.id} (${n.type}, ${n.degree} links)`)}</title>
      <circle cx="${n.x}" cy="${n.y}" r="${n.r}"/>
      <text class="tv-nlabel" x="${lb.x}" y="${lb.y}" text-anchor="${lb.anchor}"${base}${rot}>${esc(n.text)}</text>
    </g>`;
  }).join('');

  const more = L.more
    ? `<g class="tv-more"><title>${esc(`${L.more.count} more neighbors. They're all listed under Relationships.`)}</title><circle cx="${L.more.x}" cy="${L.more.y}" r="${L.more.r}"/><text class="tv-nlabel" x="${L.more.lx}" y="${L.more.ly}" text-anchor="${L.more.anchor}">+${L.more.count} more</text></g>`
    : '';

  // Self-loops: a small loop above the center node.
  const loop = L.selfLoops.length
    ? `<g class="tv-edge tv-self"><title>${esc(`${c.id} → itself: ${L.selfLoops.join(', ')}`)}</title><path d="M${c.x - 9},${c.y - c.r + 2} C${c.x - 30},${c.y - c.r - 34} ${c.x + 30},${c.y - c.r - 34} ${c.x + 9},${c.y - c.r + 2}" fill="none" marker-end="url(#tv-arrow)"/></g>`
    : '';

  const cw = Math.round(c.text.length * 7.4 + 18);
  const centerNode = `<g class="tv-c t-${c.slug}">
    <title>${esc(`${c.id} (${c.type})`)}</title>
    <circle class="tv-ring" cx="${c.x}" cy="${c.y}" r="${c.r + 5}"/>
    <circle cx="${c.x}" cy="${c.y}" r="${c.r}"/>
    <rect class="tv-cpill" x="${c.x - cw / 2}" y="${c.y + c.r + 7}" width="${cw}" height="22" rx="11"/>
    <text class="tv-clabel" x="${c.x}" y="${c.y + c.r + 22}" text-anchor="middle">${esc(c.text)}</text>
  </g>`;

  const empty = L.neighbors.length === 0 && !L.more
    ? `<text class="tv-nlabel muted" x="${c.x}" y="${c.y - c.r - 14}" text-anchor="middle">${L.selfLoops.length ? 'Only linked to itself' : 'No links yet'}</text>`
    : '';

  return `<svg class="tv-ego${L.radial ? ' radial' : ''}" viewBox="0 0 ${L.width} ${L.height}" role="group" aria-label="${esc(`${c.id} and its ${L.total} direct neighbors`)}">${arrows}${edges}${loop}${centerNode}${nodes}${more}${empty}</svg>`;
}

// ---------------------------------------------------------------------------
// View state that survives a re-mount (the shell may re-mount on navigate).

let cache = null;               // { key, index, chunkMap }
const saved = { q: '', types: new Set(), listScroll: 0, showAll: {}, after: null }; // after: 'scroll' | 'focus', applied once on the next mount

// The graph is built per room and per story day from what's shared right now,
// and a level change can alter it at any time, so nothing is cached across mounts.
function cacheKey() {
  return null;
}

function isApiError(err) {
  return err && (err.name === 'ApiError' || typeof err.status === 'number');
}

async function load(ctx) {
  const key = cacheKey(ctx.status);
  if (key && cache && cache.key === key) return cache;
  // Sequential on purpose: parallel first requests can race the backend's
  // vector store init on a cold server. Chunk labels are optional; on failure
  // the source buttons fall back to chunk ids.
  const graph = await ctx.api.graph(ctx.room);
  const chunkMap = new Map();
  if (graph?.indexed !== false) {
    try {
      const c = await ctx.api.chunks(ctx.room);
      for (const ch of c?.chunks || []) chunkMap.set(ch.id, ch);
    } catch { /* labels are a nicety */ }
  }
  const result = { key, indexed: graph?.indexed !== false, index: indexGraph(graph), chunkMap };
  if (key) cache = result;
  return result;
}

// ---------------------------------------------------------------------------
// Markup

function typeDot(slug) {
  return `<span class="tv-dot t-${slug}" aria-hidden="true"></span>`;
}

function typeChip(ui, type) {
  return `<span class="chip plain tv-type">${typeDot(typeSlug(type))}${ui.esc(type)}</span>`;
}

function stripHtml(ui, index) {
  const legend = index.typeCounts
    .map(([t, n]) => `<span class="tv-leg">${typeDot(typeSlug(t))}${ui.esc(t)} <b>${n}</b></span>`)
    .join('');
  return `<div class="card tv-strip">
    <div class="tv-stat"><b>${index.nodes.length}</b><span>entities</span></div>
    <div class="tv-stat"><b>${index.rels.length}</b><span>relationships</span></div>
    <div class="tv-stat"><b>${index.typeCounts.length}</b><span>types</span></div>
    <div class="tv-legend" aria-label="Entity types">${legend}</div>
  </div>`;
}

function matches(node, q, types) {
  if (types.size && !types.has(node.entity_type)) return false;
  if (!q) return true;
  const needle = q.toLowerCase();
  return node.id.toLowerCase().includes(needle) || node.description.toLowerCase().includes(needle);
}

function listItemsHtml(ui, index, selected) {
  const q = saved.q.trim();
  const shown = index.nodes.filter(n => matches(n, q, saved.types));
  if (!shown.length) return `<p class="muted tv-none">Nothing matches. Try a shorter search or clear the type filters.</p>`;
  return shown.map(n => `<button class="ti" data-entity="${ui.esc(n.id)}" aria-current="${n.id === selected}">
      <b>${ui.esc(n.id)}</b>
      <span class="row tv-tirow">${typeChip(ui, n.entity_type)}<span class="muted tv-deg">${n.degree} ${n.degree === 1 ? 'link' : 'links'}</span></span>
    </button>`).join('');
}

function listHtml(ui, index, selected) {
  const toggles = index.typeCounts
    .map(([t, n]) => `<button type="button" class="tv-tog" data-tv-type="${ui.esc(t)}" aria-pressed="${saved.types.has(t)}">${typeDot(typeSlug(t))}${ui.esc(t)} <span>${n}</span></button>`)
    .join('');
  return `<div class="card tlist">
    <label class="tv-search">${ui.icon('search')}<input type="search" data-tv-q placeholder="Filter entities" value="${ui.esc(saved.q)}" aria-label="Filter entities"></label>
    <div class="tv-togs" role="group" aria-label="Filter by type">${toggles}</div>
    <div class="tv-items" data-tv-items>${listItemsHtml(ui, index, selected)}</div>
  </div>`;
}

function confidenceText(c) {
  return c == null ? '' : `Confidence ${c.toFixed(2)}`;
}

function relRowHtml(ui, rel, centerId, chunkMap) {
  const end = (id) => id === centerId
    ? `<b class="tv-self-end">${ui.esc(id)}</b>`
    : `<button type="button" class="tv-elink" data-entity="${ui.esc(id)}">${ui.esc(id)}</button>`;
  const ch = chunkMap.get(rel.source_chunk_id);
  const src = rel.source_chunk_id
    ? ui.chunkButton(rel.source_chunk_id, ch?.label || rel.source_chunk_id, { sourceType: ch?.source_type, quote: rel.evidence })
    : '<span class="muted">No source chunk</span>';
  return `<li class="tv-rel">
    <div class="tv-triple">${end(rel.source)}<span class="tv-relname">${ui.esc(rel.relationship)}</span><span class="tv-arrow" aria-hidden="true">→</span>${end(rel.target)}</div>
    ${rel.evidence ? `<div class="quote">${ui.esc(rel.evidence)}</div>` : '<div class="muted tv-noquote">No evidence quote was saved for this link.</div>'}
    <div class="row tv-relmeta">${rel.confidence != null ? ui.chip(confidenceText(rel.confidence), 'plain') : ''}${src}</div>
  </li>`;
}

function relGroupHtml(ui, title, key, rels, centerId, chunkMap) {
  if (!rels.length) return `<section class="tv-group"><h3 class="eyebrow">${title} (0)</h3><p class="muted tv-none">None.</p></section>`;
  const sorted = [...rels].sort((a, b) => a.relationship.localeCompare(b.relationship) || (a.target + a.source).localeCompare(b.target + b.source));
  const all = saved.showAll[`${centerId}|${key}`];
  const visible = all ? sorted : sorted.slice(0, ROWS_PER_GROUP);
  const moreBtn = sorted.length > visible.length
    ? `<button type="button" class="btn sm" data-tv-more="${key}">Show ${sorted.length - visible.length} more</button>`
    : '';
  return `<section class="tv-group"><h3 class="eyebrow">${title} (${rels.length})</h3>
    <ol class="tv-rels">${visible.map(r => relRowHtml(ui, r, centerId, chunkMap)).join('')}</ol>${moreBtn}</section>`;
}

function detailHtml(ui, data, selected, notFound) {
  const { index, chunkMap } = data;
  const node = index.byId.get(selected);
  const out = index.out.get(selected) || [];
  const inc = (index.inc.get(selected) || []).filter(r => r.source !== selected); // self-loops live under outgoing
  const layout = egoLayout(index, selected);
  const capNote = layout.more
    ? `<p class="muted tv-note">Showing the ${layout.neighbors.length} most connected of ${layout.total} neighbors. All of them are listed below.</p>`
    : !layout.showEdgeLabels && layout.neighbors.length
      ? `<p class="muted tv-note">Hover a line to see its relationship. They're all listed below.</p>`
      : '';
  return `${notFound ? `<div class="tv-warn">${ui.icon('warn')}<span>Couldn't find “${ui.esc(notFound)}” in the graph. Showing ${ui.esc(selected)} instead.</span></div>` : ''}
    <div>
      <div class="row">${typeChip(ui, node.entity_type)}<span class="muted tv-counts">${out.length} outgoing · ${inc.length} incoming</span></div>
      <h2 class="tv-name" tabindex="-1">${ui.esc(node.id)}</h2>
      ${node.description ? `<p class="tv-desc">${ui.esc(node.description)}</p>` : '<p class="tv-desc muted">No description was extracted for this entity.</p>'}
    </div>
    <div class="tv-egowrap">
      <span class="eyebrow">Direct connections</span>
      ${egoSvg(layout, ui.esc)}
      ${capNote}
    </div>
    ${relGroupHtml(ui, 'Outgoing', 'out', out, selected, chunkMap)}
    ${relGroupHtml(ui, 'Incoming', 'in', inc, selected, chunkMap)}`;
}

function errorHtml(ui, err) {
  const offline = isApiError(err) && err.status === 0;
  const detail = err?.detail || err?.message || 'Unknown error';
  return `<div class="tv">${ui.errorCard({
    title: offline ? "Can't reach the backend" : "Couldn't load the graph",
    body: typeof detail === 'string' ? detail : JSON.stringify(detail),
  })}</div>`;
}

function emptyHtml(ui) {
  return `<div class="tv">${ui.emptyState({
    title: "The search index isn't loaded",
    body: 'Restart the Co-X server and it loads the index at startup.',
  })}</div>`;
}

// ---------------------------------------------------------------------------

export default {
  id: 'topics',
  label: 'Topics',
  icon: 'topics',

  async mount(el, ctx) {
    const ui = ctx.ui;
    let data = null;
    let selected = null;
    let alive = true;

    const pick = (wanted) => {
      if (wanted && data.index.byId.has(wanted)) return { id: wanted, notFound: null };
      const fallback = data.index.nodes[0]?.id ?? null;
      return { id: fallback, notFound: wanted || null };
    };

    const renderDetail = (notFound = null) => {
      const det = el.querySelector('[data-tv-detail]');
      if (det) det.innerHTML = detailHtml(ui, data, selected, notFound);
    };
    const renderList = () => {
      const items = el.querySelector('[data-tv-items]');
      if (items) items.innerHTML = listItemsHtml(ui, data.index, selected);
    };

    const renderAll = (notFound) => {
      el.innerHTML = `<div class="tv">
        <div class="ph"><div><span class="eyebrow">Knowledge graph</span><h1>Topics</h1><div class="sub">Every entity Co-X found, how it links to the others, and the quote behind each link.</div></div></div>
        ${stripHtml(ui, data.index)}
        <div class="tgrid">${listHtml(ui, data.index, selected)}<div class="card tdet" data-tv-detail></div></div>
      </div>`;
      renderDetail(notFound);
      const items = el.querySelector('[data-tv-items]');
      if (items) items.scrollTop = saved.listScroll;
    };

    // After a re-mount, keep the user's place: scroll the detail into view on the
    // stacked layout (list click), or move focus to the new entity's name (keyboard).
    const applyAfter = () => {
      const det = el.querySelector('[data-tv-detail]');
      if (saved.after === 'scroll' && globalThis.matchMedia?.('(max-width: 860px)').matches) {
        det?.scrollIntoView?.({ block: 'start' });
      } else if (saved.after === 'focus') {
        el.querySelector('.tv-name')?.focus?.({ preventScroll: false });
      }
      saved.after = null;
    };

    const start = async () => {
      if (ctx.status && ctx.status.indexed === false) { el.innerHTML = emptyHtml(ui); return; }
      el.innerHTML = `<div class="tv"><div class="card tv-loading" aria-busy="true"><span class="muted">Loading the knowledge graph…</span></div></div>`;
      try {
        data = await load(ctx);
      } catch (err) {
        if (alive) el.innerHTML = errorHtml(ui, err);
        return;
      }
      if (!alive) return;
      if (!data.indexed) { el.innerHTML = emptyHtml(ui); return; }
      if (!data.index.nodes.length) {
        el.innerHTML = `<div class="tv">${ui.errorCard({ title: 'The graph is empty', body: 'Nothing shared with this room has entities Co-X could pick out yet.', retry: false })}</div>`;
        return;
      }
      const p = pick(ctx.params?.entity);
      selected = p.id;
      renderAll(p.notFound);
      applyAfter();
    };

    const onClick = (e) => {
      const t = e.target;
      if (!(t instanceof Element)) return;
      const tog = t.closest('[data-tv-type]');
      if (tog) {
        const type = tog.dataset.tvType;
        saved.types.has(type) ? saved.types.delete(type) : saved.types.add(type);
        tog.setAttribute('aria-pressed', String(saved.types.has(type)));
        renderList();
        return;
      }
      const more = t.closest('[data-tv-more]');
      if (more) { saved.showAll[`${selected}|${more.dataset.tvMore}`] = true; renderDetail(); return; }
      // The shell's global [data-entity] handler navigates and re-mounts this view.
      const ent = t.closest('[data-entity]');
      if (ent && ent.classList.contains('ti')) saved.after = 'scroll';
    };
    const onKey = (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const g = e.target instanceof Element && e.target.closest('svg [data-entity]');
      if (g) { e.preventDefault(); saved.after = 'focus'; ctx.navigate('topics', { entity: g.getAttribute('data-entity') }); }
    };
    const onInput = (e) => {
      if (!(e.target instanceof Element) || !e.target.matches('[data-tv-q]')) return;
      saved.q = e.target.value;
      renderList();
    };
    const onScroll = (e) => {
      if (e.target instanceof Element && e.target.matches('[data-tv-items]')) saved.listScroll = e.target.scrollTop;
    };

    el.addEventListener('click', onClick);
    el.addEventListener('keydown', onKey);
    el.addEventListener('input', onInput);
    el.addEventListener('scroll', onScroll, true);

    await start();

    return () => {
      alive = false;
      el.removeEventListener('click', onClick);
      el.removeEventListener('keydown', onKey);
      el.removeEventListener('input', onInput);
      el.removeEventListener('scroll', onScroll, true);
    };
  },
};
