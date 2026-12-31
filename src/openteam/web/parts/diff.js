// What changed in a file, line by line.
import { h } from './element.js';
import { count, visible } from './words.js';

// Where a removed and an added line differ, when most of the two is the same: [from, to] in each.
function spot(a, b) {
  let from = 0;
  while (from < a.length && a[from] === b[from]) from++;
  let end = 0;
  while (end < Math.min(a.length, b.length) - from && a.at(-1 - end) === b.at(-1 - end)) end++;
  const same = (from + end) / Math.max(a.length, b.length, 1);
  return same >= 0.4 && same < 1
    ? [
        [from, a.length - end],
        [from, b.length - end],
      ]
    : null;
}

const marked = (text, at) =>
  at && at[1] > at[0]
    ? [visible(text.slice(0, at[0])), h('b', {}, visible(text.slice(at[0], at[1]))), visible(text.slice(at[1]))]
    : visible(text);

// With `picks`, each line number is a button, and `lines` of the result says what each row holds.
export function diffView(patch, picks, name = '') {
  let [old, now, hunk] = [0, 0, 0];
  const rows = [];
  const lines = [];
  const gap = (words) => rows.push(h('tr', { class: 'gap' }, h('td', { colspan: 3 }, words)));
  let head = true; // before the first lines: there "--- " names a file, later it is a removed line
  let pair = []; // the removed lines, then the added ones, that stand together
  const settle = () => {
    const cut = pair.filter((l) => l.kind === 'cut');
    const add = pair.filter((l) => l.kind === 'add');
    if (cut.length === add.length)
      cut.forEach((l, i) => {
        const at = spot(l.text.slice(1), add[i].text.slice(1));
        if (at)
          [l, add[i]].forEach((x, n) =>
            x.cell.replaceChildren(x.cell.firstChild, ...[marked(x.text.slice(1), at[n])].flat()),
          );
      });
    pair = [];
  };
  for (const line of String(patch).split('\n')) {
    const at = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
    if (at) {
      settle();
      head = false;
      const left = +at[2] - Math.max(now, 1);
      [old, now] = [+at[1], +at[2]];
      hunk++;
      if (left > 0) gap(`${count(left, 'line')} not shown`);
      else if (rows.length) gap('⋯');
      continue;
    }
    if (line.startsWith('diff --git')) head = true;
    if (
      /^(diff --git|index |new file|deleted file|similarity|old mode|new mode|\\ No newline)/.test(line) ||
      (head && /^(--- |\+\+\+ )/.test(line))
    )
      continue;
    if (line.startsWith('=== ')) {
      hunk++;
      gap(line.slice(4));
      continue;
    }
    if (!line && !lines.length) continue;
    const kind = line[0] === '+' ? 'add' : line[0] === '-' ? 'cut' : '';
    const number = (value, own) =>
      h(
        'td',
        { class: 'n' },
        picks && own && value
          ? h(
              'button',
              {
                type: 'button',
                tabindex: lines.length ? '-1' : '0',
                'aria-label': kind === 'cut' ? `Removed line ${value}` : `Line ${value}`,
                'aria-pressed': 'false',
              },
              String(value),
            )
          : value || '',
      );
    const cell = h(
      'td',
      { class: 'c' },
      h('span', { class: 'sr' }, { add: 'Added: ', cut: 'Removed: ' }[kind] ?? ''),
      visible(line.slice(1)) || ' ',
    );
    const row = h(
      'tr',
      { class: kind },
      number(kind === 'add' ? '' : old, kind === 'cut'),
      number(kind === 'cut' ? '' : now, kind !== 'cut'),
      cell,
    );
    rows.push(row);
    const one = { row, cell, kind, old, now, hunk, text: `${line[0] ?? ' '}${line.slice(1)}` };
    lines.push(one);
    if (!kind || (kind === 'cut' && pair.at(-1)?.kind === 'add')) settle();
    if (kind) pair.push(one);
    if (kind !== 'add' && old) old++;
    if (kind !== 'cut' && now) now++;
  }
  settle();
  if (rows.at(-1)?.className === '' && !lines.at(-1)?.text.trim()) {
    rows.pop();
    lines.pop();
  }
  const box = h(
    'div',
    {
      class: `diff${picks ? ' picking' : ''}`,
      tabindex: '0',
      role: 'region',
      'aria-label': name ? `Change in ${name}` : 'Change',
      dir: 'ltr',
    },
    h('table', {}, h('tbody', {}, rows)),
  );
  box.lines = lines;
  return box;
}

export const plusMinus = (x) =>
  x.added || x.removed
    ? h(
        'span',
        { class: 'counts' },
        x.added ? h('span', { class: 'plus' }, `+${x.added}`) : '',
        x.removed ? h('span', { class: 'minus' }, `−${x.removed}`) : '',
      )
    : '';
