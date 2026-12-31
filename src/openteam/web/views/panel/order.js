// Reading a large change in order: a member sorts its parts into steps, and nothing it leaves out is hidden.
import { h } from '../../parts/element.js';
import { button, plainButton } from '../../parts/button.js';
import { path } from '../../parts/path.js';
import { count, list } from '../../parts/words.js';
import { linesOf, markSeen, seenBox, tagOf } from './file-change.js';

export const large = (files) =>
  files.length >= 6 || files.reduce((n, f) => n + (f.added ?? 0) + (f.removed ?? 0), 0) >= 200;
// The same cut as in orders.py: one part for each hunk.
const hunks = (patch) => {
  const found = String(patch)
    .split(/^(?=@@)/m)
    .filter((x) => x.startsWith('@@'));
  return found.length ? found : [''];
};

// The member's steps, and after them all that they left out.
function stepsOf(found) {
  const left = new Map(
    found.files.flatMap((f) =>
      f.parts.map((p, i) => [`${f.name} ${p.hash}`, { file: f, part: p, text: hunks(f.patch)[i] ?? '' }]),
    ),
  );
  const steps = found.order.steps.map((step) => ({ ...step, gone: [], parts: [] }));
  found.order.steps.forEach((step, n) =>
    step.parts.forEach(([name, hash]) => {
      const key = `${name} ${hash}`;
      if (left.has(key)) {
        steps[n].parts.push(left.get(key));
        left.delete(key);
      } else steps[n].gone.push(name);
    }),
  );
  const rest = [...left.values()];
  if (rest.length)
    steps.push({
      title: `The rest (${count(new Set(rest.map((x) => x.file.name)).size, 'file')})`,
      text: 'What the order left out, such as imports, lock files and repeats.',
      parts: rest,
      gone: [],
    });
  return steps;
}

export function stepView(found, state, view, redraw) {
  const steps = stepsOf(found);
  state.step = Math.max(
    0,
    Math.min(
      steps.length - 1,
      state.step ??
        Math.max(
          0,
          steps.findIndex((s) => !s.parts.every((x) => x.part.seen)),
        ),
    ),
  );
  const step = steps[state.step];
  // Parts of one file that follow each other are drawn as one.
  const groups = [];
  for (const x of step.parts)
    (groups.at(-1)?.[0].file === x.file ? groups.at(-1) : groups[groups.push([]) - 1]).push(x);
  const drawn = groups.map((group) => {
    const { file } = group[0];
    const lines = linesOf(file, file.patch ? group.map((x) => x.text).join('') : '', view, true);
    return {
      ...lines,
      el: h(
        'section',
        { class: 'file', 'aria-label': file.name },
        h('div', { class: 'file-head' }, h('div', { class: 'name' }, path(file.name), tagOf(file))),
        h('div', { class: 'file-body' }, lines.el),
      ),
    };
  });
  const go = (by, words, make) =>
    make(
      words,
      () => {
        state.step += by;
        redraw('.step-title');
      },
      { 'data-go': by, disabled: !steps[state.step + by] },
    );
  const seen = step.parts.length
    ? seenBox(
        `step ${state.step + 1}`,
        step.parts.every((x) => x.part.seen),
        async (on, box) => {
          const files = new Map();
          for (const x of step.parts) files.set(x.file, [...(files.get(x.file) ?? []), x.part]);
          try {
            for (const [file, parts] of files) await markSeen(view, file, parts, on);
          } catch {
            box.checked = !on;
          }
        },
      )
    : '';
  const el = h(
    'div',
    { class: 'step-view' },
    h(
      'div',
      { class: 'step-head' },
      h('p', { class: 'quiet small', role: 'status' }, `Step ${state.step + 1} of ${steps.length}`),
      seen,
    ),
    h('h3', { class: 'step-title', tabindex: '-1', dir: 'auto' }, step.title),
    step.text ? h('p', { class: 'words', dir: 'auto' }, step.text) : '',
    step.gone.length
      ? h('p', { class: 'quiet small' }, `Changed since the order was made: ${list([...new Set(step.gone)])}.`)
      : '',
    drawn.map((d) => d.el),
    h('div', { class: 'acts step-go' }, go(-1, 'Step before', plainButton), go(1, 'Next step', button)),
  );
  return { el, items: drawn };
}
