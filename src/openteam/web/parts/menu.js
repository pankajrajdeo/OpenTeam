// A list of choices at a button: { title, about, icon, face, keys, checked, off, bad, act }, { heading } or { line: true }. The arrow keys move in it.
import { h, icon } from './element.js';

function entry(i, shut) {
  if (i.heading) return h('h3', { role: 'none' }, i.heading);
  if (i.line) return h('hr');
  const one = i.checked === undefined;
  return h('button', { type: 'button', role: one ? 'menuitem' : 'menuitemradio', 'aria-checked': one ? null : String(!!i.checked), class: i.bad ? 'bad' : null,
    disabled: !!i.off, onclick: () => { shut(); i.act?.(); } },
  i.icon ? icon(i.icon) : i.face ?? '', h('span', {}, i.title, i.about ? h('small', {}, i.about) : ''), i.keys ? h('kbd', {}, i.keys) : '', i.checked ? icon('done', 's') : '');
}

// Puts a floating box above or below what it belongs to, where there is room, and inside the window.
export function beside(box, at) {
  const { offsetWidth: w, offsetHeight: tall } = box;
  const above = at.top > tall + 12 || at.top > innerHeight - at.bottom;
  const right = at.left + w > innerWidth - 8;
  box.style.left = `${Math.max(8, Math.min(right ? at.right - w : at.left, innerWidth - w - 8))}px`;
  box.style.top = `${above ? Math.max(8, at.top - tall - 6) : Math.min(at.bottom + 6, Math.max(8, innerHeight - tall - 8))}px`;
  box.style.setProperty('--from', `${above ? 'bottom' : 'top'} ${right ? 'right' : 'left'}`);
}

// `spot` is where the pointer is, when a right click opens it: { x, y }.
// `items` may be a promise: the menu opens at once and says that it loads, so it never appears later under somebody's hands.
export async function pick(anchor, name, items, spot) {
  const open = document.querySelector('.menu.at-button:popover-open');
  open?.hidePopover();
  if (open?.anchor === anchor && !spot) return;
  const box = h('div', { class: 'menu at-button', popover: 'auto', role: 'menu', 'aria-label': name });
  box.anchor = anchor;
  const shut = () => box.hidePopover();
  const fill = (all) => box.replaceChildren(...all.filter(Boolean).map((i) => entry(i, shut)));
  const place = () => beside(box, spot ? { left: spot.x, right: spot.x, top: spot.y, bottom: spot.y } : anchor.getBoundingClientRect());
  const first = () => (box.querySelector('[aria-checked="true"]') ?? box.querySelector('button:enabled'))?.focus();
  box.addEventListener('toggle', (e) => {
    if (e.newState !== 'closed') return;
    const mine = !document.activeElement || document.activeElement === document.body || box.contains(document.activeElement);
    box.remove();
    if (document.querySelector('.menu.at-button:popover-open')?.anchor === anchor) return;      // one of its items opened the next menu here
    anchor.setAttribute('aria-expanded', 'false');
    if (mine) anchor.focus();
  });
  box.addEventListener('keydown', (e) => {
    const all = [...box.querySelectorAll('button:enabled')];
    const at = all.indexOf(document.activeElement);
    const next = { ArrowDown: all[(at + 1) % all.length], ArrowUp: all.at((at < 1 ? all.length : at) - 1), Home: all[0], End: all.at(-1) }[e.key];
    if (next) { e.preventDefault(); next.focus(); }
    if (e.key === 'Tab') shut();
  });
  (anchor.closest('dialog, main, aside, [role=navigation]') ?? document.body).append(box);        // in the same part of the page as its button
  anchor.setAttribute('aria-expanded', 'true');
  if (Array.isArray(items)) fill(items); else box.replaceChildren(h('p', { role: 'status' }, 'Loading…'));
  box.showPopover();
  place();
  if (Array.isArray(items)) { first(); return; }
  const found = await items;
  if (!box.isConnected) return;
  fill(found);
  place();
  if (document.activeElement === anchor || document.activeElement === document.body) first();
}
