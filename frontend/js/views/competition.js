// Competition: per competitor, the Android rating and the reviews Google shows on its public
// Play page, then the saved news. Everything here was saved earlier; nothing is fetched live.

export function sortNews(items) {
  return [...(items || [])].sort((a, b) => String(b.date || '').localeCompare(String(a.date || '')));
}

export function newsItemHtml(ui, n) {
  const { esc } = ui;
  const href = ui.safeUrl(n.link);
  const title = href
    ? `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(n.headline)}</a>`
    : esc(n.headline);
  const tag = ui.chip(n.tag === 'Real' ? `Real, saved ${ui.timeLabel(n.saved)}` : 'Simulated', n.tag === 'Real' ? 'info' : 'warn');
  const meta = [n.publisher, ui.timeLabel(n.date)].filter(Boolean).map(esc).join(' · ');
  return `<li class="rv-item" data-news="${esc(n.id)}" data-tag="${esc(n.tag)}">
    <div class="row">${tag}<span class="muted rv-meta">${meta}</span></div>
    <p class="rv-head">${title}</p>
    ${n.summary ? `<p class="muted">${esc(n.summary)}</p>` : ''}
  </li>`;
}

export function reviewHtml(ui, r) {
  const { esc } = ui;
  const stars = Number(r.stars);
  const label = Number.isFinite(stars) ? `${stars} of 5 stars` : 'No star rating';
  return `<li class="rv-review" data-review>
    <div class="row"><span class="rv-stars">${esc(label)}</span><span class="muted rv-meta">${esc(ui.timeLabel(r.date))}</span></div>
    <p>${esc(r.text)}</p>
  </li>`;
}

export function androidHtml(ui, a) {
  const { esc } = ui;
  if (!a || a.rating == null) {
    return `<div class="rv-android" data-android="none"><h3>Android app</h3>
      <p class="muted">No Android rating saved for this company.</p></div>`;
  }
  const href = ui.safeUrl(a.link);
  const link = href ? ` <a href="${esc(href)}" target="_blank" rel="noopener noreferrer">Google Play page</a>` : '';
  const reviews = Array.isArray(a.reviews) ? a.reviews : [];
  return `<div class="rv-android" data-android="saved"><h3>Android app</h3>
    <div class="row"><span class="rv-rating">${esc(a.rating)} <span class="muted">of 5</span></span>
      ${a.review_count_text ? `<span class="muted">${esc(a.review_count_text)}</span>` : ''}
      ${ui.chip(`Real, saved ${ui.timeLabel(a.fetched)}`, 'info')}</div>
    <p class="muted rv-meta">${link}</p>
    ${reviews.length ? `<p class="rv-label">Reviews Google shows on the public page, not a sample</p>
      <ul class="rv-list">${reviews.map((r) => reviewHtml(ui, r)).join('')}</ul>` : ''}
  </div>`;
}

export function companyHtml(ui, c) {
  const { esc } = ui;
  const items = sortNews(c.news);
  return `<section class="card rv-co" data-company="${esc(c.company)}" aria-labelledby="rv-${esc(c.company)}">
    <h2 id="rv-${esc(c.company)}">${esc(c.company)}</h2>
    ${androidHtml(ui, c.android)}
    <div class="rv-news"><h3>Saved news</h3>
    ${items.length ? `<ul class="rv-list">${items.map((n) => newsItemHtml(ui, n)).join('')}</ul>` : `<p class="muted">No news saved for ${esc(c.company)}.</p>`}
    </div>
  </section>`;
}

export default {
  id: 'competition',
  label: 'Competition',
  icon: 'competition',

  async mount(el, ctx) {
    const { api, ui } = ctx;
    let data;
    try {
      data = await api.competition();
    } catch (err) {
      el.innerHTML = ui.errorCard({ title: "Couldn't load the competition page", body: err?.detail || String(err) });
      return undefined;
    }
    const companies = Array.isArray(data?.companies) ? data.companies : [];
    el.innerHTML = `<div class="ph"><div><h1>Competition</h1>
        <p class="sub">What eBay, Etsy, Poshmark, Depop, ThredUp and Mercari show the public: their Android app rating and the news we saved. We read only public pages, never anything behind a login.</p></div></div>
      <p class="muted rv-note">Ratings and the few reviews shown come from each app's public Google Play page, saved once. News links go to the publisher; we keep the headline and our own one-line summary, never the article.</p>
      <div class="rv-grid">${companies.length ? companies.map((c) => companyHtml(ui, c)).join('') : ui.emptyState({ title: 'No competitor data saved yet' })}</div>`;
    return undefined;
  },
};
