// Remarks on lines of a change: picking the lines, writing, keeping until they are sent, and where they stand afterwards.
import { $, h } from '../../parts/element.js';
import { button, plainButton, busy } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { label } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { leadRoom, rooms } from '../conversation/talk.js';

/* ---------- kept in this browser until they are sent, like drafts ---------- */

const conversation = (roomId) => app.talk?.ref ?? roomId;
const kept = () => store.read('remarks', (v) => v && typeof v === 'object' && !Array.isArray(v), {});
export const remarksOf = (roomId) => {
  const all = kept()[conversation(roomId)];
  return Array.isArray(all) ? all : [];
};
export function keepRemarks(roomId, list) {
  const all = kept();
  if (list.length) all[conversation(roomId)] = list;
  else delete all[conversation(roomId)];
  store.write('remarks', Object.keys(all).length ? all : null);
}
export const dropRemark = (roomId, id) =>
  keepRemarks(
    roomId,
    remarksOf(roomId).filter((x) => x.id !== id),
  );

const span = (r) => (r.from === r.to ? `line ${r.from}` : `lines ${r.from} to ${r.to}`);
export const spoken = (r) => (r.side === 'old' ? `removed ${span(r)}` : span(r));

// What the member reads. The lines are quoted, so it still says what was meant when the numbers have moved since.
export function message(remarks) {
  return remarks
    .map((r) => {
      const fence = r.lines.some((l) => l.includes('```')) ? '~~~~' : '```';
      return `\`${r.path}:${r.from === r.to ? r.from : `${r.from}-${r.to}`}\`${r.side === 'old' ? ' (removed lines, old numbering)' : ''}\n${fence}diff\n${r.lines.join('\n')}\n${fence}\n${r.words}`;
    })
    .join('\n\n');
}

function range(path, rows) {
  const there = rows.filter((l) => l.kind !== 'cut');
  const numbers = there.length ? there.map((l) => l.now) : rows.map((l) => l.old);
  return {
    path,
    side: there.length ? 'new' : 'old',
    from: numbers[0],
    to: numbers.at(-1),
    lines: rows.map((l) => l.text),
  };
}

// Where the quoted lines stand now: at their number, else anywhere in the file, else nowhere.
export function find(lines, r) {
  const fits = (i) => r.lines.every((text, n) => lines[i + n]?.text === text);
  const at = lines.findIndex((l, i) => (r.side === 'old' ? l.old : l.now) === r.from && fits(i));
  return at >= 0 ? at : lines.findIndex((l, i) => fits(i));
}

/* ---------- who gets it ---------- */

export const seats = () => [...new Set(rooms().flatMap((r) => r.seats.map((s) => s.name)))];
// The member who changed the files last.
export function changer(run) {
  const edits = rooms()
    .flatMap((r) => r.steps ?? [])
    .filter((s) => s.kind === 'edit' && s.state === 'done' && (!run || s.run === run))
    .sort((a, b) => a.id - b.id);
  return (
    edits.at(-1)?.seat ??
    rooms()
      .flatMap((r) => r.seats)
      .find((s) => s.write)?.name ??
    leadRoom()?.seats[0]?.name ??
    'lead'
  );
}

export async function tell(text, to, more = {}) {
  await api('/api/thread', {
    origin_ref: app.talk.ref,
    text,
    to: [to === 'lead' ? 'crew' : to],
    request_id: crypto.randomUUID(),
    ...more,
  });
  $('announce').textContent = `Sent to ${label(to)}.`;
  hooks.refresh();
}

/* ---------- what somebody says below a line ---------- */

const saying = (who, ...content) => h('div', { class: 'said' }, face(who, 'tiny'), h('div', {}, content));
export const below = (cls, content) =>
  h('tr', { class: cls }, h('td', { colspan: 3 }, h('div', { class: 'saying' }, content)));

