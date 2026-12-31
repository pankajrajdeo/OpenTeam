// The conversations as the list and the head of the page see them: a room together with the teams that work for it.
import { straight } from '../parts/words.js';
import { store } from '../app/store.js';
import { app } from '../app/state.js';

const ORDER = ['needs_input', 'running', 'queued'];

export function talks(rooms = app.rooms ?? []) {
  const byId = new Map(rooms.map((r) => [r.id, r]));
  const groups = new Map();
  for (const room of rooms) {
    const top = byId.get(room.parent_room) ?? room;
    if (!groups.has(top.ref)) groups.set(top.ref, []);
    groups.get(top.ref).push(room);
  }
  return [...groups.values()].map((group) => {
    const main = group.find((r) => r.lead) ?? group.at(-1);
    const latest = group.reduce((a, b) => (b.updated_at > a.updated_at ? b : a));
    const now = ORDER.find((s) => group.some((r) => r.state === s)) ?? (main.lead ? main : latest).state;
    const running = group.filter((r) => r.state === 'running');
    const teams = running.filter((r) => !r.lead);
    return { id: main.id, main, ids: group.map((r) => r.id), name: straight(main.name || main.ask || 'Untitled'), project: group.find((r) => r.project)?.project ?? '', origin: main.origin,
      pull: group.find((r) => r.pull)?.pull, state: now, busy: [...new Set((teams.length ? teams : running).flatMap((r) => (r.busy?.length ? r.busy : r.seats)))], asks: group.reduce((n, r) => n + (r.approvals ?? 0), 0), yours: main.tasks?.yours ?? 0, paused: running.length && running.every((r) => r.paused) ? running.map((r) => r.paused).sort((a, b) => a.until - b.until)[0] : null, at: latest.updated_at,
      archived: main.archived, pinned: main.pinned };
  }).sort((a, b) => !a.pinned - !b.pinned || b.at - a.at);
}

const known = () => [...talks(), ...talks(app.archived ?? [])];
// A conversation by the id of any of its rooms, also when it is too old for the list.
export const talkOf = (id) => known().find((t) => t.ids.includes(id))
  ?? (app.talk && id === app.id ? talks(app.talk.rooms.map((r) => ({ ...r.room, seats: r.seats.map((s) => s.name ?? s), approvals: 0 })))[0] : undefined);

export const waitsForYou = (t) => t.state === 'needs_input' || t.asks > 0 || t.yours > 0;
export const isOpen = (t) => t.ids.includes(app.id);

/* What was not seen yet: a conversation that changed after it was last open here. The first visit counts everything as seen. */

const seen = store.read('seen', (s) => s?.all > 0, { all: Date.now() / 1000 });
let held = null;         // marked as unread while it is open: it stays so until it is left and opened again

const keep = () => store.write('seen', Object.fromEntries([['all', seen.all], ...Object.entries(seen).filter(([k]) => k !== 'all').sort((a, b) => b[1] - a[1]).slice(0, 200)]));
export const fresh = (t) => t.at > (seen[t.id] ?? seen.all) + 1 && !['running', 'queued'].includes(t.state) && (held === t.id || !isOpen(t) || document.hidden);
export function saw(all) {
  const open = app.view === 'talk' && app.talk && all.find(isOpen);
  if (held && open?.id !== held) held = null;
  if (document.hidden || !open || held || seen[open.id] >= open.at) return;
  seen[open.id] = open.at;
  keep();
}
export function markUnread(t, on) {
  // Not 0: only the newest marks are kept, and one that is missing counts from the first visit on.
  seen[t.id] = on ? Math.min(seen.all, t.at) - 2 : t.at;
  held = on && isOpen(t) ? t.id : null;
  keep();
}
