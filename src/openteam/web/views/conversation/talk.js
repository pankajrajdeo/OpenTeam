// The open conversation: its rooms, runs, turns, steps and questions, and what the events change in it.
import { label, list } from '../../parts/words.js';
import { app, named, ready } from '../../app/state.js';

export const ACTIVE = ['queued', 'running', 'needs_input'];
export const WORDS = {
  needs_input: 'Waits for you',
  running: 'Working',
  queued: 'Waiting to start',
  failed: 'Failed',
  timeout: 'Ran out of time',
  cancelled: 'Stopped',
  partial: 'Partly done',
  done: 'Done',
  idle: '',
};

// The same in the list: the kind of the sign, and the word.
export const STATES = {
  queued: ['next', WORDS.queued],
  failed: ['failed', WORDS.failed],
  timeout: ['failed', WORDS.timeout],
  partial: ['failed', WORDS.partial],
  cancelled: ['stopped', WORDS.cancelled],
};
export const CHAT = { slack: 'Slack', teams: 'Microsoft Teams', telegram: 'Telegram' };

export const rooms = () => app.talk?.rooms ?? [];
const latest = (room) => room.runs.at(-1);
export const active = (room) => (ACTIVE.includes(latest(room)?.state) ? latest(room) : null);
export const seatOf = (room, name) => room.seats.find((s) => s.name === name);
export const homeOf = (id) => rooms().find((r) => r.room.id === id);
export const leadRoom = () => rooms().find((r) => r.room.lead) ?? rooms().at(-1);
export const projectRoom = () => rooms().find((r) => r.room.project) ?? rooms()[0];
export const stepsOf = (room, turn) => (room.steps ?? []).filter((s) => s.turn === turn);
export const working = () =>
  rooms().flatMap((room) => room.turns.filter((t) => t.state === 'running').map((turn) => ({ room, turn })));

// Questions that wait for an answer, the oldest first. A group's question also stands in the lead's room, as a copy.
export function questions() {
  const out = [];
  const ids = new Set(rooms().flatMap((r) => r.messages.map((m) => m.seq)));
  for (const room of rooms()) {
    const run = active(room);
    if (!run) continue;
    const here = room.messages.filter((m) => m.run === run.id);
    const closed = new Set(here.filter((m) => m.kind !== 'question').map((m) => m.reply_to));
    for (const m of here)
      if (m.kind === 'question' && !closed.has(m.seq) && !(m.reply_to && ids.has(m.reply_to)))
        out.push({ ...m, room, run });
  }
  return out.sort((a, b) => a.seq - b.seq);
}

// Tool servers that a member asked for and that nobody has answered.
export const toolAsks = () =>
  rooms()
    .flatMap((room) => room.tool_asks ?? [])
    .filter((a) => a.state === 'open' && !a.has);
export const approvals = () =>
  rooms()
    .flatMap((room) => (room.approvals ?? []).filter((a) => a.state === 'pending').map((a) => ({ ...a, home: room })))
    .sort((a, b) => a.id - b.id);

const TAKEN_BACK = 'Taken back before anyone read it.';

// A message of the person that was sent to wait: who has not read it, whether one of them is at work, and whether nobody has.
export function waits(m) {
  if (m.sender !== 'human' || m.kind !== 'ask') return null;
  const { turns, messages } = m.home;
  if (messages.some((x) => x.reply_to === m.seq && x.text === TAKEN_BACK)) return { gone: true };
  const holding = turns.filter((t) => t.run === m.run && (t.seqs?.includes(m.seq) || t.told?.includes(m.seq)));
  const unread = holding.filter((t) => t.state === 'queued' && !t.started);
  if (!unread.length) return null;
  const seats = [...new Set(unread.map((t) => t.seat))];
  return {
    seats,
    busy: turns.some((t) => t.state === 'running' && seats.includes(t.seat)),
    back: unread.length === holding.length,
  };
}

