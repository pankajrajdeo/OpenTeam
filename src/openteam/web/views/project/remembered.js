// The tab "Remembered": what every member knows about the project. Members add to it by themselves and the person can undo that;
// what came in with text of others waits here for their yes. Below the lines stand the longer notes.
import { h, icon } from '../../parts/element.js';
import { busy, button, iconButton, linkButton, submit, unread } from '../../parts/button.js';
import { field, form } from '../../parts/field.js';
import { keyed } from '../../parts/keyed.js';
import { pick } from '../../parts/menu.js';
import { YEAR, label, visible } from '../../parts/words.js';
import { api } from '../../app/server.js';
import { hrefOf } from '../../app/address.js';
import { hooks } from '../../app/hooks.js';
import { forWhom, openMemory, whyWaits } from '../settings/memory.js';
import { say, sayBad } from '../said.js';

const DAY = /\s*\((\d{4}-\d\d-\d\d)(?:, ([^()]{1,60}))?\)$/;
const plain = (line) => line.replace(DAY, '').replace(/^- /, '');
const amount = new Intl.NumberFormat();
const OLD = 180 * 86400000;
const member = (name) => (name === 'your own agent' ? name : label(name));

let looked = { project: null, fresh: new Set() }; // what was new when the person came here; it stays marked while they look

export const waitsHere = (proposals, project) =>
  proposals.filter((p) => (!p.project && !p.level) || p.project === project);

export async function load(project) {
  const found = await api(`/api/memory?project=${encodeURIComponent(project)}`);
  if (looked.project !== project) looked = { project, fresh: new Set() };
  const fresh = [
    ...found.lines.filter((l) => l.new).map((l) => l.line),
    ...found.notes.filter((n) => n.new).map((n) => n.name),
  ];
  if (fresh.length) {
    for (const key of fresh) looked.fresh.add(key);
    api('/api/memory/seen', { project }).catch(() => {});
  }
  return {
    ...found,
    proposals: waitsHere(found.proposals, project),
    waiting: waitsHere(found.proposals, project).length,
  };
}

function card(p, after, project) {
  const early = unread();
  const decide = (keep) => (e) => {
    if (early(e)) return;
    busy(e.currentTarget, async () => {
      let done = true;
      try {
        await api(`/api/memory/${p.id}`, { keep });
      } catch (error) {
        done = false;
        sayBad(error.message);
      }
      await after();
      if (done && !keep)
        say('It is not kept.', async () => {
          try {
            await api(`/api/memory/${p.id}`, { back: true });
          } catch (error) {
            sayBad(error.message);
          }
          await after();
        });
    });
  };
  const title = p.rewrite
    ? 'A shorter text for all of this is proposed'
    : p.note
      ? 'Shall this note be remembered?'
      : 'Shall this be remembered?';
  return h(
    'section',
    { class: 'yours-card' },
    h('header', {}, icon('hand'), h('h2', {}, title)),
    h(
      'div',
      { class: 'inner' },
      p.rewrite
        ? ''
        : [
            p.note ? h('p', {}, h('b', { dir: 'auto' }, p.title || p.note)) : '',
            h('p', { class: 'told', dir: 'auto' }, visible(p.text)),
          ],
      p.replaces ? h('p', { class: 'quiet small', dir: 'auto' }, 'Instead of: ', h('s', {}, plain(p.replaces))) : '',
      h(
        'p',
        { class: 'quiet small', dir: 'auto' },
        [
          `From ${member(p.by)}`,
          p.project ? '' : `, ${forWhom(p)}`,
          whyWaits(p),
          p.why ? `. Why: ${p.why}` : '',
          '.',
        ].join(''),
        p.room ? [' ', h('a', { href: hrefOf(p.room) }, 'See the conversation')] : '',
      ),
    ),
    h(
      'div',
      { class: 'acts' },
      button('Do not keep it', decide(false)),
      p.rewrite
        ? button('Compare the two', () => openMemory(project))
        : button('Remember it', decide(true), { class: 'main' }),
    ),
  );
}

// Who wrote it, where, and what the person should notice about it.
function origin({ by, at, from, isNew, words = [] }) {
  return h(
    'small',
    {},
    at ? h('span', {}, YEAR.format(at)) : '',
    by && by !== 'you' ? h('span', {}, `from ${member(by)}`) : '',
    from?.room
      ? h('a', { href: `${hrefOf(from.room)}${from.seq ? `&at=${from.seq}` : ''}` }, 'from this conversation')
      : '',
    words.map((w) => h('span', {}, w)),
    isNew ? h('span', { class: 'badge' }, 'New') : '',
  );
}

