// The head of the view: where one is, "Stop" while something runs, and the menu of an open conversation.
import { $, h } from '../parts/element.js';
import { label, list, straight } from '../parts/words.js';
import { dialogOpen } from '../parts/dialog.js';
import { app } from '../app/state.js';
import { hooks } from '../app/hooks.js';
import { api } from '../app/server.js';
import { CHAT, active, leadRoom, projectRoom, rooms } from './conversation/talk.js';
import { fail } from './conversation/compose.js';
import { sectionName } from './settings/settings.js';
import { nameField, rename, talkMenu } from './talk-actions.js';
import { isOpen, talkOf, talks, waitsForYou } from './talks.js';

/* ---------- where one is ---------- */

const nameOf = () => ({ settings: 'Settings', project: app.project, talk: straight(leadRoom()?.room.name) || talks().find(isOpen)?.name || 'Conversation' }[app.view] ?? 'New conversation');

// The work that runs here by itself; what a team does for it ends with it.
const running = () => rooms().filter((r) => { const run = active(r); return run && !(run.parent_run && rooms().some((x) => active(x)?.id === run.parent_run)); });

export function drawHead() {
  const name = nameOf();
  const talk = app.view === 'talk' && app.talk;
  const lead = talk && leadRoom();
  if ($('title').textContent !== name) $('title').textContent = $('title').title = name;
  const field = talk ? nameField(app.id, 'head') : null;
  $('title').hidden = !!field;
  const old = document.querySelector('.top .naming');
  if (old !== field) old?.remove();
  if (field && !field.isConnected) $('title').after(field);
  const project = talk ? projectRoom()?.room.project : null;
  const from = lead && { ...CHAT, cli: 'a terminal' }[lead.room.origin];
  const about = [project ? h('a', { href: `#project=${encodeURIComponent(project)}` }, project) : talk ? 'No project' : '', from ? `, from ${from}` : '', talk && leadRoom().room.archived ? ', archived' : ''].filter(Boolean);
  if ($('about').textContent !== about.map((x) => x.textContent ?? x).join('')) $('about').replaceChildren(...about);
  const work = talk ? running() : [];
  $('stop').hidden = !work.length;
  $('stop-word').textContent = work.length > 1 ? 'Stop all' : 'Stop';
  $('stop').setAttribute('aria-label', work.length > 1 ? 'Stop all work in this conversation' : work.length ? `Stop ${list(busyIn(work[0]))}` : 'Stop');
  $('panel-open').hidden = $('more').hidden = !talk;
  const waiting = talks().filter(waitsForYou).length;
  const page = app.view === 'settings' ? `${sectionName()} · Settings` : app.view === 'list' ? '' : name;
  document.title = `${waiting ? `(${waiting}) ` : ''}${page ? `${page} · ` : ''}Crewroom`;
}

const busyIn = (room) => {
  const names = room.turns.filter((t) => t.state === 'running').map((t) => label(t.seat));
  return names.length ? [...new Set(names)] : [label(room.seats[0]?.name)];
};

export async function stop(room, run) {
  fail('');
  try { await api(`/api/rooms/${encodeURIComponent(room)}/cancel`, { run, request_id: crypto.randomUUID() }); } catch (error) {
    if (error.code !== 'not_active' && error.code !== 'idle') fail(error.message);
  }
  hooks.refresh();
}

$('stop').addEventListener('click', () => { for (const r of running()) stop(r.room.id, active(r).id); });
$('more').addEventListener('click', () => { const t = talkOf(app.id); if (t) talkMenu($('more'), t, 'head'); });
document.addEventListener('keydown', (e) => {
  if (e.key !== 'F2' || e.defaultPrevented || app.view !== 'talk' || !app.talk || dialogOpen()) return;
  e.preventDefault();
  rename(talkOf(app.id), 'head');
});

// A line under the head as soon as something has gone below it.
for (const el of document.querySelectorAll('.work > .scroll')) el.addEventListener('scroll', () => el.classList.toggle('scrolled', el.scrollTop > 2), { passive: true });
