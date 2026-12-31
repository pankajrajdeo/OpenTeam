// How a tool server was when it was last asked, as a sign and words.
import { h } from '../../../parts/element.js';
import { when } from '../../../parts/words.js';
import { state } from '../../../parts/state.js';

export const health = (t) =>
  t.state === 'works'
    ? state('done', 'Works')
    : t.state === 'sign_in'
      ? state('yours', t.signed === 'again' ? 'The sign-in has ended. Sign in again.' : 'You have to sign in')
      : t.state === 'silent'
        ? state('failed', h('span', {}, 'Does not answer since ', when(t.since)))
        : state('next', 'Not tried yet');
