// What a run or a separate copy changed in the files: the diff, remarks on its lines, the files marked as seen, and the
// panel at the side that shows them.
import { h } from './text.js';
import { $, api, app, hooks, icon, label, store, visible } from './ui.js';
import { homeOf, leadRoom, rooms } from './talk.js';
import { openFile } from './viewer.js';

/* ---------- a change of a file ---------- */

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

/* ---------- remarks that are not sent yet: kept in this browser, like drafts ---------- */

const conversation = (roomId) => app.talk?.ref ?? roomId;
const kept = () => { try { return JSON.parse(store.get('remarks') || '{}'); } catch { return {}; } };
const remarksOf = (roomId) => kept()[conversation(roomId)] ?? [];
function keepRemarks(roomId, list) {
  const all = kept();
  if (list.length) all[conversation(roomId)] = list; else delete all[conversation(roomId)];
  store.set('remarks', Object.keys(all).length ? JSON.stringify(all) : null);
}

const span = (r) => (r.from === r.to ? `line ${r.from}` : `lines ${r.from} to ${r.to}`);
const spoken = (r) => (r.side === 'old' ? `removed ${span(r)}` : span(r));

// What the member reads. The lines are quoted, so it still says what was meant when the numbers have moved since.
function message(remarks) {
  return remarks.map((r) => {
    const fence = r.lines.some((l) => l.includes('```')) ? '~~~~' : '```';
    return `\`${r.path}:${r.from === r.to ? r.from : `${r.from}-${r.to}`}\`${r.side === 'old' ? ' (removed lines, old numbering)' : ''}\n${fence}diff\n${r.lines.join('\n')}\n${fence}\n${r.words}`;
  }).join('\n\n');
}

function range(path, rows) {
  const there = rows.filter((l) => l.kind !== 'cut');
  const numbers = there.length ? there.map((l) => l.now) : rows.map((l) => l.old);
  return { path, side: there.length ? 'new' : 'old', from: numbers[0], to: numbers.at(-1), lines: rows.map((l) => l.text) };
}

// Where the quoted lines stand now: at their number, else anywhere in the file, else nowhere.
function find(lines, r) {
  const fits = (i) => r.lines.every((text, n) => lines[i + n]?.text === text);
  const at = lines.findIndex((l, i) => (r.side === 'old' ? l.old : l.now) === r.from && fits(i));
  return at >= 0 ? at : lines.findIndex((l, i) => fits(i));
}

/* ---------- who gets it ---------- */

const seats = () => [...new Set(rooms().flatMap((r) => r.seats.map((s) => s.name)))];
// The member who changed the files last.
function changer(run) {
  const edits = rooms().flatMap((r) => r.steps ?? []).filter((s) => s.kind === 'edit' && s.state === 'done' && (!run || s.run === run)).sort((a, b) => a.id - b.id);
  return edits.at(-1)?.seat ?? rooms().flatMap((r) => r.seats).find((s) => s.write)?.name ?? leadRoom()?.seats[0]?.name ?? 'lead';
}

async function tell(text, to) {
  await api('/api/thread', { origin_ref: app.talk.ref, text, to: [to === 'lead' ? 'crew' : to], request_id: crypto.randomUUID() });
  $('announce').textContent = `Sent to ${label(to)}.`;
  hooks.refresh();
}

/* ---------- lines that can be picked ---------- */

