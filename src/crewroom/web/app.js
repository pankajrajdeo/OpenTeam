// The Crewroom page. What agents write reaches the page only through text.js, never as HTML.
import { h, markdown, plain } from './text.js';
import { Dictation, correct, supported } from './voice.js';

const $ = (id) => document.getElementById(id);
const ACTIVE = ['queued', 'running', 'needs_input'];
const EVENTS = ['message', 'turn', 'run', 'room', 'notice'];
const WORDS = { needs_input: 'Waiting for you', running: 'Working', queued: 'Starting', failed: 'Failed', timeout: 'Ran out of time', cancelled: 'Stopped', partial: 'Partly done', done: 'Done', idle: '' };
const touch = matchMedia('(pointer: coarse)');
const narrow = matchMedia('(max-width: 760px)');

const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key); } catch { /* storage is off */ } },
};

const app = {
  me: null, rooms: null, roomsError: '', limit: 100, view: 'list', id: null, talk: null, talkError: '',
  online: false, source: null, last: '', retry: 0, sending: null, sent: null,
  drafts: new Map(JSON.parse(store.get('drafts') || '[]')), open: new Set(), nodes: new Map(), seen: 0, find: '',
};

/* ---------- requests ---------- */

async function api(path, body) {
  let reply;
  try {
    reply = await fetch(path, { credentials: 'same-origin', ...(body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
  } catch {
    throw new Error('Crewroom does not answer. Check that it is running on this computer, then try again.');
  }
  const data = await reply.json().catch(() => null);
  if (reply.ok) return data;
  const e = data?.error ?? {};
  const allowed = e.allowed ? ` Possible: ${[].concat(Array.isArray(e.allowed) ? e.allowed : Object.keys(e.allowed)).join(', ')}.` : '';
  const error = new Error(`${e.message ?? `The request failed (${reply.status}).`}${allowed}${e.next ? ` ${e.next}` : ''}`);
  Object.assign(error, { status: reply.status, code: e.code });
  if (reply.status === 401) signedOut();
  throw error;
}

function signedOut(message) {
  app.source?.close();
  clearTimeout(app.retry);
  $('app').hidden = true;
  $('gate').hidden = false;
  if (message) $('gate-text').textContent = message;
}

/* ---------- words ---------- */

const clock = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
const date = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' });
const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
const label = (name) => ({ lead: 'Crew', crew: 'Crew', human: 'You', crewroom: 'Crewroom' }[name] ?? (name ? name[0].toUpperCase() + name.slice(1) : ''));
const list = (names) => new Intl.ListFormat('en').format(names);

function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return 'now';
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return s < 604800 ? `${Math.floor(s / 86400)}d` : date.format(t * 1000);
}

function when(t) {
  const at = new Date(t * 1000);
  const today = at.toDateString() === new Date().toDateString();
  return h('time', { datetime: at.toISOString(), title: at.toLocaleString() }, today ? clock.format(at) : `${date.format(at)}, ${clock.format(at)}`);
}

function lasted(from, to = Date.now() / 1000) {
  const s = Math.max(0, Math.round(to - from));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor(s / 60) % 60}m`;
}

const tokens = (u) => [u.input != null && `${compact.format(u.input)} read`, u.cached ? `${compact.format(u.cached)} of it cached` : '', u.output != null && `${compact.format(u.output)} written`].filter(Boolean).join(', ');

function face(name, harness, extra = '') {
  return h('span', { class: `face t-${harness} ${name === 'lead' || name === 'crew' ? 'lead' : ''} ${extra}`, 'aria-hidden': 'true' }, name === 'lead' || name === 'crew' ? h('i') : { claude: 'Cl', codex: 'Cx', antigravity: 'Ag' }[name] ?? label(name).slice(0, 1));
}

/* ---------- the crew ---------- */

const ready = () => Object.entries(app.me?.harnesses ?? {}).filter(([, s]) => s.ok).map(([n]) => n);
const named = () => app.me?.members ?? [];

// Everyone who can be asked by name: the lead, the named members, the tools themselves and the seats already here.
function people() {
  const out = new Map([['crew', { name: 'crew', harness: 'crew', about: 'Decides who does what' }]]);
  for (const m of named()) out.set(m.name, { ...m, about: [label(m.harness), m.role].filter(Boolean).join(' · ') });
  for (const name of ready()) if (!out.has(name)) out.set(name, { name, harness: name, about: 'Answers directly' });
  for (const room of app.talk?.rooms ?? []) for (const s of room.seats) if (!room.room.lead && !out.has(s.name)) out.set(s.name, { name: s.name, harness: s.harness, about: [label(s.harness), s.role].filter(Boolean).join(' · ') });
  return [...out.values()];
}

/* ---------- conversations in the sidebar ---------- */

function talks() {
  const rooms = app.rooms ?? [];
  const byId = new Map(rooms.map((r) => [r.id, r]));
  const groups = new Map();
  for (const room of rooms) {
    const top = byId.get(room.parent_room) ?? room;
    if (!groups.has(top.ref)) groups.set(top.ref, []);
    groups.get(top.ref).push(room);
  }
  const rank = (s) => ['needs_input', 'running', 'queued'].indexOf(s);
  return [...groups.values()].map((group) => {
    const main = group.find((r) => r.lead) ?? group.at(-1);
    const latest = group.reduce((a, b) => (b.updated_at > a.updated_at ? b : a));
    const state = group.map((r) => r.state).filter((s) => rank(s) >= 0).sort((a, b) => rank(a) - rank(b))[0] ?? (main.lead ? main : latest).state;
    return { id: main.id, ids: group.map((r) => r.id), name: main.name || main.ask || 'Untitled', project: group.find((r) => r.project)?.project, origin: main.origin, state, at: latest.updated_at };
  }).sort((a, b) => b.at - a.at);
}

function row(talk) {
  const from = { slack: 'Slack', teams: 'Teams', telegram: 'Telegram', cli: 'Terminal' }[talk.origin];
  const state = WORDS[talk.state] && talk.state !== 'done' ? h('span', { class: `st-${talk.state}` }, WORDS[talk.state]) : '';
  return h('li', {}, h('a', { href: `#room=${encodeURIComponent(talk.id)}`, 'aria-current': talk.ids.includes(app.id) ? 'page' : null },
    h('span', { class: 'name', dir: 'auto' }, talk.name), h('time', { datetime: new Date(talk.at * 1000).toISOString() }, ago(talk.at)),
    state || from || talk.project ? h('span', { class: 'sub' }, state, h('span', {}, [talk.project, from].filter(Boolean).join(' · '))) : ''));
}

