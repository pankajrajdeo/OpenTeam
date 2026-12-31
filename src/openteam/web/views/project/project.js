// The page of a project with its tabs: the work, the files, what is remembered, how it is set up. #project=NAME&tab=setup
import { $, h, icon } from '../../parts/element.js';
import { button } from '../../parts/button.js';
import { keyed } from '../../parts/keyed.js';
import { bones, empty, failed } from '../../parts/notice.js';
import { state } from '../../parts/state.js';
import { tabs } from '../../parts/tabs.js';
import { app } from '../../app/state.js';
import { projectHref } from '../../app/address.js';
import { hooks } from '../../app/hooks.js';
import { blockedNote, toolsNote } from './blocked.js';
import * as work from './work.js';
import * as remembered from './remembered.js';
import * as setup from './setup.js';
import * as files from './files.js';

const TABS = { work, files, remembered, setup }; // each reads what it shows, and draws it into a box that stays: load(project), draw(box, data, again)
const NAMES = { work: 'Work', files: 'Files', remembered: 'Remembered', setup: 'Set-up' };

let page = null; // what is on the page: { key, tab, project, box, data, problem }
let waiting = 0; // how much is proposed to be remembered: a gold number at that tab, whichever is open
let reading = null;
let again = false;

const tabNow = () => (TABS[app.page] ? app.page : 'work');

function frame(project, tab) {
  return [
    {
      key: 'top',
      sign: `${project}|${tab}|${waiting}`,
      make: () =>
        h(
          'div',
          { class: 'project-top' },
          tabs(
            'Parts of the project',
            Object.keys(TABS).map((id) => ({
              id,
              words:
                id === 'remembered' && waiting
                  ? [NAMES[id], state('yours', String(waiting), h('span', { class: 'sr' }, ' to decide'))]
                  : NAMES[id],
            })),
            tab,
            (id) => {
              location.hash = projectHref(project, id);
            },
            'project-tab',
          ),
          button(
            [icon('plus', 's'), 'New conversation'],
            () => {
              hooks.choose(project);
              location.hash = 'new';
            },
            { class: 'low' },
          ),
          app.me && !app.me.device
            ? button([icon('command', 's'), 'Terminal'], () => hooks.floatTerminal?.(project), { class: 'low' })
            : '',
        ),
    },
  ];
}

async function read() {
  if (reading) {
    again = true;
    return;
  }
  const mine = page;
  reading = mine;
  try {
    mine.data = await TABS[mine.tab].load(mine.project);
    mine.problem = null;
    waiting = mine.data.waiting ?? waiting; // the files do not say
  } catch (error) {
    mine.problem = error;
  }
  reading = null;
  if (page === mine) show();
  else again = true;
  if (again && page) {
    again = false;
    setTimeout(read, page === mine ? 400 : 0);
  }
}

function show() {
  const { project, tab, box, data, problem } = page;
  const known = app.me.projects.find((p) => p.name === project);
  keyed($('project-body'), [
    ...frame(project, tab),
    ...(known?.blocked ? [{ key: 'blocked', sign: known.blocked, make: () => blockedNote(known) }] : []),
    ...(app.me.needs_tools ? [{ key: 'tools', sign: '', make: toolsNote }] : []),
    ...(problem ? [{ key: 'problem', sign: problem.message, make: () => failed(problem, read) }] : []),
    ...(!data && !problem ? [{ key: 'bones', sign: '', make: () => bones('Loading the project', 6) }] : []),
    { key: `box ${page.key}`, sign: '', make: () => box },
  ]);
  box.setAttribute('aria-label', NAMES[tab]);
  if (data) TABS[tab].draw(box, data, read, project);
}

export function drawProject() {
  const view = $('project');
  view.hidden = app.view !== 'project';
  if (view.hidden) {
    page = null;
    return;
  }
  if (!app.me) {
    keyed($('project-body'), [
      app.stateError
        ? { key: 'state', sign: app.stateError.message, make: () => failed(app.stateError, () => hooks.reload()) }
        : { key: 'bones', sign: '', make: () => bones('Loading the project', 6) },
    ]);
    return;
  }
  const { project } = app;
  if (!app.me.projects.some((p) => p.name === project)) {
    page = null;
    keyed($('project-body'), [
      {
        key: 'gone',
        sign: project,
        make: () =>
          empty(
            `There is no project “${project}”`,
            'It was renamed, or taken off the list.',
            h('a', { class: 'b', href: '#settings=projects' }, 'See the projects'),
          ),
      },
    ]);
    return;
  }
  const tab = tabNow();
  const key = `${project}/${tab}`;
  if (page?.key !== key) {
    if (page?.project !== project) waiting = 0;
    page = {
      key,
      project,
      tab,
      data: null,
      problem: null,
      box: h('div', { id: 'project-tab', role: 'tabpanel', class: 'project-tab' }),
    };
    view.scrollTop = 0;
  }
  show();
  read();
}
