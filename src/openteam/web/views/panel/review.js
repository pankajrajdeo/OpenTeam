// "Have it checked": a second agent looks at the change, and the person decides. One place over the files says who would do it, how it goes,
// what came of it and what was really run. The server knows all of it (crew/review.py); nothing here is an agent's word about itself.
import { h, icon } from '../../parts/element.js';
import { busy, button, linkButton } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { state } from '../../parts/state.js';
import { count, label, list, ticking } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { active, homeOf } from '../conversation/talk.js';
import { isOpen, quoted, tally, where } from './findings.js';
import { changer, tell } from './remarks.js';
import { announce } from '../notices.js';

const HOW = {
  passed: 'passed',
  failed: 'failed',
  timeout: 'took too long',
  unknown: 'ended, how is not known',
};
const ran = (all) =>
  all.length
    ? `Ran: ${all.map((c) => `${c.name}, ${HOW[c.state]}${c.early ? ' (before the last change)' : ''}`).join('; ')}.`
    : 'No test or check was run on it.';

// The person sees who checks and what it uses before the press.
function before(next) {
  const cost = next.paid
    ? `${label(next.of)}’s login is paid by use: it costs about as much as reading the changes.`
    : `It uses about as much of ${label(next.of)}’s plan as reading the changes.`;
  if (!next.same) return `${label(next.name)}, on ${next.on}, checks it. ${cost}`;
  return `${label(next.of)} checks it in a fresh session that knows nothing of the work. ${next.why ?? ''} ${cost}`;
}

// How often something was found here before. Nothing to say after the first.
const soFar = ({ all, found }) =>
  all > 1
    ? `Checks in this project so far: ${all}. ${found ? `${found} found something.` : 'None found anything.'}`
    : '';

const runs = (review) =>
  review.last?.state === 'running' && active(homeOf(review.last.room) ?? { runs: [{ state: 'running' }] });

function words(review, found) {
  const { last, next, no, since } = review;
  const by = last?.seat ? label(last.seat) : 'Nobody';
  if (runs(review))
    return [state('doing', `${by} is checking`), last.at ? h('span', { class: 'quiet small' }, ticking(last.at)) : ''];
  if (last?.state === 'failed')
    return last.seat
      ? [state('failed', `${by} could not check:`), `${last.why}.`]
      : [state('failed', 'Not checked:'), `${last.why}.`];
  if (last?.state === 'stopped' && since) return ['You stopped the check.', next && !no ? before(next) : ''];
  if (last?.state !== 'done' || (since && !review.again && last.auto === false && !found.length))
    return [no ?? before(next)];
  const said = found.length
    ? `${found.every(isOpen) ? count(found.length, 'finding') : tally(found)}.`
    : last.found
      ? 'It found something: read its answer in the conversation.'
      : 'Nothing found.';
  return [
    h('span', {}, h('b', {}, `Checked by ${by}.`), ` ${said}`),
    since ? (no ?? `The files were changed since. ${next ? before(next) : ''}`) : '',
  ];
}

const seen = new Map(); // conversation: what went wrong with the last press
const was = new Map(); // conversation: whether its check ran when last drawn, so that its end is said once

