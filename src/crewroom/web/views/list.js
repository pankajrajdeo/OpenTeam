// The list at the left: what waits for the person, then the projects with their conversations.
import { $, h } from '../parts/element.js';
import { plainButton } from '../parts/button.js';
import { ago, label, list } from '../parts/words.js';
import { face } from '../parts/face.js';
import { keyed } from '../parts/keyed.js';
import { bones, failed } from '../parts/notice.js';
import { state } from '../parts/state.js';
import { app, named, ready } from '../app/state.js';
import { readRooms } from '../app/load.js';
import { CHAT, STATES } from './conversation/talk.js';
import { pullWord } from './panel/pulls.js';
import { drawFound, hits } from './search.js';
import { fresh, isOpen, saw, talks, waitsForYou } from './talks.js';

const SOME = 8;                 // conversations of a project that are in sight at once
const whole = new Set();        // projects of which all are shown

/* ---------- rows ---------- */

function says(t) {
  if (t.asks) return state('yours', t.asks > 1 ? `${t.asks} things to allow` : 'Waits for your yes');
  if (t.state === 'needs_input') return state('yours', 'Waits for your answer');
  if (t.state === 'running') return state('doing', t.busy.length > 2 ? `${t.busy.length} at work` : `${list(t.busy.map(label))} ${t.busy.length === 1 ? 'works' : 'work'}`);
  if (STATES[t.state]) return state(...STATES[t.state]);
  return fresh(t) ? h('span', { class: 'st' }, 'New answer') : null;
}

function row(key, href, title, at, line, { bold, current } = {}) {
  return { key, sign: [title, at ? ago(at) : '', line?.textContent, line?.firstChild?.className, bold, current].join('|'), make: () => h('li', {}, h('a', { class: 'talk', href, 'aria-current': current ? 'page' : null },
    h('span', { class: `cut${bold ? ' new' : ''}`, dir: 'auto', title }, title), at ? h('time', { datetime: new Date(at * 1000).toISOString() }, ago(at)) : '', line ?? '')) };
}

function talkRow(t) {
  const from = { ...CHAT, cli: 'Terminal' }[t.origin];
  const more = [pullWord(t.pull), from ? h('span', { class: 'quiet' }, from) : ''].filter(Boolean);
  const now = says(t);
  return row(t.id, `#room=${encodeURIComponent(t.id)}`, t.name, t.at, now || more.length ? h('span', { class: 'under' }, now ?? '', more) : null, { bold: fresh(t), current: isOpen(t) });
}

// What the crew proposes and nobody has decided yet. It has no conversation, so its row leads to where it is decided.
function proposals() {
  const { me } = app;
  const one = (n, href, single, many, from) => (n ? [row(href, href, n === 1 ? single : `${n} ${many}`, 0, h('span', { class: 'under' }, state('yours', from)))] : []);
  return [
    ...one(me?.proposals, '#settings=memory', 'Something to remember', 'things to remember', 'Proposed by the crew'),
    ...one(me?.questions, '#settings=agents', 'A question to decide', 'questions to decide', 'Asked by a channel agent'),
    ...one(me?.check_proposals?.length, '#settings=projects', 'A check to keep', 'checks to keep', 'Proposed by the crew'),
    ...one(me?.routines_stuck, '#settings=routines', 'A routine paused itself', 'routines paused themselves', 'Failed 3 times in a row'),
  ];
}

function projectBox(project) {
  const id = `in-${project}`;
  const rows = h('ul', { 'aria-labelledby': id });
  const more = plainButton('', () => { whole.has(id) ? whole.delete(id) : whole.add(id); drawList(); }, { class: 'low more' });
  const box = h('section', {}, h('h2', { id }, project ? h('a', { href: `#project=${encodeURIComponent(project)}`, class: 'cut', title: `What goes on in ${project}` }, project) : 'No project'), rows, more);
  box.update = (all, find) => {
    const every = !!find || whole.has(id);
    keyed(rows, (every ? all : all.filter((t, i) => i < SOME || isOpen(t))).map(talkRow));
    more.hidden = !!find || all.length <= SOME;
    more.textContent = every ? 'Show less' : `Show ${all.length - SOME} more`;
    more.setAttribute('aria-expanded', String(every));
  };
  return box;
}

/* ---------- the list ---------- */

function note(all, shown) {
  if (app.roomsError && !app.rooms) return failed(app.roomsError, () => readRooms().then(drawList));
  if (!app.rooms) return bones('Loading conversations', 6);
  if (!all.length) return h('p', { class: 'quiet small' }, 'Your conversations appear here.');
  return !shown.length && !hits() ? h('p', { class: 'quiet small' }, `Nothing found for “${app.find}”.`) : null;
}

export function drawList() {
  const all = talks();
  const find = app.find.toLowerCase();
  const shown = all.filter((t) => !find || `${t.name} ${t.project}`.toLowerCase().includes(find));
  saw(all);
  const yours = [...shown.filter(waitsForYou).map(talkRow), ...(find ? [] : proposals())];
  $('yours').hidden = !yours.length;
  $('yours-count').textContent = yours.length;
  keyed($('yours').querySelector('ul'), yours);
  const projects = Map.groupBy(shown.filter((t) => !waitsForYou(t)), (t) => t.project);
  const order = [...projects.keys()].sort((a, b) => !a - !b);          // what belongs to no project comes last
  keyed($('projects'), order.map((p) => ({ key: p, sign: '', make: () => projectBox(p) })));
  for (const p of order) $('projects').kept.get(p).el.update(projects.get(p), find);
  const said = note(all, shown);
  const spot = $('list-note');
  if (spot.dataset.sign !== String(said?.textContent)) { spot.dataset.sign = String(said?.textContent); spot.replaceChildren(said ?? ''); }
  $('list').setAttribute('aria-busy', String(!app.rooms && !app.roomsError));
  drawFound();
  $('older').hidden = (app.rooms?.length ?? 0) < app.limit || app.limit >= 500;
}

export function drawFoot() {
  const crew = [...named().map((m) => m.name), ...ready().filter((n) => !named().some((m) => m.harness === n))];
  $('crew-faces').replaceChildren(...crew.slice(0, 5).map((n) => face(n, 'tiny')));
  $('crew-word').textContent = crew.length || !app.me ? 'Settings' : 'Set up the crew';
}

$('older').addEventListener('click', () => { app.limit = 500; readRooms().then(drawList); });
$('list').addEventListener('keydown', (e) => {
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (!step || !document.activeElement.matches('a')) return;
  const links = [...$('list').querySelectorAll('a')];
  const next = links[links.indexOf(document.activeElement) + step];
  if (next) { e.preventDefault(); next.focus(); }
});
