// The floating terminal: over every view, with its own tabs, in the folder of a project the person chooses. It belongs to no
// conversation. Hiding it leaves its terminals running; closing a terminal's tab stops it.
import { $, h } from '../../parts/element.js';
import { iconButton } from '../../parts/button.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';
import { deck } from './deck.js';
import { styled } from './screen.js';

let box = null;
let made = null;
let chosen = null;
let before = null;

const projects = () => app.me?.projects ?? [];

function build() {
  const select = h('select', { id: 'term-float-project', 'aria-label': 'Project of a new terminal' });
  const body = h('div', { class: 'term-float-body' });
  box = h(
    'section',
    { class: 'term-float', 'aria-labelledby': 'term-float-title', hidden: true },
    h(
      'div',
      { class: 'term-float-head' },
      h('h2', { id: 'term-float-title' }, 'Terminal'),
      h('label', { class: 'quiet small', for: select.id }, 'in'),
      select,
      iconButton('close', 'Hide the terminal (Control `)', () => toggleFloating(), { class: 'low' }),
    ),
    body,
  );
  select.addEventListener('change', () => {
    chosen = select.value;
    store.set('terminal-project', chosen);
    fill();
  });
  box.addEventListener('keydown', (e) => {
    if (
      e.key === 'Escape' &&
      !e.defaultPrevented &&
      !e.target.closest('.term-screen') &&
      !document.querySelector('dialog[open], :popover-open')
    ) {
      e.preventDefault();
      toggleFloating();
    }
  });
  document.body.append(box);
}

function fill() {
  const select = $('term-float-project');
  select.replaceChildren(...projects().map((p) => h('option', { value: p.name }, p.name)));
  select.value = chosen;
  made?.stop();
  const body = box.querySelector('.term-float-body');
  if (!projects().length) {
    made = null;
    body.replaceChildren(
      h(
        'div',
        { class: 'term-blank' },
        h('h2', {}, 'No project yet'),
        h('p', {}, 'A terminal opens in the folder of a project. Add a project first.'),
        h('a', { class: 'b main', href: '#settings=projects' }, 'Add a project'),
      ),
    );
    return;
  }
  const project = chosen;
  made = deck({
    key: 'float',
    where: () => ({ project: chosen }),
    mine: (info) => !info.room,
    project,
    folder: () => projects().find((p) => p.name === chosen)?.folder ?? chosen,
    file: () => {},
  });
  body.replaceChildren(made.el);
  return made.draw();
}

export async function toggleFloating(project) {
  await styled();
  if (!box) build();
  if (!box.hidden && !project) {
    box.hidden = true;
    (before?.isConnected ? before : document.body).focus?.();
    return;
  }
  before = document.activeElement;
  const names = projects().map((p) => p.name);
  const wanted = [
    project,
    chosen,
    store.get('terminal-project'),
    app.talk?.rooms?.find((r) => r.room.project)?.room.project,
    names[0],
  ];
  const next = wanted.find((n) => names.includes(n)) ?? null;
  const again = next !== chosen || !made;
  chosen = next;
  box.hidden = false;
  if (again) await fill();
  else await made.draw();
  if (made && !made.el.querySelector('.term-tab')) await made.start();
  made?.focus();
}
