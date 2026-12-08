// Personal room: Co-X answers every message, from team collections plus your private
// ones, and an answer can be shared to the team. Spec sections 7 and 10.

import { mountRoom } from '../chat.js';

export default {
  id: 'personal',
  label: 'Personal',
  icon: 'personal',

  mount(el, ctx) {
    const { ui, me } = ctx;
    if (me?.is_admin) {
      el.innerHTML = `<div class="chat"><div class="ph"><div><h1>Personal room</h1></div></div>
        <div class="card empty" data-admin-note>${ui.icon('personal', 'ic empty-ic')}<h2>The admin doesn't have a personal room</h2>
          <p class="muted">Personal rooms belong to the five people at Refoldly. Use the team room to post as the admin.</p>
          <button class="btn" type="button" data-nav="team">${ui.icon('team')}Go to the team room</button></div></div>`;
      return undefined;
    }
    return mountRoom(el, ctx, { room: 'personal:' + me.member_key, kind: 'personal' });
  },
};
