// A list of choices at a button: { title, about, value, pill, icon, face, keys, tip, checked, off, bad, far, act }, { heading }, { text } or { line: true }. The
// `quiet` is a second word at the right. `copy` is text that a press copies, and says so in the row. The
// arrow keys and the first letters move in it; `far` is a choice that goes far. { more: () => items } opens a second list beside it, or in its place where the
// window is narrow. `stay` keeps the menu open after a choice. { find: 'Search …' } puts a search field on top, for a long list; what is `foot` stays below it.
import { $, h, icon } from './element.js';
import { copied } from './button.js';

function entry(i, box) {
  if (i.heading) return h('h3', { role: 'none' }, i.heading);
  if (i.text) return h('p', { class: 'says' }, i.text);
  if (i.line) return h('hr');
  const one = i.checked === undefined;
  const act = async () => {
    if (i.copy) {
      const said = (await copied(i.copy)) ? 'Copied' : 'It could not be copied';
      el.querySelector('span').firstChild.textContent = said;
      $('announce').textContent = `${said}.`;
      return;
    }
    if (i.more) {
      box.further(i, el, true);
      return;
    }
    if (!i.stay) box.shut();
    const done = i.act?.();
    if (!i.stay) return;
    box.again();
    done?.then?.(() => box.again());
  };
  const el = h(
    'button',
    {
      type: 'button',
      role: one ? 'menuitem' : 'menuitemradio',
      'aria-checked': one ? null : String(!!i.checked),
      'aria-haspopup': i.more ? 'menu' : null,
      'aria-expanded': i.more ? 'false' : null,
      class: i.bad ? 'bad' : i.far ? 'far' : null,
      title: i.tip ?? null,
      disabled: !!i.off,
      onclick: act,
    },
    i.icon ? icon(i.icon) : (i.face ?? ''),
    h('span', {}, i.title, i.about ? h('small', {}, i.about) : ''),
    i.value ? h('span', { class: 'value' }, i.value) : '',
    i.quiet ? h('span', { class: 'quiet-word' }, i.quiet) : '',
    i.pill ? h('span', { class: 'pill' }, i.pill) : '',
    i.keys ? h('kbd', {}, i.keys) : '',
    i.checked ? h('span', { class: 'tick' }, icon('done', 's')) : '',
    i.more ? icon('right', 's') : '',
  );
  el.item = i;
  return el;
}

const NARROW = 620; // below this width the second list takes the place of the first
const ENOUGH = 280; // so much height is enough for a list that scrolls

// Puts a floating box below what it belongs to, or above it where there is no room, and inside the window. One that stands above keeps its lower edge,
// and a long list rather scrolls than covers what is above its button.
export function beside(box, at) {
  Object.assign(box.style, { left: '0', top: '0', bottom: 'auto', maxHeight: '' }); // where it stood before must not limit how wide it can be
  const room = Math.floor(innerHeight - at.bottom - 14);
  if (room >= ENOUGH && box.offsetHeight > room) box.style.maxHeight = `${room}px`;
  const { offsetWidth: w, offsetHeight: tall } = box;
  const above = room < tall && at.top > room;
  const right = at.left + w > innerWidth - 8 || (at.left > innerWidth / 2 && at.right - w >= 8);
  box.style.left = `${Math.max(8, Math.min(right ? at.right - w : at.left, innerWidth - w - 8))}px`;
  if (above)
    Object.assign(box.style, {
      top: 'auto',
      bottom: `${Math.min(innerHeight - at.top + 6, Math.max(8, innerHeight - tall - 8))}px`,
    });
  else box.style.top = `${Math.min(at.bottom + 6, Math.max(8, innerHeight - tall - 8))}px`;
  box.style.setProperty('--from', `${above ? 'bottom' : 'top'} ${right ? 'right' : 'left'}`);
}

const buttons = (box) => [...box.rows.querySelectorAll('button:enabled')];
const chosen = (box) =>
  (box.field && matchMedia('(pointer: fine)').matches
    ? box.field
    : (buttons(box).find((b) => b.item.checked) ?? buttons(box)[0])
  )?.focus();

