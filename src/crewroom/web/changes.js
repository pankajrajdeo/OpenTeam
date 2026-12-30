// What a run or a separate copy changed in the files: the diff, and the panel that shows it at the side.
import { h } from './text.js';
import { api, hooks, icon, visible } from './ui.js';
import { homeOf } from './talk.js';
import { openFile } from './viewer.js';

/* ---------- a change of a file ---------- */

export function diffView(patch) {
  let [old, now] = [0, 0];
  const rows = [];
  for (const line of String(patch).split('\n')) {
    const at = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
    if (at) { [old, now] = [+at[1], +at[2]]; if (rows.length) rows.push(h('tr', { class: 'gap' }, h('td', { colspan: 3 }, '⋯'))); continue; }
    if (/^(diff --git|index |--- |\+\+\+ |new file|deleted file|similarity|old mode|new mode|\\ No newline)/.test(line)) continue;
    if (line.startsWith('=== ')) { rows.push(h('tr', { class: 'gap' }, h('td', { colspan: 3 }, line.slice(4)))); continue; }
    if (!line && rows.length === 0) continue;
    const kind = line[0] === '+' ? 'add' : line[0] === '-' ? 'cut' : '';
    rows.push(h('tr', { class: kind }, h('td', { class: 'n' }, kind === 'add' ? '' : old || ''), h('td', { class: 'n' }, kind === 'cut' ? '' : now || ''),
      h('td', { class: 'c' }, h('span', { class: 'sr' }, { add: 'Added: ', cut: 'Removed: ' }[kind] ?? ''), visible(line.slice(1)) || ' ')));
    if (kind !== 'add' && old) old++;
    if (kind !== 'cut' && now) now++;
  }
  if (rows.at(-1)?.className === '' && !rows.at(-1).textContent.trim()) rows.pop();
  return h('div', { class: 'diff', tabindex: '0', role: 'region', 'aria-label': 'Change' }, h('table', {}, h('tbody', {}, rows)));
}

export const plusMinus = (x) => (x.added || x.removed ? h('span', { class: 'counts' }, x.added ? h('span', { class: 'plus' }, `+${x.added}`) : '', x.removed ? h('span', { class: 'minus' }, `−${x.removed}`) : '') : '');

/* ---------- what changed in the files ---------- */

// Where other modules add to the panel: each function of hooks.changesParts gets a box of its own, the room and what
// /changes answered (with `run`, or null). It is called again every time the panel is drawn.
function parts(roomId, changes) {
  const room = homeOf(roomId)?.room ?? { id: roomId };
  return hooks.changesParts.map((part) => { const box = h('div', {}); part(box, room, changes); return box; });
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
    const at = box.scrollTop;
    box.replaceChildren(
      h('p', { class: 'note' }, !found.git ? 'This folder is not a git repository, so changes cannot be shown.' : found.files.length ? [found.copy ? `Separate copy on ${found.branch}, since it was made from ${found.base}` : run ? 'Changed by this work' : `Not committed yet, on ${found.branch ?? 'no branch'}`, `${found.files.length} ${found.files.length === 1 ? 'file' : 'files'}`].join(' · ') : 'No files are changed.'),
      h('div', { class: 'row wrap' }, undo, save), error, parts(roomId, { ...found, run: run ?? null }),
      ...found.files.map((f, i) => {
        const body = h('div', {});
        const one = h('details', { class: 'file', ...(found.files.length < 6 || i < 2 ? { open: true } : {}) }, h('summary', {}, icon('chevron'), h('span', { class: 'mono' }, f.name), f.new ? h('span', { class: 'tag' }, 'new') : f.gone ? h('span', { class: 'tag' }, 'deleted') : '', plusMinus(f)), body);
        const fill = () => { if (!body.childElementCount) body.append(f.patch ? diffView(f.patch) : h('p', { class: 'note' }, 'Not shown: it is not a text file, or too long.'), f.gone ? '' : h('button', { type: 'button', class: 'unfold', onclick: () => openFile({ room: roomId, path: f.name }) }, 'Open the file')); };
        one.addEventListener('toggle', fill);
        if (one.open) fill();
        return one;
      }),
      found.cut ? h('p', { class: 'note' }, 'There is more than can be shown here.') : '');
    box.scrollTop = at;
  };
  hooks.showPanel({ id: `changes:${roomId}:${run ?? ''}`, title: 'Changes', wide: true, draw });
}

