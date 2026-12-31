// The tab "Files": the documents, tables, pictures and pages that a conversation brought or made, and the one that is open.
// Any other file of the project, such as one that an answer names, opens in the same place.
// The open file follows the work, can be changed by hand (editing.js) and has its earlier versions (versions.js).
import { $, h, icon } from '../../parts/element.js';
import { busy, button, copied, iconButton, linkButton } from '../../parts/button.js';
import { diagram, onLarge } from '../../parts/diagram.js';
import { search } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { segments } from '../../parts/choice.js';
import { pick } from '../../parts/menu.js';
import { failed, note } from '../../parts/notice.js';
import { selected } from '../../parts/selected.js';
import { clock, count, label, when, size, SHOW_FOLDER } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { api } from '../../app/server.js';
import { homeOf, rooms } from '../conversation/talk.js';
import { blank } from './blank.js';
import { changed, readChanged, workRoom } from './changed.js';
import { changesPanel } from './changes.js';
import { editor, send, stranded, unsaved, who } from './editing.js';
import { asCsv, copyPicture, keyGate, linesIn, placeOf, printFile, saidOf, span, toBox } from './file-tools.js';
import { grepOf } from './grep.js';
import { editorItems, editorsOf, view as inView } from './outside.js';
import { touch } from './recent.js';
import { attach, treeOf } from './tree.js';
import { GROUP_ICONS, addresses, ending, groupOf, isKey, kindName, shownName } from './file-names.js';
import { SHOW } from './kinds.js';
import { versionsOf, versionsView } from './versions.js';

let whole = false; // the full window stays while one goes from file to file

export const idOf = (t) =>
  t.id ? panelId('stored', t.id) : panelId('file', t.room, t.path, t.line, ...(t.tree ? ['tree'] : []));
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

/* ---------- the viewer ---------- */

const DOCUMENTS = ['pdf', 'docx', 'xlsx', 'pptx'];

