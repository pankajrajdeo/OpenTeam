// A new project: a folder that is there, a new and empty one, or one from GitHub. The folder is picked from a list, or typed.
import { h, icon } from '../../parts/element.js';
import { button, linkButton, submit } from '../../parts/button.js';
import { segments } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form, wrong } from '../../parts/field.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';

// What the page fills in itself does not count as typed, so Escape closes without a question.
const put = (input, text) => {
  input.defaultValue = text;
  input.value = text;
};
const last = (path) => path.replace(/\/+$/, '').split('/').pop() ?? '';
const fit = (name) =>
  name
    .replace(/\.git$/, '')
    .replace(/[^\w.-]+/g, '-')
    .replace(/^[^A-Za-z0-9]+/, '')
    .slice(0, 48);

// The folders inside the one that is written in `input`. A press goes into a folder, and that one is chosen then.
function browser(input, picked) {
  const box = h('div', { class: 'folders' });
  let asked = 0;
  async function show(at = '') {
    const mine = ++asked;
    let found;
    try {
      found = await api(`/api/folders${at ? `?at=${encodeURIComponent(at)}` : ''}`);
    } catch (error) {
      if (mine === asked)
        box.replaceChildren(
          h('p', { class: 'quiet small' }, error.message),
          at ? linkButton('Show my home folder', () => show()) : '',
        );
      return;
    }
    if (mine !== asked) return;
    const held = box.contains(document.activeElement);
    const go = (path) => {
      put(input, path);
      picked(found.folders.find((f) => f.path === path));
      show(path);
    };
    const about = (f) =>
      f.project
        ? 'Is a project here already'
        : f.branch != null
          ? ['Uses git', f.branch ? `, branch ${f.branch}` : '']
          : '';
    const line = (glyph, name, words, path) =>
      h(
        'li',
        {},
        h(
          'button',
          { type: 'button', onclick: () => go(path) },
          icon(glyph),
          h('span', {}, h('span', { dir: 'auto' }, name), words ? h('small', {}, words) : ''),
          icon('right', 's'),
        ),
      );
    box.replaceChildren(
      h(
        'ul',
        { 'aria-label': `Folders in ${found.name || found.path}` },
        found.up
          ? h(
              'li',
              {},
              h(
                'button',
                { type: 'button', onclick: () => go(found.up) },
                icon('back'),
                h('span', {}, last(found.up) || '/'),
              ),
            )
          : '',
        found.folders.map((f) => line('folder', f.name, about(f), f.path)),
      ),
      found.folders.length ? '' : h('p', { class: 'quiet small' }, 'No folders in here.'),
      found.more ? h('p', { class: 'quiet small' }, 'There are more. Type the path of the one you mean.') : '',
    );
    if (held) box.querySelector('button')?.focus();
  }
  let later = 0;
  input.addEventListener('input', () => {
    clearTimeout(later);
    later = setTimeout(() => show(input.value.trim()), 350);
  });
  return { box, show, home: async () => put(input, (await api('/api/folders').catch(() => ({}))).home ?? '') };
}

