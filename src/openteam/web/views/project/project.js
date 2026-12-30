// One project: who is at work, what waits, what was finished, what is remembered. #project=NAME
import { $, h, icon } from '../../parts/element.js';
import { ago, label, list, ticking } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { markdown } from '../../parts/text.js';
import { WORDS } from '../conversation/talk.js';
import { openMemory } from '../settings/memory.js';

let shown = null;
let busy = false;

const link = (r, ...more) => h('li', {}, h('a', { href: `#room=${encodeURIComponent(r.room)}` }, h('strong', { dir: 'auto' }, r.name), ...more));
const members = (r) => list(r.members.map(label));

function draw(now) {
  const { project } = app;
  const known = app.me?.projects.find((p) => p.name === project);
  const box = $('project-body');
  if (!known) return box.replaceChildren(h('p', {}, `There is no project ${project}. `, h('a', { href: '#settings=projects' }, 'See the projects')));
  const waits = now.at_work.filter((r) => r.questions || r.approvals);
  const work = now.at_work.filter((r) => !r.questions && !r.approvals);
  const part = (title, ...rest) => h('section', {}, h('h2', {}, title), ...rest);
  box.replaceChildren(...[
    h('div', { class: 'acts project-top' }, h('button', { type: 'button', class: 'b main', onclick: () => { hooks.choose(project); location.hash = 'new'; } }, 'New conversation here'),
      known.folder ? h('p', { class: 'quiet small path' }, icon('folder', 's'), known.folder) : ''),
    waits.length ? part('Waits for you', h('ul', { class: 'project-list' }, waits.map((r) => link(r, h('span', { class: 'st-needs_input' }, r.questions ? `${label(r.questions[0].by)} asks: ${r.questions[0].question}` : r.approvals > 1 ? `${r.approvals} things to allow` : 'Asks for your yes'))))) : '',
    part('At work', work.length ? h('ul', { class: 'project-list' }, work.map((r) => link(r, h('span', {}, `${members(r)} · `, ticking(r.since))))) : h('p', { class: 'quiet small' }, 'Nobody is working here now.')),
    ...hooks.projectParts.map((draws) => draws(project, now)).filter(Boolean),
    part('Finished lately', now.finished_lately.length ? h('ul', { class: 'project-list' }, now.finished_lately.map((r) => link(r, h('span', {}, `${members(r)} · ${ago(r.at)}${r.state === 'done' ? '' : ` · ${WORDS[r.state] ?? r.state}`}`), r.result ? h('span', { class: 'came' }, r.result) : ''))) : h('p', { class: 'quiet small' }, 'Nothing yet.')),
    part('Remembered', now.remembered ? h('div', { class: 'prose' }, markdown(now.remembered.split('\n').slice(0, 8).join('\n'))) : h('p', { class: 'quiet small' }, 'Nothing yet. Write “remember: …” in a conversation of this project.'),
      h('button', { type: 'button', class: 'b', onclick: () => openMemory(project) }, now.proposals ? `Open the memory (${now.proposals} waiting)` : 'Open the memory')),
  ].filter(Boolean));
}

export async function drawProject() {
  const view = $('project');
  view.hidden = app.view !== 'project';
  if (view.hidden) { shown = null; return; }
  if (busy || !app.me) return;
  const want = app.project;
  if (shown !== want) $('project-body').replaceChildren(h('p', { class: 'quiet small' }, 'Loading…'));
  busy = true;
  try {
    const now = app.me.projects.some((p) => p.name === want) ? await api(`/api/overview?project=${encodeURIComponent(want)}`) : {};
    if (app.view === 'project' && app.project === want) { draw(now); shown = want; }
  } catch (error) { if (app.view === 'project') $('project-body').replaceChildren(h('p', { class: 'error' }, error.message)); }
  busy = false;
  if (app.view === 'project' && app.project !== want) drawProject();
}
