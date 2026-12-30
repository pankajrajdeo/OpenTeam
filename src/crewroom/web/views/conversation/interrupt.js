// Next to Send while a member works: does the message wait for the step they are on, or stop it?
import { $, h, icon } from '../../parts/element.js';
import { label, list } from '../../parts/words.js';
import { pick } from '../../parts/menu.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { leadRoom, working } from './talk.js';

let now = false;
let of = null;

// `other` is the way of sending that was not chosen, once: Cmd or Ctrl and Enter.
export const interrupting = (other) => !!$('tell') && !$('tell').hidden && now !== !!other;
export const told = () => { now = false; };

// Returns the words for the line below the box, or null when the usual line fits.
export function drawTell(question, to) {
  let button = $('tell');
  if (!button) {
    button = h('button', { type: 'button', id: 'tell', class: 'chip', 'aria-haspopup': 'menu', 'aria-expanded': 'false', onclick: choose });
    $('send').before(button);
  }
  if (of !== app.id) { of = app.id; now = false; }
  const busy = app.id && app.view !== 'settings' ? working() : [];
  const shown = !!busy.length && !question && !app.dictating;
  button.hidden = !shown;
  if (!shown) { now = false; return null; }
  const words = now ? 'Interrupt and tell' : 'After this step';
  if (button.dataset.words !== words) {
    button.dataset.words = words;
    button.replaceChildren(h('span', {}, words), icon('chevron'));
    button.classList.toggle('on', now);
    button.setAttribute('aria-label', `When they get it: ${words}`);
    button.title = `When the working member gets your message. ${/Mac|iP/.test(navigator.platform) ? 'Cmd' : 'Ctrl'}+Enter does the other once.`;
  }
  if (!now) return null;
  // Without a name it goes to the crew: the lead, or everyone of a team.
  const room = leadRoom();
  const wanted = (to.length && to[0] !== 'crew' ? to : (room?.seats ?? []).map((s) => s.name)).map((n) => n.toLowerCase());
  const stopped = [...new Set(busy.map((b) => b.turn.seat).filter((n) => wanted.includes(n.toLowerCase())))];
  if (stopped.length) return `${list(stopped.map((n) => (n === 'lead' ? 'The lead' : label(n))))} ${stopped.length > 1 ? 'stop' : 'stops'} the step ${stopped.length > 1 ? 'they are' : 'it is'} on and ${stopped.length > 1 ? 'read' : 'reads'} this now.`;
  return `Nobody you write to is working just now. To stop ${label(busy[0].turn.seat)}, begin with @${busy[0].turn.seat}.`;
}

function choose() {
  const set = (value) => () => { now = value; hooks.redraw(); $('text').focus(); };
  pick($('tell'), 'When they get your message', [
    { title: 'After this step', about: 'They finish what they are doing, then read it.', checked: !now, act: set(false) },
    { title: 'Interrupt and tell', about: 'Stops the step they are on. They keep what they know and go on with your message.', checked: now, act: set(true) },
  ]);
}