function drawList() {
  const all = talks();
  const find = app.find.toLowerCase();
  const shown = all.filter((t) => !find || `${t.name} ${t.project ?? ''}`.toLowerCase().includes(find));
  const needs = shown.filter((t) => t.state === 'needs_input');
  const others = shown.filter((t) => t.state !== 'needs_input');
  const focus = document.activeElement?.closest('#list a')?.getAttribute('href');
  $('needs').hidden = !needs.length;
  $('needs').querySelector('ul').replaceChildren(...needs.map(row));
  $('others').querySelector('ul').replaceChildren(...others.map(row));
  if (focus) $('list').querySelector(`a[href="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  const note = app.roomsError || (app.rooms === null ? 'Loading conversations…' : !all.length ? 'Your conversations appear here.' : !shown.length ? `Nothing found for “${app.find}”.` : '');
  $('list-note').textContent = note;
  $('list-note').hidden = !note;
  $('list-note').className = app.roomsError ? 'error note' : 'note';
  $('find').hidden = all.length < 8 && !app.find;
  $('older').hidden = (app.rooms?.length ?? 0) < app.limit || app.limit >= 500;
  title();
}

function title() {
  const waiting = talks().filter((t) => t.state === 'needs_input').length;
  const name = app.view === 'crew' ? 'Crew' : app.id ? $('title').textContent : '';
  document.title = `${waiting ? `(${waiting}) ` : ''}${name ? `${name} · ` : ''}Crewroom`;
}

/* ---------- one conversation, from all its rooms ---------- */

const latest = (room) => room.runs.at(-1);
const active = (room) => (ACTIVE.includes(latest(room)?.state) ? latest(room) : null);
const rooms = () => app.talk?.rooms ?? [];
const seatOf = (room, name) => room.seats.find((s) => s.name === name);

// Questions that wait for an answer, the oldest first. A team's question also stands in the lead's room, as a copy.
function questions() {
  const out = [];
  const ids = new Set(rooms().flatMap((r) => r.messages.map((m) => m.seq)));
  for (const room of rooms()) {
    const run = active(room);
    if (!run) continue;
    const here = room.messages.filter((m) => m.run === run.id);
    const closed = new Set(here.filter((m) => m.kind !== 'question').map((m) => m.reply_to));
    for (const m of here) if (m.kind === 'question' && !closed.has(m.seq) && !(m.reply_to && ids.has(m.reply_to))) out.push({ ...m, room, run });
  }
  return out.sort((a, b) => a.seq - b.seq);
}

// The same words are kept in more than one room when a team works for the lead: show them once.
function timeline() {
  const all = rooms().flatMap((room) => room.messages.map((m) => ({ ...m, home: room })));
  const seqs = new Set(all.map((m) => m.seq));
  const copies = new Set(all.filter((m) => m.kind === 'question' && m.reply_to && seqs.has(m.reply_to)).map((m) => m.seq));
  const shown = new Set(rooms().flatMap((r) => r.runs.map((run) => run.id)));
  const errors = new Map(rooms().flatMap((r) => r.runs.filter((run) => run.state === 'failed').map((run) => [run.id, run.error ?? ''])));
  return all.filter((m) => !copies.has(m.seq) && !(m.sender === 'human' && copies.has(m.reply_to))
    && !(m.kind === 'notice' && m.ref_run && shown.has(m.ref_run))
    && !(m.kind === 'notice' && / did not answer \(/.test(m.text) && errors.get(m.run)))  // the end of the run says it.sort((a, b) => a.seq - b.seq);
}

const said = (m) => (m.sender === 'human' ? m.text.split(/\n\n## Earlier in this conversation\n/)[0] : m.text);

// Long text shows its beginning until it is opened.
function prose(key, text, lines = 0) {
  const box = h('div', { class: 'prose' });
  const rows = text.split('\n');
  const long = lines && (rows.length > lines * 1.5 || text.length > lines * 130);
  if (!long) { box.append(...markdown(text)); return box; }
  const part = h('div', { class: 'rest' });
  const button = h('button', { type: 'button', class: 'unfold' });
  const draw = () => {
    const open = app.open.has(key);
    let short = rows.slice(0, lines).join('\n').slice(0, lines * 110);
    if ((short.match(/^\s*```/gm) ?? []).length % 2) short += '\n```';
    part.replaceChildren(...markdown(open ? text : `${short} …`));
    button.textContent = open ? 'Show less' : 'Show all';
    button.setAttribute('aria-expanded', String(open));
  };
  button.addEventListener('click', () => { app.open.has(key) ? app.open.delete(key) : app.open.add(key); draw(); });
  draw();
  box.append(part, h('div', { class: 'fold' }, button));
  return box;
}

function folded(key, summary, text) {
  const box = h('details', app.open.has(key) ? { open: true } : {}, h('summary', {}, summary), prose(`${key}t`, text));
  box.addEventListener('toggle', () => (box.open ? app.open.add(key) : app.open.delete(key)));
  return h('li', { class: 'line' }, box);
}

function entry(m, same, last, open) {
  const key = `m${m.seq}`;
  const to = m.recipients.filter((r) => r !== 'human');
  if (m.kind === 'notice' || m.kind === 'refused') return h('li', { class: 'line' }, h('p', {}, m.text));
  if (m.sender === 'human') {
    const all = m.home.seats.length;
    const about = m.kind === 'answer' && m.reply_to ? 'Your answer' : m.home.room.lead ? '' : `To ${list((to.length ? to : m.home.seats.map((s) => s.name)).map(label))}${m.home.room.lead || to.length < all || all < 2 ? '' : ''}`;
    return h('li', { class: 'msg mine' }, h('span', { class: 'sr' }, 'You said'), h('div', { class: 'bubble' }, prose(key, said(m), 16)), h('span', { class: 'about' }, about, about ? ' · ' : '', when(m.at)));
  }
  if (m.kind === 'note') return folded(key, `${label(m.sender)} to ${list(to.map(label))}: ${m.text.split('\n')[0].slice(0, 90)}${m.text.length > 90 ? '…' : ''}`, m.text);
  if (m.kind === 'ask') return folded(key, `${m.sender === 'coordinator' ? 'The terminal' : label(m.sender)} asked ${list(to.map(label))}`, m.text);
  const seat = seatOf(m.home, m.sender);
  const harness = seat?.harness ?? 'crew';
  const own = seat && label(m.sender) !== label(harness) ? label(harness) : '';
  return h('li', { class: `msg${same ? ' same' : ''}${m.kind === 'question' ? ' asks-you' : ''}` },
    h('header', {}, face(m.sender, harness), h('strong', {}, label(m.sender)), h('span', {}, [m.kind === 'question' ? 'asks you' : '', own, last ? '' : 'earlier answer'].filter(Boolean).join(' · ')), when(m.at)),
    h('div', { class: 'body' }, open ? h('p', { class: 'note' }, 'Waits for your answer below.') : prose(key, m.text ?? '', m.kind === 'question' || m.home.room.lead ? 0 : last ? 14 : 5)));
}

