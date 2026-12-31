// Team > Agents: the programs that members work with. Three are built in, more are added here: known ones, a command, an address.
import { h } from '../../../parts/element.js';
import { button, plainButton, submitForGood } from '../../../parts/button.js';
import { toggle } from '../../../parts/choice.js';
import { form } from '../../../parts/field.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { face } from '../../../parts/face.js';
import { pick } from '../../../parts/menu.js';
import { row, rows } from '../../../parts/row.js';
import { beta, betaNote } from '../../../parts/beta.js';
import { state } from '../../../parts/state.js';
import { count, label, list } from '../../../parts/words.js';
import { app, named } from '../../../app/state.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { logins } from '../limits.js';
import { act, address, backTo, notYet, only, part, titled, wrongAt } from '../page.js';
import { gallery } from './add.js';
import { TRIED, agents, changed, health, look, looks, markOf, mine, show, spoken } from './data.js';
import { ask, missing } from './install.js';
import { edit, keys } from './own.js';

export const live = true;
export const title = (at) => (at.of ? label(at.of) : 'Agents');
export const enter = (at) => {
  if (app.me.device) return undefined;
  agents.load();
  logins.load();
  if (at.do !== 'own') return undefined;
  queueMicrotask(() => document.querySelector('.services .own')?.click());
  return address('programs');
};

const custom = (e) =>
  pick(e.currentTarget, 'Your own agent', [
    {
      title: 'At an address',
      about: 'LangSmith, LangGraph or any agent that speaks A2A',
      icon: 'web',
      act: () => edit('url'),
    },
    {
      title: 'On this computer',
      about: 'A command that speaks the Agent Client Protocol',
      icon: 'panel',
      act: () => edit('command'),
    },
  ]);

const users = (id) =>
  named()
    .filter((m) => m.harness === id)
    .map((m) => label(m.name));
const work = (id) => {
  const who = users(id);
  return who.length ? list(who) : 'No member yet';
};

function use(name, s) {
  const turn = () =>
    act(
      name,
      () =>
        api('/api/crew', {
          off: Object.entries(app.me.harnesses)
            .filter(([n, o]) => (n === name ? !o.off : o.off))
            .map(([n]) => n),
        }),
      hooks.reload,
    );
  return s?.ok || s?.off ? toggle(`Use ${label(name)}`, !s.off, turn) : '';
}

function builtIn([name, s]) {
  const gone = missing().find((p) => p.name === name);
  if (gone && !s.off)
    return row({
      front: face(name),
      title: label(name),
      about: [h('span', {}, 'Not on this computer'), h('span', {}, work(name))],
      end: button('Install', () => ask(gone), { class: 'low', 'aria-label': `Install ${gone.label}` }),
    });
  const about = s.off
    ? state('stopped', 'Switched off')
    : s.looking
      ? state('doing', 'Looking for it…')
      : s.ok
        ? `Version ${s.version ?? 'unknown'}`
        : state('failed', s.reason ?? 'Not found on this computer');
  return row({
    front: face(name),
    title: label(name),
    about: [h('span', {}, about), h('span', {}, work(name)), wrongAt(name)],
    end: use(name, s),
  });
}

const added = (a) =>
  row({
    front: markOf(a.id),
    title: [
      h('a', { class: 'open', href: address('programs', { of: a.id }) }, a.label),
      TRIED.has(a.id) ? '' : [' ', beta()],
    ],
    about: [h('span', {}, health(a)), h('span', {}, work(a.id)), wrongAt(a.id)],
    end: use(a.id, app.me.harnesses[a.id]),
  });

function remove(a) {
  dialog(
    `Remove ${a.label}?`,
    form(
      async () => {
        await api(`/api/agents/${a.id}/delete`, {});
        close();
        looks.delete(a.id);
        show();
        await changed();
      },
      h(
        'p',
        {},
        a.kind === 'url'
          ? 'Its address and its key are deleted here. The agent itself stays as it is.'
          : 'Your team does not use it any more. The program stays on this computer.',
      ),
      h('div', { class: 'acts' }, cancel(), submitForGood('Remove')),
    ),
  );
}

