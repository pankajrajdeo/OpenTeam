// A long text shows its first lines and "Show all". Whether there is more is measured, so it holds at every width.
import { h } from './element.js';
import { linkButton } from './button.js';

const open = new Set(); // the keys of those that were opened

export function clamped(key, text) {
  const box = h('span', { class: 'clamped', dir: 'auto' }, text);
  const more = linkButton(
    '',
    () => {
      open.has(key) ? open.delete(key) : open.add(key);
      draw();
    },
    { hidden: true },
  );
  const draw = () => {
    const all = open.has(key);
    box.classList.toggle('all', all);
    more.textContent = all ? 'Show less' : 'Show all';
    more.setAttribute('aria-expanded', String(all));
    more.hidden = !all && box.scrollHeight <= box.clientHeight + 1;
  };
  new ResizeObserver(draw).observe(box);
  return h('span', { class: 'clamps' }, box, more);
}
