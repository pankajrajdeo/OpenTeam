// What has changed in the files, for a conversation or for one piece of its work. It is asked once and kept, so that the tab can
// count and the panel shows at once what is known; it is asked again when somebody has worked on it.
import { h } from '../../parts/element.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { drawPanel } from './frame.js';
import { homeOf, rooms } from '../conversation/talk.js';

const kept = new Map(); // place: { found, error, sign, asks }
const placeOf = (room, run) => `${room}:${run ?? ''}`;
const PAUSE = 1500; // between two readings while somebody writes

// The room whose folder the conversation works in: that of the lead, else the first one. It stays the same when others join.
export const workRoom = () => {
  const all = rooms().filter((r) => r.room.project);
  return all.find((r) => r.room.lead) ?? [...all].sort((a, b) => a.room.created - b.room.created)[0] ?? null;
};

// Changes when files may have changed: a step that edited, a piece of work that ended, a notice such as "taken back".
function signOf(id) {
  const cwd = homeOf(id)?.room.cwd;
  return rooms()
    .filter((r) => r.room.cwd === cwd)
    .map((r) =>
      [
        (r.steps ?? []).filter((s) => s.kind === 'edit' && s.state === 'done').length,
        r.runs.map((x) => x.state[0]).join(''),
        r.runs.length,
        r.messages.findLast((m) => m.kind === 'notice')?.seq,
        app.me?.needs_tools,
        r.room.tasks?.done,
        r.runs.reduce((n, x) => n + (x.findings ?? 0), 0),
      ].join('.'),
    )
    .join('|');
}

const addressOf = (room, run) => `/api/rooms/${encodeURIComponent(room)}/changes${run ? `?run=${run}` : ''}`;

export const changed = (room, run) => kept.get(placeOf(room, run)) ?? {};

export async function readChanged(room, run) {
  const place = placeOf(room, run);
  const one = kept.get(place) ?? { asks: 0 };
  kept.set(place, one);
  const mine = ++one.asks;
  one.sign = signOf(room);
  one.at = Date.now();
  let found = null;
  let error = null;
  try {
    found = await api(addressOf(room, run));
  } catch (problem) {
    error = problem;
  }
  if (mine !== one.asks) return;
  Object.assign(one, { found: found ?? one.found, error, asks: mine });
  if (app.panel) drawPanel();
}

// Asks when nothing is known yet or something has happened since.
export function lookAgain(room, run) {
  const one = changed(room, run);
  if (one.sign === signOf(room) || one.due) return;
  if (!one.at || Date.now() - one.at > PAUSE) {
    readChanged(room, run);
    return;
  }
  one.due = setTimeout(() => {
    one.due = 0;
    if (homeOf(room)) readChanged(room, run);
  }, PAUSE);
}

// "You" beside a file that was changed by hand. Not inside the name: the file draws that anew by itself.
export function markYours(files, mine) {
  for (const [name, file] of files) {
    const head = file.el.querySelector('.file-head');
    head.querySelector(':scope > .tag')?.remove();
    if (mine(name)) head.insertBefore(h('span', { class: 'tag' }, 'You'), head.lastElementChild);
  }
}
