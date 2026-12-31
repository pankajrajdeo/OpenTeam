// The one button, in its ranks. `words` is a text or a list with an icon; `more` holds other attributes, `class: 'low'` for a small one.
import { h, icon } from './element.js';

const made =
  (rank) =>
  (words, act, { class: extra = '', ...more } = {}) =>
    h('button', { type: 'button', ...more, class: `b${rank} ${extra}`.trim(), onclick: act }, words);

export const button = made('');
export const mainButton = made(' main'); // once in a view
export const plainButton = made(' plain');
export const linkButton = (words, act, { class: extra = '', ...more } = {}) =>
  h('button', { type: 'button', ...more, class: `linkish ${extra}`.trim(), onclick: act }, words);
export const iconButton = (glyph, name, act, { class: extra = '', ...more } = {}) =>
  plainButton(icon(glyph), act, { 'aria-label': name, title: name, ...more, class: `only ${extra}`.trim() });

// The last button of a form. What cannot be taken back is red.
export const submit = (words) => h('button', { type: 'submit', class: 'b main' }, words);
export const submitForGood = (words) => h('button', { type: 'submit', class: 'b main bad' }, words);

// While its work goes on a button keeps its words, its width and the focus, and a second click does nothing.
export async function busy(el, work) {
  if (el.getAttribute('aria-busy') === 'true') return undefined;
  el.setAttribute('aria-busy', 'true');
  try {
    return await work();
  } finally {
    el.removeAttribute('aria-busy');
  }
}

// False where the browser does not let the page copy.
export async function copied(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export function copyButton(text, name = 'Copy') {
  const el = plainButton(
    [icon('copy', 's'), name],
    async () => {
      el.lastChild.textContent = (await copied(text)) ? 'Copied' : 'Select it to copy';
      setTimeout(() => {
        el.lastChild.textContent = name;
      }, 1600);
    },
    { class: 'low' },
  );
  return el;
}

// What asks for a decision comes up where the last one was. The second half of a double click must not answer it unread.
export const unread = () => {
  const born = performance.now();
  return (e) => e.detail > 1 || performance.now() - born < 700;
};
