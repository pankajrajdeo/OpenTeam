// Settings > Projects: the folders the team works in. Adding one and allowing changes is in views/project/projects.js.
import { h } from '../../parts/element.js';
import { clock, count, list } from '../../parts/words.js';
import { iconButton, mainButton, plainButton } from '../../parts/button.js';
import { pick } from '../../parts/menu.js';
import { empty } from '../../parts/notice.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { app } from '../../app/state.js';
import { editChecks } from '../panel/checks.js';
import { blockedActs, blockedWords } from '../project/blocked.js';
import { addProject, allowChanges, endChanges, removeProject } from '../project/projects.js';
import { allowedHere } from './allowed.js';
import { act, address, only, titled, wrongAt } from './page.js';

export const live = true;
export function enter(at) {
  if (at.do !== 'new' || app.me.device) return undefined;
  addProject();
  return address('projects');
}

function project(p) {
  const waits = (app.me.check_proposals ?? []).filter((name) => name === p.name).length;
  const open = p.write && p.until;
  const more = iconButton(
    'more',
    `More for ${p.name}`,
    () =>
      pick(more, `More for ${p.name}`, [
        open
          ? { title: 'Ask before changes', act: () => act(`project ${p.name}`, () => endChanges(p.name)) }
          : { title: 'Work without asking…', about: 'For some hours', act: () => allowChanges(p.name) },
        {
          title: 'Always allowed…',
          about: 'Commands and tools it does without asking',
          act: () => allowedHere(p.name),
        },
        p.own && { title: 'Remove from the list…', bad: true, act: () => removeProject(p) },
      ]),
    { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  const el = row({
    title: p.name,
    about: [
      h('span', {}, p.folder ?? ''),
      p.blocked ? h('span', { class: 'error' }, blockedWords(p)) : '',
      h('span', {}, p.checks?.length ? `Tested with ${list(p.checks)}` : 'No automatic tests yet'),
      open ? h('span', {}, `Work without asking until ${clock.format(p.until * 1000)}`) : '',
      waits ? state('yours', `${count(waits, 'check')} proposed`) : '',
    ],
    end: app.me.device
      ? ''
      : h(
          'span',
          { class: 'acts' },
          p.checks?.length
            ? plainButton('Automatic tests', () => editChecks(p.name), {
                class: 'low',
                'aria-label': `Automatic tests of ${p.name}`,
              })
            : '',
          more,
        ),
  });
  if (p.blocked) el.append(h('div', { class: 'acts under' }, blockedActs(p)));
  el.append(wrongAt(`project ${p.name}`));
  return el;
}

export function draw() {
  const { projects, device } = app.me;
  const add = () => mainButton('Choose a folder…', () => addProject());
  return [
    titled('Projects', device || !projects.length ? '' : add()),
    device ? only('Projects are added') : '',
    projects.length
      ? [
          h(
            'p',
            { class: 'quiet' },
            'The folders your team may work in. In each conversation you choose one, and every member works only there.',
          ),
          rows(projects.map(project)),
        ]
      : empty(
          'No project yet',
          'A project is a folder on this computer. Without one your team answers, but reads no files.',
          device ? '' : add(),
        ),
  ];
}