const takeBack = (words, change, after) =>
  say(words, async () => {
    try {
      await api(`/api/memory/history/${change}`, {});
    } catch (error) {
      sayBad(error.message);
    }
    await after();
  });

// A note that unfolds to be read, and there changed or removed.
function note(n, project, after) {
  const inside = h('div', { class: 'note-inside' });
  const read = async () => {
    try {
      const found = await api(
        `/api/memory/note?project=${encodeURIComponent(project)}&name=${encodeURIComponent(n.name)}`,
      );
      inside.replaceChildren(
        h('p', { class: 'told', dir: 'auto' }, visible(found.text)),
        h(
          'div',
          { class: 'acts' },
          button('Edit', () => edit(found), { class: 'low', 'aria-label': `Edit the note “${n.title}”` }),
          button('Remove', remove, { class: 'plain low', 'aria-label': `Remove the note “${n.title}”` }),
        ),
      );
    } catch (error) {
      inside.replaceChildren(h('p', { class: 'error', role: 'alert' }, error.message));
    }
  };
  const edit = (found) => {
    const title = h('input', {
      name: 'title',
      maxlength: 160,
      required: true,
      autocomplete: 'off',
      dir: 'auto',
      value: found.title,
    });
    const about = h('input', { name: 'about', maxlength: 160, autocomplete: 'off', dir: 'auto', value: found.about });
    // No maxlength: it would cut what is pasted without saying so. OpenTeam refuses a text that is too long.
    const text = h('textarea', { name: 'text', rows: 10, required: true, dir: 'auto' });
    text.value = found.text;
    inside.replaceChildren(
      form(
        async () => {
          await api('/api/memory/note', {
            project,
            name: n.name,
            title: title.value,
            about: about.value,
            text: text.value,
            seen: found.text,
          });
          await read();
          await after();
        },
        field('Title', title),
        field('What it is about', about, 'Members choose the note by this.'),
        field('The note', text),
        h('div', { class: 'acts' }, button('Cancel', read, { class: 'plain' }), submit('Save')),
      ),
    );
    title.focus();
  };
  const remove = (e) =>
    busy(e.currentTarget, async () => {
      try {
        takeBack(
          'The note is removed.',
          (await api('/api/memory/note/remove', { project, name: n.name })).change,
          after,
        );
      } catch (error) {
        sayBad(error.message);
      }
      await after();
    });
  const words = [n.status === 'deprecated' && `replaced by ${n.replaced_by}`, n.stale && 'may be out of date'].filter(
    Boolean,
  );
  return h(
    'li',
    {},
    h(
      'details',
      {
        ontoggle: (e) => {
          if (e.target.open && !inside.firstChild) read();
        },
      },
      h(
        'summary',
        {},
        icon('right', 's chev'),
        h(
          'span',
          { class: 'what' },
          h('b', { dir: 'auto' }, n.title),
          n.about ? h('span', { class: 'quiet', dir: 'auto' }, n.about) : '',
          origin({ by: n.by, at: new Date(n.at * 1000), isNew: n.new || looked.fresh.has(n.name), words }),
        ),
      ),
      n.from?.room
        ? h(
            'p',
            { class: 'small' },
            h(
              'a',
              { href: `${hrefOf(n.from.room)}${n.from.seq ? `&at=${n.from.seq}` : ''}` },
              'From this conversation',
            ),
          )
        : '',
      inside,
    ),
  );
}

// What holds for all projects of the organization: read here, changed where it is kept.
function wider(org) {
  const lines = org.text.split('\n').filter((l) => l.trim());
  return h(
    'details',
    { class: 'more wider', 'data-key': 'org' },
    h('summary', {}, `For all of ${org.name}`),
    org.goal ? h('p', { dir: 'auto' }, h('strong', {}, 'Goal: '), org.goal) : '',
    lines.length
      ? h(
          'ul',
          { class: 'rows' },
          lines.map((l) =>
            h('li', {}, h('div', { class: 'r bare' }, h('span', { class: 'what', dir: 'auto' }, plain(l)))),
          ),
        )
      : h(
          'p',
          { class: 'quiet' },
          `Nothing is remembered for all of ${org.name} yet. Lines a member proposes, or that you move up from a project, appear here.`,
        ),
    h(
      'p',
      {},
      linkButton(`Open what is remembered for ${org.name}`, () => openMemory(`o:${org.name}`)),
    ),
  );
}

