// What is in a skill: its text and its files. All of it is shown as text; nothing in it is opened or run.
import { h } from '../../../parts/element.js';
import { count, visible } from '../../../parts/words.js';
import { caution, note } from '../../../parts/notice.js';
import { size } from '../../../parts/words.js';

// What the skill does to a reader that its text alone does not show: hidden characters, sentences aimed at an agent.
export const steering = (s) => (s.warnings?.length ? caution(`Read it with care. ${s.warnings.join(' ')}`) : '');

export function programs(s) {
  const n = s.files.filter((f) => f.program).length;
  return n
    ? note(
        `${n === 1 ? 'One of its files is a program' : `${n} of its files are programs`}. A member with this skill may run ${n === 1 ? 'it' : 'them'} on this computer.`,
      )
    : '';
}

export function contents(s) {
  const files = h(
    'ul',
    { class: 'contents' },
    s.files.map((f) =>
      h(
        'li',
        {},
        h('span', { class: 'mono' }, visible(f.path)),
        f.program ? h('strong', {}, 'Program') : '',
        h('span', { class: 'quiet' }, size(f.size)),
      ),
    ),
  );
  return [
    h('h3', {}, 'What it tells a member'),
    h('pre', { class: 'skill-text', tabindex: '0', role: 'region', 'aria-label': 'SKILL.md' }, visible(s.text)),
    s.cut ? h('p', { class: 'small quiet' }, 'Only the first 200,000 characters are shown.') : '',
    h('h3', {}, count(s.files.length, 'file')),
    s.files.length > 12 ? h('details', {}, h('summary', {}, 'Show the files'), files) : files,
  ];
}
