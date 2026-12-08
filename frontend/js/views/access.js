// Access screen: my collections and their levels, what Co-X can read in each room,
// and the activity log. Spec section 6.

const LEVELS = [['off', 'Off'], ['private', 'Private'], ['team', 'Team']];
const LEVEL_NAME = { off: 'Off', private: 'Private', team: 'Team' };
const LEVEL_TONE = { off: 'plain', private: 'warn', team: 'good' };
const LEVEL_HELP = {
  off: 'Stored, never read.',
  private: 'Only you can ask Co-X about it, in your personal room.',
  team: 'Everyone can ask Co-X about it.',
};

function levelName(l) {
  return LEVEL_NAME[l] || String(l || '');
}

function collectionRow(ui, c) {
  const { esc } = ui;
  return `<li class="ac-row" data-collection-row="${esc(c.id)}">
    <div class="ac-main">
      <b>${esc(c.name)}</b>
      <span class="muted">${esc(LEVEL_HELP[c.level] || '')}${c.level !== c.starting_level ? ` Started as ${esc(levelName(c.starting_level))}.` : ''}</span>
    </div>
    ${ui.segmented(LEVELS, c.level, `data-collection="${esc(c.id)}" data-level`, `Level for ${c.name}`)}
  </li>`;
}

function mineCard(ui, me, collections) {
  if (me.is_admin) {
    return `<section class="card mini" aria-labelledby="ac-mine"><h2 id="ac-mine">My collections</h2>
      <p class="muted">The admin doesn't own any collections, so there's nothing to share or hide here. The admin can reset the demo and can't read anyone's private collections.</p></section>`;
  }
  return `<section class="card mini" aria-labelledby="ac-mine">
    <div><h2 id="ac-mine">My collections</h2>
    <p class="muted">Pick who Co-X can read each one for. Only you can change these.</p></div>
    ${collections.length ? `<ul class="ac-list">${collections.map((c) => collectionRow(ui, c)).join('')}</ul>` : '<p class="muted">You don\'t own any collections.</p>'}
  </section>`;
}

function roomCard(ui, title, blurb, data) {
  const { esc } = ui;
  const list = data?.collections || [];
  return `<div class="ac-room" data-room-card="${esc(data?.room || '')}">
    <div class="row between"><h3>${esc(title)}</h3><span class="muted">${list.length} ${list.length === 1 ? 'collection' : 'collections'}</span></div>
    <p class="muted">${esc(blurb)}</p>
    ${list.length
      ? `<ul class="ac-reads">${list.map((c) => `<li><span>${esc(c.name)}</span><span class="muted">${esc(ui.memberName(c.owner))}</span>${ui.chip(levelName(c.level), LEVEL_TONE[c.level] || 'plain')}</li>`).join('')}</ul>`
      : '<p class="muted">Nothing. Co-X would answer "Nothing shared with this room covers that."</p>'}
  </div>`;
}

function readCard(ui, me, team, personal) {
  const day = ui.storyDate(team?.day ?? me.day);
  return `<section class="card mini" aria-labelledby="ac-read">
    <div><h2 id="ac-read">What Co-X can read here</h2>
    <p class="muted">For each room, the collections Co-X may use when it answers, as of ${ui.esc(day)}. Anything dated after the story day isn't read yet.</p></div>
    <div class="ac-rooms" aria-live="polite">
      ${roomCard(ui, 'Team room', 'Team-level collections only. Nobody\'s private collections.', team)}
      ${personal ? roomCard(ui, 'My personal room', 'Team-level collections, plus my private ones.', personal) : ''}
    </div>
    <p class="muted ac-note">If you un-share a collection, anything Co-X wrote from it is hidden for everyone. Co-X can't undo what someone has already read.</p>
  </section>`;
}

function activityText(ui, e) {
  const who = ui.memberName(e.member_key);
  const d = e.detail || {};
  if (e.action === 'level_change') {
    return `${who} changed ${d.name || d.collection_id} from ${levelName(d.from)} to ${levelName(d.to)}.`;
  }
  return `${who}: ${String(e.action || 'did something').replace(/_/g, ' ')}.`;
}

