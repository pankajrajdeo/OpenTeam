// Settings > Accounts and usage: which login the team works with, what is left of it, and what OpenTeam used.
import { h } from '../../parts/element.js';
import { compact, count, date, label, list } from '../../parts/words.js';
import { brand } from '../../parts/brand.js';
import { button, copyButton, iconButton } from '../../parts/button.js';
import { pick } from '../../parts/menu.js';
import { state } from '../../parts/state.js';
import { app } from '../../app/state.js';
import { act, notYet, only, part, redraw, titled, wrongAt } from './page.js';
import { amount, keepPart, logins, meters, onOrAt, pace, reached, readUsage, usage } from './limits.js';
import { addLogin, changed, post, removeLogin, signAgain } from './login.js';
import { byHand } from '../said.js';

export const enter = () => {
  readUsage();
  if (!app.me.device) {
    logins.load();
    pace.load();
  }
};

const checked = new Map(); // "claude paid": what came of trying it: { busy } or the answer
const keyOf = (agent, login) => `${agent.name} ${login.account ?? ''}`;
const full = (agent) => logins.data?.harnesses.find((a) => a.name === agent.name);

async function check(agent, login) {
  const key = keyOf(agent, login);
  checked.set(key, { busy: true });
  redraw();
  try {
    checked.set(key, await post('/api/logins/check', { harness: agent.name, account: login.account }));
  } catch (error) {
    checked.set(key, { words: error.message });
  }
  redraw();
}

function tried(agent, login) {
  const found = checked.get(keyOf(agent, login));
  if (!found) return '';
  if (found.busy) return h('p', { role: 'status' }, state('doing', 'Trying it with one very small task'));
  return h(
    'div',
    { role: 'status' },
    found.ok ? state('done', `It works, with ${found.model}`) : h('p', { class: 'error' }, found.words),
    found.said
      ? h(
          'details',
          { 'data-key': `said ${keyOf(agent, login)}` },
          h('summary', {}, 'What the service said'),
          h('p', { class: 'quiet small' }, found.said),
        )
      : '',
  );
}

function row(agent, login) {
  const here = full(agent);
  const own = here?.logins.find((l) => l.account === login.account);
  const who = own?.identity;
  const key = keyOf(agent, login);
  const paid = login.kind !== 'subscription';
  const about = [
    paid
      ? [login.kind_label, own?.region, own?.profile && `profile ${own.profile}`].filter(Boolean).join(', ')
      : who?.signed_in === false
        ? ''
        : [who?.org, who?.plan && `${label(who.plan)} plan`, who?.email].filter(Boolean).join(', ') ||
          (login.limits?.plan && `${label(login.limits.plan)} plan`),
    login.members.length && agent.logins.length > 1 ? `used by ${list(login.members.map(label))}` : '',
  ]
    .filter(Boolean)
    .join(' · ');
  const again = () => act(key, () => signAgain(agent, own));
  const canAgain = own && (paid ? own.refresh : own.own || !login.account); // the usual login too: its program does it, as in the Terminal
  const choices = own
    ? [
        !login.default &&
          here.several && {
            title: 'Use for the team',
            act: () =>
              act(key, () => post('/api/logins/default', { harness: agent.name, account: login.account }), changed),
          },
        paid && { title: 'Try it', about: 'One very small task, a fraction of a cent', act: () => check(agent, own) },
        canAgain && (here.several || who?.signed_in === false) && { title: 'Sign in again', act: again },
        login.account && !own.from_config && { title: 'Remove…', bad: true, act: () => removeLogin(here, own) },
      ].filter(Boolean)
    : [];
  const more = choices.length
    ? iconButton(
        'more',
        `More for ${login.name} of ${label(agent.name)}`,
        () => pick(more, `More for ${login.name}`, choices),
        { class: 'low', 'aria-haspopup': 'menu', 'aria-expanded': 'false', title: 'More' },
      )
    : '';
  const hit = reached(login, label(agent.name));
  return h(
    'li',
    { class: 'acc' },
    h(
      'div',
      { class: 'r bare' },
      h(
        'span',
        { class: 'what' },
        h(
          'b',
          {},
          login.name,
          login.default && agent.logins.length > 1 ? h('span', { class: 'badge' }, 'Your team uses it') : '',
        ),
        about ? h('small', {}, about) : '',
      ),
      h(
        'span',
        { class: 'acts' },
        who?.signed_in === false
          ? [
              state('yours', 'Not signed in'),
              canAgain ? button('Sign in', again, { class: 'low', 'aria-label': `Sign in to ${login.name}` }) : '',
            ]
          : '',
        more,
      ),
    ),
    hit ? h('p', {}, state('failed', hit)) : '',
    paid
      ? h(
          'p',
          { class: 'quiet small' },
          `Paid by use. Today: ${amount(login.spent.today)}. Last 30 days: ${amount(login.spent.month)}.${login.spent.month.cost_usd ? ' The bill of the service decides.' : ''}`,
        )
      : meters(login) || h('p', { class: 'quiet small' }, agent.ok ? 'What is left was not read yet.' : ''),
    login.limits?.note ? h('p', { class: 'quiet small' }, login.limits.note) : '',
    own?.from_config ? byHand() : '',
    tried(agent, login),
    wrongAt(key),
  );
}

