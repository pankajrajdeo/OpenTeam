// The team in the box: a face for each member, and its own mark for a program without a name. Who gets the message has its name beside it.
import { $, h, icon } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { photo, pictureOf } from '../../../parts/face.js';

const made = new Map();
const FACES = 3; // beside the team, before the others are counted

// The first letter, or two where members share it: the first and the next one that nobody before has.
function letters(members) {
  const first = (m) => [...m.title][0].toLowerCase();
  const used = new Set();
  return new Map(
    members.map((m) => {
      if (!members.some((x) => x !== m && x.look !== 'crew' && first(x) === first(m))) return [m, [...m.title][0]];
      const [one, ...rest] = [...m.title];
      const two = one + (rest.find((c) => !used.has(first(m) + c.toLowerCase())) ?? rest[0] ?? '').toLowerCase();
      used.add(two.toLowerCase());
      return [m, two];
    }),
  );
}

function tile(m, press, short) {
  let el = made.get(m.name);
  if (!el) {
    el = h(
      'button',
      { type: 'button', class: 'tile', tabindex: -1, onclick: (e) => press(el.member, el, e) },
      h('span', { class: 'one', 'aria-hidden': 'true' }),
      h('span', { class: 'full cut' }, m.title),
    );
    made.set(m.name, el);
  }
  el.member = m;
  const front = pictureOf(m.name) ?? (m.look === 'crew' ? 'crew' : m.mark ? `mark ${m.name}` : short.get(m));
  if (el.dataset.front !== front) {
    el.dataset.front = front;
    el.firstChild.replaceChildren(
      pictureOf(m.name) ? photo(front) : m.look === 'crew' ? icon('crew', 's') : m.mark ? brand(m.name, 'fill') : front,
    );
  }
  el.className = `tile ${m.mark && !pictureOf(m.name) ? 'marked' : m.look}${m.away ? ' away' : ''}`;
  el.setAttribute('aria-pressed', String(m.on));
  el.setAttribute('aria-disabled', String(!!m.away));
  const busy = m.asks || m.work;
  if (busy) el.setAttribute('aria-haspopup', 'menu');
  else {
    el.removeAttribute('aria-haspopup');
    el.removeAttribute('aria-expanded');
  }
  const about = m.away ? `cannot work now: ${m.away}` : m.asks ? 'waits for you' : m.work ? 'at work' : m.about;
  el.setAttribute('aria-label', [m.title, about].filter(Boolean).join(', '));
  el.dataset.tip = [m.title, m.away || m.asks || m.work ? about : ''].filter(Boolean).join(', ');
  const job = m.asks ? 'asks' : m.work ? 'works' : '';
  if ((el.dataset.job ?? '') !== job) {
    el.dataset.job = job;
    el.querySelector('.job')?.remove();
    if (job)
      el.append(
        h(
          'span',
          { class: 'job', 'aria-hidden': 'true' },
          job === 'asks' ? icon('hand', 's') : h('span', { class: 'ring' }),
        ),
      );
  }
  return el;
}

const buttons = () => [...$('tiles').querySelectorAll('button:not([hidden])')];
const stopAt = (all, one) => {
  for (const b of all) b.tabIndex = b === one ? 0 : -1;
};

// `members`: { name, title, look, about, on, work, asks, away }. The team and at most three faces, and fewer where there is no room. Who gets it
// or works comes first and is shown even beyond three; the others are counted, and the count opens the list of all.
export function drawTiles(members, press, more) {
  const box = $('tiles');
  box.hidden = !members.length;
  if (!members.length) {
    box.replaceChildren();
    return;
  }
  const short = letters(members);
  const wanted = members.map((m) => tile(m, press, short));
  const rest =
    made.get('+') ??
    h('button', { type: 'button', class: 'tile rest', tabindex: -1, 'data-tip': 'All members', onclick: more });
  made.set('+', rest);
  const row = [...wanted, rest];
  if (row.length !== box.children.length || row.some((el, i) => el !== box.children[i])) {
    const had = document.activeElement;
    box.replaceChildren(...row);
    if (row.includes(had)) had.focus({ preventScroll: true });
  }
  const rank = (el) => (el.member.on ? 0 : el.member.work || el.member.asks ? 1 : 2);
  const faces = wanted.filter((el) => el.member.look !== 'crew').sort((a, b) => rank(a) - rank(b));
  const over = new Set(faces.filter((el, i) => i >= FACES && rank(el) === 2));
  const wide = (el) => el.offsetWidth + 2;
  // How many are left out. Where one who gets the message would be among them, the names beside the faces go first.
  const fit = (bare) => {
    box.classList.toggle('bare', bare);
    for (const el of wanted) el.hidden = over.has(el);
    let gone = over.size;
    rest.hidden = !gone;
    const room = box.clientWidth;
    const shown = wanted.filter((el) => !el.hidden);
    if (shown.reduce((sum, el) => sum + wide(el), gone ? 48 : 0) <= room) return gone;
    rest.hidden = false;
    let left = room - 48;
    for (const [el, w] of shown.sort((a, b) => rank(a) - rank(b)).map((el) => [el, wide(el)])) {
      left -= w;
      if (left < 0) {
        el.hidden = true;
        gone++;
      }
    }
    return gone;
  };
  let gone = fit(false);
  if (wanted.some((el) => el.hidden && el.member.on)) gone = fit(true);
  if (gone) {
    rest.textContent = `+${gone}`;
    rest.setAttribute('aria-label', `${gone} more ${gone === 1 ? 'member' : 'members'}, show all`);
  }
  const all = buttons();
  stopAt(
    all,
    all.find((b) => b === document.activeElement) ??
      all.find((b) => b.getAttribute('aria-pressed') === 'true') ??
      all[0],
  );
}

export const intoTiles = () => {
  const one = buttons().find((b) => b.tabIndex === 0);
  one?.focus();
  return !!one;
};

$('tiles').addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown' || e.key === 'Escape') {
    e.preventDefault();
    $('text').focus();
    return;
  }
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step) return;
  e.preventDefault();
  const all = buttons();
  const next = all[(all.indexOf(document.activeElement) + step + all.length) % all.length];
  stopAt(all, next);
  next.focus();
});
