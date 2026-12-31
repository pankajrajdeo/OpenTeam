// What happens to a file that you save by hand in this project: a formatter, a final newline, one kind of line ending.
import { h } from '../../parts/element.js';
import { toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { failed } from '../../parts/notice.js';
import { api } from '../../app/server.js';
import { hooks } from '../../app/hooks.js';

const ENDS = { keep: 'As the file has them', lf: 'Unix (LF)', crlf: 'Windows (CRLF)' };

export const sayFormat = (f) =>
  f.command || f.newline || f.ends !== 'keep'
    ? [
        f.command ? `Formatter: ${f.command}` : '',
        f.newline ? 'a final newline' : '',
        f.ends !== 'keep' ? `${ENDS[f.ends]} line endings` : '',
      ]
        .filter(Boolean)
        .join('. ')
    : 'Saved as you wrote it.';

export async function editFormat(project, done = () => {}) {
  const address = `/api/projects/${encodeURIComponent(project)}/format`;
  let found;
  try {
    found = await api(address);
  } catch (error) {
    dialog(
      'When you save a file',
      failed(error, () => editFormat(project, done)),
    );
    return;
  }
  const command = h('input', {
    name: 'command',
    class: 'mono',
    maxlength: 500,
    value: found.command,
    autocomplete: 'off',
    spellcheck: 'false',
    placeholder: 'prettier --stdin-filepath {file}',
  });
  const newline = toggle('Final newline', found.newline, () => {
    newline.setAttribute('aria-checked', String(newline.getAttribute('aria-checked') !== 'true'));
  });
  const ends = h(
    'select',
    { name: 'ends' },
    Object.entries(ENDS).map(([value, words]) => h('option', { value }, words)),
  );
  ends.value = found.ends;
  dialog(
    `When you save a file in ${project}`,
    form(
      async () => {
        await api(address, {
          command: command.value,
          newline: newline.getAttribute('aria-checked') === 'true',
          ends: ends.value,
        });
        close();
        await hooks.reload();
        done();
      },
      field(
        'Formatter',
        command,
        'A command that reads the text from its input and prints the formatted text. {file} is the name of the file. It runs with your rights when you press Save, not while a file saves itself. If it fails, the file is saved as you wrote it.',
      ),
      h('div', { class: 'f' }, h('label', { class: 'pick' }, newline, h('span', {}, 'End every file with a newline'))),
      field('Line endings', ends),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Save')),
    ),
  );
}
