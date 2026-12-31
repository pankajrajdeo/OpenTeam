// One skill that is here: what it says, who has it, and for those kept in OpenTeam a newer version and removing it.
import { h } from '../../../parts/element.js';
import { button, plainButton, submitForGood } from '../../../parts/button.js';
import { form } from '../../../parts/field.js';
import { bones, failed } from '../../../parts/notice.js';
import { state } from '../../../parts/state.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { api } from '../../../app/server.js';
import { backTo, titled } from '../page.js';
import { giving, having } from '../giving.js';
import { contents, programs, steering } from './contents.js';
import { changed, origin, read, show, skills } from './data.js';

function remove(s) {
  const who = having('skills', s.name);
  dialog(
    `Remove ${s.name}?`,
    form(
      async () => {
        await api('/api/skills/remove', { name: s.name });
        close();
        show();
        await changed();
      },
      h(
        'p',
        {},
        `${s.source?.from === 'folder' ? 'The copy in OpenTeam is deleted. The folder it came from stays as it is.' : 'It is deleted from OpenTeam.'}${who.length ? ` ${who.join(', ')} will no longer have it.` : ''}`,
      ),
      h('div', { class: 'acts' }, cancel(), submitForGood('Remove')),
    ),
  );
}

function newer(s, said) {
  const look = button('Look for a newer version', async () => {
    look.disabled = true;
    said.replaceChildren(state('doing', 'Asking GitHub'));
    try {
      const found = await api('/api/skills/newer', { name: s.name });
      if (found.changes.length) read(found);
      else said.replaceChildren(state('done', 'You have the newest version'));
    } catch (error) {
      said.replaceChildren(h('span', { class: 'error' }, error.message));
    }
    look.disabled = false;
  });
  return look;
}

// The text of a skill is read once and kept until the list of skills is another one.
const texts = new Map();
let of = null;

export function paintSkill(box, name) {
  if (of !== skills.all) {
    of = skills.all;
    texts.clear();
  }
  const s = skills.all.find((x) => x.name === name);
  if (!s) {
    box.append(backTo('skills', 'Skills'), titled(name), h('p', {}, 'There is no skill with this name any more.'));
    return;
  }
  const said = h('p', { class: 'small', role: 'status' });
  const ours = s.from === 'OpenTeam';
  const known = texts.has(name);
  const inside = texts.get(name) ?? h('div', { class: 'stacked' }, bones('Reading the skill', 5));
  texts.set(name, inside);
  const fill = async () => {
    try {
      const all = await api(`/api/skills/one?name=${encodeURIComponent(name)}`);
      inside.replaceChildren(...[steering(all), programs(all), ...contents(all)].filter(Boolean));
    } catch (error) {
      inside.replaceChildren(failed(error, fill));
    }
  };
  box.append(
    backTo('skills', 'Skills'),
    titled(s.name),
    h('p', {}, s.description || 'It does not say what it is for.'),
    h(
      'p',
      { class: 'small quiet' },
      `${origin(s)}, at `,
      h('span', { class: 'mono' }, s.folder),
      ours ? '' : '. OpenTeam only reads it. It is changed or removed there.',
    ),
    ours
      ? h(
          'div',
          { class: 'acts under left' },
          s.source?.from === 'github' ? newer(s, said) : '',
          plainButton('Remove', () => remove(s), { class: 'bad' }),
        )
      : '',
    said,
    h('h3', {}, 'Who has it'),
    giving('skills', name),
    inside,
  );
  if (!known) fill();
}
