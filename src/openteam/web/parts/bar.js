// One task as a strip: doing, done, waits (for another one), next (nothing stands in its way) or yours. A state is a sign and a word, never the colour alone.
import { h, icon } from './element.js';
import { ring } from './state.js';

const SIGNS = {
  doing: ring,
  done: () => icon('done'),
  waits: () => icon('after'),
  yours: () => icon('hand'),
  failed: () => icon('warn'),
  stopped: () => icon('stop'),
  next: () => icon('todo'),
};
const SAYS = {
  doing: 'Being done: ',
  done: 'Done: ',
  waits: 'Waits: ',
  yours: 'Waits for you: ',
  failed: 'Failed: ',
  stopped: 'Stopped: ',
  next: 'Not begun: ',
};

// `end` stands at the right, such as the time it takes. With `act` the strip is a button.
export const bar = (kind, title, about = '', end = '', act = null) =>
  h(
    act ? 'button' : 'div',
    { ...(act && { type: 'button', onclick: act }), class: `taskbar ${kind}` },
    h('span', { class: 'sr' }, SAYS[kind] ?? ''),
    SIGNS[kind]?.() ?? '',
    h('span', { class: 'what' }, h('b', { dir: 'auto' }, title), about ? h('small', {}, about) : ''),
    end,
  );
