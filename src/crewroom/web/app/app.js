// The Crewroom page. What agents write reaches the page only through text.js, never as HTML.
import { h } from '../parts/text.js';
import { $, ago, api, app, cancel, clock, close, dialog, face, form, hooks, icon, label, lasted, list, named, ready, store, tokens } from '../parts/ui.js';
import { WORDS, active, approvals, leadRoom, people, phase, projectRoom, questions, rooms, seatOf, take as takeNews } from '../views/conversation/talk.js';
import { drawSettings } from '../views/settings/settings.js';
import { bottom, drawLive, drawLog } from '../views/conversation/log.js';
import { attach, drawBox, drawFiles, fail, mention, menu, send, setting, suggest, take, typed, write } from '../views/conversation/compose.js';
import { dictate, dropDictation, endDictation } from '../voice/dictate.js';
import { memberPanel } from '../views/conversation/work.js';
import { changesPanel } from '../views/panel/changes.js';
import '../views/settings/crew.js';
import '../views/project/projects.js';
import '../views/settings/memory.js';
import { drawProject } from '../views/project/project.js';
import '../views/panel/checks.js';
import { drawStrip, pullWord } from '../views/panel/pulls.js';
import '../views/settings/usage.js';
import '../views/settings/tools/tools.js';
import '../views/settings/skills/skills.js';
import '../views/settings/phone.js';
import '../views/settings/channels.js';
import { drawChecks } from '../views/settings/routines.js';
import { drawFound, hits, jumpTo } from '../views/search.js';
import '../views/settings/desk.js';
import '../views/settings/teams.js';

const EVENTS = ['message', 'turn', 'run', 'room', 'notice', 'task', 'step', 'approval', 'text'];
const touch = matchMedia('(pointer: coarse)');
const narrow = matchMedia('(max-width: 760px)');
const CHAT = { slack: 'Slack', teams: 'Teams', telegram: 'Telegram' };


/* ---------- requests ---------- */

function signedOut(message) {
  if (app.me?.device) return location.reload();  // a removed phone gets the pairing page
  app.source?.close();
  clearTimeout(app.retry);
  $('app').hidden = true;
  $('gate').hidden = false;
  if (message) $('gate-text').textContent = message;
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
    return { id: main.id, ids: group.map((r) => r.id), name: main.name || main.ask || 'Untitled', project: group.find((r) => r.project)?.project, origin: main.origin, pull: group.find((r) => r.pull)?.pull, state, asks: group.reduce((n, r) => n + (r.approvals ?? 0), 0), yours: main.tasks?.yours ?? 0, at: latest.updated_at };
  }).sort((a, b) => b.at - a.at);
}

// What was not seen yet: a conversation that changed after it was last open here. The first visit counts everything as seen.
const seen = (() => { try { return JSON.parse(store.get('seen')) ?? { all: Date.now() / 1000 }; } catch { return { all: Date.now() / 1000 }; } })();
const unread = (t) => t.at > (seen[t.id] ?? seen.all) + 1 && !['running', 'queued'].includes(t.state) && !(t.ids.includes(app.id) && !document.hidden);
function saw() {
  const talk = !document.hidden && app.view === 'talk' && app.talk && talks().find((t) => t.ids.includes(app.id));
  if (!talk || seen[talk.id] >= talk.at) return;
  seen[talk.id] = talk.at;
  store.set('seen', JSON.stringify(Object.fromEntries([['all', seen.all], ...Object.entries(seen).filter(([k]) => k !== 'all').sort((a, b) => b[1] - a[1]).slice(0, 200)])));
}
const needsYou = (t) => t.state === 'needs_input' || t.asks > 0 || t.yours > 0;

function row(talk) {
  const from = { ...CHAT, cli: 'Terminal' }[talk.origin];
  const state = talk.asks ? h('span', { class: 'st-needs_input' }, talk.asks > 1 ? `${talk.asks} things to allow` : 'Asks for your yes') : talk.yours && talk.state !== 'needs_input' ? h('span', { class: 'st-needs_input' }, talk.yours > 1 ? `${talk.yours} tasks wait for a person` : 'A task waits for a person') : WORDS[talk.state] && talk.state !== 'done' ? h('span', { class: `st-${talk.state}` }, WORDS[talk.state]) : '';
  const fresh = unread(talk);
  return h('li', {}, h('a', { class: fresh ? 'unread' : null, href: `#room=${encodeURIComponent(talk.id)}`, 'aria-current': talk.ids.includes(app.id) ? 'page' : null },
    h('span', { class: 'name', dir: 'auto' }, talk.name, fresh ? h('span', { class: 'sr' }, ' (new)') : ''), h('time', { datetime: new Date(talk.at * 1000).toISOString() }, ago(talk.at)),
    state || from || talk.project || talk.pull ? h('span', { class: 'sub' }, state, pullWord(talk.pull), h('span', {}, [talk.project, from].filter(Boolean).join(' · '))) : ''));
}

