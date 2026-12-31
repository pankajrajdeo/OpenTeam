// How a project is set up and checked: the commands the person saves, and what came of running them, beside the changes.
import { $, h, icon } from '../../parts/element.js';
import { button, busy, iconButton, linkButton, plainButton } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { failed } from '../../parts/notice.js';
import { ring } from '../../parts/state.js';
import { label, lasted, output, since, ticking, visible } from '../../parts/words.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { rooms } from '../conversation/talk.js';

/* ---------- what is saved for a project ---------- */

function proposal(p, project, take) {
  const forget = plainButton('Forget it', () => {
    el.remove();
    api(`/api/projects/${encodeURIComponent(project)}/checks`, { forget: p.id })
      .then(hooks.reload)
      .catch(() => {});
  });
  const el = h(
    'div',
    { class: 'proposal' },
    h('p', {}, `${p.name}: `, h('code', {}, visible(p.command))),
    h(
      'p',
      { class: 'quiet small' },
      `${label(p.by)} proposes it. Read the command before you keep it: “Run checks” runs it with your rights.`,
    ),
    h(
      'div',
      { class: 'acts' },
      button('Put it in', () => {
        take(p);
        el.remove();
      }),
      forget,
    ),
  );
  return el;
}

export async function editChecks(project, done = () => {}) {
  const address = `/api/projects/${encodeURIComponent(project)}/checks`;
  let found;
  try {
    found = await api(address);
  } catch (error) {
    dialog(
      'Automatic tests',
      failed(error, () => editChecks(project, done)),
    );
    return;
  }
  const setup = h('input', {
    name: 'setup',
    class: 'mono',
    maxlength: 1000,
    value: found.setup,
    autocomplete: 'off',
    spellcheck: 'false',
    placeholder: 'npm install',
  });
  const list = h('ul', { class: 'check-rows' });
  const more = plainButton([icon('plus'), 'Add a check'], () => row().querySelector('input').focus());
  const count = () => {
    more.hidden = list.children.length >= found.most;
  };
  const row = (name = '', command = '') => {
    const el = h(
      'li',
      {},
      h('input', {
        value: name,
        maxlength: 40,
        'aria-label': 'Name of the check',
        placeholder: 'Tests',
        autocomplete: 'off',
      }),
      h('input', {
        class: 'mono',
        value: command,
        maxlength: 1000,
        'aria-label': 'Its command',
        placeholder: 'make test',
        autocomplete: 'off',
        spellcheck: 'false',
      }),
      iconButton('close', `Remove ${name || 'this check'}`, () => {
        el.remove();
        count();
        more.focus();
      }),
    );
    list.append(el);
    count();
    return el;
  };
  found.checks.forEach((c) => row(c.name, c.command));
  if (!found.checks.length) row();
  const take = (p) => {
    if (p.name.toLowerCase() === 'setup') {
      setup.value = p.command;
      return;
    }
    [...list.children].find((el) => ![...el.querySelectorAll('input')].some((i) => i.value.trim()))?.remove();
    if (list.children.length < found.most) row(p.name, p.command);
  };
  const alone = h('input', { type: 'checkbox', checked: found.after_join, 'aria-describedby': 'checks-alone' });
  dialog(
    `Automatic tests of ${project}`,
    form(
      async () => {
        const checks = [...list.children]
          .map((el) => {
            const [name, command] = [...el.querySelectorAll('input')].map((i) => i.value.trim());
            return { name, command };
          })
          .filter((c) => c.name || c.command);
        await api(address, { setup: setup.value, checks, after_join: alone.checked });
        close();
        await hooks.reload();
        done();
      },
      found.proposals.length
        ? h(
            'div',
            { class: 'proposals' },
            h('h3', {}, 'Proposed by your team'),
            found.proposals.map((p) => proposal(p, project, take)),
          )
        : '',
      field('Setup', setup, 'What a new separate copy needs first, such as its packages.'),
      h(
        'fieldset',
        { class: 'check-set' },
        h('legend', {}, 'Checks'),
        h(
          'p',
          { class: 'quiet small' },
          'Members run these before they hand in changes. You can run them beside the changed files.',
        ),
        list,
        more,
        h(
          'label',
          { class: 'pick' },
          alone,
          h('span', {}, 'Run these checks by themselves when your team joins its work'),
          h(
            'small',
            { id: 'checks-alone' },
            'They run code that a member may just have written, with your rights and without asking you. Work that breaks a check goes back to its member. The setup runs once before them.',
          ),
        ),
      ),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Save')),
    ),
  );
}

