// One task in the dialog: what it is, how it went, and what the person can do with it. And a new one.
import { h, icon } from '../../parts/element.js';
import { button, plainButton, submit } from '../../parts/button.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { state } from '../../parts/state.js';
import { markdown } from '../../parts/text.js';
import { label, lasted, list, used, visible, when } from '../../parts/words.js';
import { named, ready } from '../../app/state.js';
import { hrefOf } from '../../app/address.js';
import { api } from '../../app/server.js';
import { afterWords, standing } from './board.js';

const act = (task, body) => api(`/api/todo/${task.id}`, body);

// Who can be given a task: the members of the project, or everybody when it has not chosen any; the people; the team decides.
async function hands(project, crew) {
  const kept = project ? (await api(`/api/todo?project=${encodeURIComponent(project)}`).catch(() => ({}))).crew : null;
  const members = kept?.members.length ? kept.members : [...new Set([...named().map((m) => m.name), ...ready()])];
  return [
    ...(crew ? [['crew', 'The team decides']] : []),
    ...members.map((n) => [n, label(n)]),
    ['person', 'You'],
    ...(kept?.people ?? []).map((p) => [p.name, p.name]),
  ];
}
const select = (name, options, value) => {
  const el = h(
    'select',
    { name },
    options.map(([v, words]) => h('option', { value: v }, words)),
  );
  if (value != null) el.value = value;
  return el;
};
const whom = (task) => (task.kind === 'crew' ? 'crew' : (task.who ?? 'person'));

export async function addTask({ room = null, project = null, tasks = [], done }) {
  const options = await hands(project, !room);
  const made = crypto.randomUUID();
  const open = tasks.filter((t) => t.room === room && !['done', 'dropped'].includes(t.state));
  dialog(
    'Add a task',
    form(
      async (data) => {
        const after = Number(data.get('after'));
        await api('/api/todo', {
          ...(room ? { room } : { project }),
          title: data.get('title'),
          text: data.get('text'),
          for: data.get('for'),
          ...(after && { after: [after] }),
          request_id: made,
        });
        close();
        done();
      },
      field(
        'What is to be done',
        h('input', { name: 'title', required: true, maxlength: 120, autocomplete: 'off', dir: 'auto' }),
      ),
      field('More about it (optional)', h('textarea', { name: 'text', rows: 3, maxlength: 20000, dir: 'auto' })),
      field('Who does it', select('for', options), room ? '' : 'It stays on the list until you start it.'),
      room && open.length
        ? field(
            'When it begins',
            select('after', [['', 'At once'], ...open.map((t) => [t.number, `After “${t.title}”`])]),
          )
        : '',
      h('div', { class: 'acts' }, cancel(), submit('Add task')),
    ),
  );
}

function facts(task, all, told) {
  const [, kind, about] = standing(task, all);
  const who = task.kind === 'crew' ? 'The team' : label(task.who ?? 'human');
  const says = {
    done: 'Done',
    doing: about || 'Being done',
    failed: 'It did not come through',
    stopped: about,
    waits: about,
    next: task.state === 'planned' ? 'Waits for your yes to the plan' : about || 'Not begun',
    yours: 'Waits for you',
  }[kind];
  const spent =
    task.state === 'done' && task.started && task.ended && task.kind === 'member'
      ? `, took ${lasted(task.started, task.ended)}`
      : '';
  const talk = task.room ? h('a', { href: hrefOf(task.room), onclick: close }, task.talk ?? 'its conversation') : '';
  return [
    h(
      'p',
      { class: 'task-state' },
      state(kind === 'waits' ? 'next' : kind, says),
      (task.yours && !task.who) || task.terminal
        ? ''
        : h(
            'span',
            { class: 'quiet' },
            `${who}${spent}`,
            kind === 'doing' && task.progress ? [', said at ', when(task.progress_at)] : '',
          ),
    ),
    task.text ? h('div', { class: 'prose', dir: 'auto' }, markdown(task.text)) : '',
    task.done_when ? h('div', { class: 'prose', dir: 'auto' }, markdown(`**Finished when** ${task.done_when}`)) : '',
    task.after.length && kind !== 'waits'
      ? h('p', { class: 'small quiet' }, afterWords({ ...task, waits_for: task.after }, all))
      : '',
    task.error && kind !== 'done' ? h('p', { class: 'error' }, visible(task.error)) : '',
    task.result
      ? h(
          'section',
          { class: 'task-result' },
          h('h3', {}, 'What came of it'),
          h('div', { class: 'prose', dir: 'auto' }, markdown(task.result)),
        )
      : '',
    task.files.length
      ? h(
          'p',
          { class: 'small', dir: 'auto' },
          h('b', {}, 'Changed: '),
          list(task.files.slice(0, 8)),
          task.files.length > 8 ? ` and ${task.files.length - 8} more` : '',
          task.word === 'done, not checked' ? '. Nobody checked it yet.' : '',
        )
      : '',
    used(task.used) ? h('p', { class: 'small quiet' }, used(task.used)) : '',
    told && talk ? h('p', { class: 'small quiet' }, 'From ', talk) : '',
  ];
}

