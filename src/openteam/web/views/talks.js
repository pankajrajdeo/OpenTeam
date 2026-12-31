// The conversations as the list and the head of the page see them: a room together with the teams that work for it.
import { straight } from '../parts/words.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';
import { inTalks } from './yours.js';

const ORDER = ['needs_input', 'running', 'queued'];

export function talks(rooms = app.rooms ?? []) {
  const byId = new Map(rooms.map((r) => [r.id, r]));
  const groups = new Map();
  for (const room of rooms) {
    const top = byId.get(room.parent_room) ?? room;
    if (!groups.has(top.ref)) groups.set(top.ref, []);
    groups.get(top.ref).push(room);
  }
  return [...groups.values()]
    .map((group) => {
      const main = group.find((r) => r.lead) ?? group.at(-1);
      const latest = group.reduce((a, b) => (b.updated_at > a.updated_at ? b : a));
      const now = ORDER.find((s) => group.some((r) => r.state === s)) ?? (main.lead ? main : latest).state;
      const running = group.filter((r) => r.state === 'running');
      const teams = running.filter((r) => !r.lead);
      return {
        id: main.id,
        main,
        ids: group.map((r) => r.id),
        name: straight(main.name || main.ask || 'Untitled'),
        project: group.find((r) => r.project)?.project ?? '',
        origin: main.origin,
        pull: group.find((r) => r.pull)?.pull,
        state: now,
        busy: [...new Set((teams.length ? teams : running).flatMap((r) => (r.busy?.length ? r.busy : r.seats)))],
        asks: group.reduce((n, r) => n + (r.approvals ?? 0), 0),
        yours: main.tasks?.yours ?? 0,
        news: newest(group),
        paused:
          running.length && running.every((r) => r.paused)
            ? running.map((r) => r.paused).sort((a, b) => a.until - b.until)[0]
            : null,
        at: latest.updated_at,
        archived: main.archived,
        pinned: main.pinned,
      };
    })
    .sort((a, b) => !a.pinned - !b.pinned || b.at - a.at);
}

const known = () => [...talks(), ...talks(app.archived ?? [])];
// A conversation by the id of any of its rooms, also when it is too old for the list.
export const talkOf = (id) =>
  known().find((t) => t.ids.includes(id)) ??
  (app.talk && id === app.id
    ? talks(app.talk.rooms.map((r) => ({ ...r.room, seats: r.seats.map((s) => s.name ?? s), approvals: 0 })))[0]
    : undefined);

// How its last work ended, when the person has not looked since. The server keeps that, so it is the same on the phone and in the Dock.
const NEWS = {
  failed: ['failed', 'Failed'],
  timeout: ['failed', 'Ran out of time'],
  lost: ['failed', 'Broke off'],
  partial: ['failed', 'Partly done'],
  done: ['done', 'Finished'],
  unread: ['done', 'Marked as unread'],
};
export const newsWords = (news) => NEWS[news] ?? null;
const newest = (group) =>
  Object.keys(NEWS).find((k) => group.some((r) => r.news === k)) ?? group.find((r) => r.news)?.news ?? null;

export const isOpen = (t) => t.ids.includes(app.id);
let held = null; // marked as unread while it is open: it stays so until it is left and opened again
const looking = (t) => app.view === 'talk' && isOpen(t) && !document.hidden && held !== t.id;
const ended = (t) => !!t.news && !looking(t) && !ORDER.includes(t.state);

export const unseen = (t) => ended(t) && NEWS[t.news]?.[0] === 'failed';
export const fresh = (t) => ended(t) && !unseen(t); // new, but it waits for nobody: a dot is enough
// What waits for the person in this conversation. The server alone says what that is (engine/yours.py).
export const itemsOf = (t) => inTalks().filter((i) => t.ids.includes(i.room));
export const waitsForYou = (t) => itemsOf(t).length > 0;

const mark = async (t, on) => {
  await api(`/api/conversations/${encodeURIComponent(t.id)}/looked`, { on });
};
let told = null; // what was told to the server already, until the list is read again
export function saw(all) {
  const open = all.find(isOpen);
  if (held && open?.id !== held) held = null;
  if (!open?.news || !app.talk || !looking(open) || told === app.rooms) return;
  told = app.rooms;
  mark(open, true).catch(() => {}); // it is told again with the next news
}
export async function markUnread(t, on) {
  held = on && isOpen(t) ? t.id : null;
  await mark(t, !on);
}
