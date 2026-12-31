// Saved commands: a row of buttons over the terminals. Each one is a name and up to four commands, and starts in a new tab (one after
// another), side by side (one terminal each) or in the terminal in front. The first nine have a key. Saved for every project or one.
import { h, icon } from '../../parts/element.js';
import { iconButton, plainButton, submit } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form, wrong } from '../../parts/field.js';
import { segments } from '../../parts/choice.js';
import { pick } from '../../parts/menu.js';
import { api } from '../../app/server.js';
import { open } from './link.js';

const HOWS = [
  ['tab', 'New tab'],
  ['split', 'Side by side'],
  ['here', 'This terminal'],
];
const ABOUT = {
  tab: 'The commands run one after another in a new tab, and stop at the first that fails.',
  split: 'Each command gets a terminal of its own, side by side in a new tab.',
  here: 'The commands are typed into the terminal in front, one after another.',
};

export const runSaved = (where, saved) => open(where, { saved: saved.id });

// savedBar({ project, run, key }) -> { el, first, nth(i) }. Without a saved command the row is not there; `first`, a button for the head, saves one.
export function savedBar({ project, run, key }) {
  let list = [];
  let problem = '';
  let gone = null; // { one, before }: the command just deleted, for Undo
  const el = h('div', { class: 'term-saved', role: 'group', 'aria-label': 'Saved commands' });
  const first = iconButton('command', 'Save a command', () => edit(null), { class: 'low' });
  const address = `/api/terminal-commands${project ? `?project=${encodeURIComponent(project)}` : ''}`;

  function draw() {
    const more = iconButton(
      'more',
      'Saved commands',
      () =>
        pick(more, 'Saved commands', [
          { title: 'Save a command…', icon: 'plus', act: () => edit(null) },
          ...list.map((c) => ({ title: `Change “${c.name}”…`, icon: 'edit', act: () => edit(c) })),
        ]),
      { class: 'low', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
    );
    // The commands scroll sideways when there are many; what manages them stays in view at the end.
    const row = h('div', { class: 'term-saved-row' });
    row.append(
      ...list.map((c, i) =>
        plainButton(
          [icon('command', 's'), h('span', { class: 'cut' }, c.name), i < 9 ? h('kbd', {}, `${key}${i + 1}`) : ''],
          () => run(c),
          {
            class: 'low term-run',
            title: c.lines.join('\n'),
            'aria-keyshortcuts': i < 9 ? `${key.trim() === '⌃' ? 'Control' : 'Alt'}+${i + 1}` : null,
          },
        ),
      ),
    );
    first.hidden = list.length > 0;
    el.hidden = !list.length && !problem && !gone;
    el.replaceChildren(
      ...(list.length ? [row, more] : []),
      problem ? h('span', { class: 'quiet small', role: 'status' }, problem) : '',
      gone
        ? h(
            'span',
            { class: 'quiet small', role: 'status' },
            `“${gone.one.name}” deleted. `,
            plainButton('Undo', () => put(gone.before).catch(() => {}), { class: 'low term-undo' }),
          )
        : '',
    );
  }

  async function load() {
    try {
      list = (await api(address)).commands;
      problem = '';
    } catch {
      problem = 'Saved commands could not be loaded.';
    }
    draw();
  }

  const put = async (next) => {
    gone = null;
    list = (await api(address, { commands: next.map((c) => ({ ...c, only_here: !!c.project || c.only_here })) }))
      .commands;
    draw();
  };
  // Deleting is done at once and can be undone from the bar, until the next change.
  async function drop(one) {
    const before = list;
    await put(list.filter((c) => c.id !== one.id));
    close();
    gone = { one, before };
    draw();
    el.querySelector('.term-undo')?.focus();
  }

  function edit(one) {
    const name = h('input', {
      name: 'name',
      maxlength: 40,
      value: one?.name ?? '',
      autocomplete: 'off',
      required: true,
    });
    const lines = h('textarea', {
      name: 'lines',
      class: 'mono',
      rows: 3,
      spellcheck: 'false',
      autocapitalize: 'off',
      placeholder: 'npm run dev',
    });
    lines.value = one?.lines.join('\n') ?? '';
    let how = one?.how ?? 'tab';
    const about = h('small', { class: 'quiet' }, ABOUT[how]);
    const only = h('input', { type: 'checkbox', name: 'only' });
    only.checked = !!one?.project;
    const kept = async (next) => {
      await put(next);
      close();
    };
    dialog(
      one ? `Change “${one.name}”` : 'Save a command',
      form(
        (data) => {
          const words = String(data.get('lines') ?? '')
            .split('\n')
            .map((x) => x.trim())
            .filter(Boolean);
          if (!words.length) throw wrong('lines', 'Write the command that it runs.');
          if (words.length > 4) throw wrong('lines', 'A saved command has at most 4 lines.');
          const made = {
            id: one?.id,
            name: String(data.get('name')).trim(),
            lines: words,
            how,
            only_here: only.checked && !!project,
          };
          return kept(one ? list.map((c) => (c.id === one.id ? made : c)) : [...list, made]);
        },
        field('Name', name),
        field('Commands, one on each line', lines, 'Up to 4. They run in the folder of the terminal, as you.'),
        h(
          'div',
          { class: 'f' },
          h('span', { class: 'label', 'aria-hidden': 'true' }, 'Where it runs'),
          segments('Where it runs', HOWS, how, (v) => {
            how = v;
            about.textContent = ABOUT[v];
          }),
          about,
        ),
        project ? h('label', { class: 'tickrow' }, only, h('span', {}, `Only in ${project}`)) : '',
        h(
          'div',
          { class: 'acts' },
          one
            ? plainButton('Delete', () => drop(one).catch(() => {}), {
                class: 'bad first',
              })
            : '',
          cancel(),
          submit(one ? 'Save changes' : 'Save command'),
        ),
      ),
    );
  }

  load();
  return { el, first, nth: (i) => list[i] ?? null, reload: load };
}
