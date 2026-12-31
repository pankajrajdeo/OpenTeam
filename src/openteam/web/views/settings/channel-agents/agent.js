// The page of one channel agent: how it stands, trying it, what it learned and what it was asked.
import { h } from '../../../parts/element.js';
import { count, date, when } from '../../../parts/words.js';
import { button, iconButton, plainButton, submit, submitForGood } from '../../../parts/button.js';
import { toggle } from '../../../parts/choice.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { field, form } from '../../../parts/field.js';
import { pick } from '../../../parts/menu.js';
import { state } from '../../../parts/state.js';
import { api } from '../../../app/server.js';
import { address, backTo, go, line, notYet, part, source, titled, wrongAt } from '../page.js';
import { APPS, channelName, desk, load, quotes, send } from './data.js';
import { recent } from './questions.js';

let of = null;
const learned = source(() => `/api/desk/agents/${of}/answers`);
export function readLearned(id) {
  if (id !== of) {
    of = id;
    learned.data = null;
  }
  learned.load();
}

export const does = (a) =>
  a.task === 'sort'
    ? 'Tells your colleagues what kind of problem it is'
    : a.review === 'sure'
      ? 'Answers alone when it is sure'
      : 'Asks before each answer';
export const placeOf = (a) => `${APPS[a.app].name}, ${a.channel ? channelName(a.app, a.channel) : 'no channel yet'}`;
export const turn = (a) => send(`agent ${a.id}`, `/api/desk/agents/${a.id}/on`, { on: !a.on });
export const standing = (a) =>
  a.on
    ? state('done', 'On')
    : a.problems.length
      ? state('yours', count(a.problems.length, 'thing'), ' missing')
      : state('next', 'Off');

const remove = (a) =>
  dialog(
    `Delete ${a.name}?`,
    form(
      async () => {
        await api(`/api/desk/agents/${a.id}/delete`, {});
        close();
        go('channel-agents');
        await load();
      },
      h('p', {}, 'Its questions and everything it learned are deleted. What it posted stays in the channel.'),
      h('div', { class: 'acts' }, cancel(), submitForGood('Delete channel agent')),
    ),
  );

function change(one) {
  const text = h('textarea', { rows: 6, name: 'text', required: true, dir: 'auto' }, one.text);
  dialog(
    'Change the answer',
    form(
      async () => {
        await api(`/api/desk/answers/${one.id}`, { text: text.value });
        close();
        await learned.load();
      },
      h('p', { class: 'quoted asked', dir: 'auto' }, one.question),
      field('The answer', text, 'It uses this from now on. What was posted stays as it is.'),
      h('div', { class: 'acts' }, cancel(), submit('Save answer')),
    ),
  );
}
const forget = (one) =>
  dialog(
    'Forget this answer?',
    form(
      async () => {
        await api(`/api/desk/answers/${one.id}`, { delete: true });
        close();
        await Promise.all([learned.load(), load()]);
      },
      h('p', { class: 'quoted', dir: 'auto' }, one.text),
      h('p', {}, 'It is deleted and not used again. What was posted stays in the channel.'),
      h('div', { class: 'acts' }, cancel(), submitForGood('Forget answer')),
    ),
  );

function answer(one) {
  const more = iconButton(
    'more',
    `More for: ${one.question.slice(0, 60)}`,
    () =>
      pick(more, 'More for this answer', [
        { title: 'Change…', act: () => change(one) },
        { title: 'Forget…', bad: true, act: () => forget(one) },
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
        h('b', { dir: 'auto' }, one.question),
        h('span', { class: 'told', dir: 'auto' }, one.text),
        h(
          'small',
          {},
          `From ${one.by_who.toLowerCase() === 'you' ? 'you' : one.by_who}, `,
          when(one.at),
          `. ${one.used ? `Used ${count(one.used, 'time')}` : 'Not used yet'}. Kept until ${date.format(one.until * 1000)}`,
        ),
        one.old
          ? h('small', {}, 'Your colleagues are asked whether it is still true before it is used alone again.')
          : '',
      ),
      more,
    ),
  );
}

