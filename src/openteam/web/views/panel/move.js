// "Move to…" in the menu of a row: the way to move a file or folder without dragging. A dialog that walks the folders of the
// project, one level at a time, with a filter for the level; "Move here" is the one filled button.
import { h, icon } from '../../parts/element.js';
import { mainButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { search } from '../../parts/field.js';
import { api } from '../../app/server.js';

const PAGES = 8;
const dirOf = (path) => path.slice(0, Math.max(0, path.lastIndexOf('/')));

// `row` is the file or folder, `go(into)` makes the move and throws what the server says.
export function moveDialog(base, row, go) {
  let at = '';
  let folders = [];
  let words = '';
  let loading = true;
  const name = row.name.slice(row.name.lastIndexOf('/') + 1);
  const where = h('p', { class: 'cut', dir: 'auto' });
  const filter = search('Filter folders', 'Filter folders', {
    oninput: (e) => {
      words = e.target.value.trim().toLowerCase();
      draw();
    },
    onkeydown: (e) => {
      // Enter goes into the first folder that fits: type a few letters, Enter, and again, then "Move here".
      const first = fits()[0];
      if (e.key === 'Enter' && first && !e.isComposing) {
        e.preventDefault();
        enter(first.path);
      }
    },
  });
  const list = h('div', { class: 'move-list', role: 'list', 'aria-label': 'Folders' });
  const wrong = h('p', { class: 'error', role: 'alert', hidden: true });
  const here = mainButton('Move here', async () => {
    here.disabled = true;
    try {
      await go(at);
      close();
    } catch (error) {
      wrong.textContent = error.message;
      wrong.hidden = false;
      here.disabled = false;
    }
  });
  const status = h('p', { class: 'quiet small', role: 'status' });

  const fits = () => folders.filter((f) => f.path !== row.path && f.path.toLowerCase().includes(words));

  async function enter(path) {
    at = path;
    words = '';
    filter.querySelector('input').value = '';
    loading = true;
    wrong.hidden = true;
    draw();
    const found = [];
    try {
      for (let from = 0, i = 0; i < PAGES; i++) {
        const got = await api(`${base}/tree?${new URLSearchParams({ path, ...(from && { from }) })}`);
        found.push(...got.entries.filter((e) => e.kind === 'dir'));
        if (!got.more) break;
        from += got.entries.length;
      }
      if (at === path) folders = found;
    } catch (error) {
      if (at === path) {
        folders = [];
        wrong.textContent = error.message;
        wrong.hidden = false;
      }
    }
    loading = false;
    draw();
    // On a touch screen the keyboard would cover the list, so the focus goes there only with a mouse.
    if (matchMedia('(pointer: fine)').matches) filter.querySelector('input').focus({ preventScroll: true });
  }
  function draw() {
    const inside = row.kind === 'dir' && (at === row.path || at.startsWith(`${row.path}/`));
    const same = at === dirOf(row.path);
    where.textContent = at || 'The project folder';
    where.classList.toggle('mono', !!at); // a path is set in the code face, the words are not
    const shown = fits();
    list.replaceChildren(
      ...(at
        ? [
            h(
              'button',
              { type: 'button', class: 'b plain move-row', onclick: () => enter(dirOf(at)) },
              icon('back', 's'),
              h('span', {}, `Up to ${dirOf(at) || 'the project folder'}`),
            ),
          ]
        : []),
      ...shown.map((f) =>
        h(
          'button',
          { type: 'button', class: 'b plain move-row', onclick: () => enter(f.path) },
          icon('folder', 's'),
          h('span', { class: 'cut', dir: 'auto' }, f.path.slice(at ? at.length + 1 : 0)),
          icon('right', 's quiet'),
        ),
      ),
    );
    status.textContent = loading
      ? 'Loading folders…'
      : inside
        ? `${name} cannot go into itself.`
        : same
          ? `${name} is in this folder already.`
          : shown.length || !folders.length
            ? folders.length
              ? ''
              : 'No folders in here.'
            : `No folder fits “${words}”.`;
    here.disabled = loading || inside || same;
  }
  dialog(
    `Move ${name} to…`,
    h('div', { class: 'move' }, where, filter, list, status, wrong),
    h('div', { class: 'acts' }, cancel(), here),
  );
  enter('');
}
