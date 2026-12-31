// What waits for the person in this conversation, in one card over the message box: first what needs a yes, then questions.
import { $, h, icon } from '../../parts/element.js';
import { brand, brandOf, hasBrand } from '../../parts/brand.js';
import { button, unread } from '../../parts/button.js';
import { below } from '../../parts/below.js';
import { label } from '../../parts/words.js';
import { markdown } from '../../parts/text.js';
import { fileContext } from '../panel/viewer.js';
import { announce } from '../notices.js';
import { approvalCard } from './approval.js';
import { send } from './compose.js';
import { sendsWith } from '../../app/send-key.js';
import { approvals, questions, toolAsks } from './talk.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { hooks } from '../../app/hooks.js';
import { sayBad } from '../said.js';
import { lettersOn, writes } from '../find/keys.js';

export const connected = new Map(); // question: the name under which its tool server was connected from here
let settled = () => false; // a card that has just come up does not take a key yet

async function reply(ask, choice, leave) {
  const gone = leave?.();
  try {
    await api(`/api/toolasks/${ask.id}`, { do: choice, tool: connected.get(ask.id) });
    if (gone) return await gone.done();
  } catch (error) {
    if (gone) return gone.back(error.message);
    sayBad(error.message);
  }
  hooks.refresh();
}

// The form of the service that is meant, or an empty one. What it is called there is kept for "Give it".
async function connect(ask) {
  const [{ serviceFor, load }, { edit }, { connect: lead }] = await Promise.all([
    import('../settings/tools/data.js'),
    import('../settings/tools/form.js'),
    import('../settings/tools/services.js'),
  ]);
  await load();
  const service = serviceFor(ask.name);
  const then = (name) => {
    connected.set(ask.id, name);
    hooks.refresh();
  };
  if (service) lead({ ...service, then });
  else
    edit(null, {
      name: ask.name
        .toLowerCase()
        .replace(/[^a-z0-9_-]/g, '')
        .slice(0, 24),
      then,
    });
}

export function toolCard(ask, { title = 'asks-title', leave = null } = {}) {
  const who = label(ask.member ?? ask.seat);
  const ready = ask.tool || connected.get(ask.id);
  const acts = app.me?.device
    ? h('p', { class: 'small quiet' }, 'Answer this on the computer that OpenTeam runs on.')
    : h(
        'div',
        { class: 'acts' },
        button('Not now', () => reply(ask, 'later', leave)),
        ready
          ? button('Give it', () => reply(ask, 'give', leave), { class: 'main' })
          : button('Connect…', () => connect(ask), { class: 'main' }),
      );
  return h(
    'section',
    { class: 'yours-card', role: 'group', 'aria-labelledby': title },
    h(
      'header',
      {},
      hasBrand(brandOf(ask.name)) ? brand(brandOf(ask.name)) : icon('tool'),
      h('h2', { id: title, tabindex: '-1' }, `${who} asks for a tool: ${label(ask.name)}`),
    ),
    h(
      'div',
      { class: 'inner' },
      h('p', { dir: 'auto' }, ask.why),
      h(
        'p',
        { class: 'small quiet' },
        ready
          ? `It is connected. Giving it lets ${who} use it; what writes there still asks you.`
          : 'It is not connected yet.',
      ),
      acts,
    ),
  );
}

// `answer` takes the words where there is no message box under the card: then the card has a field of its own.
export function questionCard(q, many, { title = 'asks-title', answer = null } = {}) {
  const early = unread();
  const inner = h(
    'div',
    { class: 'inner', tabindex: '0', role: 'region', 'aria-labelledby': title }, // it scrolls when it is long: the keyboard reaches it
    h(
      'div',
      { class: 'prose', dir: 'auto' },
      markdown(q.text, fileContext(q.room.room.id, q.files, { root: q.room.room.cwd })),
    ),
  );
  const short = q.options?.every((o) => o.length < 15);
  let own = '';
  if (answer) {
    const words = h('textarea', {
      rows: 1,
      dir: 'auto',
      autocomplete: 'off',
      'aria-label': 'Your answer',
      placeholder: 'Your answer',
    });
    const go = () => words.value.trim() && answer(words.value.trim());
    words.addEventListener('keydown', (e) => {
      const sends = sendsWith() === 'mod' ? e.metaKey || e.ctrlKey : !e.shiftKey;
      if (e.key !== 'Enter' || !sends || e.isComposing) return;
      e.preventDefault();
      go();
    });
    own = h(
      'form',
      {
        class: 'own-answer',
        onsubmit: (e) => {
          e.preventDefault();
          go();
        },
      },
      words,
      h('button', { type: 'submit', class: 'b' }, 'Send'),
    );
  }
  return h(
    'section',
    { class: 'yours-card', role: 'group', 'aria-labelledby': title },
    h(
      'header',
      {},
      icon('hand'),
      h('h2', { id: title, tabindex: '-1' }, `${label(q.sender)} needs your answer`),
      h('span', { class: 'small num' }, many > 1 ? `1 of ${many}` : ''),
    ),
    inner,
    below(inner),
    q.options?.length
      ? h(
          'div',
          { class: `answers${short ? ' short' : ''}` },
          q.options.map((o, i) =>
            h(
              'button',
              {
                type: 'button',
                class: 'answer',
                dir: 'auto',
                onclick: (e) => {
                  if (!early(e)) (answer ?? send)(o);
                },
              },
              i < 9 ? h('kbd', { 'aria-hidden': 'true' }, String(i + 1)) : '',
              o,
            ),
          ),
        )
      : '',
    q.options?.length ? h('p', { class: 'key-hint quiet' }, 'A number, then ', h('kbd', {}, '↵'), ', answers') : '',
    own,
  );
}