function drawList() {
  const all = talks();
  const find = app.find.toLowerCase();
  const shown = all.filter((t) => !find || `${t.name} ${t.project ?? ''}`.toLowerCase().includes(find));
  saw();
  const needs = shown.filter(needsYou);
  const others = shown.filter((t) => !needsYou(t));
  const ideas = !find && app.me?.proposals ? [h('li', {}, h('a', { href: '#settings=memory' }, h('span', { class: 'name' }, app.me.proposals === 1 ? 'Something to remember' : `${app.me.proposals} things to remember`), h('span', { class: 'sub' }, h('span', {}, 'Proposed by the crew'))))] : [];
  if (!find && app.me?.questions) ideas.push(h('li', {}, h('a', { href: '#settings=agents' }, h('span', { class: 'name' }, app.me.questions === 1 ? 'A question to decide' : `${app.me.questions} questions to decide`), h('span', { class: 'sub' }, h('span', {}, 'From a channel agent')))));
  const checks = app.me?.check_proposals?.length;
  if (!find && checks) ideas.push(h('li', {}, h('a', { href: '#settings=projects' }, h('span', { class: 'name' }, checks === 1 ? 'A check to keep' : `${checks} checks to keep`), h('span', { class: 'sub' }, h('span', {}, 'Proposed by the crew')))));
  const focus = document.activeElement?.closest('#list a')?.getAttribute('href');
  const stuck = app.me?.routines_stuck;
  if (!find && stuck) ideas.push(h('li', {}, h('a', { href: '#settings=routines' }, h('span', { class: 'name' }, stuck === 1 ? 'A routine waits for you' : `${stuck} routines wait for you`), h('span', { class: 'sub' }, h('span', {}, 'Paused until you look at it')))));
  $('needs').hidden = !needs.length && !ideas.length;
  $('needs').querySelector('ul').replaceChildren(...needs.map(row), ...ideas);
  $('others').querySelector('ul').replaceChildren(...others.map(row));
  if (focus) $('list').querySelector(`a[href="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  const note = app.roomsError || (app.rooms === null ? 'Loading conversations…' : !all.length ? 'Your conversations appear here.' : !shown.length && !hits() ? `Nothing found for “${app.find}”.` : '');
  $('list-note').textContent = note;
  $('list-note').hidden = !note;
  $('list-note').className = app.roomsError ? 'error note' : 'note';
  $('find').hidden = !all.length && !app.find;
  drawFound();
  $('older').hidden = (app.rooms?.length ?? 0) < app.limit || app.limit >= 500;
  title();
}

function title() {
  const waiting = talks().filter(needsYou).length;
  const name = app.view === 'settings' ? 'Settings' : app.view === 'project' ? app.project : app.id ? $('title').textContent : '';
  document.title = `${waiting ? `(${waiting}) ` : ''}${name ? `${name} · ` : ''}Crewroom`;
}

function drawStatus() {
  const box = $('status');
  if (app.talkError && !app.talk) return box.replaceChildren(h('div', { class: 'lead-in' }, h('h2', {}, 'This conversation could not be opened'), h('p', { class: 'error' }, app.talkError), h('div', { class: 'starts' }, h('button', { type: 'button', onclick: () => refresh() }, 'Try again'))));
  if (app.id) return box.replaceChildren(app.talk ? '' : h('p', { class: 'note lead-in' }, 'Loading conversation…'));
  if (app.sending) return box.replaceChildren();
  const project = setting().project?.name ?? '';
  const use = (text) => () => write(text);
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
    const { behind } = busy.length ? {} : inside.flatMap((r) => r.turns ?? []).find((t) => t.state === 'queued' && t.behind) ?? {};
    const shared = room.room.tasks;
    const does = inside.map((r) => phase(active(r))).find(Boolean) ?? 'working';
    rows.push(h('li', { 'data-run': run.id }, h('span', { class: 'faces' }, who.slice(0, 4).map((b) => face(b.name, b.harness, busy.length ? 'busy' : ''))),
      h('span', {}, approvals().some((a) => inside.includes(a.home)) ? 'Waits for your yes · ' : busy.length ? `${names} ${busy.length > 1 ? 'are' : 'is'} ${does} · ` : behind ? [`Waits until ${label(behind.seat)} is done in this folder: `, h('a', { href: `#room=${encodeURIComponent(behind.room)}` }, behind.name), ' · '] : shared?.joins ? 'Joins finished work · ' : shared?.until ? `Waits for the limit until ${clock.format(new Date(shared.until * 1000))} · ` : 'Starting · ', h('time', { 'data-since': run.started ?? Date.now() / 1000 }, lasted(run.started ?? Date.now() / 1000))),
      h('button', { type: 'button', onclick: (e) => stop(room.room.id, run.id, e.currentTarget) }, rooms().filter(active).length > inside.length ? `Stop ${names || label(room.seats[0]?.name)}` : 'Stop')));
  }
  // Focus stays on the same control of the same work, or leaves the row: never on another "Stop".
  const held = $('working').contains(document.activeElement) ? document.activeElement : null;
  const same = held && `li[data-run="${held.closest('li').dataset.run}"] ${held.localName}`;
  $('working').replaceChildren(...rows);
  if (held) ($('working').querySelector(same) ?? $('text')).focus();
}

