// Settings > Channel agents: who answers other people in a channel, and what waits for a decision.
import { h } from '../../../parts/element.js';
import { mainButton } from '../../../parts/button.js';
import { toggle } from '../../../parts/choice.js';
import { empty } from '../../../parts/notice.js';
import { row, rows } from '../../../parts/row.js';
import { beta, betaNote } from '../../../parts/beta.js';
import { app } from '../../../app/state.js';
import { backTo, go, notYet, only, part, titled, wrongAt } from '../page.js';
import { agentAddress, does, drawAgent, placeOf, readLearned, standing, turn } from './agent.js';
import { desk, load } from './data.js';
import { agentForm } from './form.js';
import { waiting } from './questions.js';
import { unwritten } from './unwritten.js';

const known = (id) => desk.data?.agents.find((a) => String(a.id) === id);
export const title = (at) => (at.do === 'new' ? 'New channel agent' : (known(at.of)?.name ?? 'Channel agents'));
export function enter(at) {
  if (app.me.device) return;
  load();
  if (at.of && !at.do) readLearned(at.of);
}
export const tick = (at) => {
  if (!app.me.device && !['new', 'change'].includes(at.do)) load();
}; // a question that arrives, a trial that ends

const one = (a) => {
  const el = row({
    title: h('a', { class: 'open', href: agentAddress(a) }, a.name),
    about: [h('span', {}, `${placeOf(a)}. ${does(a)}.`), standing(a)],
    end: a.on || !a.problems.length ? toggle(`${a.name} is on`, a.on, () => turn(a)) : '',
  });
  el.append(wrongAt(`agent ${a.id}`));
  return el;
};

export function draw(at) {
  if (app.me.device) return [titled('Channel agents'), only('Channel agents are set up')];
  const { data } = desk;
  const head = [
    backTo('chat', 'Phone and chat apps'),
    titled(
      ['Channel agents', beta()],
      data?.agents.length ? mainButton('New channel agent', () => go('channel-agents', { do: 'new' })) : '',
    ),
    betaNote('A channel agent'),
  ];
  const waits = notYet(desk, 'Loading the channel agents');
  if (waits) return [head, waits];
  if (at.do === 'new') return [agentForm(null)];
  if (at.of) {
    const a = known(at.of);
    if (!a)
      return [
        backTo('channel-agents', 'Channel agents'),
        titled('Channel agent'),
        h('p', {}, 'There is no channel agent here any more.'),
      ];
    return at.do === 'change' ? [agentForm(a)] : drawAgent(a);
  }
  return [
    head,
    h(
      'p',
      { class: 'quiet' },
      'A channel agent answers questions of other people in a channel, from the files you name. When it is not sure, it asks you or your colleagues, and it remembers what you say.',
    ),
    data.waiting.length ? part('Waits for you', null, h('ul', { class: 'rows' }, data.waiting.map(waiting))) : '',
    data.agents.length
      ? data.waiting.length
        ? part('Your channel agents', null, rows(data.agents.map(one)))
        : rows(data.agents.map(one))
      : empty(
          'No channel agent yet',
          'You need a chat app that is connected, a channel there, and the files with the answers.',
          mainButton('New channel agent', () => go('channel-agents', { do: 'new' })),
        ),
    data.gaps.length
      ? part(
          'Asked again and again, and not written down',
          null,
          h('p', { class: 'quiet' }, 'The files do not say it. Write it down once, and it is answered from there.'),
          h('ul', { class: 'rows' }, data.gaps.map(unwritten)),
        )
      : '',
  ];
}
