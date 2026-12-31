// The panel of one sub-agent: its task, what it does now, and what it reported.
import { blank } from './blank.js';
import { h, icon } from '../../parts/element.js';
import { linkButton } from '../../parts/button.js';
import { compact, label, lasted, ticking } from '../../parts/words.js';
import { markdown } from '../../parts/text.js';
import { hooks } from '../../app/hooks.js';
import { panelId } from '../../app/address.js';
import { api } from '../../app/server.js';
import { homeOf, stepsOf } from '../conversation/talk.js';
import { ENDED, engineOf, kidsOf, stepList } from '../conversation/steps.js';
import { memberPanel } from './member.js';

function threadPanel(roomId, turnId, key) {
  const find = () => {
    const room = homeOf(roomId);
    const all = room ? stepsOf(room, turnId) : [];
    return { room, all, step: all.find((s) => s.key === key) };
  };
  const draw = (box) => {
    const { room, all, step } = find();
    if (!step)
      return box.replaceChildren(
        blank('agent', 'This sub-agent is not here any more', 'Open the overview to see who is at work.'),
      );
    if (!box.built) {
      box.built = {
        path: h('nav', { class: 'path-of', 'aria-label': 'Where this sub-agent belongs' }),
        about: h('p', { class: 'quiet small' }),
        failure: h('p', { class: 'error', role: 'alert', hidden: true }),
        task: h('div', {}),
        list: h('ol', { class: 'steps' }),
        answer: h('div', { class: 'prose' }),
      };
      box.replaceChildren(...Object.values(box.built));
    }
    const { path, about, failure, task, list, answer } = box.built;
    if (!path.childElementCount) {
      const line = [];
      for (let s = step; s; s = all.find((x) => x.key === s.parent)) line.unshift(s);
      path.replaceChildren(
        linkButton(label(step.seat), () => memberPanel(roomId, step.seat)),
        ...line
          .slice(0, -1)
          .flatMap((s) => [icon('right'), linkButton(s.title, () => threadPanel(roomId, turnId, s.key))]),
      );
    }
    const running = step.state === 'running';
    about.replaceChildren(
      [
        running ? 'Works now' : (ENDED[step.state] ?? 'Done'),
        engineOf(step),
        step.tokens && `${compact.format(step.tokens)} tokens`,
      ]
        .filter(Boolean)
        .join(', '),
      running ? h('span', {}, ', ', ticking(step.started)) : step.ended ? `, ${lasted(step.started, step.ended)}` : '',
    );
    stepList(list, kidsOf(step, all), room);
    if (box.at !== `${step.state}${step.more}`) {
      box.at = `${step.state}${step.more}`;
      api(`/api/steps/${step.id}`)
        .then(({ detail }) => {
          failure.hidden = true;
          task.replaceChildren(
            detail.task
              ? h(
                  'details',
                  {
                    class: 'task',
                    ...(task.querySelector('details[open]') || !task.childElementCount ? { open: true } : {}),
                  },
                  h('summary', {}, 'Its task'),
                  h('div', { class: 'prose' }, markdown(detail.task)),
                )
              : '',
          );
          answer.replaceChildren(
            ...(detail.report ? [h('h3', {}, 'What it reported'), ...markdown(detail.report)] : []),
          );
        })
        .catch((error) => {
          failure.textContent = error.message;
          failure.hidden = false;
        });
    }
  };
  const { step } = find();
  hooks.showPanel({
    id: panelId('thread', roomId, turnId, key),
    title: step?.title ?? 'Sub-agent',
    tab: 'team',
    under: true,
    up: () => memberPanel(roomId, step?.seat ?? homeOf(roomId)?.seats[0]?.name),
    draw,
    update: draw,
  });
}

hooks.panels.thread = (room, turn, key) => threadPanel(room, Number(turn), key);