// A click or tap on a line number picks the line, a second one extends to it, and a mouse may drag over several.
function picking(diff, path, view) {
  const { lines } = diff;
  let picked = null;      // { anchor, from, to } as places in `lines`
  let drag = null;
  let dragged = false;
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const title = h('p', { class: 'remark-title' });
  const words = h('textarea', { rows: 3, maxlength: 4000, 'aria-label': 'Your remark', placeholder: 'What should be different, or what do you ask?' });
  const ask = h('button', { type: 'button', class: 'primary' }, 'Ask');
  const add = h('button', { type: 'button' }, 'Add remark');
  const form = h('tr', { class: 'remarking' }, h('td', { colspan: 3 }, h('div', { class: 'remark-box' }, title, words, error,
    h('div', { class: 'row wrap' }, ask, add, h('button', { type: 'button', class: 'quiet', onclick: () => clear() }, 'Cancel')))));

  const mark = (from, to) => lines.forEach((l, i) => {
    const on = i >= from && i <= to;
    l.row.classList.toggle('picked', on);
    l.row.querySelector('button')?.setAttribute('aria-pressed', String(on));
  });
  const ready = () => { ask.disabled = add.disabled = !words.value.trim(); };
  const what = () => range(path, lines.slice(picked.from, picked.to + 1));
  function show() {
    mark(picked.from, picked.to);
    title.textContent = `Remark on ${spoken(what())}`;
    lines[picked.to].row.after(form);
    ready();
  }
  function clear() {
    const back = picked && lines[picked.anchor].row.querySelector('button');
    picked = null;
    words.value = '';
    error.hidden = true;
    form.remove();
    mark(1, 0);
    back?.focus();
  }
  function pick(i, anchor = picked?.anchor) {
    if (picked && picked.from === picked.to && picked.from === i && !words.value.trim()) return clear();
    // Lines of one part only: across a gap the numbers would claim more than is quoted.
    const from = anchor != null && lines[anchor].hunk === lines[i].hunk ? anchor : i;
    picked = { anchor: from, from: Math.min(from, i), to: Math.max(from, i) };
    show();
  }

  const place = (e) => (e.target.closest('td.n') ? lines.findIndex((l) => l.row === e.target.closest('tr')) : -1);
  diff.addEventListener('pointerdown', (e) => {
    const i = place(e);
    if (i < 0 || e.pointerType !== 'mouse' || e.button) return;
    dragged = false;
    drag = { from: i, to: i };
    addEventListener('pointerup', () => {
      const { from, to } = drag;
      drag = null;
      if (from === to) return;
      dragged = true;
      pick(to, from);
      words.focus({ preventScroll: true });
    }, { once: true });
  });
  diff.addEventListener('pointerover', (e) => {
    const i = drag ? lines.findIndex((l) => l.row === e.target.closest('tr')) : -1;
    if (i < 0 || lines[i].hunk !== lines[drag.from].hunk) return;
    drag.to = i;
    mark(Math.min(drag.from, i), Math.max(drag.from, i));
  });
  diff.addEventListener('click', (e) => {
    const i = place(e);
    if (i < 0) return;
    if (dragged) { dragged = false; return; }
    pick(i);
    // A mouse goes on to type; a finger or a keyboard may still pick the other end.
    if (picked && e.pointerType === 'mouse') words.focus({ preventScroll: true });
  });
  diff.addEventListener('keydown', (e) => {
    const button = e.target.closest('td.n button');
    if (!button) return;
    if (e.key === 'Escape') { if (picked && !words.value.trim()) { e.preventDefault(); e.stopPropagation(); clear(); } return; }
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const i = lines.findIndex((l) => l.row.contains(button)) + step;
    const next = lines[i]?.row.querySelector('button');
    if (!next) return;
    if (e.shiftKey) pick(i, picked?.anchor ?? i - step);
    button.tabIndex = -1;
    next.tabIndex = 0;
    next.focus();
  });
  words.addEventListener('input', ready);
  words.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    e.preventDefault();             // Escape keeps what was typed
    e.stopPropagation();
    if (!words.value.trim()) clear();
  });
  add.addEventListener('click', () => {
    keepRemarks(view.roomId, [...remarksOf(view.roomId), { id: crypto.randomUUID(), ...what(), words: words.value.trim() }]);
    clear();
    view.remarks();
  });
  ask.addEventListener('click', async () => {
    ask.disabled = add.disabled = true;
    error.hidden = true;
    try { await tell(message([{ ...what(), words: words.value.trim() }]), view.to()); clear(); } catch (problem) { error.textContent = problem.message; error.hidden = false; ready(); }
  });
}

// The remarks that wait stand below their lines.
function standing(diff, path, view) {
  diff.querySelectorAll('tr.remarked').forEach((row) => row.remove());
  const lost = [];
  for (const r of remarksOf(view.roomId).filter((x) => x.path === path)) {
    const at = find(diff.lines, r);
    const note = h('div', { class: 'remark-box' }, h('p', { class: 'remark-title' }, `Your remark on ${spoken(r)}${at < 0 ? '. The lines have changed since.' : ''}`), h('p', { class: 'words' }, r.words),
      h('button', { type: 'button', class: 'unfold', onclick: () => { keepRemarks(view.roomId, remarksOf(view.roomId).filter((x) => x.id !== r.id)); view.remarks(); } }, 'Remove'));
    const row = h('tr', { class: 'remarked' }, h('td', { colspan: 3 }, note));
    if (at < 0) lost.push(row); else diff.lines[at + r.lines.length - 1].row.after(row);
  }
  diff.querySelector('tbody').prepend(...lost);
}

