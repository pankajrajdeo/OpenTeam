// A turn at work, at the end of the conversation: one quiet line with who, what and how long, which opens to the plan and the
// steps, and below it the answer while it is written.
import { h, icon } from '../../parts/element.js';
import { linkButton } from '../../parts/button.js';
import { count, label, ticking } from '../../parts/words.js';
import { face } from '../../parts/face.js';
import { unfold } from '../../parts/move.js';
import { ring } from '../../parts/state.js';
import { app } from '../../app/state.js';
import { homeOf, stepsOf } from './talk.js';
import { doing, own, planView, stepList } from './steps.js';
import { Writing } from './writing.js';
import { memberPanel } from '../panel/member.js';
import { fileContext } from '../panel/viewer.js';

const LAST = 5; // steps in sight; those before them are one press away

// `says`: the one line for a turn whose text is not shown while it is written, because it goes through what was said before.
export function liveTurn(room, turn, says = '') {
  const see = () => memberPanel(room.room.id, turn.seat);
  const earlier = linkButton('', see, { class: 'earlier' });
  const list = h('ol', { class: 'steps' });
  const box = h('div', { class: 'at-it', id: `at${turn.id}` }, earlier, list);
  const text = h('div', { class: 'prose', hidden: true });
  const writing = new Writing(text, fileContext(room.room.id, [], { root: room.room.cwd }));
  const sign = h('span', { class: 'sign', 'aria-hidden': 'true' });
  const word = h('span', { class: 'cut', dir: 'auto' });
  const more = icon('right', 's');
  let agents = false;
  // Closed to begin with; with sub-agents it begins open, because their threads are reached there.
  const isOpen = () => app.open.has(`at${turn.id}`) || (agents && !app.open.has(`shut${turn.id}`));
  const line = h(
    'button',
    {
      type: 'button',
      class: 'now-line',
      'aria-controls': box.id,
      onclick: () => {
        const open = !isOpen();
        app.open.delete(`${open ? 'shut' : 'at'}${turn.id}`);
        app.open.add(`${open ? 'at' : 'shut'}${turn.id}`);
        update();
      },
    },
    sign,
    word,
    ticking(turn.started ?? Date.now() / 1000),
    more,
  );
  const el = h(
    'li',
    { class: `msg live${says ? ' checks' : ''}` },
    face(turn.seat),
    h(
      'header',
      {},
      h(
        'button',
        { type: 'button', class: 'who cut', title: `See the work of ${label(turn.seat)}`, onclick: see },
        label(turn.seat),
      ),
    ),
    h('div', { class: 'body' }, line, box, text),
  );
  let plan = null;
  const update = () => {
    const home = homeOf(room.room.id) ?? room;
    const steps = own(stepsOf(home, turn.id));
    const planned = steps.findLast((s) => s.kind === 'plan' && s.items);
    const rest = steps.filter(
      (s) => s !== planned && !(s.kind === 'think' && s.state === 'done' && s !== steps.at(-1)),
    );
    const made = planned ? JSON.stringify(planned.items) : '';
    if (made !== (plan?.made ?? '')) {
      const old = plan;
      plan = planned ? Object.assign(planView(planned.items), { made }) : null;
      if (!old) earlier.before(plan);
      else if (plan) old.replaceWith(plan);
      else old.remove();
    }
    stepList(list, rest.slice(-LAST), home);
    list.hidden = !rest.length;
    earlier.hidden = rest.length <= LAST;
    earlier.textContent = `${count(rest.length - LAST, 'earlier step')}`;
    if (!says) writing.set(home.live?.[turn.id]?.text ?? '');
    agents = steps.some((s) => s.kind === 'agent');
    const some = !!(plan || rest.length);
    const open = some && isOpen();
    unfold(box, open);
    line.disabled = !some;
    more.classList.toggle('none', !some);
    if (some) line.setAttribute('aria-expanded', String(open));
    else line.removeAttribute('aria-expanded');
    const waits = (home.approvals ?? []).some((a) => a.turn === turn.id && a.state === 'pending');
    const running = steps.findLast((s) => s.state === 'running' && s.kind !== 'think' && s.kind !== 'plan');
    const now = waits
      ? 'Waits for you'
      : says
        ? says
        : writing.text
          ? 'Writes the answer'
          : running
            ? doing(running)
            : steps.length
              ? 'Works'
              : 'Thinks';
    if (word.textContent !== now) word.textContent = now;
    if (sign.dataset.waits !== String(waits)) {
      sign.dataset.waits = String(waits);
      sign.replaceChildren(waits ? '' : ring());
    }
  };
  update();
  return { el, update };
}
