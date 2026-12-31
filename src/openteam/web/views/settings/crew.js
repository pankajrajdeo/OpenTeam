// Settings > Crew: who works here, what their accounts have left, and the way to what they share.
import { h, icon } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { brand } from '../../parts/brand.js';
import { face } from '../../parts/face.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { count, label, list } from '../../parts/words.js';
import { app, named } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { accountLines, allAccounts } from './accounts.js';
import { readUsage } from './limits.js';
import { editMember } from './member.js';
import { act, address, line, only, part, wrongAt } from './page.js';

export const live = true;

export function enter(at) {
  readUsage();
  if (app.me.device || (!at.of && !at.do)) return undefined;
  if (at.of === 'lead') { const el = document.getElementById('lead'); el?.scrollIntoView({ block: 'center' }); el?.focus(); } else {
    const member = named().find((m) => m.name === at.of);
    if (member || at.do === 'new') editMember(member ?? null);
  }
  return address('crew');
}

function member(m) {
  const with_ = app.me.harnesses[m.harness];
  return row({ front: face(m.name), title: label(m.name), about: [h('span', {}, brand(m.harness, 'in'), [label(m.harness), m.model, m.effort && `${m.effort} effort`].filter(Boolean).join(', ')), m.role ? h('span', { dir: 'auto' }, m.role) : '', with_?.ok ? '' : state('failed', with_?.off ? `${label(m.harness)} is switched off` : `${label(m.harness)} is not ready`)],
    end: app.me.device ? '' : button('Change', () => editMember(m), { class: 'plain low', 'aria-label': `Change ${label(m.name)}` }) });
}

function lead() {
  const { harnesses, lead: now } = app.me;
  const el = h('select', { id: 'lead', 'aria-label': 'Who leads', onchange: (e) => act('lead', () => api('/api/crew', { lead: e.target.value || null }), hooks.reload) }, h('option', { value: '' }, 'Chosen for me'),
    [...named().map((m) => m.name), ...Object.keys(harnesses).filter((n) => harnesses[n].ok || n === now)].map((n) => h('option', { value: n }, label(n))));
  el.value = now ?? '';
  return [line('Who leads', 'Reads your message first, answers it or calls the others, and tells you the result', el), wrongAt('lead')];
}

const names = (all, none) => (all.length > 4 ? `${all.slice(0, 3).join(', ')} and ${all.length - 3} more` : all.length ? list(all) : none);

function shared() {
  const { teams = [], projects, tools = [], proposals, proposed, check_proposals: checks = [], device } = app.me;
  const to = (page, title, about, waits) => row({ href: address(page), title, about: [h('span', {}, about), waits ? state('yours', waits) : ''], end: icon('right', 's') });
  return rows(
    to('teams', 'Teams', names(teams.map((t) => label(t.name)), 'Members who work together the same way each time')),
    to('projects', 'Projects', names(projects.map((p) => p.name), 'The folders the crew may work in'), checks?.length ? `${count(checks.length, 'check')} to decide` : ''),
    device ? '' : to('tools', 'Tools', names(tools.map((t) => t.name), 'Other services the members can use')),
    device ? '' : to('skills', 'Skills', 'Instructions for one kind of work', proposed?.skill ? `${count(proposed.skill, 'skill')} to add, or not` : ''),
    to('memory', 'Memory', 'What every member knows when it begins', proposals ? `${count(proposals, 'thing')} to remember, or not` : ''),
  );
}

export function draw() {
  const crew = named();
  const here = !app.me.device;
  return [
    part('Members', here ? button('New member', () => editMember(null), { class: 'low' }) : null,
      here ? '' : only('The crew is changed'),
      crew.length ? rows(crew.map(member)) : h('p', { class: 'quiet' }, `${names(Object.keys(app.me.harnesses).filter((n) => app.me.harnesses[n].ok).map(label), 'No program')} can work as ${Object.values(app.me.harnesses).filter((s) => s.ok).length === 1 ? 'it is' : 'they are'}. A member adds a name, a model and what it is good at. You can have as many as you want.`),
      here ? lead() : ''),
    part('Accounts', allAccounts(), accountLines()),
    part('Shared by the crew', null, shared()),
  ];
}
