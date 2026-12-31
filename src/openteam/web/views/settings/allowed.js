// What was allowed for longer in one project: a command that begins with some words, or a tool, for the project or for one conversation. Each can be taken back.
import { h } from '../../parts/element.js';
import { plainButton } from '../../parts/button.js';
import { close, dialog } from '../../parts/dialog.js';
import { empty, failed } from '../../parts/notice.js';
import { row, rows } from '../../parts/row.js';
import { api } from '../../app/server.js';
import { announce } from '../notices.js';

const named = (text) => {
  const el = h('span', { class: 'mono' }, text);
  Object.assign(el.style, { color: 'inherit', fontWeight: '600' }); // the command is what the row is about
  return el;
};
const where = (a) =>
  a.scope === 'project'
    ? 'In every conversation in this project'
    : `In the conversation “${a.conversation ?? 'another one'}”`;

export function allowedHere(project) {
  const list = h('div', { 'aria-live': 'polite' }, h('p', { class: 'quiet', role: 'status' }, 'Loading…'));
  const draw = async () => {
    try {
      const { allowed } = await api(`/api/projects/${encodeURIComponent(project)}/allowed`);
      list.replaceChildren(
        allowed.length
          ? rows(
              ...allowed.map((a) =>
                row({
                  title: named(a.kind === 'command' ? `${a.words} …` : a.words),
                  about: `${where(a)}. Only while you alone write here.`,
                  end: plainButton(
                    'Take back',
                    async (e) => {
                      e.currentTarget.disabled = true;
                      try {
                        await api(`/api/allowed/${a.id}/remove`, {});
                        announce('Taken back. It asks again.');
                      } catch (error) {
                        announce(error.message);
                      }
                      draw();
                    },
                    { class: 'low', 'aria-label': `Take back ${a.words}` },
                  ),
                }),
              ),
            )
          : empty(
              'Nothing is allowed for longer',
              'When a question comes up, “Always allow” under More choices puts the command or tool here.',
            ),
      );
    } catch (error) {
      list.replaceChildren(failed(error, draw));
    }
  };
  draw();
  dialog(
    `Always allowed in ${project}`,
    h(
      'p',
      { class: 'quiet' },
      'Your team does these without asking. Anything that sends something out, names a file with keys or is dangerous always asks.',
    ),
    list,
    h('div', { class: 'acts' }, plainButton('Close', close)),
  );
}