function drawLog() {
  const scroll = $('scroll');
  const near = app.pinned;
  const log = $('log');
  const all = app.talk ? timeline() : [];
  const first = !app.nodes.size;
  const keep = new Set();
  const out = [];
  const put = (key, sig, make) => {
    let node = app.nodes.get(key);
    if (node?.sig !== sig) { node = { sig, el: make() }; app.nodes.set(key, node); }
    keep.add(key);
    out.push(node.el);
  };
  const final = new Map();
  for (const m of all) if (m.kind === 'answer' && m.sender !== 'human') final.set(`${m.run}/${m.sender}`, m.seq);
  const ends = new Map(rooms().flatMap((r) => r.runs.filter((run) => !ACTIVE.includes(run.state)).map((run) => [r.messages.findLast((m) => m.run === run.id)?.seq, { ...run, home: r }])));
  const waiting = questions().map((q) => q.seq);
  let before = null;
  for (const m of all) {
    const last = m.kind !== 'answer' || final.get(`${m.run}/${m.sender}`) === m.seq;
    const same = !!before && before.sender === m.sender && before.home === m.home && before.kind === m.kind && !['notice', 'note', 'ask'].includes(m.kind) && m.sender !== 'human' && m.at - before.at < 300;
    const open = waiting[0] === m.seq;
    put(m.seq, `${last}${same}${open}${m.text?.length}`, () => entry(m, same, last, open));
    before = m;
    const run = ends.get(m.seq);
    if (run) {
      const bad = !['done', 'cancelled'].includes(run.state);
      const long = run.started && run.ended - run.started >= 10;
      if (bad || run.state === 'cancelled' || (long && !run.parent_run)) {
        put(`r${run.id}`, run.state, () => h('li', { class: `line${bad ? ' failed' : ''}` }, h('p', {}, bad ? `${WORDS[run.state] ?? run.state}. ${(run.error ?? '').replace(/^[a-z][\w-]*(?=: )/, label)}` : `${run.state === 'cancelled' ? 'Stopped' : 'Done'}${run.started ? ` after ${lasted(run.started, run.ended)}` : ''}`)));
        before = null;
      }
    }
  }
  if (app.sending) put('sending', app.sending.text, () => h('li', { class: 'msg mine sending' }, h('div', { class: 'bubble' }, h('div', { class: 'prose' }, plain(app.sending.text))), h('span', { class: 'about' }, 'Sending…')));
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

// While pinned, the newest message stays in view, also when text above it takes its real height later.
function bottom() {
  app.pinned = true;
  $('scroll').scrollTop = $('scroll').scrollHeight;
  $('jump').hidden = true;
}

function drawStatus() {
  const box = $('status');
  if (app.talkError && !app.talk) return box.replaceChildren(h('div', { class: 'lead-in' }, h('h2', {}, 'This conversation could not be opened'), h('p', { class: 'error' }, app.talkError), h('div', { class: 'starts' }, h('button', { type: 'button', onclick: () => refresh() }, 'Try again'))));
  if (app.id) return box.replaceChildren(app.talk ? '' : h('p', { class: 'note lead-in' }, 'Loading conversation…'));
  if (app.sending) return box.replaceChildren();
  const project = $('project').value;
  const use = (text) => () => { const box = $('text'); box.value = text; typed(); box.focus(); box.setSelectionRange(text.length, text.length); };
  const [a, b] = [...named().map((m) => m.name), ...ready()];
  const sick = Object.entries(app.me?.harnesses ?? {}).filter(([, s]) => !s.ok);
  box.replaceChildren(h('div', { class: 'lead-in' },
    h('h2', {}, 'What should we work on?'),
    h('p', {}, 'Write to the crew, and it decides who does what. Pick someone to ask them directly.'),
    app.me && !ready().length ? h('p', { class: 'error' }, `No coding agent is ready: ${sick.map(([n, s]) => `${label(n)}: ${s.reason ?? 'not found'}`).join('; ')}`) : '',
    h('div', { class: 'people' }, people().map((p) => h('button', { type: 'button', onclick: () => mention(p.name) }, face(p.name, p.harness, 'big'), h('span', {}, label(p.name), h('span', {}, p.about))))),
    a ? h('div', { class: 'starts' }, h('h3', {}, 'For example'),
      h('button', { type: 'button', onclick: use(`Look through ${project || 'the project'} and tell me what you would repair first, and why. Check each other’s claims.`) }, 'Find what to repair first'),
      b && h('button', { type: 'button', onclick: use(`@${a} @${b} Each of you, explain how this project fits together. Then I compare.`) }, `Ask ${label(a)} and ${label(b)} the same question`),
      h('button', { type: 'button', onclick: use('Review the latest changes. Report only problems that you can show with a file and a line.') }, 'Review the latest changes')) : ''));
}

function drawWorking() {
  const rows = [];
  for (const room of rooms()) {
    const run = active(room);
    if (!run || run.state === 'needs_input' || (run.parent_run && rooms().some((r) => active(r)?.id === run.parent_run))) continue;
    const inside = [room, ...rooms().filter((r) => active(r)?.parent_run === run.id)];
    const busy = inside.flatMap((r) => (r.turns ?? []).filter((t) => t.run === active(r).id && t.state === 'running').map((t) => ({ name: t.seat, harness: seatOf(r, t.seat)?.harness })));
    const who = busy.length ? busy : room.seats.slice(0, 1);
    const names = list([...new Set(busy.map((b) => label(b.name)))]);
    rows.push(h('li', {}, h('span', { class: 'faces' }, who.slice(0, 4).map((b) => face(b.name, b.harness, busy.length ? 'busy' : ''))),
      h('span', {}, busy.length ? `${names} ${busy.length > 1 ? 'are' : 'is'} working · ` : 'Starting · ', h('time', { 'data-since': run.started ?? Date.now() / 1000 }, lasted(run.started ?? Date.now() / 1000))),
      h('button', { type: 'button', onclick: (e) => stop(room.room.id, run.id, e.currentTarget) }, rooms().filter(active).length > inside.length ? `Stop ${names || label(room.seats[0]?.name)}` : 'Stop')));
  }
  const focused = $('working').contains(document.activeElement);
  $('working').replaceChildren(...rows);
  if (focused) ($('working').querySelector('button') ?? $('text')).focus();
}

/* ---------- header and details ---------- */

function drawHead() {
  const lead = rooms().find((r) => r.room.lead) ?? rooms().at(-1);
  const talk = talks().find((t) => t.ids.includes(app.id));
  $('title').textContent = app.view === 'crew' ? 'Crew' : !app.id ? 'New conversation' : lead?.room.name || talk?.name || 'Conversation';
  const project = rooms().find((r) => r.room.project)?.room.project;
  $('meta').textContent = app.id && app.view !== 'crew' && lead ? [project ?? 'No project', { slack: 'from Slack', teams: 'from Teams', telegram: 'from Telegram', cli: 'from a terminal' }[lead.room.origin]].filter(Boolean).join(' · ') : '';
  const seats = new Map(rooms().flatMap((r) => r.seats.map((s) => [s.name, [s, r]])));
  const waits = questions();
  $('room-faces').replaceChildren(...[...seats.values()].slice(0, 5).map(([s, r]) => face(s.name, s.harness, waits.some((q) => q.room === r && q.sender === s.name) ? 'asks' : r.turns.some((t) => t.seat === s.name && t.state === 'running') ? 'busy' : '')));
  $('details').hidden = $('more').hidden = !app.talk || app.view === 'crew';
  $('details').setAttribute('aria-label', `Details. In this conversation: ${list([...seats.keys()].map(label))}`);
  title();
}

function drawPanel() {
  const open = store.get('panel') === 'open' && !!app.talk && app.view !== 'crew';
  $('app').classList.toggle('with-panel', open);
  $('details').setAttribute('aria-expanded', String(open));
  if (!open) return;
  const parts = rooms().map((r) => h('section', {}, h('h3', {}, r.room.lead ? 'Lead' : rooms().length > 1 ? r.room.name : 'Members'), r.seats.map((s) => {
    const turns = r.turns.filter((t) => t.seat === s.name);
    const last = turns.at(-1);
    const sum = {};
    for (const t of turns) for (const [k, v] of Object.entries(t.usage)) if (typeof v === 'number') sum[k] = (sum[k] ?? 0) + v;
    return h('div', { class: 'seat' }, face(s.name, s.harness, last?.state === 'running' ? 'busy' : ''),
      h('strong', {}, label(s.name)),
      h('p', {}, [label(s.harness), last?.model ?? s.model, s.effort && `${s.effort} effort`, s.write ? 'may change files' : 'reads only', s.role].filter(Boolean).join(' · ')),
      turns.length ? h('p', {}, `${turns.length} ${turns.length > 1 ? 'turns' : 'turn'}${tokens(sum) ? ` · tokens: ${tokens(sum)}` : ''}`) : '',
      last?.error ? h('p', { class: 'error' }, last.error) : '');
  })));
  const folder = rooms().find((r) => r.room.project) ?? rooms()[0];
  const today = app.me?.usage_today;
  $('panel-body').replaceChildren(...parts,
    folder?.room.cwd ? h('section', {}, h('h3', {}, 'Folder'), h('p', { class: 'path note' }, folder.room.cwd)) : '',
    today ? h('section', {}, h('h3', {}, 'All conversations today'), h('p', { class: 'note' }, `${today.runs} ${today.runs === 1 ? 'task' : 'tasks'}${tokens(today) ? ` · tokens: ${tokens(today)}` : ''}`)) : '');
}

/* ---------- the message box ---------- */

const mentioned = (text) => [...new Set([...text.matchAll(/(?<![\w@./-])@([A-Za-z][\w-]*)(?![\w/@-]|\.\w)/g)].map((m) => m[1].toLowerCase()))].filter((n) => people().some((p) => p.name.toLowerCase() === n));

// Where the message goes: to the open question, unless it names someone else.
function target() {
  const names = mentioned($('text').value);
  const [question] = questions();
  if (question && (!names.length || (names.length === 1 && names[0] === question.sender.toLowerCase()))) return { question };
  return { to: names.includes('crew') ? ['crew'] : names };
}

function drawBox() {
  const text = $('text').value;
  const { question, to } = target();
  const count = questions().length;
  const inTalk = !!app.id;
  $('question').hidden = !question;
  if (question && $('question').dataset.seq !== String(question.seq)) $('question-text').replaceChildren(h('div', { class: 'prose' }, markdown(question.text)));
  $('question').dataset.seq = question?.seq ?? '';
  $('question-title').textContent = question ? `${label(question.sender)} needs your answer${count > 1 ? ` (1 of ${count})` : ''}` : '';
  $('text-label').textContent = question ? `Your answer to ${label(question.sender)}` : 'Message';
  $('text').placeholder = question ? 'Your answer' : inTalk ? 'Write a message' : 'Write a task, or @ to ask someone';
  const project = (app.me?.projects ?? []).find((p) => p.name === (inTalk ? rooms().find((r) => r.room.project)?.room.project : $('project').value));
  const lead = rooms().find((r) => r.room.lead);
  const goes = to?.length ? list(to.map(label)) : lead || !inTalk ? 'Crew' : list((rooms()[0]?.seats ?? []).map((s) => label(s.name)));
  $('to').textContent = question ? `To ${label(question.sender)}` : goes ? `To ${goes}` : '';
  $('project-label').hidden = inTalk || !!app.dictating;
  $('to').hidden = !!app.dictating;
  $('send').textContent = question ? 'Send answer' : 'Send';
  $('send').disabled = !!app.sending || !!app.dictating || !text.trim() || !app.online || (inTalk && !app.talk);
  $('hint').textContent = app.dictating ? 'Press Enter when you are done, or Escape to discard.'
    : !app.me ? '' : !inTalk && !app.me.projects.length ? 'No project is connected, so the crew cannot read files. Add one under [projects] in config.toml.'
      : project ? (project.blocked ? `macOS does not let Crewroom read ${project.name}. Run crewroom doctor on this computer.` : project.write ? `Codex may change files in ${project.name}. Everyone else only reads.` : `The crew reads ${project.name} and changes nothing.`)
        : inTalk ? '' : 'Without a project, the crew answers but reads no files.';
}

function typed() {
  const { value } = $('text');
  value ? app.drafts.set(app.id ?? '', value) : app.drafts.delete(app.id ?? '');
  store.set('drafts', app.drafts.size ? JSON.stringify([...app.drafts].slice(-30)) : null);
  if (!CSS.supports('field-sizing', 'content')) { $('text').style.height = 'auto'; $('text').style.height = `${$('text').scrollHeight}px`; }
  drawBox();
}

const menu = { at: 0, found: [], from: -1 };

function suggest() {
  const box = $('text');
  const m = box.value.slice(0, box.selectionStart).match(/(?:^|[\s(])@([\w-]*)$/);
  menu.found = m && !app.dictating ? people().filter((p) => p.name.toLowerCase().startsWith(m[1].toLowerCase())) : [];
  const from = m ? box.selectionStart - m[1].length - 1 : -1;
  if (from !== menu.from || menu.at >= menu.found.length) menu.at = 0;
  menu.from = from;
  if (from === menu.closed) menu.found = [];
  $('mentions').hidden = !menu.found.length;
  if (!menu.found.length) { box.removeAttribute('aria-activedescendant'); box.removeAttribute('aria-controls'); return; }
  $('mentions').replaceChildren(...menu.found.map((p, i) => h('li', { id: `mention-${i}`, role: 'option', 'aria-selected': String(i === menu.at), onpointerdown: (e) => { e.preventDefault(); choose(i); } }, face(p.name, p.harness), h('span', {}, label(p.name)), h('span', {}, p.about))));
  box.setAttribute('aria-controls', 'mentions');
  box.setAttribute('aria-activedescendant', `mention-${menu.at}`);
  $(`mention-${menu.at}`).scrollIntoView({ block: 'nearest' });
}

function choose(i) {
  $('text').setRangeText(`@${menu.found[i].name} `, menu.from, $('text').selectionStart, 'end');
  typed();
  suggest();
}

function mention(name) {
  const box = $('text');
  if (!mentioned(box.value).includes(name.toLowerCase())) box.setRangeText(`@${name} `, 0, 0, 'preserve');
  typed();
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
}

function fail(message) {
  $('error').textContent = message;
  $('error').hidden = !message;
}

async function send() {
  const text = $('text').value.trim();
  if (!text || $('send').disabled) return;
  const { id } = app;
  const { question, to } = target();
  const project = id ? undefined : $('project').value || undefined;
  // The same message sent again keeps its number, so it cannot start twice.
  const sign = JSON.stringify([id, project, text, question?.seq]);
  if (app.sent?.sign !== sign) app.sent = { sign, request_id: crypto.randomUUID(), ref: `web:${crypto.randomUUID()}` };
  const { request_id, ref } = app.sent;
  app.sending = { text };
  fail('');
  $('text').value = '';
  typed();
  drawStatus();
  drawLog();
  let done;
  try {
    done = question
      ? await api(`/api/rooms/${encodeURIComponent(question.room.room.id)}/say`, { text, to: seatOf(question.room, question.sender) ? [question.sender] : undefined, request_id })
      : await api('/api/thread', { origin_ref: id ? app.talk.ref : ref, text, to: to.length ? to : undefined, project, request_id });
    app.sent = null;
  } catch (error) {
    app.sending = null;
    if (app.id === id) {
      if (!$('text').value) $('text').value = text;
      typed();
      fail(error.message);
    } else app.drafts.set(id ?? '', text);
    drawStatus();
    drawLog();
    return;
  }
  if (!id && app.id === null && app.view !== 'crew') {
    app.sending = null;
    location.hash = `room=${encodeURIComponent(done.room)}`;
    refresh();
  } else {
    await load();
    app.sending = null;
    draw();
  }
}

async function stop(room, run, button) {
  button.disabled = true;
  fail('');
  try {
    await api(`/api/rooms/${encodeURIComponent(room)}/cancel`, { run, request_id: crypto.randomUUID() });
  } catch (error) {
    if (error.code !== 'not_active' && error.code !== 'idle') fail(error.message);
  }
  refresh();
  $('text').focus({ preventScroll: true });
}

/* ---------- dictation ---------- */

const voice = new Dictation();

function language() {
  return store.get('language') || (navigator.language || 'en').slice(0, 2).toLowerCase();
}

function put(words) {
  const d = app.dictating;
  if (!d) return;
  const names = [...people().map((p) => label(p.name)), ...(app.me?.projects ?? []).map((p) => p.name), 'Crewroom'];
  let text = correct(words, names);
  const first = !d.before.trim() && text.match(/^(?:at|ask) ([\p{L}\d-]+)[,.]?\s+/iu);
  if (first && /^at/i.test(text) && people().some((p) => label(p.name).toLowerCase() === first[1].toLowerCase())) text = `@${first[1].toLowerCase()} ${text.slice(first[0].length)}`;
  const gap = text && d.before && !/\s$/.test(d.before) ? ' ' : '';
  $('text').value = d.before + gap + text + (text && d.after && !/^\s/.test(d.after) ? ' ' : '') + d.after;
  d.end = d.before.length + gap.length + text.length;
  $('text').setSelectionRange(d.end, d.end);
  $('text').scrollTop = $('text').scrollHeight;
  typed();
}

function dictating(on) {
  const box = $('text');
  app.dictating = on ? { before: box.value.slice(0, box.selectionStart), after: box.value.slice(box.selectionEnd), was: box.value, at: box.selectionStart, end: box.selectionStart } : null;
  box.readOnly = !!on;
  $('meter').hidden = $('voice-cancel').hidden = !on;
  $('mic').classList.toggle('on', !!on);
  $('mic').setAttribute('aria-label', on ? 'Finish dictation' : 'Dictate');
  $('mic').title = on ? 'Finish dictation' : 'Dictate';
  $('mic').querySelector('use').setAttribute('href', `icons.svg#${on ? 'done' : 'mic'}`);
  $('meter-word').textContent = 'Getting ready';
  $('announce').textContent = on ? 'Dictation started.' : 'Dictation ended.';
  suggest();
  drawBox();
  box.focus();
}

async function dictate() {
  if (app.dictating) return endDictation();
  fail('');
  if (!supported()) return fail('This browser cannot dictate here. Open the page at 127.0.0.1 in a current browser, or use the dictation of your system.');
  let state;
  try {
    state = await api(`/api/voice?language=${encodeURIComponent(language())}`).catch(() => api('/api/voice?language=en'));
  } catch (error) { return fail(error.message); }
  if (!state.ready) return setUpVoice(state);
  dictating(true);
  const mine = app.dictating;
  try {
    if (await voice.start(state.pack, state.language) && app.dictating === mine) $('meter-word').textContent = 'Listening';
  } catch (error) {
    if (app.dictating !== mine) return;
    dictating(false);
    fail(error.message);
  }
}

async function endDictation() {
  const mine = app.dictating;
  if (!mine || mine.ending) return;
  mine.ending = true;
  $('meter-word').textContent = 'Finishing';
  const words = await voice.finish();
  if (app.dictating !== mine) return;
  if (words !== null) put(words);
  const { end } = mine;
  dictating(false);
  $('text').setSelectionRange(end, end);
}

function dropDictation() {
  const mine = app.dictating;
  if (!mine) return;
  voice.cancel();
  $('text').value = mine.was;
  dictating(false);
  $('text').setSelectionRange(mine.at, mine.at);
  typed();
}

voice.onwords = put;
voice.onlevel = (level) => {
  const size = Math.min(1, Math.sqrt(level) * 2.6);
  [...$('meter').querySelectorAll('i')].forEach((bar, i) => { bar.style.transform = `scaleY(${Math.max(0.15, size * [0.55, 0.85, 1, 0.8, 0.5][i])})`; });
};
voice.onfail = (error) => { if (app.dictating) { dictating(false); fail(error.message); } };

/* ---------- dialogs ---------- */

function dialog(heading, ...content) {
  const box = $('dialog');
  box.replaceChildren(h('h2', { id: 'dialog-title' }, heading), ...content);
  if (!box.open) box.showModal();
  return box;
}
const close = () => $('dialog').close();
const cancel = () => h('button', { type: 'button', onclick: close }, 'Cancel');

function form(submit, ...content) {
  const error = h('p', { class: 'error', role: 'alert', hidden: true });
  const el = h('form', { method: 'dialog' }, ...content.slice(0, -1), error, content.at(-1));
  el.addEventListener('submit', async (e) => {
    e.preventDefault();
    const button = el.querySelector('[type=submit]');
    if (button.disabled) return;
    button.disabled = true;
    error.hidden = true;
    try { await submit(new FormData(el)); } catch (problem) { error.textContent = problem.message; error.hidden = false; }
    button.disabled = false;
  });
  return el;
}

function setUpVoice(state) {
  const names = new Intl.DisplayNames(undefined, { type: 'language' });
  const nameOf = (code) => (code === 'ba' ? 'Bashkir' : names.of(code));  // browsers have no name for that one
  const select = h('select', { name: 'language' }, [...state.languages].sort((a, b) => nameOf(a).localeCompare(nameOf(b))).map((code) => h('option', { value: code }, nameOf(code))));
  select.value = state.language;
  const size = h('p', { class: 'note' });
  const bar = h('progress', { max: 1, value: 0, hidden: true, 'aria-label': 'Download' });
  const button = h('button', { type: 'submit', class: 'primary' }, 'Download');
  let now = state;
  const draw = () => {
    const mb = (n) => Math.max(0, Math.round(n / 1e6));
    size.textContent = now.ready ? 'Already on this computer.' : bar.hidden ? `Downloads ${mb(now.bytes - now.done)} MB once, from GitHub and Hugging Face.` : `${mb(now.done)} of ${mb(now.bytes)} MB`;
    bar.value = now.done / now.bytes;
    button.textContent = now.ready ? 'Start dictating' : bar.hidden ? 'Download' : 'Downloading…';
  };
  select.addEventListener('change', async () => { now = await api(`/api/voice?language=${select.value}`); draw(); });
  dialog('Set up dictation', form(async () => {
    store.set('language', select.value);
    if (!now.ready) {
      bar.hidden = false;
      select.disabled = true;
      try {
        now = await api('/api/voice', { language: select.value });
        while (!now.ready) {
          draw();
          await new Promise((r) => setTimeout(r, 500));
          if (!$('dialog').open) return;
          now = await api(`/api/voice?language=${encodeURIComponent(store.get('language'))}`);
          if (!now.downloading && !now.ready) throw new Error(now.error || 'The download stopped. Try again.');
        }
      } finally { bar.hidden = true; select.disabled = false; draw(); }
    }
    close();
    dictate();
  }, h('p', {}, 'You speak, and the words appear in the message box. Your voice stays on this computer: the page itself turns it into text, with TinyASR, a small model by Telegram.'),
  h('label', { class: 'field' }, 'Language you speak', select), size, bar, h('div', { class: 'row' }, cancel(), button)));
  draw();
}

function renameTalk() {
  const main = rooms().find((r) => r.room.lead) ?? rooms().at(-1);
  const input = h('input', { name: 'name', value: main.room.name, maxlength: 80, required: true, autocomplete: 'off' });
  dialog('Rename conversation', form(async (data) => {
    await api(`/api/conversations/${encodeURIComponent(main.room.id)}/rename`, { name: data.get('name') });
    close();
    refresh();
  }, h('label', { class: 'field' }, 'Name', input), h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, 'Save name'))));
  input.select();
}

