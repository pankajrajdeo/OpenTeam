// What every page of the settings is made of: its address and its head, what it reads from the server, how it says that
// something went wrong, and drawing it again without taking the focus or the typed words from the person.
import { adrift, $, h, icon } from '../../parts/element.js';
import { bones, failed } from '../../parts/notice.js';
import { announce } from '../notices.js';
import { api } from '../../app/server.js';

/* ---------- where one is ---------- */

const words = () => new URLSearchParams(location.hash.slice(1));
export const address = (page, more = {}) => `#${new URLSearchParams({ settings: page, ...more })}`;
export const place = () => {
  const at = words();
  return { page: at.get('settings') || 'page', of: at.get('of'), do: at.get('do'), with: at.get('with') };
};
export const go = (page, more) => {
  location.hash = address(page, more);
};

export const backTo = (page, title) => h('a', { class: 'way-back', href: address(page) }, icon('back', 's'), title);
export const titled = (title, ...actions) =>
  h('div', { class: 'sechead' }, h('h2', { tabindex: '-1', dir: 'auto' }, title), actions);
// The head of a page that stands alone: the bar above has its name already, so the heading is only heard, and the row says what the page is for.
export const headed = (title, about, ...actions) =>
  h(
    'div',
    { class: 'sechead' },
    h('h2', { class: 'sr', tabindex: '-1' }, title),
    about ? h('p', { class: 'quiet' }, about) : '',
    actions,
  );
// A part of a page: a title, perhaps a button at its right, and what belongs to it.
export const part = (title, action, ...content) => h('section', {}, titled(title, action ?? ''), content);
// One setting in a line: what it is, one short sentence, its control.
export const line = (title, about, control, more = {}) =>
  h(
    'div',
    { class: 'option', ...more },
    h('div', {}, h('b', {}, title), about ? h('p', {}, about) : ''),
    control ?? '',
  );
export const only = (what) => h('p', { class: 'quiet' }, `${what} on the computer that OpenTeam runs on.`);

/* ---------- drawing ---------- */

let paint = () => {};
export const painter = (act) => {
  paint = act;
}; // settings.js hands it in
export const redraw = () => paint();
// A choice on the page that belongs in the address: written there without a new step and without drawing the page again.
let quiet = () => {};
export const quieter = (act) => {
  quiet = act;
}; // settings.js hands it in
export const stay = (to) => quiet(to);

const keyOf = (el) =>
  el.dataset.key ||
  el.getAttribute('aria-label') ||
  el.getAttribute('href') ||
  el.labels?.[0]?.textContent ||
  el.textContent;
const FIELDS = 'input:not([type="checkbox"], [type="radio"], [type="file"]), textarea';
const LIVE = `a[href], button, select, summary, input, textarea`;

// Puts new content into a box. The focus, the caret, what is unfolded and what is typed and not sent stay.
export function repaint(box, nodes) {
  const fresh = nodes.flat(9).filter((n) => n || n === 0);
  if (fresh.length === box.childNodes.length && fresh.every((n, i) => n === box.childNodes[i])) return;
  const at = box.contains(document.activeElement) ? document.activeElement : null;
  const key = at && keyOf(at);
  const caret = at?.selectionStart;
  const open = new Set([...box.querySelectorAll('details[open][data-key]')].map((d) => d.dataset.key));
  const typed = new Map(
    [...box.querySelectorAll(FIELDS)].filter((x) => x.value !== x.defaultValue).map((x) => [keyOf(x), x.value]),
  );
  box.replaceChildren(...fresh);
  for (const d of box.querySelectorAll('details[data-key]')) if (open.has(d.dataset.key)) d.open = true;
  if (typed.size)
    for (const x of box.querySelectorAll(FIELDS))
      if (typed.has(keyOf(x)) && x.value === x.defaultValue) x.value = typed.get(keyOf(x));
  if (!at || (at.isConnected && at === document.activeElement)) return;
  const same = at.isConnected ? at : key && [...box.querySelectorAll(LIVE)].find((el) => keyOf(el) === key);
  (same || box.querySelector('h2'))?.focus({ preventScroll: true });
  if (same && caret != null) same.setSelectionRange(caret, caret);
}

/* ---------- what is read ---------- */

// { data, error, load() }. The page is drawn again when the answer is another one than before.
export function source(path) {
  let sign = '';
  const s = {
    data: null,
    error: null,
    async load() {
      try {
        s.data = await api(typeof path === 'function' ? path() : path);
        s.error = null;
      } catch (error) {
        s.error = error;
      }
      const now = JSON.stringify([s.data, s.error?.message]);
      if (now !== sign) {
        sign = now;
        redraw();
      }
      return s.data;
    },
  };
  return s;
}
// What stands there until something is read: an error with "Try again", or the bones. Null once there is something.
export const notYet = (s, saying) => (s.error ? failed(s.error, s.load) : s.data ? null : bones(saying));

/* ---------- what is done ---------- */

// An action from a row. What went wrong is said at that row until something else is tried there.
const wrongs = new Map();
export const wrongAt = (key) => (wrongs.has(key) ? h('p', { class: 'error', role: 'alert' }, wrongs.get(key)) : '');
export const forgetWrongs = () => wrongs.clear();
export async function act(key, work, after = redraw) {
  wrongs.delete(key);
  try {
    await work();
  } catch (error) {
    wrongs.set(key, error.message);
    redraw();
    return false;
  }
  await after();
  redraw();
  return true;
}

// Something was done that can be taken back: one line over the page says so, with "Undo".
let back = null;
let timer = 0;
export const undone = () => back;
export function undo(saying, work) {
  const box = h(
    'div',
    { class: 'note', role: 'status' },
    h('p', {}, saying),
    h(
      'button',
      {
        type: 'button',
        class: 'b low',
        'data-key': 'undo',
        onclick: async (e) => {
          const { currentTarget: el } = e;
          el.setAttribute('aria-disabled', 'true');
          try {
            await work();
            shut();
            announce('Undone');
          } catch (error) {
            box.replaceChildren(h('p', { class: 'error', role: 'alert' }, error.message));
          }
        },
      },
      'Undo',
    ),
  );
  const shut = () => {
    if (back !== box) return;
    back = null;
    clearTimeout(timer);
    redraw();
  };
  back = box;
  clearTimeout(timer);
  queueMicrotask(toUndo);
  timer = setTimeout(function later() {
    if (box.matches(':hover, :focus-within')) timer = setTimeout(later, 4000);
    else shut();
  }, 15000);
  redraw();
}
// Where the focus goes when what was pressed is gone.
export const toUndo = () => {
  if (adrift()) back?.querySelector('button')?.focus();
};
export const dropUndo = () => {
  back = null;
  clearTimeout(timer);
};
export const scrollUp = () => {
  $('settings').scrollTop = 0;
};
