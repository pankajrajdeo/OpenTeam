// Settings > Phone and chat apps: the ways to the team from elsewhere, each in one row. The page of one app is in chat.js.
import { h, icon } from '../../parts/element.js';
import { brand } from '../../parts/brand.js';
import { row, rows } from '../../parts/row.js';
import { beta } from '../../parts/beta.js';
import { state } from '../../parts/state.js';
import { count } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { APPS, channels, drawApp, standing } from './chat.js';
import { address, notYet, only, part } from './page.js';
import { remote } from './phone.js';

export const live = true;
export const title = (at) => APPS[at.of]?.name ?? 'Phone and chat apps';
export function enter(at) {
  if (app.me.device) return;
  channels.load();
  if (!at.of) remote.load();
}
export const tick = () => {
  if (!app.me.device) channels.load();
}; // a code that is used, a connection that comes up

const way = (href, title_, about, now, front, tried = true) =>
  row({
    href,
    front,
    title: tried ? title_ : [title_, ' ', beta()],
    about: [h('span', {}, about), now ?? ''],
    end: icon('right', 's'),
  });

function phone() {
  const { data } = remote;
  const n = data?.devices.length ?? 0;
  const now = !data
    ? ''
    : !data.on
      ? state('next', n ? 'Off' : 'Not set up')
      : n
        ? state('done', `${count(n, 'phone')} paired`)
        : state('next', 'On, no phone yet');
  return way(
    address('phone'),
    'Your phone',
    'This page, over your own private network',
    now,
    h('span', { class: 'official' }, icon('phone')),
  );
}

export function draw(at) {
  if (app.me.device) return [only('Phones and chat apps are connected')];
  if (APPS[at.of]) return drawApp(at.of);
  const waits = app.me.questions;
  return [
    part(
      'Reach your team',
      null,
      h(
        'p',
        { class: 'quiet' },
        'From elsewhere, while this computer is on. Messages go out from here, so it needs no public address.',
      ),
      rows(
        phone(),
        notYet(channels)
          ? ''
          : Object.entries(APPS).map(([id, one]) =>
              way(address('chat', { of: id }), one.name, one.about, standing(channels.data[id]), brand(id), false),
            ),
      ),
      notYet(channels, 'Loading the chat apps') ?? '',
    ),
    part(
      'Let it answer others',
      null,
      rows(
        way(
          address('channel-agents'),
          'Channel agents',
          'Answer questions of other people in a channel, from the files you name',
          waits ? state('yours', `${count(waits, 'question')} to decide`) : '',
          h('span', { class: 'brand' }, icon('say')),
          false,
        ),
      ),
    ),
  ];
}
