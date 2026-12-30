// Buttons, rows, forms and notes for the tools and the skills. They have the names and arguments of the parts of the new look
// (parts/button.js, dialog.js, field.js, row.js, notice.js, choice.js, state.js), so that with it only the imports change.
import { h } from '../../parts/text.js';
import { cancel, close, copy, dialog, icon } from '../../parts/ui.js';

export { cancel, close, dialog, h, icon };
export { $, api, app, hooks, label, list, named, pick, visible, when } from '../../parts/ui.js';
export { diffView } from '../panel/changes.js';

const made = (rank) => (words, act, { class: extra = '', ...more } = {}) => h('button', { type: 'button', ...more, class: `${rank} ${extra}`.trim(), onclick: act }, words);
export const button = made('');
export const mainButton = made('primary');
export const plainButton = made('quiet');
export const linkButton = made('linkish');
export const submit = (words) => h('button', { type: 'submit', class: 'primary' }, words);
export const submitForGood = (words) => h('button', { type: 'submit', class: 'danger' }, words);
export const copyButton = copy;
export const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export async function busy(el, work) {
  if (el.getAttribute('aria-busy') === 'true') return undefined;
  el.setAttribute('aria-busy', 'true');
  try { return await work(); } finally { el.removeAttribute('aria-busy'); }
}

let ids = 0;
export function field(words, control, hint = '') {
  control.id ||= `kit-${++ids}`;
  const about = hint ? h('small', { id: `${control.id}-about` }, hint) : '';
  if (hint) control.setAttribute('aria-describedby', about.id);
  return h('div', { class: 'f' }, h('label', { for: control.id }, words), control, about);
}
export const search = (name, placeholder, more = {}) => h('input', { type: 'search', 'aria-label': name, placeholder, autocomplete: 'off', ...more });
export const wrong = (name, message) => Object.assign(new Error(message), { field: name });

export function form(send, ...content) {
  const problem = h('p', { class: 'error', role: 'alert', id: `kit-${++ids}`, hidden: true });
  const el = h('form', { method: 'dialog' }, ...content.slice(0, -1), problem, content.at(-1));
  const clear = () => {
    problem.hidden = true;
    for (const x of el.querySelectorAll('[aria-invalid]')) { x.removeAttribute('aria-invalid'); x.removeAttribute('aria-errormessage'); }
  };
  el.addEventListener('input', () => { if (!problem.hidden) clear(); });
  el.addEventListener('submit', (e) => {
    e.preventDefault();
    busy(e.submitter ?? el.querySelector('[type=submit]'), async () => {
      clear();
      try { await send(new FormData(el)); } catch (error) {
        problem.textContent = error.message;
        problem.hidden = false;
        const at = error.field && el.elements[error.field];
        if (!at) return;
        at.setAttribute('aria-invalid', 'true');
        at.setAttribute('aria-errormessage', problem.id);
        at.focus();
      }
    });
  });
  return el;
}

export const row = ({ front, title, about, end }) => h('li', {}, h('div', { class: front ? 'r' : 'r bare' }, front ?? '',
  h('span', { class: 'what' }, h('b', { dir: 'auto' }, title), about ? h('small', {}, about) : ''), end ?? ''));
export const rows = (...all) => h('ul', { class: 'rows' }, all);

export const note = (words, ...actions) => h('div', { class: 'tint' }, h('p', {}, words), actions);
export const badNote = (words, ...actions) => h('div', { class: 'tint bad-tint', role: 'alert' }, icon('warn'), h('p', {}, words), actions);
export const failed = (error, again) => badNote(error?.message ?? String(error), again ? button('Try again', again) : '');
export const empty = (title, words, action) => h('div', { class: 'empty' }, h('h3', {}, title), words ? h('p', {}, words) : '', action ?? '');
export const bones = (words, lines = 3) => h('div', { class: 'bones', role: 'status' }, h('span', { class: 'sr' }, words), Array.from({ length: lines }, () => h('i')));

const SIGN = { yours: 'hand', done: 'done', failed: 'warn' };
export const state = (kind, ...words) => h('span', { class: `st ${kind}` }, kind === 'doing' ? h('span', { class: 'ring', 'aria-hidden': 'true' }) : SIGN[kind] ? icon(SIGN[kind]) : '', words);
