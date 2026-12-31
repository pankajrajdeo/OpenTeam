// The head of the view: where one is, and the menu of an open conversation. Also what runs here, and how it is stopped.
import { $, h, icon } from '../parts/element.js';
import { straight } from '../parts/words.js';
import { dialogOpen } from '../parts/dialog.js';
import { app } from '../app/state.js';
import { hooks } from '../app/hooks.js';
import { api } from '../app/server.js';
import { CHAT, active, leadRoom, projectRoom, rooms } from './conversation/talk.js';
import { fail } from './conversation/compose.js';
import { placeId, placeName, sectionName } from './settings/settings.js';
import { nameField, rename, talkMenu } from './talk-actions.js';
import { isOpen, talkOf, talks } from './talks.js';
import { waitCount } from './yours.js';

/* ---------- where one is ---------- */

const nameOf = () =>
  ({
    settings: app.view === 'settings' && placeName(),
    project: app.project,
    work: 'At work',
    earlier: 'Earlier sessions',
    talk: straight(leadRoom()?.room.name) || talks().find(isOpen)?.name || 'Conversation',
  })[app.view] ?? 'New conversation';

// The work that runs here by itself; what a team does for it ends with it.
export const running = () =>
  rooms().filter((r) => {
    const run = active(r);
    return run && !(run.parent_run && rooms().some((x) => active(x)?.id === run.parent_run));
  });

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
  const about = [
    project
      ? h('a', { href: `#project=${encodeURIComponent(project)}` }, icon('folder', 's'), project)
      : talk
        ? 'No project'
        : '',
    from ? `, from ${from}` : '',
    talk && leadRoom().room.archived ? ', archived' : '',
  ].filter(Boolean);
  if ($('about').textContent !== about.map((x) => x.textContent ?? x).join('')) $('about').replaceChildren(...about);
  $('panel-open').hidden = $('more').hidden = !talk;
  const waiting = waitCount();
  const page =
    app.view === 'settings'
      ? placeId()
        ? sectionName()
        : `${sectionName()} · Settings`
      : app.view === 'list'
        ? ''
        : name;
  document.title = `${waiting ? `(${waiting}) ` : ''}${page ? `${page} · ` : ''}OpenTeam`;
}

// With `seat` only that member stops, and the others go on where they can.
export async function stop(room, run, seat) {
  fail('');
  try {
    await api(`/api/rooms/${encodeURIComponent(room)}/cancel`, { run, seat, request_id: crypto.randomUUID() });
  } catch (error) {
    if (error.code !== 'not_active' && error.code !== 'idle') fail(error.message);
  }
  hooks.refresh();
}

$('more').addEventListener('click', () => {
  const t = talkOf(app.id);
  if (t) talkMenu($('more'), t, 'head');
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'F2' || e.defaultPrevented || app.view !== 'talk' || !app.talk || dialogOpen()) return;
  e.preventDefault();
  rename(talkOf(app.id), 'head');
});

// A line under the head as soon as something has gone below it.
const sheets = [...document.querySelectorAll('.work > .scroll')];
export const underline = () =>
  $('main').classList.toggle(
    'scrolled',
    sheets.some((el) => !el.hidden && el.scrollTop > 2),
  );
for (const el of sheets) el.addEventListener('scroll', underline, { passive: true });
