// Crewroom web page. All text from the server goes through textContent.
const $ = (id) => document.getElementById(id);
const ACTIVE = ['queued', 'running', 'needs_input'];
const STATE_WORDS = { needs_input: 'waiting for you', timeout: 'timed out' };
const EVENTS = ['message', 'turn', 'run', 'room', 'notice'];

const app = {
  me: null, rooms: null, roomsError: '', id: null, detail: null, detailError: '',
  online: false, source: null, lastEvent: '', retry: 0, busy: false,
  drafts: new Map(), open: new Map(), nodes: new Map(), pending: null, seen: 0,
};

function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...kids.flat().filter((kid) => kid != null && kid !== false && kid !== ''));
  return el;
}

/* ---------- requests ---------- */

async function api(path, body) {
  const init = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
  let response;
  try {
    response = await fetch(path, { credentials: 'same-origin', ...init });
  } catch {
    throw new Error('Cannot reach Crewroom. Check that it is running, then try again.');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const e = data?.error ?? {};
    const allowed = e.allowed ? ` Allowed: ${[].concat(e.allowed).join(', ')}.` : '';
    const error = new Error(`${e.message ?? `Request failed (${response.status}).`}${allowed}${e.next ? ` ${e.next}` : ''}`);
    error.status = response.status;
    if (response.status === 401) signedOut();
    throw error;
  }
  return data;
}

function signedOut(message) {
  app.source?.close();
  clearTimeout(app.retry);
  $('app').hidden = true;
  $('gate').hidden = false;
  if (message) $('gate-text').textContent = message;
  $('conn').textContent = '';
}

/* ---------- formatting ---------- */

const toDate = (t) => (t == null ? null : new Date(t * 1000)); // times are Unix seconds
const relative = new Intl.RelativeTimeFormat('en', { numeric: 'auto', style: 'narrow' });
const clock = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' });
const day = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' });
const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
const money = new Intl.NumberFormat('en', { style: 'currency', currency: 'USD' });

function ago(t) {
  const date = toDate(t);
  if (!date) return '';
  const s = Math.max(0, (Date.now() - date) / 1000);
  if (s < 45) return 'now';
  if (s < 3600) return relative.format(-Math.round(s / 60), 'minute');
  if (s < 86400) return relative.format(-Math.round(s / 3600), 'hour');
  return day.format(date);
}

function when(t) {
  const date = toDate(t);
  if (!date) return null;
  const today = date.toDateString() === new Date().toDateString();
  return h('time', { datetime: date.toISOString(), title: date.toLocaleString() }, today ? clock.format(date) : `${day.format(date)} ${clock.format(date)}`);
}

