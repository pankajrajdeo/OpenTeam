// What stands where the messages will be: a new conversation, one that is being read, one that could not be read.
import { $, h } from '../../parts/element.js';
import { button, plainButton } from '../../parts/button.js';
import { label } from '../../parts/words.js';
import { face } from '../../parts/face.js';
import { badNote, bones, failed } from '../../parts/notice.js';
import { app, named, ready } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { mention, setting, write } from './compose.js';
import { people } from './talk.js';

const quiet = (words, text) => plainButton(words, () => write(text), { class: 'low' });

function fresh() {
  const project = setting().project?.name ?? '';
  const [a, b] = [...named().map((m) => m.name), ...ready()];
  const sick = Object.entries(app.me?.harnesses ?? {}).filter(([, s]) => !s.ok);
  return h('div', { class: 'lead-in' },
    h('h2', {}, 'What should we work on?'),
    h('p', {}, 'Write to the crew, and it decides who does what. Pick someone to ask them directly.'),
    app.stateError && !app.me ? failed(app.stateError, () => hooks.reload()) : '',
    !app.me && !app.stateError ? bones('Loading the crew', 4) : '',
    app.me && !ready().length ? badNote(`No program that works for you is ready. ${sick.map(([n, s]) => `${label(n)}: ${s.reason ?? 'not found'}`).join('. ')}`) : '',
    h('div', { class: 'people' }, (app.me ? people() : []).map((p) => h('button', { type: 'button', onclick: () => mention(p.name) }, face(p.name), h('span', {}, h('b', {}, label(p.name)), h('small', {}, p.about))))),
    a ? h('div', { class: 'starts' }, h('h3', {}, 'For example'),
      quiet('Find what to repair first', `Look through ${project || 'the project'} and tell me what you would repair first, and why. Check each other’s claims.`),
      b ? quiet(`Ask ${label(a)} and ${label(b)} the same question`, `@${a} @${b} Each of you, explain how this project fits together. Then I compare.`) : '',
      quiet('Review the latest changes', 'Review the latest changes. Report only problems that you can show with a file and a line.')) : '');
}

// Drawn again only when something in it changed.
let sign = '';
export function drawStart() {
  const box = $('status');
  const lost = app.id && app.talkError && !app.talk;
  const now = JSON.stringify([app.id ?? '', !!app.talk, app.talkError?.message, app.sending.has(''), !app.id && [people(), !!app.me, app.stateError?.message, setting().project?.name]]);
  if (now === sign) return;
  sign = now;
  if (lost) {
    const gone = app.talkError.status === 404;
    return box.replaceChildren(h('div', { class: 'lead-in' }, h('h2', {}, gone ? 'This conversation is not here' : 'This conversation could not be opened'),
      h('p', {}, gone ? 'It was deleted, or the link is wrong.' : app.talkError.message), h('div', { class: 'acts' }, gone ? h('a', { class: 'b', href: '#new' }, 'New conversation') : button('Try again', () => hooks.refresh()))));
  }
  if (app.id && !app.talk) return box.replaceChildren(h('div', { class: 'lead-in' }, bones('Loading the conversation', 6)));
  if (app.id) return box.replaceChildren(app.talkError ? failed(app.talkError, () => hooks.refresh()) : '');
  return box.replaceChildren(app.sending.has('') ? '' : fresh());
}
