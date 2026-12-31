// The first task makes the first team by itself: one member for each program that is ready. The person sees who it is, and can take it back.
import { h } from '../../parts/element.js';
import { button, iconButton } from '../../parts/button.js';
import { brand } from '../../parts/brand.js';
import { face } from '../../parts/face.js';
import { label, list } from '../../parts/words.js';
import { app, named } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { announce } from '../notices.js';
import { talks } from '../talks.js';
import { STARTERS, able, answered, isFirst, settled } from './first.js';

let undone = false; // taken back on this page: the next task does not make it again
export const startersDue = () =>
  isFirst() && !undone && !talks().length && !app.archived?.length && (able().length > 0 || !answered());

let made = null; // a first task and its message may both ask while the programs are still being asked
export const makeStarters = () =>
  (made ??= make().finally(() => {
    made = null;
  }));

async function make() {
  const names = [];
  await settled(); // whether each answers and is signed in
  if (!isFirst()) return names;
  for (const harness of able())
    names.push(
      (await api('/api/members', { name: STARTERS[harness][0], harness, role: STARTERS[harness][1] })).name ??
        STARTERS[harness][0],
    );
  if (!names.length) return names;
  await hooks.reload();
  announce(`${list(names)} ${names.length > 1 ? 'are your team' : 'works for you'} now.`);
  return names;
}

async function takeBack(names) {
  undone = true;
  for (const name of names) await api(`/api/members/${encodeURIComponent(name)}/delete`, {});
  await hooks.reload();
  announce('The team was taken back.');
}

const change = (act) => h('a', { class: 'b plain low', href: '#settings=members', onclick: act }, 'Change the team');

// Under the message box, while the first task is written.
export function newTeam(names, done) {
  const all = names.map((name) => named().find((m) => m.name === name)).filter(Boolean);
  const undo = button(
    'Undo',
    async () => {
      undo.disabled = true;
      await takeBack(names).catch(() => {});
      done();
    },
    { class: 'plain low' },
  );
  return h(
    'section',
    { class: 'new-team', 'aria-labelledby': 'new-team-title' },
    h('h3', { id: 'new-team-title' }, all.length > 1 ? 'This is your team now' : 'This is your first member'),
    h(
      'ul',
      {},
      all.map((m) =>
        h(
          'li',
          {},
          face(m.name),
          h('b', {}, m.name),
          h('span', { class: 'quiet' }, brand(m.harness, 'in'), label(m.harness)),
          h('span', { class: 'does quiet', dir: 'auto' }, m.role),
        ),
      ),
    ),
    h('div', { class: 'acts' }, change(), undo),
  );
}

// Over the conversation, when the first task was typed and sent.
export function tellTeam(names) {
  const away = () => hooks.tell('team');
  const undo = button(
    'Undo',
    async () => {
      undo.disabled = true;
      try {
        await takeBack(names);
        away();
      } catch {
        undo.disabled = false;
      }
    },
    { class: 'plain low' },
  );
  hooks.tell(
    'team',
    names.length > 1 ? `${list(names)} are your team now.` : `${names[0]} is your first member.`,
    change(away),
    undo,
    iconButton('close', 'Close', away, { class: 'low' }),
  );
}
