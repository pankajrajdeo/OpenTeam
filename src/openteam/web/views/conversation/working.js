// Over the message box: work that waits for a place, a limit or has a phase, and each piece of work with its own "Stop" when there are several.
import { $, h } from '../../parts/element.js';
import { busy as during, button } from '../../parts/button.js';
import { label, list, ticking } from '../../parts/words.js';
import { keyed } from '../../parts/keyed.js';
import { state } from '../../parts/state.js';
import { active, approvals, phase, rooms } from './talk.js';
import { api } from '../../app/server.js';
import { hooks } from '../../app/hooks.js';
import { onOrAt, waitsFor } from '../settings/limits.js';
import { stop } from '../head.js';
import { fail } from './compose.js';

// The limit of a program is used up: until when, and who could go on now. It goes on by itself, so nothing here has to be clicked.
function pausedRow(room, turn) {
  const { harness, until, known, instead } = turn.paused;
  const other = instead && label(instead.name);
  const go = async (e) =>
    during(e.currentTarget, async () => {
      fail('');
      try {
        await api(`/api/rooms/${encodeURIComponent(room.room.id)}/instead`, { run: turn.run, seat: turn.seat });
      } catch (error) {
        fail(error.message);
      }
      hooks.refresh();
    });
  return {
    key: `p${turn.id}`,
    sign: [until, known, other].join('|'),
    make: () =>
      h(
        'li',
        { class: 'paused' },
        h(
          'p',
          {},
          state(
            'next',
            known
              ? `${label(harness)}’s limit is used up. It goes on ${onOrAt(until)}.`
              : `${label(harness)}’s limit is used up, and it does not say until when. It is tried again ${onOrAt(until)}.`,
          ),
        ),
        h(
          'div',
          { class: 'acts' },
          other
            ? button(`Go on with ${other} instead`, go, { class: 'low', 'aria-describedby': `other-${turn.id}` })
            : '',
          button('Do not go on', () => stop(room.room.id, turn.run, turn.seat), { class: 'low' }),
        ),
        other
          ? h(
              'p',
              { class: 'quiet small', id: `other-${turn.id}` },
              `${other} gets this conversation and the files as they are. It does not know what ${label(harness)} read or thought.`,
            )
          : '',
      ),
  };
}

export function drawWorking() {
  const rows = [];
  for (const room of rooms()) {
    const run = active(room);
    if (
      !run ||
      run.state === 'needs_input' ||
      (run.parent_run && rooms().some((r) => active(r)?.id === run.parent_run))
    )
      continue;
    const inside = [room, ...rooms().filter((r) => active(r)?.parent_run === run.id)];
    const busy = new Set(
      inside.flatMap((r) =>
        (r.turns ?? []).filter((t) => t.run === active(r).id && t.state === 'running').map((t) => label(t.seat)),
      ),
    );
    const shared = room.room.tasks;
    const names = list([...busy]);
    const { behind, waits } = busy.size
      ? {}
      : (inside.flatMap((r) => r.turns ?? []).find((t) => t.state === 'queued' && (t.behind || t.waits)) ?? {});
    const several = rooms().filter(active).length > inside.length;
    if (approvals().some((a) => inside.includes(a.home))) continue; // the card says it
    const pauses = inside.flatMap((r) =>
      (r.turns ?? []).filter((t) => t.paused && t.run === active(r).id).map((t) => pausedRow(r, t)),
    );
    rows.push(...pauses);
    if (pauses.length && !busy.size) continue;
    const does = inside.map((r) => phase(active(r))).find(Boolean) ?? 'working';
    // One alone is said by its tile and its steps. For more, one quiet line says how long all of it takes.
    const turns = inside.flatMap((r) => (r.turns ?? []).filter((t) => t.run === active(r).id));
    if (busy.size && !several && does === 'working') {
      if (turns.length < 2) continue; // it would only repeat the time of the steps
      rows.push({
        key: run.id,
        sign: 'all',
        make: () => h('li', { class: 'so-far' }, ticking(run.started ?? Date.now() / 1000), h('span', {}, 'in all')),
      });
      continue;
    }
    const words = busy.size
      ? `${names} ${busy.size > 1 ? 'are' : 'is'} ${does}`
      : behind
        ? `Waits until ${label(behind.seat)} is done in this folder:`
        : shared?.joins
          ? 'Joins finished work'
          : shared?.until
            ? waitsFor({ until: shared.until, known: true })
            : waits
              ? waits.replace(/\.$/, '')
              : 'Waits to start';
    const works = busy.size || (!behind && shared?.joins);
    rows.push({
      key: run.id,
      sign: [words, behind?.name, several].join('|'),
      make: () =>
        h(
          'li',
          {},
          state(works ? 'doing' : 'next', h('span', {}, words)),
          behind ? h('a', { href: `#room=${encodeURIComponent(behind.room)}`, class: 'cut' }, behind.name) : '',
          works ? ticking(run.started ?? Date.now() / 1000) : '',
          several
            ? button('Stop', () => stop(room.room.id, run.id), {
                class: 'low',
                'aria-label': `Stop ${names || label(room.seats[0]?.name)}`,
              })
            : '',
        ),
    });
  }
  const held = $('working').contains(document.activeElement);
  keyed($('working'), rows);
  if (held && !$('working').contains(document.activeElement)) $('title').focus({ preventScroll: true }); // the row with the button is gone
}
