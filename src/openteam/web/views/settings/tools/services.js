// The list of services with a tool server of their own, with a field to find one. Choosing one opens the form, filled in.
import { h } from '../../../parts/element.js';
import { brand } from '../../../parts/brand.js';
import { search } from '../../../parts/field.js';
import { row, rows } from '../../../parts/row.js';
import { button } from '../../../parts/button.js';
import { count } from '../../../parts/words.js';
import { cancel, dialog } from '../../../parts/dialog.js';
import { HOW, matching, tools } from './data.js';
import { edit } from './form.js';

export function services(words = '') {
  const list = h('div', { class: 'services' });
  const said = h('p', { class: 'small quiet', role: 'status' });
  const line = (s) => {
    const have = tools.all?.some((t) => (s.url ? t.url === s.url : t.name === s.name));
    return row({ front: brand(s.name), title: s.title, about: `${s.about} · ${s.gh ? 'Needs a key, or your gh sign-in' : HOW[s.how]}`,
      end: have ? h('span', { class: 'small quiet' }, 'Added') : button('Connect', () => edit(null, s), { 'aria-label': `Connect ${s.title}` }) });
  };
  const draw = () => {
    const found = matching(find.value);
    said.textContent = found.length ? count(found.length, 'service') : 'No service in this list. Add it by its address under Add.';
    list.replaceChildren(rows(found.map(line)));
  };
  const box = search('Find a service', 'Tickets, calendar, payments …', { value: words });
  const find = box.querySelector('input');
  find.addEventListener('input', draw);
  draw();
  dialog('Connect a service', h('div', { class: 'stacked find-service' }, box, said, list, h('div', { class: 'acts' }, cancel())));
  find.focus();
}
