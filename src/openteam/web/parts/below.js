// Says that a box which scrolls has more below, where nothing else shows it: before one says yes, one knows that there is more to read.
import { icon } from './element.js';
import { button } from './button.js';

export function below(box) {
  const more = button(
    [icon('down', 's'), 'More below'],
    () => {
      box.scrollBy({ top: box.clientHeight * 0.8 });
      box.focus({ preventScroll: true });
    },
    { class: 'low below', hidden: true, tabindex: '-1' },
  );
  const draw = () => {
    more.hidden = box.scrollHeight - box.scrollTop - box.clientHeight < 12;
  };
  box.addEventListener('scroll', draw, { passive: true });
  const sees = new ResizeObserver(draw);
  sees.observe(box);
  for (const el of box.children) sees.observe(el);
  return more;
}
