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
import { approvals, questions, toolAsks } from './talk.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { hooks } from '../../app/hooks.js';
import { sayBad } from '../said.js';

const connected = new Map();       // question: the name under which its tool server was connected from here

async function reply(ask, choice) {
  try { await api(`/api/toolasks/${ask.id}`, { do: choice, tool: connected.get(ask.id) }); } catch (error) { sayBad(error.message); }
  hooks.refresh();
}

// The form of the service that is meant, or an empty one. What it is called there is kept for "Give it".
async function connect(ask) {
  const [{ serviceFor, load }, { edit }, { connect: lead }] = await Promise.all([import('../settings/tools/data.js'), import('../settings/tools/form.js'), import('../settings/tools/services.js')]);
  await load();
  const service = serviceFor(ask.name);
  const then = (name) => { connected.set(ask.id, name); hooks.refresh(); };
  if (service) lead({ ...service, then }); else edit(null, { name: ask.name.toLowerCase().replace(/[^a-z0-9_-]/g, '').slice(0, 24), then });
}

function toolCard(ask) {
  const who = label(ask.member ?? ask.seat);
  const ready = ask.tool || connected.get(ask.id);
  const acts = app.me?.device ? h('p', { class: 'small quiet' }, 'Answer this on the computer that OpenTeam runs on.')
    : h('div', { class: 'acts' }, button('Not now', () => reply(ask, 'later')), ready ? button('Give it', () => reply(ask, 'give'), { class: 'main' }) : button('Connect…', () => connect(ask), { class: 'main' }));
  return h('section', { class: 'yours-card', 'aria-labelledby': 'asks-title' },
    h('header', {}, hasBrand(brandOf(ask.name)) ? brand(brandOf(ask.name)) : icon('tool'), h('h2', { id: 'asks-title', tabindex: '-1' }, `${who} asks for a tool: ${label(ask.name)}`)),
    h('div', { class: 'inner' }, h('p', { dir: 'auto' }, ask.why), h('p', { class: 'small quiet' }, ready ? `It is connected. Giving it lets ${who} use it; what writes there still asks you.` : 'It is not connected yet.'), acts));
}


function questionCard(q, many) {
  const early = unread();
  const inner = h('div', { class: 'inner' }, h('div', { class: 'prose', dir: 'auto' }, markdown(q.text, fileContext(q.room.room.id, q.files, { root: q.room.room.cwd }))));
  inner.append(below(inner));
  const short = q.options?.every((o) => o.length < 15);
  return h('section', { class: 'yours-card', 'aria-labelledby': 'asks-title' },
    h('header', {}, icon('hand'), h('h2', { id: 'asks-title', tabindex: '-1' }, `${label(q.sender)} needs your answer`), h('span', { class: 'small num' }, many > 1 ? `1 of ${many}` : '')),
    inner, q.options?.length ? h('div', { class: `answers${short ? ' short' : ''}` }, q.options.map((o) => h('button', { type: 'button', class: 'answer', dir: 'auto', onclick: (e) => { if (!early(e)) send(o); } }, o))) : '');
}

export function drawAsks() {
  const box = $('asks');
  const [ask] = approvals();
  const [question] = questions();
  const many = ask ? approvals().length : questions().length;
  const [wanted] = ask || question ? [] : toolAsks();
  const id = ask ? `a${ask.id}` : question ? `q${question.seq}` : wanted ? `t${wanted.id}${wanted.tool || connected.get(wanted.id) || ''}` : '';
  box.hidden = !id;
  if ((box.dataset.id ?? '') !== id) {
    box.dataset.id = id;
    const held = box.contains(document.activeElement);
    box.replaceChildren(ask ? approvalCard(ask, many) : question ? questionCard(question, many) : wanted ? toolCard(wanted) : '');
    if (id) announce(ask ? `${label(ask.seat)} waits for your yes or no.` : question ? `${label(question.sender)} needs your answer.` : `${label(wanted.member ?? wanted.seat)} asks for a tool.`);
    // What was answered has gone: the focus is on what came in its place, never on a button of it.
    if (held) (box.querySelector('h2') ?? $('text')).focus({ preventScroll: true });
  } else if (many > 1) box.querySelector('header .num').textContent = `1 of ${many}`;
}
