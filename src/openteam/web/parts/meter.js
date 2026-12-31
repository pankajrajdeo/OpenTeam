// How much of a limit is used, in percent. From 80 on it is said with more weight, not with an alarm.
import { h } from './element.js';

export function meter(words, used, figure = `${used} %`) {
  const bar = h('i', { 'aria-hidden': 'true' });
  bar.style.setProperty('--part', `${Math.min(100, used ?? 0)}%`);
  return h(
    'div',
    { class: `meter${used >= 80 ? ' near' : ''}` },
    h('span', {}, words),
    h('span', { class: 'num' }, figure),
    bar,
  );
}