/* ---------- beside the changes ---------- */

const WORDS = {
  running: 'Runs now',
  stopped: 'Stopped',
  timeout: 'Stopped, because it took more than 20 minutes',
  lost: 'Not known: OpenTeam stopped while it ran',
};
const opened = new Set();
const isBad = (last) => ['failed', 'timeout'].includes(last?.state);

export const sign = (state) =>
  state === 'running'
    ? ring()
    : h(
        'span',
        { class: `sign ${state}`, 'aria-hidden': 'true' },
        state === 'passed'
          ? icon('done', 's')
          : ['failed', 'timeout'].includes(state)
            ? icon('warn', 's')
            : icon('todo', 's'),
      );
export function checkWords(last) {
  if (!last) return 'Not run yet';
  if (last.state === 'passed')
    return last.ended - last.started < 1 ? 'Passed' : `Passed in ${lasted(last.started, last.ended)}`;
  return last.state === 'failed'
    ? last.exit == null
      ? 'Could not start'
      : `Failed, ended with ${last.exit}`
    : WORDS[last.state];
}
export const olderWords = (last) =>
  last?.current === false && last.state !== 'running' ? 'For an earlier state of the files' : '';

function line(name, command, last) {
  const old = olderWords(last);
  const head = [
    sign(old ? 'old' : (last?.state ?? 'none')),
    h('b', {}, name),
    h(
      'span',
      { class: 'came' },
      last?.state === 'running' ? [WORDS.running, ', ', ticking(last.started)] : checkWords(last),
      old ? h('span', { class: 'older' }, old) : '',
    ),
  ];
  if (!last || last.state === 'running') return h('li', { class: 'checkup' }, h('div', { class: 'check-line' }, head));
  const box = h(
    'details',
    { open: opened.has(last.id) },
    h('summary', { class: 'check-line' }, head, icon('right', 's')),
    h(
      'div',
      { class: 'inside' },
      h(
        'p',
        { class: 'quiet small' },
        'It ran ',
        h('code', {}, visible(last.command)),
        last.command === command ? '' : '. The saved command is another one now.',
      ),
      last.output
        ? h(
            'pre',
            { tabindex: '0', dir: 'ltr', role: 'region', 'aria-label': `What ${name} wrote` },
            h('code', {}, output(last.output)),
          )
        : h('p', { class: 'quiet small' }, 'It wrote nothing.'),
    ),
  );
  box.addEventListener('toggle', () => (box.open ? opened.add(last.id) : opened.delete(last.id)));
  return h('li', { class: 'checkup' }, box);
}