// `see` opens the work of a member; `told` says which conversation the task is from.
export async function openTask(task, all, { done, see, told = false, again = false }) {
  const after = async (work) => {
    await work;
    close();
    done();
  };
  const dropped = task.state === 'dropped';
  const finished = ['done', 'failed', 'stopped'].includes(task.state) || dropped;
  const going = ['doing', 'joining'].includes(task.state);
  const loose = !task.room && task.kind !== 'person'; // on the list of the project, and nobody began it
  const leave = () => plainButton('Leave it out', (e) => tried(e, act(task, { do: 'drop' })), { class: 'first' });
  const work =
    task.child_room && see
      ? button(going ? 'See the work' : 'See how it went', () => {
          close();
          see(task);
        })
      : '';
  const tried = async (e, asked) => {
    const el = e.currentTarget;
    el.disabled = true;
    try {
      await after(asked);
    } catch (error) {
      el.disabled = false;
      el.closest('form, .acts').before(h('p', { class: 'error', role: 'alert' }, error.message));
    }
  };
  const box = (...more) => dialog(task.title, h('div', { class: 'task' }, facts(task, all, told)), ...more);
  const foot = (...more) => h('div', { class: 'acts' }, more);
  const shut = () => plainButton('Close', close);
  if (going)
    return box(
      foot(
        task.state === 'doing'
          ? plainButton([icon('stop', 's'), 'Stop'], (e) => tried(e, act(task, { do: 'stop' })), { class: 'first bad' })
          : '',
        work,
        shut(),
      ),
    );
  if (task.state === 'planned')
    return box(
      h('p', { class: 'quiet small' }, 'To change the plan, write in the message box what should be different.'),
      foot(shut()),
    );
  if (task.kind === 'person' && !finished) {
    const aside = task.terminal
      ? plainButton('Give it back', (e) => tried(e, act(task, { do: 'give_back' })), { class: 'first' })
      : leave();
    return box(
      form(
        (data) => after(act(task, { do: 'done', result: data.get('result') })),
        field(
          task.who
            ? `${task.who}’s answer, or what came of it (optional)`
            : 'Your answer, or what came of it (optional)',
          h('textarea', { name: 'result', rows: 3, maxlength: 20000, dir: 'auto' }),
          task.room ? 'The team reads it and goes on.' : '',
        ),
        foot(aside, cancel(), submit('Mark as done')),
      ),
    );
  }
  if (finished && (task.kind === 'person' || dropped))
    return box(
      foot(
        button('Take it up again', (e) => tried(e, act(task, { do: 'open' })), { class: 'first' }),
        work,
        shut(),
      ),
    );
  const options = await hands(task.project, task.kind === 'crew');
  const who = select(
    'who',
    options.some(([n]) => n === whom(task)) ? options : [[whom(task), label(whom(task))], ...options],
    whom(task),
  );
  if (finished) {
    if (task.state === 'done' && !again)
      return box(
        foot(
          button('Do it again', () => openTask(task, all, { done, see, told, again: true }), { class: 'first' }),
          work,
          shut(),
        ),
      );
    return box(
      form(
        (data) =>
          after(
            act(task, {
              do: 'again',
              text: data.get('text'),
              ...(data.get('who') !== whom(task) && { who: data.get('who') }),
            }),
          ),
        field(
          'What should be different? (optional)',
          h('textarea', { name: 'text', rows: 2, maxlength: 20000, dir: 'auto' }),
        ),
        field('Who does it', who),
        foot(task.state === 'done' ? '' : leave(), work, cancel(), submit('Do it again')),
      ),
    );
  }
  const change = (data) =>
    act(task, {
      do: 'change',
      title: data.get('title'),
      text: data.get('text'),
      ...(data.get('who') !== whom(task) && { who: data.get('who') }),
    });
  const start = async (data) => {
    await change(data);
    location.hash = `room=${encodeURIComponent((await act(task, { do: 'start' })).room)}`;
  };
  const save = button('Save', (e) => {
    const { form: filled } = e.currentTarget;
    if (filled.reportValidity()) tried(e, change(new FormData(filled)));
  });
  return box(
    form(
      (data) => after((loose ? start : change)(data)),
      field(
        'Task',
        h('input', {
          name: 'title',
          required: true,
          maxlength: 120,
          value: task.title,
          autocomplete: 'off',
          dir: 'auto',
        }),
      ),
      field(
        'More about it (optional)',
        h('textarea', { name: 'text', rows: 3, maxlength: 20000, dir: 'auto' }, task.text ?? ''),
      ),
      field('Who does it', who),
      foot(leave(), cancel(), loose ? save : '', submit(loose ? 'Start' : 'Save')),
    ),
  );
}
