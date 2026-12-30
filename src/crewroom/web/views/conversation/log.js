// The conversation: messages, what was done for them, and the work that runs now.
import { h, markdown, plain } from '../../parts/text.js';
import { $, api, app, clock, date, face, hooks, icon, label, lasted, list, when } from '../../parts/ui.js';
import { ACTIVE, WORDS, TAKEN_BACK, questions, rooms, seatOf, stepsOf, timeline, waits, working } from './talk.js';
import { bring, fail, write } from './compose.js';
import { doneSteps, liveTurn, memberPanel, reveal } from './work.js';
import { changesPanel } from '../panel/changes.js';
import { fileCards, fileContext } from '../panel/viewer.js';

const said = (m) => (m.sender === 'human' ? m.text.split(/\n\n## (?:Earlier in this conversation|What GitHub says)\n/)[0] : m.text);
const lives = new Map();         // turn: its place in the conversation while it runs
const streamed = new Set();      // turns whose answer was seen while it was written

const contextOf = (m) => fileContext(m.home.room.id, m.files ?? [], { root: m.home.room.cwd });

// Long text shows its beginning until it is opened.
function prose(key, text, lines, context) {
  const box = h('div', { class: 'prose' });
  const rows = text.split('\n');
  const long = lines && (rows.length > lines * 1.5 || text.length > lines * 130);
  if (!long) { box.append(...markdown(text, context)); return box; }
  const part = h('div', { class: 'rest' });
  const button = h('button', { type: 'button', class: 'unfold' });
  const draw = () => {
    const open = app.open.has(key);
    let short = rows.slice(0, lines).join('\n').slice(0, lines * 110);
    if ((short.match(/^\s*```/gm) ?? []).length % 2) short += '\n```';
    part.replaceChildren(...markdown(open ? text : `${short} …`, context));
    button.textContent = open ? 'Show less' : 'Show all';
    button.setAttribute('aria-expanded', String(open));
  };
  button.addEventListener('click', () => { app.open.has(key) ? app.open.delete(key) : app.open.add(key); draw(); });
  draw();
  box.append(part, h('div', { class: 'fold' }, button));
  return box;
}

function folded(key, summary, m) {
  const box = h('details', app.open.has(key) ? { open: true } : {}, h('summary', {}, summary), prose(`${key}t`, m.text, 0, contextOf(m)));
  box.addEventListener('toggle', () => (box.open ? app.open.add(key) : app.open.delete(key)));
  return h('li', { class: 'line' }, box);
}

// Below a message that waits: what happens to it, and what the person can still do.
function waiting(m, held) {
  const who = list(held.seats.map(label));
  const many = held.seats.length > 1;
  const words = held.busy ? `${who} ${many ? 'read' : 'reads'} this after ${many ? 'their step' : 'its step'}.` : `${who} ${many ? 'read' : 'reads'} this next.`;
  const act = (name, path, done) => h('button', { type: 'button', class: 'unfold', onclick: async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    fail('');
    try { done(await api(`/api/messages/${m.seq}/${path}`, {})); } catch (error) { fail(error.message); button.disabled = false; }
    hooks.refresh();
  } }, name);
  const back = (was) => {
    const typed = $('text').value.trimEnd();
    bring(was.files);
    write(typed ? `${typed}\n\n${was.text}` : was.text);
  };
  return h('span', { class: 'about held' }, h('span', {}, words), h('span', {}, held.busy ? act('Tell now', 'now', () => {}) : '', held.back ? act('Take back', 'take-back', back) : ''));
}

// Pictures that stand in the text already are not shown a second time below it.
const below = (m) => (m.files ?? []).filter((f) => !(f.ref && m.text?.includes(`](${f.ref}`)));

// A notice may repeat what a member wrote, so only the address of a pull request that Crewroom knows becomes a link.
const linked = (text) => text.split(/(https:\/\/\S+)/).map((part) => (app.talk?.pulls?.some((p) => p.url === part) ? h('a', { href: part, target: '_blank', rel: 'noopener noreferrer' }, part) : part));

function entry(m, { same, last, open, turn }) {
  const key = `m${m.seq}`;
  const to = m.recipients.filter((r) => r !== 'human');
  if (m.kind === 'notice' || m.kind === 'refused') return h('li', { class: 'line' }, h('p', {}, linked(m.text)));
  if (m.sender === 'human') {
    const about = m.kind === 'answer' && m.reply_to ? 'Your answer' : m.home.room.lead ? '' : `To ${list((to.length ? to : m.home.seats.map((s) => s.name)).map(label))}`;
    const held = waits(m);
    return h('li', { class: `msg mine${held ? (held.gone ? ' gone' : ' waits') : ''}` }, h('span', { class: 'sr' }, 'You said'), m.files?.length ? fileCards(m.files, { room: m.home.room.id }) : '',
      h('div', { class: 'bubble' }, prose(key, said(m), 16)), h('span', { class: 'about' }, about, about ? ' · ' : '', when(m.at), held?.gone ? ` · ${TAKEN_BACK}` : ''),
      held && !held.gone ? waiting(m, held) : '');
  }
  if (m.kind === 'note') return folded(key, `${label(m.sender)} to ${list(to.map(label))}: ${m.text.split('\n')[0].slice(0, 90)}${m.text.length > 90 ? '…' : ''}`, m);
  if (m.kind === 'ask') return folded(key, `${m.sender === 'coordinator' ? 'The terminal' : label(m.sender)} asked ${list(to.map(label))}`, m);
  const seat = seatOf(m.home, m.sender);
  const harness = seat?.harness ?? 'crew';
  const own = seat && label(m.sender) !== label(harness) ? label(harness) : '';
  const cards = below(m);
  const text = open ? h('p', { class: 'note' }, 'Waits for your answer below.') : prose(key, m.text ?? '', m.kind === 'question' || m.home.room.lead ? 0 : last ? 14 : 5, contextOf(m));
  const who = seat ? h('button', { type: 'button', class: 'who', title: `See the work of ${label(m.sender)}`, onclick: () => memberPanel(m.home.room.id, m.sender) }, face(m.sender, harness), h('strong', {}, label(m.sender))) : [face(m.sender, harness), h('strong', {}, label(m.sender))];
  const el = h('li', { class: `msg${same ? ' same' : ''}${m.kind === 'question' ? ' asks-you' : ''}` },
    h('header', {}, who, h('span', {}, [m.kind === 'question' ? 'asks you' : '', own, last ? '' : 'earlier answer'].filter(Boolean).join(' · ')), when(m.at)),
    h('div', { class: 'body' }, turn ? doneSteps(m.home, turn) : '', text, cards.length ? fileCards(cards, { room: m.home.room.id }) : ''));
  if (app.nodes.size && m.at > Date.now() / 1000 - 20 && !streamed.has(m.turn)) reveal(text);
  return el;
}

const endLine = (run) => {
  const full = run.parent_run && /(^|: )quota: /.test(run.error ?? '');      // shared work goes on later: that is no failure
  const bad = !full && !['done', 'cancelled'].includes(run.state);
  const words = full ? 'Stopped, because the limit is used up' : bad ? `${WORDS[run.state] ?? run.state}. ${(run.error ?? '').replace(/^[a-z][\w-]*(?=: )/, label)}` : `${run.state === 'cancelled' ? 'Stopped' : 'Done'}${run.started ? ` after ${lasted(run.started, run.ended)}` : ''}`;
  return h('li', { class: `line${bad ? ' failed' : ''}` }, h('p', {}, words,
    run.edits ? h('button', { type: 'button', class: 'unfold', onclick: () => changesPanel(run.home.room.id, run.id) }, icon('edit'), `See ${run.edits === 1 ? 'the changed file' : `${run.edits} changed files`}`) : '',
    run.findings ? h('button', { type: 'button', class: 'unfold', onclick: () => changesPanel(run.home.room.id) }, `See ${run.findings === 1 ? 'the finding' : `${run.findings} findings`}`) : ''));
};

const at = (t) => (new Date(t * 1000).toDateString() === new Date().toDateString() ? clock.format(t * 1000) : `${date.format(t * 1000)}, ${clock.format(t * 1000)}`);

// Two or more runs in a row that Crewroom started and that found nothing new become one row.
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
    out.push(keyed(key, group.map((x) => x.sig).join(), () => {
      const words = `Looked ${runs.length} times between ${at(quiet.get(runs[0]).started)} and ${at(quiet.get(runs.at(-1)).started)}. Nothing new.`;
      const box = h('details', app.open.has(key) ? { open: true } : {}, h('summary', {}, words), h('ol', {}, group.map((x) => x.el)));
      box.addEventListener('toggle', () => (box.open ? app.open.add(key) : app.open.delete(key)));
      return h('li', { class: 'line quiet-runs' }, box);
    }));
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
    if (node?.sig !== sig) { node = { sig, el: make() }; app.nodes.set(key, node); }
    keep.add(key);
    return node.el;
  };
  const put = (key, sig, make, run) => items.push({ el: keyed(key, sig, make), sig: `${key}:${sig}`, run });
  const final = new Map();
  const teller = new Map();      // turn: the message that shows its steps
  for (const m of all) {
    if (m.kind === 'answer' && m.sender !== 'human') final.set(`${m.run}/${m.sender}`, m.seq);
    if (m.turn && ['answer', 'question'].includes(m.kind)) teller.set(m.turn, m.seq);
  }
  const ends = new Map();
  const silent = [];             // turns that did something and said nothing
  for (const r of rooms()) {
    for (const run of r.runs) if (!ACTIVE.includes(run.state)) {
      const edits = new Set((r.steps ?? []).filter((s) => s.run === run.id && s.kind === 'edit' && s.state === 'done').map((s) => s.title)).size;
      ends.set(all.findLast((m) => m.home === r && m.run === run.id)?.seq, { ...run, home: r, edits });
    }
    for (const t of r.turns) if (t.ended && !teller.has(t.id) && stepsOf(r, t.id).length) silent.push({ at: t.ended, turn: t, home: r });
  }
  silent.sort((a, b) => a.at - b.at);
  const quiet = (until) => { while (silent.length && silent[0].at < until) { const s = silent.shift(); put(`t${s.turn.id}`, 'done', () => h('li', { class: 'line' }, doneSteps(s.home, s.turn, label(s.turn.seat))), s.turn.run); } };
  const waiting = questions();
  let before = null;
  for (const m of all) {
    quiet(m.at);
    const last = m.kind !== 'answer' || final.get(`${m.run}/${m.sender}`) === m.seq;
    const turn = m.turn && teller.get(m.turn) === m.seq ? m.home.turns.find((t) => t.id === m.turn && t.state !== 'running') : null;
    const count = turn ? stepsOf(m.home, turn.id).length : 0;
    const same = !!before && !count && before.sender === m.sender && before.home === m.home && before.kind === m.kind && !['notice', 'note', 'ask'].includes(m.kind) && m.sender !== 'human' && m.at - before.at < 300;
    const open = waiting[0]?.seq === m.seq;
    put(m.seq, `${last}${same}${open}${count}${m.text?.length}${m.files?.length}${JSON.stringify(waits(m))}`, () => entry(m, { same, last, open, turn: count ? turn : null }), m.run);
    before = m;
    const run = ends.get(m.seq);
    if (run) {
      const long = run.started && run.ended - run.started >= 10;
      if (run.state !== 'done' || run.edits || run.findings || (long && !run.parent_run)) { put(`r${run.id}`, `${run.state}${run.edits}/${run.findings}`, () => endLine(run), run.id); before = null; }
    }
  }
  quiet(Infinity);
  if (app.sending && app.sending.id === app.id) put('sending', app.sending.text, () => h('li', { class: 'msg mine sending' }, app.sending.files?.length ? fileCards(app.sending.files, {}) : '', h('div', { class: 'bubble' }, h('div', { class: 'prose' }, plain(app.sending.text))), h('span', { class: 'about' }, 'Sending…')));
  const now = working();
  for (const { room, turn } of now) {
    put(`l${turn.id}`, String(turn.attempt), () => { const live = liveTurn(room, turn); lives.set(turn.id, live); return live.el; });
    lives.get(turn.id)?.update();
    if (room.live?.[turn.id]?.text) streamed.add(turn.id);
  }
  for (const id of lives.keys()) if (!now.some(({ turn }) => turn.id === id)) lives.delete(id);
  const out = foldQuiet(items, keyed);
  for (const key of app.nodes.keys()) if (!keep.has(key)) app.nodes.delete(key);
  // Only what changed is touched, so selected text and focus stay.
  out.forEach((el, i) => { if (log.children[i] !== el) log.insertBefore(el, log.children[i] ?? null); });
  while (log.children.length > out.length) log.lastElementChild.remove();
  const newest = all.at(-1);
  const grew = (newest?.seq ?? 0) > app.seen;
  app.seen = Math.max(app.seen, newest?.seq ?? 0);
  if (!all.length && !app.sending) $('jump').hidden = true;
  else if (first || near || app.sending) bottom();
  else if (grew) $('jump').hidden = false;
  if (grew && !first && newest.sender !== 'human' && !['notice', 'note', 'ask'].includes(newest.kind)) $('announce').textContent = `${label(newest.sender)} ${newest.kind === 'question' ? 'asks you something' : 'answered'}.`;
}

// News of a step or of text: only the running turns are touched. Many of them come in one moment.
let due = 0;
export function drawLive() {
  if (due) return;
  due = requestAnimationFrame(() => {
    due = 0;
    for (const { room, turn } of working()) {
      if (!lives.has(turn.id)) return hooks.redraw();
      lives.get(turn.id).update();
      if (room.live?.[turn.id]?.text) streamed.add(turn.id);
    }
  });
}

// While pinned, the newest message stays in view, also when text above it takes its real height later.
export function bottom() {
  app.pinned = true;
  $('scroll').scrollTop = $('scroll').scrollHeight;
  $('jump').hidden = true;
}
