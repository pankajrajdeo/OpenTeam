// What the field over the list finds: conversations by their names and by all that was said in them, the best first.
import { $, h } from '../parts/element.js';
import { count, label } from '../parts/words.js';
import { failed } from '../parts/notice.js';
import { keyed } from '../parts/keyed.js';
import { app } from '../app/state.js';
import { hooks } from '../app/hooks.js';
import { api } from '../app/server.js';
import { rooms } from './conversation/talk.js';

const WAIT = 120;
let found = null; // the last answer. It stays in sight until the next one is there
let answered = ''; // what it is the answer to
let asked = '';
let problem = null;
let due = 0;

const marked = (pieces) => pieces.map(([text, hit]) => (hit ? h('mark', {}, text) : text));

async function look() {
  const words = asked;
  let now = null;
  problem = null;
  try {
    now = await api(`/api/search?q=${encodeURIComponent(words)}`);
  } catch (error) {
    problem = error;
  }
  if (asked !== words) return;
  answered = words;
  if (now) found = now;
  hooks.redraw();
}

// `row(key, sign, {...})` is the row of the list, so that a hit has the same menu and the same box as elsewhere.
export function drawFound(row) {
  const box = $('found');
  box.hidden = !app.find;
  if (!app.find) {
    clearTimeout(due);
    found = null;
    answered = asked = '';
    problem = null;
    return;
  }
  if (asked !== app.find) {
    clearTimeout(due);
    due = setTimeout(look, asked ? WAIT : 0);
    asked = app.find;
  }
  const words = problem
    ? ''
    : !found
      ? ''
      : found.length
        ? count(found.length, 'conversation')
        : answered === app.find
          ? `No conversation found for “${answered}”.`
          : '';
  const said = box.querySelector('p');
  if (said.textContent !== words) said.textContent = words;
  const spot = $('found-note');
  if (spot.dataset.sign !== (problem?.message ?? '')) {
    spot.dataset.sign = problem?.message ?? '';
    spot.replaceChildren(problem ? failed(problem, look) : '');
  }
  keyed(
    box.querySelector('ul'),
    (problem ? [] : (found ?? [])).map((f) =>
      row({
        id: f.room,
        title: f.name,
        sign: JSON.stringify([f.title, f.line, f.archived, f.aside]),
        at: f.at,
        jump: f.seq,
        words: marked(f.title),
        under: h(
          'span',
          { class: 'line-found', dir: 'auto' },
          f.archived ? h('span', { class: 'tag' }, 'Archived') : '',
          f.aside ? h('span', { class: 'tag' }, 'Set aside') : '',
          f.line.length ? [`${label(f.sender)}: `, marked(f.line)] : '',
        ),
      }),
    ),
  );
}

// Scroll to the message once it is drawn, and mark it for a moment.
export function jumpTo() {
  if (!app.jump || !app.talk) return;
  const back = rooms()
    .flatMap((r) => r.backs ?? [])
    .find((b) => b.state === 'done' && b.after < app.jump && app.jump < b.seq); // what was set aside stands folded there
  const el = (app.nodes.get(app.jump) ?? app.nodes.get(back?.seq))?.el;
  if (!el?.isConnected) return;
  app.jump = null;
  app.pinned = false;
  el.querySelector('.linkish[aria-expanded="false"]')?.click();
  el.closest('li').querySelector('details')?.setAttribute('open', '');
  const to = () => el.scrollIntoView({ block: 'center' });
  to();
  requestAnimationFrame(() => {
    to();
    requestAnimationFrame(to);
  });
  el.classList.remove('found-message');
  requestAnimationFrame(() => el.classList.add('found-message'));
  setTimeout(() => el.classList.remove('found-message'), 2600);
  el.tabIndex = -1;
  el.focus({ preventScroll: true });
}
