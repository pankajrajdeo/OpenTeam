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

// The focus is on nothing that can be used: what had it is gone, or it was moved to a heading.
export const adrift = () => {
  const at = document.activeElement;
  return !at || at.matches('body, h1, h2') || !!at.closest('dialog:not([open])');
};

// Where a file of assets/ is. The page has the mark of its version in its addresses, and what it loads by itself has it too.
export const asset = (name) => new URL(`../assets/${name}`, import.meta.url).pathname;

// A picture from icons.svg, 20 px, or 16 px with size 's'. It says nothing to a screen reader: the words beside it do.
export function icon(name, size = '') {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  const use = document.createElementNS(NS, 'use');
  use.setAttribute('href', `${asset('icons.svg')}#${name}`);
  svg.setAttribute('class', `i ${size}${['chevron', 'right'].includes(name) ? ' chev' : ''}`);
  svg.setAttribute('aria-hidden', 'true');
  svg.append(use);
  return svg;
}
