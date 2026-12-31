// A list of choices at a button: { title, about, value, icon, face, keys, checked, off, bad, act }, { heading }, { text } or { line: true }. The arrow
// keys move in it. { more: () => items } opens a second list beside it, or in its place where the window is narrow. `stay` keeps the menu open after a choice.
import { h, icon } from './element.js';

function entry(i, box) {
  if (i.heading) return h('h3', { role: 'none' }, i.heading);
  if (i.text) return h('p', { class: 'says' }, i.text);
  if (i.line) return h('hr');
  const one = i.checked === undefined;
  const act = () => {
    if (i.more) { box.further(i, el, true); return; }
    if (!i.stay) box.shut();
    i.act?.();
    if (i.stay) box.again();
  };
  const el = h('button', { type: 'button', role: one ? 'menuitem' : 'menuitemradio', 'aria-checked': one ? null : String(!!i.checked), 'aria-haspopup': i.more ? 'menu' : null,
    'aria-expanded': i.more ? 'false' : null, class: i.bad ? 'bad' : null, disabled: !!i.off, onclick: act },
  i.icon ? icon(i.icon) : i.face ?? '', h('span', {}, i.title, i.about ? h('small', {}, i.about) : ''), i.value ? h('span', { class: 'value' }, i.value) : '',
  i.keys ? h('kbd', {}, i.keys) : '', i.checked ? icon('done', 's') : '', i.more ? icon('right', 's') : '');
  el.item = i;
  return el;
}

// Puts a floating box above or below what it belongs to, where there is room, and inside the window.
export function beside(box, at) {
  box.style.left = box.style.top = '0';        // where it stood before must not limit how wide it can be
  const { offsetWidth: w, offsetHeight: tall } = box;
  const above = at.top > tall + 12 || at.top > innerHeight - at.bottom;
  const right = at.left + w > innerWidth - 8 || (at.left > innerWidth / 2 && at.right - w >= 8);
  box.style.left = `${Math.max(8, Math.min(right ? at.right - w : at.left, innerWidth - w - 8))}px`;
  box.style.top = `${above ? Math.max(8, at.top - tall - 6) : Math.min(at.bottom + 6, Math.max(8, innerHeight - tall - 8))}px`;
  box.style.setProperty('--from', `${above ? 'bottom' : 'top'} ${right ? 'right' : 'left'}`);
}

const NARROW = 620;
const buttons = (box) => [...box.querySelectorAll(':scope > button:enabled')];
const chosen = (box) => (box.querySelector(':scope > [aria-checked="true"]') ?? buttons(box)[0])?.focus();

// What every list does, the first and the one beside it.
function make(name, close) {
  const box = h('div', { class: 'menu at-button', popover: 'auto', role: 'menu', 'aria-label': name });
  box.shut = close;
  box.fill = (all) => box.replaceChildren(...all.filter(Boolean).map((i) => entry(i, box)));
  box.addEventListener('keydown', (e) => {
    const all = buttons(box);
    const at = all.indexOf(document.activeElement);
    if (at < 0 && e.target !== box) return;
    const next = { ArrowDown: all[(at + 1) % all.length], ArrowUp: all.at((at < 1 ? all.length : at) - 1), Home: all[0], End: all.at(-1) }[e.key];
    if (next) { e.preventDefault(); e.stopPropagation(); next.focus(); }
    if (e.key === 'ArrowRight' && all[at]?.item.more) { e.preventDefault(); e.stopPropagation(); all[at].click(); }
    if (e.key === 'Tab') close();
  });
  return box;
}