const newAccount = (agent) => {
  const { organizations } = full(agent);
  const el = button(
    'New account',
    () =>
      organizations
        ? pick(el, `New account of ${label(agent.name)}`, [
            { title: 'Another account', act: () => addLogin(full(agent)) },
            { title: 'Another organization', about: 'Of the account you have', act: () => addLogin(full(agent), true) },
          ])
        : addLogin(full(agent)),
    {
      class: 'low',
      'aria-label': `New account of ${label(agent.name)}`,
      'aria-haspopup': organizations ? 'menu' : null,
    },
  );
  return el;
};

function agentPart(agent) {
  const here = full(agent);
  const read = agent.logins
    .map((l) => l.limits?.at)
    .filter(Boolean)
    .at(0);
  return part(
    [brand(agent.name), label(agent.name)],
    here?.several ? newAccount(agent) : null,
    agent.ok ? '' : h('p', { class: 'quiet' }, agent.reason ?? 'It is not ready on this computer.'),
    h(
      'ul',
      { class: 'rows' },
      agent.logins.map((l) => row(agent, l)),
    ),
    here?.found.length
      ? h(
          'details',
          { 'data-key': `found ${agent.name}`, class: 'more' },
          h('summary', {}, `${count(here.found.length, 'other account')} found on this computer`),
          h(
            'ul',
            { class: 'rows' },
            here.found.map((f) =>
              h(
                'li',
                {},
                h(
                  'div',
                  { class: 'r bare' },
                  h('span', { class: 'what' }, h('b', {}, f.name), h('small', { class: 'mono' }, f.folder)),
                  button(
                    'Use it here',
                    () =>
                      act(
                        `${agent.name} found`,
                        () => post('/api/logins/use', { harness: agent.name, folder: f.folder }),
                        changed,
                      ),
                    { class: 'low', 'aria-label': `Use the account ${f.name}` },
                  ),
                ),
              ),
            ),
          ),
          wrongAt(`${agent.name} found`),
        )
      : '',
    here && !here.several && here.by_hand.length
      ? h(
          'details',
          { 'data-key': `hand ${agent.name}`, class: 'more' },
          h('summary', {}, 'Use another account'),
          h(
            'p',
            { class: 'quiet' },
            `${label(agent.name)} holds one Google account at a time. To change it, run these in a terminal, one after the other, while nothing is running. They stop what runs in ${label(agent.name)}.`,
          ),
          here.by_hand.map((c) => h('div', { class: 'copyline' }, h('code', { class: 'copied' }, c), copyButton(c))),
        )
      : '',
    read ? h('p', { class: 'quiet small' }, `Read ${onOrAt(read)}`) : '',
  );
}

