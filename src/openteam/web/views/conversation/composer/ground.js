// What the message box stands on: the project, the branch when it is not the usual one, and what the team may do.
import { $, h, icon } from '../../../parts/element.js';
import { app } from '../../../app/state.js';
import { branches, branchesNow } from '../../project/projects.js';
import { choice, setting } from '../compose.js';
import { linked } from '../links.js';
import { ACCESS } from './choosers.js';
import { drawModel } from './model.js';
import { drawSecond } from './second.js';

let asked = ''; // the conversation and the project whose branch was looked up

// Each has the icon that it has everywhere, and says in full what the few words mean.
function put(id, about, parts, full) {
  const el = $(id);
  const key = `${full}|${parts.join()}`;
  if (el.dataset.key === key) return;
  el.dataset.key = key;
  el.replaceChildren(
    ...parts.map(([sign, words]) =>
      h('span', { class: `on-${sign}` }, icon(sign, 's'), h('span', { class: 'cut' }, words)),
    ),
    icon('chevron', 's'),
  );
  el.setAttribute('aria-label', `${about}: ${full}`);
  el.title = full;
}

// Where in the project, when it is not simply its folder on the usual branch.
function branch(room, name) {
  if (!name) return null;
  if (app.id ? room.copy : choice.copy || linked()?.copy) {
    const from = !app.id && choice.copy && choice.branch;
    // A removed copy says so where it was named, for whoever comes back later; the way back is in the menu of the folder.
    if (app.id && room.copy_gone)
      return [
        'sheets',
        'Copy removed',
        'the separate copy was removed. “Bring the copy back” is in the menu of the folder',
      ];
    return [
      'sheets',
      from ? `Copy of ${from}` : 'Separate copy',
      from ? `a separate copy of ${from}` : room?.branch ? `a separate copy on ${room.branch}` : 'a separate copy',
    ];
  }
  if (asked !== `${app.id} ${name}`) {
    asked = `${app.id} ${name}`;
    branches(name, true).then(drawGround);
  }
  const { current, usual } = branchesNow(name) ?? {};
  return current && usual && current !== usual ? ['branch', current, current] : null;
}

export function drawGround() {
  const { room, project, access, web } = setting();
  const name = app.id ? room?.project : project?.name;
  $('ground').hidden = !app.me || !!app.dictating || (app.id && !app.talk);
  const none = app.id ? 'No project' : 'Choose a folder…';
  put('place', 'Where your team works', [['folder', name || none]], name || none);
  const at = branch(room, name);
  const hides = !at && document.activeElement === $('branch');
  $('branch').hidden = !at;
  if (hides) $('place').focus();
  if (at) put('branch', 'Branch', [at.slice(0, 2)], at[2]);
  const [words, sign] = name ? ACCESS[access] : ['Only talks', 'say'];
  put(
    'access',
    'What your team may do',
    [[sign, words], ...(web ? [] : [['web', 'No web']])],
    `${words}${web ? '' : ', does not read the web'}`,
  );
  $('access').classList.toggle('far', !!name && ['write', 'edits', 'auto'].includes(access));
  drawSecond();
  drawModel();
  fit();
}

// Where the row is too narrow for all of it, words give way to their signs, the least needed first. In which folder the team works and what
// it may do there always stay in words: a long name of a folder is cut, and what still does not fit goes to a second line.
const LESS = ['#model .effort', '#second', '#branch', '#model .nearly', '#model', '#access .on-web'];
let fitted = '';
function fit() {
  const row = $('ground');
  const now = [row.clientWidth, ...[...row.children].map((el) => `${el.hidden}${el.textContent}`)].join('|');
  if (now === fitted || !row.clientWidth) return;
  fitted = now;
  row.classList.remove('tight', 'wraps');
  for (const selector of LESS) row.querySelector(selector)?.classList.remove('tiny');
  for (const selector of LESS) {
    if (row.scrollWidth <= row.clientWidth) break;
    row.querySelector(selector)?.classList.add('tiny');
  }
  row.classList.toggle('tight', row.scrollWidth > row.clientWidth);
  row.classList.toggle('wraps', row.scrollWidth > row.clientWidth);
}
new ResizeObserver(() => fit()).observe($('ground'));
document.fonts?.ready.then(() => {
  fitted = '';
  fit();
});
