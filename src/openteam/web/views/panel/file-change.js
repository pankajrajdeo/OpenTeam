// One changed file: its name with "Seen", and its lines with what was said about them.
import { h, icon } from '../../parts/element.js';
import { linkButton } from '../../parts/button.js';
import { diffView, plusMinus } from '../../parts/diff.js';
import { note } from '../../parts/notice.js';
import { unfold, unfolded } from '../../parts/move.js';
import { path } from '../../parts/path.js';
import { state } from '../../parts/state.js';
import { count } from '../../parts/words.js';
import { api } from '../../app/server.js';
import { pictureOf } from './file-names.js';
import { idOf, openFile } from './files.js';
import { findingCards, isOpen, meant, standing } from './findings.js';
import { picking } from './remarks.js';

const opened = new Map(); // conversation and file: folded or not, as the person left it

export const tagOf = (f) => {
  const word = f.new ? 'new' : f.gone ? 'deleted' : f.added === null ? 'changed' : '';
  return word ? h('span', { class: 'tag' }, word) : '';
}; // lines are counted in text only

// "Seen" is kept for each part of a file's changes, so the list of files and the reading order agree.
export async function markSeen(view, file, parts, on) {
  const before = parts.map((p) => p.seen);
  const set = (values) => {
    parts.forEach((p, i) => {
      p.seen = values(i);
    });
    file.seen = file.parts.every((p) => p.seen);
    view.count();
  };
  view.fail('');
  set(() => on);
  try {
    await api(`/api/rooms/${encodeURIComponent(view.roomId)}/seen`, {
      path: file.name,
      hashes: parts.map((p) => p.hash),
      on,
    });
  } catch (problem) {
    set((i) => before[i]);
    view.fail(problem.message);
    throw problem;
  }
}

export const seenBox = (name, on, act) => {
  const box = h('input', { type: 'checkbox', checked: on, 'aria-label': `Seen: ${name}` });
  box.addEventListener('change', () => act(box.checked, box));
  return h('label', { class: 'seen-box' }, box, h('span', { 'aria-hidden': 'true' }, 'Seen'));
};

// What stands in place of the lines, when there are none to show: a picture shows itself.
const noLines = (f, view) =>
  (!f.gone && pictureOf(f.name, view.roomId)) ||
  h(
    'p',
    { class: 'quiet small pad-in' },
    f.gone
      ? 'The file was deleted. Its lines are not shown: it was no text file, or too long.'
      : 'Its lines are not shown: it is not a text file, or too long.',
  );

// Draws the lines of `patch`; `some` when it is only a part of the file. Returns { el, redraw(), holds() }.
export function linesOf(f, patch, view, some = false) {
  if (!patch) {
    const notes = h('div', { class: 'loose' });
    const redraw = () => {
      if (!some)
        notes.replaceChildren(
          ...findingCards(
            view.findings.filter((x) => x.path === f.name),
            view,
            meant,
          ),
        );
    };
    redraw();
    return { el: h('div', {}, noLines(f, view), notes), redraw, holds: () => false };
  }
  const diff = diffView(patch, true, f.name);
  const holds = picking(diff, f.name, view);
  const redraw = () => standing(diff, f.name, view, some);
  redraw();
  return { el: diff, redraw, holds };
}

export function fileView(file, i, all, view) {
  let f = file;
  const key = `${view.roomId}/${f.name}`;
  const body = h('div', { class: 'file-body', id: `file-${view.key}-${i}` });
  let lines = null;
  let late = null; // what came while a remark was being written
  const found = () => view.findings.filter((x) => x.path === f.name && isOpen(x)).length;
  const flag = h('span', { class: 'flag' });
  // What is said of its lines: it can come later than the lines, when a check ends.
  const said = () => JSON.stringify(view.findings.filter((x) => x.path === f.name));
  let shown = said();
  const drawFlag = () => flag.replaceChildren(...(found() ? [state('failed', count(found(), 'finding'))] : []));
  const at = { room: view.roomId, path: file.name };
  const fill = () => {
    lines = linesOf(f, f.patch, view);
    body.replaceChildren(
      lines.el,
      f.gone
        ? ''
        : h(
            'p',
            { class: 'pad-in' },
            linkButton('Open the file', () => openFile(at), { 'data-open': idOf(at) }),
          ),
    );
  };
  const show = (on) => {
    if (on && !lines) fill();
    unfold(body, on);
    toggle.setAttribute('aria-expanded', String(on));
  };
  const toggle = h('button', {
    type: 'button',
    class: 'name',
    'aria-controls': body.id,
    onclick: () => {
      show(!unfolded(body));
      opened.set(key, unfolded(body));
    },
  });
  const head = () => toggle.replaceChildren(icon('right', 's'), path(f.name), tagOf(f), plusMinus(f), flag);
  const seen = seenBox(f.name, f.seen, async (on, box) => {
    opened.delete(key);
    show(!on);
    try {
      await markSeen(view, f, f.parts, on);
    } catch {
      box.checked = !on;
      show(on);
    }
  });
  head();
  drawFlag();
  const el = h(
    'section',
    { class: 'file', 'aria-label': f.name },
    h('div', { class: 'file-head' }, toggle, seen),
    body,
  );
  // On a phone what was found comes first, and the lines when they are asked for.
  const listed = view.findings.length > 0 && matchMedia('(max-width: 700px)').matches;
  show(opened.get(key) ?? (!f.seen && !listed && (all < 6 || i < 2 || found() > 0)));
  const take = (next) => {
    const same = next.patch === f.patch && next.gone === f.gone;
    f = next;
    seen.firstChild.checked = f.seen;
    if (same) {
      drawFlag();
      if (shown !== said() && !lines?.holds()) {
        shown = said();
        lines?.redraw();
      }
      return;
    }
    shown = said();
    head();
    late = null;
    lines = null;
    if (unfolded(body)) fill();
    else body.replaceChildren();
  };
  return {
    el,
    key: f.name,
    folded: () => !unfolded(body),
    fold: (on) => {
      opened.set(key, !on);
      show(!on);
    },
    redraw: () => {
      drawFlag();
      lines?.redraw();
    },
    // A remark that is being written is not taken away; the new lines wait until the person asks for them.
    update(next) {
      if (!lines?.holds() || next.patch === f.patch) {
        take(next);
        return;
      }
      if (!late)
        body.prepend(
          note(
            'This file has changed since you began to write.',
            linkButton('Show the new lines', () => {
              take(late);
              toggle.focus();
            }),
          ),
        );
      late = next;
    },
  };
}