/* ---------- what changed in the files ---------- */

// Where other modules add to the panel: each function of hooks.changesParts gets a box of its own, the room and what
// /changes answered (with `run`, or null). It is called again every time the panel is drawn.
function parts(roomId, changes) {
  const room = homeOf(roomId)?.room ?? { id: roomId };
  return hooks.changesParts.map((part) => { const box = h('div', {}); part(box, room, changes); return box; });
}

const opened = new Map();      // conversation and file: folded or not, as the person left it

function fileView(f, i, count, view) {
  const key = `${view.roomId}/${f.name}`;
  const body = h('div', {});
  let diff = null;
  const open = () => !body.hidden;
  const fill = () => {
    if (body.childElementCount) return;
    if (f.patch) {
      diff = diffView(f.patch, true);
      picking(diff, f.name, view);
      standing(diff, f.name, view);
    }
    body.append(diff ?? h('p', { class: 'note' }, 'Not shown: it is not a text file, or too long.'), f.gone ? '' : h('button', { type: 'button', class: 'unfold', onclick: () => openFile({ room: view.roomId, path: f.name }) }, 'Open the file'));
  };
  const show = (on) => {
    body.hidden = !on;
    toggle.setAttribute('aria-expanded', String(on));
    if (on) fill();
  };
  const toggle = h('button', { type: 'button', class: 'name', onclick: () => { show(!open()); opened.set(key, open()); } }, icon('chevron'), h('span', { class: 'mono' }, f.name),
    f.new ? h('span', { class: 'tag' }, 'new') : f.gone ? h('span', { class: 'tag' }, 'deleted') : '', plusMinus(f));
  const box = h('input', { type: 'checkbox', checked: f.seen, 'aria-label': `Seen: ${f.name}` });
  box.addEventListener('change', async () => {
    const on = box.checked;
    view.fail('');
    f.seen = on;
    opened.delete(key);
    show(!on);
    view.count();
    try { await api(`/api/rooms/${encodeURIComponent(view.roomId)}/seen`, { path: f.name, hash: f.hash, on }); } catch (problem) { view.fail(problem.message); box.checked = f.seen = !on; show(on); view.count(); }
  });
  const el = h('section', { class: 'file', 'aria-label': f.name }, h('div', { class: 'file-head' }, toggle, h('label', { class: 'seen-box' }, box, 'Seen')), body);
  show(opened.get(key) ?? (!f.seen && (count < 6 || i < 2)));
  return { el, redraw: () => { if (diff) standing(diff, f.name, view); } };
}

