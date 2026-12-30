// What waits for the person in this conversation, in one card over the message box: first what needs a yes, then questions.
import { $, h, icon } from '../../parts/element.js';
import { unread } from '../../parts/button.js';
import { label } from '../../parts/words.js';
import { markdown } from '../../parts/text.js';
import { fileContext } from '../panel/viewer.js';
import { announce } from '../notices.js';
import { approvalCard } from './approval.js';
import { send } from './compose.js';
import { approvals, questions } from './talk.js';

function questionCard(q, many) {
  const early = unread();
  return h('section', { class: 'yours-card', 'aria-labelledby': 'asks-title' },
    h('header', {}, icon('hand'), h('h2', { id: 'asks-title', tabindex: '-1' }, `${label(q.sender)} needs your answer`), h('span', { class: 'small num' }, many > 1 ? `1 of ${many}` : '')),
    h('div', { class: 'inner' }, h('div', { class: 'prose', dir: 'auto' }, markdown(q.text, fileContext(q.room.room.id, q.files, { root: q.room.room.cwd }))),
      q.options?.length ? h('div', { class: 'answers' }, q.options.map((o) => h('button', { type: 'button', class: 'answer', dir: 'auto', onclick: (e) => { if (!early(e)) send(o); } }, o))) : ''));
}

export function drawAsks() {
  const box = $('asks');
  const [ask] = approvals();
  const [question] = questions();
  const many = ask ? approvals().length : questions().length;
  const id = ask ? `a${ask.id}` : question ? `q${question.seq}` : '';
  box.hidden = !id;
  if ((box.dataset.id ?? '') !== id) {
    box.dataset.id = id;
    const held = box.contains(document.activeElement);
    box.replaceChildren(ask ? approvalCard(ask, many) : question ? questionCard(question, many) : '');
    if (id) announce(ask ? `${label(ask.seat)} waits for your yes or no.` : `${label(question.sender)} needs your answer.`);
    // What was answered has gone: the focus is on what came in its place, never on a button of it.
    if (held) (box.querySelector('h2') ?? $('text')).focus({ preventScroll: true });
  } else if (many > 1) box.querySelector('header .num').textContent = `1 of ${many}`;
}
