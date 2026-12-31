// The conversation as a list that changes only where something is new: messages, ends of tasks, and the work that runs now.
import { $, h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { ACTIVE, questions, rooms, stepsOf, timeline, waits, working } from './talk.js';
import { took } from './did.js';
import { doneSteps } from './steps.js';
import { liveTurn } from './live.js';
import { alone, endRow, endWords, entry, quietRow, sendingRow } from './message.js';
import { announce } from '../notices.js';
import { backRow, moreOf } from './back.js';
import { beganRow, branchedRow } from './branches.js';
import { pairRow, pairs } from './two.js';

const lives = new Map(); // turn: its place in the conversation while it runs
const sides = new Map(); // run: its two answers beside each other
const going = new Map(); // run: whether it was at work when it was last drawn

// Two or more runs in a row that OpenTeam started and that found nothing new become one row.
function foldQuiet(items, keyed) {
  const quiet = new Map(rooms().flatMap((r) => r.runs.filter((run) => run.quiet).map((run) => [run.id, run])));
  const out = [];
  for (let i = 0; i < items.length;) {
    let j = i;
    while (j < items.length && quiet.has(items[j].run)) j++;
    const group = items.slice(i, j);
    const runs = [...new Set(group.map((x) => x.run))];
    if (runs.length < 2) {
      j = Math.max(j, i + 1);
      out.push(...items.slice(i, j).map((x) => x.el));
      i = j;
      continue;
    }
    const key = `q${runs[0]}`;
    out.push(
      keyed(key, group.map((x) => x.sig).join(), () =>
        quietRow(
          key,
          quiet.get(runs[0]),
          quiet.get(runs.at(-1)),
          runs.length,
          group.map((x) => x.el),
        ),
      ),
    );
    i = j;
  }
  return out;
}

export function drawLog() {
  const near = app.pinned;
  const log = $('log');
  const all = app.talk ? timeline() : [];
  const first = !app.nodes.size;
  const keep = new Set();
  const items = [];
  const keyed = (key, sig, make) => {
    let node = app.nodes.get(key);
    if (node?.sig !== sig) {
      node = { sig, el: make() };
      app.nodes.set(key, node);
    }
    keep.add(key);
    return node.el;
  };
  const put = (key, sig, make, run) => items.push({ el: keyed(key, sig, make), sig: `${key}:${sig}`, run });
  const final = new Map();
  const work = (m) => `${m.run ?? `c${m.seq}`}/${m.sender}`; // what a branch took over belongs to no work here
  const teller = new Map(); // turn: the message that shows its steps
  for (const m of all) {
    if (m.kind === 'answer' && m.sender !== 'human') final.set(work(m), m.seq);
    if (m.turn && ['answer', 'question'].includes(m.kind)) teller.set(m.turn, m.seq);
  }
  const ends = new Map();
  const silent = []; // turns that did something and said nothing
  for (const r of rooms()) {
    for (const run of r.runs)
      if (!ACTIVE.includes(run.state)) {
        const edits = new Set(
          (r.steps ?? [])
            .filter((s) => s.run === run.id && s.kind === 'edit' && s.state === 'done')
            .map((s) => s.title),
        ).size;
        // Below the last thing that is shown of it. What failed before anybody spoke stands below what was asked.
        const last =
          all.findLast((m) => m.home === r && m.run === run.id) ?? all.findLast((m) => m.at <= run.ended) ?? all.at(-1);
        const asked = all.findLast((m) => m.sender === 'human' && m.run === run.id)?.text;
        ends.set(last?.seq, [...(ends.get(last?.seq) ?? []), { ...run, home: r, edits, asked }]);
      }
    for (const t of r.turns)
      if (t.ended && !teller.has(t.id) && stepsOf(r, t.id).length) silent.push({ at: t.ended, turn: t, home: r });
  }
  silent.sort((a, b) => a.at - b.at);
  const tell = (s) =>
    put(
      `t${s.turn.id}`,
      'done',
      () => h('li', { class: 'line' }, doneSteps(s.home, s.turn, label(s.turn.seat))),
      s.turn.run,
    );
  const quiet = (until) => {
    while (silent.length && silent[0].at < until) tell(silent.shift());
  };
  const waiting = questions();
  const two = pairs(all);
  // Below what was asked, in the place of the row that says that the lead asked the two.
  const beside = (pair) => {
    const entryOf = (m) => {
      const turn = m.home.turns.find((t) => t.id === m.turn && t.state !== 'running');
      const count = turn ? stepsOf(m.home, turn.id).length : 0;
      return {
        sig: `${count}${m.text.length}${m.files?.length}${pair.ended}`,
        make: () =>
          entry(m, {
            same: false,
            last: true,
            open: false,
            turn: count ? turn : null,
            more: moreOf(m, null, pair.ended),
          }),
      };
    };
    const key = `p${pair.run.id}`;
    put(
      key,
      '',
      () => {
        const row = pairRow(pair.two.names);
        sides.set(key, row);
        return row.el;
      },
      pair.run.id,
    );
    sides.get(key).update(pair, entryOf, lives);
  };
  let before = null;
  const usual = (m) => {
    const last = m.kind !== 'answer' || final.get(work(m)) === m.seq;
    const turn =
      m.turn && teller.get(m.turn) === m.seq
        ? m.home.turns.find((t) => t.id === m.turn && t.state !== 'running')
        : null;
    const count = turn ? stepsOf(m.home, turn.id).length : 0;
    const same =
      !!before &&
      !count &&
      before.sender === m.sender &&
      before.home === m.home &&
      before.kind === m.kind &&
      !['notice', 'note', 'ask'].includes(m.kind) &&
      m.sender !== 'human' &&
      m.at - before.at < 300;
    const open = waiting[0]?.seq === m.seq;
    const held = waits(m);
    put(
      m.seq,
      `${last}${same}${open}${count}${m.text?.length}${m.files?.length}${JSON.stringify(held)}${m.back ? `${m.back.state}${m.back.can_undo}` : ''}${m.kind === 'notice' ? app.me?.needs_tools : ''}${m.branched ? JSON.stringify(m.branched) : ''}`,
      () =>
        m.back
          ? backRow(m)
          : m.branched
            ? branchedRow(m.branched)
            : app.talk.branch?.notices[0] === m.seq
              ? beganRow(m)
              : entry(m, { same, last, open, held, turn: count ? turn : null, more: moreOf(m, held, last) }),
      m.run,
    );
    before = m;
  };
  for (const m of all) {
    quiet(m.at);
    const pair = two.find((p) => p.holds.has(m.seq) || (m.kind === 'ask' && m.run === p.run.id && !p.drawn));
    if (!pair || m.sender === 'human') usual(m);
    if (pair) {
      if (!pair.drawn) beside(pair);
      pair.drawn = true;
      before = null;
    }
    for (const run of ends.get(m.seq) ?? []) {
      for (const s of silent.filter((x) => x.home === run.home && x.turn.run === run.id)) {
        silent.splice(silent.indexOf(s), 1);
        tell(s);
      }
      const long = !run.parent_run && run.started && run.ended - run.started >= 10 && !alone(run); // one member that only answered has said it all
      const used = run.parent_run ? '' : took(run);
      if (run.state !== 'done' || run.edits || run.changed || run.findings || run.did || used || long) {
        put(
          `r${run.id}`,
          `${run.state}${run.edits}${run.changed}/${run.findings}${used}${JSON.stringify(run.did)}`,
          () => endRow(run),
          run.id,
        );
        before = null;
      }
    }
  }
  quiet(Infinity);
  const mine = app.sending.get(app.id ?? '');
  if (mine) put('sending', mine.text, () => sendingRow(mine));
  const now = working();
  const placed = new Set(two.flatMap((p) => p.slots.flatMap((s) => [s.first?.id, s.then?.id])));
  for (const { room, turn } of now) {
    if (placed.has(turn.id)) continue;
    put(`l${turn.id}`, String(turn.attempt), () => {
      const live = liveTurn(room, turn);
      lives.set(turn.id, live);
      return live.el;
    });
    lives.get(turn.id)?.update();
  }
  for (const id of lives.keys()) if (!now.some(({ turn }) => turn.id === id)) lives.delete(id);
  const out = foldQuiet(items, keyed);
  for (const key of app.nodes.keys())
    if (!keep.has(key)) {
      app.nodes.delete(key);
      sides.delete(key);
    }
  // Only what changed is touched, so selected text and focus stay.
  out.forEach((el, i) => {
    if (log.children[i] !== el) log.insertBefore(el, log.children[i] ?? null);
  });
  while (log.children.length > out.length) log.lastElementChild.remove();
  const newest = all.at(-1);
  const grew = (newest?.seq ?? 0) > app.seen;
  app.seen = Math.max(app.seen, newest?.seq ?? 0);
  if (!all.length && !mine) $('jump').hidden = true;
  else if (first || near || mine) bottom();
  else if (grew) $('jump').hidden = false;
  tellNews(first, grew ? newest : null);
}

// For who does not see the page: a new answer, and the end of a task that brought none.
function tellNews(first, newest) {
  let words =
    newest && newest.sender !== 'human' && !['notice', 'note', 'ask'].includes(newest.kind)
      ? `${label(newest.sender)} ${newest.kind === 'question' ? 'asks you something' : 'answered'}.`
      : '';
  if (first) going.clear();
  for (const run of rooms().flatMap((r) => r.runs)) {
    const now = ACTIVE.includes(run.state);
    if (going.get(run.id) && !now && !run.parent_run && (run.state !== 'done' || !words))
      words = `${endWords(run)}.${run.state === 'failed' && run.error ? ` ${run.error}` : ''}`;
    going.set(run.id, now);
  }
  if (words && !first) announce(words);
}

// News of a step or of text: only the running turns are touched. Many of them come in one moment.
let due = 0;
export function drawLive() {
  if (due) return;
  due = requestAnimationFrame(() => {
    due = 0;
    for (const { turn } of working()) {
      if (!lives.has(turn.id)) return hooks.redraw();
      lives.get(turn.id).update();
    }
  });
}

// While pinned, the newest message stays in view, also when text above it takes its real height later.
export function bottom() {
  app.pinned = true;
  $('scroll').scrollTop = $('scroll').scrollHeight;
  $('jump').hidden = true;
}