// The second list. Pointing at its row opens it, a press too; pointing at another row closes it a moment later, so that one can cross over.
function sides(box, name, items) {
  let [side, from, page, timer] = [null, null, null, 0];
  const live = typeof items === 'function';
  const row = (title) => buttons(box).find((b) => b.item.title === title);
  const drop = (back) => { clearTimeout(timer); const el = from; side?.hidePopover(); if (back) (el?.isConnected ? el : row(el?.item.title))?.focus(); };
  const pages = () => {
    const i = page && items().filter(Boolean).find((x) => x.title === page);
    if (!i) { page = null; box.fill(items()); return; }
    box.fill([{ title: i.title, icon: 'back', stay: true, act: () => { page = null; } }, { line: true }, ...i.more()]);
  };
  box.further = (i, el, enter) => {
    clearTimeout(timer);
    if (innerWidth < NARROW) { page = i.title; pages(); box.place(); chosen(box); return; }
    if (side && from === el) { if (enter) chosen(side); return; }
    drop();
    from = el;
    const mine = side = make(i.title, box.shut);
    mine.classList.add('beside');
    mine.again = () => { box.again(); };
    mine.further = () => {};
    mine.fill(i.more());
    mine.addEventListener('keydown', (e) => { if (e.key === 'ArrowLeft' || e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); drop(true); } });
    mine.addEventListener('toggle', (e) => { if (e.newState !== 'closed') return; el.setAttribute('aria-expanded', 'false'); mine.remove(); if (side === mine) [side, from] = [null, null]; });
    mine.addEventListener('pointerenter', () => clearTimeout(timer));
    box.append(mine);
    el.setAttribute('aria-expanded', 'true');
    mine.showPopover();
    const [a, b] = [el.getBoundingClientRect(), box.getBoundingClientRect()];
    const right = b.right + mine.offsetWidth + 4 <= innerWidth - 8;
    mine.style.left = `${right ? b.right + 4 : Math.max(8, b.left - mine.offsetWidth - 4)}px`;
    mine.style.top = `${Math.max(8, Math.min(a.top - 4, innerHeight - mine.offsetHeight - 8, Math.max(b.top, b.bottom - mine.offsetHeight)))}px`;
    if (enter) chosen(mine);
  };
  // Drawn anew after a choice that stays: the same row has the focus, and the second list closes.
  box.again = () => {
    if (!live || !box.isConnected) return;
    const at = box.contains(document.activeElement) ? document.activeElement.item?.title : null;
    const back = from?.item.title;
    drop();
    pages();
    box.place();
    if (at !== null) (row(back) ?? row(at) ?? buttons(box)[0])?.focus();
  };
  box.addEventListener('pointerover', (e) => {
    const el = e.target.closest('button');
    if (e.pointerType !== 'mouse' || innerWidth < NARROW || !el || el.parentElement !== box || el === from) return;
    clearTimeout(timer);
    timer = setTimeout(() => { if (el.item.more && el.isConnected) box.further(el.item, el); else drop(); }, side ? 220 : 90);
  });
}

// `spot` is where the pointer is, when a right click opens it: { x, y }.
// `items` may be a promise: the menu opens at once and says that it loads, so it never appears later under somebody's hands. As a function it is asked
// again after each choice that stays; the menu it gives back can be drawn anew with `again()`.
export async function pick(anchor, name, items, spot) {
  const open = document.querySelector('.menu.at-button:popover-open');
  open?.hidePopover();
  if (open?.anchor === anchor && !spot) return;
  const box = make(name, () => box.hidePopover());
  box.anchor = anchor;
  box.place = () => beside(box, spot ? { left: spot.x, right: spot.x, top: spot.y, bottom: spot.y } : anchor.getBoundingClientRect());
  sides(box, name, items);
  box.addEventListener('toggle', (e) => {
    if (e.newState !== 'closed' || e.target !== box) return;
    const mine = !document.activeElement || document.activeElement === document.body || box.contains(document.activeElement);
    box.remove();
    if (document.querySelector('.menu.at-button:popover-open')?.anchor === anchor) return;      // one of its items opened the next menu here
    anchor.setAttribute('aria-expanded', 'false');
    if (mine) anchor.focus();
  });
  (anchor.closest('dialog, main, aside, [role=navigation]') ?? document.body).append(box);        // in the same part of the page as its button
  anchor.setAttribute('aria-expanded', 'true');
  anchor.menu = box;
  const now = typeof items === 'function' ? items() : items;
  if (Array.isArray(now)) box.fill(now); else box.replaceChildren(h('p', { role: 'status' }, 'Loading…'));
  box.showPopover();
  box.place();
  if (Array.isArray(now)) { chosen(box); return; }
  const found = await now;
  if (!box.isConnected) return;
  box.fill(found);
  box.place();
  if (document.activeElement === anchor || document.activeElement === document.body) chosen(box);
}
