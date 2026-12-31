// What goes on in all projects at once: what waits for somebody first, then what runs, since when, with "Stop". #work
import { $, h, icon } from '../parts/element.js';
import { busy } from '../parts/button.js';
import { keyed } from '../parts/keyed.js';
import { bones, empty, failed } from '../parts/notice.js';
import { ring } from '../parts/state.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';
import { hooks } from '../app/hooks.js';
import { goingRow, goingSign, waitsForPerson } from './crew/going.js';
import { sayBad } from './said.js';
import { forYou, waitingPart } from './waiting.js';
import { talks, waitsForYou } from './talks.js';

let found = null;
let problem = null;
let reading = false;
let again = false;

async function read() {
  if (reading) { again = true; return; }
  reading = true;
  try { found = (await api('/api/at-work')).at_work; problem = null; } catch (error) { problem = error; }
  reading = false;
  if (app.view === 'work') draw();
  if (again) { again = false; setTimeout(read, 400); }
}

const stop = (el, r) => busy(el, async () => {
  try { await api(`/api/rooms/${encodeURIComponent(r.room)}/cancel`, { run: r.run, request_id: crypto.randomUUID() }); } catch (error) { if (!['not_active', 'idle'].includes(error.code)) sayBad(error.message); }
  hooks.refresh();
});

function section(title) {
  const rows = h('ul', { class: 'rows' });
  const box = h('section', {}, h('h2', {}, title), rows);
  box.update = (all) => keyed(rows, all.map((r) => ({ key: r.room, sign: goingSign(r), make: () => goingRow(r, { where: true, stop }) })));
  return box;
}

function draw() {
  const box = $('at-work-body');
  const kinds = found ? { yours: found.filter(waitsForPerson), runs: found.filter((r) => !waitsForPerson(r)) } : {};
  const held = box.contains(document.activeElement);
  const parts = [];
  const asked = forYou();
  if (asked.length) parts.push({ key: 'asked', sign: '', make: () => waitingPart() });
  if (problem) parts.push({ key: 'problem', sign: problem.message, make: () => failed(problem, read) });
  if (!found && !problem) parts.push({ key: 'bones', sign: '', make: () => bones('Looking at what goes on', 5) });
  if (found && !found.length && !asked.length) parts.push({ key: 'empty', sign: '', make: () => empty('Nobody is at work', 'What the crew does shows here, from every project at once. It goes on when you close this page.', h('a', { class: 'b', href: '#new' }, 'New conversation')) });
  for (const [key, title] of [['yours', 'Waits for people'], ['runs', 'Works on its own']]) if (kinds[key]?.length) parts.push({ key, sign: '', make: () => section(title) });
  keyed(box, parts);
  box.kept.get('asked')?.el.update(asked);
  for (const key of ['yours', 'runs']) box.kept.get(key)?.el.update(kinds[key]);
  if (held && !box.contains(document.activeElement)) $('title').focus();       // the row with "Stop" is gone
}

export function drawAtWork() {
  const view = $('at-work');
  view.hidden = app.view !== 'work';
  // The line in the list that leads here: only while something goes on.
  const n = talks().filter((t) => ['running', 'queued'].includes(t.state) || waitsForYou(t)).length + forYou().length;
  const link = $('going');
  link.hidden = !n && app.view !== 'work';
  if (link.dataset.n !== String(n)) { link.dataset.n = String(n); link.replaceChildren(n ? ring() : icon('clock'), 'At work', n ? h('span', { class: 'count' }, String(n)) : ''); }
  view.hidden ? link.removeAttribute('aria-current') : link.setAttribute('aria-current', 'page');
  if (view.hidden) return;
  draw();
  read();
}
