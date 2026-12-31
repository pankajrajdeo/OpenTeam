// What a new person does first, where the list of conversations will be. Each step is ticked by what is so. Gone for good
// with the first conversation.
import { h, icon } from '../../parts/element.js';
import { linkButton } from '../../parts/button.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';
import { addProject } from '../project/add.js';
import { answered, connects, look } from './first.js';
import { choose } from './compose.js';

const BEGAN = 'openteam.began';

const step = (done, words, at) =>
  h(
    'li',
    { class: done ? 'done' : '' },
    h('span', { class: 'mark', 'aria-hidden': 'true' }, done ? icon('done', 's') : ''),
    h('span', {}, done ? h('span', { class: 'sr' }, 'Done: ') : '', done || !at ? words : at),
  );

// null when the person has had conversations, or while it is not yet known what is so.
export function firstSteps() {
  if (app.rooms?.length || app.archived?.length) store.set(BEGAN, '1');
  if (store.get(BEGAN) || !app.me || !app.rooms || !app.archived) return null;
  look(); // whether an AI is signed in: the first step is ticked when it is known
  const phone = !!app.me.device; // signing in and choosing a folder happen on the computer
  const words = ['Sign in to an agent', 'Choose a folder', 'Say what your team should do'];
  return h(
    'div',
    { class: 'to-begin' },
    h('h2', { id: 'to-begin' }, 'To begin'),
    h(
      'ol',
      { 'aria-labelledby': 'to-begin' },
      step(answered() && !connects(), words[0], !phone && h('a', { href: '#settings=programs' }, words[0])),
      step(
        !!app.me.projects.length,
        words[1],
        !phone &&
          linkButton(words[1], () =>
            addProject((name) => {
              choose({ project: name });
              location.hash = '#new';
            }),
          ),
      ),
      step(false, words[2], h('a', { href: '#new' }, words[2])),
    ),
  );
}
