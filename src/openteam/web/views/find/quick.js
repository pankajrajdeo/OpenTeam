// Cmd P (Ctrl P): open any file of the project by a part of its name or path, or `name:12` at a line. Files opened lately come first.
// The Cmd K list jumps between conversations; this one is for the files of the conversation that is open.
import { h, icon } from '../../parts/element.js';
import { count } from '../../parts/words.js';
import { dialogOpen } from '../../parts/dialog.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { GROUP_ICONS, groupOf, middle } from '../panel/file-names.js';
import { workRoom } from '../panel/changed.js';
import { openFile } from '../panel/files.js';
import { recent } from '../panel/recent.js';

const WAIT = 90;
let box;
let input;
let list;
let said;
let room = null;
let items = [];
let chosen = -1;
let due = 0;
let asked = 0;

function draw(typed, why) {
  list.replaceChildren(
    ...items.map((f, i) =>
      h(
        'div',
        {
          role: 'option',
          id: `quick-${i}`,
          class: 'go',
          'aria-selected': String(i === chosen),
          onclick: () => take(f),
          onpointermove: () => chosen !== i && ((chosen = i), mark()),
        },
        icon(GROUP_ICONS[groupOf(f.name) ?? 'Other files'], 's'),
        h(
          'span',
          { class: 'what' },
          h('span', { class: 'cut', dir: 'auto', title: f.name }, middle(f.name)),
          h(
            'small',
            { class: 'cut', dir: 'auto' },
            [f.folder, f.line ? `line ${f.line}` : '', f.why === 'changed' ? 'changed' : '']
              .filter(Boolean)
              .join(' · '),
          ),
        ),
      ),
    ),
  );
  list.hidden = !items.length;
  said.textContent = items.length
    ? ''
    : (why ??
      (typed ? `No file fits “${typed}”.` : 'Nothing was opened here yet and nothing has changed. Type a name.'));
  said.hidden = !said.textContent;
  mark();
  box.querySelector('.sr[role=status]').textContent = items.length ? count(items.length, 'file') : '';
}

function mark() {
  items.forEach((_, i) => document.getElementById(`quick-${i}`)?.setAttribute('aria-selected', String(i === chosen)));
  if (chosen >= 0) input.setAttribute('aria-activedescendant', `quick-${chosen}`);
  else input.removeAttribute('aria-activedescendant');
  document.getElementById(`quick-${chosen}`)?.scrollIntoView({ block: 'nearest' });
}

async function look() {
  const typed = input.value.trim();
  const mine = ++asked;
  const cwd = app.talk?.rooms.find((r) => r.room.id === room)?.room.cwd;
  try {
    const got = await api(
      `/api/rooms/${encodeURIComponent(room)}/quick?${new URLSearchParams({ q: typed, recent: JSON.stringify(recent(cwd)) })}`,
    );
    if (mine !== asked) return;
    items = got.files;
    chosen = items.length ? 0 : -1;
    draw(typed);
  } catch (error) {
    if (mine !== asked) return;
    items = [];
    draw(typed, error.message);
  }
}

function take(f) {
  if (!f) return;
  box.close();
  document.activeElement?.blur();
  openFile({ room, path: f.path, line: f.line, tree: true });
}

function build() {
  input = h('input', {
    type: 'text',
    role: 'combobox',
    'aria-label': 'Open a file by name',
    'aria-expanded': 'true',
    'aria-controls': 'quick-list',
    'aria-autocomplete': 'list',
    placeholder: 'Open a file by name',
    autocomplete: 'off',
    spellcheck: 'false',
    enterkeyhint: 'go',
  });
  list = h('div', { id: 'quick-list', role: 'listbox', 'aria-label': 'Files that fit' });
  said = h('p', { class: 'quiet', role: 'status' });
  box = h(
    'dialog',
    { class: 'palette', 'aria-label': 'Open a file' },
    h('div', { class: 'with-i' }, icon('search', 's'), input),
    list,
    said,
    h('p', { class: 'sr', role: 'status' }),
    h('p', { class: 'foot quiet', 'aria-hidden': 'true' }, '↑↓ choose · ↵ open · name:12 opens at line 12 · Esc close'),
  );
  input.addEventListener('input', () => {
    clearTimeout(due);
    due = setTimeout(look, WAIT);
  });
  box.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step && items.length) {
      e.preventDefault();
      chosen = (chosen + step + items.length) % items.length;
      mark();
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      take(items[chosen]);
    }
  });
  box.addEventListener('click', (e) => e.target === box && box.close());
  box.addEventListener('close', () => clearTimeout(due));
  document.body.append(box);
}

export function quickOpen() {
  room = workRoom()?.room.id;
  if (!room) return false;
  if (!box) build();
  if (dialogOpen() || document.querySelector('dialog[open]:not(.palette)')) return true;
  document.querySelectorAll(':popover-open').forEach((p) => p.hidePopover());
  input.value = '';
  items = [];
  chosen = -1;
  box.showModal();
  look();
  return true;
}

document.addEventListener('keydown', (e) => {
  if (
    e.code !== 'KeyP' ||
    !(e.metaKey || e.ctrlKey) ||
    e.shiftKey ||
    e.altKey ||
    !app.me ||
    document.getElementById('app').hidden
  )
    return;
  if (box?.open) {
    e.preventDefault();
    box.close();
    return;
  }
  if (app.view === 'talk' && quickOpen()) e.preventDefault();
});