function trying(a) {
  const tried = desk.data.trials.find((t) => t.agent === a.id);
  const busy = ['queued', 'running'].includes(tried?.state);
  const question = h('input', {
    name: 'question',
    autocomplete: 'off',
    dir: 'auto',
    'data-key': `try ${a.id}`,
    placeholder: 'How do I get my money back?…',
    'aria-label': 'A question to try',
  });
  return part(
    'Try it',
    null,
    h('p', { class: 'quiet' }, 'Nothing is posted in the channel.'),
    h(
      'form',
      {
        class: 'pair',
        onsubmit: (e) => {
          e.preventDefault();
          if (question.value.trim()) send(`try ${a.id}`, `/api/desk/agents/${a.id}/try`, { question: question.value });
        },
      },
      question,
      h('button', { type: 'submit', class: 'b' }, 'Ask'),
    ),
    wrongAt(`try ${a.id}`),
    tried
      ? h(
          'div',
          { class: 'tried', role: 'status' },
          busy
            ? state('doing', 'Looking it up')
            : [
                h('p', {}, h('strong', {}, 'It would do this: '), tried.would ?? ''),
                tried.draft ? h('p', { class: 'asked', dir: 'auto' }, tried.draft) : '',
                tried.why ? h('p', { class: 'quiet' }, tried.why) : '',
                tried.sources.length
                  ? h(
                      'details',
                      { class: 'more', 'data-key': `tried ${a.id}` },
                      h('summary', {}, 'Where it found this'),
                      quotes(tried.sources),
                    )
                  : '',
              ],
        )
      : '',
  );
}

export function drawAgent(a) {
  const asked = desk.data.recent.filter((q) => q.agent === a.id);
  return [
    backTo('channel-agents', 'Channel agents'),
    titled(
      a.name,
      button('Change', () => go('channel-agents', { of: a.id, do: 'change' })),
      plainButton('Delete', () => remove(a), { class: 'bad' }),
    ),
    a.problems.length
      ? h(
          'div',
          { class: 'awaits' },
          state('yours', 'Before it can work'),
          h(
            'ul',
            { class: 'bullets' },
            a.problems.map((p) => h('li', {}, p)),
          ),
        )
      : '',
    line(
      a.on ? 'It is on' : 'It is off',
      `${placeOf(a)}. ${does(a)}.`,
      toggle(`${a.name} is on`, a.on, () => turn(a)),
    ),
    wrongAt(`agent ${a.id}`),
    h(
      'dl',
      { class: 'facts' },
      h('dt', {}, 'It asks'),
      h('dd', {}, a.core ? `Your colleagues in ${channelName(a.app, a.core)}` : 'You, on this page'),
      h('dt', {}, 'It may read'),
      h(
        'dd',
        {},
        a.sources.length
          ? a.sources
              .map((s) =>
                s.project ? [s.project, s.sub].filter(Boolean).join('/') : (s.name ?? s.path ?? '').split('/').pop(),
              )
              .join(', ')
          : 'Nothing yet',
      ),
    ),
    a.counted ? h('p', { class: 'quiet small' }, a.counted) : '',
    a.advice ? h('p', {}, a.advice) : '',
    trying(a),
    part(
      'Learned from your colleagues',
      null,
      notYet(learned, 'Reading what it learned') ??
        (learned.data.length
          ? h('ul', { class: 'rows' }, learned.data.map(answer))
          : h(
              'p',
              { class: 'quiet' },
              'Nothing yet. When your colleagues answer in their own words or correct a draft, it is kept here and used for the next question like it.',
            )),
    ),
    asked.length ? part('Asked lately', null, h('ul', { class: 'rows' }, asked.map(recent))) : '',
  ];
}
export const agentAddress = (a) => address('channel-agents', { of: a.id });
