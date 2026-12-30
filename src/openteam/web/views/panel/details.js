// The panel "Crew": who is in this conversation, with which program, and what they used.
import { h, icon } from '../../parts/element.js';
import { count, label, tokens } from '../../parts/words.js';
import { face } from '../../parts/face.js';
import { copyButton } from '../../parts/button.js';
import { panelId } from '../../app/address.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { projectRoom, rooms } from '../conversation/talk.js';
import { changesPanel } from './changes.js';
import { memberPanel } from './member.js';

function member(r, s) {
  const turns = r.turns.filter((t) => t.seat === s.name);
  const last = turns.at(-1);
  const sum = {};
  for (const t of turns) for (const [k, v] of Object.entries(t.usage)) if (typeof v === 'number') sum[k] = (sum[k] ?? 0) + v;
  return h('li', {}, h('button', { type: 'button', class: 'r seat', 'aria-label': `See the work of ${label(s.name)}`, onclick: () => memberPanel(r.room.id, s.name) }, face(s.name),
    h('span', { class: 'what' }, h('b', {}, label(s.name)),
      h('small', {}, [label(s.harness), last?.model ?? s.model, s.effort && `${s.effort} effort`, s.write ? 'may change files' : 'reads only', s.role].filter(Boolean).join(' · ')),
      tokens(sum) ? h('small', {}, `Tokens: ${tokens(sum)}`) : '',
      last?.error ? h('small', { class: 'error' }, last.error) : ''), icon('right')));
}

function draw(box) {
  const folder = projectRoom()?.room;
  const today = app.me?.usage_today;
  const several = rooms().length > 1;
  box.replaceChildren(...rooms().map((r) => h('section', {}, h('h3', {}, r.room.lead ? 'Leads' : several ? r.room.name : 'Members'), h('ul', { class: 'rows' }, r.seats.map((s) => member(r, s))))),
    folder?.cwd ? h('section', {}, h('h3', {}, 'Folder'), h('div', { class: 'command' }, h('code', {}, folder.cwd), copyButton(folder.cwd))) : '',
    today ? h('section', {}, h('h3', {}, 'All conversations today'), h('p', { class: 'quiet small' }, `${count(today.runs, 'task')}${tokens(today) ? `. Tokens: ${tokens(today)}` : ''}`)) : '');
}

const open = () => {
  let sign = '';
  const update = (box) => { const now = JSON.stringify([rooms().map((r) => [r.room.name, r.seats, r.turns.map((t) => [t.state, t.usage, t.error])]), app.me?.usage_today]); if (now !== sign) { sign = now; draw(box); } };
  hooks.showPanel({ id: panelId('crew'), title: 'Crew', tab: 'crew', draw: update, update });
};
hooks.panels.crew = open;

const changes = () => { const { room } = projectRoom(); changesPanel(room.id); };
hooks.panelTabs.push({ id: 'crew', words: 'Crew', count: () => new Set(rooms().flatMap((r) => r.seats.map((s) => s.name))).size, open });
hooks.panelTabs.push({ id: 'changes', words: 'Changes', open: changes });
