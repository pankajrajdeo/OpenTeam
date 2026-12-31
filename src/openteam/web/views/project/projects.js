// Projects: the folders the team works in.
import { h } from '../../parts/element.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { caution } from '../../parts/notice.js';
import { form } from '../../parts/field.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { addProject } from './add.js';

export { addProject };

const known = new Map(); // branches of a project

export async function branches(project, fresh = false) {
  if (fresh || !known.has(project))
    known.set(
      project,
      await api(`/api/projects/${encodeURIComponent(project)}/branches`).catch(() => ({
        git: false,
        branches: [],
        current: null,
        changed: 0,
      })),
    );
  return known.get(project);
}
export const branchesNow = (project) => known.get(project);

// Changes without a question each time, for some hours. Only on the computer itself.
export function allowChanges(project, done = () => {}) {
  const hours = h(
    'select',
    { name: 'hours' },
    [1, 4, 8, 24].map((n) => h('option', { value: n }, n === 1 ? '1 hour' : `${n} hours`)),
  );
  hours.value = '8';
  dialog(
    `Work without asking in ${project}?`,
    form(
      async (data) => {
        await api(`/api/projects/${encodeURIComponent(project)}/allow`, { hours: +data.get('hours') });
        close();
        await hooks.reload();
        done();
      },
      caution(
        'Codex may then change files and run commands in this folder without asking you, because a sandbox keeps it there. Claude changes files of the project without asking, and asks you before each command that does more than look. Agents that can do neither only read.',
      ),
      h(
        'p',
        {},
        'It counts for conversations on this page in which you choose “Work without asking”, and ends by itself.',
      ),
      h('label', { class: 'f' }, 'For how long', hours),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Work without asking')),
    ),
  );
}

export const endChanges = async (project) => {
  await api(`/api/projects/${encodeURIComponent(project)}/allow`, { hours: 0 });
  await hooks.reload();
};

export function removeProject(p, done = () => {}) {
  dialog(
    `Remove ${p.name} from the list?`,
    form(
      async () => {
        await api(`/api/projects/${encodeURIComponent(p.name)}/delete`, {});
        close();
        await hooks.reload();
        done();
      },
      h('p', {}, 'The folder and its files stay as they are. Only OpenTeam forgets it.'),
      h(
        'div',
        { class: 'acts' },
        cancel(),
        h('button', { type: 'submit', class: 'b main bad' }, 'Remove from the list'),
      ),
    ),
  );
}
