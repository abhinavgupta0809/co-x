// Sources view: the chunks Co-X can read in the chosen room, grouped by source type.

function header(ui) {
  return `<div class="ph"><div><h1>Sources</h1><p class="sub">The Slack messages, emails, meeting notes and documents Co-X can read in this room. Open one to read the full text.</p></div></div>`;
}

function providerCard(ui, status) {
  const { esc } = ui;
  const p = ui.providerInfo(status);
  const built = status?.last_ingest?.ingested_at
    ? `<p class="muted">Search index built <time datetime="${esc(status.last_ingest.ingested_at)}">${esc(ui.timeLabel(status.last_ingest.ingested_at))}</time>.</p>`
    : '';
  return `<section class="card mini prov prov-${p.tone}" aria-labelledby="prov-h">
      <div class="row between"><h2 id="prov-h">${esc(p.label)}</h2>${p.model ? ui.chip(p.model, p.tone) : ''}</div>
      <p>${esc(p.blurb)}</p>${built}
    </section>`;
}

function chunkRow(ui, c) {
  const { esc } = ui;
  const meta = [c.author, ui.timeLabel(c.timestamp)].filter(Boolean).map(esc).join(' · ');
  return `<li><button class="crow" type="button" data-chunk="${esc(c.id)}">
    ${ui.sourceBadge(c.source_type)}
    <span class="crow-main">
      <span class="crow-top"><b>${esc(c.label || c.id)}</b>${meta ? `<span class="muted">${meta}</span>` : ''}</span>
      <span class="crow-prev">${esc(c.preview || '')}${c.chars > (c.preview || '').length ? '…' : ''}</span>
    </span>
  </button></li>`;
}

function groupsHtml(ui, chunks) {
  const groups = new Map();
  for (const c of chunks) {
    const k = c.source_type || 'other';
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(c);
  }
  const order = ui.SOURCE_ORDER;
  const keys = [...order.filter((k) => groups.has(k)), ...[...groups.keys()].filter((k) => !order.includes(k))];
  return keys.map((k) => {
    const list = groups.get(k);
    return `<section class="card sgroup" aria-labelledby="g-${ui.esc(k)}">
      <div class="sghead">${ui.sourceBadge(k)}<h2 id="g-${ui.esc(k)}">${ui.esc(ui.sourceName(k))}</h2><span class="muted">${list.length} ${list.length === 1 ? 'chunk' : 'chunks'}</span></div>
      <ul class="crows">${list.map((c) => chunkRow(ui, c)).join('')}</ul>
    </section>`;
  }).join('');
}

export default {
  id: 'sources',
  label: 'Sources',
  icon: 'sources',

  async mount(el, ctx) {
    const { ui, api, status, room } = ctx;

    if (!status) {
      el.innerHTML = header(ui) + ui.errorCard({
        title: "Can't reach the backend",
        body: 'Start the Co-X server, then try again.',
      });
      return;
    }

    el.innerHTML = header(ui) + `<div class="sgrid">${providerCard(ui, status)}</div>
      <div class="sources-list" aria-busy="true"><div class="loading"><span class="spin" aria-hidden="true"></span>Loading sources…</div></div>`;

    // The finder links to #sources?chunk=<id>: open that source in the drawer.
    if (ctx.params?.chunk) ui.openChunk(ctx.params.chunk, { room });

    const list = el.querySelector('.sources-list');
    try {
      const res = await api.chunks(room);
      const chunks = res?.chunks || [];
      list.innerHTML = res?.indexed === false
        ? ui.errorCard({ title: "The search index isn't loaded", body: 'Restart the Co-X server and it loads the index at startup.', retry: false })
        : chunks.length
          ? `<div class="row between sl-head"><h2>Sources in this room</h2><span class="muted">${chunks.length} total</span></div>${groupsHtml(ui, chunks)}`
          : ui.emptyState({ title: 'Nothing shared with this room yet', body: 'Collections set to Team show up in both rooms. Private ones show up only in your personal room.' });
    } catch (err) {
      if (err?.status !== 401) list.innerHTML = ui.errorCard({ title: "Couldn't load the sources", body: err?.detail || String(err) });
    } finally {
      list.removeAttribute('aria-busy');
    }
  },
};
