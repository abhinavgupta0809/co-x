// Draft: Theo's "Fees 2.0" PRD, with past work from the finder beside it. Spec section 9.
// The finder never writes text. It checks when the draft opens and 3 seconds after typing stops.

export const DEBOUNCE_MS = 3000;
export const MAX_CHARS = 20000;

export const STARTER = `Fees 2.0: product requirements (draft)

Goal
Move to a flat seller fee and no buyer fee, so sellers keep more of every sale and checkout stays simple.

Plan
- Seller pays a flat fee. Buyers pay none.
- Roll out to a small group of sellers first, then everyone.
- Roll back right away if checkout completion drops.

Open questions
- What did the last fee change assume about conversion and seller behavior?
- Which sellers get the new fee first?
`;

const OUTCOME = {
  worked: ['Worked', 'good'],
  failed: ['Failed', 'bad'],
  reversed: ['Reversed', 'warn'],
  ignored: ['Ignored', 'plain'],
};

// The first is_new we see for an id sticks for the session, so the badge doesn't drop
// when a later call comes back with is_new false.
const firstSeen = new Map();
export function rememberNew(map, key, isNew) {
  if (!map.has(key)) map.set(key, !!isNew);
  return map.get(key);
}

export function chunkIdFromLink(link, fallbackId) {
  const m = /[?&]chunk=([^&#]+)/.exec(String(link || ''));
  return m ? decodeURIComponent(m[1]) : `${fallbackId}_chunk_0`;
}

export function resultHtml(ui, r, { isNew, room }) {
  const { esc } = ui;
  const [label, tone] = OUTCOME[r.outcome] || [String(r.outcome || 'Unknown'), 'plain'];
  const chunk = chunkIdFromLink(r.link, r.id);
  return `<li class="fd-item${isNew ? ' is-new' : ''}" data-result="${esc(r.id)}" data-new="${isNew}">
    <div class="row">${isNew ? ui.chip('New', 'info') : ''}${ui.chip(label, tone)}<span class="muted">${esc(ui.memberName(r.owner))}</span></div>
    <a class="fd-title" href="#" data-chunk="${esc(chunk)}" data-room="${esc(room)}">${esc(r.title)}</a>
  </li>`;
}

export function panelHtml(ui, results, { room, key }) {
  if (!results.length) {
    return `<p class="muted fd-empty">Nothing in your past work matches this draft yet.</p>`;
  }
  return `<ul class="fd-list">${results.map((r) => resultHtml(ui, r, { isNew: rememberNew(firstSeen, `${key}:${r.id}`, r.is_new), room })).join('')}</ul>`;
}

export default {
  id: 'draft',
  label: 'Draft',
  icon: 'draft',

  async mount(el, ctx) {
    const { api, ui, me } = ctx;
    if (me?.is_admin) {
      el.innerHTML = `<div class="ph"><div><h1>Draft</h1></div></div>${ui.emptyState({ title: 'The admin has no drafts', body: 'Join as one of the five people to write a draft and see past work beside it.' })}`;
      return undefined;
    }
    const room = `personal:${me.member_key}`;
    el.innerHTML = `<div class="ph"><div><h1>Draft</h1>
        <p class="sub">Write here. Co-X looks through your past work for things that got an outcome, and lists them beside you. It doesn't write for you.</p></div></div>
      <div class="fd-grid">
        <section class="card fd-editor" aria-label="Fees 2.0 draft">
          <label class="eyebrow" for="fd-text">Fees 2.0</label>
          <textarea id="fd-text" class="fd-text" data-draft maxlength="${MAX_CHARS}" spellcheck="true"></textarea>
        </section>
        <aside class="card mini fd-panel" aria-label="Past work">
          <div class="row between"><h2>Past work</h2><span class="muted fd-status" data-fd-status role="status"></span></div>
          <div data-fd-results><p class="muted">Looking through your past work…</p></div>
        </aside>
      </div>`;
    const box = el.querySelector('[data-draft]');
    const results = el.querySelector('[data-fd-results]');
    const status = el.querySelector('[data-fd-status]');
    box.value = STARTER;

    const st = { alive: true, timer: null, token: 0 };

    async function check() {
      const token = ++st.token;
      status.textContent = 'Checking…';
      try {
        const data = await api.finder(box.value);
        if (!st.alive || token !== st.token) return;
        results.innerHTML = panelHtml(ui, data.results || [], { room, key: me.member_key });
        status.textContent = 'Up to date';
      } catch (err) {
        if (!st.alive || token !== st.token) return;
        status.textContent = '';
        results.innerHTML = `<p class="muted">Couldn't look through past work: ${ui.esc(err?.detail || String(err))}</p>`;
      }
    }

    function onInput() {
      clearTimeout(st.timer);
      status.textContent = 'Waiting for you to stop typing…';
      st.timer = setTimeout(check, DEBOUNCE_MS);
    }

    box.addEventListener('input', onInput);
    check();
    return () => {
      st.alive = false;
      clearTimeout(st.timer);
      box.removeEventListener('input', onInput);
    };
  },
};
