// Which language one speaks, and the speech model for it: asked at the first dictation and in Settings > General.
import { h } from '../parts/element.js';
import { cancel, close, dialog, dialogOpen } from '../parts/dialog.js';
import { form } from '../parts/field.js';
import { store } from '../app/store.js';
import { api } from '../app/server.js';

const names = new Intl.DisplayNames(undefined, { type: 'language' });
export const nameOf = (code) => (code === 'ba' ? 'Bashkir' : names.of(code)); // browsers have no name for that one

export function language() {
  return store.get('language') || (navigator.language || 'en').slice(0, 2).toLowerCase();
}

// `done` runs once the model for the chosen language is on this computer; `start` is the button for one that already is.
// `left` runs when the dialog is closed while the download goes on.
export function chooseVoice(state, done, start, left) {
  const select = h(
    'select',
    { name: 'language' },
    [...state.languages]
      .sort((a, b) => nameOf(a).localeCompare(nameOf(b)))
      .map((code) => h('option', { value: code }, nameOf(code))),
  );
  select.value = state.language;
  const size = h('p', { class: 'quiet small' });
  const bar = h('progress', { max: 1, value: 0, hidden: true, 'aria-label': 'Download' });
  const button = h('button', { type: 'submit', class: 'b main' }, 'Download');
  let now = state;
  const draw = () => {
    const mb = (n) => Math.max(0, Math.round(n / 1e6));
    size.textContent = now.ready
      ? 'Already on this computer.'
      : bar.hidden
        ? `Downloads ${mb(now.bytes - now.done)} MB once, from GitHub and Hugging Face.`
        : `${mb(now.done)} of ${mb(now.bytes)} MB`;
    bar.value = now.done / now.bytes;
    button.textContent = now.ready ? start : bar.hidden ? 'Download' : 'Downloading…';
  };
  select.addEventListener('change', async () => {
    now = await api(`/api/voice?language=${select.value}`);
    draw();
  });
  dialog(
    'Set up dictation',
    form(
      async () => {
        store.set('language', select.value);
        if (!now.ready) {
          bar.hidden = false;
          select.disabled = true;
          try {
            let missed = 0;
            now = await api('/api/voice', { language: select.value });
            while (!now.ready) {
              draw();
              await new Promise((r) => setTimeout(r, 500));
              if (!dialogOpen()) return left?.();
              // The download goes on without this page, so a short break of the way to it changes nothing.
              const next = await api(`/api/voice?language=${encodeURIComponent(store.get('language'))}`).catch(
                (error) => {
                  if (!error.unreachable || ++missed > 20) throw error;
                },
              );
              if (!next) continue;
              missed = 0;
              now = next;
              if (!now.downloading && !now.ready) throw new Error(now.error || 'The download stopped. Try again.');
            }
          } finally {
            bar.hidden = true;
            select.disabled = false;
            draw();
          }
        }
        close();
        done();
      },
      h(
        'p',
        {},
        'You speak, and the words appear in the message box. Your voice stays on this computer: the page itself turns it into text, with TinyASR, a small model by Telegram. You can change the language in Settings.',
      ),
      h('label', { class: 'f' }, 'Language you speak', select),
      size,
      bar,
      h('div', { class: 'acts' }, cancel(), button),
    ),
  );
  draw();
}