export function changesPanel(roomId, run) {
  const draw = async (box) => {
    if (!box.childElementCount) box.replaceChildren(h('p', { class: 'note' }, 'Loading…'));
    const path = `/api/rooms/${encodeURIComponent(roomId)}/changes${run ? `?run=${run}` : ''}`;
    let found;
    try { found = await api(path); } catch (error) { return box.replaceChildren(h('p', { class: 'error' }, error.message)); }
    const error = h('p', { class: 'error', role: 'alert', hidden: true });
    const act = (name, body, done) => h('button', { type: 'button', onclick: async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      error.hidden = true;
      try { done(await api(name, body)); } catch (problem) { error.textContent = problem.message; error.hidden = false; }
      button.disabled = false;
    } });
    const undo = found.undo ? act(`/api/rooms/${encodeURIComponent(roomId)}/undo`, { run }, () => { hooks.refresh(); draw(box); }) : '';
    if (undo) undo.append('Undo these changes');
    const save = found.copy && found.files.length ? act(`/api/rooms/${encodeURIComponent(roomId)}/copy`, { do: 'save' }, (r) => { error.className = 'note'; error.textContent = `Saved on the branch ${r.branch}${r.commit ? ` as ${r.commit}` : ''}.`; error.hidden = false; }) : '';
    if (save) save.append('Save on the branch');

    const seen = h('span', {});
    const foot = h('div', { class: 'remarks-foot', hidden: true });
    let to = changer(run);
    const view = {
      roomId,
      to: () => to,
      fail: (words) => { error.className = 'error'; error.textContent = words; error.hidden = !words; },
      count: () => { seen.textContent = ` · ${found.files.filter((f) => f.seen).length} of ${found.files.length} ${found.files.length === 1 ? 'file' : 'files'} seen`; },
      remarks: () => { files.forEach((f) => f.redraw()); drawFoot(); },
    };
    const drawFoot = () => {
      const waiting = remarksOf(roomId);
      foot.hidden = !waiting.length;
      if (!waiting.length) return foot.replaceChildren();
      const many = waiting.length === 1 ? 'remark' : `${waiting.length} remarks`;
      const failed = h('p', { class: 'error', role: 'alert', hidden: true });
      const send = h('button', { type: 'button', class: 'primary' }, `Send ${many} to ${label(to)}`);
      send.addEventListener('click', async () => {
        send.disabled = true;
        failed.hidden = true;
        try {
          await tell(message(waiting), to);
          keepRemarks(roomId, []);
          view.remarks();
        } catch (problem) { failed.textContent = problem.message; failed.hidden = false; send.disabled = false; }
      });
      const who = h('select', { 'aria-label': 'Who gets the remarks', onchange: (e) => { to = e.target.value; send.textContent = `Send ${many} to ${label(to)}`; } },
        [...new Set([to, ...seats()])].map((name) => h('option', { value: name, selected: name === to }, label(name))));
      // Remarks on files that this view does not show are sent too, so say where they are.
      const elsewhere = waiting.filter((r) => !found.files.some((f) => f.name === r.path));
      foot.replaceChildren(...elsewhere.map((r) => h('p', { class: 'note' }, `Also: ${r.path}, ${spoken(r)}: ${r.words} `, h('button', { type: 'button', class: 'unfold', onclick: () => { keepRemarks(roomId, remarksOf(roomId).filter((x) => x.id !== r.id)); view.remarks(); } }, 'Remove'))),
        failed, h('div', { class: 'row wrap' }, who, send));
    };

    const at = box.scrollTop;
    const files = found.files.map((f, i) => fileView(f, i, found.files.length, view));
    view.count();
    drawFoot();
    box.classList.add('changes');
    box.replaceChildren(
      h('p', { class: 'note' }, !found.git ? 'This folder is not a git repository, so changes cannot be shown.' : found.files.length ? [found.copy ? `Separate copy on ${found.branch}, since it was made from ${found.base}` : run ? 'Changed by this work' : `Not committed yet, on ${found.branch ?? 'no branch'}`, seen] : 'No files are changed.'),
      h('div', { class: 'row wrap' }, undo, save), error, ...parts(roomId, { ...found, run: run ?? null }),
      files.length ? h('p', { class: 'note' }, 'Press a line number to remark on it.', h('span', { class: 'keys' }, ' Keys: j and k for files, v for seen.')) : '',
      ...files.map((f) => f.el),
      found.cut ? h('p', { class: 'note' }, 'There is more than can be shown here.') : '', foot);
    box.scrollTop = at;
  };
  hooks.showPanel({ id: `changes:${roomId}:${run ?? ''}`, title: 'Changes', wide: true, draw });
}

// j and k go from file to file, v marks the one that has the focus, anywhere in the panel.
document.addEventListener('keydown', (e) => {
  const view = document.querySelector('#panel .changes');
  if (!view || e.ctrlKey || e.metaKey || e.altKey || !['j', 'k', 'v'].includes(e.key) || !$('panel').contains(document.activeElement)
    || document.activeElement.matches('textarea, select, input:not([type=checkbox])')) return;
  const files = [...view.querySelectorAll('.file')];
  const at = files.findIndex((f) => f.contains(document.activeElement));
  e.preventDefault();
  if (e.key === 'v') { files[at]?.querySelector('input').click(); files[at]?.querySelector('.name').focus(); return; }
  const next = files[at < 0 ? 0 : Math.max(0, Math.min(files.length - 1, at + (e.key === 'j' ? 1 : -1)))];
  next?.querySelector('.name').focus();
  next?.scrollIntoView({ block: 'start' });
});
