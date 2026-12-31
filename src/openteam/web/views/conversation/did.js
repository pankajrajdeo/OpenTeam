// At the end of a piece of work: what it took, what changed, where the result is and what was checked. The server tells it from its
// record (engine/outcome.py), never from what a member says. Three short lines at most.
import { h, icon } from '../../parts/element.js';
import { linkButton } from '../../parts/button.js';
import { count, label, list } from '../../parts/words.js';
import { state } from '../../parts/state.js';
import { rooms } from './talk.js';
import { GROUP_ICONS, groupOf, shownName } from '../panel/file-names.js';
import { openFile } from '../panel/viewer.js';

const SOME = 3; // checks that are named
const times = (n) => (n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`);
const STOOD = {
  passed: 'passed',
  failed: 'failed',
  timeout: 'took too long',
  unknown: 'ran, but its result is not known',
};

// "About 6% of Claude’s five hours", when the server could tell it from two readings of the program.
export function took(run) {
  const ids = new Set([run.id]);
  const all = rooms().flatMap((r) => r.runs);
  for (const id of ids) for (const x of all) if (x.parent_run === id) ids.add(x.id);
  const shares = rooms()
    .flatMap((r) => r.turns)
    .filter((t) => ids.has(t.run) && t.usage?.share)
    .map((t) => t.usage.share);
  return shares.length ? `About ${list(shares.map((s) => `${s.percent}% of ${label(s.harness)}’s five hours`))}.` : '';
}

const files = ({ made, files: n, more, asked }) => {
  const parts = [
    n.made ? `made ${n.made < 3 ? list(made.map((f) => f.name)) : count(n.made, 'file')}` : '',
    n.changed ? `changed ${count(n.changed, 'file')}` : '',
    n.deleted ? `deleted ${count(n.deleted, 'file')}` : '',
  ].filter(Boolean);
  if (!parts.length) return more ? 'Files may have changed.' : '';
  const words = `${list(parts)}${more ? ', and perhaps others' : ''}`;
  return `${words[0].toUpperCase()}${words.slice(1)}, ${asked ? `asked you ${times(asked)}` : 'without asking you'}.`;
};

// The file that is most likely the result: a page first, then a document, a table, a picture. One that stands as a card under the answer needs no second button.
function result(run, made) {
  const cards = new Set(
    run.home.messages
      .filter((m) => m.run === run.id)
      .flatMap((m) => m.files ?? [])
      .map(shownName),
  );
  const found = made.filter((f) => f.path && groupOf(f.name));
  if (found.some((f) => cards.has(f.name))) return null;
  const best =
    Object.keys(GROUP_ICONS)
      .map((g) => found.filter((f) => groupOf(f.name) === g))
      .find((g) => g.length) ?? [];
  return best.find((f) => f.name === 'index.html') ?? best[0];
}

function checked(checks) {
  const one = (c) => `${c.name} ${STOOD[c.state]}${c.early ? ' before the last change' : ''}`;
  const words = checks.slice(0, SOME).map(one);
  const rest = checks.slice(SOME);
  if (rest.length) words.push(`${rest.length} more ${rest.every((c) => c.state === 'passed') ? 'passed' : 'ran'}`);
  return `Checked: ${list(words)}.`;
}

// The lines below "Done after …". `change` is the button that shows the changes.
export function didLines(run, change) {
  const { did } = run;
  if (!did) return [];
  const words = files(did);
  const open = result(run, did.made);
  const line = did.checks?.length
    ? checked(did.checks)
    : did.checks && words && run.state === 'done'
      ? 'Nothing was checked.'
      : '';
  return [
    words
      ? h(
          'p',
          {},
          h('span', { dir: 'auto' }, words),
          open
            ? linkButton(
                [icon('eye', 's'), did.made.length > 1 ? `Open ${open.name}` : 'Open'],
                () => openFile({ room: run.home.room.id, path: open.path }),
                { 'aria-label': `Open ${open.name}` },
              )
            : '',
          change,
        )
      : '',
    line
      ? h(
          'p',
          {},
          did.checks.some((c) => c.state === 'failed' && !c.early) ? state('failed', line) : h('span', {}, line),
        )
      : '',
  ].filter(Boolean);
}
