// The agents that OpenTeam knows by name, as tiles with their marks. One that is on this computer is added with a press; for the others
// the maker's own line stands there, and the person runs it. OpenTeam installs only the three built-in programs (install.js).
import { h, icon } from '../../../parts/element.js';
import { button, submit } from '../../../parts/button.js';
import { form } from '../../../parts/field.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { capital } from '../../../parts/words.js';
import { api } from '../../../app/server.js';
import { command } from '../ms-steps.js';
import { TRIED, agents, changed, look, markOf, show } from './data.js';
import { beta, betaNote } from '../../../parts/beta.js';

const out = (a) => h('a', { href: a.site, target: '_blank', rel: 'noopener noreferrer' }, `About ${a.label}`);

function add(a) {
  dialog(
    [markOf(a.id), `Add ${a.label}`],
    form(
      async () => {
        await agents.load();
        const now = agents.data?.known.find((x) => x.id === a.id) ?? a;
        if (!now.installed)
          throw new Error(
            `${a.label} is not found yet. If you installed it just now, open a new terminal once and see whether “${a.command}” starts there.`,
          );
        await api('/api/agents', { id: a.id });
        close();
        show(a.id);
        await changed();
        look(a.id);
      },
      h(
        'p',
        {},
        a.installed
          ? `${a.label} is on this computer. Your team uses it with the account that you have there.`
          : `${a.label} is not on this computer yet. Install it in a terminal with the line of its maker, then come back.`,
      ),
      a.installed || !a.install ? '' : command(a.install),
      TRIED.has(a.id) ? '' : betaNote(a.label),
      h('p', { class: 'small quiet' }, a.note ? `${capital(a.note)}. ` : '', out(a)),
      h('div', { class: 'acts' }, cancel(), submit(a.installed ? 'Add and try' : 'It is installed')),
    ),
  );
}

const tile = (a) =>
  h(
    'button',
    { type: 'button', class: 'service', 'aria-label': `Add ${a.label}: ${a.about}`, onclick: () => add(a) },
    markOf(a.id),
    h('span', {}, h('b', {}, a.label, TRIED.has(a.id) ? '' : beta()), h('small', {}, a.about)),
    a.installed ? h('span', { class: 'pill' }, 'Installed') : icon('plus', 's'),
  );

// Those found on this computer stand in view; the others are folded under one line. Added ones are in the list above.
export function gallery(custom) {
  const rest = agents.data.known.filter((a) => !a.added);
  const found = rest.filter((a) => a.installed);
  const other = rest.filter((a) => !a.installed);
  const untried = other.every((a) => !TRIED.has(a.id));
  return h(
    'section',
    { class: 'services' },
    found.length ? h('div', { class: 'tiles-of' }, found.map(tile)) : '',
    other.length
      ? h(
          'details',
          { class: 'more', 'data-key': 'more agents' },
          h('summary', {}, `More agents (${other.length}${untried ? ', beta' : ''})`),
          h('div', { class: 'tiles-of' }, other.map(tile)),
        )
      : '',
    button('Your own agent', custom, { class: 'own', 'aria-haspopup': 'menu' }),
  );
}