export function drawAsks() {
  const box = $('asks');
  const [ask] = approvals();
  const [question] = questions();
  const many = ask ? approvals().length : questions().length;
  const [wanted] = ask || question ? [] : toolAsks();
  const id = ask
    ? `a${ask.id}`
    : question
      ? `q${question.seq}`
      : wanted
        ? `t${wanted.id}${wanted.tool || connected.get(wanted.id) || ''}`
        : '';
  box.hidden = !id;
  if ((box.dataset.id ?? '') !== id) {
    box.dataset.id = id;
    const held = box.contains(document.activeElement);
    box.replaceChildren(
      ask ? approvalCard(ask, many) : question ? questionCard(question, many) : wanted ? toolCard(wanted) : '',
    );
    if (id)
      announce(
        ask
          ? `${label(ask.seat)} waits for your yes or no.`
          : question
            ? `${label(question.sender)} needs your answer.`
            : `${label(wanted.member ?? wanted.seat)} asks for a tool.`,
      );
    // What was answered has gone: the focus is on what came in its place, never on a button of it.
    if (held) (box.querySelector('h2') ?? $('text')).focus({ preventScroll: true });
    settled = unread();
  } else if (many > 1) box.querySelector('header .num').textContent = `1 of ${many}`;
  // Numbers and hints stand only where the keys work: keys of one letter switched on, and for a question only one open.
  const keyed = lettersOn() && (!!ask || (!!question && many === 1));
  box.classList.toggle('keyed', keyed);
  box
    .querySelectorAll('.answer')
    .forEach((b, i) =>
      keyed && i < 9 ? b.setAttribute('aria-keyshortcuts', String(i + 1)) : b.removeAttribute('aria-keyshortcuts'),
    );
}

// The card that the keys mean: the one of the conversation in view; under "Waits for you" the one that has the focus, else the first.
// Only when nothing lies over it.
function inView() {
  const listed = () => {
    const at = document.activeElement?.closest('.waits-card') ?? document.querySelector('.waits-card:not([hidden])');
    return at?.querySelector('.yours-card');
  };
  const card = app.view === 'talk' ? $('asks').firstElementChild : app.view === 'work' ? listed() : null;
  if (!card?.checkVisibility()) return null;
  const { left, top, width, height } = card.querySelector('header').getBoundingClientRect();
  return card.contains(document.elementFromPoint(left + width / 2, top + height / 2)) ? card : null;
}

// A to "Allow once", 1 to 9 to an answer. No key alone allows anything, and none does while a field, a menu or a dialog is in use.
document.addEventListener('keydown', (e) => {
  const n = /^[1-9]$/.test(e.key) ? Number(e.key) : 0;
  if (
    !(n || (e.key.toLowerCase() === 'a' && !e.shiftKey)) ||
    e.defaultPrevented ||
    e.repeat ||
    e.isComposing ||
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    !lettersOn()
  )
    return;
  const at = document.activeElement;
  if (
    at &&
    at !== document.body &&
    (!$('main').contains(at) || writes(at) || at.matches('input, [role="menu"] *, [role="listbox"] *'))
  )
    return;
  const card = document.querySelector('dialog[open], :popover-open') ? null : inView();
  if (!card || settled({ detail: 0 })) return;
  const approval = card.matches('.decides');
  const target = approval
    ? !n && card.querySelector('.acts > .b.main')
    : n && card.closest('.keyed') && card.querySelectorAll('.answer')[n - 1];
  if (!target || !target.checkVisibility()) return;
  e.preventDefault();
  target.focus({ focusVisible: true });
});
// A key that is held down presses no button of a card. Escape leaves the card, and answers nothing.
$('asks').addEventListener('keydown', (e) => {
  if (e.repeat && (e.key === 'Enter' || e.key === ' ') && e.target.closest('button')) e.preventDefault();
  if (e.key === 'Escape' && !e.defaultPrevented && $('text').checkVisibility()) {
    e.preventDefault();
    e.stopPropagation();
    $('text').focus({ preventScroll: true });
  }
});
