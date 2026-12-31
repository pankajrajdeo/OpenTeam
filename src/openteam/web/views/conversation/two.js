// Two who check each other: their first answers side by side, also while they are written, then what each says to the other, and below
// both where they agree and where they differ. The server joins that from what the two handed in (crew/comparing.py); nothing is guessed
// here. A check that could not be read stands in the conversation as the text it is.
import { h } from '../../parts/element.js';
import { face } from '../../parts/face.js';
import { count, label, list } from '../../parts/words.js';
import { rooms } from './talk.js';
import { liveTurn } from './live.js';
import { opened, prose } from './message.js';
import { doneSteps } from './steps.js';
import { fileContext } from '../panel/viewer.js';

const LIVE = ['queued', 'running'];

// Every such run of the conversation: { run, room, two, slots: [{ name, answer, writes, check, checks }] }. `answer` and `check` are messages, the others turns at work.
export function pairs(all) {
  return rooms().flatMap((room) =>
    room.runs
      .filter((run) => run.two)
      .map((run) => {
        const { two } = run;
        const turn = (name, round) =>
          room.turns.findLast(
            (t) => t.run === run.id && t.seat === name && t.round === round && ['round', 'inbox'].includes(t.kind),
          );
        const said = (name, round) => {
          const own = new Set(
            room.turns.filter((t) => t.run === run.id && t.seat === name && t.round === round).map((t) => t.id),
          );
          return all.findLast((m) => m.kind === 'answer' && own.has(m.turn));
        };
        const slots = two.names.map((name) => {
          const [first, then] = [turn(name, two.open), turn(name, two.settle)];
          return {
            name,
            first,
            then,
            answer: said(name, two.open),
            check: two.read.includes(name) ? said(name, two.settle) : null,
          };
        });
        const ended = !LIVE.includes(run.state) && run.state !== 'needs_input';
        return {
          run,
          room,
          two,
          slots,
          ended,
          holds: new Set(slots.flatMap((s) => [s.answer?.seq, s.check?.seq]).filter(Boolean)),
        };
      }),
  );
}

/* ---------- where they agree and differ ---------- */

const words = (text) => h('p', { dir: 'auto' }, text);
const side = (name, { text, why }) =>
  h(
    'div',
    {},
    h('p', { class: 'by' }, face(name, 'tiny'), h('b', {}, label(name))),
    words(text || why || 'Does not agree.'),
    text && why ? h('p', { class: 'quiet small', dir: 'auto' }, why) : '',
  );

function compared({ run, two }) {
  const { agree, differ, left, read, names } = two;
  const id = `two-${run.id}`;
  if (!read.length)
    return h(
      'p',
      { class: 'quiet small' },
      'The two did not hand in a list of where they agree. What each wrote after checking stands below.',
    );
  const alone = read.length < 2 && names.find((n) => !read.includes(n));
  return h(
    'section',
    { class: 'compared', 'aria-label': 'Where they agree and where they differ' },
    agree.length
      ? [
          h('h2', { id: `${id}-same` }, 'They agree on'),
          h(
            'ul',
            { class: 'same', 'aria-labelledby': `${id}-same` },
            agree.map((row) =>
              h(
                'li',
                { dir: 'auto' },
                words(row.text),
                row.changed
                  ? h('p', { class: 'quiet small' }, `${label(row.changed)} thought otherwise before the check.`)
                  : '',
              ),
            ),
          ),
        ]
      : '',
    differ.length
      ? [
          h('h2', { id: `${id}-differ` }, 'They differ on'),
          h(
            'ul',
            { class: 'differ', 'aria-labelledby': `${id}-differ` },
            differ.map((row) =>
              h(
                'li',
                {},
                names.map((n) => side(n, row.sides[n])),
              ),
            ),
          ),
        ]
      : h('p', {}, 'They found no difference. Two can still be wrong in the same way.'),
    left || alone
      ? h(
          'p',
          { class: 'quiet small' },
          [
            left && `${count(left, 'statement')} ${left > 1 ? 'were' : 'was'} not compared.`,
            alone && `The list comes from ${label(read[0])} alone. What ${label(alone)} wrote stands below.`,
          ]
            .filter(Boolean)
            .join(' '),
        )
      : '',
  );
}

/* ---------- the two ---------- */

const quiet = (name, says) =>
  h(
    'li',
    { class: 'msg' },
    face(name),
    h('header', {}, h('b', { class: 'cut' }, label(name))),
    h('div', { class: 'body' }, h('p', { class: 'quiet' }, says)),
  );
const why = (turn, ended) =>
  !ended && (!turn || LIVE.includes(turn.state))
    ? 'Waits to start'
    : turn?.state === 'cancelled'
      ? 'Was stopped'
      : `Did not answer${turn?.error ? `: ${turn.error}` : ''}`;

// `entryOf(message)` gives { sig, make }, as everywhere in the conversation; `lives` holds what is drawn again with each piece of text.
export function pairRow(names) {
  const cells = names.map(() => ({ el: h('ol', {}), kept: new Map() }));
  const below = h('div', { class: 'below' });
  let drawn = '';
  const el = h(
    'li',
    { class: 'duo' },
    h(
      'ul',
      { class: 'sides', 'aria-label': `The answers of ${list(names.map(label))}` },
      cells.map((c) => h('li', {}, c.el)),
    ),
    below,
  );
  function update(pair, entryOf, lives) {
    const { room, slots, ended } = pair;
    slots.forEach((slot, i) => {
      const cell = cells[i];
      const other = label(names[1 - i]);
      const rows = [];
      const keep = (key, make) => {
        const row = cell.kept.get(key) ?? make();
        cell.kept.set(key, row);
        rows.push([key, row]);
      };
      const live = (turn, says) => {
        keep(`l${turn.id}.${turn.attempt}`, () => {
          const one = liveTurn(room, turn, says);
          lives.set(turn.id, one);
          return one.el;
        });
        lives.get(turn.id)?.update();
      };
      if (slot.answer) {
        const { sig, make } = entryOf(slot.answer);
        keep(`m${slot.answer.seq}${sig}`, make);
      } else if (slot.first?.state === 'running') live(slot.first);
      else {
        const says = why(slot.first, ended);
        keep(says, () => quiet(slot.name, says));
      }
      if (slot.then?.state === 'running') live(slot.then, `Checks the answer of ${other}`);
      else if (slot.check)
        keep(`c${slot.check.seq}`, () =>
          h(
            'li',
            { class: 'line' },
            opened(`c${slot.check.seq}`, 'The answer after the check', () =>
              h(
                'div',
                { class: 'after-check' },
                doneSteps(room, slot.then),
                prose(
                  `c${slot.check.seq}t`,
                  slot.check.text,
                  0,
                  fileContext(room.room.id, slot.check.files ?? [], { root: room.room.cwd }),
                ),
              ),
            ),
          ),
        );
      for (const key of cell.kept.keys()) if (!rows.some(([k]) => k === key)) cell.kept.delete(key);
      rows.forEach(([, row], n) => {
        if (cell.el.children[n] !== row) cell.el.insertBefore(row, cell.el.children[n] ?? null);
      });
      while (cell.el.children.length > rows.length) cell.el.lastElementChild.remove();
    });
    const lists = ended && pair.two.asked && slots.every((s) => s.answer);
    const now = lists ? JSON.stringify(pair.two) : '';
    if (now !== drawn) {
      drawn = now;
      below.replaceChildren(lists ? compared(pair) : '');
    }
  }
  return { el, update };
}
