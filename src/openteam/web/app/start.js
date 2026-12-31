// The OpenTeam page: what is drawn when, how one moves about, and how it begins. What agents write reaches the page only
// through parts/text.js, never as HTML.
import { $ } from '../parts/element.js';
import { button } from '../parts/button.js';
import { leave } from '../parts/dialog.js';
import { alsoPrograms, lineUp, setPictures } from '../parts/face.js';
import { slide } from '../parts/move.js';
import { entitle, running } from '../parts/words.js';
import { api } from './server.js';
import { app, named } from './state.js';
import { hooks } from './hooks.js';
import { backToList, cameFromList, here, keepFind, takeOut } from './address.js';
import { readArchived, readAtWork, readRooms, readState, readTalk, readWaiting } from './load.js';
import { connect, hush, listen } from './live.js';
import { drawFoot, drawList } from '../views/list.js';
import { drawHead, underline } from '../views/head.js';
import { diskNote, tell } from '../views/notices.js';
import { drawPanel, drawPanelLive, followPanel } from '../views/panel/frame.js';
import '../views/panel/tabs.js';
import { drawStrip } from '../views/panel/pulls.js';
import { drawBand } from '../views/tasks/band.js';
import { drawStart } from '../views/conversation/start.js';
import { drawLive, drawLog } from '../views/conversation/log.js';
import { drawAsks } from '../views/conversation/asks.js';
import { drawWorking } from '../views/conversation/working.js';
import { drawBox, openDraft } from '../views/conversation/compose.js';
import { drawIdeas } from '../views/conversation/ideas.js';
import { rooms, take } from '../views/conversation/talk.js';
import '../views/conversation/typing.js';
import { leaveDictation } from '../voice/dictate.js';
import { jumpTo } from '../views/search.js';
import { drawProject } from '../views/project/project.js';
import { drawAtWork } from '../views/at-work.js';
import { drawEarlier } from '../views/project/past.js';
import { drawPaused } from '../views/paused.js';
import { drawSettings, placeId } from '../views/settings/settings.js';
import '../views/settings/limits.js';
import '../views/settings/alerts.js';
import { drawChecks } from '../views/settings/routines.js';
import '../views/find/keys.js';
import '../views/find/palette.js';
import '../views/find/quick.js';
import { memberRemembered } from '../views/settings/memory.js';

const touch = matchMedia('(pointer: coarse)');

/* ---------- drawing ---------- */

function draw() {
  drawHead();
  drawStrip();
  drawList();
  drawSettings();
  drawProject();
  drawAtWork();
  drawEarlier();
  drawPaused();
  drawBand();
  drawStart();
  underline();
  drawLog();
  jumpTo();
  drawChecks();
  drawWorking();
  followPanel();
  drawPanel();
  drawAsks();
  drawBox();
  drawIdeas();
}

async function loadState() {
  await Promise.all([readState(), readWaiting(), readAtWork()]);
  if (app.me) {
    document.body.classList.toggle('on-phone', !!app.me.device);
    entitle(app.me.harnesses);
    alsoPrograms(Object.keys(app.me.harnesses));
    if ([lineUp(named().map((m) => m.name)), setPictures(app.me.pictures)].includes(true)) app.nodes.clear();
    drawFoot();
    diskNote(app.me.disk);
  }
  draw();
  follow();
}

// While a program is still being asked, the state is read again. Once, the daemon is told how long the page took.
let following = 0;
let told = false;
function follow() {
  clearTimeout(following);
  if (!app.me) return;
  if (Object.values(app.me.harnesses).some((s) => s.looking || s.age != null)) following = setTimeout(loadState, 600);
  if (told || app.me.device) return;
  told = true;
  api('/api/page-ready', { ms: Math.round(performance.now()) }).catch(() => {});
}

// Many events come together: they make one reading.
let due = null;
let again = false;
function refresh(delay = 0) {
  if (due) {
    again = true;
    return;
  }
  due = setTimeout(async () => {
    await Promise.all([readRooms(), readTalk(), readWaiting(), readAtWork(), app.shelf ? readArchived() : null]);
    due = null;
    draw();
    if (again) {
      again = false;
      refresh(200);
    }
  }, delay);
}

// A message has arrived. A new conversation is opened, if the person did not go elsewhere meanwhile.
async function sent(id, done) {
  if (!id && app.id === null && ['new', 'list'].includes(app.view)) {
    app.sending.delete('');
    location.hash = `room=${encodeURIComponent(done.room)}`;
    refresh();
    return;
  }
  if (app.id === id) await readTalk();
  app.sending.delete(id ?? '');
  draw();
}

function signedOut(message) {
  if (app.me?.device) return location.reload(); // a removed phone gets the pairing page
  hush();
  $('app').hidden = true;
  $('gate').hidden = false;
  if (message) $('gate-text').textContent = message;
}

Object.assign(hooks, { signedOut, reload: loadState, refresh, redraw: draw, sent });

