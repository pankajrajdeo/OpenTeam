// The head of the view: where one is, "Stop" while something runs, and what can be done with an open conversation.
import { $, h } from '../parts/element.js';
import { label, list } from '../parts/words.js';
import { cancel, close, dialog } from '../parts/dialog.js';
import { form } from '../parts/field.js';
import { submit, submitForGood } from '../parts/button.js';
import { pick } from '../parts/menu.js';
import { drafts } from '../app/store.js';
import { app } from '../app/state.js';
import { hooks } from '../app/hooks.js';
import { api } from '../app/server.js';
import { CHAT, active, leadRoom, projectRoom, rooms } from './conversation/talk.js';
import { fail } from './conversation/compose.js';
import { sectionName } from './settings/settings.js';
import { announce } from './notices.js';
import { isOpen, talks, waitsForYou } from './talks.js';

/* ---------- where one is ---------- */

const nameOf = () => ({ settings: 'Settings', project: app.project, talk: leadRoom()?.room.name || talks().find(isOpen)?.name || 'Conversation' }[app.view] ?? 'New conversation');

// The work that runs here by itself; what a team does for it ends with it.
const running = () => rooms().filter((r) => { const run = active(r); return run && !(run.parent_run && rooms().some((x) => active(x)?.id === run.parent_run)); });

export function drawHead() {
  const name = nameOf();
  const talk = app.view === 'talk' && app.talk;
  const lead = talk && leadRoom();
  if ($('title').textContent !== name) $('title').textContent = $('title').title = name;
  const project = talk ? projectRoom()?.room.project : null;
  const from = lead && { ...CHAT, cli: 'a terminal' }[lead.room.origin];
  const about = [project ? h('a', { href: `#project=${encodeURIComponent(project)}` }, project) : talk ? 'No project' : '', from ? `, from ${from}` : ''].filter(Boolean);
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

/* ---------- what can be done with a conversation ---------- */

function rename() {
  const main = leadRoom().room;
  const input = h('input', { name: 'name', value: main.name, maxlength: 80, required: true, autocomplete: 'off', dir: 'auto' });
  dialog('Rename conversation', form(async (data) => {
    await api(`/api/conversations/${encodeURIComponent(main.id)}/rename`, { name: data.get('name') });
    close();
    hooks.refresh();
  }, h('label', { class: 'f' }, 'Name', input), h('div', { class: 'acts' }, cancel(), submit('Save name'))));
  input.select();
}

function remove() {
  const { id } = app;
  const busy = rooms().some(active);
  dialog('Delete this conversation?', form(async () => {
    await api(`/api/conversations/${encodeURIComponent(id)}/delete`, {});
    drafts.set(id, '');
    close();
    location.hash = matchMedia('(max-width: 700px)').matches ? '' : 'new';
    hooks.refresh();
  }, h('p', {}, `“${$('title').textContent}” and everything said in it are removed from this computer. This cannot be undone.${busy ? ' The work in it is stopped.' : ''}`),
  h('div', { class: 'acts' }, cancel(), submitForGood('Delete conversation'))));
}

// The same conversation goes on in the chat app too: its last result is sent there, to the person's own chat.
async function share(room, where) {
  const on = !room.in_chat;
  try { await api(`/api/rooms/${encodeURIComponent(room.id)}/share`, { on }); announce(on ? `It is in ${where} now.` : `It is no longer shown in ${where}.`); } catch (error) { fail(error.message); }
  hooks.refresh();
}

async function copyLink() {
  try { await navigator.clipboard.writeText(`${location.origin}/#room=${encodeURIComponent(app.id)}`); } catch { return fail('The link could not be copied. Copy it from the address bar.'); }
  const word = $('head-said');
  word.textContent = 'Link copied';
  setTimeout(() => { word.textContent = ''; }, 1800);
}

function more() {
  const { room } = leadRoom();
  const chat = room.in_chat ?? app.me?.chats?.[0];
  const shares = chat && !app.me.device && !(room.in_chat && !room.shared);
  pick($('more'), 'More for this conversation', [
    { title: 'Rename…', icon: 'edit', act: rename },
    shares ? { title: room.in_chat ? `Stop showing it in ${CHAT[chat]}` : `Continue in ${CHAT[chat]}`, icon: 'say', act: () => share(room, CHAT[chat]) } : null,
    { title: 'Copy link', icon: 'copy', act: copyLink },
    { line: true },
    { title: 'Delete…', icon: 'trash', bad: true, act: remove },
  ]);
}

$('stop').addEventListener('click', () => { for (const r of running()) stop(r.room.id, active(r).id); });
$('more').addEventListener('click', more);
