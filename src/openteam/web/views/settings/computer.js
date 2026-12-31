// Settings > General > This computer and Your data: is something wrong, is there a newer OpenTeam, where everything is kept and what
// leaves the computer. A server without these routes answers 404, and then the button is not offered.
import { h } from '../../parts/element.js';
import { busy, button, copyButton } from '../../parts/button.js';
import { state } from '../../parts/state.js';
import { count, SHOW_FOLDER } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { announce } from '../notices.js';
import { backupRows } from './backups.js';
import { act, line, redraw, wrongAt } from './page.js';

let health = null; // { checks, home }, or { missing }
let release = null; // { version, newer, how, known }, or { missing }

// One press asks once; the answer stays until the page is loaded again.
const asking = new Set(); // the page may be drawn again while the answer is on its way
const ask = async (el, key, path, take) => {
  if (asking.has(key)) return;
  asking.add(key);
  await busy(el, () =>
    act(key, async () => {
      try {
        take(await api(path, {}));
      } catch (error) {
        if (error.status !== 404) throw error;
        take({ missing: true });
      }
    }),
  );
  asking.delete(key);
  redraw();
};

const fault = (c) =>
  h(
    'li',
    {},
    state(c.state === 'fix' ? 'failed' : 'next', h('span', {}, c.text)),
    c.next ? h('p', {}, told(c.next)) : '',
  );

// Words with a command in `ticks` show the command as code.
const told = (words) => words.split('`').map((part, i) => (i % 2 ? h('code', {}, part) : part));

function found() {
  if (!health || health.missing) return '';
  const fixes = health.checks.filter((c) => c.state === 'fix');
  const notes = health.checks.filter((c) => c.state === 'note');
  return h(
    'div',
    { class: 'health' },
    fixes.length
      ? [h('p', {}, `${count(fixes.length, 'thing')} to put right.`), h('ul', {}, fixes.map(fault))]
      : h('p', {}, state('done', 'All is well.')),
    notes.length
      ? h(
          'details',
          { class: 'more', 'data-key': 'health-notes' },
          h('summary', {}, `${count(notes.length, 'note')}, nothing you must do`),
          h('ul', {}, notes.map(fault)),
        )
      : '',
  );
}

function checkRow() {
  if (health?.missing)
    return line('Check everything', told('Open Terminal and type `openteam doctor`. It says what to put right.'));
  const el = button(
    'Check everything',
    async (e) => {
      await ask(e.currentTarget, 'health', '/api/health', (got) => (health = got));
      if (health?.checks) {
        const n = health.checks.filter((c) => c.state === 'fix').length;
        announce(n ? `${count(n, 'thing')} to put right` : 'All is well');
      }
    },
    { class: 'low', 'data-key': 'health', 'aria-busy': asking.has('health') && 'true' },
  );
  return [
    line('Is something wrong?', 'Looks at your agents, their sign-in and the connections, and says what to do.', el),
    wrongAt('health'),
    found(),
  ];
}

// `how` may be a sentence or the command itself.
function howTo(how) {
  if (/^(curl|uv|uvx|pipx?|brew|openteam|sh|git) /.test(how))
    return h('div', { class: 'copyline' }, h('code', {}, how), copyButton(how, 'Copy the command'));
  return h('p', {}, told(how));
}

function versionRow() {
  const newer = release?.newer;
  const about =
    !release || release.missing
      ? release
        ? ''
        : 'A newer one is looked for only when you press the button.'
      : newer
        ? `Version ${newer} is there.`
        : release.how;
  const look = button(
    'Look for a newer one',
    async (e) => {
      await ask(e.currentTarget, 'version', '/api/health/version', (got) => (release = got));
      if (release && !release.missing) announce(release.newer ? `Version ${release.newer} is there` : release.how);
    },
    { class: 'low', 'data-key': 'version', 'aria-busy': asking.has('version') && 'true' },
  );
  return [
    line(`OpenTeam ${app.me.version}`, about, release?.missing ? '' : look),
    wrongAt('version'),
    newer && release.how ? h('div', { class: 'health' }, howTo(release.how)) : '',
  ];
}

function whereRow() {
  const home = health?.home ?? app.me.home ?? '~/.openteam';
  return line(
    'Where everything is kept',
    ['Conversations, settings and logs are in the folder ', h('code', {}, home), '.'],
    app.me.opens
      ? button(SHOW_FOLDER, () => act('home', () => api('/api/open', { what: 'home' })), { class: 'low' })
      : copyButton(home, 'Copy the path'),
  );
}

export const computerRows = () => [checkRow(), versionRow()];
export const dataRows = () => [
  whereRow(),
  wrongAt('home'),
  backupRows(),
  line(
    'What leaves this computer',
    'OpenTeam has no server of its own and sends no usage data. What your agents read goes to their makers, under your own accounts. A chat app, GitHub or another service that you connect gets what you send through it.',
  ),
];
