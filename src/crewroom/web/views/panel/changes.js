// What a run or a separate copy changed in the files: the diff, remarks on its lines, the files marked as seen, and the
// panel at the side that shows them.
import { h } from '../../parts/text.js';
import { $, api, app, cancel, close, dialog, form, hooks, icon, label, list, store, visible } from '../../parts/ui.js';
import { homeOf, leadRoom, rooms } from '../conversation/talk.js';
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

// The remarks that wait and the findings stand below their lines. Where only some of a file is shown (`some`), those
// that belong elsewhere in it are left out.
function standing(diff, path, view, some = false) {
  diff.querySelectorAll('tr.remarked').forEach((row) => row.remove());
  const lost = [];
  const places = new Map();      // row: the findings below it
  const elsewhere = [];
  for (const f of view.findings.filter((x) => x.path === path)) {
    const at = f.at == null ? -1 : diff.lines.findIndex((l) => l.kind !== 'cut' && l.now === f.at);
    if (at < 0) { elsewhere.push(f); continue; }
    let last = at;
    for (let n = f.at + 1; n <= f.at + f.end - f.line; n++) { const next = diff.lines.findIndex((l) => l.kind !== 'cut' && l.now === n); if (next < 0) break; last = next; }
    const row = diff.lines[last].row;
    places.set(row, [...places.get(row) ?? [], f]);
  }
  const below = (content) => h('tr', { class: 'remarked' }, h('td', { colspan: 3 }, h('div', { class: 'remark-box' }, content)));
  for (const [row, found] of places) row.after(below(findingCards(found)(view)));
  lost.push(...elsewhere.map((f) => below(findingCards([f], meant)(view))));
  for (const r of remarksOf(view.roomId).filter((x) => x.path === path)) {
    const at = find(diff.lines, r);
    const note = h('div', { class: 'remark-box' }, h('p', { class: 'remark-title' }, `Your remark on ${spoken(r)}${at < 0 ? '. The lines have changed since.' : ''}`), h('p', { class: 'words' }, r.words),
      h('button', { type: 'button', class: 'unfold', onclick: () => { keepRemarks(view.roomId, remarksOf(view.roomId).filter((x) => x.id !== r.id)); view.remarks(); } }, 'Remove'));
    const row = h('tr', { class: 'remarked' }, h('td', { colspan: 3 }, note));
    if (at >= 0) diff.lines[at + r.lines.length - 1].row.after(row); else if (!some) lost.push(row);
  }
  if (!some) diff.querySelector('tbody').prepend(...lost);
}

/* ---------- what a checking member found ---------- */

const OPEN = ['open', 'still'];
const where = (f) => (f.line ? `${f.path}:${f.line}` : f.path ?? '');
// A member's words go along as a report to check, never as if the person had said them.
const quoted = (f) => [f.title, f.why, f.fix && `Smallest repair: ${f.fix}`].filter(Boolean).join('\n').replace(/^/gm, '> ');

export function tally(found) {
  const count = (...states) => found.filter((f) => states.includes(f.state)).length;
  const parts = [[count('repaired'), 'repaired'], [count('dismissed'), 'not a problem'], [count(...OPEN), 'left']].filter(([n]) => n).map(([n, words]) => `${n} ${words}`);
  return `${found.length} ${found.length === 1 ? 'finding' : 'findings'}: ${parts.join(', ')}`;
}