// What every list does, the first and the one beside it.
function make(name, close) {
  const box = h('div', { class: 'menu at-button', popover: 'auto' });
  box.rows = h('div', { class: 'menu-rows', role: 'menu', tabindex: '-1', 'aria-label': name }); // the search field and the second list stand beside it
  box.append(box.rows);
  let [typed, when] = ['', 0];
  box.shut = close;
  let items = [];
  const draw = () => {
    const words = box.field?.value.trim().toLowerCase().split(/\s+/) ?? [''];
    const list = items.filter(
      (i) =>
        !i.foot &&
        !i.find &&
        !i.head &&
        (!words[0] || (i.title && words.every((w) => i.title.toLowerCase().includes(w)))),
    );
    const foot = items.filter((i) => i.foot);
    const row = (i) => entry(i, box);
    box.rows.replaceChildren(
      ...list.map(row),
      ...(list.length ? [] : [h('p', { role: 'status' }, 'Nothing found')]),
      ...(foot.length ? [h('div', { class: 'menu-foot', role: 'group' }, foot.map(row))] : []),
    );
  };
  box.fill = (all) => {
    items = all.filter(Boolean);
    const { find } = items.find((i) => i.find) ?? {};
    const back = items.find((i) => i.head);
    if (!find) {
      box.field?.remove();
      box.field = null;
    } else if (!box.field) {
      box.field = h('input', {
        type: 'search',
        class: 'seek',
        placeholder: find,
        'aria-label': find,
        autocomplete: 'off',
        spellcheck: 'false',
        oninput: () => {
          box.drop?.();
          draw();
          box.scrollTop = 0;
        },
      });
      box.prepend(box.field);
    }
    box.back?.remove();
    box.back = back
      ? h('button', { type: 'button', class: 'menu-back', onclick: back.act }, icon('back'), back.title)
      : null;
    if (back) box.prepend(box.back);
    draw();
  };
  box.addEventListener('keydown', (e) => {
    const all = buttons(box);
    const at = all.indexOf(document.activeElement);
    const inField = !!box.field && e.target === box.field;
    if (at < 0 && !inField && ![box, box.rows, box.back].includes(e.target)) return;
    if (inField && e.key === 'Enter' && box.field.value.trim()) {
      e.preventDefault();
      all.find((b) => !b.item.foot)?.click();
      return;
    }
    if (inField && !['ArrowDown', 'ArrowUp', 'Tab'].includes(e.key)) return;
    if (box.field && at === 0 && e.key === 'ArrowUp') {
      e.preventDefault();
      e.stopPropagation();
      box.field.focus();
      return;
    }
    const next = {
      ArrowDown: all[(at + 1) % all.length],
      ArrowUp: all.at((at < 1 ? all.length : at) - 1),
      Home: all[0],
      End: all.at(-1),
    }[e.key];
    if (next) {
      e.preventDefault();
      e.stopPropagation();
      next.focus();
    }
    if (e.key === 'ArrowRight' && all[at]?.item.more) {
      e.preventDefault();
      e.stopPropagation();
      all[at].click();
    }
    if (e.key === 'Tab') close();
    if (e.key.length === 1 && e.key !== ' ' && !e.metaKey && !e.ctrlKey && !e.altKey) {
      if (box.field) {
        box.field.focus();
        return;
      } // the letter goes into the field
      typed = (e.timeStamp - when < 700 ? typed : '') + e.key.toLowerCase();
      when = e.timeStamp;
      all.find((b) => b.item.title.toLowerCase().startsWith(typed))?.focus();
    }
  });
  return box;
}

