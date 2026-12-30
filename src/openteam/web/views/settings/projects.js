// Settings > Projects: the folders the crew works in. Adding one and allowing changes is in views/project/projects.js.
import { h } from '../../parts/element.js';
import { clock, count, list } from '../../parts/words.js';
import { iconButton, mainButton, plainButton, submitForGood } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { pick } from '../../parts/menu.js';
import { empty } from '../../parts/notice.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { editChecks } from '../panel/checks.js';
import { addProject, allowChanges, endChanges } from '../project/projects.js';
import { act, address, backTo, only, titled, wrongAt } from './page.js';

export const live = true;
export function enter(at) {
  if (at.do !== 'new' || app.me.device) return undefined;
  addProject();
  return address('projects');
}

const remove = (p) => dialog(`Remove ${p.name} from the list?`, form(async () => { await api(`/api/projects/${encodeURIComponent(p.name)}/delete`, {}); close(); await hooks.reload(); },
  h('p', {}, 'The folder and its files stay as they are. Only OpenTeam forgets it.'), h('div', { class: 'acts' }, cancel(), submitForGood('Remove from the list'))));

function project(p) {
  const waits = (app.me.check_proposals ?? []).filter((name) => name === p.name).length;
  const open = p.write && p.until;
  const more = iconButton('more', `More for ${p.name}`, () => pick(more, `More for ${p.name}`, [
    open ? { title: 'Ask before changes again', act: () => act(`project ${p.name}`, () => endChanges(p.name)) } : { title: 'Allow changes without asking…', about: 'For some hours', act: () => allowChanges(p.name) },
    p.own && { title: 'Remove from the list…', bad: true, act: () => remove(p) },
  ]), { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' });
  const el = row({ title: p.name, about: [h('span', {}, p.folder ?? ''), p.blocked ? h('span', { class: 'error' }, 'macOS does not let OpenTeam read this folder. Run openteam doctor in a terminal: it says what to allow.') : '',
    h('span', {}, p.checks?.length ? `Checked with ${list(p.checks)}` : 'No checks yet'), open ? h('span', {}, `Changes without asking are allowed until ${clock.format(p.until * 1000)}`) : '', waits ? state('yours', `${count(waits, 'check')} proposed`) : ''],
  end: app.me.device ? '' : h('span', { class: 'acts' }, plainButton('Checks', () => editChecks(p.name), { class: 'low', 'aria-label': `Setup and checks of ${p.name}` }), more) });
  el.append(wrongAt(`project ${p.name}`));
  return el;
}

export function draw() {
  const { projects, device } = app.me;
  const add = () => mainButton('Add project', () => addProject());
  return [
    backTo('crew', 'Crew'), titled('Projects', device || !projects.length ? '' : add()), device ? only('Projects are added') : '',
    projects.length ? [h('p', { class: 'quiet' }, 'The folders the crew may work in. In each conversation you choose one, and every member works only there.'), rows(projects.map(project))]
      : empty('No project yet', 'A project is a folder on this computer. Without one the crew answers, but reads no files.', device ? '' : add()),
  ];
}
