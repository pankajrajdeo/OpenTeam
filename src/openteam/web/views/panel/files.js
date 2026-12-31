// The tab "Files": the documents, tables, pictures and pages that a conversation brought or made, and the one that is open.
// Any other file of the project, such as one that an answer names, opens in the same place.
import { $, h, icon } from '../../parts/element.js';
import { button, copied, iconButton } from '../../parts/button.js';
import { diagram, onLarge } from '../../parts/diagram.js';
import { search } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { pick } from '../../parts/menu.js';
import { failed, note } from '../../parts/notice.js';
import { label, when, size } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { api } from '../../app/server.js';
import { homeOf, rooms } from '../conversation/talk.js';
import { blank } from './blank.js';
import { changed, workRoom } from './changed.js';
import { GROUP_ICONS, addresses, groupOf, kindName, opensHere, shownName } from './file-names.js';
import { SHOW } from './kinds.js';

let whole = false; // the full window stays while one goes from file to file

export const idOf = (t) => (t.id ? panelId('stored', t.id) : panelId('file', t.room, t.path, t.line));
const same = (a, b) =>
  a && b
    ? a.id || b.id
      ? String(a.id) === String(b.id)
      : a.path === b.path && homeOf(a.room)?.room.cwd === homeOf(b.room)?.room.cwd
    : a === b;
const nameOf = (t) => (t.path ? t.path.split('/').pop() : t.name ? shownName(t) : 'File');

// What was sent, shown or written, each once, the newest of a group first.
export function allFiles() {
  const out = new Map();
  const put = (one) => {
    const key = one.target.id ? `s${one.target.id}` : `${homeOf(one.target.room)?.room.cwd}/${one.target.path}`;
    if (!out.has(key) || out.get(key).at < one.at) out.set(key, one);
  };
  const stored = (f, who, at) =>
    put({ target: f, name: shownName(f), group: groupOf(shownName(f)) ?? 'Other files', who, at });
  const written = (room, path, who, at) => {
    const group = groupOf(path);
    if (group) put({ target: { room, path }, name: path.split('/').pop(), group, who, at });
  };
  for (const r of rooms()) {
    for (const m of r.messages) for (const f of m.files ?? []) stored(f, m.sender, m.at);
    for (const s of r.steps ?? []) {
      if (s.file) stored(s.file, s.seat, s.ended ?? s.started);
      if (s.kind === 'edit' && s.state === 'done') written(r.room.id, s.title, s.seat, s.ended ?? s.started);
    }
  }
  const work = workRoom()?.room.id;
  for (const f of changed(work).found?.files ?? [])
    if (!f.gone && ![...out.values()].some((x) => x.target.path === f.name)) written(work, f.name, null, 0);
  const order = Object.keys(GROUP_ICONS);
  return [...out.values()].sort(
    (a, b) => order.indexOf(a.group) - order.indexOf(b.group) || b.at - a.at || a.name.localeCompare(b.name),
  );
}

// Who brought or made it, where that is known. A file that only git knows of has no second line.
const about = (f) => (f.who === 'human' ? 'You added it' : f.who ? [`${label(f.who)}, `, when(f.at)] : null);

/* ---------- one file ---------- */

// The last step that wrote this file, so that a file that changes while it is open says so.
const lastEdit = (t) =>
  t.path
    ? rooms()
        .filter((r) => r.room.cwd === homeOf(t.room)?.room.cwd)
        .flatMap((r) => r.steps ?? [])
        .filter((s) => s.kind === 'edit' && s.state === 'done' && s.title === t.path)
        .sort((a, b) => a.id - b.id)
        .at(-1)
    : null;