function activityCard(ui, entries) {
  const { esc } = ui;
  const rows = entries.map((e) => `<li class="ac-act">
      <span>${esc(activityText(ui, e))}</span>
      <span class="muted">${esc(e.detail?.room === 'team' ? 'Team room' : 'Only you')} · <time datetime="${esc(e.created_at)}">${esc(ui.timeLabel(e.created_at))}</time></span>
    </li>`).join('');
  return `<section class="card mini" aria-labelledby="ac-log">
    <div><h2 id="ac-log">Activity</h2>
    <p class="muted">Changes the team can see, and the ones only you can.</p></div>
    ${entries.length ? `<ul class="ac-list">${rows}</ul>` : '<p class="muted">Nothing yet. Change a level above and it shows up here.</p>'}
  </section>`;
}

function resetCard() {
  return `<section class="card mini" aria-labelledby="ac-reset"><h2 id="ac-reset">Reset the demo</h2>
    <p class="muted">Puts every level back to where it started, clears the thread, pins and activity, and moves the story day back to Nov 9.</p>
    <div><button class="btn" type="button" data-reset>Reset demo</button></div></section>`;
}

export default {
  id: 'access',
  label: 'Access',
  icon: 'access',

  async mount(el, ctx) {
    const { ui, api, me } = ctx;
    let alive = true;

    el.innerHTML = `<div class="ph"><div><h1>Access</h1><p class="sub">You decide what Co-X can read. Off means stored and never read. Private means only you. Team means everyone.</p></div></div>
      <div class="ac" aria-busy="true"><div class="loading"><span class="spin" aria-hidden="true"></span>Loading…</div></div>`;
    const body = el.querySelector('.ac');

    async function load() {
      const [mine, team, personal, log] = await Promise.all([
        api.collections(),
        api.access('team'),
        me.is_admin ? Promise.resolve(null) : api.access('personal:' + me.member_key),
        api.activity(),
      ]);
      return { mine: mine.collections || [], team, personal, log: log.activity || [] };
    }

    function render(d) {
      body.innerHTML = `${mineCard(ui, me, d.mine)}${readCard(ui, me, d.team, d.personal)}${activityCard(ui, d.log)}${me.is_admin ? resetCard() : ''}`;
      body.removeAttribute('aria-busy');
    }

    async function refresh() {
      try {
        const d = await load();
        if (alive) render(d);
      } catch (err) {
        if (alive && err?.status !== 401) {
          body.innerHTML = ui.errorCard({ title: "Couldn't load the Access screen", body: err?.detail || String(err) });
          body.removeAttribute('aria-busy');
        }
      }
    }

    async function onClick(e) {
      const t = e.target instanceof Element ? e.target : null;
      if (!t) return;
      const btn = t.closest('[data-level]');
      if (btn) {
        const id = btn.dataset.collection;
        const level = btn.dataset.level;
        if (btn.getAttribute('aria-pressed') === 'true') return;
        body.querySelectorAll(`[data-collection="${CSS.escape(id)}"]`).forEach((b) => { b.disabled = true; });
        try {
          await api.setLevel(id, level);
          ui.toast(`Set to ${levelName(level)}.`);
        } catch (err) {
          if (err?.status !== 401) ui.toast(err?.detail || "Couldn't change that level.");
        }
        await refresh();
        body.querySelector(`[data-collection="${CSS.escape(id)}"][data-level="${CSS.escape(level)}"]`)?.focus();
        return;
      }
      if (t.closest('[data-reset]') && window.confirm('Reset the demo? This clears the thread, pins and activity.')) {
        try {
          await api.reset();
          await ctx.refreshMe();
          ui.toast('Demo reset to Nov 9.');
        } catch (err) {
          ui.toast(err?.detail || "Couldn't reset the demo.");
        }
        await refresh();
      }
    }

    el.addEventListener('click', onClick);
    await refresh();
    return () => { alive = false; el.removeEventListener('click', onClick); };
  },
};