function duration(from, to) {
  const start = toDate(from);
  if (!start) return '';
  const s = Math.max(0, Math.round(((toDate(to) ?? Date.now()) - start) / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

const badge = (state) => h('span', { class: `state s-${state || 'idle'}` }, STATE_WORDS[state] ?? state ?? 'idle');

function usageText(u) {
  return [
    u.input != null && `${compact.format(u.input)} in`,
    u.cached ? `${compact.format(u.cached)} cached` : '',
    u.output != null && `${compact.format(u.output)} out`,
    u.cost_usd ? money.format(u.cost_usd) : '',
  ].filter(Boolean).join(' · ');
}

// Plain text with fenced code shown as monospaced blocks.
function textBlocks(text) {
  const out = [];
  let lines = [];
  let code = null;
  const flush = () => {
    const body = lines.join('\n');
    if (code !== null) {
      out.push(h('figure', {}, code && h('figcaption', {}, code), h('pre', { tabindex: '0' }, h('code', {}, body))));
    } else if (body.trim()) {
      out.push(h('p', {}, body.replace(/^\n+|\n+$/g, '')));
    }
    lines = [];
  };
  for (const line of String(text ?? '').split('\n')) {
    const fence = line.match(/^\s*```(.*)$/);
    if (fence && (code === null || !fence[1].trim())) {
      flush();
      code = code === null ? fence[1].trim() : null;
    } else lines.push(line);
  }
  flush();
  return out;
}

// Long text shows its first lines until asked for the rest.
function body(key, text, closedByDefault) {
  const lines = String(text ?? '').split('\n');
  const long = closedByDefault || lines.length > 14 || text.length > 1100;
  const box = h('div', { class: 'text' });
  if (!long) { box.append(...textBlocks(text)); return box; }
  const preview = closedByDefault ? '' : lines.slice(0, 8).join('\n').slice(0, 600);
  const content = h('div');
  const size = lines.length > 1 ? `${lines.length} lines` : `${compact.format(text.length)} characters`;
  const button = h('button', { type: 'button', class: 'more' });
  const draw = () => {
    const open = app.open.get(key) ?? false;
    content.replaceChildren(...textBlocks(open ? text : preview && `${preview}…`));
    button.textContent = open ? 'Show less' : closedByDefault ? 'Show text' : `Show all (${size})`;
    button.setAttribute('aria-expanded', String(open));
  };
  button.addEventListener('click', () => { app.open.set(key, !app.open.get(key)); draw(); });
  draw();
  box.append(content, button);
  return box;
}

/* ---------- room list ---------- */

function renderRooms() {
  const note = $('rooms-note');
  note.textContent = app.roomsError || (app.rooms === null ? 'Loading rooms…' : app.rooms.length ? '' : 'No rooms yet. Start a task and its room appears here.');
  note.classList.toggle('error', !!app.roomsError);
  const rooms = app.rooms ?? [];
  const known = new Set(rooms.map((r) => String(r.id)));
  const time = (r) => toDate(r.updated_at)?.getTime() ?? 0;
  const sorted = [...rooms].sort((a, b) => time(b) - time(a));
  const rows = [];
  for (const room of sorted) {
    if (room.parent_room && known.has(String(room.parent_room))) continue;
    rows.push(roomRow(room, false));
    for (const child of sorted) if (String(child.parent_room) === String(room.id)) rows.push(roomRow(child, true));
  }
  const focused = document.activeElement?.closest('#rooms a')?.getAttribute('href');
  $('rooms').replaceChildren(...rows);
  if (focused) $('rooms').querySelector(`a[href="${CSS.escape(focused)}"]`)?.focus();
}

function roomRow(room, child) {
  return h('li', { class: child ? 'child' : null },
    h('a', { href: `#room=${encodeURIComponent(room.id)}`, 'aria-current': String(room.id) === app.id ? 'page' : null },
      h('span', { class: 'name' }, room.name || room.ask || String(room.id)),
      h('span', { class: 'sub' }, badge(room.state), h('span', { class: 'from' }, [room.origin, room.project].filter(Boolean).join(' · ')), h('span', { class: 'ago' }, ago(room.updated_at)))));
}

/* ---------- conversation ---------- */

const latestRun = () => app.detail?.runs?.at(-1);
// Questions are answered oldest first, one reply each.
const openQuestions = () => {
  const all = (app.detail?.messages ?? []).filter((m) => m.run === latestRun()?.id);
  const answered = new Set(all.filter((m) => m.kind !== 'question').map((m) => m.reply_to));
  return all.filter((m) => m.kind === 'question' && !answered.has(m.seq));
};
const activeRun = () => (ACTIVE.includes(latestRun()?.state) ? latestRun() : null);
const seatIndex = (name) => (app.detail?.seats ?? []).findIndex((s) => s.name === name);

function who(name) {
  if (name === 'human') return h('span', { class: 'who' }, 'You');
  const i = seatIndex(name);
  return h('span', { class: `who${i < 0 ? '' : ` seat-${i % 6}`}` }, name || 'crewroom');
}

// Which answers of a finished run are the last word, and which were replaced by a later round.
function answerRanks() {
  const ranks = new Map();
  const last = new Map();
  for (const m of app.detail.messages) {
    if (m.kind !== 'answer' || m.sender === 'human') continue;
    const key = `${m.run}/${m.sender}`;
    if (last.has(key)) ranks.set(last.get(key), 'earlier');
    last.set(key, m.seq);
  }
  const done = new Set(app.detail.runs.filter((r) => r.state === 'done').map((r) => String(r.id)));
  for (const [key, seq] of last) {
    const [run, sender] = key.split('/');
    if (done.has(run) && sender === 'lead') ranks.set(seq, 'final');
  }
  return ranks;
}

const LABELS = { ask: 'Task', answer: 'Answer', question: 'Question', note: 'Hand-off', refused: 'Refused', digest: 'Digest' };

function entry(m, rank) {
  const key = `m${m.seq}`;
  if (m.kind === 'notice') {
    return h('li', { class: 'entry notice' }, h('span', { class: 'kind' }, 'Notice'), body(key, m.text), when(m.at));
  }
  const to = m.recipients;
  const label = rank === 'final' ? 'Final reply' : rank === 'earlier' ? 'Earlier answer' : m.sender === 'human' && m.kind === 'ask' ? '' : LABELS[m.kind] ?? m.kind;
  const summary = m.summary && m.summary !== m.text ? h('p', { class: 'summary' }, m.summary) : null;
  return h('li', { class: `entry k-${m.kind}${rank ? ` ${rank}` : ''}${m.sender === 'human' ? ' mine' : ''}` },
    h('article', {},
      h('h2', {}, who(m.sender),
        to.length ? h('span', { class: 'to' }, 'to ', ...to.flatMap((r, i) => [i ? ', ' : '', r === 'human' ? 'you' : who(r)])) : '',
        label ? h('span', { class: 'kind' }, label) : '',
        when(m.at)),
      summary,
      body(key, m.text ?? '', m.kind === 'digest' || (rank === 'earlier' && String(m.text).length > 160))));
}

function renderLog() {
  const scroll = $('scroll');
  const log = $('log');
  const atBottom = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 60;
  if (!app.detail) {
    log.replaceChildren();
    $('working').replaceChildren();
    app.nodes.clear();
    $('jump').hidden = true;
    renderStatus();
    return;
  }
  const { messages = [], runs = [] } = app.detail;
  const ranks = answerRanks();
  const first = !app.nodes.size;
  const rows = [];
  const keep = new Set();
  const add = (key, sig, make) => {
    let node = app.nodes.get(key);
    if (node?.sig !== sig) { node = { sig, el: make() }; app.nodes.set(key, node); }
    keep.add(key);
    rows.push(node.el);
  };
  messages.forEach((m, i) => {
    add(m.seq, `${ranks.get(m.seq)}|${m.text?.length}|${m.summary ?? ''}`, () => entry(m, ranks.get(m.seq)));
    if (messages[i + 1]?.run !== m.run) {
      const run = runs.find((r) => String(r.id) === String(m.run));
      if (run && !ACTIVE.includes(run.state)) {
        add(`run${run.id}`, `${run.state}|${run.error}`, () => h('li', { class: `run-end s-${run.state}` },
          h('span', {}, `Run ${STATE_WORDS[run.state] ?? run.state}`, run.ended ? ` in ${duration(run.started, run.ended)}` : ''),
          run.error ? h('span', { class: 'why' }, run.error) : ''));
      }
    }
  });
  for (const key of app.nodes.keys()) if (!keep.has(key)) app.nodes.delete(key);
  // Touch only what changed, so focus and text selection survive updates.
  rows.forEach((el, i) => { if (log.children[i] !== el) log.insertBefore(el, log.children[i] ?? null); });
  while (log.children.length > rows.length) log.lastElementChild.remove();
  renderWorking();
  renderStatus();
  const newest = messages.at(-1)?.seq ?? 0;
  const grew = newest > app.seen;
  app.seen = newest;
  if (first || atBottom) {
    scroll.scrollTop = scroll.scrollHeight;
    $('jump').hidden = true;
  } else if (grew) $('jump').hidden = false;
  if (grew && !first) $('announce').textContent = `New message from ${messages.at(-1).sender === 'human' ? 'you' : messages.at(-1).sender}`;
}

function renderWorking() {
  const run = activeRun();
  const turns = run ? (app.detail.turns ?? []).filter((t) => String(t.run) === String(run.id) && ['queued', 'running'].includes(t.state)) : [];
  const teams = (app.detail.children ?? []).filter((c) => ACTIVE.includes(c.state));
  $('working').replaceChildren(...turns.map((t) => h('li', {}, who(t.seat),
    h('span', {}, t.state === 'running' ? ' is working' : ' is queued'),
    t.attempt > 1 ? ` (attempt ${t.attempt})` : '')),
  ...teams.map((c) => h('li', {}, 'Team ', h('a', { href: `#room=${encodeURIComponent(c.id)}` }, c.name || String(c.id)),
    { queued: ' is queued', running: ' is working', needs_input: ' is waiting for you' }[c.state])),
  ...(run?.state === 'running' || run?.state === 'queued' ? [h('li', { class: 'elapsed' }, `Run time ${duration(run.started)}`)] : []));
}

function renderStatus() {
  const box = $('status');
  if (app.detailError) {
    box.replaceChildren(h('p', { class: 'error' }, app.detailError), h('button', { type: 'button', onclick: () => refresh() }, 'Try again'));
  } else if (app.id && !app.detail) box.replaceChildren(h('p', {}, 'Loading conversation…'));
  else if (app.id) box.replaceChildren(...(app.detail.messages?.length ? [] : [h('p', {}, 'Nothing has been said in this room yet.')]));
  else {
    const harnesses = Object.entries(app.me?.harnesses ?? {});
    box.replaceChildren(
      h('p', {}, 'Describe what you want done. The lead answers it, continues a saved room, or starts a team.'),
      harnesses.length ? h('ul', { class: 'harnesses' }, harnesses.map(([name, info]) => h('li', {},
        h('strong', {}, name), info.ok === false ? h('span', { class: 'error' }, ` unavailable: ${info.reason ?? 'unknown reason'}`) : ` ready ${info.version ?? ''}`))) : '');
  }
}

/* ---------- header, side panel, composer ---------- */

function renderHead() {
  const room = app.detail?.room;
  const state = latestRun()?.state ?? room?.state;
  $('title').textContent = app.id ? room?.name || 'Room' : 'New task';
  $('meta').replaceChildren(...(room ? [badge(state), h('span', {}, [room.origin && `from ${room.origin}`, room.project, latestRun()?.mode].filter(Boolean).join(' · '))] : []));
  $('stop').hidden = !activeRun();
  $('team').hidden = !room;
  $('team').href = `#room=${encodeURIComponent(app.id)}&team`;
  $('close-team').href = `#room=${encodeURIComponent(app.id)}`;
  document.title = `${state === 'needs_input' ? 'Waiting for you · ' : ''}${room?.name ? `${room.name} · ` : ''}Crewroom`;
}

function seatCard(seat, i) {
  const turns = (app.detail.turns ?? []).filter((t) => t.seat === seat.name);
  const last = turns.at(-1);
  const total = {};
  for (const turn of turns) {
    for (const [key, value] of Object.entries(turn.usage)) if (typeof value === 'number') total[key] = (total[key] ?? 0) + value;
  }
  return h('li', { class: 'seat' },
    h('div', { class: 'seat-name' }, h('span', { class: `who seat-${i % 6}` }, seat.name), badge(last?.state)),
    h('dl', {},
      ...[['Harness', seat.harness], ['Model', last?.model ?? seat.model ?? 'default'], ['Effort', seat.effort ?? 'default'],
        ['Access', seat.write ? 'can write' : 'read-only'], ['Role', seat.role], ['Account', seat.account],
        ['Turns', turns.length], ['Tokens', Object.values(total).some(Boolean) ? usageText(total) : '']]
        .filter(([, v]) => v != null && v !== '')
        .map(([k, v]) => h('div', { class: k === 'Access' && seat.write ? 'writes' : null }, h('dt', {}, k), h('dd', {}, String(v))))),
    last?.error ? h('p', { class: 'error' }, last.error) : '');
}

function renderSide() {
  const d = app.detail;
  if (!d) { $('side').replaceChildren(h('p', { class: 'note' }, app.id ? '' : 'The team shows here once a room is open.')); return; }
  const parent = d.room.parent_room;
  $('side').replaceChildren(
    h('h2', {}, 'Seats'),
    d.seats?.length ? h('ul', {}, d.seats.map(seatCard)) : h('p', { class: 'note' }, 'No seats yet.'),
    d.children?.length ? h('h2', {}, 'Teams started from here') : '',
    d.children?.length ? h('ul', { class: 'links' }, d.children.map((c) => h('li', {}, h('a', { href: `#room=${encodeURIComponent(c.id)}` }, c.name || String(c.id)), badge(c.state)))) : '',
    parent ? h('p', {}, h('a', { href: `#room=${encodeURIComponent(parent)}` }, 'Open the room that started this one')) : '',
    d.room.cwd ? h('h2', {}, 'Folder') : '',
    d.room.cwd ? h('p', { class: 'path' }, d.room.cwd) : '');
}

const mode = () => (!app.id ? 'new' : latestRun()?.state === 'needs_input' ? 'answer' : 'say');

function renderComposer() {
  const m = mode();
  const waiting = m === 'answer';
  const [question, ...later] = waiting ? openQuestions() : [];
  $('composer').classList.toggle('answering', waiting);
  $('question').hidden = !waiting;
  $('question-title').textContent = question ? `${question.sender} is waiting for your answer${later.length ? `. ${later.length} more after this one` : ''}` : '';
  $('question-text').textContent = question && later.length ? question.text : '';
  $('text-label').textContent = { new: 'Task', say: 'Message to this room', answer: 'Your answer' }[m];
  $('text').placeholder = { new: 'What should the team do?', say: activeRun() ? 'Add to the run in progress' : 'Continue with the same seats', answer: 'Type your answer' }[m];
  $('project-label').hidden = m !== 'new';
  $('project-hint').hidden = m !== 'new' || !app.me || app.me.projects.length > 0;
  $('send').textContent = app.busy ? 'Sending…' : { new: 'Start task', say: 'Send', answer: 'Send answer' }[m];
  $('send').disabled = app.busy || !app.online || !$('text').value.trim() || (!!app.id && !app.detail);
}

function renderGlobal() {
  const projects = app.me?.projects ?? [];
  const select = $('project');
  const chosen = select.value || localStorage.getItem('project') || '';
  select.replaceChildren(h('option', { value: '' }, projects.length ? 'No project' : 'No projects configured'),
    ...projects.map((p) => h('option', { value: p.name }, p.name)));
  select.value = projects.some((p) => p.name === chosen) ? chosen : '';
  const today = app.me?.usage_today ?? {};
  const counted = [today.runs != null && `${today.runs} runs`, usageText(today)].filter(Boolean).join(' · ');
  $('today').textContent = counted ? `Today: ${counted}` : '';
  renderComposer();
}

function renderRoom() {
  renderHead();
  renderLog();
  renderSide();
  renderComposer();
}

/* ---------- loading and live updates ---------- */

async function loadRooms() {
  try {
    app.rooms = await api('/api/rooms?limit=100');
    app.roomsError = '';
  } catch (error) {
    app.roomsError = error.message;
  }
  renderRooms();
}

async function loadRoom() {
  const id = app.id;
  if (!id) return;
  let detail = null;
  let failure = '';
  try {
    detail = await api(`/api/rooms/${encodeURIComponent(id)}`);
  } catch (error) {
    failure = error.message;
  }
  if (app.id !== id) return;
  if (detail) app.detail = detail;
  app.detailError = failure;
  renderRoom();
}

// Many events arrive together, so they are folded into one reload.
function refresh(delay = 0) {
  if (app.pending) { app.again = true; return; }
  app.pending = setTimeout(async () => {
    await Promise.all([loadRooms(), loadRoom()]);
    app.pending = null;
    if (app.again) { app.again = false; refresh(150); }
  }, delay);
}

function online(value) {
  app.online = value;
  $('conn').textContent = value ? 'Live' : 'Disconnected. Reconnecting…';
  $('conn').classList.toggle('off', !value);
  renderComposer();
}

function connect() {
  app.source?.close();
  clearTimeout(app.retry);
  const source = new EventSource(`/api/events${app.lastEvent ? `?after=${encodeURIComponent(app.lastEvent)}` : ''}`);
  app.source = source;
  const changed = (event) => {
    if (event.lastEventId) app.lastEvent = event.lastEventId;
    if (event.type === 'run') loadState(); // today's usage moves when a run does
    refresh(150);
  };
  for (const type of EVENTS) source.addEventListener(type, changed);
  source.onopen = () => {
    online(true);
    if (!app.me) loadState();
    refresh();
  };
  source.onerror = () => {
    online(false);
    // The browser resumes by itself with Last-Event-ID unless the server refused the request.
    if (source.readyState !== EventSource.CLOSED) return;
    app.retry = setTimeout(async () => {
      try { await api('/api/state'); } catch (error) { if (error.status === 401) return; }
      connect();
    }, 3000);
  };
}

async function loadState() {
  try {
    app.me = await api('/api/state');
  } catch {
    return;
  }
  renderGlobal();
  if (!app.id) renderStatus();
}

/* ---------- navigation and actions ---------- */

function route() {
  const params = new URLSearchParams(location.hash.slice(1));
  const id = params.get('room');
  document.body.dataset.view = id ? (params.has('team') ? 'team' : 'room') : params.has('new') || location.hash === '#new' ? 'new' : 'rooms';
  if (id === app.id) return;
  app.drafts.set(app.id ?? '', $('text').value);
  Object.assign(app, { id, detail: null, detailError: '', seen: 0 });
  app.nodes.clear();
  app.open.clear();
  $('text').value = app.drafts.get(id ?? '') ?? '';
  $('error').hidden = true;
  $('announce').textContent = '';
  renderRooms();
  renderRoom();
  loadRoom();
}

function fail(message) {
  $('error').textContent = message;
  $('error').hidden = !message;
}

async function send(event) {
  event.preventDefault();
  const text = $('text').value.trim();
  if (!text || app.busy || $('send').disabled) return;
  const id = app.id;
  const project = $('project').value;
  // A resend of the same message keeps its request id, so it cannot run twice.
  // An answer names its seat, so that it cannot reach another question. A team's question is asked by no seat of this room.
  const question = mode() === 'answer' ? openQuestions()[0] : null;
  const to = question && seatIndex(question.sender) >= 0 ? [question.sender] : undefined;
  const signature = JSON.stringify([id, project, text]);
  if (app.sent?.signature !== signature) app.sent = { signature, request_id: crypto.randomUUID() };
  const { request_id } = app.sent;
  app.busy = true;
  fail('');
  renderComposer();
  try {
    const result = id
      ? await api(`/api/rooms/${encodeURIComponent(id)}/say`, { text, to, request_id })
      : await api('/api/tasks', { text, ...(project && { project }), request_id });
    app.sent = null;
    app.drafts.delete(id ?? '');
    if (app.id === id) $('text').value = '';
    if (!id && app.id === null) location.hash = `room=${encodeURIComponent(result.room)}`;
    $('scroll').scrollTop = $('scroll').scrollHeight;
    refresh();
  } catch (error) {
    fail(error.message);
  }
  app.busy = false;
  renderComposer();
}

async function stop() {
  const button = $('stop');
  button.disabled = true;
  fail('');
  try {
    await api(`/api/rooms/${encodeURIComponent(app.id)}/cancel`, { request_id: crypto.randomUUID() });
    refresh();
  } catch (error) {
    fail(error.message);
  }
  button.disabled = false;
}

const touch = matchMedia('(pointer: coarse)');

$('composer').addEventListener('submit', send);
$('text').addEventListener('input', renderComposer);
$('text').addEventListener('keydown', (e) => {
  if (e.key !== 'Enter' || e.isComposing) return;
  if (e.ctrlKey || e.metaKey || (!e.shiftKey && !touch.matches)) {
    e.preventDefault();
    $('composer').requestSubmit();
  }
});
$('project').addEventListener('change', (e) => localStorage.setItem('project', e.target.value));
$('stop').addEventListener('click', stop);
new ResizeObserver(() => $('jump').style.setProperty('--composer', `${$('composer').offsetHeight + 8}px`)).observe($('composer'));
$('jump').addEventListener('click', () => { $('scroll').scrollTop = $('scroll').scrollHeight; $('jump').hidden = true; });
$('scroll').addEventListener('scroll', () => {
  const s = $('scroll');
  if (s.scrollHeight - s.scrollTop - s.clientHeight < 60) $('jump').hidden = true;
});
$('gate-retry').addEventListener('click', () => location.reload());
document.querySelector('.skip').addEventListener('click', (e) => {
  e.preventDefault();
  if (document.body.dataset.view === 'rooms') location.hash = 'new';
  requestAnimationFrame(() => $('text').focus());
});
$('rooms').addEventListener('keydown', (e) => {
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
  const links = [...$('rooms').querySelectorAll('a')];
  const next = links[links.indexOf(document.activeElement) + (e.key === 'ArrowDown' ? 1 : -1)];
  if (next) { e.preventDefault(); next.focus(); }
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || !app.id) return;
  const view = document.body.dataset.view;
  if (view === 'team') location.hash = `room=${encodeURIComponent(app.id)}`;
  else if (view === 'room' && matchMedia('(max-width: 760px)').matches) location.hash = '';
});
window.addEventListener('hashchange', route);
setInterval(() => {
  const elapsed = document.querySelector('#working .elapsed');
  if (elapsed && activeRun()) elapsed.textContent = `Run time ${duration(activeRun().started)}`;
}, 1000);
setInterval(renderRooms, 60000);

async function start() {
  // `crewroom open` passes a one-time code in the link.
  const hash = new URLSearchParams(location.hash.slice(1));
  const code = hash.get('code');
  if (code) {
    history.replaceState(null, '', location.pathname);
    try {
      await api('/api/session', { code, request_id: crypto.randomUUID() });
    } catch (error) {
      signedOut(`${error.message} Run crewroom open again for a new link.`);
      return;
    }
  }
  route();
  renderRoom();
  try {
    app.me = await api('/api/state');
    renderGlobal();
    renderStatus();
  } catch (error) {
    if (error.status === 401) return;
  }
  loadRooms();
  connect();
}

start();