function showFile(target, siblings, back) {
  const name = nameOf(target);
  const where = addresses(target);
  const box = h('section', { class: `viewer${whole ? ' whole' : ''}`, 'aria-label': name });
  const meta = h('p', { class: 'quiet small cut' }, [kindName(name), size(target.size)].filter(Boolean).join(', '));
  const extra = h('span', { class: 'extra' });
  const bar = h('div', { class: 'loose' });
  const body = h('div', { class: 'viewer-body', id: 'viewer-body' });
  const download = h(
    'a',
    {
      class: 'b plain only low',
      href: where.download,
      download: name,
      'aria-label': `Download ${name}`,
      title: 'Download',
    },
    icon('save'),
  );
  const at = siblings.findIndex((f) => same(f.target, target));
  const step = (by, glyph, words) =>
    iconButton(glyph, words, () => openFile(siblings[at + by].target, by < 0 ? '.go-before' : '.go-next'), {
      class: `low ${by < 0 ? 'go-before' : 'go-next'}`,
      disabled: !siblings[at + by],
    });
  const fill = (on) => {
    whole = on;
    box.classList.toggle('whole', on);
    full.hidden = !on;
    (on ? full : more).focus();
  };
  const full = iconButton('narrow', 'Leave the full window', () => fill(false), { class: 'low full-toggle' });
  full.hidden = !whole;
  let held = false;
  const link = () => {
    const to = new URL(location.href);
    const at = new URLSearchParams(to.hash.slice(1));
    at.set('panel', idOf(target));
    to.hash = at;
    return to.href;
  };
  const more = iconButton(
    'more',
    `More for ${name}`,
    () =>
      pick(more, `More for ${name}`, [
        ...(whole ? [] : [{ title: 'Fill the window', icon: 'wider', act: () => fill(true) }]),
        {
          title: 'Open in a new tab',
          icon: 'web',
          off: held || !box.tab,
          about: box.tab || held ? '' : 'Only pictures and PDF',
          act: () => open(where.raw, '_blank', 'noopener'),
        },
        ...(app.me?.opens
          ? [
              ...(opensHere(name)
                ? [
                    {
                      title: 'Open',
                      icon: 'read',
                      about: 'In its program on this computer',
                      act: () => outside('open'),
                    },
                  ]
                : []),
              { title: 'Show in Finder', icon: 'folder', act: () => outside('finder') },
            ]
          : []),
        {
          title: 'Copy link',
          icon: 'copy',
          about: 'It opens on this computer, or on a phone that is paired',
          act: () => copy(link(), 'The link is copied.'),
        },
        ...(target.path
          ? [{ title: 'Copy path', icon: 'copy', act: () => copy(target.path, 'The path is copied.') }]
          : []),
      ]),
    { class: 'low', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  const copy = async (text, words) => say((await copied(text)) ? words : `It could not be copied: ${text}`);
  const outside = async (what) => {
    try {
      await api('/api/open', { what, ...(target.id ? { file: target.id } : { room: target.room, path: target.path }) });
    } catch (error) {
      say(error.message);
    }
  };
  const say = (words) => {
    $('announce').textContent = words;
    meta.textContent = words;
  };
  box.append(
    h(
      'header',
      { class: 'viewer-bar' },
      back ?? '',
      h(
        'div',
        { class: 'viewer-name' },
        h('h2', { class: 'cut', title: target.path ?? name, dir: 'auto' }, name),
        meta,
      ),
      extra,
      h(
        'span',
        { class: 'group' },
        back && siblings.length > 1 && at >= 0 ? [step(-1, 'back', 'File before'), step(1, 'right', 'Next file')] : '',
        download,
        full,
        more,
      ),
    ),
    bar,
    body,
  );
  const told = [];
  const tell = (words) => {
    told.push(words);
    bar.replaceChildren(h('p', { class: 'viewer-note' }, told.join(' ')));
  };
  const view = { target, where, name, body, extra, tell, open: openFile };
  let edit = null;

  const load = async () => {
    edit = lastEdit(target)?.id ?? null;
    body.className = 'viewer-body';
    body.removeAttribute('tabindex');
    body.replaceChildren(h('p', { class: 'viewer-state', role: 'status' }, 'Opening…'));
    extra.replaceChildren();
    told.length = 0;
    bar.replaceChildren();
    download.hidden = false;
    try {
      const data = await api(where.preview({}));
      meta.textContent = [kindName(data.name), size(data.size)].filter(Boolean).join(', ');
      held = !!data.held;
      box.tab = ['image', 'pdf'].includes(data.kind);
      if (data.masked) tell('Parts that look like passwords or keys are hidden here.');
      if (held) {
        download.hidden = true;
        tell('This file cannot be downloaded from the page. Open it in its folder on your computer.');
      }
      if (data.cut) tell('Only the beginning is shown. Download the file to see all of it.');
      body.replaceChildren();
      (SHOW[data.kind] ?? SHOW.none)(view, data);
    } catch (error) {
      if (error.status === 404 && target.path)
        error.message = 'This file is not in the folder. It may have been renamed or deleted.';
      download.hidden = !target.id; // a file of the folder that is refused is refused as a download too
      body.replaceChildren(h('div', { class: 'viewer-state' }, failed(error, load)));
    }
  };
  load();
  // Somebody wrote the file while it is open. It is not changed under the eyes of the person.
  box.look = () => {
    const now = lastEdit(target);
    if (!now || now.id === edit) return;
    edit = now.id;
    bar.replaceChildren(
      note(`${label(now.seat)} changed this file.`, button('Show the new one', load, { class: 'low' })),
    );
  };
  return box;
}

/* ---------- the list, with the open file beside it ---------- */

let target = null; // the file that is open
let from = false; // it was opened from another tab, and "back" leads there
let find = '';
const narrow = () => $('panel').clientWidth < 620;

function build(box) {
  const all = h('div', { class: 'file-groups' });
  const words = h('p', { class: 'quiet small', role: 'status' });
  const finder = search('Search files', 'Search files', {
    oninput: (e) => {
      find = e.target.value.trim().toLowerCase();
      draw();
    },
  });
  const list = h('nav', { class: 'file-index', 'aria-label': 'Files of this conversation' }, finder, words, all);
  const place = h('div', { class: 'file-open' });
  box.classList.add('files-view', 'flush');
  box.append(place, list);
  let open;
  let led = from;

  function draw() {
    const files = allFiles();
    const shown = find ? files.filter((f) => f.name.toLowerCase().includes(find)) : files;
    if (!files.length) find = '';
    finder.hidden = files.length < 2;
    words.textContent = !find
      ? ''
      : shown.length
        ? `${shown.length} of ${files.length} files`
        : 'No file has that name.';
    words.hidden = !find;
    // Beside a list the first file is open, so that the place is not empty.
    const now = target ?? (narrow() ? null : (files[0]?.target ?? null));
    list.hidden = !files.length;
    box.classList.toggle('stacked', narrow());
    const items = [];
    for (const f of shown) {
      if (items.at(-1)?.group !== f.group)
        items.push({ key: f.group, group: f.group, sign: '', make: () => h('h2', {}, f.group) });
      const on = same(f.target, now);
      items.push({
        key: idOf(f.target),
        group: f.group,
        sign: `${on}${f.at}`,
        make: () =>
          h(
            'button',
            {
              type: 'button',
              class: 'file-entry',
              'data-open': idOf(f.target),
              'aria-current': on ? 'true' : null,
              onclick: () => openFile(f.target),
            },
            icon(GROUP_ICONS[f.group]),
            h(
              'span',
              { class: 'what' },
              h('b', { class: 'cut', dir: 'auto', title: f.target.path ?? f.name }, f.name),
              about(f) ? h('small', { class: 'cut' }, about(f)) : '',
            ),
          ),
      });
    }
    keyed(all, items);
    if (!same(open, now) || open?.line !== now?.line || led !== from) {
      open = now;
      led = from;
      const back =
        from || (narrow() && files.length)
          ? iconButton('back', from ? 'Back' : 'All files', () => hooks.panelBack(), { class: 'low panel-back' })
          : null;
      place.replaceChildren(
        now
          ? showFile(now, now.files ? now.files.map((f) => ({ target: { ...f, files: now.files } })) : files, back)
          : '',
      );
    } else place.firstElementChild?.look?.();
    if (!files.length && !now)
      place.replaceChildren(blank('folder', 'No files yet', 'Add one to a message, or ask your team to make one.'));
    place.hidden = !now && files.length > 0 && narrow();
    if (!now && files.length && !narrow() && !place.childElementCount)
      place.replaceChildren(
        blank('folder', 'Open files show up here', 'Pick one in the list, or press a file name in the conversation.'),
      );
    box.classList.toggle('alone', list.hidden || place.hidden);
  }
  return draw;
}

let redraw = null;
function show(next, focus) {
  const elsewhere = !!app.panel && app.panel.tab !== 'files';
  const inner = !!next && (elsewhere || narrow());
  from = !!next && (elsewhere || (from && narrow()));
  target = next;
  hooks.showPanel({
    id: next ? idOf(next) : 'files',
    title: next ? nameOf(next) : 'Files',
    tab: 'files',
    body: 'files',
    inner,
    focus,
    up: () => show(null),
    draw: (box) => {
      redraw = build(box);
      redraw();
    },
    update: () => redraw(),
  });
}

export function openFile(next, focus) {
  show(next, typeof focus === 'string' ? focus : undefined);
}
export const filesPanel = () => show(null);

hooks.panels.files = filesPanel;
hooks.panels.file = (room, path, line) => openFile({ room, path, line: Number(line) || undefined });
hooks.panels.stored = (id) => {
  const file = allFiles().find((f) => String(f.target.id) === id)?.target;
  if (file) openFile(file);
};

onLarge((kind, text) =>
  hooks.showPanel({
    id: panelId('diagram', Date.now()),
    title: kind === 'svg' ? 'SVG picture' : 'Diagram',
    tab: 'files',
    under: true,
    draw: (box) => {
      box.classList.add('large-diagram');
      box.append(diagram(kind, text, { large: true }));
    },
  }),
);
