// "Getting started", under the box of the first conversations: three things that the page knows to be so or not. It goes when all
// are done, or when the person puts it away; the browser remembers that.
import { $, h, icon } from '../../parts/element.js';
import { button, iconButton } from '../../parts/button.js';
import { app, ready } from '../../app/state.js';
import { store } from '../../app/store.js';
import { hooks } from '../../app/hooks.js';
import { addProject } from '../project/projects.js';
import { talks } from '../talks.js';
import { signedOut } from './first.js';
import { setting } from './compose.js';

const steps = () => [
  { words: 'Sign in to an agent', done: ready().some((n) => !signedOut(n)), act: () => h('a', { class: 'b low', href: '#settings=usage' }, 'Sign in') },
  { words: 'Choose a project', done: !!setting().project, act: () => button('Add a project', () => addProject((name) => { hooks.choose(name); hooks.redraw(); }), { class: 'low' }) },
  { words: 'Send a first message', done: talks().length > 0, act: () => button('Write', () => $('text').focus(), { class: 'low', 'aria-label': 'Write a first message' }) },
];

// null when the card is not there. Otherwise which steps are done.
export function started() {
  if (!app.me || app.me.device || !app.rooms || store.get('started')) return null;
  const done = steps().map((s) => s.done);
  if (done.every(Boolean)) { store.set('started', 'done'); return null; }
  return done;
}

export function startedCard(redraw) {
  const all = steps();
  const put = () => { store.set('started', 'hidden'); redraw(); $('text').focus(); };
  return h('section', { class: 'getting', 'aria-labelledby': 'getting-title' },
    h('header', {}, h('h3', { id: 'getting-title' }, 'Getting started'), h('span', { class: 'quiet num' }, `${all.filter((s) => s.done).length} of ${all.length}`),
      iconButton('close', 'Hide “Getting started”', put, { class: 'low' })),
    h('ul', {}, all.map((s) => h('li', { class: s.done ? 'done' : null }, icon(s.done ? 'done' : 'todo', 's'), h('span', {}, s.words, s.done ? h('span', { class: 'sr' }, ', done') : ''), s.done ? '' : s.act()))));
}