// The same words are kept in more than one room when a group works for the lead: show them once.
export function timeline() {
  const all = rooms().flatMap((room) => room.messages.map((m) => ({ ...m, home: room })));
  const seqs = new Set(all.map((m) => m.seq));
  const copies = new Set(
    all.filter((m) => m.kind === 'question' && m.reply_to && seqs.has(m.reply_to)).map((m) => m.seq),
  );
  const shown = new Set(rooms().flatMap((r) => r.runs.map((run) => run.id)));
  const paused = new Set(rooms().flatMap((r) => r.turns.filter((t) => t.paused).map((t) => t.id))); // the line over the message box says it
  const answers = new Set(rooms().flatMap((r) => r.runs.filter((run) => run.answers).map((run) => run.id))); // a question to one who has finished
  const wrote = new Map();
  for (const m of all)
    if (['note', 'answer'].includes(m.kind)) {
      const key = `${m.sender}|${m.text}`;
      if (!(wrote.get(key) < m.seq)) wrote.set(key, m.seq);
    }
  const errors = new Map(
    rooms().flatMap((r) =>
      r.runs.filter((run) => ['failed', 'timeout'].includes(run.state)).map((run) => [run.id, run.error ?? '']),
    ),
  );
  const backs = rooms().flatMap((room) =>
    (room.backs ?? []).map((back) => ({
      seq: back.seq,
      at: back.at,
      kind: 'notice',
      sender: 'openteam',
      recipients: [],
      text: '',
      home: room,
      back,
    })),
  );
  const told = new Set(backs.flatMap((m) => m.back.seqs)); // the same words for the members, in each of their rooms
  const { branch, branches = [] } = app.talk ?? {};
  const began = branches.map((b) => ({
    seq: b.seq + 0.5,
    at: b.at,
    kind: 'notice',
    sender: 'openteam',
    recipients: [],
    text: '',
    home: rooms()[0],
    branched: b,
  }));
  for (const seq of branch?.notices.slice(1) ?? []) told.add(seq);
  return [...backs, ...began, ...all.filter((m) => !told.has(m.seq))]
    .filter(
      (m) =>
        !copies.has(m.seq) &&
        !(m.sender === 'human' && copies.has(m.reply_to)) &&
        !(m.kind === 'note' && wrote.get(`${m.sender}|${m.text}`) < m.seq) && // it stands in the room of the one who gets it too
        !(m.kind === 'ask' && m.sender === 'openteam' && answers.has(m.run)) &&
        !(m.kind === 'notice' && m.text === TAKEN_BACK) && // the message itself says it
        !(m.kind === 'notice' && m.ref_run && shown.has(m.ref_run)) &&
        !(m.kind === 'notice' && paused.has(m.turn)) &&
        !(m.kind === 'notice' && / did not answer \(/.test(m.text) && errors.get(m.run)),
    ) // the end of the run says it
    .sort((a, b) => a.seq - b.seq);
}

// Small news that needs no reload. Returns what has to be drawn again, or false when the event is another kind or about
// something that is not here yet.
export function take(type, event) {
  const { data } = event;
  if (type === 'text') {
    const room = rooms().find((r) => r.turns.some((t) => t.id === data.turn));
    if (!room) return false;
    const now = [...(room.live?.[data.turn]?.text ?? '')]; // the server counts characters, not the halves of an emoji
    if (data.from > now.length) return false;
    room.live = { ...room.live, [data.turn]: { text: now.slice(0, data.from).join('') + data.text } };
    return 'live';
  }
  const room = homeOf(event.room);
  const list = type === 'step' ? room?.steps : type === 'approval' ? room?.approvals : null;
  if (!list) return false;
  if (type === 'step' && !room.turns.some((t) => t.id === data.turn && t.state === 'running')) return false;
  const at = list.findIndex((x) => x.id === data.id);
  if (at < 0) list.push(data);
  else list[at] = data;
  return type === 'step' ? 'live' : 'ask';
}

// What the team of a run does now, or null: { plan, work, check, repair, open, settle } are its phases.
const PHASES = {
  plan: 'writing the plan',
  work: 'doing the work',
  check: 'checking the work',
  open: 'answering',
  settle: 'checking the others',
};
export function phase(run) {
  const { team } = run ?? {};
  return team?.phase === 'repair'
    ? team.rounds && team.repairs
      ? `repairing, ${team.repairs} of ${team.rounds}`
      : 'repairing'
    : (PHASES[team?.phase] ?? null);
}

// Everyone who can be asked by name: the lead, the named members, the saved groups, the coding agents themselves and the seats already here.
export function people() {
  const out = new Map([['crew', { name: 'crew', harness: 'crew', about: 'Decides who does what' }]]);
  for (const m of named()) out.set(m.name, { ...m, about: [label(m.harness), m.role].filter(Boolean).join(' · ') });
  for (const t of app.me?.teams ?? [])
    out.set(t.name, {
      name: t.name,
      harness: 'team',
      team: t,
      about: ['Group', t.about ?? list(t.members.map((m) => label(m.name)))].join(' · '),
    });
  for (const name of ready()) if (!out.has(name)) out.set(name, { name, harness: name, about: 'Answers directly' });
  for (const room of rooms())
    for (const s of room.seats)
      if (!room.room.lead && !out.has(s.name))
        out.set(s.name, {
          name: s.name,
          harness: s.harness,
          seat: true,
          about: [label(s.harness), s.role].filter(Boolean).join(' · '),
        });
  return [...out.values()];
}

export const NAMED = /(?<![\w@./-])@([A-Za-z][\w-]*)(?![\w/@-]|\.\w)/g;
// The lead is written to as @team, and @crew means the same. Its name stays 'crew' on this page and for the server.
export const handle = (name) => (name === 'lead' || name === 'crew' ? 'team' : name); // as it is written after @
export const meant = (typed) => (typed.toLowerCase() === 'team' ? 'crew' : typed.toLowerCase());
export const mentioned = (text) =>
  [...new Set([...text.matchAll(NAMED)].map((m) => meant(m[1])))].filter((n) =>
    people().some((p) => p.name.toLowerCase() === n),
  );
