// The list at the left: what waits for the person, then the projects with their conversations; what is searched for; what is archived.
import { $, h, icon } from '../parts/element.js';
import { iconButton, plainButton } from '../parts/button.js';
import { ago, label, list, everyone, capital } from '../parts/words.js';
import { keyed } from '../parts/keyed.js';
import { pick } from '../parts/menu.js';
import { bones, failed } from '../parts/notice.js';
import { state } from '../parts/state.js';
import { app, named, ready } from '../app/state.js';
import { hrefOf, withArchived } from '../app/address.js';
import { readArchived, readRooms } from '../app/load.js';
import { hooks } from '../app/hooks.js';
import { CHAT, STATES } from './conversation/talk.js';
import { pullWord } from './panel/pulls.js';
import { choosing, drawChoosing } from './choosing.js';
import { drawFound } from './search.js';
import { nameField, rename, talkMenu } from './talk-actions.js';
import { fresh, isOpen, saw, talkOf, talks, waitsForYou } from './talks.js';

const SOME = 8;                 // conversations of a project that are in sight at once
const whole = new Set();        // projects of which all are shown

/* ---------- rows ---------- */

function says(t) {
  if (t.asks) return state('yours', t.asks > 1 ? `${t.asks} things to allow` : 'Waits for your yes');
  if (t.state === 'needs_input') return state('yours', 'Waits for your answer');
  if (t.yours) return state('yours', t.yours > 1 ? `${t.yours} tasks wait for you` : 'A task waits for you');
  if (t.state === 'running') return state('doing', t.busy.length > 2 ? `${t.busy.length} at work` : `${capital(everyone(t.busy))} ${t.busy.length === 1 ? 'works' : 'work'}`);
  if (STATES[t.state]) return state(...STATES[t.state]);
  return fresh(t) ? h('span', { class: 'st' }, 'New answer') : null;
}

const time = (at) => (at ? h('time', { datetime: new Date(at * 1000).toISOString() }, ago(at)) : '');

