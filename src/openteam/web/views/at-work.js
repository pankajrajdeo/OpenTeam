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
import { goingRow, goingSign } from './tasks/going.js';
import { say, sayBad } from './said.js';
import { talks, waitsForYou } from './talks.js';
import { inTalks, pending } from './yours.js';
import { drawCards } from './cards.js';
import { setPause } from './paused.js';
import { readAtWork } from '../app/load.js';

async function read() {
  await readAtWork();
  hooks.redraw();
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
        `The work in ${count(app.atWork.at_work.filter((r) => r.active).length, 'conversation')} ends now, also where it waits for you or for a limit.`,
      ),
      h('p', { class: 'quiet' }, 'What is done already stays. Routines start again at their next time.'),
      h('div', { class: 'acts' }, cancel(), submit('Stop everything')),
    ),
  );

function section(title) {
  const rows = h('ul', { class: 'rows' });
  const number = h('span', { class: 'count' });
  const head = h('div', { class: 'with-end' }, h('h2', {}, title, ' ', number));
  const box = h('section', {}, head, rows);
  // The button comes and goes without the section being made anew: what is typed in a card stays.
  let all = null;
  box.withStop = (on) => {
    if (on && !all) head.append((all = button('Stop everything', stopAll, { class: 'low' })));
    else if (!on && all) {
      all.remove();
      all = null;
    }
  };
  box.number = (n) => {
    number.textContent = n || '';
  };
  box.update = (list) =>
    keyed(
      rows,
      list.map((r) => ({ key: r.room, sign: goingSign(r), make: () => goingRow(r, { where: true, stop }) })),
    );
  return box;
}

// What waits stands above as cards. Here are the conversations that go on, or that are new: one that only waits is its card.
function rows(found, items) {
  const carded = new Set(items.flatMap((i) => [i.talk, i.room]));
  const out = { runs: [], news: [] };
  for (const r of found)
    if (r.news) {
      if (!items.some((i) => i.kind === 'failed' && i.talk === r.room)) out.news.push(r);
    } else if (!carded.has(r.room) || (r.busy?.length ?? 0) > (r.approvals ?? 0)) out.runs.push(r); // one that waits for a yes is busy
  return out;
}

function draw() {
  const box = $('at-work-body');
  const found = app.atWork?.at_work;
  const problem = app.atWorkError;
  const items = app.atWork?.items ?? [];
  const mine = pending();
  const kinds = rows(found ?? [], inTalks());
  const held = box.contains(document.activeElement);
  const parts = [];
  if (problem) parts.push({ key: 'problem', sign: problem.message, make: () => failed(problem, read) });
  if (!found && !problem) parts.push({ key: 'bones', sign: '', make: () => bones('Looking at what goes on', 5) });
  const several = (found ?? []).filter((r) => r.active).length > 1;
  if (found && !found.length && !mine.length)
    parts.push({
      key: 'empty',
      sign: '',
      make: () =>
        empty(
          'Nothing waits for you',
          'What your team does shows here, from every project at once. It goes on when you close this page.',
          h('a', { class: 'b', href: '#new' }, 'New conversation'),
        ),
    });
  else if (found && !mine.length)
    parts.push({ key: 'none', sign: '', make: () => h('p', { class: 'quiet' }, 'Nothing waits for you.') });
  const places = [
    ['yours', 'Waits for you'],
    ['runs', 'Works on its own'],
  ].filter(([key]) => (key === 'yours' ? mine.length : kinds.runs.length));
  for (const [key, title] of places) parts.push({ key, sign: '', make: () => section(title) });
  if (kinds.news.length) parts.push({ key: 'news', sign: '', make: () => section('Not looked at yet') });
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
  keyed(box, parts);
  for (const [key] of places) box.kept.get(key).el.withStop(several && key === places.at(-1)[0]);
  const yours = box.kept.get('yours')?.el;
  if (yours) {
    yours.number(mine.length); // the number at the left of the page, in the Dock and on the phone
    drawCards(yours.querySelector('ul'), items);
  }
  for (const key of ['runs', 'news']) box.kept.get(key)?.el.update(kinds[key]);
  if (held && !box.contains(document.activeElement)) $('title').focus(); // the row with "Stop" is gone
}

let shown = false;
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
  const came = !view.hidden && !shown;
  shown = !view.hidden;
  if (view.hidden) return;
  draw();
  if (came && app.atWork) read();
}