const SAYS = [
  [
    'asks',
    'Asks you before it changes something',
    'Does not ask before a step, so it only reads where you want to be asked',
  ],
  ['resumes', 'Goes on with a conversation from before', 'Begins each time anew and is told what was said'],
  ['images', 'Sees pictures', null],
];

function detail(id) {
  const a = mine().find((x) => x.id === id);
  if (!a) return [backTo('programs', 'Agents'), titled(label(id)), h('p', {}, 'There is no such agent any more.')];
  const seen = looks.get(id);
  const again = button(seen ? 'Try again' : 'Try', () => look(id), { disabled: !!seen?.asking });
  const says =
    seen?.ok && !seen.asking ? SAYS.map(([key, yes, no]) => (seen.can?.[key] ? yes : no)).filter(Boolean) : [];
  return [
    backTo('programs', 'Agents'),
    titled([markOf(id), a.label, TRIED.has(id) ? '' : beta()]),
    a.about ? h('p', {}, a.about) : '',
    TRIED.has(id) ? '' : betaNote(a.label),
    seen?.sign_in ? h('div', { class: 'note' }, h('p', {}, spoken(seen.sign_in), ' Then try again.')) : '',
    h(
      'dl',
      { class: 'facts' },
      h('dt', {}, 'State'),
      h('dd', {}, h('span', { role: 'status' }, health(a))),
      h('dt', {}, a.kind === 'url' ? 'Address' : 'Starts with'),
      h('dd', { class: 'mono' }, a.url ?? a.command),
      a.version ? [h('dt', {}, 'Version'), h('dd', {}, a.version)] : '',
      a.header ? [h('dt', {}, 'Key'), h('dd', {}, `Saved, sent as ${a.header}`)] : '',
      a.env?.length ? [h('dt', {}, 'Keys'), h('dd', {}, a.env.join(', '))] : '',
      seen?.models?.length
        ? [
            h('dt', {}, 'Models'),
            h(
              'dd',
              {},
              seen.models.length > 6
                ? `${seen.models
                    .slice(0, 5)
                    .map((m) => m.name ?? m.id)
                    .join(', ')} and ${count(seen.models.length - 5, 'more', 'more')}`
                : seen.models.map((m) => m.name ?? m.id).join(', '),
            ),
          ]
        : '',
      says.length
        ? [
            h('dt', {}, 'What it can'),
            h(
              'dd',
              {},
              says.map((s) => h('p', {}, s)),
            ),
          ]
        : '',
      h('dt', {}, 'Memory'),
      h(
        'dd',
        {},
        'It may keep a memory of its own that OpenTeam does not see. So it is not started where other people read the answers.',
      ),
      h('dt', {}, 'Members'),
      h('dd', {}, work(id)),
    ),
    a.note ? h('p', { class: 'small quiet' }, `Not tried enough by us: ${a.note}.`) : '',
    h(
      'div',
      { class: 'acts under left' },
      app.me.harnesses[id]?.ok
        ? h('a', { class: 'b main', href: address('members', { do: 'new', with: id }) }, `New member with ${a.label}`)
        : '',
      again,
      a.kind ? plainButton('Change', () => edit(a.kind, a)) : plainButton('Keys', () => keys(a)),
      plainButton('Remove', () => remove(a), { class: 'bad' }),
    ),
  ];
}

export function draw(at) {
  if (app.me.device) return [titled('Agents'), only('Agents are added and changed')];
  if (at.of) return notYet(agents, 'Loading the agent') ? [notYet(agents, 'Loading the agent')] : detail(at.of);
  const own = Object.entries(app.me.harnesses).filter(([, s]) => !s.kind || s.kind === 'cli');
  return [
    part(
      'Agents',
      '',
      h(
        'p',
        { class: 'quiet' },
        'The programs your members work with, each with your own account there. One is enough.',
      ),
      rows(own.map(builtIn), mine().map(added)),
    ),
    notYet(agents, 'Loading more agents') ?? gallery(custom),
  ];
}
