// The questions of a channel agent: those that wait for a decision, and what became of the others.
import { h } from '../../../parts/element.js';
import { when } from '../../../parts/words.js';
import { button, plainButton, submit } from '../../../parts/button.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { field, form } from '../../../parts/field.js';
import { api } from '../../../app/server.js';
import { wrongAt } from '../page.js';
import { desk, load, quotes, send } from './data.js';

const STATES = {
  queued: 'Starting',
  running: 'Looking it up',
  posted: 'Answered',
  chatter: 'Not a question',
  sorted: 'Your colleagues were told',
  failed: 'Not posted',
  dropped: 'Not answered',
  handled: 'Answered by your colleagues',
  gave_up: 'Nobody decided in time',
  skipped: 'Over the limit',
  waiting: 'Waits for you',
};

export function waiting(q) {
  const key = `question ${q.id}`;
  const short = q.text.slice(0, 60);
  const agent = desk.data.agents.find((a) => a.id === q.agent);
  const own = h('textarea', { rows: 4, dir: 'auto', 'data-key': key }, q.draft);
  const fix = h('input', {
    autocomplete: 'off',
    dir: 'auto',
    'data-key': `fix ${q.id}`,
    placeholder: 'Shorter, and name the price…',
  });
  const decide = (word, text) => send(key, `/api/desk/questions/${q.id}`, { do: word, text });
  return h(
    'li',
    { class: 'awaits' },
    h(
      'p',
      { class: 'quiet small' },
      `${agent?.name ?? 'A channel agent'} was asked${q.who ? ` by ${q.who}` : ''}, `,
      when(q.at),
    ),
    h('p', { class: 'asked', dir: 'auto' }, q.text),
    h('p', {}, q.why),
    field(q.draft ? 'Its draft. Change it as you like.' : 'Your answer', own),
    q.internal
      ? h(
          'p',
          { class: 'quiet small' },
          'It could read files that are not public while it wrote this. Check that nothing of them is in it.',
        )
      : '',
    q.note ? h('p', { class: 'quiet small' }, `Note: ${q.note}`) : '',
    wrongAt(key),
    h(
      'div',
      { class: 'acts' },
      button(
        'Post the answer',
        () => (q.draft && own.value.trim() === q.draft.trim() ? decide('send') : decide('say', own.value)),
        { 'aria-label': `Post the answer to: ${short}` },
      ),
      plainButton('Do not answer', () => decide('drop'), { 'aria-label': `Do not answer: ${short}` }),
    ),
    h(
      'details',
      { class: 'more', 'data-key': `more ${q.id}` },
      h('summary', {}, q.sources.length ? 'Where it looked, and writing it again' : 'Let it write again'),
      h(
        'div',
        { class: 'stacked' },
        q.sources.length ? quotes(q.sources) : '',
        h(
          'div',
          { class: 'pair' },
          field('What to change', fix),
          button('Write it again', () => decide('fix', fix.value)),
        ),
      ),
    ),
  );
}

// A dialog that decides about one question.
const decided = (q, word, text) => async () => {
  const { note } = await api(`/api/desk/questions/${q.id}`, { do: word, text: text.value });
  if (note) throw new Error(note);
  close();
  await load();
};

function correct(q) {
  const text = h('textarea', { rows: 6, name: 'text', dir: 'auto' });
  const go = submit('Take the answer back');
  text.addEventListener('input', () => {
    go.textContent = text.value.trim() ? 'Correct the answer' : 'Take the answer back';
  });
  dialog(
    'Correct the answer',
    form(
      decided(q, 'wrong', text),
      h('div', { class: 'quoted' }, h('p', { class: 'asked', dir: 'auto' }, q.text), h('p', { dir: 'auto' }, q.answer)),
      h('p', {}, 'The answer is changed where it stands in the channel, and the person who asked is told.'),
      field('The right answer', text, 'Leave it empty to only take the answer back. Your colleagues are then asked.'),
      h('div', { class: 'acts' }, cancel(), go),
    ),
  );
}
function answer(q) {
  const text = h('textarea', { rows: 6, name: 'text', required: true, dir: 'auto' });
  dialog(
    'Answer the question',
    form(
      decided(q, 'say', text),
      h('p', { class: 'quoted asked', dir: 'auto' }, q.text),
      field('Your answer', text, 'It is posted in the channel and kept for the next time.'),
      h('div', { class: 'acts' }, cancel(), submit('Post answer')),
    ),
  );
}

export function recent(q) {
  const state =
    q.state === 'posted' && q.why
      ? q.why.replace(/\.$/, '').replace(/^you\b/, 'You')
      : `${STATES[q.state] ?? q.state}${q.why && ['failed', 'skipped', 'sorted'].includes(q.state) ? `. ${q.why}` : ''}`;
  return h(
    'li',
    {},
    h(
      'div',
      { class: 'r bare' },
      h(
        'span',
        { class: 'what' },
        h('b', { class: 'two', dir: 'auto' }, q.text),
        q.answer ? h('small', { class: 'two', dir: 'auto' }, q.answer) : '',
        h('small', {}, `${state}, `, when(q.at)),
      ),
      q.state === 'posted' && q.correctable
        ? plainButton('Correct', () => correct(q), {
            class: 'low',
            'aria-label': `Correct the answer to: ${q.text.slice(0, 60)}`,
          })
        : q.state === 'gave_up'
          ? button('Answer', () => answer(q), { class: 'low', 'aria-label': `Answer: ${q.text.slice(0, 60)}` })
          : '',
    ),
  );
}
