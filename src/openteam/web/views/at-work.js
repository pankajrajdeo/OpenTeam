// What goes on in all projects at once: what waits for somebody first, then what runs, since when, with "Stop" for one and for all. #work
import { $, h, icon } from '../parts/element.js';
import { busy, button, submit } from '../parts/button.js';
import { cancel, close, dialog } from '../parts/dialog.js';
import { form } from '../parts/field.js';
import { count } from '../parts/words.js';
import { keyed } from '../parts/keyed.js';
import { bones, empty, failed } from '../parts/notice.js';
import { ring, state } from '../parts/state.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';
import { hooks } from '../app/hooks.js';
import { goingRow, goingSign, waitsForPerson } from './tasks/going.js';
import { say, sayBad } from './said.js';
import { forYou, waitingPart } from './waiting.js';
import { talks, waitsForYou } from './talks.js';
import { decisions } from './yours.js';
import { setPause } from './paused.js';

let found = null;
let problem = null;
let reading = false;
let again = false;

async function read() {
  if (reading) {
    again = true;
    return;
  }
  reading = true;
  try {
    found = (await api('/api/at-work')).at_work;
    problem = null;
  } catch (error) {
    problem = error;
  }
  reading = false;
  if (app.view === 'work') draw();
  if (again) {
    again = false;
    setTimeout(read, 400);
  }
}

const stop = (el, r) =>
  busy(el, async () => {
    try {
      await api(`/api/rooms/${encodeURIComponent(r.room)}/cancel`, { run: r.run, request_id: crypto.randomUUID() });
    } catch (error) {
      if (!['not_active', 'idle'].includes(error.code)) sayBad(error.message);
    }
    hooks.refresh();
  });

// One question before it, because it ends the work of several at once.
const stopAll = () =>
  dialog(
    'Stop everything?',
    form(
      async () => {
        await api('/api/stop-everything', {});
        close();
        say('Everything is stopped.');
        hooks.refresh();
      },
      h(
        'p',
        {},
        `The work in ${count(found.filter((r) => r.active).length, 'conversation')} ends now, also where it waits for you or for a limit.`,
      ),
      h('p', { class: 'quiet' }, 'What is done already stays. Routines start again at their next time.'),
      h('div', { class: 'acts' }, cancel(), submit('Stop everything')),
    ),
  );

function section(title, all = null) {
  const rows = h('ul', { class: 'rows' });
  const box = h('section', {}, h('div', { class: 'with-end' }, h('h2', {}, title), all ?? ''), rows);
  box.update = (list, more = []) =>
    keyed(rows, [
      ...list.map((r) => ({ key: r.room, sign: goingSign(r), make: () => goingRow(r, { where: true, stop }) })),
      ...more.map((d) => ({
        key: d.key,
        sign: d.title,
        make: () =>
          h(
            'li',
            { class: 'going' },
            icon('todo'),
            h(
              'div',
              { class: 'what' },
              h('a', { class: 'name', href: d.href }, d.title),
              h('div', { class: 'stands' }, state('yours', d.from)),
            ),
          ),
      })),
    ]);
  return box;
}

function draw() {
  const box = $('at-work-body');
  const kinds = { yours: [], runs: [], news: [] };
  for (const r of found ?? []) kinds[r.news ? 'news' : waitsForPerson(r) ? 'yours' : 'runs'].push(r);
  const held = box.contains(document.activeElement);
  const parts = [];
  if (!app.me?.paused)
    parts.push({
      key: 'pause',
      sign: '',
      make: () =>
        h(
          'div',
          { class: 'with-end pause-all' },
          h('p', { class: 'quiet small' }, 'Going away, or need your plan for yourself?'),
          button('Pause everything', (e) => setPause(e.currentTarget, true), { class: 'low' }),
        ),
    });
  const asked = forYou();
  if (asked.length) parts.push({ key: 'asked', sign: '', make: () => waitingPart() });
  if (problem) parts.push({ key: 'problem', sign: problem.message, make: () => failed(problem, read) });
  if (!found && !problem) parts.push({ key: 'bones', sign: '', make: () => bones('Looking at what goes on', 5) });
  const mine = decisions();
  const several = (found ?? []).filter((r) => r.active).length > 1;
  if (found && !found.length && !asked.length && !mine.length)
    parts.push({
      key: 'empty',
      sign: '',
      make: () =>
        empty(
          'Nobody is at work',
          'What your team does shows here, from every project at once. It goes on when you close this page.',
          h('a', { class: 'b', href: '#new' }, 'New conversation'),
        ),
    });
  const places = [
    ['yours', 'Waits for people'],
    ['runs', 'Works on its own'],
  ].filter(([key]) => kinds[key].length || (key === 'yours' && found && mine.length));
  for (const [key, title] of places) {
    const last = several && key === places.at(-1)[0];
    parts.push({
      key,
      sign: String(last),
      make: () => section(title, last ? button('Stop everything', stopAll, { class: 'low' }) : null),
    });
  }
  if (kinds.news.length) parts.push({ key: 'news', sign: '', make: () => section('Not looked at yet') });
  keyed(box, parts);
  box.kept.get('asked')?.el.update(asked);
  box.kept.get('yours')?.el.update(kinds.yours, mine);
  for (const key of ['runs', 'news']) box.kept.get(key)?.el.update(kinds[key]);
  if (held && !box.contains(document.activeElement)) $('title').focus(); // the row with "Stop" is gone
}

export function drawAtWork() {
  const view = $('at-work');
  view.hidden = app.view !== 'work';
  // The line in the list that leads here, with how many go on by themselves. What waits has its own number above the list.
  const n = talks().filter((t) => ['running', 'queued'].includes(t.state) && !waitsForYou(t)).length;
  const link = $('going');
  if (link.dataset.n !== String(n)) {
    link.dataset.n = String(n);
    link.replaceChildren(n ? ring() : icon('clock'), 'At work', n ? h('span', { class: 'count' }, String(n)) : '');
  }
  view.hidden ? link.removeAttribute('aria-current') : link.setAttribute('aria-current', 'page');
  if (view.hidden) return;
  draw();
  read();
}
