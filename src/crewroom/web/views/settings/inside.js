// A section of the settings with pages of its own, such as #settings=tools&of=linear. The browser's "back" leads out of them.
import { $, h, icon } from '../../parts/element.js';

const words = () => new URLSearchParams(location.hash.slice(1));
export const address = (section, more = {}) => `#${new URLSearchParams({ settings: section, ...more })}`;
export const backTo = (section, title) => h('a', { class: 'way-back', href: address(section) }, icon('back'), title);
export const titled = (words_, ...actions) => h('div', { class: 'sechead' }, h('h2', { tabindex: '-1' }, words_), actions);

// paint(box, { of, do }) fills an emptied box. `again` draws it once more and leaves the focus where it was.
export function inside(section, paint) {
  let box = null;
  let shown = {};
  const draw = () => {
    const at = words();
    shown = { of: at.get('of'), do: at.get('do') };
    const fresh = h('div', { class: 'toolbox' });
    paint(fresh, shown);
    box.replaceChildren(fresh);
  };
  const again = () => {
    if (!box?.isConnected) return;
    const at = document.activeElement;
    const name = box.contains(at) && (at.getAttribute('aria-label') || at.textContent);
    draw();
    if (!name || document.querySelector('dialog[open]')) return;
    ([...box.querySelectorAll('a, button, input, select')].find((x) => (x.getAttribute('aria-label') || x.textContent) === name) ?? box.querySelector('h2'))?.focus({ preventScroll: true });
  };
  window.addEventListener('hashchange', () => {
    if (!box?.isConnected || words().get('settings') !== section) return;
    const left = shown;
    if (left.of === words().get('of') && left.do === words().get('do')) return;
    draw();
    $('settings').scrollTop = 0;
    const from = !shown.of && !shown.do && left.of && [...box.querySelectorAll('[data-of]')].find((x) => x.dataset.of === left.of);
    (from || box.querySelector('h2'))?.focus();
  });
  return { again, open(into) { box = h('div', {}); into.append(box); draw(); } };
}