// The second list. Pointing at its row opens it, a press too; pointing at another row closes it a moment later, so that one can cross over.
function sides(box, name, items) {
  let [side, from, page, timer] = [null, null, null, 0];
  const live = typeof items === 'function';
  const row = (title) => buttons(box).find((b) => b.item.title === title);
  const drop = (back) => {
    clearTimeout(timer);
    const el = from;
    side?.hidePopover();
    if (back) (el?.isConnected ? el : row(el?.item.title))?.focus();
  };
  const pages = () => {
    const i =
      page &&
      items()
        .filter(Boolean)
        .find((x) => x.title === page);
    if (!i) {
      page = null;
      box.fill(items());
      return;
    }
    box.fill([
      {
        title: i.title,
        head: true,
        act: () => {
          page = null;
          pages();
          box.place();
          row(i.title)?.focus();
        },
      },
      ...i.more(),
    ]);
  };
  box.drop = () => drop();
  box.further = (i, el, enter) => {
    clearTimeout(timer);
    if (innerWidth < NARROW) {
      page = i.title;
      pages();
      box.place();
      (buttons(box).find((b) => b.item.checked) ?? buttons(box)[0])?.focus();
      return;
    }
    if (side && from === el) {
      if (enter) chosen(side);
      return;
    }
    drop();
    from = el;
    const mine = (side = make(i.title, box.shut));
    mine.classList.add('beside');
    mine.again = () => {
      box.again();
    };
    mine.further = () => {};
    mine.fill(i.more());
    mine.addEventListener('keydown', (e) => {
      if ((e.key === 'ArrowLeft' && e.target !== mine.field) || e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        drop(true);
      }
    });
    mine.addEventListener('toggle', (e) => {
      if (e.newState !== 'closed') return;
      el.setAttribute('aria-expanded', 'false');
      mine.remove();
      if (side === mine) [side, from] = [null, null];
    });
    mine.addEventListener('pointerenter', () => clearTimeout(timer));
    box.append(mine);
    el.setAttribute('aria-expanded', 'true');
    mine.showPopover();
    const [a, b] = [el.getBoundingClientRect(), box.getBoundingClientRect()];
    const right = b.right + mine.offsetWidth + 4 <= innerWidth - 8;
    mine.style.left = `${right ? b.right + 4 : Math.max(8, b.left - mine.offsetWidth - 4)}px`;
    mine.style.top = `${Math.max(8, Math.min(a.top - 4, innerHeight - mine.offsetHeight - 8, Math.max(b.top, b.bottom - mine.offsetHeight)))}px`;
    if (enter) chosen(mine);
  };
  // Drawn anew after a choice that stays: the same row has the focus, and the second list closes.
  box.again = () => {
    if (!live || !box.isConnected) return;
    const at =
      box.contains(document.activeElement) && document.activeElement !== box.field
        ? document.activeElement.item?.title
        : null;
    const back = from?.item.title;
    drop();
    pages();
    box.place();
    if (at !== null) (row(back) ?? row(at) ?? buttons(box)[0])?.focus();
  };
  box.addEventListener('pointerover', (e) => {
    const el = e.target.closest('button');
    if (e.pointerType !== 'mouse' || innerWidth < NARROW || !el || !box.rows.contains(el) || el === from) return;
    clearTimeout(timer);
    timer = setTimeout(
      () => {
        if (el.item.more && el.isConnected) box.further(el.item, el);
        else drop();
      },
      side ? 220 : 90,
    );
  });
}

// `spot` is where the pointer is, when a right click opens it: { x, y }.
// `items` may be a promise: the menu opens at once and says that it loads, so it never appears later under somebody's hands. As a function it is asked
// again after each choice that stays; the menu it gives back can be drawn anew with `again()`.
export async function pick(anchor, name, items, spot) {
  const open = document.querySelector('.menu.at-button:popover-open');
  open?.hidePopover();
  if (open?.anchor === anchor && !spot) return;
  const box = make(name, () => box.hidePopover());
  box.anchor = anchor;
  box.place = () =>
    beside(box, spot ? { left: spot.x, right: spot.x, top: spot.y, bottom: spot.y } : anchor.getBoundingClientRect());
  sides(box, name, items);
  box.addEventListener('toggle', (e) => {
    if (e.newState !== 'closed' || e.target !== box) return;
    const mine =
      !document.activeElement || document.activeElement === document.body || box.contains(document.activeElement);
    box.remove();
    if (document.querySelector('.menu.at-button:popover-open')?.anchor === anchor) return; // one of its items opened the next menu here
    anchor.setAttribute('aria-expanded', 'false');
    if (mine) anchor.focus();
  });
  (anchor.closest('dialog, main, aside, [role=navigation]') ?? document.body).append(box); // in the same part of the page as its button
  anchor.setAttribute('aria-expanded', 'true');
  anchor.menu = box;
  const now = typeof items === 'function' ? items() : items;
  if (Array.isArray(now)) box.fill(now);
  else box.rows.replaceChildren(h('p', { role: 'status' }, 'Loading…'));
  box.showPopover();
  box.place();
  if (Array.isArray(now)) {
    chosen(box);
    return;
  }
  const found = await now;
  if (!box.isConnected) return;
  box.fill(found);
  box.place();
  if (document.activeElement === anchor || document.activeElement === document.body) chosen(box);
}
