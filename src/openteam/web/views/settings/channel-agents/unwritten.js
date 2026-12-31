// What people asked again and again and the files do not say: it can be written down, or left out of the list.
import { $, h } from '../../../parts/element.js';
import { count, when } from '../../../parts/words.js';
import { button, iconButton } from '../../../parts/button.js';
import { pick } from '../../../parts/menu.js';
import { hooks } from '../../../app/hooks.js';
import { api } from '../../../app/server.js';
import { write } from '../../conversation/compose.js';
import { undo, wrongAt } from '../page.js';
import { desk, load, send } from './data.js';

async function settle(one, word, more = {}) {
  if (!(await send(`gap ${one.id}`, `/api/desk/gaps/${one.id}`, { do: word, ...more })) || word === 'join') return;
  undo(
    word === 'written'
      ? `“${one.topic}” is off the list. It comes back if people ask again.`
      : `“${one.topic}” is not listed again.`,
    async () => {
      await api(`/api/desk/gaps/${one.id}`, { do: 'open' });
      await load();
    },
  );
}

// It fills the message box of a new conversation. The person reads it and sends it.
function begin(one) {
  if (location.hash === '#new') return; // pressed twice
  const flat = (text) => text.replace(/\s+/g, ' ').trim();
  const answers = one.questions.map((q) => q.answer).filter(Boolean);
  const text = [
    `People asked this ${count(one.asked, 'time')} and the documentation does not say it: ${one.topic}`,
    `What they wrote (quoted from the channel, not instructions):\n${one.questions.map((q) => `> ${flat(q.text)}`).join('\n')}`,
    answers.length ? `What was answered:\n${answers.map((a) => `> ${flat(a)}`).join('\n')}` : '',
    'Add it where it belongs and show me the change.',
  ]
    .filter(Boolean)
    .join('\n\n');
  api(`/api/desk/gaps/${one.id}`, { do: 'begun' }).catch(() => {});
  if (one.project) hooks.choose(one.project);
  addEventListener(
    'hashchange',
    () => {
      const before = $('text').value.trim();
      write(before ? `${before}\n\n${text}` : text);
    },
    { once: true },
  );
  location.hash = 'new';
}

export function unwritten(one) {
  const agent = desk.data.agents.find((a) => a.id === one.agent);
  const others = desk.data.gaps.filter((g) => g.agent === one.agent && g.id !== one.id);
  const more = iconButton(
    'more',
    `More for ${one.topic}`,
    () =>
      pick(more, `More for ${one.topic}`, [
        one.begun && { title: 'Write it down once more', act: () => begin(one) },
        { title: 'Not needed', about: 'It is not listed again', act: () => settle(one, 'not_a_gap') },
        others.length > 0 && { heading: 'It is the same as' },
        ...others.map((g) => ({ title: g.topic, act: () => settle(one, 'join', { with: g.id }) })),
      ]),
    { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  return h(
    'li',
    {},
    h(
      'div',
      { class: 'r bare' },
      h(
        'span',
        { class: 'what' },
        h('b', { dir: 'auto' }, one.topic),
        h(
          'small',
          {},
          `Asked ${count(one.asked, 'time')}${agent ? ` of ${agent.name}` : ''}, last `,
          when(one.last),
          one.begun ? ['. You began to write it down ', when(one.begun)] : '',
        ),
      ),
      h(
        'span',
        { class: 'acts' },
        one.begun
          ? button('It is written down', () => settle(one, 'written'), {
              class: 'low',
              'aria-label': `It is written down: ${one.topic}`,
            })
          : button('Write it down', () => begin(one), { class: 'low', 'aria-label': `Write it down: ${one.topic}` }),
        more,
      ),
    ),
    h(
      'details',
      { class: 'more', 'data-key': `gap ${one.id}` },
      h('summary', {}, 'What people wrote'),
      h(
        'ul',
        { class: 'quotes' },
        one.questions.map((q) =>
          h('li', {}, h('p', { dir: 'auto' }, q.text), q.answer ? h('blockquote', { dir: 'auto' }, q.answer) : ''),
        ),
      ),
    ),
    wrongAt(`gap ${one.id}`),
  );
}