function deleteTalk() {
  const { id } = app;
  const busy = rooms().some(active);
  dialog('Delete this conversation?', form(async () => {
    await api(`/api/conversations/${encodeURIComponent(id)}/delete`, {});
    app.drafts.delete(id);
    close();
    location.hash = narrow.matches ? '' : 'new';
    refresh();
  }, h('p', {}, `“${$('title').textContent}” and everything said in it are removed from this computer. This cannot be undone.${busy ? ' The work in it is stopped.' : ''}`),
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'danger' }, 'Delete conversation'))));
}

function editMember(member) {
  const tools = Object.keys(app.me.harnesses);
  const harness = h('select', { name: 'harness' }, tools.map((n) => h('option', { value: n }, label(n))));
  harness.value = member?.harness ?? ready()[0] ?? tools[0];
  const model = h('select', { name: 'model' });
  const effort = h('select', { name: 'effort' });
  const field = h('label', { class: 'field' }, 'Effort', effort);
  let models = [];
  const efforts = () => {
    const levels = models.find((m) => m.id === model.value)?.efforts ?? [];
    effort.replaceChildren(h('option', { value: '' }, 'The usual'), ...levels.map((e) => h('option', { value: e }, e)));
    effort.value = levels.includes(member?.effort) ? member.effort : '';
    field.hidden = !levels.length;
  };
  const fill = async () => {
    const chosen = harness.value;
    model.replaceChildren(h('option', { value: '' }, 'The usual one'), member?.model && chosen === member.harness ? h('option', { value: member.model }, member.model) : '');
    model.value = (chosen === member?.harness && member?.model) || '';
    models = [];
    efforts();
    const found = (await api(`/api/models?harness=${encodeURIComponent(chosen)}`).catch(() => ({})))[chosen]?.models ?? [];
    if (harness.value !== chosen) return;
    const keep = model.value;
    models = found.map((m) => (typeof m === 'string' ? { id: m } : m));
    model.replaceChildren(h('option', { value: '' }, 'The usual one'), ...models.map((m) => h('option', { value: m.id }, m.id)), keep && !models.some((m) => m.id === keep) ? h('option', { value: keep }, keep) : '');
    model.value = keep;
    efforts();
  };
  harness.addEventListener('change', fill);
  model.addEventListener('change', efforts);
  dialog(member ? `Change ${label(member.name)}` : 'Add a member', form(async (data) => {
    const body = Object.fromEntries([...data].map(([k, v]) => [k, String(v).trim() || null]));
    await api('/api/members', { ...body, was: member?.name });
    close();
    await loadState();
  }, h('label', { class: 'field' }, 'Name', h('input', { name: 'name', value: member?.name ?? '', required: true, maxlength: 24, pattern: '[A-Za-z][A-Za-z0-9_\\-]*', title: 'Letters, digits, - and _, beginning with a letter', autocomplete: 'off', placeholder: 'ada' })),
  h('label', { class: 'field' }, 'Works with', harness), h('label', { class: 'field' }, 'Model', model), field,
  h('label', { class: 'field' }, 'What they are good at (optional)', h('textarea', { name: 'role', maxlength: 1000, placeholder: 'Reviews code for mistakes that tests do not catch' }, member?.role ?? '')),
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'primary' }, member ? 'Save member' : 'Add member'))));
  fill();
}

