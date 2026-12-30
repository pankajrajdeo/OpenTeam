// A turn at work, at the end of the conversation: its plan, its last steps, and the answer while it is written.
import { h } from '../../parts/element.js';
import { linkButton } from '../../parts/button.js';
import { count, label, ticking } from '../../parts/words.js';
import { face } from '../../parts/face.js';
import { homeOf, stepsOf } from './talk.js';
import { own, planView, stepList } from './steps.js';
import { Writing } from './writing.js';
import { memberPanel } from '../panel/member.js';
import { fileContext } from '../panel/viewer.js';

const LAST = 5;          // steps in sight; those before them are one press away

export function liveTurn(room, turn) {
  const see = () => memberPanel(room.room.id, turn.seat);
  const earlier = linkButton('', see, { class: 'earlier' });
  const list = h('ol', { class: 'steps' });
  const text = h('div', { class: 'prose', hidden: true });
  const writing = new Writing(text, fileContext(room.room.id, [], { root: room.room.cwd }));
  const word = h('span', { class: 'about' });
  const el = h('li', { class: 'msg live' }, face(turn.seat),
    h('header', {}, h('button', { type: 'button', class: 'who cut', title: `See the work of ${label(turn.seat)}`, onclick: see }, label(turn.seat)), word, ticking(turn.started ?? Date.now() / 1000)),
    h('div', { class: 'body' }, earlier, list, text));
  let plan = null;
  const update = () => {
    const home = homeOf(room.room.id) ?? room;
    const steps = own(stepsOf(home, turn.id));
    const now = steps.findLast((s) => s.kind === 'plan' && s.items);
    const rest = steps.filter((s) => s !== now && !(s.kind === 'think' && s.state === 'done' && s !== steps.at(-1)));
    const sign = now ? JSON.stringify(now.items) : '';
    if (sign !== (plan?.sign ?? '')) {
      const old = plan;
      plan = now ? Object.assign(planView(now.items), { sign }) : null;
      if (!old) earlier.before(plan); else if (plan) old.replaceWith(plan); else old.remove();
    }
    stepList(list, rest.slice(-LAST), home);
    list.hidden = !rest.length;
    earlier.hidden = rest.length <= LAST;
    earlier.textContent = `${count(rest.length - LAST, 'earlier step')}`;
    writing.set(home.live?.[turn.id]?.text ?? '');
    const says = (home.approvals ?? []).some((a) => a.turn === turn.id && a.state === 'pending') ? 'waits for you' : writing.text ? 'writes' : steps.length ? 'works' : 'thinks';
    if (word.textContent !== says) word.textContent = says;
  };
  update();
  return { el, update };
}