function showFile(target, siblings, back) {
  const name = nameOf(target);
  let where = addresses(target);
  const box = h('section', { class: `viewer${whole ? ' whole' : ''}`, 'aria-label': name });
  if (target.path) {
    inView(target, box);
    editorsOf(target.room);
  }
  const meta = h('p', { class: 'quiet small cut' }, [kindName(name), size(target.size)].filter(Boolean).join(', '));
  const extra = h('span', { class: 'extra' });
  const acts = h('span', { class: 'group acts-main' });
  const moved = h('div', { class: 'moved', role: 'status' });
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
  let data = null; // what the server last said about the file
  let held = false;
  let past = []; // earlier versions
  let writing = null; // the field, while the person changes the file
  let older = false; // the earlier versions are shown
  let edit = null;
  const link = () => {
    const to = new URL(location.href);
    const at = new URLSearchParams(to.hash.slice(1));
    at.set('panel', idOf(target));
    to.hash = at;
    return to.href;
  };
  const opens = (what) => !!data?.opens?.includes(what); // the server says what can be done with it here
  const openShown = () => DOCUMENTS.includes(ending(name)) && opens('open');
  const canEdit = () => !!data?.editable && !target.id && !!target.path;

  const copyText = async () => {
    try {
      let text;
      let part = '';
      if (data.kind === 'table') {
        if (/\.(csv|tsv)$/i.test(name) && canEdit()) text = (await api(`${where.raw}&text=1`)).text;
        else {
          const rows = view.rows?.();
          text = asCsv([rows.header, ...rows.rows]);
          if (rows.rows.length < rows.total) part = `The first ${count(rows.rows.length, 'row')} are copied.`;
        }
      } else if (typeof data.text === 'string') text = data.text;
      else text = body.querySelector('article, .slides')?.innerText ?? '';
      if (data.cut && !part) part = 'Only the beginning is copied.';
      await copy(text, part || 'The text is copied.');
    } catch (error) {
      say(error.message);
    }
  };
  const picture = async () => {
    try {
      await copyPicture(where.raw);
      say('The picture is copied.');
    } catch {
      say('This browser did not copy the picture. Download it instead.');
    }
  };

  const items = () => {
    const viewing = !writing && !older && data;
    const printable = viewing && !held && ['markdown', 'text', 'code', 'table', 'document', 'slides', 'image'];
    const copyable = viewing && ['markdown', 'text', 'code', 'table', 'document', 'slides'].includes(data.kind);
    return [
      ...(whole ? [] : [{ title: 'Fill the window', icon: 'wider', act: () => fill(true) }]),
      {
        title: 'Open in a new tab',
        icon: 'web',
        off: held || !box.tab,
        about: box.tab || held ? '' : 'Only pictures and PDF',
        act: () => open(where.raw, '_blank', 'noopener'),
      },
      ...(opens('open') && !openShown()
        ? [{ title: 'Open', icon: 'read', about: 'In its program on this computer', act: () => outside('open') }]
        : []),
      ...(target.path ? editorItems(target) : []),
      ...(opens('editor')
        ? [{ title: 'Open in your text editor', icon: 'compose', act: () => outside('editor') }]
        : []),
      ...(opens('finder') ? [{ title: SHOW_FOLDER, icon: 'folder', act: () => outside('finder') }] : []),
      ...(copyable ? [{ title: 'Copy the text', icon: 'copy', act: copyText }] : []),
      ...(viewing && data.kind === 'image' ? [{ title: 'Copy the picture', icon: 'copy', act: picture }] : []),
      ...(printable && printable.includes(data.kind) ? [{ title: 'Print…', icon: 'read', act: printFile }] : []),
      ...(viewing && past.length ? [{ title: 'Earlier versions', icon: 'repeat', act: versions }] : []),
      {
        title: 'Copy link',
        icon: 'copy',
        about: 'It opens on this computer, or on a phone that is paired',
        act: () => copy(link(), 'The link is copied.'),
      },
      ...(target.path
        ? [{ title: 'Copy path', icon: 'copy', act: () => copy(target.path, 'The path is copied.') }]
        : []),
    ];
  };
  const more = iconButton('more', `More for ${name}`, () => pick(more, `More for ${name}`, items()), {
    class: 'low',
    'aria-haspopup': 'menu',
    'aria-expanded': 'false',
  });
  const copy = async (text, words) => say((await copied(text)) ? words : 'The browser did not let the page copy.');
  const outside = async (what) => {
    try {
      await api('/api/open', {
        what,
        ...(target.id
          ? { file: target.id }
          : {
              room: target.room,
              path: target.path,
              ...(target.tree && { tree: 1 }),
              ...(target.secret && { secret: 1 }),
            }),
      });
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
        acts,
        download,
        full,
        more,
      ),
    ),
    moved,
    bar,
    body,
  );
  const told = [];
  const tell = (words) => {
    told.push(words);
    bar.replaceChildren(h('p', { class: 'viewer-note' }, told.join(' ')));
  };
  const view = { target, where, name, body, extra, tell, open: openFile };

  selected(body, ({ text, lines, start, end }) => {
    if (writing || older) return;
    let place = '';
    let range = lines;
    const row = (el) => el.closest('.grid tbody tr')?.querySelector('th')?.textContent;
    const slide = start.closest('.slides > li');
    if (row(start)) place = span('row', { from: +row(start), to: +(row(end) ?? row(start)) });
    else if (slide) place = `slide ${[...slide.parentNode.children].indexOf(slide) + 1}`;
    else {
      if (!range && data?.kind === 'markdown') range = linesIn(data.text, text);
      if (range) place = span('line', range);
    }
    if (whole) fill(false);
    toBox({
      where: place ? `${name}, ${place}` : name,
      text,
      ...(target.path && { path: target.path }),
      ...(range && { lines: range }),
    });
  });

  // The one button beside Download: Edit for text, Open for a document of another program.
  const mainAct = () => {
    acts.replaceChildren(
      writing || older
        ? ''
        : canEdit()
          ? button('Edit', () => startEditing(), { class: 'low' })
          : openShown()
            ? button('Open', () => outside('open'), { class: 'low' })
            : '',
    );
    if (writing) acts.replaceChildren(...writing.buttons);
    download.hidden = !!writing || (held && !target.id);
    extra.hidden = !!writing;
  };

  const draw = () => {
    body.className = 'viewer-body';
    body.removeAttribute('tabindex');
    meta.textContent = [kindName(data.name), size(data.size)].filter(Boolean).join(', ');
    held = !!data.held;
    box.tab = ['image', 'pdf'].includes(data.kind);
    extra.replaceChildren();
    told.length = 0;
    bar.replaceChildren();
    if (data.masked) tell('Parts that look like passwords or keys are hidden here.');
    if (held) tell('This file cannot be downloaded from the page. Open it in its folder on your computer.');
    if (data.cut) tell('Only the beginning is shown. Download the file to see all of it.');
    if (ending(name) === 'pptx' && data.kind === 'slides')
      tell(`The text of the slides. ${openShown() ? 'Open it' : 'Download it'} to see the layout.`);
    if (['docx', 'epub'].includes(ending(name)) && data.kind === 'document')
      tell('The text, without the page layout or pictures.');
    body.replaceChildren();
    delete view.rows;
    (SHOW[data.kind] ?? SHOW.none)(view, data);
    mainAct();
  };

  let asked = 0;
  // `quiet`: the file is open already, and stays where the person reads.
  const load = async (quiet = false) => {
    const mine = ++asked;
    edit = lastEdit(target)?.id ?? null;
    if (target.key && !target.secret) {
      // A file that looks like a key is read only when the person asks, and then with the values hidden.
      data = null;
      extra.replaceChildren();
      acts.replaceChildren();
      download.hidden = true;
      body.className = 'viewer-body';
      body.replaceChildren(
        keyGate(() => {
          target.secret = true;
          where = addresses(target);
          view.where = where;
          load();
        }),
      );
      return;
    }
    if (!quiet) {
      body.className = 'viewer-body';
      body.removeAttribute('tabindex');
      body.replaceChildren(h('p', { class: 'viewer-state', role: 'status' }, 'Opening…'));
      extra.replaceChildren();
      acts.replaceChildren();
      told.length = 0;
      bar.replaceChildren();
    }
    try {
      const next = await api(where.preview({}));
      if (mine !== asked) return;
      const restore = quiet && data ? placeOf(body) : null;
      const source = extra.querySelector('input[value="source"]')?.checked;
      const focused = body.contains(document.activeElement);
      data = next;
      if (quiet) {
        // The same address would give the old picture from memory.
        where = addresses(target);
        where.raw += `${where.raw.includes('?') ? '&' : '?'}seen=${mine}`;
        view.where = where;
      }
      draw();
      if (source) extra.querySelector('input[value="source"]')?.click();
      if (restore) {
        restore();
        requestAnimationFrame(restore);
        for (const img of body.querySelectorAll('img')) img.addEventListener('load', restore, { once: true });
      }
      if (focused && quiet) (body.querySelector('.lines, .grid, .stage') ?? body).focus({ preventScroll: true });
      versionsOf(target).then((found) => {
        if (mine === asked) past = found;
      });
      if (!writing && target.path && !target.id && unsaved(target.room, target.path)) {
        if (canEdit()) startEditing();
        else moved.replaceChildren(stranded(target.room, target.path));
      }
    } catch (error) {
      if (mine !== asked) return;
      if (error.status === 404 && target.path)
        error.message = 'This file is not in the folder. It may have been renamed or deleted.';
      data = null;
      extra.replaceChildren();
      acts.replaceChildren();
      download.hidden = !target.id; // a file of the folder that is refused is refused as a download too
      body.replaceChildren(h('div', { class: 'viewer-state' }, failed(error, load)));
      if (!writing && target.path && !target.id && unsaved(target.room, target.path))
        moved.replaceChildren(stranded(target.room, target.path));
    }
  };

  /* changing it by hand */

  async function startEditing() {
    let read;
    try {
      read = await api(`${where.raw}&text=1`);
    } catch (error) {
      say(error.message);
      return;
    }
    if (writing) return;
    pinned(target); // a newer file of the list must not take its place while one writes
    const address = new URLSearchParams(location.hash.slice(1));
    address.set('panel', idOf(target));
    writing = editor({
      room: target.room,
      path: target.path,
      name,
      text: read.text,
      hash: read.hash,
      address: `#${address}`,
      done: finished,
      secret: target.secret,
    });
    box.editing = true;
    moved.replaceChildren();
    bar.replaceChildren();
    body.className = 'viewer-body edit-body';
    body.removeAttribute('tabindex');
    body.replaceChildren(writing.el);
    mainAct();
    writing.focus();
  }

  async function finished(result) {
    writing = null;
    box.editing = false;
    recount();
    await load(!!data);
    if (result) undoable(saidOf(result), result.edit);
    (acts.querySelector('button') ?? more).focus({ preventScroll: true });
  }

  // The tab "Changes" says what you changed. Several saves give one notice, so it is asked here.
  const recount = () => {
    for (const room of new Set([target.room, workRoom()?.room.id])) if (room) readChanged(room);
  };

  // `number` is null where nothing changed or no copy is kept: then there is nothing to undo.
  function undoable(words, number) {
    const back = button(
      'Undo',
      () =>
        busy(back, async () => {
          try {
            await send(`/api/rooms/${encodeURIComponent(target.room)}/file-undo`, { edit: number });
            recount();
            await load(true);
            moved.replaceChildren(note('Undone.'));
          } catch (error) {
            if (error.code === 'busy') {
              undoable(`${who(error)} is writing in this folder now. Undo when that is done.`, number);
              return;
            }
            moved.replaceChildren(
              note(
                error.code === 'changed'
                  ? 'The file was changed after that, so it was not undone. Look in Earlier versions.'
                  : `Not undone. ${error.message}`,
              ),
            );
          }
          (acts.querySelector('button') ?? more).focus({ preventScroll: true });
        }),
      { class: 'low' },
    );
    moved.replaceChildren(note(words, number == null ? '' : back));
  }

  function versions() {
    older = true;
    moved.replaceChildren();
    bar.replaceChildren();
    mainAct();
    versionsView(view, past, data, async (result) => {
      older = false;
      if (result) recount();
      await load();
      if (result) undoable('Put back.', result.edit);
      more.focus({ preventScroll: true });
    });
  }

  /* following the work */

  // Somebody is in the middle of something that loading anew would take away.
  const occupied = () => {
    const selection = getSelection();
    return (
      (!selection.isCollapsed && body.contains(selection.anchorNode)) ||
      !!target.line ||
      !!extra.querySelector('input[type="number"]')?.value ||
      !!body.querySelector('.table-bar input')?.value ||
      !!body.querySelector('[aria-sort], .sheets [aria-selected="true"]:not(:first-child)') ||
      !!body.querySelector('.stage img:not(.fit)')
    );
  };

  load();
  box.look = async () => {
    const now = lastEdit(target);
    if (!now || now.id === edit) return;
    edit = now.id;
    const name_ = label(now.seat);
    const at = now.ended ?? now.started;
    if (writing) {
      writing.movedOn(name_, at);
      return;
    }
    if (older) return;
    if (occupied()) {
      moved.replaceChildren(
        note(
          `${name_} changed this file.`,
          button(
            'Show the new one',
            () => {
              moved.replaceChildren();
              load(true);
            },
            { class: 'low' },
          ),
        ),
      );
      return;
    }
    await load(true);
    moved.replaceChildren(
      h(
        'p',
        { class: 'viewer-note' },
        `${name_} changed this at ${clock.format(at * 1000)}. `,
        linkButton('See what changed', () => changesPanel(workRoom()?.room.id ?? target.room, now.run)),
      ),
    );
  };
  return box;
}

