// The services with a tool server of their own, as tiles with their marks. Most sign in on their own page and come back; the
// others need a key or an app there first, and open the form, filled in.
import { h, icon } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { button } from '../../../parts/button.js';
import { search } from '../../../parts/field.js';
import { state } from '../../../parts/state.js';
import { cancel, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
import { KINDS, changed, known, matching, tools } from './data.js';
import { edit } from './form.js';
import { signIn } from './signin.js';

const has = (s) => tools.all?.find((t) => (s.url ? t.url === s.url : t.name === s.name));

// One press: it is added, and the person is led to its own page. What goes wrong is said, with the way to do it by hand.
export async function connect(s) {
  if (s.how !== 'browser' || known(s.name)) {
    edit(null, s);
    return;
  }
  const box = h(
    'div',
    { class: 'stacked' },
    h('p', { role: 'status' }, state('doing', `Asking ${s.title} how to sign in`)),
    h('div', { class: 'acts' }, cancel()),
  );
  dialog([brand(s.name), `Connect ${s.title}`], box);
  const here = () => box.isConnected && box.closest('dialog').open;
  try {
    const saved = await api('/api/tools', { name: s.name, about: s.about, url: s.url });
    await changed();
    if (here()) signIn(saved, s.then);
  } catch (error) {
    if (!here()) return;
    box.replaceChildren(
      h('p', { class: 'error', role: 'alert' }, error.message),
      h(
        'div',
        { class: 'acts' },
        cancel(),
        button('Enter it by hand', () => edit(null, s)),
        button('Try again', () => connect(s), { class: 'main' }),
      ),
    );
  }
}

const tile = (s) =>
  has(s)
    ? h(
        'a',
        { class: 'service', href: `#settings=tools&of=${has(s).name}` },
        brand(s.name),
        h('span', {}, h('b', {}, s.title), h('small', {}, 'Added')),
        icon('done', 's'),
      )
    : h(
        'button',
        { type: 'button', class: 'service', 'aria-label': `Connect ${s.title}: ${s.about}`, onclick: () => connect(s) },
        brand(s.name),
        h('span', {}, h('b', {}, s.title), h('small', {}, s.about)),
        icon('plus', 's'),
      );

let typed = '';
export function gallery(custom) {
  const box = search('Find a service', 'Find a service', { value: typed });
  const list = h('div', { class: 'gallery' });
  const draw = () => {
    const found = matching(typed);
    const easy = found.filter((s) => s.how !== 'app');
    const hard = found.filter((s) => s.how === 'app'); // somebody has to make an app for it at the service first
    list.replaceChildren(
      ...(found.length
        ? [
            ...KINDS.map(([kind, title]) => [title, easy.filter((s) => s.kind === kind)])
              .filter(([, some]) => some.length)
              .map(([title, some]) =>
                h('section', {}, h('h3', {}, title), h('div', { class: 'tiles-of' }, some.map(tile))),
              ),
            hard.length
              ? h(
                  'details',
                  { class: 'more', open: !!typed.trim() || hard.some(has) },
                  h('summary', {}, 'Needs an administrator'),
                  h('div', { class: 'tiles-of' }, hard.map(tile)),
                )
              : '',
          ]
        : [
            h(
              'div',
              { class: 'empty', role: 'status' },
              h(
                'p',
                {},
                `“${typed.trim()}” is not in this list. Most services have an address for tool servers (MCP) in their help pages.`,
              ),
              button('Add another service', custom),
            ),
          ]),
    );
  };
  box.querySelector('input').addEventListener('input', (e) => {
    typed = e.target.value;
    draw();
  });
  draw();
  return h(
    'section',
    { class: 'services' },
    h('div', { class: 'sechead' }, h('h2', { tabindex: '-1' }, 'All services'), box),
    list,
  );
}
