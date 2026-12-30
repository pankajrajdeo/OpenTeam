// The crew behind the box: small tiles, each a member. Who gets the message stands and has its name; the others sit.
import { $, h, icon } from '../../../parts/element.js';

const made = new Map();

function tile(m, press) {
  let el = made.get(m.name);
  if (!el) {
    el = h('button', { type: 'button', class: 'tile', tabindex: -1, onclick: (e) => press(el.member, el, e) },
      h('span', { class: 'one', 'aria-hidden': 'true' }, m.look === 'crew' ? icon('crew', 's') : [...m.title][0]), h('span', { class: 'full cut' }, m.title));
    made.set(m.name, el);
  }
  el.member = m;
  el.className = `tile ${m.look}${m.away ? ' away' : ''}`;
  el.setAttribute('aria-pressed', String(m.on));
  el.setAttribute('aria-disabled', String(!!m.away));
  const busy = m.asks || m.work;
  if (busy) el.setAttribute('aria-haspopup', 'menu'); else { el.removeAttribute('aria-haspopup'); el.removeAttribute('aria-expanded'); }
  const about = m.away ? `cannot work now: ${m.away}` : m.asks ? 'waits for you' : m.work ? 'at work' : m.about;
  el.setAttribute('aria-label', [m.title, about].filter(Boolean).join(', '));
  el.title = `${m.title}${about ? `: ${about}` : ''}`;
  const job = m.asks ? 'asks' : m.work ? 'works' : '';
  if ((el.dataset.job ?? '') !== job) {
    el.dataset.job = job;
    el.querySelector('.job')?.remove();
    if (job) el.append(h('span', { class: 'job', 'aria-hidden': 'true' }, job === 'asks' ? icon('hand', 's') : h('span', { class: 'ring' })));
  }
  return el;
}

const buttons = () => [...$('tiles').querySelectorAll('button:not([hidden])')];
const stopAt = (all, one) => { for (const b of all) b.tabIndex = b === one ? 0 : -1; };

// `members`: { name, title, look, about, on, work, asks, away }. As many as there is room for: who gets it or works comes first, the others are counted.
export function drawTiles(members, press, more) {
  const box = $('tiles');
  box.hidden = !members.length;
  if (!members.length) { box.replaceChildren(); return; }
  const wanted = members.map((m) => tile(m, press));
  const rest = made.get('+') ?? h('button', { type: 'button', class: 'tile rest', tabindex: -1, onclick: more });
  made.set('+', rest);
  const row = [...wanted, rest];
  if (row.length !== box.children.length || row.some((el, i) => el !== box.children[i])) {
    const had = document.activeElement;
    box.replaceChildren(...row);
    if (row.includes(had)) had.focus({ preventScroll: true });
  }
  for (const el of wanted) el.hidden = false;
  rest.hidden = true;
  const room = box.parentElement.clientWidth - 24;
  const wide = (el) => el.offsetWidth + 4;
  if (wanted.reduce((sum, el) => sum + wide(el), 0) > room) {
    rest.hidden = false;
    let left = room - 48;
    const rank = (el) => (el.member.on ? 0 : el.member.work || el.member.asks ? 1 : 2);
    let gone = 0;
    for (const [el, w] of [...wanted].sort((a, b) => rank(a) - rank(b)).map((el) => [el, wide(el)])) { left -= w; if (left < 0) { el.hidden = true; gone++; } }
    rest.textContent = `+${gone}`;
    rest.setAttribute('aria-label', `${gone} more members`);
  }
  const all = buttons();
  stopAt(all, all.find((b) => b === document.activeElement) ?? all.find((b) => b.getAttribute('aria-pressed') === 'true') ?? all[0]);
}

export const intoTiles = () => { const one = buttons().find((b) => b.tabIndex === 0); one?.focus(); return !!one; };

$('tiles').addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown' || e.key === 'Escape') { e.preventDefault(); $('text').focus(); return; }
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step) return;
  e.preventDefault();
  const all = buttons();
  const next = all[(all.indexOf(document.activeElement) + step + all.length) % all.length];
  stopAt(all, next);
  next.focus();
});