/* ---------- the list, with the open file beside it ---------- */

let target = null; // the file that is open
const pinned = (file) => {
  target = file;
};
let folded = true; // in a narrow panel with a file open, the list is one line
let from = false; // it was opened from another tab, and "back" leads there
let find = '';
let part = store.get('files-part') ?? 'tree'; // what the list shows: the project, what the conversation brought, a search
const narrow = () => $('panel').clientWidth < 620;
const PARTS = [
  ['tree', 'Project'],
  ['talk', 'Conversation'],
  ['grep', 'Search'],
];
const FOLD = { tree: 'Project files', grep: 'Search in files' };
// A file that is renamed or moved in the tree stays open under its new name; a deleted one closes.
function moved(from, to) {
  const at = target?.path;
  if (!at || (at !== from && !at.startsWith(`${from}/`))) return;
  if (to === null) show(null);
  else openFile({ ...target, path: to + at.slice(from.length) });
}
const hands = {
  open: (t) => {
    folded = true;
    openFile(t, narrow() ? '.file-fold' : undefined);
  },
  current: () => target,
  moved,
  refreshed: () => redraw?.(),
};

function build(box) {
  const all = h('div', { class: 'file-groups' });
  const words = h('p', { class: 'quiet small', role: 'status' });
  const finder = search('Search files', 'Search files', {
    oninput: (e) => {
      find = e.target.value.trim().toLowerCase();
      draw();
    },
  });
  const fold = h('button', {
    type: 'button',
    class: 'file-fold',
    'aria-controls': 'file-rest',
    onclick: () => {
      folded = !folded;
      draw();
    },
  });
  const none = h(
    'div',
    { class: 'files-none', hidden: true },
    h('p', { class: 'quiet small' }, 'Files that members make, and files you add to a message, show up here.'),
    linkButton('Show the project files', () => choose('tree')),
  );
  const talk = h('div', { class: 'files-talk' }, finder, words, all, none);
  const tree = h('div', { class: 'files-tree' });
  const grep = h('div', { class: 'files-grep' });
  const modes = h('div', { class: 'files-modes' });
  const rest = h('div', { id: 'file-rest' }, modes, talk, tree, grep);
  const list = h('nav', { class: 'file-index', 'aria-label': 'Files of this conversation' }, fold, rest);
  const place = h('div', { class: 'file-open' });
  box.classList.add('files-view', 'flush');
  box.append(place, list);
  let open;
  let led = from;

  const choose = (next) => {
    part = next;
    store.set('files-part', next);
    draw();
    if (next === 'grep') grepOf(workRoom()?.room.id, hands).focus();
  };
  function draw() {
    const files = allFiles();
    const room = workRoom()?.room.id; // the folder that can be shown as a tree
    const here = room ? part : 'talk';
    if (room && !modes.firstChild) modes.append(segments('Show', PARTS, part, choose));
    modes.hidden = !room;
    for (const input of modes.querySelectorAll('input')) input.checked = input.value === here;
    talk.hidden = here !== 'talk';
    tree.hidden = here !== 'tree';
    grep.hidden = here !== 'grep';
    box.classList.toggle('wide-index', !!room);
    if (room && here === 'tree') {
      const v = treeOf(room, hands);
      if (!tree.contains(v.el)) attach(v, tree);
      else v.draw();
    }
    if (room && here === 'grep' && !grep.firstChild) grep.append(grepOf(room, hands).el);
    const shown = find ? files.filter((f) => f.name.toLowerCase().includes(find)) : files;
    if (!files.length) find = '';
    finder.hidden = files.length < 2;
    const tabs = !!room;
    words.textContent = !find
      ? ''
      : shown.length
        ? `${shown.length} of ${files.length} files`
        : 'No file has that name.';
    words.hidden = !find;
    none.hidden = !room || files.length > 0;
    // Beside a list the first file is open, so that the place is not empty.
    const now = target ?? (narrow() || here !== 'talk' ? null : (files[0]?.target ?? null));
    list.hidden = !files.length && !room;
    box.classList.toggle('stacked', narrow());
    const folds = narrow() && !!now;
    fold.hidden = !folds;
    fold.replaceChildren(
      h('span', {}, room && here !== 'talk' ? FOLD[here] : count(files.length, 'file')),
      icon('right', 's chev'),
    );
    fold.setAttribute('aria-expanded', String(folds && !folded));
    rest.hidden = folds && folded;
    list.classList.toggle('folded', rest.hidden);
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
              onclick: () => {
                folded = true;
                openFile(f.target, narrow() ? '.file-fold' : undefined);
              },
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
    const kept = same(open, now) && place.firstElementChild?.editing;
    if (!kept && (!same(open, now) || open?.line !== now?.line || led !== from)) {
      open = now;
      led = from;
      // In a narrow panel the line with the number of files leads to the others.
      const back = from ? iconButton('back', 'Back', () => hooks.panelBack(), { class: 'low panel-back' }) : null;
      place.replaceChildren(
        now
          ? showFile(now, now.files ? now.files.map((f) => ({ target: { ...f, files: now.files } })) : files, back)
          : '',
      );
    } else place.firstElementChild?.look?.();
    if (!files.length && !now && !tabs)
      place.replaceChildren(blank('folder', 'No files yet', 'Add one to a message, or ask your team to make one.'));
    place.hidden = !now && (files.length > 0 || tabs) && narrow();
    if (!now && (files.length || tabs) && !narrow() && !place.childElementCount)
      place.replaceChildren(
        blank(
          'folder',
          'Open files show up here',
          tabs
            ? 'Pick a file in the project, or press Cmd P to find one by name.'
            : 'Pick one in the list, or press a file name in the conversation.',
        ),
      );
    box.classList.toggle('alone', list.hidden || place.hidden);
  }
  return draw;
}

