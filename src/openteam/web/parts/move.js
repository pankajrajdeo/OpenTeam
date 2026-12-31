// What opens and closes moves there: the list from the left, the panel from the right, and what folds grows and shrinks. The layout is
// at its end at once, and only pictures of it travel, so a long conversation is not laid out again at every frame. A second press on the
// way turns it round from where it is.
import { $ } from './element.js';

const still = matchMedia('(prefers-reduced-motion: reduce)');
const one = matchMedia('(max-width: 860px)'); // one column: a view takes the place of another
const SLIDE = { duration: 300, easing: 'cubic-bezier(.32, .72, 0, 1)', id: 'move', fill: 'backwards' };
const GROW = { duration: 220, easing: 'cubic-bezier(.23, 1, .32, 1)', id: 'move' };

// Only what follows a press moves, not what a key does and not what is drawn when the page is loaded. A phone may show its own movement for "back".
let pressed = -1e9;
addEventListener(
  'click',
  () => {
    pressed = performance.now();
  },
  true,
);
addEventListener(
  'popstate',
  (e) => {
    pressed = e.hasUAVisualTransition ? -1e9 : performance.now();
  },
  true,
);
const asked = () => performance.now() - pressed < 700;

const box = (el) => {
  const r = el.getBoundingClientRect();
  return r.width ? r : null;
};
const middle = (r) => r.left + r.width / 2;
const stop = (el) => {
  for (const a of el.getAnimations()) if (a.id === 'move') a.cancel();
};
const from = (el, x, opacity = 1) =>
  el.animate(
    [
      { transform: `translateX(${x}px)`, opacity },
      { transform: 'none', opacity: 1 },
    ],
    SLIDE,
  );

function stay(el) {
  el.classList.remove('leaving');
  el.inert = false;
  el.style.left = el.style.width = '';
}

// `change` shows or hides the list or the panel. `after` runs when what was hidden is out of sight.
export function slide(change, after = () => {}) {
  const [side, work, panel] = [$('side'), $('main'), $('panel')];
  if (!asked()) {
    for (const el of [side, panel]) {
      stop(el);
      stay(el);
    }
    change();
    after();
    return;
  }
  const parts = [...work.querySelectorAll(':scope > .top > *'), ...work.querySelectorAll(':scope > :not(.top)')];
  // The column of a part stands in its middle; what is in the head keeps to its side.
  const at = (el) => {
    const r = box(el.querySelector(':scope > .col') ?? el);
    return r && (el.parentElement === work ? middle(r) : r.left);
  };
  const before = new Map([side, work, panel].map((el) => [el, box(el)]));
  const stood = new Map(parts.map((el) => [el, at(el)]));
  for (const el of [side, panel, work, ...parts]) stop(el);
  stay(side);
  stay(panel);
  change();
  if (still.matches || one.matches) {
    for (const [el, x] of [
      [side, -32],
      [work, before.get(panel) ? -32 : 32],
      [panel, 32],
    ])
      if (!before.get(el) && box(el)) from(el, still.matches ? 0 : x, 0);
    after();
    return;
  }
  for (const el of parts) {
    const now = at(el);
    const was = stood.get(el);
    if (now != null && was != null && Math.abs(was - now) > 1) from(el, was - now);
  }
  let leaves = null;
  for (const [el, out] of [
    [side, -1],
    [panel, 1],
  ]) {
    const [was, now] = [before.get(el), box(el)];
    if (now) {
      const x = was ? was.left - now.left : out * now.width;
      if (x) from(el, x);
      continue;
    }
    if (!was) continue;
    Object.assign(el.style, { left: `${was.left}px`, width: `${was.width}px` });
    el.classList.add('leaving');
    el.inert = true;
    const going = el.animate(
      [{ transform: 'none' }, { transform: `translateX(${out < 0 ? -was.right : innerWidth - was.left}px)` }],
      { ...SLIDE, duration: 220, fill: 'both' },
    );
    going.onfinish = () => {
      going.cancel();
      stay(el);
      if (el === panel) after();
    };
    if (el === panel) leaves = el;
  }
  if (!leaves) after();
}

// Opens or closes what is folded.
const states = new WeakMap();
export const unfolded = (el) => states.get(el) ?? !el.hidden;
export function unfold(el, open) {
  if (unfolded(el) === open) return;
  const was = el.hidden ? 0 : el.offsetHeight;
  states.set(el, open);
  stop(el);
  el.hidden = false;
  const full = el.offsetHeight;
  if (!asked() || !el.isConnected || !full || full > innerHeight * 2) {
    el.hidden = !open;
    states.delete(el);
    return;
  }
  const [shut, wide] = [
    {
      height: `${was}px`,
      opacity: was / full,
      overflow: 'clip',
      ...(was ? {} : { paddingBlock: 0, marginBlock: 0, minHeight: 0 }),
    },
    { height: `${full}px`, opacity: 1, overflow: 'clip' },
  ];
  const none = { height: 0, opacity: 0, overflow: 'clip', paddingBlock: 0, marginBlock: 0, minHeight: 0 };
  const quiet = still.matches && [{ opacity: was / full }, { opacity: open ? 1 : 0 }];
  const going = el.animate(quiet || (open ? [shut, wide] : [{ ...shut, opacity: 1 }, none]), GROW);
  going.onfinish = () => {
    el.hidden = !open;
    states.delete(el);
  };
}
