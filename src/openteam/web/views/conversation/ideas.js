// Under the box of the first conversations: what one can ask. A press writes it into the box; nothing is sent. It goes away by itself.
import { $, h, icon } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { app, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { addProject } from '../project/projects.js';
import { talks } from '../talks.js';
import { setting, write } from './compose.js';
import { firstSign, firstTeam, isFirst } from './first.js';
import { started, startedCard } from './started.js';
import { logins } from '../settings/limits.js';

const FEW = 3;               // with this many conversations a person knows what to write
const IN_PROJECT = ['Explain how this project is built and where to start reading', 'Find the part most likely to break, and say why', 'Look for a small bug and repair it in a separate copy'];
const WITHOUT = ['Compare two ways to store settings for a small app', 'Write a checklist for a first release'];

let sign = '';
export function drawIdeas() {
  const box = $('ideas');
  const project = setting().project?.name ?? '';
  const steps = started();
  const card = isFirst() && !steps?.[0] ? null : steps;       // until a program is signed in, the list of programs says what to do
  if (steps && !app.me.device && !logins.data && !logins.error) logins.load().then(drawIdeas);       // whether an agent is signed in
  const now = JSON.stringify([card, !!steps, !!app.id, app.view, !!app.me && !!app.rooms && ready().length > 0 && talks().length < FEW, project, !!app.me?.device, isFirst() && firstSign()]);
  box.classList.toggle('spent', !!$('text').value.trim());      // it keeps its room, so that the box does not jump
  if (now === sign) return;
  sign = now;
  box.hidden = !!app.id || !app.me || !app.rooms || (!ready().length && !isFirst()) || talks().length >= FEW;
  if (box.hidden) { box.replaceChildren(); return; }
  box.replaceChildren(
    ...(card ? [startedCard(drawIdeas)] : []),
    ...(isFirst() ? [firstTeam()] : []),
    ...(!ready().length || project || app.me.device || steps ? [] : [button([icon('folder', 's'), 'Add a project'], () => addProject((name) => { hooks.choose(name); hooks.redraw(); }))]),
    !ready().length || (steps && isFirst()) ? '' : h('ul', {}, (project ? IN_PROJECT : WITHOUT).map((words) => h('li', {}, h('button', { type: 'button', onclick: () => { write(words); drawIdeas(); } }, words)))));
}

$('text').addEventListener('input', drawIdeas);
