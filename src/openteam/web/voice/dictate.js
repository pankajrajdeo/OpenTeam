// Dictation in the message box: the words appear where the cursor was.
import { $, h } from '../parts/element.js';
import { label } from '../parts/words.js';
import { cancel, close, dialog, dialogOpen } from '../parts/dialog.js';
import { form } from '../parts/field.js';
import { store } from '../app/store.js';
import { app } from '../app/state.js';
import { api } from '../app/server.js';
import { people } from '../views/conversation/talk.js';
import { drawBox, fail, typed } from '../views/conversation/compose.js';
import { suggest } from '../views/conversation/composer/lists.js';
import { Dictation, correct, supported } from './voice.js';
import { addToWave, beginWave, waveRuns } from './wave.js';

const ASKING = 3000; // ms until it is said that somebody may have to allow the microphone
const READY = 'voice'; // the model that was ready last
const voice = new Dictation();

function language() {
  return store.get('language') || (navigator.language || 'en').slice(0, 2).toLowerCase();
}

function put(words) {
  const d = app.dictating;
  if (!d) return;
  const names = [...people().map((p) => label(p.name)), ...(app.me?.projects ?? []).map((p) => p.name)];
  let text = correct(words, names);
  const first = !d.before.trim() && text.match(/^(?:at|ask) ([\p{L}\d-]+)[,.]?\s+/iu);
  if (first && /^at/i.test(text) && people().some((p) => label(p.name).toLowerCase() === first[1].toLowerCase()))
    text = `@${first[1].toLowerCase()} ${text.slice(first[0].length)}`;
  const gap = text && d.before && !/\s$/.test(d.before) ? ' ' : '';
  $('text').value = d.before + gap + text + (text && d.after && !/^\s/.test(d.after) ? ' ' : '') + d.after;
  d.end = d.before.length + gap.length + text.length;
  $('text').setSelectionRange(d.end, d.end);
  $('text').scrollTop = $('text').scrollHeight;
  typed();
}

function dictating(on) {
  const box = $('text');
  app.dictating = on
    ? {
        before: box.value.slice(0, box.selectionStart),
        after: box.value.slice(box.selectionEnd),
        was: box.value,
        at: box.selectionStart,
        end: box.selectionStart,
        state: 'wait',
      }
    : null;
  box.readOnly = !!on;
  $('announce').textContent = on ? 'Dictation started.' : 'Dictation ended.';
  suggest();
  drawBox();
  if (on) beginWave();
  box.focus();
}

export async function dictate() {
  if (app.dictating) return endDictation();
  fail('');
  if (!supported())
    return fail(
      'This browser cannot dictate here. Open the page at 127.0.0.1 in a current browser, or use the dictation of your system.',
    );
  let state;
  try {
    state = await api(`/api/voice?language=${encodeURIComponent(language())}`).catch((error) => {
      if (error.unreachable) throw error;
      return api('/api/voice?language=en');
    });
    if (state.ready) store.write(READY, { pack: state.pack, language: state.language });
  } catch (error) {
    // Without a way to OpenTeam one can still speak: the model is kept in the browser, or comes when the way is back.
    const before = store.read(READY, (r) => typeof r?.pack === 'string', null);
    if (!error.unreachable || !before) return fail(error.message);
    state = { ...before, ready: true };
  }
  if (!state.ready && app.me?.device)
    return fail('Dictation is set up on the computer first. Until then, use the microphone on your keyboard.');
  if (!state.ready) return setUpVoice(state);
  dictating(true);
  const mine = app.dictating;
  // The question of the browser or the system is easily overlooked.
  const asking = setTimeout(() => {
    if (app.dictating !== mine || mine.state !== 'wait' || waveRuns()) return;
    mine.state = 'ask';
    drawBox();
  }, ASKING);
  try {
    if (
      (await voice.start(state.pack, state.language)) &&
      app.dictating === mine &&
      ['wait', 'ask'].includes(mine.state)
    ) {
      mine.state = 'warm';
      drawBox();
    }
  } catch (error) {
    if (app.dictating !== mine) return;
    dictating(false);
    fail(error.message);
  } finally {
    clearTimeout(asking);
  }
}

export async function endDictation() {
  const mine = app.dictating;
  if (!mine || mine.ending) return;
  mine.ending = true;
  mine.state = mine.state === 'late' ? 'endlate' : 'end';
  drawBox();
  const words = await voice.finish();
  if (app.dictating !== mine) return;
  if (words !== null) put(words);
  const { end } = mine;
  dictating(false);
  $('text').setSelectionRange(end, end);
}

export function dropDictation() {
  const mine = app.dictating;
  if (!mine) return;
  voice.cancel();
  $('text').value = mine.was;
  dictating(false);
  $('text').setSelectionRange(mine.at, mine.at);
  typed();
}

// The person goes to another place: what was said until now stays in the draft of the one they leave.
export function leaveDictation() {
  if (!app.dictating) return;
  voice.cancel();
  dictating(false);
}

voice.onwords = put;
voice.onlevel = addToWave;
voice.onstate = (state) => {
  const mine = app.dictating;
  if (!mine) return;
  if (state === 'gone') {
    endDictation().then(() => fail('The microphone was disconnected. What you said is kept.'));
    return;
  }
  mine.state = mine.ending ? (state === 'late' ? 'endlate' : 'end') : state;
  drawBox();
};
voice.onfail = (error) => {
  if (app.dictating) {
    dictating(false);
    fail(error.message);
  }
};

function setUpVoice(state) {
  const names = new Intl.DisplayNames(undefined, { type: 'language' });
  const nameOf = (code) => (code === 'ba' ? 'Bashkir' : names.of(code)); // browsers have no name for that one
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
    button.textContent = now.ready ? 'Start dictating' : bar.hidden ? 'Download' : 'Downloading…';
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
              if (!dialogOpen()) return;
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
        dictate();
      },
      h(
        'p',
        {},
        'You speak, and the words appear in the message box. Your voice stays on this computer: the page itself turns it into text, with TinyASR, a small model by Telegram.',
      ),
      h('label', { class: 'f' }, 'Language you speak', select),
      size,
      bar,
      h('div', { class: 'acts' }, cancel(), button),
    ),
  );
  draw();
}
