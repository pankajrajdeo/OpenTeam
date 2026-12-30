// A field with its label, and a form that says beside the field what is wrong with it.
import { h, icon } from './element.js';
import { busy } from './button.js';

let made = 0;
export function field(words, control, hint = '') {
  control.id ||= `field-${++made}`;
  const about = hint ? h('small', { id: `${control.id}-about` }, hint) : '';
  if (hint) control.setAttribute('aria-describedby', about.id);
  return h('div', { class: 'f' }, h('label', { for: control.id }, words), control, about);
}

export const search = (name, placeholder, more = {}) => h('span', { class: 'with-i' }, icon('search', 's'), h('input', { type: 'search', 'aria-label': name, placeholder, autocomplete: 'off', ...more }));

// An error that belongs to one field of a form: throw wrong('name', 'There is …').
export const wrong = (name, message) => Object.assign(new Error(message), { field: name });

// form(send, ...fields, foot): `send` gets the FormData. Its error stands over the foot, and at the field it is about.
export function form(send, ...content) {
  const problem = h('p', { class: 'error', role: 'alert', id: `field-${++made}`, hidden: true });
  const el = h('form', { method: 'dialog' }, ...content.slice(0, -1), problem, content.at(-1));
  const clear = () => {
    problem.hidden = true;
    for (const x of el.querySelectorAll('[aria-invalid]')) { x.removeAttribute('aria-invalid'); x.removeAttribute('aria-errormessage'); }
  };
  el.addEventListener('input', () => { if (!problem.hidden) clear(); });
  el.addEventListener('submit', (e) => {
    e.preventDefault();
    const button = e.submitter ?? el.querySelector('[type=submit]');
    busy(button, async () => {
      clear();
      try { await send(new FormData(el)); } catch (error) {
        problem.textContent = error.message;
        problem.hidden = false;
        // The server does not say which field it means. With one field there is no doubt.
        const written = [...el.querySelectorAll('input:not([type=checkbox], [type=radio], [type=hidden]), textarea')].filter((x) => x.offsetParent);
        const at = error.field ? el.elements[error.field] : written.length === 1 ? written[0] : null;
        if (!at) return;
        at.setAttribute('aria-invalid', 'true');
        at.setAttribute('aria-errormessage', problem.id);
        at.focus();
      }
    });
  });
  return el;
}
