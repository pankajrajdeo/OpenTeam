// "How far may your team go?": the two ways of asking less. They are chosen on the computer that runs OpenTeam, with the words below before they count.
import { h } from '../../../parts/element.js';
import { label, list } from '../../../parts/words.js';
import { cancel, close, dialog } from '../../../parts/dialog.js';
import { caution } from '../../../parts/notice.js';
import { form } from '../../../parts/field.js';
import { app, ready } from '../../../app/state.js';

const WAYS = {
  edits: {
    title: 'Auto-accept edits',
    icon: 'edits',
    about: 'Files of the project change without asking. Each command asks',
    heading: 'Accept changes to files without asking?',
    words: () =>
      'Your team then changes the files of this project without waiting for your yes. A hidden file, a file that tells agents what to do or runs by itself later, and anything outside the folder still wait for you, and so does every command. You can take each change back under Changes.',
  },
  auto: {
    title: 'Auto',
    icon: 'auto',
    about: 'Programs decide on their own, inside a fence: nothing outside the project changes',
    heading: 'Let each program decide on its own?',
    words: () =>
      'Claude Code and Codex then work on their own, inside a fence they cannot leave. Claude Code’s own classifier decides what runs; its commands run in a sandbox and its file tools stay in the project. Codex works in its sandbox, asks for nothing, and does only what the sandbox lets it. Nothing outside the project can be changed, and nothing goes out through the web. What the project’s own files do when run, they do.',
  },
};

// The agents on this computer that keep to a way, and those that can only ask.
function keeps(way) {
  const asks = app.me?.asks ?? [];
  const yes = ready().filter((n) => (app.me?.modes?.[n] ?? []).includes(way));
  return { yes, no: ready().filter((n) => asks.includes(n) && !yes.includes(n)) };
}

function sure(way, done) {
  const { yes, no } = keeps(way);
  dialog(
    WAYS[way].heading,
    form(
      async () => {
        close();
        await done();
      },
      caution(WAYS[way].words()),
      h(
        'p',
        {},
        `It counts in this conversation until you choose another way. ${list(yes.map(label))} keep${yes.length > 1 ? '' : 's'} to it${no.length ? `; ${list(no.map(label))} still ask${no.length > 1 ? '' : 's'} for everything` : ''}.`,
      ),
      h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, `Use ${WAYS[way].title}`)),
    ),
  );
}

// Two rows for the menu. `set(way)` changes the conversation.
export function looser(now, set) {
  return Object.entries(WAYS).map(([way, one]) => {
    const { yes } = keeps(way);
    const here = !app.me?.device;
    return {
      title: one.title,
      about: !here
        ? 'Choose this on the computer that runs OpenTeam'
        : yes.length
          ? one.about
          : 'No program on this computer can do this',
      icon: one.icon,
      far: true,
      off: !here || !yes.length,
      checked: now === way,
      act: () => (now === way ? undefined : sure(way, () => set(way))),
    };
  });
}