let redraw = null;
function show(next, focus) {
  if (!next) folded = true;
  const elsewhere = !!app.panel && app.panel.tab !== 'files';
  const inner = !!next && (elsewhere || narrow());
  from = !!next && (elsewhere || (from && narrow()));
  target = next;
  if (next?.path) touch(homeOf(next.room)?.room.cwd, next.path);
  if (next?.path && next.tree && part === 'tree') treeOf(next.room, hands).show(next.path);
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
hooks.panels.file = (room, path, line, tree) =>
  openFile({ room, path, line: Number(line) || undefined, ...(tree && { tree: true, key: isKey(path) }) });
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

// Cmd Shift F: search in the files of the project, with the words that are selected.
document.addEventListener('keydown', (e) => {
  if (e.code !== 'KeyF' || !(e.metaKey || e.ctrlKey) || !e.shiftKey || e.altKey || !app.me || $('app').hidden) return;
  const room = workRoom()?.room.id;
  if (!room || app.view !== 'talk') return;
  e.preventDefault();
  const words = getSelection().toString().trim().split('\n')[0].slice(0, 200);
  store.set('files-part', 'grep');
  part = 'grep';
  if (app.panel?.tab !== 'files') show(null);
  redraw?.();
  grepOf(room, hands).focus(words);
});
