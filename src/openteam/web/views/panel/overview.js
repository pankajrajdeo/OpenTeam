// What the panel shows first: who is at work, what was changed and made, where all of it is, and how much is done.
// Only what there is something to say about is shown. A row leads to the tab that has the whole of it.
import { $, h, icon } from '../../parts/element.js';
import { copied, iconButton, linkButton } from '../../parts/button.js';
import { plusMinus } from '../../parts/diff.js';
import { keyed } from '../../parts/keyed.js';
import { count } from '../../parts/words.js';
import { hooks } from '../../app/hooks.js';
import { projectHref } from '../../app/address.js';
import { active, projectRoom, rooms } from '../conversation/talk.js';
import { running, stop } from '../head.js';
import { changed, lookAgain, workRoom } from './changed.js';
import { changesPanel } from './changes.js';
import { teamPanel } from './team.js';
import { GROUP_ICONS } from './file-names.js';
import { allFiles, filesPanel, idOf, openFile } from './files.js';
import { lookAtTodo } from './todo.js';
import { atWork, workRow } from './work.js';

const FIRST = 5;
const ENDED = ['done', 'failed', 'timeout', 'cancelled', 'lost'];
const FAILED = ['failed', 'timeout', 'lost'];

// What the other tabs show, said while there is nothing to show here yet.
const SHOWS = { changes: 'What your team edits', files: 'What was added or made', team: 'Who takes part' };
const offers = () => hooks.panelTabs.filter((t) => SHOWS[t.id] && (t.offered?.() ?? true));

// One row: a picture, words, what stands at the right, and where a press leads.
const row = (glyph, words, end, open, more = {}) =>
  h(
    'button',
    { type: 'button', class: 'ov-row', onclick: open, ...more },
    icon(glyph),
    h('span', { class: 'ov-words', dir: 'auto' }, words),
    end ?? '',
  );

function section(title, ...kids) {
  return h('section', { class: 'ov-sec' }, title ? h('div', { class: 'ov-head' }, h('h2', {}, title)) : '', kids);
}

function copyPath(path) {
  const el = iconButton(
    'copy',
    'Copy path',
    async () => {
      $('announce').textContent = (await copied(path)) ? 'The path is copied.' : `It could not be copied: ${path}`;
      el.replaceChildren(icon('done'));
      setTimeout(() => el.replaceChildren(icon('copy')), 1600);
    },
    { class: 'low' },
  );
  return el;
}

// The project, and the branch or the separate copy that the team works in.
function places() {
  const home = workRoom();
  const found = home ? changed(home.room.id).found : null;
  const cwd = (home ?? projectRoom())?.room.cwd;
  if (!cwd) return null;
  const name = home?.room.project ?? cwd.split('/').filter(Boolean).pop();
  const branch = found?.branch;
  const sign = JSON.stringify([cwd, name, branch, found?.copy]);
  return {
    key: 'where',
    sign,
    make: () =>
      section(
        'Where',
        h(
          'div',
          { class: 'ov-item' },
          home
            ? h(
                'a',
                { class: 'ov-row', href: projectHref(name), title: cwd },
                icon('folder'),
                h('span', { class: 'ov-words', dir: 'auto' }, name),
              )
            : h(
                'p',
                { class: 'ov-row', title: cwd },
                icon('folder'),
                h('span', { class: 'ov-words', dir: 'auto' }, name),
              ),
          copyPath(cwd),
        ),
        branch
          ? h(
              'p',
              { class: 'ov-row' },
              icon(found.copy ? 'sheets' : 'branch'),
              h(
                'span',
                { class: 'ov-words', title: branch },
                found.copy ? ['Separate copy ', h('bdi', { class: 'quiet' }, branch)] : h('bdi', {}, branch),
              ),
            )
          : '',
      ),
  };
}

export function overviewPanel() {
  const update = (box) => {
    lookAtTodo();
    const held = box.contains(document.activeElement);
    const home = workRoom()?.room.id;
    if (home) lookAgain(home);
    const work = atWork();
    const changes = home ? (changed(home).found?.files ?? []) : [];
    const files = allFiles();
    const turns = rooms()
      .flatMap((r) => r.turns)
      .filter((t) => ENDED.includes(t.state));
    const failed = turns.filter((t) => FAILED.includes(t.state)).length;
    const sum = (what) => changes.reduce((n, f) => n + (f[what] ?? 0), 0);
    const where = places();
    keyed(box, [
      ...(work.length
        ? [
            {
              key: 'work',
              sign: '',
              make: () =>
                h(
                  'section',
                  { class: 'ov-sec' },
                  h('div', { class: 'ov-head' }, h('h2', {}, 'Work now')),
                  h('div', { class: 'ov-rows' }),
                ),
            },
          ]
        : []),
      ...(changes.length
        ? [
            {
              key: 'changes',
              sign: `${changes.length} ${sum('added')} ${sum('removed')}`,
              make: () =>
                section(
                  'Changes',
                  row(
                    'diff',
                    count(changes.length, 'file'),
                    plusMinus({ added: sum('added'), removed: sum('removed') }),
                    () => changesPanel(home),
                  ),
                ),
            },
          ]
        : []),
      ...(files.length
        ? [
            {
              key: 'outputs',
              sign:
                files
                  .slice(0, FIRST)
                  .map((f) => idOf(f.target))
                  .join() + files.length,
              make: () =>
                section(
                  'Outputs',
                  files.slice(0, FIRST).map((f) =>
                    row(GROUP_ICONS[f.group], f.name, null, () => openFile(f.target), {
                      'data-open': idOf(f.target),
                      title: f.target.path ?? f.name,
                    }),
                  ),
                  files.length > FIRST
                    ? h(
                        'button',
                        { type: 'button', class: 'ov-row ov-more', onclick: filesPanel },
                        `Show ${files.length - FIRST} more`,
                      )
                    : '',
                ),
            },
          ]
        : []),
      ...(where ? [where] : []),
      ...(turns.length
        ? [
            {
              key: 'finished',
              sign: `${turns.length} ${failed}`,
              make: () =>
                section(
                  '',
                  row(
                    'done',
                    `${turns.length} finished`,
                    failed ? h('span', { class: 'ov-bad' }, `${failed} failed`) : null,
                    teamPanel,
                  ),
                ),
            },
          ]
        : []),
      ...(!work.length && !changes.length && !files.length
        ? [
            {
              key: 'open',
              sign: offers()
                .map((t) => t.id)
                .join(),
              make: () =>
                section(
                  'Also here',
                  offers().map((t) => row(t.icon, [t.words, h('small', {}, SHOWS[t.id])], null, t.open)),
                ),
            },
          ]
        : []),
    ]);
    if (work.length) {
      const head = box.querySelector('.ov-head');
      const several = work.length > 1;
      if (several !== !!head.querySelector('.linkish')) {
        if (several) head.append(linkButton('Stop all', () => running().forEach((r) => stop(r.room.id, active(r).id))));
        else head.querySelector('.linkish').remove();
      }
      keyed(box.querySelector('.ov-rows'), work.map(workRow));
    }
    // A row that was stopped is gone, and the focus would be nowhere.
    if (held && document.activeElement === document.body)
      $('panel').querySelector('[role="tab"][aria-selected="true"]')?.focus({ preventScroll: true });
  };
  hooks.showPanel({
    id: 'overview',
    title: 'Overview',
    tab: 'overview',
    draw: (box) => {
      box.classList.add('ov', 'flush');
      update(box);
    },
    update: (box) => update(box),
  });
}
hooks.panels.overview = overviewPanel;
