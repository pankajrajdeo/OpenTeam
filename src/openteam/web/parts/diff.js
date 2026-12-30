// What changed in a file, line by line.
import { h } from './element.js';
import { visible } from './words.js';

// With `picks`, each line number is a button, and `lines` of the result says what each row holds.
export function diffView(patch, picks) {
  let [old, now, hunk] = [0, 0, 0];
  const rows = [];
  const lines = [];
  for (const line of String(patch).split('\n')) {
    const at = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
    if (at) { [old, now] = [+at[1], +at[2]]; hunk++; if (rows.length) rows.push(h('tr', { class: 'gap' }, h('td', { colspan: 3 }, '⋯'))); continue; }
    if (/^(diff --git|index |--- |\+\+\+ |new file|deleted file|similarity|old mode|new mode|\\ No newline)/.test(line)) continue;
    if (line.startsWith('=== ')) { hunk++; rows.push(h('tr', { class: 'gap' }, h('td', { colspan: 3 }, line.slice(4)))); continue; }
    if (!line && rows.length === 0) continue;
    const kind = line[0] === '+' ? 'add' : line[0] === '-' ? 'cut' : '';
    const number = (value, own) => h('td', { class: 'n' }, picks && own && value
      ? h('button', { type: 'button', tabindex: lines.length ? '-1' : '0', 'aria-label': kind === 'cut' ? `Removed line ${value}` : `Line ${value}`, 'aria-pressed': 'false' }, String(value))
      : value || '');
    const row = h('tr', { class: kind }, number(kind === 'add' ? '' : old, kind === 'cut'), number(kind === 'cut' ? '' : now, kind !== 'cut'),
      h('td', { class: 'c' }, h('span', { class: 'sr' }, { add: 'Added: ', cut: 'Removed: ' }[kind] ?? ''), visible(line.slice(1)) || ' '));
    rows.push(row);
    if (picks) lines.push({ row, kind, old, now, hunk, text: `${line[0] ?? ' '}${line.slice(1)}` });
    if (kind !== 'add' && old) old++;
    if (kind !== 'cut' && now) now++;
  }
  if (rows.at(-1)?.className === '' && !rows.at(-1).textContent.trim()) { rows.pop(); lines.pop(); }
  const box = h('div', { class: `diff${picks ? ' picking' : ''}`, tabindex: '0', role: 'region', 'aria-label': 'Change' }, h('table', {}, h('tbody', {}, rows)));
  box.lines = lines;
  return box;
}

export const plusMinus = (x) => (x.added || x.removed ? h('span', { class: 'counts' }, x.added ? h('span', { class: 'plus' }, `+${x.added}`) : '', x.removed ? h('span', { class: 'minus' }, `−${x.removed}`) : '') : '');
