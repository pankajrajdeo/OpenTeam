// What was found in a folder, a zip file, on GitHub or in a text, to be read before it is added.
import { h, icon } from '../../../parts/element.js';
import { count } from '../../../parts/words.js';
import { button, linkButton, mainButton, plainButton } from '../../../parts/button.js';
import { row, rows } from '../../../parts/row.js';
import { badNote, note } from '../../../parts/notice.js';
import { diffView } from '../../../parts/diff.js';
import { api } from '../../../app/server.js';
import { backTo, redraw, scrollUp, titled } from '../page.js';
import { contents, programs, steering } from './contents.js';
import { changed, show, skills, where } from './data.js';

const place = (source) =>
  ({
    github: () => source.url.replace('https://', '') + (source.path ? `/${source.path}` : ''),
    folder: () => source.path,
    zip: () => source.name,
    text: () => 'what you wrote',
  })[source.from]();

function changes(look) {
  const said = { new: 'New', gone: 'Removed', changed: 'Changed' };
  return [
    h('h3', {}, `${count(look.changes.length, 'file')} different`),
    ...look.changes.map((c) =>
      h(
        'details',
        { class: 'filechange', open: look.changes.length < 4 || c.path === 'SKILL.md' },
        h(
          'summary',
          {},
          h('span', { class: 'mono' }, c.path),
          ` ${said[c.state]}`,
          c.program ? h('strong', {}, ' Program') : '',
        ),
        c.diff == null
          ? h('p', { class: 'small quiet' }, 'This file is not text or too large, so its changes are not shown.')
          : diffView(c.diff),
        c.cut ? h('p', { class: 'small quiet' }, 'Only the first 3,000 lines are shown.') : '',
      ),
    ),
  ];
}

function one(box, look, s) {
  const problem = h('p', { class: 'error', role: 'alert', hidden: true });
  const replaces = s.there === 'OpenTeam';
  const add = async (e) => {
    const el = e.currentTarget;
    el.disabled = true;
    problem.hidden = true;
    try {
      const { added } = await api('/api/skills', { token: look.token, path: s.path, replace: replaces });
      s.added = true;
      await changed();
      if (look.skills.length > 1) {
        look.reading = null;
        redraw();
      } else {
        skills.look = null;
        show(added);
      }
    } catch (error) {
      problem.textContent = error.message;
      problem.hidden = false;
      el.disabled = false;
    }
  };
  const words = look.changes
    ? 'Take over the newer version'
    : replaces
      ? 'Replace the one in OpenTeam'
      : 'Add this skill';
  box.append(
    look.skills.length > 1
      ? linkButton(
          [icon('back'), `All ${look.skills.length} skills`],
          () => {
            look.reading = null;
            redraw();
          },
          { class: 'way-back' },
        )
      : backTo('skills', 'Skills'),
    titled(s.name),
    h('p', {}, s.description || 'It does not say what it is for. Members choose a skill by that.'),
    h(
      'p',
      { class: 'small quiet' },
      look.changes
        ? `The newer version at ${place(look.source)}. It is not taken over yet.`
        : `${look.source.from === 'text' ? '' : `From ${place(look.source)}. `}It is not added yet. Read it first: a member follows what it says.`,
    ),
    s.problem
      ? badNote(s.problem)
      : replaces && !look.changes
        ? note(`There is a skill ${s.name} in OpenTeam already. This one would take its place.`)
        : s.there && !replaces
          ? note(`There is a skill ${s.name} ${where(s.there)} too. Members would use this one from then on.`)
          : '',
    look.links
      ? h(
          'p',
          { class: 'small quiet' },
          `${count(look.links, 'link')} to other places ${look.links === 1 ? 'was' : 'were'} left out.`,
        )
      : '',
    steering(s),
    programs(s),
    problem,
    h(
      'div',
      { class: 'acts under left' },
      s.problem ? '' : mainButton(words, add),
      plainButton(look.changes ? 'Keep the one I have' : 'Do not add it', () => {
        if (look.skills.length > 1) {
          look.reading = null;
          redraw();
        } else show(look.changes ? s.name : undefined);
      }),
    ),
    ...(look.changes ? changes(look) : []),
    ...contents(s),
  );
}

export function paintReading(box) {
  const { look } = skills;
  if (!look) {
    box.append(
      backTo('skills', 'Skills'),
      titled('Read a skill'),
      h('p', {}, 'Nothing is open here any more. Choose the skill again.'),
    );
    return;
  }
  const s = look.skills.length === 1 ? look.skills[0] : look.skills.find((x) => x.path === look.reading);
  if (s) {
    one(box, look, s);
    return;
  }
  box.append(
    backTo('skills', 'Skills'),
    titled(`${look.skills.length} skills found`),
    h('p', {}, `In ${place(look.source)}. Read the ones you want, and add them one by one.`),
    rows(
      look.skills.map((x) =>
        row({
          title: x.name,
          about: h('span', { class: 'two' }, x.description || 'No description'),
          end: x.added
            ? h('span', { class: 'quiet' }, 'Added')
            : button(
                'Read',
                () => {
                  look.reading = x.path;
                  redraw();
                  scrollUp();
                },
                { 'aria-label': `Read ${x.name}` },
              ),
        }),
      ),
    ),
  );
}