function removeMember(member) {
  dialog(`Remove ${label(member.name)}?`, form(async () => {
    await api(`/api/members/${encodeURIComponent(member.name)}/delete`, {});
    close();
    await loadState();
  }, h('p', {}, 'Earlier conversations keep what they said. You can add them again at any time.'),
  h('div', { class: 'row' }, cancel(), h('button', { type: 'submit', class: 'danger' }, 'Remove member'))));
}

/* ---------- the crew view ---------- */

async function crew(change) {
  app.crewError = '';
  try { await api('/api/crew', change); } catch (error) { app.crewError = error.message; }
  const spot = document.activeElement?.getAttribute('aria-label');
  await loadState();
  drawCrew();
  if (spot) $('crew-view').querySelector(`[aria-label="${CSS.escape(spot)}"]`)?.focus();
}

function drawCrew() {
  const box = $('crew-view');
  box.hidden = app.view !== 'crew';
  $('scroll').hidden = $('dock').hidden = !box.hidden;
  if (box.hidden || !app.me) return;
  const theme = h('select', { onchange: (e) => { store.set('theme', e.target.value); if (e.target.value) document.documentElement.dataset.theme = e.target.value; else delete document.documentElement.dataset.theme; } },
    h('option', { value: '' }, 'Like the system'), h('option', { value: 'light' }, 'Light'), h('option', { value: 'dark' }, 'Dark'));
  theme.value = store.get('theme') ?? '';
  const lead = h('select', { 'aria-label': 'Who leads', onchange: (e) => crew({ lead: e.target.value || null }) }, h('option', { value: '' }, 'Choose for me'),
    ...[...named().map((m) => m.name), ...Object.keys(app.me.harnesses).filter((n) => app.me.harnesses[n].ok || n === app.me.lead)].map((n) => h('option', { value: n }, label(n))));
  lead.value = app.me.lead ?? '';
  const at = box.scrollTop;
  box.replaceChildren(h('div', { class: 'column' },
    h('h2', {}, 'Named members'),
    h('p', {}, 'Give an agent a name, a model and something it is good at. Then write @name here or in a chat app, and the crew can call on them too.'),
    named().map((m) => h('div', { class: 'member' }, face(m.name, m.harness, `big${app.me.harnesses[m.harness]?.ok ? '' : ' off'}`),
      h('div', {}, h('strong', {}, label(m.name)), h('p', {}, [label(m.harness), m.model, m.effort && `${m.effort} effort`].filter(Boolean).join(' · ')), m.role ? h('p', {}, m.role) : ''),
      h('div', { class: 'acts' }, h('button', { type: 'button', class: 'quiet', 'aria-label': `Change ${label(m.name)}`, onclick: () => editMember(m) }, 'Change'), h('button', { type: 'button', class: 'quiet bad', 'aria-label': `Remove ${label(m.name)}`, onclick: () => removeMember(m) }, 'Remove')))),
    h('button', { type: 'button', class: 'add', onclick: () => editMember(null) }, 'Add a member'),
    h('h2', {}, 'Coding agents on this computer'),
    h('p', {}, 'Switch off what you do not want to use. With only one left on, the whole crew works with that one.'),
    Object.entries(app.me.harnesses).map(([name, s]) => h('div', { class: 'member' }, face(name, name, `big${s.ok ? '' : ' off'}`),
      h('div', {}, h('strong', {}, label(name)), h('p', { class: s.ok || s.off ? null : 'error' }, s.ok ? `Ready, version ${s.version ?? 'unknown'}` : s.off ? 'Switched off' : s.reason ?? 'Not found')),
      s.ok || s.off ? h('div', { class: 'acts' }, h('button', { type: 'button', role: 'switch', class: 'switch', 'aria-checked': String(!s.off), 'aria-label': `Use ${label(name)}`,
        onclick: () => crew({ off: Object.entries(app.me.harnesses).filter(([n, o]) => (n === name ? !o.off : o.off)).map(([n]) => n) }) })) : '')),
    h('h2', {}, 'Who leads'),
    h('p', {}, 'The lead reads your message first, answers it or forms a team, and tells you the result.'),
    h('div', { class: 'pick' }, lead),
    h('p', { id: 'crew-error', class: 'error', role: 'alert' }, app.crewError ?? ''),
    h('h2', {}, 'Projects'),
    h('p', {}, 'The only folders that the crew can read for this page. Change them in config.toml on this computer.'),
    app.me.projects.length ? app.me.projects.map((p) => h('div', { class: 'member' }, h('span'), h('div', {}, h('strong', {}, p.name), h('p', { class: p.blocked ? 'error' : null }, p.blocked ? 'macOS does not let Crewroom read it. Run crewroom doctor.' : p.write ? 'Codex may change files' : 'Reads only')))) : h('p', {}, 'None yet.'),
    h('h2', {}, 'This page'),
    h('label', { class: 'field pick' }, 'Colours', theme)));
  box.scrollTop = at;
}

