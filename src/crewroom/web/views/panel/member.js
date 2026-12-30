// The panel of one member: what they do now, what they did before, and how to go on with them in a terminal.
import { h } from '../../parts/element.js';
import { button, copyButton } from '../../parts/button.js';
import { label, ticking, when } from '../../parts/words.js';
import { face } from '../../parts/face.js';
import { update as refill } from '../../parts/text.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { active, homeOf, seatOf, stepsOf } from '../conversation/talk.js';
import { own, stepList, summary } from '../conversation/steps.js';
import { Writing } from '../conversation/writing.js';
import { stop } from '../head.js';
import { fileContext } from './viewer.js';

export function memberPanel(roomId, name) {
  const draw = (box) => {
    const room = homeOf(roomId);
    const seat = room && seatOf(room, name);
    if (!seat) return box.replaceChildren(h('p', { class: 'quiet small' }, 'This member is not here any more.'));
    if (!box.built) {
      box.built = { head: h('div', { class: 'member-head' }), turns: h('div', { class: 'turns' }), foot: h('div', {}) };
      box.replaceChildren(box.built.head, box.built.turns, box.built.foot);
    }
    const { head, turns, foot } = box.built;
    const mine = room.turns.filter((t) => t.seat === name);
    const last = mine.at(-1);
    const run = active(room);
    const sign = JSON.stringify([last?.state, last?.model, seat]);
    if (head.dataset.sign !== sign) {
      head.dataset.sign = sign;
      head.replaceChildren(face(seat.name, 'big'),
        h('div', {}, h('strong', {}, label(seat.name)), h('p', { class: 'quiet small' }, [label(seat.harness), last?.model ?? seat.model, seat.effort && `${seat.effort} effort`, seat.write ? 'may change files' : 'reads only'].filter(Boolean).join(' · ')), seat.role ? h('p', { class: 'quiet small' }, seat.role) : ''),
        run && last?.state === 'running' && room.seats.length === 1 ? button('Stop', () => stop(roomId, run.id), { class: 'low' }) : '');
      foot.replaceChildren(seat.resume ? h('section', {}, h('h3', {}, 'Go on in a terminal'), h('p', { class: 'quiet small' }, `This is an ordinary ${label(seat.harness)} session of yours. This command opens it:`), h('div', { class: 'command' }, h('code', {}, seat.resume), copyButton(seat.resume))) : '');
    }
    const kept = new Map([...turns.children].map((el) => [el.dataset.turn, el]));
    const shown = mine.slice(-12).reverse().map((t) => {
      let el = kept.get(String(t.id));
      if (!el) {
        el = h('section', { 'data-turn': t.id }, h('h3', {}), h('ol', { class: 'steps' }), h('div', { class: 'prose' }));
        el.writing = new Writing(el.lastElementChild);
      }
      const [title, list] = el.children;
      const steps = stepsOf(room, t.id);
      const live = t.state === 'running';
      const sign = `${t.state}${steps.length}`;
      if (title.dataset.sign !== sign) {
        title.dataset.sign = sign;
        title.replaceChildren(live ? 'Now' : t.started ? when(t.started) : 'Waiting', h('span', { class: 'quiet small' }, live ? ticking(t.started) : steps.length ? summary(steps, t) : { queued: 'starts soon', done: 'answered without steps', interrupted: 'stopped to hear you' }[t.state] ?? t.state));
      }
      stepList(list, own(steps), room);
      const answer = live ? room.live?.[t.id]?.text ?? '' : room.messages.findLast((m) => m.turn === t.id && m.kind === 'answer')?.text ?? '';
      if (live) el.writing.set(answer);
      else if (el.dataset.answer !== String(answer.length)) { el.dataset.answer = answer.length; clearInterval(el.writing.timer); el.lastElementChild.hidden = !answer; refill(el.lastElementChild, answer, { ...fileContext(roomId, [], { root: room.room.cwd }), live: false }); }
      return el;
    });
    if (shown.length !== turns.children.length || shown.some((el, i) => turns.children[i] !== el)) turns.replaceChildren(...shown);
    if (!mine.length) turns.replaceChildren(h('p', { class: 'quiet small' }, 'Has not begun yet.'));
  };
  hooks.showPanel({ id: panelId('member', roomId, name), title: label(name), draw, update: draw });
}

hooks.panels.member = memberPanel;
