// A key field that also takes a reference, such as op://vault/item/field (1Password) or aws-sm://secret-id (AWS Secrets Manager).
// A reference is no secret: it is shown, and can be tried. The server answers yes, or why not, and never with the value.
import { h } from '../../parts/element.js';
import { busy, plainButton } from '../../parts/button.js';
import { state } from '../../parts/state.js';
import { api } from '../../app/server.js';

export const isReference = (text) => /^((Bearer|Basic|Token) )?(op|aws-sm):\/\//.test(text.trim());
const clean = (text) => text.trim().replace(/^(Bearer|Basic|Token) /, '');

let made = 0;
// The line to put under the field; it shows only while the field holds a reference.
export function referenceLine(input) {
  const said = h('span', { role: 'status', id: `reference-${++made}` });
  const before = input.getAttribute('aria-describedby');
  const forget = () => {
    said.textContent = '';
    input.removeAttribute('aria-invalid');
    if (before) input.setAttribute('aria-describedby', before);
    else input.removeAttribute('aria-describedby');
  };
  const verify = plainButton('Check it', () =>
    busy(verify, async () => {
      const asked = clean(input.value);
      said.replaceChildren(state('doing', 'Asking'));
      let found;
      try {
        found = await api('/api/keys/check', { reference: asked });
      } catch (error) {
        found = { ok: false, message: error.message };
      }
      if (clean(input.value) !== asked) return; // the text was changed meanwhile: this answer is of another one
      said.replaceChildren(state(found.ok ? 'done' : 'failed', found.message));
      if (found.ok) return;
      input.setAttribute('aria-invalid', 'true');
      input.setAttribute('aria-describedby', [before, said.id].filter(Boolean).join(' '));
    }),
  );
  const line = h('p', { class: 'small keycheck', hidden: true }, verify, said);
  const look = () => {
    const reference = isReference(input.value);
    input.type = reference ? 'text' : 'password';
    line.hidden = !reference;
    forget();
  };
  input.addEventListener('input', look);
  look();
  return line;
}
