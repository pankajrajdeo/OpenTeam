// The conversations as the list and the head of the page see them: a room together with the teams that work for it.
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
    return { id: main.id, ids: group.map((r) => r.id), name: main.name || main.ask || 'Untitled', project: group.find((r) => r.project)?.project ?? '', origin: main.origin,
      pull: group.find((r) => r.pull)?.pull, state: now, busy: [...new Set((teams.length ? teams : running).flatMap((r) => r.seats))], asks: group.reduce((n, r) => n + (r.approvals ?? 0), 0), at: latest.updated_at };
  }).sort((a, b) => b.at - a.at);
}

export const waitsForYou = (t) => t.state === 'needs_input' || t.asks > 0;
export const isOpen = (t) => t.ids.includes(app.id);

/* What was not seen yet: a conversation that changed after it was last open here. The first visit counts everything as seen. */

const seen = store.read('seen', (s) => s?.all > 0, { all: Date.now() / 1000 });
export const fresh = (t) => t.at > (seen[t.id] ?? seen.all) + 1 && !['running', 'queued'].includes(t.state) && !(isOpen(t) && !document.hidden);
export function saw(all) {
  const talk = !document.hidden && app.view === 'talk' && app.talk && all.find(isOpen);
  if (!talk || seen[talk.id] >= talk.at) return;
  seen[talk.id] = talk.at;
  store.write('seen', Object.fromEntries([['all', seen.all], ...Object.entries(seen).filter(([k]) => k !== 'all').sort((a, b) => b[1] - a[1]).slice(0, 200)]));
}