let made = 0;
// A click or tap on a line number picks the line, a second one extends to it, and a mouse may drag over several.
// Returns whether a remark is being written.
export function picking(diff, path, view) {
  const { lines } = diff;
  let picked = null; // { anchor, from, to } as places in `lines`
  let drag = null;
  let dragged = false;
  const id = `remark-${++made}`;
  const error = h('p', { class: 'error', role: 'alert', id: `${id}-error`, hidden: true });
  const title = h('label', { for: id });
  const words = h('textarea', { id, rows: 2, maxlength: 4000, dir: 'auto', 'aria-describedby': error.id });
  const add = button(
    'Keep remark',
    () => {
      if (!words.value.trim()) {
        words.focus();
        return;
      }
      keepRemarks(view.roomId, [
        ...remarksOf(view.roomId),
        { id: crypto.randomUUID(), ...what(), words: words.value.trim() },
      ]);
      clear();
      view.remarks();
    },
    { class: 'low' },
  );
  const ask = button(
    '',
    () =>
      busy(ask, async () => {
        if (!words.value.trim()) {
          words.focus();
          return;
        }
        error.hidden = true;
        try {
          await tell(message([{ ...what(), words: words.value.trim() }]), view.to());
          clear();
        } catch (problem) {
          error.textContent = problem.message;
          error.hidden = false;
        }
      }),
    { class: 'low' },
  );
  const form = below(
    'remarking',
    saying(
      'human',
      title,
      words,
      error,
      h(
        'div',
        { class: 'acts' },
        add,
        ask,
        plainButton('Cancel', () => clear(), { class: 'low' }),
      ),
    ),
  );

  const mark = (from, to) =>
    lines.forEach((l, i) => {
      const on = i >= from && i <= to;
      l.row.classList.toggle('picked', on);
      l.row.querySelector('td.n button')?.setAttribute('aria-pressed', String(on));
    });
  const what = () => range(path, lines.slice(picked.from, picked.to + 1));
  function show() {
    mark(picked.from, picked.to);
    title.textContent = `Your remark on ${spoken(what())}`;
    ask.textContent = `Send to ${label(view.to())} now`;
    lines[picked.to].row.after(form);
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
    addEventListener(
      'pointerup',
      () => {
        const { from, to } = drag;
        drag = null;
        if (from === to) return;
        dragged = true;
        pick(to, from);
        words.focus({ preventScroll: true });
      },
      { once: true },
    );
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
    if (dragged) {
      dragged = false;
      return;
    }
    pick(i);
    // A mouse goes on to type; a finger or a keyboard may still pick the other end.
    if (picked && e.pointerType === 'mouse') words.focus({ preventScroll: true });
  });
  diff.addEventListener('keydown', (e) => {
    const number = e.target.closest('td.n button');
    if (!number) return;
    if (e.key === 'Escape') {
      if (picked && !words.value.trim()) {
        e.preventDefault();
        e.stopPropagation();
        clear();
      }
      return;
    }
    const by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const i = lines.findIndex((l) => l.row.contains(number)) + by;
    const next = lines[i]?.row.querySelector('button');
    if (!next) return;
    if (e.shiftKey) pick(i, picked?.anchor ?? i - by);
    number.tabIndex = -1;
    next.tabIndex = 0;
    next.focus();
  });
  words.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && !e.isComposing) {
      e.preventDefault();
      add.click();
      return;
    }
    if (e.key !== 'Escape') return;
    e.preventDefault(); // Escape keeps what was typed
    e.stopPropagation();
    if (!words.value.trim()) clear();
  });
  return () => !!picked;
}

// A remark that waits, at its lines or, when they are gone, before them.
export const keptRemark = (r, lost, view) =>
  below(
    'remarked',
    saying(
      'human',
      h(
        'p',
        {},
        h('b', {}, `Your remark on ${spoken(r)}`),
        h('span', { class: 'quiet' }, lost ? ' The lines have changed since.' : ' Not sent yet'),
      ),
      h('p', { class: 'words', dir: 'auto' }, r.words),
      h(
        'div',
        { class: 'acts' },
        plainButton(
          'Remove',
          () => {
            dropRemark(view.roomId, r.id);
            view.remarks();
          },
          { class: 'low', 'aria-label': `Remove your remark on ${spoken(r)}` },
        ),
      ),
    ),
  );
