// The tab "Files" of a project: what its conversations made or brought, to find again without remembering which one
// it was. A file opens in the viewer at the right.
import { h, icon } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { search } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { pick } from '../../parts/menu.js';
import { empty, failed } from '../../parts/notice.js';
import { size, when } from '../../parts/words.js';
import { drafts } from '../../app/store.js';
import { hrefOf } from '../../app/address.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { GROUP_ICONS, groupOf } from '../panel/file-names.js';
import { openFile } from '../panel/files.js';
import { openDraft } from '../conversation/compose.js';

const WAIT = 200;
const views = new WeakMap(); // the box of the tab -> what is in it

const groupName = (f) => groupOf(f.name) ?? 'Other files';
export const fileKey = (f) => `${f.room} ${f.id ?? f.path}`;
export const fileIcon = (f) => GROUP_ICONS[groupName(f)];

export async function projectFiles(project, words = '') {
  return api(`/api/projects/${encodeURIComponent(project)}/files?${new URLSearchParams({ q: words })}`);
}

export async function load(project) {
  try {
    return await projectFiles(project);
  } catch (error) {
    // A daemon from before this tab existed.
    if (error.status === 404) throw new Error('This list is not there yet. Restart OpenTeam, then try again.');
    throw error;
  }
}

// A file of the folder goes into a new conversation by its name. An added file is in no folder, so the question goes to
// the conversation that has it.
function ask(project, f) {
  const to = f.path ? null : f.room;
  drafts.set(to, [drafts.get(to), `About ${f.path ?? f.name}: `].filter(Boolean).join('\n\n'));
  if (to) location.hash = hrefOf(to);
  else {
    hooks.choose(project);
    openDraft(); // the box of a new conversation is filled already when one stands on this page
    location.hash = 'new';
  }
}

function row(project, f) {
  // An added file has no place in a folder: the viewer takes it by its id alone.
  const open = () =>
    openFile(f.id ? { id: f.id, name: f.name, size: f.size } : { room: f.room, path: f.path, size: f.size });
  const from = [f.by === 'you' ? 'You' : f.by, f.conversation].filter(Boolean).join(', ');
  const more = iconButton(
    'more',
    `More for ${f.name}`,
    () =>
      pick(more, `More for ${f.name}`, [
        { title: 'Ask about this file…', icon: 'say', act: () => ask(project, f) },
        { title: 'Go to its conversation', icon: 'right', act: () => (location.hash = hrefOf(f.room)) },
      ]),
    { class: 'low', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  return h(
    'li',
    {},
    h(
      'button',
      { type: 'button', class: 'file-entry', onclick: open },
      icon(fileIcon(f)),
      h(
        'span',
        { class: 'what' },
        h('b', { class: 'cut', dir: 'auto', title: f.path ?? f.name }, f.name),
        h('small', { class: 'cut', dir: 'auto' }, from ? `From ${from}` : ''),
      ),
      h('span', { class: 'quiet small num' }, size(f.size), f.size == null ? '' : ', ', when(f.at)),
    ),
    more,
  );
}

function view(box, project) {
  const groups = h('div', { class: 'file-groups' });
  const said = h('p', { class: 'quiet small', role: 'status' });
  const note = h('div', {});
  const own = { words: '', found: null, problem: null, all: null, due: 0 };
  const look = async () => {
    const words = own.words;
    try {
      const found = await projectFiles(project, words);
      if (words !== own.words) return;
      Object.assign(own, { found, problem: null });
    } catch (error) {
      if (words !== own.words) return;
      own.problem = error;
    }
    own.draw();
  };
  const finder = search('Search the files of this project', 'Search files', {
    oninput: (e) => {
      own.words = e.target.value.trim();
      clearTimeout(own.due);
      if (own.words) own.due = setTimeout(look, WAIT);
      else {
        own.found = own.problem = null;
        own.draw();
      }
    },
  });
  own.draw = () => {
    const data = (own.words && own.found) || own.all;
    const files = data.files;
    const nothing = !own.all.files.length && !own.words;
    finder.hidden = nothing;
    said.textContent = own.problem
      ? ''
      : own.words && own.found
        ? files.length
          ? `${files.length}${data.more ? ' or more' : ''} found`
          : 'No file has that name.'
        : data.more
          ? 'Only the newest files are listed. Search by name to find an older one.'
          : '';
    said.hidden = !said.textContent;
    keyed(note, [
      ...(own.problem ? [{ key: 'problem', sign: own.problem.message, make: () => failed(own.problem, look) }] : []),
      ...(nothing
        ? [
            {
              key: 'none',
              sign: '',
              make: () =>
                empty(
                  'No files yet',
                  'What the conversations of this project make, and what you add to them, is listed here.',
                  h(
                    'button',
                    {
                      type: 'button',
                      class: 'b',
                      onclick: () => {
                        hooks.choose(project);
                        location.hash = 'new';
                      },
                    },
                    'New conversation',
                  ),
                ),
            },
          ]
        : []),
    ]);
    keyed(
      groups,
      Object.keys(GROUP_ICONS)
        .map((name) => [name, files.filter((f) => groupName(f) === name)])
        .filter(([, list]) => list.length)
        .map(([name, list]) => ({
          key: name,
          sign: list.map((f) => `${fileKey(f)} ${f.at} ${f.conversation}`).join('|'),
          make: () =>
            h(
              'section',
              {},
              h('h2', {}, name),
              h(
                'ul',
                {},
                list.map((f) => row(project, f)),
              ),
            ),
        })),
    );
  };
  box.classList.add('project-files');
  box.replaceChildren(finder, said, note, groups);
  return own;
}

export function draw(box, data, _again, project) {
  let own = views.get(box);
  if (!own) {
    own = view(box, project);
    views.set(box, own);
  }
  own.all = data;
  own.draw();
}
