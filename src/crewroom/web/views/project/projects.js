// Projects: the folders the crew works in.
import { h } from '../../parts/element.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { addSection } from '../settings/settings.js';
import { editChecks } from '../panel/checks.js';

const known = new Map();     // branches of a project

export async function branches(project, fresh = false) {
  if (fresh || !known.has(project)) known.set(project, await api(`/api/projects/${encodeURIComponent(project)}/branches`).catch(() => ({ git: false, branches: [], current: null, changed: 0 })));
  return known.get(project);
}
export const branchesNow = (project) => known.get(project);

export function addProject(done = () => {}) {
  const folder = h('input', { name: 'folder', required: true, autocomplete: 'off', spellcheck: 'false', placeholder: '/Users/you/code/shop' });
  const name = h('input', { name: 'name', required: true, maxlength: 48, autocomplete: 'off', spellcheck: 'false' });
  let own = false;
  name.addEventListener('input', () => { own = true; });
  const guess = () => { if (!own) name.value = folder.value.replace(/\/+$/, '').split('/').pop().replace(/[^\w.-]+/g, '-').replace(/^[^A-Za-z0-9]+/, '').slice(0, 48); };
  folder.addEventListener('input', guess);
  const choose = h('button', { type: 'button', class: 'b', onclick: async () => {
    choose.disabled = true;
    try { const found = await api('/api/choose-folder', {}); if (found.folder) { folder.value = found.folder; guess(); } } catch { folder.focus(); }
    choose.disabled = false;
  } }, 'Choose…');
  dialog('Add a project', form(async (data) => {
    const made = await api('/api/projects', { name: data.get('name').trim(), folder: data.get('folder').trim() });
    close();
    await hooks.reload();
    done(made.name);
  }, h('p', {}, 'A project is a folder on this computer. The crew works only in the project of the conversation.'),
  h('div', { class: 'pair' }, h('label', { class: 'f' }, 'Folder', folder), choose), h('label', { class: 'f' }, 'Name', name),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Add project'))));
}

const until = (t) => new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(t * 1000);

// Changes without a question each time, for some hours. Only on the computer itself.
export function allowChanges(project, done = () => {}) {
  const hours = h('select', { name: 'hours' }, [1, 4, 8, 24].map((n) => h('option', { value: n }, n === 1 ? '1 hour' : `${n} hours`)));
  hours.value = '8';
  dialog(`Allow changes in ${project} without asking?`, form(async (data) => {
    await api(`/api/projects/${encodeURIComponent(project)}/allow`, { hours: +data.get('hours') });
    close();
    await hooks.reload();
    done();
  }, h('p', {}, 'Codex may then change files and run commands in this folder without asking you, because a sandbox keeps it there. Claude changes files of the project without asking, and asks you before each command. Agents that can do neither only read.'),
  h('p', {}, 'It counts for conversations on this page in which you choose “Changes allowed”, and ends by itself.'),
  h('label', { class: 'f' }, 'For how long', hours),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Allow changes'))));
}

export const endChanges = async (project) => { await api(`/api/projects/${encodeURIComponent(project)}/allow`, { hours: 0 }); await hooks.reload(); };

function removeProject(p) {
  dialog(`Remove ${p.name} from the list?`, form(async () => {
    await api(`/api/projects/${encodeURIComponent(p.name)}/delete`, {});
    close();
    await hooks.reload();
  }, h('p', {}, 'The folder and its files stay as they are. Only Crewroom forgets it.'),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main bad' }, 'Remove from the list'))));
}

const proposed = (name) => { const n = (app.me.check_proposals ?? []).filter((p) => p === name).length; return n ? h('p', { class: 'needs-you' }, n === 1 ? 'A member proposed a check.' : `Members proposed ${n} checks.`) : ''; };

addSection({ id: 'projects', title: 'Projects', order: 12, live: true, draw(box) {
  const here = !app.me.device;
  box.append(...[
    h('h2', {}, 'Projects'),
    h('p', {}, 'The folders the crew may work in. In each conversation you choose one, and every member works only there.'),
    app.me.projects.map((p) => h('div', { class: 'member plain' },
      h('div', {}, h('strong', {}, p.name), h('p', { class: 'path' }, p.folder ?? ''), p.blocked ? h('p', { class: 'error' }, 'macOS does not let Crewroom read this folder. Run crewroom doctor on this computer.') : '',
        p.checks?.length ? h('p', {}, `Checks: ${p.checks.join(', ')}`) : '', proposed(p.name),
        p.write && p.until ? h('p', {}, `Changes without asking are allowed until ${until(p.until)}.`) : ''),
      here ? h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b plain', 'aria-label': `Setup and checks of ${p.name}`, onclick: () => editChecks(p.name) }, 'Checks…'),
        p.write && p.until ? h('button', { type: 'button', class: 'b plain', 'aria-label': `End changes in ${p.name}`, onclick: () => endChanges(p.name) }, 'End that now') : h('button', { type: 'button', class: 'b plain', 'aria-label': `Allow changes in ${p.name}`, onclick: () => allowChanges(p.name) }, 'Allow changes…'),
        p.own ? h('button', { type: 'button', class: 'b plain', 'aria-label': `Remove ${p.name}`, onclick: () => removeProject(p) }, 'Remove') : '') : '')),
    here ? h('button', { type: 'button', class: 'b add', onclick: () => addProject() }, 'Add a project') : h('p', { class: 'quiet small' }, 'Projects are added on the computer that Crewroom runs on.'),
  ].flat());
} });