/* ---------- drawing and loading ---------- */

function draw() {
  drawHead();
  drawCrew();
  drawStatus();
  drawLog();
  drawWorking();
  drawPanel();
  drawBox();
}

function drawState() {
  const { me } = app;
  const select = $('project');
  const chosen = select.options.length ? select.value : store.get('project');
  select.replaceChildren(h('option', { value: '' }, 'No project'), ...me.projects.map((p) => h('option', { value: p.name }, p.name)));
  select.value = me.projects.some((p) => p.name === chosen) ? chosen : '';
  select.disabled = !me.projects.length;
  const crew = [...named().map((m) => [m.name, m.harness]), ...ready().map((n) => [n, n])];
  $('crew-faces').replaceChildren(...crew.slice(0, 5).map(([n, t]) => face(n, t)));
  $('crew-word').textContent = crew.length ? 'Crew' : 'Set up the crew';
  draw();
}

async function loadState() {
  try { app.me = await api('/api/state'); } catch { return; }
  drawState();
}

async function loadList() {
  try {
    app.rooms = await api(`/api/rooms?limit=${app.limit}`);
    app.roomsError = '';
  } catch (error) { app.roomsError = error.message; }
  drawList();
}

async function load() {
  const { id } = app;
  if (!id) return;
  let talk = null;
  let problem = '';
  try { talk = await api(`/api/conversations/${encodeURIComponent(id)}`); } catch (error) { problem = error.message; if (error.status === 404) app.talk = null; }
  if (app.id !== id) return;
  app.talk = talk ?? app.talk;
  app.talkError = problem;
}