/* ---------- header and details ---------- */

function drawHead() {
  const lead = leadRoom();
  const talk = talks().find((t) => t.ids.includes(app.id));
  $('title').textContent = app.view === 'settings' ? 'Settings' : app.view === 'project' ? app.project : !app.id ? 'New conversation' : lead?.room.name || talk?.name || 'Conversation';
  const project = projectRoom()?.room.project;
  const shows = app.id && app.view === 'talk' && lead;
  const from = shows && { slack: 'from Slack', teams: 'from Teams', telegram: 'from Telegram', cli: 'from a terminal' }[lead.room.origin];
  $('meta').replaceChildren(...(shows ? [project ? h('a', { href: `#project=${encodeURIComponent(project)}`, title: 'What goes on in this project' }, project) : 'No project', from ? ` · ${from}` : ''] : []));
  const chat = shows && (lead.room.in_chat ?? app.me?.chats?.[0]);
  $('in-chat').hidden = !chat || !!app.me.device || (lead.room.in_chat && !lead.room.shared);
  $('in-chat').textContent = lead?.room.in_chat ? `Stop showing it in ${CHAT[chat]}` : `Continue in ${CHAT[chat]}`;
  const seats = new Map(rooms().flatMap((r) => r.seats.map((s) => [s.name, [s, r]])));
  const waits = questions();
  $('room-faces').replaceChildren(...[...seats.values()].slice(0, 5).map(([s, r]) => face(s.name, s.harness, waits.some((q) => q.room === r && q.sender === s.name) ? 'asks' : r.turns.some((t) => t.seat === s.name && t.state === 'running') ? 'busy' : '')));
  $('details').hidden = $('more').hidden = !app.talk || app.view !== 'talk';
  $('details').setAttribute('aria-label', `Details. In this conversation: ${list([...seats.keys()].map(label))}`);
  title();
}

