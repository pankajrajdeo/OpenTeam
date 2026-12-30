// What the field above the conversations finds inside them, and the way to the message that was found.
import { $, h } from '../parts/element.js';
import { ago, label } from '../parts/words.js';
import { app } from '../app/state.js';
import { hooks } from '../app/hooks.js';
import { api } from '../app/server.js';

let found = [];
let asked = '';
let due = 0;
let failed = '';

export const hits = () => found.length + (app.find && asked !== app.find ? 1 : 0);

export function drawFound() {
  const box = $('found');
  if (!app.find) { found = []; asked = ''; failed = ''; clearTimeout(due); } else if (asked !== app.find && box.dataset.wants !== app.find) {
    box.dataset.wants = app.find;
    clearTimeout(due);
    due = setTimeout(look, 200);
  }
  // A conversation that was deleted meanwhile leaves the hits at once.
  if (app.rooms && app.rooms.length < app.limit) found = found.filter((f) => app.rooms.some((r) => r.id === f.room));
  const sign = JSON.stringify([found, failed]);
  box.hidden = !app.find || (!found.length && !failed);
  if (box.dataset.sign === sign) return;
  box.dataset.sign = sign;
  box.querySelector('p').textContent = failed;
  box.querySelector('p').hidden = !failed;
  box.querySelector('ul').replaceChildren(...found.map((f) => h('li', {}, h('a', { href: `#room=${encodeURIComponent(f.room)}&at=${f.seq}`,
    onclick: () => { app.jump = f.seq; hooks.redraw(); } },
  h('span', { class: 'name', dir: 'auto' }, f.name), h('time', { datetime: new Date(f.at * 1000).toISOString() }, ago(f.at)),
  h('span', { class: 'line-found', dir: 'auto' }, `${label(f.sender)}: `, f.line.map(([text, hit]) => (hit ? h('mark', {}, text) : text)))))));
}

async function look() {
  const query = app.find;
  if (!query) return;
  let now = [];
  let error = '';
  try { now = await api(`/api/search?q=${encodeURIComponent(query)}`); } catch (e) { error = e.message; }
  if (app.find !== query) return;
  found = now;
  failed = error;
  asked = query;
  $('found').dataset.wants = '';
  hooks.redraw();
}

// Scroll to the message once it is drawn, and mark it for a moment.
export function jumpTo() {
  if (!app.jump || !app.talk) return;
  const el = app.nodes.get(app.jump)?.el;
  if (!el?.isConnected) return;
  app.jump = null;
  app.pinned = false;
  el.querySelector('.linkish[aria-expanded="false"]')?.click();
  el.closest('li').querySelector('details')?.setAttribute('open', '');
  const to = () => el.scrollIntoView({ block: 'center' });
  to();
  requestAnimationFrame(() => { to(); requestAnimationFrame(to); });
  el.classList.remove('found-message');
  requestAnimationFrame(() => el.classList.add('found-message'));
  setTimeout(() => el.classList.remove('found-message'), 2600);
  el.tabIndex = -1;
  el.focus({ preventScroll: true });
}
