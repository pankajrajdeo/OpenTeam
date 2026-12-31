// Which members have a tool server or a skill. It is the same list as in the settings of a member, seen from the other side.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { app, named } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';

// what: 'tools' or 'skills'
export const having = (what, name) =>
  named()
    .filter((m) => m[what]?.includes(name))
    .map((m) => label(m.name));

export function giving(what, name, done = () => {}) {
  const members = named();
  const problem = h('p', { class: 'error', role: 'alert', hidden: true });
  if (!members.length)
    return h(
      'p',
      { class: 'quiet' },
      'There is no member with a name yet. ',
      h('a', { href: '#settings=members' }, 'Add one'),
      ', then give it to them here.',
    );
  const ticks = members.map((m) => {
    const able = what === 'skills' || app.me.harnesses[m.harness]?.tools;
    const tick = h('input', { type: 'checkbox', value: m.name, disabled: !able });
    tick.checked = Boolean(m[what]?.includes(name));
    return [
      tick,
      h(
        'label',
        { class: 'tickrow' },
        tick,
        h('span', {}, label(m.name)),
        h(
          'small',
          {},
          able
            ? [label(m.harness), m.role].filter(Boolean).join('. ')
            : `${label(m.harness)} cannot use tool servers here`,
        ),
      ),
    ];
  });
  const box = h(
    'fieldset',
    { class: 'giving' },
    h('legend', { class: 'sr' }, 'Members who have it'),
    ticks.map(([, row]) => row),
  );
  // One after the other: two quick ticks must not overwrite each other.
  let last = Promise.resolve();
  box.addEventListener('change', (e) => {
    const { target } = e;
    last = last.then(async () => {
      problem.hidden = true;
      try {
        await api('/api/give', {
          what,
          name,
          members: ticks.filter(([tick]) => tick.checked).map(([tick]) => tick.value),
        });
        await hooks.reload();
        done();
      } catch (error) {
        target.checked = !target.checked;
        problem.textContent = error.message;
        problem.hidden = false;
      }
    });
  });
  return h('div', {}, box, problem);
}
