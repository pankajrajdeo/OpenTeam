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

// The same for a control that carries its own name, such as segments: the words over it are only seen.
export const group = (words, control) =>
  h('div', { class: 'f' }, h('span', { class: 'label', 'aria-hidden': 'true' }, words), control);

export const search = (name, placeholder, more = {}) =>
  h(
    'span',
    { class: 'with-i' },
    icon('search', 's'),
    h('input', { type: 'search', 'aria-label': name, placeholder, autocomplete: 'off', ...more }),
  );

// An error that belongs to one field of a form: throw wrong('name', 'There is …').
export const wrong = (name, message) => Object.assign(new Error(message), { field: name });

// form(send, ...fields, foot): `send` gets the FormData. Its error stands over the foot, and at the field it is about.
export function form(send, ...content) {
  const problem = h('p', { class: 'error', role: 'alert', id: `field-${++made}`, hidden: true });
  const el = h('form', { method: 'dialog' }, ...content.slice(0, -1), problem, content.at(-1));
  const clear = () => {
    problem.hidden = true;
    for (const x of el.querySelectorAll('[aria-invalid]')) {
      x.removeAttribute('aria-invalid');
      x.removeAttribute('aria-errormessage');
    }
  };
  el.addEventListener('input', (e) => {
    e.target.setCustomValidity?.('');
    if (!problem.hidden) clear();
  });
  // The field says itself what it takes; the browser would only say that it does not fit.
  el.addEventListener(
    'invalid',
    (e) => {
      if (e.target.validity.patternMismatch && e.target.title) e.target.setCustomValidity(e.target.title);
    },
    true,
  );
  el.addEventListener('submit', (e) => {
    e.preventDefault();
    const button = e.submitter ?? el.querySelector('[type=submit]');
    busy(button, async () => {
      clear();
      try {
        await send(new FormData(el));
      } catch (error) {
        problem.textContent = error.message;
        problem.hidden = false;
        // The server says which field it means where a form has several. With one field there is no doubt.
        const named =
          error.field && [...el.querySelectorAll(`[name="${CSS.escape(error.field)}"]`)].find((x) => !x.disabled);
        for (let up = named?.parentElement; up && up !== el; up = up.parentElement)
          if (up.tagName === 'DETAILS') up.open = true;
        const written = [
          ...el.querySelectorAll('input:not([type=checkbox], [type=radio], [type=hidden]), textarea'),
        ].filter((x) => x.offsetParent);
        const at = named || (written.length === 1 ? written[0] : null);
        if (!at) return;
        at.setAttribute('aria-invalid', 'true');
        at.setAttribute('aria-errormessage', problem.id);
        at.focus();
      }
    });
  });
  return el;
}
