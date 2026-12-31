// What the viewer of a file does with its content besides showing it: send a selection to the message box, copy, print, and keep the
// place where the person reads when the file is drawn again.
import { $, h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { note } from '../../parts/notice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';

/* ---------- what is selected goes into the message box ---------- */

export async function toBox(what) {
  try {
    const { quote } = await import('../conversation/quotes.js');
    // On a small screen the panel covers the message box.
    // quote() closes the panel on a phone; in between it still covers the box.
    if (matchMedia('(min-width: 701px) and (max-width: 860px)').matches && app.panel) {
      hooks.closePanel();
      await new Promise((go) => setTimeout(go, 300));
    }
    quote(what);
  } catch {
    $('announce').textContent = 'This could not be added to your message. Copy the words instead.';
  }
}

const bare = (text) =>
  text
    .replace(/\]\([^)]*\)/g, ']')
    .replace(/^\s*(#{1,6}|>|[-*+]|\d+\.)\s+/gm, '')
    .replace(/[*_`[\]|~]/g, '')
    .replace(/\s+/g, ' ')
    .trim();

// Which lines of the written file hold the words that were selected in the drawn one. Only where there is one answer.
export function linesIn(source, words) {
  const wanted = bare(words);
  let flat = '';
  const starts = [];
  source.split('\n').forEach((line, i) => {
    const one = bare(line);
    if (!one) return;
    starts.push([flat.length, i + 1]);
    flat += `${one} `;
  });
  const at = flat.indexOf(wanted);
  if (!wanted || at < 0 || flat.indexOf(wanted, at + 1) >= 0) return undefined;
  const lineAt = (n) => starts.findLast(([from]) => from <= n)[1];
  return { from: lineAt(at), to: lineAt(at + wanted.length - 1) };
}

export const span = (one, { from, to }) => (from === to ? `${one} ${from}` : `${one}s ${from} to ${to}`);

/* ---------- copying ---------- */

const cell = (v) => (/[",\n\r]/.test(v) ? `"${v.replaceAll('"', '""')}"` : v);
export const asCsv = (rows) => rows.map((r) => r.map(cell).join(',')).join('\n');

export async function copyPicture(url) {
  const png = fetch(url, { credentials: 'same-origin' })
    .then((r) => (r.ok ? r.blob() : Promise.reject(new Error('gone'))))
    .then(async (blob) => {
      if (blob.type === 'image/png') return blob;
      const picture = await createImageBitmap(blob);
      const canvas = h('canvas', { width: picture.width, height: picture.height });
      canvas.getContext('2d').drawImage(picture, 0, 0);
      return new Promise((done) => canvas.toBlob(done, 'image/png'));
    });
  await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);
}

export function printFile() {
  const root = document.documentElement;
  root.classList.add('print-document');
  addEventListener('afterprint', () => root.classList.remove('print-document'), { once: true });
  print();
}

/* ---------- where the person reads ---------- */

const SCROLLS = ['.lines', '.grid', '.stage'];
export function placeOf(body) {
  const spots = [[null, body.scrollTop, body.scrollLeft]];
  for (const name of SCROLLS) {
    const el = body.querySelector(name);
    if (el) spots.push([name, el.scrollTop, el.scrollLeft]);
  }
  const open = [...body.querySelectorAll('details')].map((d) => d.open);
  return () => {
    body.querySelectorAll('details').forEach((d, i) => {
      d.open = !!open[i];
    });
    for (const [name, top, left] of spots) {
      const el = name ? body.querySelector(name) : body;
      if (el) Object.assign(el, { scrollTop: top, scrollLeft: left });
    }
  };
}

// What the project's rules did to a text that was saved by hand.
export const saidOf = (saved) =>
  saved.format === 'done'
    ? `Saved, and formatted with ${saved.program}.`
    : saved.format === 'failed'
      ? `Saved as you wrote it. ${saved.program || 'The formatter'} did not work: ${saved.why}`
      : 'Saved.';

// A file that looks like a key is read only when the person asks, and then with the values hidden.
export const keyGate = (show) =>
  h(
    'div',
    { class: 'viewer-state' },
    note(
      'This file looks like it holds passwords or keys. OpenTeam does not show it unless you ask, and then with the values hidden.',
      button('Show the file', show, { class: 'low' }),
    ),
  );
