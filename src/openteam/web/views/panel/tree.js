// The part "Project" of the tab Files: every file of the folder as a tree, with what git says of each. Folders open when pressed and
// load a page at a time; what happens outside shows within a few seconds; the person on this computer can make, rename, move
// (drag) and delete, and take it back. Nothing here reads a file: opening one is the viewer's work (files.js).
import { h, icon } from '../../parts/element.js';
import { button, copied, iconButton, plainButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { search } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { pick } from '../../parts/menu.js';
import { failed, note } from '../../parts/notice.js';
import { count, size, SHOW_FOLDER } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';
import { api } from '../../app/server.js';
import { homeOf } from '../conversation/talk.js';
import { GROUP_ICONS, groupOf, middle } from './file-names.js';
import { editorItems } from './outside.js';
import { moveDialog } from './move.js';
import { upload } from './viewer.js';

const EVERY = 3500; // between two looks for changes made outside
const WAIT = 150;
const MOST_OPEN = 200;
const STATES = {
  modified: ['M', 'Changed'],
  added: ['A', 'Added'],
  untracked: ['U', 'New'],
  conflict: ['C', 'In conflict'],
};
const views = new Map(); // conversation -> its tree, which outlives the panel that shows it
const at = (room) => `/api/rooms/${encodeURIComponent(room)}`;
const dirOf = (path) => path.slice(0, Math.max(0, path.lastIndexOf('/')));
const last = (name) => name.slice(name.lastIndexOf('/') + 1);

export function treeOf(room, hands) {
  if (!views.has(room)) views.set(room, make(room, hands));
  const v = views.get(room);
  v.hands = hands;
  return v;
}

function make(room, hands) {
  const cwd = homeOf(room)?.room.cwd ?? room;
  const here = !app.me?.device; // a phone looks; changing files is done on the computer
  const v = { room, hands, el: h('div', { class: 'tree-view' }) };
  const dirs = new Map(); // folder -> { entries, more, total, stamp, state, error, git }
  const open = new Set(store.read(`tree-open:${cwd}`, Array.isArray, []));
  let focused = ''; // the path of the row that is in the tab order
  let picked = ''; // the row that the person chose: a new file goes beside it; with none chosen, to the top of the project
  let editing = null; // { path, make: 'file' | 'folder' | 'rename', error }
  let found = null; // { words, files } while a name is typed
  let marked = null; // the folder that a drop would go into
  let busyAt = 0;

  /* ---------- the page of the parts ---------- */
  const status = h('p', { class: 'quiet small tree-status', role: 'status' });
  const said = h('div', { class: 'tree-said' });
  const list = h('div', { class: 'tree', role: 'tree', 'aria-label': 'Files of the project' });
  const finder = search('Search file names', 'Find a file', { oninput: (e) => look(e.target.value) });
  const input = finder.querySelector('input');
  const bar = h(
    'div',
    { class: 'tree-bar' },
    finder,
    here ? iconButton('plus', 'New file', () => begin('file'), { class: 'low' }) : '',
    here ? iconButton('folder', 'New folder', () => begin('folder'), { class: 'low' }) : '',
  );
  v.el.append(bar, status, list, said);

  const remember = () => store.write(`tree-open:${cwd}`, [...open].slice(-MOST_OPEN));

  /* ---------- reading ---------- */
  async function read(path, from = 0) {
    const old = dirs.get(path);
    if (!old || !from) dirs.set(path, { ...old, state: old?.entries ? 'ready' : 'loading' });
    try {
      const got = await api(`${at(room)}/tree?${new URLSearchParams({ path, ...(from && { from }) })}`);
      const entries = from && old?.entries ? [...old.entries, ...got.entries] : got.entries;
      dirs.set(path, { ...got, entries, state: 'ready' });
    } catch (error) {
      dirs.set(path, { ...old, state: 'error', error });
      if (error.status === 404 && path) open.delete(path);
    }
    draw();
  }

  async function watch() {
    if (!v.el.isConnected || document.visibilityState !== 'visible' || editing || Date.now() - busyAt < 1000) return;
    const shown = Object.fromEntries([...dirs].filter(([, d]) => d.stamp).map(([p, d]) => [p, d.stamp]));
    if (!Object.keys(shown).length) return;
    try {
      const { changed } = await api(`${at(room)}/tree-watch`, { dirs: shown });
      for (const path of changed) read(path);
    } catch {
      /* the next look tries again */
    }
  }
  setInterval(watch, EVERY);

  /* ---------- what is shown ---------- */
  function rows() {
    if (found)
      return found.files.map((f) => ({
        key: `f ${f.path}`,
        kind: 'file',
        path: f.path,
        name: f.name,
        folder: f.folder,
        depth: 0,
        marks: [],
      }));
    const out = [];
    const walk = (path, depth) => {
      const dir = dirs.get(path);
      if (editing?.make && editing.in === path)
        out.push({ key: 'new', kind: 'new', depth, make: editing.make, error: editing.error, path });
      if (!dir?.entries) {
        if (dir?.state === 'loading') out.push({ key: `wait ${path}`, kind: 'wait', depth });
        return;
      }
      for (const e of dir.entries) {
        const row = { ...e, key: e.path, depth, open: e.kind === 'dir' && open.has(e.path) };
        if (editing?.make === 'rename' && editing.path === e.path)
          Object.assign(row, { rename: true, error: editing.error });
        out.push(row);
        if (row.open) walk(e.path, depth + 1);
      }
      if (dir.more) out.push({ key: `more ${path}`, kind: 'more', path, depth, left: dir.total - dir.entries.length });
      if (!dir.entries.length && !editing) out.push({ key: `none ${path}`, kind: 'none', depth, root: !path });
      if (dir.state === 'error') out.push({ key: `bad ${path}`, kind: 'bad', path, depth, error: dir.error });
    };
    walk('', 0);
    return out;
  }

  function draw() {
    const all = rows();
    const real = all.filter((r) => r.path != null && r.kind !== 'more' && r.kind !== 'new' && r.kind !== 'bad');
    if (!real.some((r) => r.path === focused)) focused = real[0]?.path ?? '';
    const root = dirs.get('');
    status.textContent = found
      ? found.files.length
        ? `${count(found.files.length, 'file')} fit.`
        : `No file fits “${found.words}”.`
      : root?.cut
        ? 'This folder is very large: only the first 50,000 names of a folder are listed.'
        : '';
    status.hidden = !status.textContent;
    list.setAttribute('aria-busy', String(!root || root.state === 'loading'));
    const now = v.hands.current()?.path;
    const held = list.contains(document.activeElement) ? document.activeElement.dataset?.path : null;
    keyed(
      list,
      all.map((r) => ({
        key: r.key,
        sign: JSON.stringify([r, r.path === focused, r.path === now, here]),
        make: () => line(r, r.path === focused, r.path === now),
      })),
    );
    // A row that is made again, because git said something new of it, keeps the focus that it had.
    if (held != null && !list.contains(document.activeElement))
      list.querySelector(`[data-path="${CSS.escape(held)}"]`)?.focus({ preventScroll: true });
    if (root?.state === 'error' && !root.entries) list.replaceChildren(failed(root.error, () => read('')));
  }

  /* ---------- one line ---------- */
  // The indent is set on the element: the page's content policy does not allow a style attribute.
  function line(r, tab, current) {
    const el = one(r, tab, current);
    el.style.paddingInlineStart = `${0.5 + r.depth * 0.9}rem`;
    return el;
  }
  function one(r, tab, current) {
    if (r.kind === 'wait') return h('div', { class: 'tree-line quiet small', role: 'none' }, 'Opening…');
    if (r.kind === 'none')
      return h('div', { class: 'tree-line quiet small', role: 'none' }, r.root ? 'This folder is empty.' : 'Empty');
    if (r.kind === 'bad')
      return h(
        'div',
        { class: 'tree-line', role: 'none' },
        failed(r.error, () => read(r.path)),
      );
    if (r.kind === 'more')
      return h(
        'div',
        { class: 'tree-line', role: 'none' },
        plainButton(
          `Show ${count(Math.min(r.left, 300), 'more name')}`,
          () => read(r.path, dirs.get(r.path).entries.length),
          { class: 'low' },
        ),
      );
    if (r.kind === 'new') return field(r, '', r.make === 'folder' ? 'Name of the new folder' : 'Name of the new file');
    if (r.rename) return field(r, last(r.name), `New name of ${last(r.name)}`);
    const dir = r.kind === 'dir';
    const glyph = dir ? 'folder' : r.kind === 'link' ? 'right' : GROUP_ICONS[groupOf(r.name) ?? 'Other files'];
    const git = STATES[r.status];
    const ignored = r.status === 'ignored';
    const el = h(
      'div',
      {
        class: `tree-row${ignored ? ' ignored' : ''}${dir ? ' dir' : ''}`,
        role: 'treeitem',
        tabindex: tab ? '0' : '-1',
        'data-path': r.path,
        'data-kind': r.kind,
        'aria-level': r.depth + 1,
        'aria-expanded': dir ? String(!!r.open) : null,
        'aria-current': current ? 'true' : null,
        draggable: here && !found ? 'true' : null,
        onclick: (e) => {
          if (e.target.closest('.tree-more')) return;
          focus(r.path);
          activate(r);
        },
        oncontextmenu: (e) => {
          e.preventDefault();
          menu(r, el.querySelector('.tree-more') ?? el);
        },
      },
      dir ? icon('right', 's tree-chev') : h('span', { class: 'tree-chev' }),
      icon(glyph, 's'),
      h(
        'span',
        { class: 'tree-name cut', dir: 'auto', title: r.folder ? `${r.folder}/${r.name}` : r.path },
        r.folder ? [h('b', {}, r.name), h('small', { class: 'quiet' }, ` ${r.folder}`)] : middle(r.name),
      ),
      r.marks?.includes('key') ? [icon('lock', 's quiet'), h('span', { class: 'sr' }, 'Key file')] : '',
      ignored ? h('span', { class: 'sr' }, 'Ignored by git') : '',
      git ? h('span', { class: 'tree-git', 'data-s': r.status, 'aria-hidden': 'true' }, git[0]) : '',
      git ? h('span', { class: 'sr' }, git[1]) : '',
      r.status === 'has changes'
        ? [
            h('span', { class: 'tree-dot', 'aria-hidden': 'true', title: 'Has changes inside' }),
            h('span', { class: 'sr' }, 'Has changes inside'),
          ]
        : '',
      h(
        'button',
        {
          type: 'button',
          class: 'tree-more',
          tabindex: '-1',
          'aria-label': `More for ${r.name}`,
          title: 'More',
          onclick: () => menu(r, el.querySelector('.tree-more')),
        },
        icon('more', 's'),
      ),
    );
    if (here && !found) wire(el, r);
    return el;
  }

  // The field for a new name, in the place where the name will stand.
  function field(r, text, name) {
    const box = h('div', {
      class: 'tree-line tree-new',
      role: 'treeitem',
      'aria-level': (r.depth ?? 0) + 1,
    });
    const typed = h('input', {
      type: 'text',
      class: 'tree-input',
      'aria-label': name,
      value: text,
      autocomplete: 'off',
      spellcheck: 'false',
      maxlength: '255',
    });
    const wrong = h('p', { class: 'error small', role: 'alert', hidden: !r.error }, r.error ?? '');
    let finished = false;
    const done = (go) => {
      if (finished) return;
      finished = true;
      editing = null;
      draw();
      list.querySelector(`[data-path="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
      go?.();
    };
    typed.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Escape') {
        e.preventDefault();
        done();
      }
      if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        submit(r, typed.value.trim(), typed, wrong, done);
      }
    });
    typed.addEventListener('blur', () =>
      setTimeout(() => !finished && !box.contains(document.activeElement) && done(), 150),
    );
    queueMicrotask(() => {
      if (!typed.isConnected) return;
      typed.focus();
      const dot = text.lastIndexOf('.');
      typed.setSelectionRange(0, dot > 0 ? dot : text.length);
    });
    box.append(icon(r.make === 'folder' ? 'folder' : r.make === 'file' ? 'read' : 'compose', 's'), typed, wrong);
    return box;
  }

  async function submit(r, name, typed, wrong, done) {
    if (!name) return done();
    busyAt = Date.now();
    try {
      let result;
      if (r.kind === 'new') result = await api(`${at(room)}/tree-do`, { do: r.make, in: r.path, name });
      else if (name === last(r.name)) return done();
      else result = await api(`${at(room)}/tree-do`, { do: 'rename', path: r.path, name });
      done();
      await read(r.kind === 'new' ? r.path : dirOf(r.path));
      if (r.kind === 'new') {
        focus(result.path);
        if (r.make === 'file') v.hands.open({ room, path: result.path, tree: true });
      } else {
        focus(result.path);
        v.hands.moved(r.path, result.path);
      }
      told(result, r.kind === 'new' ? `Made ${last(result.path)}.` : `Renamed to ${result.name}.`);
    } catch (error) {
      wrong.textContent = error.message;
      wrong.hidden = false;
      typed.setAttribute('aria-invalid', 'true');
      typed.setAttribute('aria-describedby', (wrong.id ||= 'tree-wrong'));
      typed.focus();
    }
  }

  /* ---------- acting ---------- */
  function focus(path, move = true) {
    focused = picked = path;
    draw();
    if (move) list.querySelector(`[data-path="${CSS.escape(path)}"]`)?.focus({ preventScroll: false });
  }

  function activate(r) {
    if (r.kind === 'dir') toggle(r.path);
    else if (r.kind !== 'new') v.hands.open({ room, path: r.path, tree: true, key: r.marks?.includes('key') });
  }

  function toggle(path, on = !open.has(path)) {
    if (on) {
      open.add(path);
      if (!dirs.get(path)?.entries) read(path);
    } else open.delete(path);
    remember();
    draw();
  }

  function begin(kind) {
    const row = rowOf(picked);
    const dir = row?.kind === 'dir' ? row.path : row ? dirOf(row.path) : '';
    editing = { make: kind, in: dir };
    if (dir) toggle(dir, true);
    draw();
  }

  const rowOf = (path) => rows().find((r) => r.path === path && r.kind !== 'new');

  function told(result, words) {
    said.replaceChildren(
      note(
        words,
        result.edit != null
          ? button(
              'Undo',
              async (e) => {
                e.currentTarget.disabled = true;
                try {
                  await api(`${at(room)}/tree-do`, { do: 'undo', edit: result.edit });
                  said.replaceChildren(note('Undone.'));
                  for (const p of dirs.keys()) read(p);
                  v.hands.refreshed();
                } catch (error) {
                  said.replaceChildren(note(`Not undone. ${error.message}`));
                }
              },
              { class: 'low' },
            )
          : '',
      ),
    );
  }

  async function ask(r) {
    let facts = null;
    try {
      facts = await api(`${at(room)}/tree-about?${new URLSearchParams({ path: r.path })}`);
    } catch {
      /* the question is asked without it */
    }
    const name = last(r.name);
    const what = !facts
      ? name
      : facts.kind === 'dir'
        ? `${name} with ${count(facts.files, 'file')}${facts.cut ? ' or more' : ''}${facts.folders ? ` and ${count(facts.folders, 'folder')}` : ''}`
        : name;
    const sure = !facts
      ? 'This cannot be undone if no copy of it was kept.'
      : facts.kept
        ? 'A copy is kept, so you can undo it right after.'
        : `No copy is kept${facts.ignored?.length ? ` of ${facts.ignored.join(', ')}, which git ignores` : ''}, so this cannot be undone.`;
    dialog(
      `Delete ${last(r.name)}?`,
      h(
        'form',
        {
          method: 'dialog',
          onsubmit: async (e) => {
            e.preventDefault();
            const bad = e.currentTarget.querySelector('.error');
            busyAt = Date.now();
            try {
              const result = await api(`${at(room)}/tree-do`, { do: 'delete', path: r.path });
              close();
              open.delete(r.path);
              await read(dirOf(r.path));
              v.hands.moved(r.path, null);
              told(
                result,
                result.left
                  ? `A part of ${name} could not be deleted: it is protected or in use. The rest is gone.`
                  : `Deleted ${name}.`,
              );
            } catch (error) {
              bad.textContent = error.message;
              bad.hidden = false;
            }
          },
        },
        h(
          'p',
          {},
          `${what}${facts?.size ? ` (${size(facts.size)})` : ''} will be deleted from the folder of the project. ${sure}`,
        ),
        h('p', { class: 'error', role: 'alert', hidden: true }),
        h(
          'div',
          { class: 'acts' },
          cancel(),
          h(
            'button',
            { type: 'submit', class: 'b main bad' },
            facts?.kind === 'dir' ? 'Delete the folder' : 'Delete the file',
          ),
        ),
      ),
    );
  }

  function menu(r, anchor) {
    const dir = r.kind === 'dir';
    const target = { room, path: r.path, tree: true, key: r.marks?.includes('key') };
    pick(
      anchor,
      `More for ${r.name}`,
      [
        ...(dir
          ? [{ title: open.has(r.path) ? 'Close' : 'Open', icon: 'folder', act: () => toggle(r.path) }]
          : [{ title: 'Open', icon: 'read', act: () => activate(r) }]),
        ...(here && !found
          ? [
              {
                title: 'New file…',
                icon: 'plus',
                act: () => {
                  focus(r.path, false);
                  begin('file');
                },
              },
              {
                title: 'New folder…',
                icon: 'folder',
                act: () => {
                  focus(r.path, false);
                  begin('folder');
                },
              },
              { line: true },
              { title: 'Rename', icon: 'edit', keys: 'F2', act: () => rename(r) },
              { title: 'Move to…', icon: 'folder', act: () => moveDialog(at(room), r, (into) => moveTo(r.path, into)) },
              { title: 'Delete…', icon: 'trash', bad: true, act: () => ask(r) },
              { line: true },
            ]
          : []),
        ...(here ? editorItems(target, dir ? 'folder' : 'file') : []),
        { title: 'Copy path', icon: 'copy', act: () => copied(r.path) },
        { title: 'Copy full path', icon: 'copy', act: () => copied(`${cwd}/${r.path}`) },
        ...(here && !dir
          ? [
              {
                title: SHOW_FOLDER,
                icon: 'folder',
                act: () => api('/api/open', { what: 'finder', room, path: r.path, tree: 1, secret: 1 }).catch(() => {}),
              },
            ]
          : []),
      ].filter((item) => item.line || item.title),
    );
  }

  function rename(r) {
    editing = { make: 'rename', path: r.path };
    draw();
  }

  /* ---------- the keys of a tree ---------- */
  list.addEventListener('keydown', (e) => {
    const rowsNow = [...list.querySelectorAll('[role=treeitem]')];
    const el = e.target.closest('[role=treeitem]');
    if (!el || e.altKey || e.ctrlKey || e.metaKey) return;
    const r = rowOf(el.dataset.path) ??
      found?.files.find((f) => f.path === el.dataset.path) ?? {
        path: el.dataset.path,
        kind: el.dataset.kind,
        name: last(el.dataset.path),
        marks: [],
      };
    const i = rowsNow.indexOf(el);
    const go = (to) => to && (e.preventDefault(), focus(to.dataset.path));
    const keys = {
      ArrowDown: () => go(rowsNow[i + 1]),
      ArrowUp: () => go(rowsNow[i - 1]),
      Home: () => go(rowsNow[0]),
      End: () => go(rowsNow.at(-1)),
      ArrowRight: () => {
        if (r.kind !== 'dir') return;
        e.preventDefault();
        if (!open.has(r.path)) toggle(r.path, true);
        else go(rowsNow[i + 1]?.getAttribute('aria-level') > el.getAttribute('aria-level') ? rowsNow[i + 1] : null);
      },
      ArrowLeft: () => {
        if (r.kind === 'dir' && open.has(r.path)) {
          e.preventDefault();
          toggle(r.path, false);
        } else go(rowsNow.slice(0, i).findLast((x) => +x.getAttribute('aria-level') < +el.getAttribute('aria-level')));
      },
      Enter: () => (e.preventDefault(), activate(r)),
      ' ': () => (e.preventDefault(), activate(r)),
      F2: () => here && !found && (e.preventDefault(), rename(r)),
      Delete: () => here && !found && (e.preventDefault(), ask(r)),
      ContextMenu: () => (e.preventDefault(), menu(r, el.querySelector('.tree-more'))),
      F10: () => e.shiftKey && (e.preventDefault(), menu(r, el.querySelector('.tree-more'))),
    };
    if (keys[e.key]) keys[e.key]();
    else if (e.key.length === 1 && /\S/.test(e.key)) {
      // The first letters of a name, typed one after the other, go to it.
      clearTimeout(v.typing);
      v.typed = (v.typed ?? '') + e.key.toLowerCase();
      v.typing = setTimeout(() => (v.typed = ''), 800);
      const to = [...rowsNow.slice(i + (v.typed.length > 1 ? 0 : 1)), ...rowsNow.slice(0, i + 1)].find((x) =>
        last(x.dataset.path).toLowerCase().startsWith(v.typed),
      );
      go(to);
    }
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      list.querySelector('[role=treeitem]')?.focus();
    }
    if (e.key === 'Enter' && found?.files[0]) {
      e.preventDefault();
      v.hands.open({ room, path: found.files[0].path, tree: true });
    }
    if (e.key === 'Escape' && input.value) {
      e.preventDefault();
      e.stopPropagation();
      input.value = '';
      look('');
    }
  });

  /* ---------- names ---------- */
  let due = 0;
  let asked = 0;
  function look(words) {
    clearTimeout(due);
    const typed = words.trim();
    if (!typed) {
      found = null;
      asked++;
      draw();
      return;
    }
    due = setTimeout(async () => {
      const mine = ++asked;
      try {
        const got = await api(`${at(room)}/quick?${new URLSearchParams({ q: typed })}`);
        if (mine !== asked) return;
        found = { words: typed, files: got.files };
      } catch (error) {
        if (mine !== asked) return;
        found = { words: typed, files: [] };
        status.textContent = error.message;
      }
      draw();
    }, WAIT);
  }

  /* ---------- drag and drop ---------- */
  const SAME = 'application/x-openteam-file';
  function wire(el, r) {
    el.addEventListener('dragstart', (e) => {
      e.dataTransfer.setData(SAME, JSON.stringify({ room, path: r.path }));
      e.dataTransfer.setData('text/plain', r.path);
      e.dataTransfer.effectAllowed = 'copyMove';
    });
    const into = r.kind === 'dir' ? r.path : dirOf(r.path);
    el.addEventListener('dragover', (e) => {
      if (!ours(e)) return;
      e.preventDefault();
      e.stopPropagation();
      e.dataTransfer.dropEffect = e.dataTransfer.types.includes(SAME) ? 'move' : 'copy';
      if (marked !== into) {
        marked = into;
        mark();
      }
    });
    el.addEventListener('drop', (e) => {
      if (!ours(e)) return;
      e.preventDefault();
      e.stopPropagation();
      dropped(e, into);
    });
  }
  const ours = (e) => here && !found && [...(e.dataTransfer?.types ?? [])].some((t) => t === SAME || t === 'Files');
  const mark = () => {
    for (const el of list.querySelectorAll('.tree-row.dir'))
      el.classList.toggle('drop', marked !== null && el.dataset.path === marked);
    list.classList.toggle('drop', marked === '');
  };
  list.addEventListener('dragover', (e) => {
    if (!ours(e)) return;
    e.preventDefault();
    marked = '';
    mark();
  });
  list.addEventListener('dragleave', (e) => {
    if (!list.contains(e.relatedTarget)) {
      marked = null;
      mark();
    }
  });
  list.addEventListener('drop', (e) => {
    if (ours(e)) {
      e.preventDefault();
      dropped(e, '');
    }
  });

  async function moveTo(from, into) {
    busyAt = Date.now();
    const result = await api(`${at(room)}/tree-do`, { do: 'move', path: from, to: into });
    if (into) toggle(into, true);
    await Promise.all([read(dirOf(from)), read(into)]);
    v.hands.moved(from, result.path);
    told(result, `Moved ${last(result.path)} into ${into || 'the project folder'}.`);
  }

  async function dropped(e, into) {
    marked = null;
    mark();
    busyAt = Date.now();
    try {
      const mine = e.dataTransfer.getData(SAME);
      if (mine) {
        const from = JSON.parse(mine).path;
        if (JSON.parse(mine).room !== room || dirOf(from) === into) return;
        await moveTo(from, into);
        return;
      }
      const files = [...e.dataTransfer.files];
      let done = null;
      for (const file of files) {
        const sent = await upload(file);
        done = await api(`${at(room)}/tree-do`, { do: 'bring', in: into, file: sent.id });
      }
      if (into) toggle(into, true);
      await read(into);
      if (done) told(done, files.length === 1 ? `Added ${last(done.path)}.` : `Added ${count(files.length, 'file')}.`);
    } catch (error) {
      said.replaceChildren(failed(error));
    }
  }

  v.refresh = () => {
    for (const p of dirs.keys()) read(p);
  };
  v.draw = draw;
  v.focusFilter = () => input.focus();
  v.show = (path) => {
    // Opens the folders above a file, so that its row can be seen.
    const parts = path.split('/').slice(0, -1);
    parts.forEach((_, i) => {
      const p = parts.slice(0, i + 1).join('/');
      open.add(p);
      if (!dirs.get(p)?.entries) read(p);
    });
    focused = picked = path;
    remember();
    draw();
    list.querySelector(`[data-path="${CSS.escape(path)}"]`)?.scrollIntoView({ block: 'nearest' });
  };
  list.addEventListener('scroll', () => (v.scrolled = list.scrollTop), { passive: true });
  read('');
  for (const p of open) read(p);
  return v;
}

// Put the tree where it is shown, at the place where it was read.
export function attach(v, into) {
  into.append(v.el);
  v.draw();
  v.el.querySelector('.tree').scrollTop = v.scrolled ?? 0;
}
