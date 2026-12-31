// What a checking member found: at its lines, to be repaired, asked about, or left as it is.
import { h, icon } from '../../parts/element.js';
import { button, busy, plainButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { face } from '../../parts/face.js';
import { coded } from '../../parts/text.js';
import { count, label, list, visible } from '../../parts/words.js';
import { api } from '../../app/server.js';
import { hooks } from '../../app/hooks.js';
import { below, changer, find, keptRemark, remarksOf, tell } from './remarks.js';

const OPEN = ['open', 'still'];
export const isOpen = (f) => OPEN.includes(f.state);
export const where = (f) => (f.line ? `${f.path}:${f.line}` : (f.path ?? ''));
// A member's words go along as a report to check, never as if the person had said them.
export const quoted = (f) =>
  [f.title, f.why, f.fix && `Smallest repair: ${f.fix}`].filter(Boolean).join('\n').replace(/^/gm, '> ');

export function tally(found) {
  const of = (...states) => found.filter((f) => states.includes(f.state)).length;
  const parts = [
    [of(...OPEN), 'open'],
    [of('repaired'), 'repaired'],
    [of('dismissed'), 'left as it is'],
  ]
    .filter(([n]) => n)
    .map(([n, words]) => `${n} ${words}`);
  return `${count(found.length, 'finding')}: ${parts.join(', ')}`;
}

function setAside(f, view) {
  const why = h('input', { name: 'note', maxlength: 500, autocomplete: 'off' });
  dialog(
    'Leave it as it is?',
    form(
      async () => {
        Object.assign(f, await api(`/api/findings/${f.id}/dismiss`, { note: why.value.trim() || undefined }));
        close();
        view.notes();
        [...document.querySelectorAll('#panel .one')].find((el) => el.dataset.finding === String(f.id))?.focus();
      },
      h('p', {}, `“${f.title}” is set aside. ${label(f.seat)} is told, so that it is not reported again.`),
      field('Why (optional)', why),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Leave it as it is')),
    ),
  );
}

let made = 0;
function one(f, view) {
  const head = [
    h('p', { class: 'finding-title', dir: 'auto' }, f.title),
    f.weight === 'should' && isOpen(f) ? h('p', { class: 'quiet small' }, 'Worth repairing, not urgent.') : '',
  ];
  if (f.state === 'repaired')
    return h(
      'div',
      { class: 'one' },
      head,
      h(
        'p',
        { class: 'quiet small' },
        h('span', { class: 'st done' }, icon('done', 's'), 'Repaired'),
        f.note ? ` ${f.note}` : '',
      ),
    );
  if (f.state === 'dismissed')
    return h(
      'div',
      { class: 'one', tabindex: '-1', 'data-finding': f.id },
      head,
      h('p', { class: 'quiet small' }, f.note ? `You left it as it is: ${f.note}` : 'You left it as it is.'),
    );
  const said = h('p', { class: 'small', role: 'status' });
  const send = (press, to, work) =>
    busy(press, async () => {
      said.textContent = '';
      try {
        await work();
        said.className = 'small quiet';
        said.textContent = `Sent to ${label(to)}.`;
        return true;
      } catch (problem) {
        said.className = 'error';
        said.textContent = problem.message;
        return false;
      }
    });
  const question = h('textarea', { rows: 2, maxlength: 2000, dir: 'auto', id: `asking-${++made}` });
  const asking = h(
    'div',
    { class: 'f', hidden: true },
    h('label', { for: question.id }, `Your question to ${label(f.seat)}`),
    question,
    button(
      'Send question',
      async (e) => {
        if (!question.value.trim()) {
          question.focus();
          return;
        }
        if (
          // To the room of the check, where the member still knows what it saw.
          await send(e.currentTarget, f.seat, async () => {
            await api(`/api/rooms/${encodeURIComponent(f.room)}/say`, {
              text: `About your finding${f.path ? ` at \`${where(f)}\`` : ''}:\n\n${quoted(f)}\n\n${question.value.trim()}`,
              to: [f.seat],
              request_id: crypto.randomUUID(),
            });
            hooks.refresh();
          })
        ) {
          asking.hidden = true;
          question.value = '';
        }
      },
      { class: 'low' },
    ),
  );
  const who = changer();
  return h(
    'div',
    { class: 'one', tabindex: '-1', 'data-finding': f.id },
    head,
    f.why ? h('p', { class: 'words', dir: 'auto' }, coded(f.why)) : '',
    f.fix
      ? h('p', { class: 'words', dir: 'auto' }, h('span', { class: 'quiet' }, 'Smallest repair: '), coded(f.fix))
      : '',
    f.state === 'still'
      ? h(
          'p',
          {},
          h('span', { class: 'st failed' }, icon('warn', 's'), 'Still there after the repair'),
          f.note ? ` ${f.note}` : '',
        )
      : '',
    h(
      'div',
      { class: 'acts' },
      button(
        `Ask ${label(who)} to repair it`,
        (e) =>
          send(e.currentTarget, who, () =>
            tell(
              `Repair what ${label(f.seat)} found${f.path ? ` at \`${where(f)}\`` : ''}. Check it first; these are its words:\n\n${quoted(f)}`,
              who,
              { repairs: [f.id] },
            ),
          ),
        { class: 'low' },
      ),
      plainButton('Leave it as it is…', () => setAside(f, view), { class: 'low' }),
      plainButton(
        'Ask about it',
        (e) => {
          asking.hidden = !asking.hidden;
          e.currentTarget.setAttribute('aria-expanded', String(!asking.hidden));
          if (!asking.hidden) question.focus();
        },
        { class: 'low', 'aria-expanded': 'false' },
      ),
    ),
    asking,
    said,
  );
}

// Those at the same place stand together, under the names of all who found them. That two say it proves nothing.
export function findingCards(found, view, extra = () => '') {
  const places = new Map();
  for (const f of found) {
    const key = f.line ? `${f.path}:${f.line}-${f.end}` : f.id;
    places.set(key, [...(places.get(key) ?? []), f]);
  }
  return [...places.values()].map((group) => {
    const names = [...new Set(group.map((f) => f.seat))];
    return h(
      'div',
      { class: 'said', role: 'group', 'aria-label': `Finding: ${group[0].title}` },
      face(names[0], 'tiny'),
      h(
        'div',
        {},
        h('p', {}, h('b', {}, list(names.map(label))), h('span', { class: 'quiet' }, ' found this while checking')),
        group.map((f) => one(f, view)),
        extra(group[0]),
      ),
    );
  });
}

// Where a finding cannot stand at its line, say where it was meant.
export const meant = (f) =>
  f.quote == null
    ? h(
        'p',
        { class: 'quiet small' },
        f.path
          ? f.line
            ? `${f.path}: there is no such line in the files.`
            : `${f.path}: no line was named.`
          : 'No place in the files was named.',
      )
    : h(
        'div',
        {},
        h(
          'p',
          { class: 'quiet small' },
          f.at == null ? 'The lines have changed. They were:' : `At ${f.path}, line ${f.at}:`,
        ),
        h(
          'pre',
          { class: 'quote', tabindex: '0', role: 'region', 'aria-label': 'The lines that were meant' },
          h('code', {}, visible(f.quote)),
        ),
      );

// The remarks that wait and the findings stand below their lines. Where only some of a file is shown (`some`), those
// that belong elsewhere in it are left out.
export function standing(diff, path, view, some = false) {
  diff.querySelectorAll('tr.remarked').forEach((row) => row.remove());
  const lost = [];
  const places = new Map(); // row: the findings below it
  const line = (n) => diff.lines.findIndex((l) => l.kind !== 'cut' && l.now === n);
  for (const f of view.findings.filter((x) => x.path === path)) {
    let last = f.at == null ? -1 : line(f.at);
    if (last < 0) {
      lost.push(below('remarked', findingCards([f], view, meant)));
      continue;
    }
    for (let n = f.at + 1; n <= f.at + f.end - f.line; n++) {
      const next = line(n);
      if (next < 0) break;
      last = next;
    }
    const { row } = diff.lines[last];
    places.set(row, [...(places.get(row) ?? []), f]);
  }
  for (const [row, found] of places) row.after(below('remarked', findingCards(found, view)));
  for (const r of remarksOf(view.roomId).filter((x) => x.path === path)) {
    const at = find(diff.lines, r);
    const row = keptRemark(r, at < 0, view);
    if (at >= 0) diff.lines[at + r.lines.length - 1].row.after(row);
    else lost.push(row);
  }
  if (!some) diff.querySelector('tbody').prepend(...lost);
}
