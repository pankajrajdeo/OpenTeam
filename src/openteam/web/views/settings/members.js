// Team > Members: who works here, with which program and model, and who leads.
import { h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { brand } from '../../parts/brand.js';
import { face } from '../../parts/face.js';
import { row, rows } from '../../parts/row.js';
import { state } from '../../parts/state.js';
import { label, list } from '../../parts/words.js';
import { app, mayLead, named } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { engineWords, readModels } from './fields.js';
import { editMember, editPicture } from './member.js';
import { act, address, line, only, part, wrongAt } from './page.js';

export const live = true;

export function enter(at) {
  readModels();
  if (app.me.device || (!at.of && !at.do)) return undefined;
  if (at.of === 'lead') {
    const el = document.getElementById('lead');
    el?.scrollIntoView({ block: 'center' });
    el?.focus();
  } else {
    const member = named().find((m) => m.name === at.of);
    if (member || at.do === 'new') editMember(member ?? null, at.with ?? undefined);
  }
  return address('members');
}

function member(m) {
  const with_ = app.me.harnesses[m.harness];
  return row({
    front: face(m.name, 'big'),
    title: label(m.name),
    about: [
      h('span', {}, brand(m.harness, 'in'), engineWords(m)),
      m.role ? h('span', { dir: 'auto' }, m.role) : '',
      with_?.ok || with_?.looking
        ? ''
        : state('failed', with_?.off ? `${label(m.harness)} is switched off` : `${label(m.harness)} is not ready`),
    ],
    end: app.me.device
      ? ''
      : button('Change', () => editMember(m), { class: 'plain low', 'aria-label': `Change ${label(m.name)}` }),
  });
}

const looks = (who, title) =>
  row({
    front: face(who, 'big'),
    title,
    end: button('Change picture', () => editPicture(who), {
      class: 'plain low',
      'aria-label': `Change the picture of ${who === 'lead' ? 'the Team lead' : 'yourself'}`,
    }),
  });

function lead() {
  const { harnesses, lead: now } = app.me;
  const el = h(
    'select',
    {
      id: 'lead',
      'aria-label': 'Team lead',
      onchange: (e) => act('lead', () => api('/api/crew', { lead: e.target.value || null }), hooks.reload),
    },
    h('option', { value: '' }, 'Chosen for me'),
    [
      ...named()
        .filter((m) => mayLead(m.harness))
        .map((m) => m.name),
      ...Object.keys(harnesses).filter((n) => (harnesses[n].ok && mayLead(n)) || n === now),
    ].map((n) => h('option', { value: n }, label(n))),
  );
  el.value = now ?? '';
  return [
    line(
      'Team lead',
      'Answers when you name nobody. Does the work, or shares it among the team and tells you the result.',
      el,
    ),
    wrongAt('lead'),
    part('Pictures', null, rows([looks('lead', 'Team lead'), looks('human', 'You')])),
  ];
}

const names = (all, none) =>
  all.length > 4 ? `${all.slice(0, 3).join(', ')} and ${all.length - 3} more` : all.length ? list(all) : none;

export function draw() {
  const crew = named();
  const here = !app.me.device;
  return [
    part(
      'Members',
      here ? button('New member', () => editMember(null), { class: 'main' }) : null,
      here ? '' : only('The team is changed'),
      crew.length
        ? rows(crew.map(member))
        : h(
            'p',
            { class: 'quiet' },
            `${names(
              Object.keys(app.me.harnesses)
                .filter((n) => app.me.harnesses[n].ok)
                .map(label),
              'No program',
            )} can work as ${Object.values(app.me.harnesses).filter((s) => s.ok).length === 1 ? 'it is' : 'they are'}. A member adds a name, a model and what it is good at. You can have as many as you want.`,
          ),
      here ? lead() : '',
    ),
  ];
}
