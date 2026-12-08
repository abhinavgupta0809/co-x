// Team room: the shared thread, who's here, what's shared, and pins. Spec sections 7 and 10.

import { mountRoom } from '../chat.js';

export default {
  id: 'team',
  label: 'Team',
  icon: 'team',

  mount(el, ctx) {
    return mountRoom(el, ctx, { room: 'team', kind: 'team' });
  },
};
