// Making elements. Text is always a text node, never HTML.
export const $ = (id) => document.getElementById(id);

export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...kids.flat(3).filter((kid) => kid != null && kid !== false && kid !== ''));
  return el;
}

// A picture from icons.svg, 20 px, or 16 px with size 's'. It says nothing to a screen reader: the words beside it do.
export function icon(name, size = '') {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  const use = document.createElementNS(NS, 'use');
  use.setAttribute('href', `/assets/icons.svg#${name}`);
  svg.setAttribute('class', `i ${size}${['chevron', 'right'].includes(name) ? ' chev' : ''}`);
  svg.setAttribute('aria-hidden', 'true');
  svg.append(use);
  return svg;
}
