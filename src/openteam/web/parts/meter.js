// How much of a limit is used, in percent. From 80 on it is said with more weight, not with an alarm.
import { h } from './element.js';

// A small ring for a place where a meter has no room. It is drawn like the one at Settings.
export function gauge(part) {
  const NS = 'http://www.w3.org/2000/svg';
  const make = (tag, props) => { const el = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) el.setAttribute(k, v); return el; };
  const ring = { cx: 8, cy: 8, r: 6 };
  const svg = make('svg', { class: `gauge${part >= 80 ? ' near' : ''}`, viewBox: '0 0 16 16', 'aria-hidden': 'true' });
  svg.append(make('circle', ring), make('circle', { ...ring, pathLength: 100, 'stroke-dasharray': `${Math.min(100, part)} 100` }));
  return svg;
}

export function meter(words, used, figure = `${used} %`) {
  const bar = h('i', { 'aria-hidden': 'true' });
  bar.style.setProperty('--part', `${Math.min(100, used ?? 0)}%`);
  return h('div', { class: `meter${used >= 80 ? ' near' : ''}` }, h('span', {}, words), h('span', { class: 'num' }, figure), bar);
}