// It fills the message box. The person reads it and sends it.
async function ask(bad) {
  const { write } = await import('../conversation/compose.js');
  if (matchMedia('(max-width: 860px)').matches) hooks.closePanel();
  write(
    [
      $('text').value.trim(),
      `${bad.length === 1 ? 'This check fails' : 'These checks fail'}: ${bad.map((c) => `${c.name} (\`${c.command}\`)`).join(', ')}. Run ${bad.length === 1 ? 'it' : 'them'}, find out why, and repair it.`,
    ]
      .filter(Boolean)
      .join('\n\n'),
  );
}

function overall(found) {
  const all = found.checks.map((c) => c.last).filter(Boolean);
  if (found.running) return ['running', WORDS.running];
  const old = all.some((last) => last.current === false) ? ', for an earlier state of the files' : '';
  const bad = all.filter(isBad).length;
  if (bad) return [old ? 'old' : 'failed', `${bad} of ${found.checks.length} failed${old}`];
  if (!all.length) return ['none', 'Not run yet'];
  if (all.length < found.checks.length || all.some((l) => l.state !== 'passed')) return ['none', 'Not all have run'];
  return [
    old ? 'old' : 'passed',
    `${all.length === 1 ? 'It passed' : `All ${all.length} passed`}${old || ` ${since(Math.max(...all.map((l) => l.ended)))}`}`,
  ];
}

// One line that says how they stand; it unfolds by itself when one fails or runs. Returns { el, update() }.
export function checksPart(roomId) {
  const el = h('section', { class: 'checkups', 'aria-label': 'Checks', hidden: true });
  const address = `/api/rooms/${encodeURIComponent(roomId)}/checks`;
  const here = !app.me?.device;
  let found = null;
  let wrong = '';
  let shown = null; // as the person left it; null: as it comes
  let asked = '';
  const act =
    (what, body = {}) =>
    (e) =>
      busy(e.currentTarget, async () => {
        wrong = '';
        try {
          await api(`${address}/${what}`, body);
        } catch (error) {
          wrong = error.message;
        }
        await load();
      });
  function draw() {
    const { setup, checks, running } = found;
    const unset = setup && found.copy && setup.last?.state !== 'passed';
    const bad = checks.filter((c) => isBad(c.last) && c.last.current !== false);
    const some = checks.length > 0 || (setup && found.copy);
    const [how, words] = some ? overall(found) : ['none', ''];
    const open = shown ?? (running || bad.length > 0);
    const lines =
      found.closed || !some
        ? ''
        : [
            setup && found.copy ? line('Setup', setup.command, setup.last) : '',
            checks.map((c) => line(c.name, c.command, c.last)),
          ];
    const buttons =
      !here || found.closed
        ? ''
        : !some
          ? button('Add its tests…', () => editChecks(found.project, load), { class: 'low' })
          : running
            ? button('Stop', act('stop'), { class: 'low' })
            : [
                unset ? button('Set up this copy', act('run', { setup: true }), { class: 'low' }) : '',
                checks.length
                  ? button(checks.some((c) => c.last) ? 'Run checks again' : 'Run checks', act('run'), {
                      class: 'low',
                      title: 'Runs the project’s own code, with your rights',
                    })
                  : '',
              ];
    const unfold =
      some && !found.closed
        ? h(
            'button',
            {
              type: 'button',
              class: 'unfold',
              'aria-expanded': String(!!open),
              onclick: () => {
                shown = !open;
                draw();
              },
            },
            icon('right', 's'),
            sign(how),
            h('b', {}, 'Checks'),
            h('span', { class: 'came' }, words),
          )
        : h('p', { class: 'quiet' }, found.closed || 'This project has no checks yet.');
    keyed(el, [
      {
        key: 'head',
        sign: JSON.stringify([found, open, wrong]),
        make: () => h('div', { class: 'line-of-checks' }, unfold, h('div', { class: 'acts' }, buttons)),
      },
      ...(wrong ? [{ key: 'wrong', sign: wrong, make: () => h('p', { class: 'error', role: 'alert' }, wrong) }] : []),
      ...(open && lines
        ? [
            { key: 'lines', sign: JSON.stringify([setup, checks]), make: () => h('ul', {}, lines) },
            {
              key: 'about',
              sign: `${bad.length}${running}`,
              make: () =>
                h(
                  'p',
                  { class: 'quiet small' },
                  here
                    ? 'They run the project’s own code, with your rights. '
                    : 'Checks are run on the computer that OpenTeam runs on. ',
                  bad.length && !running ? linkButton('Ask for a repair', () => ask(bad)) : '',
                  here && !running ? linkButton('Change them…', () => editChecks(found.project, load)) : '',
                ),
            },
          ]
        : []),
    ]);
    el.hidden = !some && found.plain; // papers need no tests; "Automatic tests" of the project still offers them
  }
  async function load() {
    try {
      found = await api(address);
    } catch {
      return;
    } // the changes themselves say when nothing can be read
    if (!found.project) return;
    draw();
    if (found.running)
      setTimeout(() => {
        if (el.isConnected) load();
      }, 1000);
  }
  // A member may have run them, or changed the files that they were run for.
  function update() {
    const now = JSON.stringify(rooms().map((r) => [r.room.id, r.runs.at(-1)?.state, r.room.tasks?.done]));
    if (now !== asked) {
      asked = now;
      load();
    }
  }
  return { el, update };
}