function setAside(f, view) {
  const why = h('input', { name: 'note', maxlength: 500, autocomplete: 'off' });
  dialog('Not a problem?', form(async () => {
    Object.assign(f, await api(`/api/findings/${f.id}/dismiss`, { note: why.value.trim() || undefined }));
    close();
    view.notes();
  }, h('p', {}, `“${f.title}” is set aside. The member that checks is told, so that it does not report it again.`), h('label', { class: 'field' }, 'Why (optional)', why),
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Set it aside'))));
}

function findingView(f, view) {
  const head = [h('p', { class: 'finding-title' }, f.title), f.weight === 'should' && OPEN.includes(f.state) ? h('p', { class: 'note' }, 'Should be repaired, not urgent.') : ''];
  if (f.state === 'repaired') return h('div', { class: 'one done' }, head, h('p', { class: 'note' }, h('span', { class: 'plus' }, 'Repaired'), f.note ? `. ${f.note}` : ''));
  if (f.state === 'dismissed') return h('div', { class: 'one done' }, head, h('p', { class: 'note' }, f.note ? `Not a problem: ${f.note}` : 'Not a problem, as you decided.'));
  const said = h('p', { class: 'note', role: 'status', hidden: true });
  const say = (words, bad) => { said.className = bad ? 'error' : 'note'; said.textContent = words; said.hidden = false; };
  const send = async (button, text, to) => {
    button.disabled = true;
    said.hidden = true;
    try { await tell(text, to); say(`Sent to ${label(to)}.`); return true; } catch (problem) { say(problem.message, true); button.disabled = false; return false; }
  };
  const question = h('textarea', { rows: 2, maxlength: 2000, 'aria-label': `Your question to ${label(f.seat)}`, placeholder: `Your question to ${label(f.seat)}` });
  const asking = h('div', { class: 'asking', hidden: true }, question,
    h('button', { type: 'button', class: 'primary', onclick: async (e) => {
      const button = e.currentTarget;
      if (question.value.trim() && await send(button, `About your finding${f.path ? ` at \`${where(f)}\`` : ''}:\n\n${quoted(f)}\n\n${question.value.trim()}`, f.seat)) { asking.hidden = true; question.value = ''; button.disabled = false; }
    } }, 'Send question'));
  return h('div', { class: 'one' }, head,
    f.why ? h('p', { class: 'words' }, f.why) : '', f.fix ? h('p', { class: 'words' }, h('span', { class: 'note' }, 'Smallest repair: '), f.fix) : '',
    f.state === 'still' ? h('p', { class: 'still' }, `Still there after the repair${f.note ? `: ${f.note}` : '.'}`) : '',
    h('div', { class: 'row wrap' },
      h('button', { type: 'button', onclick: (e) => send(e.currentTarget, `Repair what ${label(f.seat)} found${f.path ? ` at \`${where(f)}\`` : ''}. Check it first; these are its words:\n\n${quoted(f)}`, changer()) }, 'Repair'),
      h('button', { type: 'button', onclick: () => setAside(f, view) }, 'Not a problem…'),
      h('button', { type: 'button', class: 'quiet', 'aria-expanded': 'false', onclick: (e) => { asking.hidden = !asking.hidden; e.currentTarget.setAttribute('aria-expanded', String(!asking.hidden)); if (!asking.hidden) question.focus(); } }, 'Ask')),
    asking, said);
}

// Those at the same place stand together, under the names of all who found them. That two say it proves nothing.
function findingCards(found, extra = () => '') {
  return (view) => {
    const places = new Map();
    for (const f of found) {
      const key = f.line ? `${f.path}:${f.line}-${f.end}` : f.id;
      places.set(key, [...places.get(key) ?? [], f]);
    }
    return [...places.values()].map((group) => h('div', { class: 'finding', role: 'group', 'aria-label': `Finding: ${group[0].title}` },
      h('p', { class: 'remark-title' }, `${list([...new Set(group.map((f) => label(f.seat)))])} found this`), extra(group[0]), group.map((f) => findingView(f, view))));
  };
}

// Where a finding cannot stand at its line, say where it was meant.
const meant = (f) => (f.quote == null ? h('p', { class: 'note' }, f.path ? `${f.path}: no such line in the files.` : 'No place in the files was named.')
  : h('div', {}, h('p', { class: 'note' }, f.at == null ? 'The lines have changed. They were:' : `At ${f.path}, line ${f.at}:`), h('pre', { class: 'quote', tabindex: '0' }, h('code', {}, visible(f.quote)))));

/* ---------- what changed in the files ---------- */

// Where other modules add to the panel: each function of hooks.changesParts gets a box of its own, the room and what
// /changes answered (with `run`, or null). It is called again every time the panel is drawn.
function parts(roomId, changes) {
  const room = homeOf(roomId)?.room ?? { id: roomId };
  return hooks.changesParts.map((part) => { const box = h('div', {}); part(box, room, changes); return box; });
}

const opened = new Map();      // conversation and file: folded or not, as the person left it

// "Seen" is kept for each part of a file's changes, so the list of files and the reading order agree.
async function markSeen(view, file, parts, on) {
  const before = parts.map((p) => p.seen);
  const set = (values) => { parts.forEach((p, i) => { p.seen = values(i); }); file.seen = file.parts.every((p) => p.seen); view.count(); };
  view.fail('');
  set(() => on);
  try { await api(`/api/rooms/${encodeURIComponent(view.roomId)}/seen`, { path: file.name, hashes: parts.map((p) => p.hash), on }); } catch (problem) { set((i) => before[i]); view.fail(problem.message); throw problem; }
}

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
    body.append(diff ?? h('div', {}, h('p', { class: 'note' }, 'Not shown: it is not a text file, or too long.'), findingCards(found(), meant)(view)), f.gone ? '' : h('button', { type: 'button', class: 'unfold', onclick: () => openFile({ room: view.roomId, path: f.name }) }, 'Open the file'));
  };
  const show = (on) => {
    body.hidden = !on;
    toggle.setAttribute('aria-expanded', String(on));
    if (on) fill();
  };
  const found = () => view.findings.filter((x) => x.path === f.name);
  const toggle = h('button', { type: 'button', class: 'name', onclick: () => { show(!open()); opened.set(key, open()); } }, icon('chevron'), h('span', { class: 'mono' }, f.name),
    f.new ? h('span', { class: 'tag' }, 'new') : f.gone ? h('span', { class: 'tag' }, 'deleted') : '', plusMinus(f));
  const box = h('input', { type: 'checkbox', checked: f.seen, 'aria-label': `Seen: ${f.name}` });
  box.addEventListener('change', async () => {
    const on = box.checked;
    opened.delete(key);
    show(!on);
    try { await markSeen(view, f, f.parts, on); } catch { box.checked = !on; show(on); }
  });
  const el = h('section', { class: 'file', 'aria-label': f.name }, h('div', { class: 'file-head' }, toggle, h('label', { class: 'seen-box' }, box, 'Seen')), body);
  show(opened.get(key) ?? (!f.seen && (count < 6 || i < 2 || found().some((x) => OPEN.includes(x.state)))));
  return { el, redraw: () => { if (diff) standing(diff, f.name, view); } };
}

/* ---------- reading in order ---------- */

const reading = new Map();     // panel: { on, step, wanted }, as the person left it
const large = (files) => files.length >= 6 || files.reduce((n, f) => n + (f.added ?? 0) + (f.removed ?? 0), 0) >= 200;
// The same cut as in orders.py: one part for each hunk.
const hunks = (patch) => { const found = String(patch).split(/^(?=@@)/m).filter((x) => x.startsWith('@@')); return found.length ? found : ['']; };

// The member's steps, and after them all that they left out, so that an order can hide nothing.
function stepsOf(found) {
  const left = new Map(found.files.flatMap((f) => f.parts.map((p, i) => [`${f.name} ${p.hash}`, { file: f, part: p, text: hunks(f.patch)[i] ?? '' }])));
  const steps = found.order.steps.map((step) => ({ ...step, gone: [], parts: [] }));
  found.order.steps.forEach((step, n) => step.parts.forEach(([path, hash]) => {
    const key = `${path} ${hash}`;
    if (left.has(key)) { steps[n].parts.push(left.get(key)); left.delete(key); } else steps[n].gone.push(path);
  }));
  const rest = [...left.values()];
  const count = new Set(rest.map((x) => x.file.name)).size;
  if (rest.length) steps.push({ title: `The rest (${count} ${count === 1 ? 'file' : 'files'})`, text: 'What the order left out, such as imports, lock files and repeats.', parts: rest, gone: [] });
  return steps;
}

function stepView(found, state, view, redraw) {
  const steps = stepsOf(found);
  state.step = Math.max(0, Math.min(steps.length - 1, state.step ?? Math.max(0, steps.findIndex((s) => !s.parts.every((x) => x.part.seen)))));
  const step = steps[state.step];
  const box = h('input', { type: 'checkbox', checked: step.parts.length > 0 && step.parts.every((x) => x.part.seen), disabled: !step.parts.length, 'aria-label': `Seen: step ${state.step + 1}` });
  box.addEventListener('change', async () => {
    const on = box.checked;
    const files = new Map();
    for (const x of step.parts) files.set(x.file, [...files.get(x.file) ?? [], x.part]);
    try { for (const [file, parts] of files) await markSeen(view, file, parts, on); } catch { box.checked = !on; }
  });
  // Parts of one file that follow each other are drawn as one.
  const groups = [];
  for (const x of step.parts) (groups.at(-1)?.[0].file === x.file ? groups.at(-1) : groups[groups.push([]) - 1]).push(x);
  const drawn = groups.map((group) => {
    const { file } = group[0];
    let diff = null;
    if (file.patch) {
      diff = diffView(group.map((x) => x.text).join(''), true);
      picking(diff, file.name, view);
      standing(diff, file.name, view, true);
    }
    const el = h('section', { class: 'file', 'aria-label': file.name }, h('p', { class: 'file-title' }, h('span', { class: 'mono' }, file.name), file.new ? h('span', { class: 'tag' }, 'new') : file.gone ? h('span', { class: 'tag' }, 'deleted') : ''),
      diff ?? h('p', { class: 'note' }, 'Not shown: it is not a text file, or too long.'));
    return { el, redraw: () => { if (diff) standing(diff, file.name, view, true); } };
  });
  const go = (by, words, primary) => h('button', { type: 'button', class: primary ? 'primary' : '', 'data-go': by, disabled: !steps[state.step + by], onclick: () => { state.step += by; redraw('.step-title'); } }, words);
  const el = h('div', { class: 'step-view' },
    h('div', { class: 'step-head' }, h('p', { class: 'note', role: 'status' }, `Step ${state.step + 1} of ${steps.length}`), h('label', { class: 'seen-box' }, box, 'Seen')),
    h('h3', { class: 'step-title', tabindex: '-1' }, step.title), step.text ? h('p', { class: 'words' }, step.text) : '',
    step.gone.length ? h('p', { class: 'note' }, `Changed since the order was made: ${list([...new Set(step.gone)])}.`) : '',
    drawn.map((d) => d.el), h('div', { class: 'row step-go' }, go(-1, 'Back'), go(1, 'Next', true)));
  return { el, items: drawn };
}

export function changesPanel(roomId, run) {
  const key = `${roomId}:${run ?? ''}`;
  let timer = null;
  const draw = async (box, focus) => {
    clearTimeout(timer);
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
    const elsewhere = h('div', { class: 'elsewhere' });
    const tallied = h('p', { class: 'note' });
    const drawFound = () => {
      tallied.hidden = !view.findings.length;
      if (view.findings.length) tallied.textContent = tally(view.findings);
      elsewhere.replaceChildren(...findingCards(view.findings.filter((x) => !found.files.some((f) => f.name === x.path)), meant)(view));
    };
    const view = {
      roomId,
      findings: found.findings ?? [],
      notes: () => { files.forEach((f) => f.redraw()); drawFound(); },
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
    const state = reading.get(key) ?? {};
    reading.set(key, state);
    const { order } = found;
    if (state.wanted && order?.steps) Object.assign(state, { on: true, step: null, wanted: false });
    const redraw = (to) => draw(box, to);
    const ask = (words) => {
      const button = h('button', { type: 'button', class: 'ask-order', onclick: async () => {
        button.disabled = true;
        view.fail('');
        try {
          await api(`/api/rooms/${encodeURIComponent(roomId)}/order`, { to: changer(run), run: run ?? undefined });
          state.wanted = true;
          hooks.refresh();
          redraw();
        } catch (problem) { view.fail(problem.message); button.disabled = false; }
      } }, words);
      return button;
    };
    const turnTo = (on, words) => h('button', { type: 'button', class: 'turn-order', onclick: () => { state.on = on; state.step = null; redraw('.turn-order'); } }, words);
    const bar = !found.files.length ? [] : order?.pending ? [h('p', { class: 'note', role: 'status' }, `${label(order.seat)} is putting it in order…`)]
      : order?.steps ? [order.current ? '' : h('p', { class: 'note' }, 'This order is for an earlier state.'), h('div', { class: 'row wrap' }, state.on ? turnTo(false, 'All files') : turnTo(true, 'Read in order'), order.current ? '' : ask('Order it again'))]
        : large(found.files) ? [order ? h('p', { class: 'note' }, `${label(order.seat)} did not hand in an order.`) : '', h('div', { class: 'row wrap order-bar' }, ask('Read in order'), h('span', { class: 'note' }, `${label(changer(run))} sorts it into steps.`))] : [];
    const stepped = state.on && order?.steps && found.files.length ? stepView(found, state, view, redraw) : null;
    const files = stepped ? stepped.items : found.files.map((f, i) => fileView(f, i, found.files.length, view));
    view.count();
    drawFound();
    drawFoot();
    box.classList.add('changes');
    box.replaceChildren(
      h('p', { class: 'note' }, !found.git ? 'This folder is not a git repository, so changes cannot be shown.' : found.files.length ? [found.copy ? `Separate copy on ${found.branch}, since it was made from ${found.base}` : run ? 'Changed by this work' : `Not committed yet, on ${found.branch ?? 'no branch'}`, seen] : 'No files are changed.'),
      tallied, ...bar, ...(stepped ? [error, stepped.el] : [h('div', { class: 'row wrap' }, undo, save), error, ...parts(roomId, { ...found, run: run ?? null }), elsewhere,
        files.length ? h('p', { class: 'note' }, 'Press a line number to remark on it.', h('span', { class: 'keys' }, ' Keys: j and k for files, v for seen.')) : '',
        ...files.map((f) => f.el)]),
      found.cut ? h('p', { class: 'note' }, 'There is more than can be shown here.') : '', foot);
    box.scrollTop = at;
    if (focus) box.querySelector(focus)?.focus();
    if (order?.pending) wait(box);
  };
  // Look again until the order is there; not while the panel is closed or shows something else.
  const wait = (box) => {
    timer = setTimeout(async () => {
      if (!box.isConnected || !box.getClientRects().length || !box.classList.contains('changes')) return;
      try {
        const now = await api(`/api/rooms/${encodeURIComponent(roomId)}/changes${run ? `?run=${run}` : ''}`);
        if (now.order?.pending) return wait(box);
      } catch { return wait(box); }
      draw(box);
    }, 3000);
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
  if (view.querySelector('.step-view')) {          // there they go from step to step
    if (e.key === 'v') view.querySelector('.step-head input').click(); else view.querySelector(`[data-go="${e.key === 'j' ? 1 : -1}"]`).click();
    return;
  }
  if (e.key === 'v') { files[at]?.querySelector('input').click(); files[at]?.querySelector('.name').focus(); return; }
  const next = files[at < 0 ? 0 : Math.max(0, Math.min(files.length - 1, at + (e.key === 'j' ? 1 : -1)))];
  next?.querySelector('.name').focus();
  next?.scrollIntoView({ block: 'start' });
});
