// A table of a file: sorted by a column, searched, sheet by sheet, and more rows on demand.
import { h } from '../../parts/element.js';
import { button, busy } from '../../parts/button.js';
import { search as searchField } from '../../parts/field.js';
import { tabs as tabRow } from '../../parts/tabs.js';
import { count } from '../../parts/words.js';
import { api } from '../../app/server.js';

const collate = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
const amount = (value) => {
  const n = parseFloat(value.replace(/[,%\s]/g, ''));
  return Number.isNaN(n) ? null : n;
};

export function table(view, first) {
  let data = first;
  let sort = null;
  let find = '';
  const { body } = view;
  body.classList.add('table-body');
  // What "Copy the text" takes: the rows that are loaded, in the order of the file.
  view.rows = () => ({ header: data.header, rows: data.rows, total: data.total });
  const finder = searchField('Find in the table', 'Find in the table');
  const search = finder.querySelector('input');
  const status = h('p', { class: 'quiet small', role: 'status' });
  const more = button('Show more rows', () => busy(more, append), { class: 'low' });
  const tabs = h('div', { class: 'sheets' });
  const scroller = h('div', {
    class: 'grid',
    tabindex: '0',
    role: 'region',
    id: 'table-grid',
    'aria-label': `Table in ${view.name}`,
  });

  const rowsNow = () => {
    let order = data.rows.map((row, i) => [row, i]);
    if (find) order = order.filter(([row]) => row.some((v) => v.toLowerCase().includes(find)));
    if (sort) {
      const [n, way] = sort;
      const number = data.types[n] === 'number';
      order.sort(([a], [b]) => {
        const x = number ? amount(a[n] ?? '') : a[n] || null;
        const y = number ? amount(b[n] ?? '') : b[n] || null;
        if (x === null || y === null) return (x === null) - (y === null); // empty cells stay at the end
        return way * (number ? x - y : collate.compare(x, y));
      });
    }
    return order;
  };

  const drawn = () => {
    const spans = new Map();
    const covered = new Set();
    if (!find && !sort) {
      for (const [r, c, down, across] of data.spans ?? []) {
        spans.set(`${r} ${c}`, [down, across]);
        for (let y = r; y < r + down; y++)
          for (let x = c; x < c + across; x++) if (y !== r || x !== c) covered.add(`${y} ${x}`);
      }
    }
    const align = (n) => (data.types[n] === 'number' ? 'num' : null);
    const head = h(
      'tr',
      {},
      h('th', { class: 'row-no', scope: 'col' }, h('span', { class: 'sr' }, 'Row')),
      data.header.map((title, n) => {
        const way = sort?.[0] === n ? sort[1] : 0;
        return h(
          'th',
          { scope: 'col', class: align(n), 'aria-sort': way ? (way > 0 ? 'ascending' : 'descending') : null },
          data.spans?.length
            ? title
            : h(
                'button',
                {
                  type: 'button',
                  title: 'Sort by this column',
                  onclick: () => {
                    sort = way === 0 ? [n, 1] : way > 0 ? [n, -1] : null;
                    const left = scroller.scrollLeft;
                    drawn();
                    scroller.scrollLeft = left;
                    scroller.querySelectorAll('thead th button')[n]?.focus({ preventScroll: true });
                  },
                },
                h('span', {}, title || ' '),
                h('i', { 'aria-hidden': 'true' }, way > 0 ? '↑' : way < 0 ? '↓' : ''),
              ),
        );
      }),
    );
    const order = rowsNow();
    const number = data.first ?? data.from + 1;
    scroller.replaceChildren(
      h(
        'table',
        {},
        h('thead', {}, head),
        h(
          'tbody',
          {},
          order.map(([row, i]) =>
            h(
              'tr',
              {},
              h('th', { class: 'row-no', scope: 'row' }, number + i),
              data.header.map((_, n) => {
                if (covered.has(`${i} ${n}`)) return null;
                const span = spans.get(`${i} ${n}`);
                const value = row[n] ?? '';
                // Only long text wraps; a gene name or a date is not broken in the middle.
                return h(
                  'td',
                  { class: value.length > 40 ? 'long' : align(n), dir: 'auto', rowspan: span?.[0], colspan: span?.[1] },
                  value,
                );
              }),
            ),
          ),
        ),
      ),
    );
    const total = data.counted ? data.total.toLocaleString() : `more than ${data.total.toLocaleString()}`;
    const loaded = data.rows.length;
    status.textContent = [
      find
        ? `${order.length.toLocaleString()} of ${loaded.toLocaleString()} loaded rows match`
        : loaded < data.total
          ? `${loaded.toLocaleString()} of ${total} rows`
          : `${total} ${data.total === 1 ? 'row' : 'rows'}`,
      `${count(data.header.length, 'column')}${data.columns_cut ? ' (the first 200 are shown)' : ''}`,
      sort && loaded < data.total ? 'sorted within the loaded rows' : '',
    ]
      .filter(Boolean)
      .join(', ');
    more.hidden = data.from + loaded >= data.total;
    if (!data.rows.length) scroller.append(h('p', { class: 'viewer-state' }, 'There are no rows under the header.'));
  };

  const sheetTabs = () => {
    if (!(data.sheets?.length > 1)) return;
    const held = tabs.contains(document.activeElement);
    tabs.replaceChildren(
      tabRow(
        'Sheets',
        data.sheets.map((words, i) => ({ id: `sheet-${i}`, words })),
        `sheet-${data.sheet}`,
        (id) => open(Number(id.slice(6))),
        'table-grid',
      ),
    );
    if (held) tabs.querySelector('[aria-selected="true"]').focus();
  };

  let asked = 0;
  async function open(sheet) {
    const mine = ++asked;
    status.textContent = 'Opening the sheet…';
    try {
      const next = await api(view.where.preview({ sheet }));
      if (mine !== asked) return;
      data = next;
      sort = null;
      sheetTabs();
      drawn();
      scroller.scrollTo(0, 0);
    } catch (error) {
      status.textContent = error.message;
    }
  }
  async function append() {
    const mine = ++asked;
    try {
      const next = await api(view.where.preview({ sheet: data.sheet ?? 0, from: data.from + data.rows.length }));
      if (mine === asked && next.rows) {
        const shift = data.rows.length;
        const top = scroller.scrollTop;
        data = {
          ...data,
          rows: [...data.rows, ...next.rows],
          spans: [...(data.spans ?? []), ...(next.spans ?? []).map(([r, ...rest]) => [r + shift, ...rest])],
        };
        drawn();
        scroller.scrollTop = top;
      }
    } catch (error) {
      status.textContent = error.message;
    }
  }
  let wait = 0;
  search.addEventListener('input', () => {
    clearTimeout(wait);
    wait = setTimeout(() => {
      find = search.value.trim().toLowerCase();
      drawn();
    }, 150);
  });
  search.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && search.value) {
      e.preventDefault();
      search.value = '';
      find = '';
      drawn();
    }
  });

  if (!data.header.length) {
    body.append(
      h('p', { class: 'viewer-state' }, data.sheets ? 'This sheet is empty.' : 'This table is empty.'),
      data.sheets?.length > 1 ? tabs : '',
    );
    sheetTabs();
    return;
  }
  body.append(h('div', { class: 'table-bar' }, finder, status, more), scroller, data.sheets?.length > 1 ? tabs : '');
  sheetTabs();
  drawn();
}
