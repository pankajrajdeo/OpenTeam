// Passages of a file or an answer that go with the next message: a chip above the text for each, kept for each conversation
// like the draft, and sent as quotations after the person's words.
import { $, h, icon } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { store } from '../../app/store.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';

const MOST = 10; // chips of one message
const LONGEST = 8000; // characters of one passage

const phone = matchMedia('(max-width: 700px)');
const key = (id) => `quotes:${id || 'new'}`;
const fits = (list) => Array.isArray(list) && list.every((q) => typeof q?.text === 'string' && q.where);
export const quotesOf = (id) => store.read(key(id), fits, []);
export const keepQuotes = (id, list) => store.write(key(id), list.length ? list : null);

// `lines`: a number, [from, to], { from, to } or "12-14".
function span(lines) {
  if (lines == null || lines === '') return '';
  const [from, to] = Array.isArray(lines)
    ? lines
    : typeof lines === 'object'
      ? [lines.from, lines.to]
      : String(lines).split('-');
  return from == null ? '' : to == null || String(to) === String(from) ? `${from}` : `${from}-${to}`;
}
const oneLine = (words) => String(words).replace(/\s+/g, ' ').trim();

// Files whose passages are read as words. A passage of any other file is code and keeps its spaces.
const PROSE = ['md', 'markdown', 'txt', 'docx', 'pptx', 'pdf', 'html', 'htm', 'csv', 'tsv', 'xlsx'];

// What the member reads after the person's words. The fence is longer than any in the passage, so that it stays text.
export const quoted = (list) =>
  list
    .map((q) => {
      const at = span(q.lines);
      const from = q.path ? `\`${oneLine(q.path).replaceAll('`', "'")}${at ? `:${at}` : ''}\`` : oneLine(q.where);
      const ending = q.path?.match(/\.(\w{1,10})$/)?.[1].toLowerCase() ?? '';
      if (!q.path || PROSE.includes(ending)) return `From ${from}:\n\n${q.text.replace(/^/gm, '> ')}`;
      const ticks = Math.max(2, ...Array.from(q.text.matchAll(/`+/g), (m) => m[0].length));
      const fence = '`'.repeat(ticks + 1);
      return `From ${from}:\n\n${fence}${ending}\n${q.text}\n${fence}`;
    })
    .join('\n\n');

function say(words) {
  $('error').textContent = words;
  $('error').hidden = !words;
}

// Puts a passage into the message box of the conversation that is open, and the cursor behind it.
export function quote({ where, text, path, lines }) {
  const passage = String(text ?? '').replace(/\s+$/, '');
  if (!passage || !where) return;
  if (!['talk', 'new'].includes(app.view)) location.hash = '#new';
  const id = ['talk', 'new'].includes(app.view) ? app.id : null;
  const list = quotesOf(id);
  let problem = '';
  if (list.length >= MOST) problem = `One message can quote ${MOST} passages. Send these first.`;
  else if (passage.length > LONGEST) problem = 'That is too much to quote. Select a shorter passage.';
  else if (!list.some((q) => q.where === where && q.text === passage))
    keepQuotes(id, [...list, { where: oneLine(where), text: passage, path, lines }]);
  // On a phone the panel is the whole view, and the box is behind it.
  if (phone.matches && app.panel) hooks.closePanel?.();
  hooks.redraw();
  say(problem);
  $('announce').textContent = problem ? '' : `Added to your message: ${oneLine(where)}.`;
  // After a panel has closed, which takes the focus back to where it was.
  setTimeout(() => $('text').focus(), phone.matches ? 80 : 0);
}

/* ---------- the chips ---------- */

const chips = h('ul', { class: 'quoted-chips', 'aria-label': 'Quoted in your message', hidden: true });
$('attached').before(chips);

let drawn = '';
export function drawQuotes() {
  const list = quotesOf(app.id);
  const sign = JSON.stringify([app.id, list]);
  if (sign === drawn) return;
  drawn = sign;
  chips.hidden = !list.length;
  chips.replaceChildren(
    ...list.map((q, i) =>
      h(
        'li',
        { title: q.text.slice(0, 600) },
        icon('say', 's'),
        h('b', { class: 'cut', dir: 'auto' }, q.where),
        h('span', { class: 'cut', dir: 'auto' }, oneLine(q.text).slice(0, 120)),
        iconButton('close', `Remove the quote from ${q.where}`, () => remove(i), { class: 'low', title: 'Remove' }),
      ),
    ),
  );
}

function remove(i) {
  keepQuotes(
    app.id,
    quotesOf(app.id).filter((q, n) => n !== i),
  );
  say('');
  hooks.redraw();
  const next = chips.querySelectorAll('button');
  (next[Math.min(i, next.length - 1)] ?? $('text')).focus();
}
