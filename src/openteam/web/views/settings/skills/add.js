// The ways to a new skill. Each only reads; the skill is added on the page that shows it.
import { h } from '../../../parts/element.js';
import { button, submit } from '../../../parts/button.js';
import { field, form } from '../../../parts/field.js';
import { state } from '../../../parts/state.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
import { upload } from '../../panel/viewer.js';
import { read } from './data.js';

async function unpack(file) {
  const box = h(
    'div',
    { class: 'stacked' },
    h('p', { role: 'status' }, state('doing', `Reading ${file.name}`)),
    h('div', { class: 'acts' }, cancel()),
  );
  dialog('Add a skill from a zip file', box);
  const here = () => box.isConnected && box.closest('dialog').open;
  try {
    const found = await api('/api/skills/look', { zip: (await upload(file)).id });
    if (!here()) return;
    close();
    read(found);
  } catch (error) {
    if (here())
      box.replaceChildren(
        h('p', { class: 'error', role: 'alert' }, error.message),
        h('div', { class: 'acts' }, cancel()),
      );
  }
}

// Reading one takes a moment or, from GitHub, a while. A dialog that was closed meanwhile stays closed.
async function look(body, wait) {
  wait.replaceChildren(state('doing', body.github ? 'Fetching it from GitHub' : 'Reading it'));
  try {
    const found = await api('/api/skills/look', body);
    if (!wait.closest('dialog')?.open) return;
    close();
    read(found);
  } finally {
    wait.replaceChildren();
  }
}

export function fromFolder() {
  const wait = h('div', { role: 'status' });
  const folder = h('input', {
    name: 'folder',
    required: true,
    placeholder: '~/skills/review',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const choose = button('Choose…', async () => {
    choose.disabled = true;
    try {
      const found = await api('/api/choose-folder', { for: 'skill' });
      if (found.folder) folder.value = found.folder;
    } catch {
      folder.focus();
    }
    choose.disabled = false;
  });
  dialog(
    'Add a skill from a folder',
    form(
      () => look({ folder: folder.value.trim() }, wait),
      h('div', { class: 'pair' }, field('Folder', folder), choose),
      h('p', { class: 'small quiet' }, 'It holds a SKILL.md, or folders that do. OpenTeam keeps a copy.'),
      wait,
      h('div', { class: 'acts' }, cancel(), submit('Read it')),
    ),
  );
}

export function fromZip() {
  const file = h('input', { type: 'file', accept: '.zip,.skill,application/zip' });
  file.addEventListener('change', () => file.files[0] && unpack(file.files[0]));
  file.click();
}

export function fromGitHub() {
  const url = h('input', {
    name: 'github',
    type: 'url',
    required: true,
    placeholder: 'https://github.com/owner/repository/tree/main/skills/name',
    autocomplete: 'off',
    spellcheck: 'false',
  });
  const wait = h('div', { role: 'status' });
  dialog(
    'Add a skill from GitHub',
    form(
      () => look({ github: url.value.trim() }, wait),
      field(
        'Address of the folder or the repository',
        url,
        'It must be open to everyone. You read the skill before it is added.',
      ),
      wait,
      h('div', { class: 'acts' }, cancel(), submit('Fetch it')),
    ),
  );
}

export function write() {
  const text = h('textarea', {
    name: 'text',
    class: 'tall',
    required: true,
    maxlength: 200000,
    placeholder: 'When you review a change, look first for …',
  });
  const name = h('input', { name: 'name', maxlength: 64, placeholder: 'review-our-way', autocomplete: 'off' });
  const about = h('input', {
    name: 'about',
    maxlength: 500,
    placeholder: 'How we review changes',
    autocomplete: 'off',
  });
  const wait = h('div', { role: 'status' });
  const own = [field('Name', name), field('What it is for', about, 'Members decide by this when to use it.')];
  const draw = () => {
    const whole = text.value.startsWith('---');
    for (const el of own) el.hidden = whole;
    name.required = about.required = !whole;
  };
  text.addEventListener('input', draw);
  draw();
  dialog(
    'Write a skill',
    form(
      () => look({ text: text.value, name: name.value, about: about.value }, wait),
      ...own,
      field(
        'What the member should do',
        text,
        'You can also paste a whole SKILL.md. Name and purpose are then taken from it.',
      ),
      wait,
      h('div', { class: 'acts' }, cancel(), submit('Look at it')),
    ),
  );
}
