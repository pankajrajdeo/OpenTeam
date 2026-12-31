// One line at the foot of the list after OpenTeam was updated: once, until it is closed or a day has passed.
import { $, h } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';

const KEY = 'openteam.version';
const DAY = 24 * 60 * 60 * 1000;
const NOTES = 'https://github.com/pankajrajdeo/OpenTeam/blob/main/CHANGELOG.md';

let line = null;

function close() {
  store.write(KEY, { seen: app.me.version });
  line?.remove();
  line = null;
}

export function drawUpdated() {
  const version = app.me?.version;
  if (!version) return;
  const was = store.read(KEY, (v) => typeof v?.seen === 'string', null);
  if (!was) return store.write(KEY, { seen: version });
  if (was.seen === version) {
    line?.remove();
    line = null;
    return;
  }
  const since = was.to === version ? was.since : Date.now();
  if (was.to !== version) store.write(KEY, { seen: was.seen, to: version, since });
  if (Date.now() - since > DAY) return close();
  if (line) return;
  line = h(
    'div',
    { class: 'updated' },
    h(
      'p',
      {},
      `OpenTeam was updated to ${version}. `,
      h('a', { href: NOTES, target: '_blank', rel: 'noopener noreferrer', onclick: close }, 'What is new'),
    ),
    iconButton(
      'close',
      'Close this note',
      () => {
        close();
        $('settings-link').focus();
      },
      { class: 'low', title: 'Close' },
    ),
  );
  $('foot').before(line);
}
