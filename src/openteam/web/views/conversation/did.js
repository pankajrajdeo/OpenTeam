// At the end of a piece of work: how many commands ran and how many files changed, and how often the person was asked. The line opens the list.
import { h } from '../../parts/element.js';
import { count, label } from '../../parts/words.js';
import { rooms } from './talk.js';
import { stepList } from './steps.js';

const KEPT = 40;           // the server gives the steps of so many of the last turns of a room
const RAN = ['done', 'failed'];
const times = (n) => (n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`);

// A run with all that worked for it, as [room, run].
function family(run) {
  const all = rooms().flatMap((r) => r.runs.map((x) => [r, x]));
  const out = all.filter(([, x]) => x.id === run.id);
  for (let i = 0; i < out.length; i++) out.push(...all.filter(([, x]) => x.parent_run === out[i][1].id));
  return out;
}

// { words, groups }, or null when nothing was done or a part of it is too long ago to be counted.
export function did(run) {
  const groups = new Map();
  let commands = 0;
  let asked = 0;
  const files = new Set();
  for (const [room, one] of family(run)) {
    const known = new Set(room.turns.slice(-KEPT).map((t) => t.id));
    const turns = new Map(room.turns.filter((t) => t.run === one.id).map((t) => [t.id, t]));
    if ([...turns.keys()].some((id) => !known.has(id))) return null;
    asked += (room.approvals ?? []).filter((a) => a.run === one.id && ['allowed', 'denied'].includes(a.state)).length;
    for (const s of room.steps ?? []) {
      if (!turns.has(s.turn) || !(s.kind === 'command' ? RAN.includes(s.state) : s.kind === 'edit' && s.state === 'done')) continue;
      if (s.kind === 'command') commands += 1; else files.add(`${room.room.cwd}/${s.title}`);
      const key = `${room.room.id}/${turns.get(s.turn).seat}`;
      if (!groups.has(key)) groups.set(key, { room, seat: turns.get(s.turn).seat, steps: [] });
      groups.get(key).steps.push(s);
    }
  }
  if (!groups.size) return null;
  const words = [commands ? `ran ${count(commands, 'command')}` : '', files.size ? `changed ${count(files.size, 'file')}` : ''].filter(Boolean).join(' and ');
  return { words: `${words[0].toUpperCase()}${words.slice(1)}, ${asked ? `asked you ${times(asked)}` : 'without asking you'}`, groups: [...groups.values()] };
}

export const didList = (groups) => h('div', {}, groups.map((g) => [groups.length > 1 ? h('p', { class: 'small' }, h('b', {}, label(g.seat))) : '', stepList(h('ol', { class: 'steps' }), g.steps, g.room)]));
