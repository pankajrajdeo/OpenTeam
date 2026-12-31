// A button at a selection: select words inside a registered element and it stands beside them (below them under a finger).
// Inside such an element Shift and the arrows select too, without the browser's caret mode.
//   selected(element, ask, label?)   ask({ text, lines?, start }) is called on a press; lines: { from, to } in numbered lines
// It never comes while a field has the focus. Tab goes to it from the selection, Escape takes it away.
import { $, h } from './element.js';

const holders = new WeakMap();
const FIELDS =
  'input:not([type=radio], [type=checkbox]), textarea, select, [contenteditable]:not([contenteditable="false"])';
const touch = () => matchMedia('(pointer: coarse)').matches;

let button = null;
let now = null; // what the button stands at
let shut = ''; // the selection that Escape put away
let down = false;
let timer = 0;
let from = null; // what had the focus before the button

export function selected(element, ask, label = 'Ask for a change') {
  holders.set(element, { ask, label });
  if (!button) build();
}

const elementOf = (node) => (node.nodeType === 1 ? node : node.parentElement);
function holderOf(node) {
  let el = elementOf(node);
  while (el && !holders.has(el)) el = el.parentElement;
  return el;
}

// A view of numbered lines: rows ".ln" with the number in ".no[data-n]".
function lineRange(start, end, range) {
  const a = elementOf(start)?.closest('.ln');
  const b = elementOf(end)?.closest('.ln') ?? a;
  if (!a) return undefined;
  const n = (row) => Number(row.querySelector('.no')?.dataset.n);
  let to = n(b);
  if (b !== a) {
    const head = document.createRange();
    head.setStart(b, 0);
    head.setEnd(range.endContainer, range.endOffset);
    if (!head.toString().trim()) to -= 1; // only the start of the next line came along
  }
  return { from: n(a), to };
}

const ARROWS = {
  ArrowLeft: ['backward', 'character'],
  ArrowRight: ['forward', 'character'],
  ArrowUp: ['backward', 'line'],
  ArrowDown: ['forward', 'line'],
};

// The first text that is in view: where selecting by keyboard begins.
function firstText(holder) {
  const top = holder.getBoundingClientRect().top;
  const walker = document.createTreeWalker(holder, NodeFilter.SHOW_TEXT);
  const probe = document.createRange();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (!node.data.trim()) continue;
    probe.selectNodeContents(node);
    if (probe.getBoundingClientRect().top >= top) return node;
  }
  return null;
}

function extend(e) {
  const focus = document.activeElement;
  if (focus?.matches?.(`${FIELDS}, button, a[href], summary`)) return;
  const selection = getSelection();
  const holder = holderOf(focus && focus !== document.body ? focus : (selection.anchorNode ?? document.body));
  if (!holder || !selection.modify) return;
  if (!selection.anchorNode || !holder.contains(selection.anchorNode)) {
    const node = firstText(holder);
    if (!node) return;
    selection.collapse(node, 0);
  }
  e.preventDefault();
  selection.modify('extend', ...ARROWS[e.key]);
}

function found() {
  if (document.activeElement?.matches?.(FIELDS)) return null;
  const selection = getSelection();
  if (!selection.rangeCount || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  const holder = holderOf(range.startContainer);
  if (!holder) return null;
  if (!holder.contains(range.endContainer) && range.endOffset) return null;
  const text = selection.toString().trim();
  if (!text) return null;
  const end = holder.contains(range.endContainer) ? range.endContainer : range.startContainer;
  return {
    holder,
    range,
    sign: `${range.startOffset} ${range.endOffset} ${text}`,
    text,
    lines: lineRange(range.startContainer, end, range),
    start: elementOf(range.startContainer),
    end: elementOf(end),
  };
}

function hide() {
  now = null;
  if (document.activeElement === button) from?.focus?.({ preventScroll: true });
  button.hidden = true;
}

function place() {
  const rects = [...now.range.getClientRects()].filter((r) => r.width || r.height);
  const box = now.holder.getBoundingClientRect();
  const below = rects.at(-1);
  const above = rects[0];
  if (!below || below.bottom < box.top || above.top > box.bottom) {
    button.hidden = true;
    return;
  }
  button.hidden = false;
  const { offsetWidth: w, offsetHeight: tall } = button;
  const under = touch() || above.top - tall - 8 < Math.max(box.top, 8);
  const at = under ? below : above;
  const top = under ? Math.min(at.bottom + (touch() ? 14 : 6), innerHeight - tall - 8) : at.top - tall - 6;
  const left = Math.max(8, Math.min(under ? at.right - w / 2 : at.left, innerWidth - w - 8));
  button.style.top = `${Math.max(8, top)}px`;
  button.style.left = `${left}px`;
}

function draw(byKey) {
  const next = found();
  if (!next || next.sign === shut) {
    if (now && document.activeElement !== button) hide();
    return;
  }
  shut = '';
  const fresh = !now || now.sign !== next.sign;
  now = next;
  const { label } = holders.get(now.holder);
  button.textContent = label;
  place();
  if (byKey && fresh && !button.hidden) $('announce').textContent = `Press Tab for ${label}.`;
}

let keyed = false;
const soon = () => {
  clearTimeout(timer);
  if (!down) timer = setTimeout(() => draw(keyed), 200);
};

function press() {
  const held = now;
  if (!held) return;
  const { ask } = holders.get(held.holder);
  from = null;
  hide();
  getSelection().removeAllRanges();
  ask({ text: held.text, lines: held.lines, start: held.start, end: held.end });
}

function build() {
  button = h('button', { type: 'button', class: 'b low ask-change', hidden: true, onclick: press });
  // The press must not take the selection away before it is used.
  for (const type of ['pointerdown', 'mousedown']) button.addEventListener(type, (e) => e.preventDefault());
  document.body.append(button);
  document.addEventListener('selectionchange', () => {
    if (now && document.activeElement !== button && !found()) hide();
    soon();
  });
  document.addEventListener(
    'pointerdown',
    (e) => {
      if (e.target === button) return;
      down = true;
      keyed = false;
    },
    true,
  );
  for (const type of ['pointerup', 'pointercancel'])
    document.addEventListener(
      type,
      () => {
        down = false;
        soon();
      },
      true,
    );
  document.addEventListener(
    'keydown',
    (e) => {
      keyed = true;
      if (e.shiftKey && !e.metaKey && !e.ctrlKey && !e.altKey && e.key in ARROWS) extend(e);
      if (!now || button.hidden) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        shut = now.sign;
        hide();
      } else if (e.key === 'Tab' && document.activeElement === button) {
        from?.focus?.({ preventScroll: true }); // and the browser goes on from there
        hide();
      } else if (e.key === 'Tab' && !e.shiftKey) {
        e.preventDefault();
        from = document.activeElement;
        button.focus();
      }
    },
    true,
  );
  const follow = () => now && place();
  addEventListener('scroll', follow, true);
  addEventListener('resize', follow);
}
