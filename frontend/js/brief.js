// How a finished Co-X answer renders in a room. Adapted from the old Ask view's
// brief card (commit 6bdc6fb, frontend/js/views/ask.js): the per-claim source
// chips and the evidence matching are the same; the input is now a chat message.
//
// Pure: data in, HTML string out. Every string from a person, the model or a
// document goes through ui.esc (or ui.richText, which escapes first).
//
// A message carries citations as ids and labels only. The room fetches each cited
// document chunk once (GET /chunks/{id}?room=) and passes them in as `chunks`, a
// Map of chunk id to the chunk (or null if it couldn't be read). With the text in
// hand, each key point, risk and action gets a chip for the source it came from.

const arr = (x) => (Array.isArray(x) ? x : []);
const str = (x) => (typeof x === 'string' ? x : x == null ? '' : String(x));

export const PIN_KINDS = Object.freeze([['decision', 'Decision'], ['fact', 'Fact'], ['open', 'Open question']]);
export const PIN_NAME = Object.freeze(Object.fromEntries(PIN_KINDS));

/* ---------- Citations ---------- */

// "data:<name>" is a metric, "pin-<n>" a pin, anything else a document chunk.
export function citationKind(id) {
  const s = str(id);
  if (s.startsWith('data:')) return 'data';
  if (/^pin-\d+$/.test(s)) return 'pin';
  return 'doc';
}

export function docCitationIds(message) {
  return arr(message?.citations).map((c) => str(c?.id)).filter((id) => id && citationKind(id) === 'doc');
}

/* ---------- Per-claim attribution (same matching as the old Ask view) ---------- */

const MIN_CLAIM_CHARS = 12;  // shorter lines match too easily to count as a citation
const MAX_CLAIM_CHIPS = 3;

// Collapse whitespace runs to one space and fold curly quotes to straight ones,
// keeping a map from each normalized char back to its index in the original.
function normalizeWithMap(text) {
  const s = str(text);
  let norm = '';
  const map = [];
  let inSpace = false;
  for (let i = 0; i < s.length; i++) {
    let c = s[i];
    if (/\s/.test(c)) {
      if (inSpace || norm === '') continue;
      inSpace = true;
      c = ' ';
    } else {
      inSpace = false;
      if (c === '‘' || c === '’') c = "'";
      else if (c === '“' || c === '”') c = '"';
    }
    norm += c;
    map.push(i);
  }
  return { norm, map, src: s };
}

const normalizeLine = (line) => normalizeWithMap(line).norm.trim();

// evidence: [{ chunk_id, text, label, source_type }]
export function indexEvidence(evidence) {
  return arr(evidence).filter((ev) => ev && ev.chunk_id && ev.text).map((ev) => ({ ev, ...normalizeWithMap(ev.text) }));
}

// The evidence items whose text contains this line, each with the exact original
// substring to highlight. No match means no chip: never guess.
export function findClaimSources(line, indexed) {
  const needle = normalizeLine(line);
  if (needle.length < MIN_CLAIM_CHARS) return [];
  const out = [];
  const seen = new Set();
  for (const { ev, norm, map, src } of indexed) {
    const id = str(ev.chunk_id);
    if (seen.has(id)) continue;
    const at = norm.indexOf(needle);
    if (at < 0) continue;
    seen.add(id);
    out.push({ ev, quote: src.slice(map[at], map[at + needle.length - 1] + 1) });
    if (out.length >= MAX_CLAIM_CHIPS) break;
  }
  return out;
}

// The first claim in the answer that came from each chunk, to highlight when it opens.
export function firstClaimQuoteByChunk(b, indexed) {
  const quotes = new Map();
  for (const line of [b.key_points, b.risks, b.action_items].flatMap(arr).map(str)) {
    for (const { ev, quote } of findClaimSources(line, indexed)) {
      const id = str(ev.chunk_id);
      if (!quotes.has(id)) quotes.set(id, quote);
    }
  }
  return quotes;
}

/* ---------- Render ---------- */

function firstName(name) {
  return str(name).split(' ')[0];
}

// The evidence the room has text for: cited document chunks that were fetched.
function evidenceFor(message, chunks) {
  const out = [];
  for (const c of arr(message.citations)) {
    const id = str(c?.id);
    if (citationKind(id) !== 'doc') continue;
    const chunk = chunks?.get(id);
    out.push({
      chunk_id: id,
      text: chunk?.text || '',
      label: chunk?.metadata?.title || chunk?.label || c.label || id,
      source_type: chunk?.source_type,
      owner_name: c.owner_name,
    });
  }
  return out;
}