// `view` is that of the panel: its findings, `fail` and `show(finding)`; `again` reads the changes once more.
export function reviewPart(roomId, review, view, again) {
  const found = view.findings;
  if (!review)
    return found.some((f) => !isOpen(f))
      ? [{ key: 'tally', sign: tally(found), make: () => h('p', { class: 'quiet small' }, `${tally(found)}.`) }]
      : [];
  const { last, next, other, no, since } = review;
  const works = runs(review);
  const open = found.filter(isOpen);
  const start = (press, who) =>
    busy(press, async () => {
      seen.delete(roomId);
      try {
        await api(`/api/rooms/${encodeURIComponent(roomId)}/check`, who ? { who } : {});
      } catch (problem) {
        seen.set(roomId, problem.message);
      }
      hooks.refresh();
      await again();
    });
  const stop = (press) =>
    busy(press, async () => {
      try {
        await api(`/api/rooms/${encodeURIComponent(last.room)}/cancel`, {
          run: last.run,
          request_id: crypto.randomUUID(),
        });
      } catch (problem) {
        view.fail(problem.message);
      }
      hooks.refresh();
      await again();
    });
  const repair = (press) =>
    busy(press, async () => {
      const text = open
        .map((f) => `${label(f.seat)}${f.path ? ` at \`${where(f)}\`` : ''}:\n\n${quoted(f)}`)
        .join('\n\n');
      try {
        await tell(
          `Repair what was found in the check. Look at each point first; these are its words.\n\n${text}`,
          changer(),
          {
            repairs: open.map((f) => f.id),
          },
        );
      } catch (problem) {
        view.fail(problem.message);
      }
    });
  const may = next && !no && since && !works;
  const failed = last?.state === 'failed';
  const acts = [
    works ? button('Stop', (e) => stop(e.currentTarget)) : '',
    may && !next.full && !(failed && next.name !== last.seat)
      ? button(failed ? 'Try again' : review.again ? 'Have the repair checked' : 'Have it checked', (e) =>
          start(e.currentTarget),
        )
      : '',
    may && failed && !next.full && next.name !== last.seat
      ? button(`Ask ${label(next.name)} instead`, (e) => start(e.currentTarget, next.name))
      : '',
    may && failed && next.name === last.seat && other
      ? button(`Ask ${label(other.name)} instead`, (e) => start(e.currentTarget, other.name))
      : '',
    !works && open.length > 1 && !since
      ? button(`Ask ${label(changer())} to repair all ${open.length}`, (e) => repair(e.currentTarget))
      : '',
  ].filter(Boolean);
  const full = may && next.full ? `${label(next.name)} would check it. ${next.full}` : '';
  const who = works || last?.state === 'done' ? last.seat : next?.of;
  const lines = [
    seen.get(roomId) ? h('p', { class: 'error', role: 'alert' }, seen.get(roomId)) : '',
    works ? h('p', { class: 'quiet small' }, `${label(last.seat)} reads the files and cannot change them.`) : '',
    full ? h('p', { class: 'quiet small' }, full) : '',
    h('p', { class: 'quiet small' }, ran(review.ran)),
    soFar(review.tally) ? h('p', { class: 'quiet small num' }, soFar(review.tally)) : '',
  ];
  const going = works || last?.state === 'running';
  if (was.get(roomId) && !going && last) announce(h('p', {}, words(review, found)).textContent);
  was.set(roomId, !!going);
  const make = () =>
    h(
      'section',
      { class: 'review', 'aria-label': 'Check by a second agent' },
      who ? face(who, 'tiny') : icon('two', 's'),
      h(
        'div',
        {},
        h('p', { class: 'came' }, words(review, found)),
        lines,
        open.length
          ? h(
              'ul',
              { class: 'found' },
              open.map((f) =>
                h(
                  'li',
                  {},
                  linkButton(f.title, () => view.show(f), { dir: 'auto' }),
                  f.path ? h('span', { class: 'quiet small mono' }, ` ${where(f)}`) : '',
                ),
              ),
            )
          : '',
      ),
      acts.length ? h('div', { class: 'acts' }, acts) : '',
    );
  return [
    {
      key: 'review',
      sign: JSON.stringify([review, works?.id, found.map((f) => f.state), seen.get(roomId), changer()]),
      make,
    },
  ];
}

// What a person should know of it before the result comes into the project.
export function unsettled(review, found) {
  const must = found.filter((f) => isOpen(f) && f.weight !== 'should');
  return {
    must: must.length,
    words:
      review?.last?.state === 'failed'
        ? `Not checked by a second agent, because ${review.last.why}.`
        : review?.last?.state === 'done' && review.since
          ? 'The files were changed after the check.'
          : '',
    who: list([...new Set(must.map((f) => label(f.seat)))]),
  };
}
