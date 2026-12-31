// Settings > Groups: members who work together again and again. The form of one is in group.js.
import { h } from '../../parts/element.js';
import { ago, label, list } from '../../parts/words.js';
import { iconButton, mainButton, plainButton, submitForGood } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { form } from '../../parts/field.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { pick } from '../../parts/menu.js';
import { empty } from '../../parts/notice.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { STATES, WORDS } from '../conversation/talk.js';
import { choice, write } from '../conversation/compose.js';
import { backTo, go, only, source, titled } from './page.js';
import { WAYS, drop, teamForm } from './group.js';

const past = source('/api/groups'); // the teams once more, each with its last tasks
export const live = true;
export const enter = () => {
  past.load();
};
export const title = (at) => (at.do === 'new' ? 'New group' : at.of ? label(at.of) : 'Groups');

function remove(team) {
  dialog(
    `Delete ${label(team.name)}?`,
    form(
      async () => {
        await api(`/api/groups/${encodeURIComponent(team.name)}/delete`, {});
        drop(team.name);
        close();
        await hooks.reload();
      },
      h('p', {}, 'How they work together is lost. Its members and its conversations stay.'),
      h('div', { class: 'acts' }, cancel(), submitForGood('Delete group')),
    ),
  );
}

// The task is put into the message box again, so the person sees project and access before it starts.
function again(team, run) {
  Object.assign(choice, { project: run.project ?? '', access: run.access ?? choice.access, copy: false, branch: null });
  const text = new RegExp(`@${team.name}(?![\\w-])`, 'i').test(run.ask) ? run.ask : `@${team.name} ${run.ask}`;
  addEventListener('hashchange', () => write(text), { once: true });
  location.hash = 'new';
}

const outcome = (run) =>
  run.state === 'needs_input'
    ? state('yours', WORDS.needs_input)
    : run.state === 'done'
      ? state('done', run.error ? 'Done, something is left open' : 'Done')
      : state(...(STATES[run.state] ?? ['next', WORDS[run.state] ?? run.state]));

function last(team) {
  const runs = past.data?.find((t) => t.name === team.name)?.runs ?? [];
  if (!runs.length) return '';
  return h(
    'details',
    { class: 'more', 'data-key': `past ${team.name}` },
    h('summary', {}, runs.length === 1 ? 'Its last task' : `Its last ${runs.length} tasks`),
    rows(
      runs.map((run) =>
        row({
          title: h('a', { href: `#room=${encodeURIComponent(run.room)}` }, run.ask.split('\n')[0]),
          about: [outcome(run), ` ${[run.project, ago(run.ended ?? run.started)].filter(Boolean).join(', ')}`],
          end: plainButton('Run again', () => again(team, run), {
            class: 'low',
            'aria-label': `Run again: ${run.ask.slice(0, 80)}`,
          }),
        }),
      ),
    ),
  );
}

function line(team) {
  const more = iconButton(
    'more',
    `More for ${label(team.name)}`,
    () =>
      pick(more, `More for ${label(team.name)}`, [
        { title: 'Duplicate', act: () => go('groups', { do: 'copy', of: team.name }) },
        { title: 'Delete…', bad: true, act: () => remove(team) },
      ]),
    { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  const el = row({
    front: face(team.name),
    title: label(team.name),
    about: [
      team.about ? h('span', { dir: 'auto' }, team.about) : '',
      h('span', {}, `${list(team.members.map((m) => label(m.name)))}. ${WAYS[team.way][0]}.`),
      team.organization ? h('span', { dir: 'auto' }, `Works only in projects of ${team.organization}.`) : '',
      team.problem ? h('span', { class: 'error' }, team.problem) : '',
    ],
    end: app.me.device
      ? ''
      : h(
          'span',
          { class: 'acts' },
          plainButton('Change', () => go('groups', { of: team.name }), {
            class: 'low',
            'aria-label': `Change ${label(team.name)}`,
          }),
          more,
        ),
  });
  el.append(last(team));
  return el;
}

export function draw(at) {
  const { teams = [], device } = app.me;
  if (!device && (at.of || at.do === 'new')) {
    const team = teams.find((t) => t.name === at.of);
    if (at.of && !team)
      return [
        backTo('groups', 'Groups'),
        titled(label(at.of)),
        h('p', {}, 'There is no group with this name any more.'),
      ];
    return [
      teamForm(
        at.do === 'copy' ? { ...team, name: `${team.name.slice(0, 19)}-copy`, copied: team.name } : (team ?? {}),
      ),
    ];
  }
  const add = () => mainButton('New group', () => go('groups', { do: 'new' }));
  return [
    titled('Groups', device || !teams.length ? '' : add()),
    device ? only('Groups are changed') : '',
    teams.length
      ? [
          h(
            'p',
            { class: 'quiet' },
            'Write @ and the name of a group to give it a task. The lead can call on groups too.',
          ),
          rows(teams.map(line)),
        ]
      : empty(
          'No group yet',
          'A group is a few members who work together the same way each time: one builds and the others review, or all answer alone and compare.',
          device ? '' : add(),
        ),
  ];
}