export function draw(box, found, again, project) {
  const after = async () => {
    await hooks.reload();
    await again();
  };
  const remove = (line) => (e) =>
    busy(e.currentTarget, async () => {
      try {
        await api('/api/memory/take-out', { project, line });
        takeBack('It is no longer remembered.', (await load(project)).history[0].id, after);
      } catch (error) {
        sayBad(error.message);
      }
      await after();
    });
  const org = found.organization;
  const moveUp = (text) => async () => {
    try {
      const { changes } = await api('/api/memory/move', { project, line: text, to: 'organization' });
      say(`It now holds for all of ${org.name}.`, async () => {
        try {
          for (const change of changes) await api(`/api/memory/history/${change}`, {});
        } catch (error) {
          sayBad(error.message);
        }
        await after();
      });
    } catch (error) {
      sayBad(error.message);
    }
    await after();
  };
  // With an organization a line can also go up to it; without one the line keeps its one button.
  const acts = (text) => {
    if (!org)
      return button('Remove', remove(text), {
        class: 'plain low',
        'aria-label': `Remove “${plain(text).slice(0, 60)}”`,
      });
    const more = iconButton(
      'more',
      `More for “${plain(text).slice(0, 60)}”`,
      () =>
        pick(more, 'More for this line', [
          { title: `Applies to all of ${org.name}`, act: moveUp(text) },
          { title: 'Remove', act: () => remove(text)({ currentTarget: more }) },
        ]),
      { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
    );
    return more;
  };
  const line = ({ line: text, from, new: isNew }) => {
    const [, day, by] = text.match(DAY) ?? [];
    const at = day && new Date(`${day}T12:00`);
    return h(
      'li',
      {},
      h(
        'div',
        { class: 'r bare' },
        h(
          'span',
          { class: 'what' },
          h('span', { dir: 'auto' }, plain(text)),
          origin({
            by,
            at,
            from,
            isNew: isNew || looked.fresh.has(text),
            words: at && Date.now() - at > OLD ? ['is it still true?'] : [],
          }),
        ),
        acts(text),
      ),
    );
  };
  const list = () => {
    const el = h('ul', { class: 'rows' });
    el.update = (lines) =>
      keyed(
        el,
        lines.map((l, i) => ({
          key: `${l.line}${lines.findIndex((x) => x.line === l.line) === i ? '' : i}`,
          sign: `${l.from?.room}${looked.fresh.has(l.line)}`,
          make: () => line(l),
        })),
      );
    return el;
  };
  const notes = () => {
    const el = h('section', {}, h('h2', {}, 'Notes'), h('ul', { class: 'rows' }));
    el.update = (all) =>
      keyed(
        el.lastChild,
        all.map((n) => ({
          key: n.name,
          sign: JSON.stringify([n.title, n.about, n.at, n.status, looked.fresh.has(n.name)]),
          make: () => note(n, project, after),
        })),
      );
    return el;
  };
  const adding = () => {
    const input = h('input', {
      name: 'text',
      maxlength: 400,
      required: true,
      autocomplete: 'off',
      dir: 'auto',
      'aria-label': 'Something to remember',
      placeholder: 'Prices are kept in cents…',
    });
    return h(
      'div',
      { class: 'add-line' },
      form(
        async () => {
          await api('/api/memory/add', { project, text: input.value });
          input.value = '';
          await after();
          input.focus();
        },
        input,
        submit('Add'),
      ),
    );
  };
  keyed(box, [
    {
      key: 'about',
      sign: '',
      make: () =>
        h(
          'p',
          { class: 'quiet' },
          'Every member knows this, whichever program it is. In a conversation you can also write “remember: …”.',
        ),
    },
    ...found.proposals.map((p) => ({ key: `p${p.id}`, sign: '', make: () => card(p, after, project) })),
    ...(org
      ? [
          { key: 'org', sign: JSON.stringify(org), make: () => wider(org) },
          { key: 'own', sign: project, make: () => h('h2', { class: 'own' }, `For ${project}`) },
        ]
      : []),
    found.lines.length
      ? { key: 'lines', sign: '', make: list }
      : { key: 'none', sign: '', make: () => h('p', {}, 'Nothing is remembered yet.') },
    { key: 'add', sign: '', make: adding },
    ...(found.notes.length ? [{ key: 'notes', sign: '', make: notes }] : []),
    {
      key: 'more',
      sign: String([...found.text].length),
      make: () =>
        h(
          'p',
          { class: 'quiet small' },
          `${amount.format([...found.text].length)} of ${amount.format(found.most)} characters. `,
          linkButton('Edit all of it, or see earlier changes', () => openMemory(project)),
        ),
    },
  ]);
  box.kept.get('lines')?.el.update(found.lines);
  box.kept.get('notes')?.el.update(found.notes);
}