/* ---------- where saved keys are kept ---------- */

const WHERE = {
  keychain: ['In the Keychain of this Mac', 'the Keychain'],
  'secret-service': ['In the keyring of this computer', 'the keyring'],
};

function keysPart() {
  const found = logins.data?.keys;
  if (!found) return '';
  const [words, name] = WHERE[found.how] ?? [];
  return part(
    'Saved keys',
    null,
    name
      ? [
          h('p', {}, state('done', words)),
          h(
            'p',
            { class: 'quiet' },
            `Keys and chat tokens that you give OpenTeam are kept in ${name}. The files in the OpenTeam folder hold only a pointer to each. A program that runs as you can still ask ${name} for them.`,
          ),
        ]
      : [h('p', {}, state('next', 'In a file')), h('p', { class: 'quiet' }, found.gap)],
  );
}

/* ---------- what was used ---------- */

function used() {
  const { days, members } = usage.data.history;
  const all = days.reduce((n, d) => n + d.input + d.output, 0);
  if (!all && !members.length)
    return part(
      'Used by OpenTeam',
      null,
      h(
        'p',
        { class: 'quiet' },
        'Nothing was used in the last two weeks. After the first task you see here how much each member read and wrote. ',
        h('a', { href: '#new' }, 'Start a conversation'),
      ),
    );
  const most = Math.max(1, ...days.map((d) => d.input + d.output));
  const day = (d) => date.format(new Date(`${d.day}T12:00:00`));
  const said = (d) => `${day(d)}: ${compact.format(d.input + d.output)} tokens, ${count(d.runs, 'task')}`;
  const readout = h('p', { class: 'quiet small', 'aria-hidden': 'true' }, said(days.at(-1)));
  return part(
    'Used by OpenTeam',
    null,
    h(
      'p',
      { class: 'quiet' },
      `Tokens of each day in the last ${days.length} days: how much the members read and wrote.`,
    ),
    h(
      'figure',
      { class: 'chart' },
      h(
        'ol',
        {},
        days.map((d) => {
          const bar = h('i');
          bar.style.height = `${d.input + d.output ? Math.max(3, ((d.input + d.output) / most) * 100) : 0}%`;
          const show = () => {
            readout.textContent = said(d);
          };
          return h('li', { onpointerenter: show, onclick: show }, bar, h('span', { class: 'sr' }, said(d)));
        }),
      ),
      h(
        'div',
        { class: 'axis quiet small', 'aria-hidden': 'true' },
        h('span', {}, day(days[0])),
        readout,
        h('span', {}, day(days.at(-1))),
      ),
    ),
    members.length
      ? h(
          'div',
          { class: 'table', tabindex: '0', role: 'region', 'aria-label': 'Used by each member' },
          h(
            'table',
            {},
            h(
              'thead',
              {},
              h(
                'tr',
                {},
                ['Member', 'Works with', 'Steps', 'Read', 'Written'].map((t, i) =>
                  h('th', { scope: 'col', class: i > 1 ? 'num' : null }, t),
                ),
              ),
            ),
            h(
              'tbody',
              {},
              members.map((m) =>
                h(
                  'tr',
                  {},
                  h('td', {}, label(m.name)),
                  h('td', {}, label(m.harness)),
                  [m.turns, compact.format(m.input), compact.format(m.output)].map((n) => h('td', { class: 'num' }, n)),
                ),
              ),
            ),
          ),
        )
      : '',
  );
}

export function draw() {
  const agents = usage.data?.harnesses ?? [];
  return [
    titled('Accounts and usage'),
    h(
      'p',
      { class: 'quiet' },
      'What each program is signed in with. A member can have an account of its own; it is chosen where the member is changed.',
    ),
    app.me.device ? only('Accounts are changed') : logins.error ? notYet(logins) : '',
    notYet(usage, 'Reading the accounts') ?? [
      app.me.device ? '' : keepPart(),
      agents.map(agentPart),
      app.me.device ? '' : keysPart(),
      used(),
    ],
  ];
}