// A conversation in the list: a link with its menu, or with a box while several are chosen, or the field for its new name.
function row({ id, title, sign = '', at, jump = null, words = title, under = null, bold = false }) {
  const field = nameField(id, 'list');
  if (field) return { key: id, sign: 'naming', make: () => h('li', { class: 'item' }, field) };
  const t = talkOf(id) ?? { id, ids: [id], name: title, main: {}, at, state: '' };
  const current = isOpen(t);
  if (choosing.on) return { key: id, sign: `box|${title}|${choosing.has(t)}`, make: () => h('li', { class: 'item' }, h('label', { class: 'talk' }, h('input', { type: 'checkbox', checked: choosing.has(t), onchange: (e) => choosing.turn(t, e.target.checked) }), h('span', { class: 'cut', dir: 'auto', title }, words))) };
  return { key: id, sign: [title, sign, at ? ago(at) : '', under?.textContent, under?.firstChild?.className, bold, current, t.pinned, app.shelf].join('|'), make: () => {
    const menu = iconButton('more', `More for “${title}”`, () => talkMenu(menu, talkOf(id) ?? t, 'list'), { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' });
    const link = h('a', { class: 'talk', href: hrefOf(id, jump), 'data-talk': id, 'aria-current': current ? 'page' : null, onclick: () => { if (jump && location.hash === link.hash) { app.jump = jump; hooks.redraw(); } } },
      h('span', { class: `cut${bold ? ' new' : ''}`, dir: 'auto', title }, words), h('span', { class: 'end' }, t.pinned ? [icon('pin', 's'), h('span', { class: 'sr' }, 'pinned')] : '', time(at)), under ?? '');
    return h('li', { class: 'item', oncontextmenu: (e) => { if (e.shiftKey) return; e.preventDefault(); talkMenu(menu, talkOf(id) ?? t, 'list', { x: e.clientX, y: e.clientY }); } }, link, menu);
  } };
}

function talkRow(t) {
  const from = { ...CHAT, cli: 'Terminal' }[t.origin];
  const now = says(t);
  const more = [t.pull ? pullWord(t.pull) : '', from ? h('span', { class: 'quiet' }, from) : ''].filter(Boolean);
  return row({ id: t.id, title: t.name, at: t.at, bold: fresh(t), under: now || more.length ? h('span', { class: 'under' }, now ?? '', more) : null });
}

// What the team proposes and nobody has decided yet. It has no conversation, so its row leads to where it is decided.
function proposals() {
  const { me } = app;
  const one = (n, href, single, many, from) => {
    const title = n === 1 ? single : `${n} ${many}`;
    return n ? [{ key: single, sign: title, make: () => h('li', { class: 'item' }, h('a', { class: 'talk', href }, h('span', { class: 'cut' }, title), h('span', { class: 'under' }, state('yours', from)))) }] : [];
  };
  return [
    ...one(me?.proposals, '#settings=memory', 'Something to remember', 'things to remember', 'Proposed by your team'),
    ...one(me?.questions, '#settings=agents', 'A question to decide', 'questions to decide', 'Asked by a channel agent'),
    ...one(me?.check_proposals?.length, '#settings=projects', 'A check to keep', 'checks to keep', 'Proposed by your team'),
    ...one(me?.proposed?.routine, '#settings=routines', 'A routine to add', 'routines to add', 'Proposed by your team'),
    ...one(me?.proposed?.skill, '#settings=skills', 'A skill to add', 'skills to add', 'Proposed by your team'),
    ...one(me?.routines_stuck, '#settings=routines', 'A routine waits for you', 'routines wait for you', 'Paused until you look at it'),
  ];
}

function projectBox(project) {
  const id = `in-${project}`;
  const rows = h('ul', { 'aria-labelledby': id });
  const more = plainButton('', () => { whole.has(id) ? whole.delete(id) : whole.add(id); drawList(); }, { class: 'low more' });
  const box = h('section', {}, h('h2', { id }, project ? h('a', { href: `#project=${encodeURIComponent(project)}`, title: `What goes on in ${project}` }, icon('folder', 's'), h('span', { class: 'cut' }, project)) : 'No project'), rows, more);
  box.update = (all) => {
    const every = whole.has(id);
    keyed(rows, (every ? all : all.filter((t, i) => i < SOME || isOpen(t) || t.pinned)).map(talkRow));
    more.hidden = all.length <= SOME;
    more.textContent = every ? 'Show less' : `Show ${all.length - SOME} more`;
    more.setAttribute('aria-expanded', String(every));
  };
  return box;
}

/* ---------- the list ---------- */

function note(all) {
  const [rooms, error, read] = app.shelf ? [app.archived, app.archivedError, readArchived] : [app.rooms, app.roomsError, readRooms];
  if (error && !rooms) return failed(error, () => read().then(drawList));
  if (!rooms) return bones('Loading conversations', 6);
  if (all.length) return null;
  return h('p', { class: 'quiet small' }, app.shelf ? 'Nothing is archived. A conversation that you archive leaves the list, and comes back with the next message in it.' : ['Your conversations appear here. ', h('a', { href: '#new' }, 'Start the first one')]);
}

export function drawList() {
  const all = talks(app.shelf ? app.archived ?? [] : app.rooms ?? []);
  if (!app.shelf) saw(all);
  const plain = !app.find;
  const yours = plain && !app.shelf ? [...all.filter(waitsForYou).map(talkRow), ...proposals()] : [];
  $('yours').hidden = !yours.length;
  $('yours-count').textContent = yours.length;
  keyed($('yours').querySelector('ul'), yours);
  const projects = Map.groupBy(plain ? all.filter((t) => app.shelf || !waitsForYou(t)) : [], (t) => t.project);
  const order = [...projects.keys()].sort((a, b) => !a - !b);          // what belongs to no project comes last
  keyed($('projects'), order.map((p) => ({ key: p, sign: '', make: () => projectBox(p) })));
  for (const p of order) $('projects').kept.get(p).el.update(projects.get(p));
  const said = plain ? note(all) : null;
  const spot = $('list-note');
  if (spot.dataset.sign !== String(said?.textContent)) { spot.dataset.sign = String(said?.textContent); spot.replaceChildren(said ?? ''); }
  $('list').setAttribute('aria-busy', String(!app.rooms && !app.roomsError));
  $('places').hidden = !plain || app.shelf;
  drawFound(row);
  drawChoosing();
  $('older').hidden = !plain || app.shelf || (app.rooms?.length ?? 0) < app.limit || app.limit >= 500;
  $('shelf-head').hidden = !app.shelf || !plain;
  $('shelf-back').href = withArchived(false);
  const put = talks(app.archived ?? []).length;
  $('shelf').hidden = !plain || app.shelf || !put;
  $('shelf').href = withArchived(true);
  $('shelf-count').textContent = put || '';
}

export function drawFoot() {
  const crew = [...named().map((m) => m.name), ...ready().filter((n) => !named().some((m) => m.harness === n))];
  $('crew-word').textContent = crew.length || !app.me ? 'Settings' : 'Sign in to an agent';
}

$('older').addEventListener('click', () => { app.limit = 500; readRooms().then(drawList); });
$('list-more').addEventListener('click', () => pick($('list-more'), 'More for the list', [
  { title: 'Select conversations', icon: 'select', off: !app.rooms?.length && !app.archived?.length, act: () => choosing.begin() },
  { title: app.shelf ? 'All conversations' : 'Archived conversations', icon: 'archive', act: () => { location.hash = app.shelf ? withArchived(false) : withArchived(true); } },
]));
$('list').addEventListener('keydown', (e) => {
  const link = document.activeElement.closest('.talk');
  if (!link) return;
  if (e.key === 'F2' && link.dataset.talk) { e.preventDefault(); rename(talkOf(link.dataset.talk), 'list'); return; }
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (!step) return;
  const links = [...$('list').querySelectorAll('.talk')].filter((x) => x.checkVisibility());
  const next = links[links.indexOf(link) + step] ?? (step < 0 ? $('find') : null);
  if (next) { e.preventDefault(); (next.control ?? next).focus(); }
});
$('find').addEventListener('keydown', (e) => {
  const first = [...$('list').querySelectorAll('a.talk')].find((x) => x.checkVisibility());
  if (e.key === 'ArrowDown' && first) { e.preventDefault(); first.focus(); }
  if (e.key === 'Enter' && app.find && first && !e.isComposing) first.click();
});