// Many events come together: they make one reload.
function refresh(delay = 0) {
  if (app.pending) { app.again = true; return; }
  app.pending = setTimeout(async () => {
    await Promise.all([loadList(), load()]);
    draw();
    app.pending = null;
    if (app.again) { app.again = false; refresh(200); }
  }, delay);
}

function online(value) {
  app.online = value;
  $('conn').textContent = value ? '' : 'Connection lost. Trying again…';
  $('conn').classList.toggle('off', !value);
  drawBox();
}

function connect() {
  app.source?.close();
  clearTimeout(app.retry);
  const source = app.source = new EventSource(`/api/events${app.last ? `?after=${encodeURIComponent(app.last)}` : ''}`);
  const changed = (event) => {
    if (event.lastEventId) app.last = event.lastEventId;
    if (event.type === 'run') loadState();
    refresh(120);
  };
  for (const type of EVENTS) source.addEventListener(type, changed);
  source.onopen = () => { online(true); loadState(); refresh(); };
  source.onerror = () => {
    online(false);
    if (source.readyState !== EventSource.CLOSED) return;  // the browser tries again by itself
    app.retry = setTimeout(async () => {
      try { await api('/api/state'); } catch (error) { if (error.status === 401) return; }
      connect();
    }, 3000);
  };
}