const live = {
  event(type, data) {
    if (['step', 'approval', 'text'].includes(type)) {
      const what = data && take(type, data);
      if (what === 'live') {
        drawLive();
        drawPanelLive();
        return;
      }
      if (what === 'ask') {
        draw();
        Promise.all([readRooms(), readAtWork()]).then(draw);
        return;
      }
      if (type !== 'approval' && !rooms().some((r) => r.room.id === data?.room)) return;
    }
    if (type === 'room' && data?.data?.state === 'shelved') readArchived().then(drawList);
    if (type === 'room' && data?.data?.change && rooms().some((r) => r.room.id === data.room))
      memberRemembered(data.data);
    if (type === 'run' || (type === 'room' && /"(routine|paused)"/.test(JSON.stringify(data))))
      loadState().then(drawPaused);
    refresh(120);
  },
  up() {
    tell('connection');
    loadState();
    refresh();
  },
  down() {
    tell(
      'connection',
      'The connection is lost. OpenTeam tries again by itself. What you type stays here.',
      button('Try now', connect),
    );
    drawBox();
  },
};

/* ---------- moving about ---------- */

// On a phone the list is a page of its own, and then it is the main part with the heading.
const small = matchMedia('(max-width: 700px)');
function landmarks() {
  const alone = small.matches && app.view === 'list';
  $('list-title').hidden = !alone;
  $('side').setAttribute('role', alone ? 'main' : 'navigation');
}
small.addEventListener('change', landmarks);

function route(first = false) {
  const to = here();
  const from = { ...app };
  const moved = ['id', 'view', 'page', 'project'].some((x) => to[x] !== from[x]);
  if (moved) {
    leave();
    leaveDictation();
    $('mentions').hidden = true;
  }
  Object.assign(app, { view: to.view, id: to.id, page: to.page, project: to.project, jump: to.jump, shelf: to.shelf });
  if (document.body.dataset.view !== to.view) {
    if (small.matches)
      slide(() => {
        document.body.dataset.view = to.view;
      });
    else document.body.dataset.view = to.view;
  }
  if (to.view === 'new') $('new-talk').setAttribute('aria-current', 'page');
  else $('new-talk').removeAttribute('aria-current');
  landmarks();
  if (first) app.find = $('find').value = to.find;
  else keepFind(app.find);
  const other = first || to.id !== from.id;
  if (!first && from.view === 'list' && to.view !== 'list') cameFromList();
  const spot = placeId() ?? (to.view === 'settings' ? 'settings' : '');
  for (const a of document.querySelectorAll('#places a[data-place], #settings-link'))
    if ((a.dataset.place ?? 'settings') === spot) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  if (other) {
    const known = to.id && rooms().some((r) => r.room.id === to.id); // another room of the conversation that is open
    if (!known) {
      app.panel = null;
      Object.assign(app, { talk: null, talkError: null, seen: 0, pinned: true });
      app.nodes.clear();
      app.open.clear();
      $('scroll').scrollTop = 0;
      $('log').replaceChildren();
    }
    openDraft();
    if (to.id) readTalk().then(draw);
  }
  draw();
  if (to.shelf && !from.shelf) readArchived().then(drawList);
  if (!moved && to.shelf !== from.shelf)
    ($('list').querySelector('a.talk') ?? $('find')).focus({ preventScroll: true });
  if (first || !moved) return;
  // After a change of view the focus is on its heading; with a keyboard at hand it is where one writes.
  // Back in the list it is on the conversation that was open.
  if (to.view === 'list' && touch.matches)
    (
      [...$('list').querySelectorAll('a.talk')].find((a) => a.dataset.talk === from.id) ??
      $('list').querySelector('a.talk')
    )?.focus({ preventScroll: true });
  else if (to.view === from.view && to.project === from.project && ['settings', 'project'].includes(to.view))
    return; // it stays in the menu of the settings, or on the tab
  else if (['settings', 'project', 'work', 'earlier'].includes(to.view) || touch.matches)
    $('title').focus({ preventScroll: true });
  else $('text').focus();
}

window.addEventListener('hashchange', () => route());
$('back').addEventListener('click', (e) => {
  e.preventDefault();
  backToList();
});
$('skip').addEventListener('click', (e) => {
  e.preventDefault();
  ($('dock').hidden ? $('title') : $('text')).focus();
});
$('find').addEventListener('input', (e) => {
  app.find = e.target.value.trim();
  keepFind(app.find);
  drawList();
});
$('gate-retry').addEventListener('click', () => location.reload());
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && app.me) refresh();
});
setInterval(() => {
  for (const el of document.querySelectorAll('[data-since]')) {
    const now = running(+el.dataset.since);
    if (el.textContent !== now) el.textContent = now;
  }
}, 1000);
setInterval(drawList, 60000);

async function start() {
  // `openteam open` puts a code in the link that works once.
  const code = takeOut('code');
  if (code) {
    try {
      await api('/api/session', { code });
    } catch (error) {
      signedOut(`${error.message} For a new link open the OpenTeam app, or type openteam in Terminal.`);
      return;
    }
  }
  $('find-key').textContent = /Mac|iP/.test(navigator.platform) ? '⌘\u202fK' : 'Ctrl K';
  route(true);
  await Promise.all([loadState(), readRooms(), readArchived()]);
  // On a small screen, where the list is a page of its own: what waits for the person is what one comes for, and with nothing
  // in the list yet, the first task.
  if (small.matches && app.view === 'list' && app.me) {
    if (app.atWork?.waits) location.replace('#work');
    else if (app.rooms && !app.rooms.length && !app.archived?.length) location.replace('#new');
  }
  draw();
  if ($('gate').hidden) listen(live);
}

start();
