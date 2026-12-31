// Choosing a picture: the one now with a button; it unfolds the ready-made ones, a picture of one's own, and none.
import { h, icon } from './element.js';
import { button } from './button.js';
import { face, photo } from './face.js';
import { GROUPS } from './faces.js';
import { unfold, unfolded } from './move.js';

const EDGE = 256;

// The middle of a picture as a square, small. Drawn anew, so nothing that a camera writes into a file goes along.
async function square(file) {
  const picture = await createImageBitmap(file).catch(() => {
    throw new Error('This file is no picture that can be shown. Choose a PNG, JPEG or WebP.');
  });
  const side = Math.min(picture.width, picture.height);
  const canvas = h('canvas', { width: EDGE, height: EDGE });
  const pen = canvas.getContext('2d');
  pen.imageSmoothingQuality = 'high';
  pen.drawImage(picture, (picture.width - side) / 2, (picture.height - side) / 2, side, side, 0, 0, EDGE, EDGE);
  return canvas.toDataURL('image/png').split(',')[1];
}

// `name`: who it is for. `keep` sends a picture to the server and gives its name. value(): the picture that is chosen, null for none.
export function picturePicker({ name, now, none, keep, open = false }) {
  const shown = h('span', { class: 'pic-now' });
  const said = h('p', { class: 'error', role: 'alert' });
  let value = now;
  const show = () => shown.replaceChildren(face(name || 'new', 'large', false, value));
  const choice = (id, about, look) =>
    h(
      'label',
      { class: 'pic', title: about },
      h('input', {
        type: 'radio',
        name: 'picture',
        value: id ?? '',
        checked: id === value,
        'aria-label': about,
        onchange: () => {
          value = id;
          show();
        },
      }),
      look,
    );
  const own = h('div', { class: 'pic-row' });
  const mine = (id) => choice(id, 'Your picture', photo(id));
  const file = h('input', {
    type: 'file',
    accept: 'image/png,image/jpeg,image/webp,image/heic,image/gif',
    hidden: true,
    onchange: async () => {
      const [one] = file.files;
      file.value = '';
      if (!one) return;
      said.textContent = '';
      try {
        value = await keep(await square(one));
        own.querySelector('.given')?.remove();
        const tile = mine(value);
        tile.classList.add('given');
        own.append(tile);
        tile.firstChild.checked = true;
        tile.firstChild.focus();
        show();
      } catch (error) {
        said.textContent = error.message;
      }
    },
  });
  own.append(
    h(
      'button',
      { type: 'button', class: 'pic add', onclick: () => file.click() },
      icon('image'),
      h('span', {}, 'Upload'),
    ),
    choice(null, none, face(name || 'new', '', false, null)),
  );
  if (now && !GROUPS.some(([, all]) => all.some(([id]) => id === now)))
    own.append(Object.assign(mine(now), { className: 'pic given' }));
  const all = h(
    'div',
    { class: 'pic-all', role: 'radiogroup', 'aria-label': 'Picture', hidden: !open },
    own,
    file,
    GROUPS.map(([title, some]) => [
      h('h3', {}, title),
      h(
        'div',
        { class: 'pic-row' },
        some.map(([id, about]) => choice(id, about, photo(id, { loading: 'lazy' }))),
      ),
    ]),
  );
  const toggle = button(
    open ? 'Close' : 'Change picture',
    () => {
      const now = !unfolded(all);
      unfold(all, now);
      toggle.textContent = now ? 'Close' : 'Change picture';
      toggle.setAttribute('aria-expanded', String(now));
    },
    { class: 'low', 'aria-expanded': String(open) },
  );
  show();
  return {
    el: h('div', { class: 'picker' }, h('div', { class: 'pic-head' }, shown, toggle), all, said),
    value: () => value,
    rename: (to) => {
      name = to;
      if (!value) show();
    },
  };
}
