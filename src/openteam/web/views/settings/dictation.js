// Settings > General > Dictation: the language one speaks, and the speech models on this computer.
import { button } from '../../parts/button.js';
import { api } from '../../app/server.js';
import { chooseVoice, language, nameOf } from '../../voice/setup.js';
import { announce } from '../notices.js';
import { act, line, wrongAt } from './page.js';

let state = null;
const mb = (n) => `${Math.round(n / 1e6)} MB`;
const list = new Intl.ListFormat(undefined, { type: 'conjunction' });
const spoken = (codes) => list.format(codes.map(nameOf).sort((a, b) => a.localeCompare(b)));

export async function readVoice() {
  await act('voice', async () => {
    state = await api(`/api/voice?language=${encodeURIComponent(language())}`).catch((error) => {
      if (error.unreachable) throw error;
      return api('/api/voice?language=en');
    });
  });
  if (state?.downloading) setTimeout(readVoice, 1000);
}

const about = () =>
  state.ready
    ? 'Your voice stays on this computer, and it works without the internet.'
    : state.downloading
      ? `Downloading, ${mb(state.done)} of ${mb(state.bytes)}.`
      : `Needs a speech model, ${mb(state.bytes - state.done)}. It is downloaded once.`;

export function voiceRows() {
  if (!state) return wrongAt('voice');
  return [
    line(
      `You speak ${nameOf(state.language)}`,
      about(),
      button(
        state.ready ? 'Change language' : 'Set up',
        () => chooseVoice(state, readVoice, 'Use this language', readVoice),
        {
          class: 'low',
          'data-key': 'voice-language',
        },
      ),
    ),
    state.kept.map(({ pack, languages, bytes }) =>
      line(
        `Model for ${spoken(languages)}`,
        `TinyASR, ${mb(bytes)}, on this computer. Removed, it is downloaded again when you need it.`,
        button(
          'Remove',
          () =>
            act(
              'voice',
              async () => {
                await api('/api/voice', { remove: pack });
                announce('The speech model is removed');
              },
              readVoice,
            ),
          { class: 'low', 'aria-label': `Remove the model for ${spoken(languages)}` },
        ),
      ),
    ),
    wrongAt('voice'),
  ];
}
