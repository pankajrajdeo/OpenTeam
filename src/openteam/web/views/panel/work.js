// Who is at work now in this conversation, what each one does, and how to stop it. The overview lists these rows.
import { h, icon } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { face } from '../../parts/face.js';
import { ticking, visible, who, capital } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { active, approvals, phase, stepsOf } from '../conversation/talk.js';
import { WORKS, own } from '../conversation/steps.js';
import { stop } from '../head.js';
import { memberPanel } from './member.js';
import { panelId } from '../../app/address.js';
import { todo } from './todo.js';
import { crew } from './team.js';

const small = matchMedia('(max-width: 860px)');

// To the card over the message box, where the answer is given.
export function toAsks() {
  if (small.matches) hooks.closePanel();
  setTimeout(
    () => (document.querySelector('#asks h2') ?? document.getElementById('text')).focus(),
    small.matches ? 60 : 0,
  );
}

// In one line: the task, else the last step, else the phase of the group.
function doing(one) {
  const task = todo().tasks.find((t) => t.who === one.name && t.state === 'doing');
  if (task) return task.title;
  const { t, r } = one.now;
  const step = own(stepsOf(r, t.id)).findLast((s) => s.state === 'running');
  if (step && WORKS[step.kind]) return step.says ?? `${WORKS[step.kind]} ${visible(step.title)}`;
  return capital(phase(active(r)) ?? 'working');
}

// Stopping one member of a group that plans, works or repairs ends the work of the others too, and the button says so.
function stopping(one) {
  const { r } = one.now;
  const run = active(r);
  if (!run) return '';
  const alone = r.seats.length === 1 || one.name === 'crew';
  const whole = !alone && ['plan', 'work', 'repair'].includes(run.team?.phase);
  return iconButton(
    'stop',
    whole ? 'Stop the work of the group' : `Stop ${who(one.name)}`,
    () => stop(r.room.id, run.id, alone || whole ? undefined : one.name),
    { class: 'ov-stop' },
  );
}

export const atWork = () => crew().filter((one) => one.now);

export function workRow(one) {
  const ask = approvals().find((a) => one.turns.some(({ t }) => t.id === a.turn));
  const words = ask ? 'Waits for your yes or no' : doing(one);
  const name = who(one.name, 'Team');
  const open = () => (ask ? toAsks() : memberPanel(one.now.r.room.id, one.name));
  return {
    key: `work ${one.name}`,
    sign: `${one.now.t.id}${words}${face(one.name).className}${ask ? 'ask' : ''}`,
    make: () =>
      h(
        'div',
        { class: 'ov-item' },
        h(
          'button',
          {
            type: 'button',
            class: `ov-row${ask ? ' yours' : ''}`,
            onclick: open,
            'data-open': ask ? null : panelId('member', one.now.r.room.id, one.name),
          },
          face(one.name, 'tiny'),
          h('b', {}, name),
          h('span', { class: 'ov-say', title: words, dir: 'auto' }, ask ? icon('hand', 's') : '', words),
          ask ? '' : ticking(one.now.t.started),
        ),
        stopping(one),
      ),
  };
}