/* ---------- moving about ---------- */

function route(first) {
  const hash = new URLSearchParams(location.hash.slice(1));
  const id = hash.get('room');
  const view = id ? 'talk' : hash.has('crew') ? 'crew' : hash.has('new') ? 'new' : 'list';
  const moved = id !== app.id || view !== app.view;
  document.body.dataset.view = app.view = view;
  $('crew-link').toggleAttribute('aria-current', view === 'crew');
  if (!moved && first !== true) return;
  dropDictation();
  if (id !== app.id || first === true) {
    // Another room of the conversation that is open already.
    const known = id && rooms().some((r) => r.room.id === id);
    Object.assign(app, { id, ...(known ? {} : { talk: null, talkError: '', seen: 0 }) });
    if (!known) { app.pinned = true; $('scroll').scrollTop = 0; app.nodes.clear(); app.open.clear(); $('log').replaceChildren(); }
    $('text').value = app.drafts.get(id ?? '') ?? '';
    fail('');
    typed();
    if (id) load().then(draw);
  }
  $('mentions').hidden = true;
  drawList();
  draw();
  if (first === true || touch.matches) return;
  view === 'crew' ? $('title').focus() : $('text').focus();
}

$('composer').addEventListener('submit', (e) => { e.preventDefault(); send(); });
$('text').addEventListener('input', () => { menu.closed = undefined; typed(); suggest(); });
$('text').addEventListener('click', suggest);
$('text').addEventListener('blur', () => { $('mentions').hidden = true; menu.found = []; });
$('text').addEventListener('keydown', (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  if (app.dictating) {
    if (e.key === 'Enter') { e.preventDefault(); endDictation(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); dropDictation(); }
    return;
  }
  if (menu.found.length && !$('mentions').hidden) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) { e.preventDefault(); menu.at = (menu.at + step + menu.found.length) % menu.found.length; suggest(); return; }
    if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); choose(menu.at); return; }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); menu.closed = menu.from; suggest(); return; }
  }
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey || (!e.shiftKey && !e.altKey && !touch.matches))) { e.preventDefault(); send(); }
});
$('mic').addEventListener('click', dictate);
$('voice-cancel').addEventListener('click', dropDictation);
$('project').addEventListener('change', (e) => { store.set('project', e.target.value); drawStatus(); drawBox(); });
$('jump').addEventListener('click', () => { bottom(); $('text').focus({ preventScroll: true }); });
const away = () => $('scroll').scrollHeight - $('scroll').scrollTop - $('scroll').clientHeight;
for (const kind of ['wheel', 'touchmove', 'keydown', 'pointerdown']) $('scroll').addEventListener(kind, () => { app.moving = Date.now(); }, { passive: true });
$('scroll').addEventListener('scroll', () => {
  if (away() < 80) { app.pinned = true; $('jump').hidden = true; } else if (Date.now() - (app.moving ?? 0) < 1500) { app.pinned = false; app.moving = Date.now(); }
}, { passive: true });
const watch = new ResizeObserver(() => { if (app.pinned && app.talk && away() > 1) bottom(); });
watch.observe($('log'));
watch.observe($('scroll'));
const panel = (open) => { store.set('panel', open ? 'open' : null); drawPanel(); };
$('details').addEventListener('click', () => { const open = store.get('panel') !== 'open'; panel(open); if (open && matchMedia('(max-width: 1180px)').matches) $('close-panel').focus(); });
$('close-panel').addEventListener('click', () => { panel(false); $('details').focus(); });
for (const [id, act] of [['rename', renameTalk], ['delete', deleteTalk], ['copy-link', async () => { try { await navigator.clipboard.writeText(location.href); $('announce').textContent = 'Link copied.'; } catch { fail('The link could not be copied. Copy it from the address bar.'); } }]]) {
  $(id).addEventListener('click', () => { $('menu').hidePopover(); act(); });
}
$('find').addEventListener('input', (e) => { app.find = e.target.value.trim(); drawList(); });
$('older').addEventListener('click', () => { app.limit = 500; loadList(); });
$('gate-retry').addEventListener('click', () => location.reload());
$('list').addEventListener('keydown', (e) => {
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (!step) return;
  const links = [...$('list').querySelectorAll('a')];
  const next = links[links.indexOf(document.activeElement) + step];
  if (next) { e.preventDefault(); next.focus(); }
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || e.defaultPrevented || $('dialog').open || $('menu').matches(':popover-open')) return;
  if ($('app').classList.contains('with-panel') && $('panel').contains(document.activeElement)) { panel(false); $('details').focus(); }
});
document.addEventListener('visibilitychange', () => { if (!document.hidden && app.me) refresh(); });
window.addEventListener('hashchange', () => route());
setInterval(() => { for (const el of document.querySelectorAll('[data-since]')) el.textContent = lasted(+el.dataset.since); }, 1000);
setInterval(drawList, 60000);

async function start() {
  // `crewroom open` puts a code in the link that works once.
  const hash = new URLSearchParams(location.hash.slice(1));
  const code = hash.get('code');
  if (code) {
    hash.delete('code');
    history.replaceState(null, '', `${location.pathname}${hash.size ? `#${hash}` : ''}`);
    try { await api('/api/session', { code }); } catch (error) { signedOut(`${error.message} Run crewroom open again for a new link.`); return; }
  }
  route(true);
  await Promise.all([loadState(), loadList()]);
  if (!$('gate').hidden) return;
  connect();
}

start();