function renderClaim(ui, line, indexed, room) {
  const chips = findClaimSources(line, indexed)
    .map(({ ev, quote }) => ui.chunkButton(str(ev.chunk_id), ev.label, { sourceType: ev.source_type, quote, room }))
    .join('');
  return `<li><span>${ui.esc(line)}</span>${chips ? `<span class="claim-src">${chips}</span>` : ''}</li>`;
}

function renderSection(ui, title, items, indexed, room, tone) {
  const list = arr(items).map(str).filter((s) => s.trim());
  if (!list.length) return '';
  const head = `<span class="eyebrow sec-h">${tone === 'warn' ? ui.icon('warn') : ''}${ui.esc(title)}</span>`;
  return `<section class="sec${tone === 'warn' ? ' sec--warn' : ''}">${head}
    <ul>${list.map((s) => renderClaim(ui, s, indexed, room)).join('')}</ul></section>`;
}

function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

export function renderCitations(ui, message, evidence, quotes, room) {
  const byId = new Map(evidence.map((ev) => [ev.chunk_id, ev]));
  const items = arr(message.citations).map((c) => {
    const id = str(c?.id);
    const kind = citationKind(id);
    if (kind === 'data') return `<span class="cite cite-data" title="Open to all five, read by code">${ui.icon('chart')}<span>${ui.esc(c.label || id)}</span></span>`;
    if (kind === 'pin') return `<span class="cite cite-pin" title="A pin in this room">${ui.icon('pin')}<span>${ui.esc(c.label || id)}</span></span>`;
    const ev = byId.get(id) || { label: c.label || id };
    const owner = c.owner_name ? ` · ${firstName(c.owner_name)}` : '';
    return ui.chunkButton(id, `${ev.label}${owner}`, { sourceType: ev.source_type, quote: quotes.get(id), cited: true, room });
  });
  if (!items.length) return '';
  return `<div class="cites"><span class="eyebrow">Sources</span>${items.join('')}</div>`;
}

export function renderContextUsed(ui, cu) {
  if (!cu || typeof cu !== 'object') return '';
  const bits = arr(cu.sources).map((s) => `<span class="cu">${ui.esc(s.name || ui.memberName(s.owner))} <b>${ui.esc(Number(s.count) || 0)}</b></span>`);
  bits.push(`<span class="cu">${ui.esc(plural(Number(cu.pins) || 0, 'pin', 'pins'))}</span>`);
  bits.push(`<span class="cu">${ui.esc(plural(Number(cu.messages) || 0, 'message', 'messages'))}</span>`);
  for (const d of arr(cu.data)) bits.push(`<span class="cu cu-data">${ui.icon('chart')}${ui.esc(d)}</span>`);
  return `<div class="ctxused" aria-label="Context used"><span class="eyebrow">Context used</span>${bits.join('')}</div>`;
}

// A finished, visible Co-X answer. `chunks` is the Map of fetched cited chunks.
export function renderAnswer(ui, message, { room, chunks } = {}) {
  const m = message && typeof message === 'object' ? message : {};
  const evidence = evidenceFor(m, chunks);
  const indexed = indexEvidence(evidence);
  const quotes = firstClaimQuoteByChunk(m, indexed);
  const nKey = arr(m.key_points).length;
  const nRisk = arr(m.risks).length;
  const nAct = arr(m.action_items).length;
  const counts = [nKey && plural(nKey, 'key point', 'key points'), nRisk && plural(nRisk, 'risk', 'risks'), nAct && plural(nAct, 'action', 'actions')].filter(Boolean);
  const details = counts.length
    ? `<details class="brief-more"><summary>${ui.esc(counts.join(', '))}</summary>
        ${renderSection(ui, 'Key points', m.key_points, indexed, room)}
        ${renderSection(ui, 'Risks', m.risks, indexed, room, 'warn')}
        ${renderSection(ui, 'Actions', m.action_items, indexed, room)}
      </details>`
    : '';
  return `<div class="brief${m.covered === false ? ' uncovered' : ''}">
    <div class="say">${ui.richText(str(m.body))}</div>
    ${renderCitations(ui, m, evidence, quotes, room)}
    ${details}
    ${renderContextUsed(ui, m.context_used)}
  </div>`;
}
