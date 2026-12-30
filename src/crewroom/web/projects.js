// Projects: the folders the crew works in, and what it remembers about them.
import { h } from './text.js';
import { api, app, cancel, close, dialog, form, hooks, label } from './ui.js';
import { addSection, redraw } from './settings.js';
import { editChecks } from './checks.js';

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
  const choose = h('button', { type: 'button', onclick: async () => {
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
  h('div', { class: 'pair' }, h('label', { class: 'field' }, 'Folder', folder), choose), h('label', { class: 'field' }, 'Name', name),
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Add project'))));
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
  h('label', { class: 'field' }, 'For how long', hours),
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Allow changes'))));
}

export const endChanges = async (project) => { await api(`/api/projects/${encodeURIComponent(project)}/allow`, { hours: 0 }); await hooks.reload(); };

function removeProject(p) {
  dialog(`Remove ${p.name} from the list?`, form(async () => {
    await api(`/api/projects/${encodeURIComponent(p.name)}/delete`, {});
    close();
    await hooks.reload();
  }, h('p', {}, 'The folder and its files stay as they are. Only Crewroom forgets it.'),
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'danger' }, 'Remove from the list'))));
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
      here ? h('div', { class: 'acts' }, h('button', { type: 'button', class: 'quiet', 'aria-label': `Setup and checks of ${p.name}`, onclick: () => editChecks(p.name) }, 'Checks…'),
        p.write && p.until ? h('button', { type: 'button', class: 'quiet', 'aria-label': `End changes in ${p.name}`, onclick: () => endChanges(p.name) }, 'End that now') : h('button', { type: 'button', class: 'quiet', 'aria-label': `Allow changes in ${p.name}`, onclick: () => allowChanges(p.name) }, 'Allow changes…'),
        p.own ? h('button', { type: 'button', class: 'quiet', 'aria-label': `Remove ${p.name}`, onclick: () => removeProject(p) }, 'Remove') : '') : '')),
    here ? h('button', { type: 'button', class: 'add', onclick: () => addProject() }, 'Add a project') : h('p', { class: 'note' }, 'Projects are added on the computer that Crewroom runs on.'),
  ].flat());
} });

/* ---------- memory ---------- */

let about = '';

addSection({ id: 'memory', title: 'Memory', order: 14, live: false, draw(box) {
  const pick = h('select', { onchange: (e) => { about = e.target.value; load(); } }, h('option', { value: '' }, 'Everywhere'), app.me.projects.map((p) => h('option', { value: p.name }, p.name)));
  pick.value = app.me.projects.some((p) => p.name === about) ? about : '';
  about = pick.value;
  const text = h('textarea', { class: 'memo', rows: 10, 'aria-label': 'What the crew remembers', placeholder: '- Prices are kept in cents.\n- Tests run with make test.' });
  const said = h('p', { class: 'note', role: 'status' });
  const waiting = h('div', {});
  const save = h('button', { type: 'button', class: 'primary', onclick: async () => {
    save.disabled = true;
    try { await api('/api/memory', { project: about || null, text: text.value }); said.className = 'note'; said.textContent = 'Saved.'; } catch (error) { said.className = 'error'; said.textContent = error.message; }
    save.disabled = false;
  } }, 'Save');
  const load = async () => {
    const want = about;
    let found;
    try { found = await api(`/api/memory${want ? `?project=${encodeURIComponent(want)}` : ''}`); } catch (error) { said.className = 'error'; said.textContent = error.message; return; }
    if (want !== about) return;
    text.value = found.text;
    text.maxLength = found.most;
    said.textContent = '';
    waiting.replaceChildren(...(found.proposals.length ? [h('h3', {}, 'Proposed by the crew'), ...found.proposals.map((p) => {
      const line = h('input', { value: p.text, maxlength: 400, 'aria-label': 'What to remember' });
      const settle = (keep) => async (e) => {
        e.currentTarget.disabled = true;
        try { await api(`/api/memory/${p.id}`, { keep, text: line.value }); } catch (error) { said.className = 'error'; said.textContent = error.message; }
        await hooks.reload();
        hooks.refresh();
        redraw();
      };
      return h('div', { class: 'proposal' }, line, h('p', { class: 'note' }, `${label(p.by)}, for ${p.project ?? 'everywhere'} · `, h('a', { href: `#room=${encodeURIComponent(p.room)}` }, 'See the conversation')),
        h('div', { class: 'row' }, h('button', { type: 'button', onclick: settle(true) }, 'Remember'), h('button', { type: 'button', class: 'quiet', onclick: settle(false) }, 'Forget it')));
    })] : []));
  };
  box.append(h('h2', {}, 'Memory'), h('p', {}, 'What every member is told at the start of its work. Members can propose something to remember; only you can add it.'),
    waiting, h('label', { class: 'field pick' }, 'About', pick), text, h('div', { class: 'row' }, save, said));
  load();
} });