// The side panel shows the details of the conversation, or what a module put there with hooks.showPanel({ id, title,
// wide, draw(box), update(box) }). draw fills it once; update, if given, runs again after each change.
function drawPanel() {
  const { panel } = app;
  const open = !!panel || (store.get('panel') === 'open' && !!app.talk && app.view === 'talk');
  $('app').classList.toggle('with-panel', open);
  $('app').classList.toggle('wide-panel', !!panel?.wide);
  $('details').setAttribute('aria-expanded', String(open && !panel));
  $('panel-title').textContent = panel?.title ?? 'Details';
  $('panel').setAttribute('aria-label', panel?.title ?? 'Details');
  if (!open) return;
  if (panel) {
    if ($('panel-body').dataset.panel === panel.id) panel.update?.($('panel-body').firstElementChild);
    else {
      const box = h('div', { class: 'panel-view' });
      $('panel-body').replaceChildren(box);
      $('panel-body').dataset.panel = panel.id;
      panel.draw(box);
    }
    return;
  }
  delete $('panel-body').dataset.panel;
  const parts = rooms().map((r) => h('section', {}, h('h3', {}, r.room.lead ? 'Lead' : rooms().length > 1 ? r.room.name : 'Members'), r.seats.map((s) => {
    const turns = r.turns.filter((t) => t.seat === s.name);
    const last = turns.at(-1);
    const sum = {};
    for (const t of turns) for (const [k, v] of Object.entries(t.usage)) if (typeof v === 'number') sum[k] = (sum[k] ?? 0) + v;
    return h('button', { type: 'button', class: 'seat', 'aria-label': `See the work of ${label(s.name)}`, onclick: () => memberPanel(r.room.id, s.name) }, face(s.name, s.harness, last?.state === 'running' ? 'busy' : ''),
      h('strong', {}, label(s.name)), icon('chevron'),
      h('span', {}, [label(s.harness), last?.model ?? s.model, s.effort && `${s.effort} effort`, s.write ? 'may change files' : 'reads only', s.role].filter(Boolean).join(' · ')),
      turns.length ? h('span', {}, `${turns.length} ${turns.length > 1 ? 'turns' : 'turn'}${tokens(sum) ? ` · tokens: ${tokens(sum)}` : ''}`) : '',
      last?.error ? h('span', { class: 'error' }, last.error) : '');
  })));
  const folder = projectRoom();
  const today = app.me?.usage_today;
  $('panel-body').replaceChildren(...parts,
    folder?.room.cwd ? h('section', {}, h('h3', {}, 'Folder'), h('p', { class: 'path note' }, folder.room.cwd), folder.room.project ? h('button', { type: 'button', class: 'unfold', onclick: () => changesPanel(folder.room.id) }, 'See what changed') : '') : '',
    today ? h('section', {}, h('h3', {}, 'All conversations today'), h('p', { class: 'note' }, `${today.runs} ${today.runs === 1 ? 'task' : 'tasks'}${tokens(today) ? ` · tokens: ${tokens(today)}` : ''}`)) : '');
}

/* ---------- actions ---------- */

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

