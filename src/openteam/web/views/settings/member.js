// A member: the form to add or change one, and taking one out.
import { h } from '../../parts/element.js';
import { label } from '../../parts/words.js';
import { button, submit } from '../../parts/button.js';
import { field, form } from '../../parts/field.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { GROUPS } from '../../parts/faces.js';
import { pictureOf } from '../../parts/face.js';
import { picturePicker } from '../../parts/picture.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { accountField, engine, extras, helpers, skills } from './fields.js';
import { toUndo, undo } from './page.js';

const give = (who, picture) => api('/api/pictures', { who, picture });
const keep = async (data) => (await api('/api/pictures', { data })).picture;

// The first ready-made picture that nobody has, as the server would give it.
const unused = () => {
  const taken = Object.values(app.me.pictures);
  return GROUPS.flatMap(([, all]) => all.map(([id]) => id)).find((id) => !taken.includes(id)) ?? null;
};

// The picture of the Team lead ("lead") or of the person ("human").
export function editPicture(who) {
  const picture = picturePicker({
    name: who,
    now: pictureOf(who),
    none: who === 'lead' ? 'The mark of OpenTeam' : 'No picture',
    keep,
    open: true,
  });
  dialog(
    who === 'lead' ? 'Picture of the Team lead' : 'Your picture',
    form(
      async () => {
        await give(who, picture.value());
        close();
        await hooks.reload();
      },
      picture.el,
      h('div', { class: 'acts' }, cancel(), submit('Save')),
    ),
  );
}

// At once and with "Undo": nothing is lost, and what the member said stays.
async function remove(member) {
  const { name, harness, model, effort, role, account, web, sub } = member;
  const picture = pictureOf(name);
  await api(`/api/members/${encodeURIComponent(name)}/delete`, {});
  await hooks.reload();
  undo(`${label(name)} is removed. What it said stays in the conversations.`, async () => {
    await api('/api/members', {
      name,
      harness,
      model,
      effort,
      role,
      account,
      web,
      sub,
      skills: member.skills ?? [],
      tools: member.tools ?? [],
    });
    await give(name, picture);
    await hooks.reload();
  });
}

export function editMember(member, harness) {
  const account = h('div', {});
  const picked = engine(member ?? { harness }, {
    onAgent: (name) => {
      accounts();
      may.draw(name);
      reach.draw(name);
    },
  });
  const accounts = () =>
    account.replaceChildren(
      accountField(
        picked.harness.value,
        picked.harness.value === member?.harness ? member.account : null,
        picked.forLogin,
      ),
    );
  const [may, own, reach] = [helpers(member?.sub), skills(member?.skills), extras(member)];
  const picture = picturePicker({
    name: member?.name ?? '',
    now: member ? pictureOf(member.name) : unused(),
    none: 'The first letter',
    keep,
  });
  const gone = member
    ? button(
        'Remove',
        async () => {
          try {
            await remove(member);
            close();
            toUndo();
          } catch (error) {
            said.textContent = error.message;
          }
        },
        { class: 'plain bad first' },
      )
    : '';
  const said = h('p', { class: 'error', role: 'alert' });
  // Only what names a member and says what it is good at stands open; the rest too, once one of it is not the usual.
  const [, modelField, typedField, effortField] = picked.all;
  const unusual = !!(
    member &&
    (member.model ||
      member.effort ||
      member.account ||
      member.sub ||
      member.web === false ||
      member.skills?.length ||
      member.tools?.length)
  );
  dialog(
    member ? `Change ${label(member.name)}` : 'New member',
    form(
      async (data) => {
        const { picture: _, ...body } = Object.fromEntries([...data].map(([k, v]) => [k, String(v).trim() || null]));
        await api('/api/members', {
          ...body,
          skills: own.value(),
          ...reach.value(),
          sub: may.value(),
          was: member?.name,
        });
        await give(body.name, picture.value());
        close();
        await hooks.reload();
      },
      picture.el,
      field(
        'Name',
        h('input', {
          oninput: (e) => picture.rename(e.target.value),
          name: 'name',
          value: member?.name ?? '',
          required: true,
          maxlength: 24,
          pattern: '[A-Za-z][A-Za-z0-9_\\-]*',
          title: 'One word of plain letters (A to Z), digits, - or _, for example Zoe.',
          autocomplete: 'off',
          spellcheck: 'false',
          placeholder: 'Ada…',
        }),
        'One word of up to 24 letters, A to Z. Write @ and the name to ask this member.',
      ),
      picked.all[0],
      field(
        'Good at (optional)',
        h(
          'textarea',
          {
            name: 'role',
            maxlength: 1000,
            rows: 2,
            dir: 'auto',
            placeholder: 'Finds mistakes that tests do not catch…',
          },
          member?.role ?? '',
        ),
        'The lead reads this when it chooses who does what.',
      ),
      h(
        'details',
        { class: 'more', open: unusual },
        h('summary', {}, 'Advanced'),
        h('div', { class: 'stacked' }, modelField, typedField, effortField, account, reach.box, may.box, own.box),
      ),
      said,
      h('div', { class: 'acts' }, gone, cancel(), submit(member ? 'Save' : 'Add member')),
    ),
  );
  accounts();
  may.draw(picked.harness.value);
  reach.draw(picked.harness.value);
}
