// Over the message box: work that waits for a place or has a phase, and each piece of work with its own "Stop" when there are several.
import { $, h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { clock, label, list, ticking } from '../../parts/words.js';
import { keyed } from '../../parts/keyed.js';
import { state } from '../../parts/state.js';
import { active, approvals, phase, rooms } from './talk.js';
import { stop } from '../head.js';

export function drawWorking() {
  const rows = [];
  for (const room of rooms()) {
    const run = active(room);
    if (!run || run.state === 'needs_input' || (run.parent_run && rooms().some((r) => active(r)?.id === run.parent_run))) continue;
    const inside = [room, ...rooms().filter((r) => active(r)?.parent_run === run.id)];
    const busy = new Set(inside.flatMap((r) => (r.turns ?? []).filter((t) => t.run === active(r).id && t.state === 'running').map((t) => label(t.seat))));
    const shared = room.room.tasks;
    const names = list([...busy]);
    const { behind, waits } = busy.size ? {} : inside.flatMap((r) => r.turns ?? []).find((t) => t.state === 'queued' && (t.behind || t.waits)) ?? {};
    const several = rooms().filter(active).length > inside.length;
    if (approvals().some((a) => inside.includes(a.home))) continue;      // the card says it
    const does = inside.map((r) => phase(active(r))).find(Boolean) ?? 'working';
    if (busy.size && !several && does === 'working') continue;            // its tile and its steps say it
    const words = busy.size ? `${names} ${busy.size > 1 ? 'are' : 'is'} ${does}` : behind ? `Waits until ${label(behind.seat)} is done in this folder:` : shared?.joins ? 'Joins finished work' : shared?.until ? `Waits for the limit until ${clock.format(shared.until * 1000)}` : waits ? waits.replace(/\.$/, '') : 'Waits to start';
    const works = busy.size || (!behind && shared?.joins);
    rows.push({ key: run.id, sign: [words, behind?.name, several].join('|'), make: () => h('li', {}, state(works ? 'doing' : 'next', h('span', {}, words)),
      behind ? h('a', { href: `#room=${encodeURIComponent(behind.room)}`, class: 'cut' }, behind.name) : '', works ? ticking(run.started ?? Date.now() / 1000) : '',
      several ? button('Stop', () => stop(room.room.id, run.id), { class: 'low', 'aria-label': `Stop ${names || label(room.seats[0]?.name)}` }) : '') });
  }
  keyed($('working'), rows);
}