// The same conversation goes on in the chat app too: its last result is sent there, to the person's own chat.
async function inChat() {
  const lead = leadRoom();
  const on = !lead.room.in_chat;
  const where = CHAT[lead.room.in_chat ?? app.me.chats[0]];
  try { await api(`/api/rooms/${encodeURIComponent(lead.room.id)}/share`, { on }); $('announce').textContent = on ? `It is in ${where} now.` : `It is no longer shown in ${where}.`; } catch (error) { fail(error.message); }
  refresh();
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

/* ---------- drawing and loading ---------- */

function draw() {
  drawHead();
  drawStrip();
  drawList();
  drawSettings();
  drawProject();
  drawStatus();
  drawLog();
  jumpTo();
  drawChecks();
  drawWorking();
  drawPanel();
  drawBox();
}

function drawState() {
  const { me } = app;
  document.body.classList.toggle('on-phone', !!me.device);
  const crew = [...named().map((m) => [m.name, m.harness]), ...ready().map((n) => [n, n])];
  $('crew-faces').replaceChildren(...crew.slice(0, 5).map(([n, t]) => face(n, t)));
  $('crew-word').textContent = crew.length ? 'Settings' : 'Set up the crew';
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
  document.body.classList.toggle('offline', !value);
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
    if (['step', 'approval', 'text'].includes(event.type)) {
      let news = {};
      try { news = JSON.parse(event.data); } catch { /* reloaded below */ }
      const what = takeNews(event.type, news);
      if (what === 'live') { drawLive(); drawPanelLive(); return; }
      if (what === 'ask') { draw(); loadList(); return; }
      if (event.type !== 'approval' && !rooms().some((r) => r.room.id === news.room)) return;
    }
    if (event.type === 'run' || (event.type === 'room' && event.data.includes('"routine"'))) loadState();
    refresh(120);
  };
  for (const type of EVENTS) source.addEventListener(type, changed);
  hooks.stream(source);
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

let panelDue = 0;
function drawPanelLive() {
  if (!app.panel?.update || panelDue) return;
  panelDue = requestAnimationFrame(() => { panelDue = 0; drawPanel(); });
}

// A message has arrived. A new conversation is opened, if the person did not go elsewhere meanwhile.
async function sent(id, done) {
  if (!id && app.id === null && app.view !== 'settings') {
    app.sending = null;
    location.hash = `room=${encodeURIComponent(done.room)}`;
    refresh();
    return;
  }
  await load();
  app.sending = null;
  draw();
}

function showPanel(view) {
  if (!app.panel) app.before = document.activeElement;
  app.panel = view;
  delete $('panel-body').dataset.panel;
  drawPanel();
  $('close-panel').focus({ preventScroll: true });
}

function closePanel() {
  if (app.panel) {
    app.panel = null;
    app.before?.isConnected ? app.before.focus({ preventScroll: true }) : $('text').focus({ preventScroll: true });
    drawPanel();
  } else { panel(false); $('details').focus(); }
}

Object.assign(hooks, { signedOut, reload: loadState, refresh, redraw: draw, sent, showPanel, closePanel, reconnect: () => { if (app.source) connect(); } });

/* ---------- moving about ---------- */

function route(first) {
  const hash = new URLSearchParams(location.hash.slice(1));
  const id = hash.get('room');
  const view = id ? 'talk' : hash.has('settings') || hash.has('crew') ? 'settings' : hash.has('project') ? 'project' : hash.has('new') ? 'new' : 'list';
  const other = view === 'project' && hash.get('project') !== app.project;
  app.project = hash.get('project');
  app.jump = Number(hash.get('at')) || null;
  const moved = id !== app.id || view !== app.view;
  const page = hash.get('settings') || 'crew';
  const turned = view === 'settings' && page !== app.page;
  app.page = page;
  document.body.dataset.view = app.view = view;
  if ((turned || other) && !moved) draw();
  $('crew-link').toggleAttribute('aria-current', view === 'settings');
  if (!moved && first !== true) return app.jump && draw();
  dropDictation();
  app.panel = null;
  if (id !== app.id || first === true) {
    // Another room of the conversation that is open already.
    const known = id && rooms().some((r) => r.room.id === id);
    Object.assign(app, { id, ...(known ? {} : { talk: null, talkError: '', seen: 0 }) });
    if (!known) { app.pinned = true; $('scroll').scrollTop = 0; app.nodes.clear(); app.open.clear(); $('log').replaceChildren(); }
    $('text').value = app.drafts.get(id ?? '') ?? '';
    drawFiles();
    fail('');
    typed();
    if (id) load().then(draw);
  }
  $('mentions').hidden = true;
  drawList();
  draw();
  if (first === true || touch.matches) return;
  ['settings', 'project'].includes(view) ? $('title').focus() : $('text').focus();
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
    if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); take(menu.at); return; }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); menu.closed = menu.from; suggest(); return; }
  }
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey || (!e.shiftKey && !e.altKey && !touch.matches))) { e.preventDefault(); send(undefined, e.ctrlKey || e.metaKey); }
});
$('mic').addEventListener('click', dictate);
$('voice-cancel').addEventListener('click', dropDictation);
$('clip').addEventListener('click', () => $('file').click());
$('file').addEventListener('change', (e) => { attach([...e.target.files]); e.target.value = ''; $('text').focus(); });
$('text').addEventListener('paste', (e) => {
  const brought = [...e.clipboardData?.files ?? []];
  if (brought.length && !e.clipboardData.getData('text/plain')) { e.preventDefault(); attach(brought); }
});
// Files may be dropped anywhere on the conversation.
let over = 0;
const dropping = (on) => $('main').classList.toggle('dropping', on && !$('dock').hidden);
const brings = (e) => [...e.dataTransfer?.types ?? []].includes('Files');
document.addEventListener('dragenter', (e) => { if (brings(e)) { over++; dropping(true); } });
document.addEventListener('dragleave', (e) => { if (brings(e) && --over <= 0) { over = 0; dropping(false); } });
document.addEventListener('dragover', (e) => { if (brings(e)) e.preventDefault(); });
document.addEventListener('drop', (e) => { if (!brings(e)) return; e.preventDefault(); over = 0; dropping(false); if (!$('dock').hidden) attach([...e.dataTransfer.files]); });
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
$('details').addEventListener('click', () => { const open = !!app.panel || store.get('panel') !== 'open'; app.panel = null; panel(open); if (open && matchMedia('(max-width: 1180px)').matches) $('close-panel').focus(); });
$('close-panel').addEventListener('click', closePanel);
for (const [id, act] of [['rename', renameTalk], ['delete', deleteTalk], ['in-chat', inChat], ['copy-link', async () => { try { await navigator.clipboard.writeText(location.href); $('announce').textContent = 'Link copied.'; } catch { fail('The link could not be copied. Copy it from the address bar.'); } }]]) {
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
  if ($('app').classList.contains('with-panel') && $('panel').contains(document.activeElement)) closePanel();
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
