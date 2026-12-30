// Brings a box up to date with a list of { key, sign, make() }. A child is made again only when its sign changed, so that
// what is selected, open or has the focus stays.

const alike = (a, b) => a.localName === b.localName && ['href', 'aria-label'].every((x) => a.getAttribute(x) === b.getAttribute(x)) && a.textContent === b.textContent;

export function keyed(box, items) {
  const old = box.kept ?? new Map();
  const now = new Map();
  const held = box.contains(document.activeElement) ? document.activeElement : null;
  let next = held;
  items.forEach(({ key, sign, make }, i) => {
    const was = old.get(key);
    const one = was?.sign === sign ? was : { sign, el: make() };
    now.set(key, one);
    // The focus goes to the same control of the same thing, never to another one.
    if (held && one !== was && was?.el.contains(held)) next = [one.el, ...one.el.querySelectorAll('a, button')].find((x) => alike(x, held)) ?? null;
    if (box.children[i] !== one.el) box.insertBefore(one.el, box.children[i] ?? null);
  });
  while (box.children.length > items.length) box.lastElementChild.remove();
  box.kept = now;
  if (next?.isConnected && document.activeElement !== next) next.focus({ preventScroll: true });
}