// `asks`: the one folder that a first task needs. Then there is nothing else to choose.
export function addProject(done = () => {}, asks = '') {
  let kind = 'have';
  const path = h('input', { name: 'folder', required: true, autocomplete: 'off', spellcheck: 'false', class: 'mono' });
  const address = h('input', {
    name: 'from',
    required: true,
    autocomplete: 'off',
    spellcheck: 'false',
    placeholder: 'https://github.com/owner/repository',
    inputmode: 'url',
  });
  const name = h('input', { name: 'name', required: true, maxlength: 48, autocomplete: 'off', spellcheck: 'false' });
  const spot = h('div', { class: 'add-body' });
  const said = h('p', { class: 'quiet small', role: 'status' });
  let own = false; // the person wrote the name, so nothing guesses it any more
  const guess = (from) => {
    if (!own) put(name, fit(last(from)));
  };
  name.addEventListener('input', () => {
    own = !!name.value;
  });
  address.addEventListener('input', () => guess(address.value.trim().replace(/[?#].*$/, '')));
  path.addEventListener('input', () => {
    if (kind === 'have') guess(path.value);
  });
  const list = browser(path, () => {
    if (kind === 'have') guess(path.value);
  });
  const choose = button('Choose…', async () => {
    choose.disabled = true;
    try {
      const found = await api('/api/choose-folder', {});
      if (found.folder) {
        put(path, found.folder);
        if (kind === 'have') guess(path.value);
        list.show(path.value);
      }
    } catch {
      path.focus();
    }
    choose.disabled = false;
  });
  const where = (words) => [h('div', { class: 'folder-line' }, field(words, path), choose), list.box];
  const draw = () => {
    spot.replaceChildren(
      ...{
        have: () => [...where('Folder'), field('Name', name)],
        empty: () => [
          field('Name', name),
          ...where('Make it in'),
          h(
            'p',
            { class: 'quiet small' },
            'It begins with git, so that members can work at the same time and you can take changes back.',
          ),
        ],
        github: () => [
          field('Address', address),
          field('Name', name),
          ...where('Put it in'),
          h(
            'p',
            { class: 'quiet small' },
            'It is copied to this computer. A private one needs GitHub’s program gh, signed in as you.',
          ),
        ],
      }[kind](),
    );
  };
  draw();
  // One button for what most people want; a path, a new folder and GitHub are the other ways.
  const other = h(
    'details',
    { class: 'more' },
    h('summary', {}, asks ? 'Find it in a list' : 'Other ways'),
    h(
      'div',
      { class: 'stacked' },
      asks
        ? ''
        : segments(
            'What kind of project',
            [
              ['have', 'My folder'],
              ['empty', 'New folder'],
              ['github', 'GitHub'],
            ],
            kind,
            (value) => {
              kind = value;
              own = own && !!name.value;
              draw();
            },
          ),
      spot,
    ),
  );
  const chosen = h('p', { class: 'small', role: 'status' });
  const add = submit(asks ? 'Use this folder' : 'Add project');
  add.hidden = true; // until a folder is chosen, or the other ways are open
  other.addEventListener('toggle', () => {
    add.hidden = !other.open;
  });
  const first = button(
    'Choose a folder…',
    async () => {
      first.disabled = true;
      try {
        const found = await api('/api/choose-folder', {});
        if (found.folder) {
          kind = 'have';
          draw();
          put(path, found.folder);
          guess(found.folder);
          list.show(found.folder);
          other.open = true;
          add.hidden = false;
          if (asks) add.form.requestSubmit();
          else chosen.textContent = 'Press “Add project” to let your team work there.';
        }
      } catch (error) {
        chosen.textContent = error.message;
        other.open = true;
      }
      first.disabled = false;
    },
    { class: 'main' },
  );
  dialog(
    asks || 'Add a project',
    form(
      async (data) => {
        const folder = data.get('folder').trim();
        if (!folder) throw wrong('folder', 'Choose a folder.');
        said.textContent = kind === 'github' ? 'It is being copied. A large one takes some minutes.' : '';
        try {
          const made =
            kind === 'have'
              ? await api('/api/projects', { name: data.get('name').trim(), folder })
              : await api('/api/projects/new', {
                  name: data.get('name').trim(),
                  within: folder,
                  ...(kind === 'github' && { from: data.get('from').trim() }),
                });
          close();
          await hooks.reload();
          done(made.name);
        } finally {
          said.textContent = '';
        }
      },
      h('p', {}, first),
      h('p', { class: 'quiet small' }, 'Members can read this folder, and nothing next to it.'),
      chosen,
      other,
      said,
      h(
        'div',
        { class: 'acts' },
        asks
          ? ''
          : linkButton(
              'No files? Talk without a project',
              () => {
                close();
                hooks.choose('');
                location.hash = 'new';
              },
              { class: 'first' },
            ),
        cancel(),
        add,
      ),
    ),
  );
  list.home().then(() => list.show(path.value));
}
