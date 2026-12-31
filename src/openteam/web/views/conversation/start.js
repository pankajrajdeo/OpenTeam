// What stands where the messages will be: a new conversation, one that is being read, one that could not be read.
import { $, h } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { bones, failed } from '../../parts/notice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { connects } from './first.js';
import { projectNow } from './compose.js';
import { earlierHref } from '../project/past.js';

function fresh() {
  return h(
    'div',
    { class: 'lead-in new' },
    h(
      'h2',
      {},
      connects()
        ? app.me.device
          ? 'Connect an AI on your computer'
          : 'Which of these do you pay for?'
        : 'What should your team do?',
    ),
    app.stateError && !app.me ? failed(app.stateError, () => hooks.reload()) : '',
    app.me && !app.me.device && !connects()
      ? h(
          'p',
          {},
          h(
            'a',
            {
              href: '#earlier',
              // the sessions of the project that is chosen for the new conversation come first; "Show all" is beside them
              onclick: (e) => {
                e.preventDefault();
                location.hash = earlierHref(null, { q: '', project: projectNow() });
              },
            },
            'Continue a session you began in a terminal',
          ),
        )
      : '',
  );
}

// The question and the box stand in the middle of a new conversation. A class says so: Safari does not notice when a rule
// with :has() no longer counts because a view was hidden.
export function drawStart() {
  drawWords();
  // Nobody could read a message yet. One that is written already stays in sight.
  $('main').classList.toggle('connects', !app.id && connects() && !$('text').value.trim());
  $('main').classList.toggle('begins', !$('scroll').hidden && !!$('status').querySelector('.lead-in.new'));
}

// Drawn again only when something in it changed.
let sign = '';
function drawWords() {
  const box = $('status');
  const lost = app.id && app.talkError && !app.talk;
  const now = JSON.stringify([
    app.id ?? '',
    !!app.talk,
    app.talkError?.message,
    app.sending.has(''),
    !app.id && [!!app.me, connects(), app.stateError?.message],
  ]);
  if (now === sign) return;
  sign = now;
  if (lost) {
    const gone = app.talkError.status === 404;
    return box.replaceChildren(
      h(
        'div',
        { class: 'lead-in' },
        h('h2', {}, gone ? 'This conversation is not here' : 'This conversation could not be opened'),
        h('p', {}, gone ? 'It was deleted, or the link is wrong.' : app.talkError.message),
        h(
          'div',
          { class: 'acts' },
          gone ? h('a', { class: 'b', href: '#new' }, 'New conversation') : button('Try again', () => hooks.refresh()),
        ),
      ),
    );
  }
  if (app.id && !app.talk)
    return box.replaceChildren(h('div', { class: 'lead-in' }, bones('Loading the conversation', 6)));
  if (app.id) return box.replaceChildren(app.talkError ? failed(app.talkError, () => hooks.refresh()) : '');
  return box.replaceChildren(app.sending.has('') ? '' : fresh());
}
