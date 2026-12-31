// What a member does, step by step: while it goes on, and folded into one line afterwards.
import { h, icon } from '../../parts/element.js';
import { copyButton, linkButton } from '../../parts/button.js';
import { lasted, output, ticking, visible } from '../../parts/words.js';
import { diffView, plusMinus } from '../../parts/diff.js';
import { failed } from '../../parts/notice.js';
import { ring } from '../../parts/state.js';
import { markdown } from '../../parts/text.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { stepsOf } from './talk.js';
import { backToStep } from './back.js';
import { fileCards } from '../panel/viewer.js';

const open = new Set(); // steps that are open, also after they were drawn again
const details = new Map(); // `id/state` of a step: its details

/* ---------- steps ---------- */

const WANTED = {
  read: 'Wanted to read',
  edit: 'Wanted to change',
  search: 'Wanted to search',
  tool: 'Wanted to use',
  image: 'Wanted to look at',
}; // not allowed, so not done
const VERBS = {
  command: '',
  read: 'Read',
  edit: 'Changed',
  search: 'Searched',
  web: '',
  tool: 'Used',
  plan: '',
  think: '',
  agent: '',
  image: 'Looked at',
  say: '',
};
const NOW = { read: 'Reads', edit: 'Changes', search: 'Searches', tool: 'Uses', image: 'Looks at', web: 'Looks up' };
export const WORKS = { ...NOW, command: 'Runs' }; // in the one line about a member
const DOES = { ...WORKS, agent: 'Waits for' };

// What a running step is about, for the one line of a member at work. Where the server knows what a command is for, it says so
// (`says`), and the command itself stands in the step.
export const doing = (step) => step.says ?? `${DOES[step.kind] ?? ''} ${visible(step.title)}`.trim();
export const ENDED = { failed: 'failed', denied: 'not allowed', stopped: 'stopped' };

export function planView(items) {
  return h(
    'ul',
    { class: 'plan' },
    items.map((i) =>
      h(
        'li',
        { class: i.state === 'open' || i.state === 'done' ? i.state : 'now' },
        h(
          'i',
          { 'aria-hidden': 'true' },
          i.state === 'done' ? icon('done') : i.state === 'open' ? icon('todo') : ring(),
        ),
        h(
          'span',
          {},
          i.text,
          i.state === 'open' ? '' : h('span', { class: 'sr' }, i.state === 'done' ? ' (done)' : ' (now)'),
        ),
      ),
    ),
  );
}

function inside(detail, step) {
  const block = (name, text) =>
    h(
      'figure',
      { class: 'code' },
      h('figcaption', {}, h('span', {}, name), copyButton(text)),
      h('pre', { tabindex: '0', dir: 'ltr' }, h('code', {}, output(text))),
    );
  return [
    detail.command && detail.command !== step.title ? block('Command', visible(detail.command)) : '',
    detail.diff ? diffView(detail.diff) : '',
    detail.items ? planView(detail.items) : '',
    detail.text ? h('div', { class: 'prose' }, markdown(detail.text)) : '',
    detail.input ? block('Given', detail.input) : '',
    detail.output ? block(detail.exit ? `Output, ended with ${detail.exit}` : 'Output', detail.output) : '',
    /^https?:/.test(detail.url ?? '')
      ? h('p', {}, h('a', { href: detail.url, target: '_blank', rel: 'noopener noreferrer' }, detail.url))
      : '',
  ].filter(Boolean);
}

// The person was asked about it and allowed it.
const wasAsked = (step, room) =>
  step.key != null &&
  (room.approvals ?? []).some((a) => a.turn === step.turn && a.detail.step === step.key && a.state === 'allowed');

function stepRow(step, room) {
  const running = step.state === 'running';
  const verb = (running && NOW[step.kind]) || (step.state === 'denied' && WANTED[step.kind]) || VERBS[step.kind];
  const code = ['command', 'read', 'edit', 'search'].includes(step.kind);
  const line = [
    running ? ring() : icon(step.kind),
    h(
      'span',
      { class: 'does' },
      verb ? `${verb} ` : '',
      h('span', { class: code ? 'mono' : null, dir: 'auto' }, visible(step.title)),
    ),
    plusMinus(step),
    h('span', { class: 'end' }, ENDED[step.state] ?? (wasAsked(step, room) ? 'allowed by you' : '')),
  ];
  const kids =
    step.kind === 'plan' && step.items
      ? planView(step.items)
      : step.file
        ? fileCards([step.file], { room: room.room.id })
        : '';
  const cls = `step ${step.kind} ${step.state}`;
  const back = step.back && !app.me?.device && step.state !== 'running';
  if (!step.more && !back) return h('li', { class: cls }, h('div', { class: 'line-of' }, line), kids);
  const box = h('div', { class: 'inside' });
  const fill = async () => {
    const key = `${step.id}/${step.state}`;
    if (!details.has(key)) {
      if (!box.children.length) box.replaceChildren(h('p', { class: 'quiet small' }, 'Loading…'));
      try {
        details.set(key, (await api(`/api/steps/${step.id}`)).detail);
      } catch (error) {
        box.replaceChildren(failed(error, fill));
        return;
      }
    }
    const kids = inside(details.get(key), step);
    box.replaceChildren(
      ...(kids.length ? kids : [h('p', { class: 'quiet small' }, 'Nothing more was reported.')]),
      back
        ? h(
            'p',
            { class: 'small' },
            linkButton('Put the files back to here…', () => backToStep(step, room)),
          )
        : '',
    );
  };
  const more = h(
    'details',
    { open: open.has(step.id) },
    h('summary', { class: 'line-of' }, line, icon('right', 's')),
    box,
  );
  more.addEventListener('toggle', () => {
    if (more.open) {
      open.add(step.id);
      fill();
    } else open.delete(step.id);
  });
  if (open.has(step.id)) fill();
  return h('li', { class: cls }, more, kids);
}

/* ---------- sub-agents: threads inside a turn ---------- */

export const kidsOf = (step, all) => all.filter((s) => s.parent === step.key);
const newest = (step, all) => kidsOf(step, all).findLast((s) => s.kind !== 'think' && s.kind !== 'agent');
export const engineOf = (step) => [step.model, step.effort && `${step.effort} effort`].filter(Boolean).join(', ');

// One line for a sub-agent, with those that it started itself below it. The line opens its thread at the side.
function agentRow(step, room, all, depth = 1) {
  const kids = kidsOf(step, all);
  const inner = kids.filter((s) => s.kind === 'agent');
  const running = step.state === 'running';
  const now = running && newest(step, all);
  const count = kids.length;
  return h(
    'li',
    { class: `step agent ${step.state}` },
    h(
      'button',
      { type: 'button', class: 'line-of', onclick: () => hooks.panels.thread(room.room.id, step.turn, step.key) },
      running ? ring() : icon('agent'),
      h(
        'span',
        { class: 'does' },
        step.title,
        h(
          'span',
          { class: 'quiet small' },
          [engineOf(step), count && `${count} ${count === 1 ? 'step' : 'steps'}`]
            .filter(Boolean)
            .map((x) => `, ${x}`)
            .join(''),
        ),
      ),
      ENDED[step.state] ? h('span', { class: 'end' }, ENDED[step.state]) : running ? ticking(step.started) : '',
      icon('right', 's'),
    ),
    now
      ? h(
          'p',
          { class: 'now' },
          (now.state === 'running' && now.says) ||
            `${(now.state === 'running' && NOW[now.kind]) || VERBS[now.kind] || ''} ${visible(now.title)}`.trim(),
        )
      : '',
    inner.length
      ? depth < 3
        ? h(
            'ol',
            { class: 'steps' },
            inner.map((s) => agentRow(s, room, all, depth + 1)),
          )
        : h('p', { class: 'now' }, `${inner.length} more inside`)
      : '',
  );
}

const agentSign = (step, all) =>
  `${step.id}/${step.state}/${step.title}/${step.model}/${kidsOf(step, all)
    .map((s) => (s.kind === 'agent' ? agentSign(s, all) : `${s.id}${s.state[0]}`))
    .join()}`;

// The rows of a list of steps. A row is made again only when its step changed, so that what is open and selected stays.
export function stepList(list, steps, room) {
  const old = new Map([...list.children].map((el) => [el.dataset.step, el]));
  const all = steps.length ? stepsOf(room, steps[0].turn) : [];
  const rows = steps.map((s) => {
    const sign =
      s.kind === 'agent'
        ? agentSign(s, all)
        : `${s.id}/${s.state}/${s.title}/${s.more}${s.back ?? ''}/${wasAsked(s, room)}/${s.items?.map((i) => i.state).join('')}`;
    if (old.has(sign)) return old.get(sign);
    const el = s.kind === 'agent' ? agentRow(s, room, all) : stepRow(s, room);
    el.dataset.step = sign;
    return el;
  });
  if (rows.length !== list.children.length || rows.some((el, i) => list.children[i] !== el))
    list.replaceChildren(...rows);
  return list;
}

// The steps of the member itself, without those inside its sub-agents.
export const own = (steps) => {
  const keys = new Set(steps.map((s) => s.key));
  return steps.filter((s) => !s.parent || !keys.has(s.parent));
};

const WORTH = (s) => s.kind !== 'think';

export function summary(steps, turn) {
  const files = new Set(steps.filter((s) => s.kind === 'edit' && s.state === 'done').map((s) => s.title));
  const refused = steps.filter((s) => s.state === 'denied').length;
  const failed = steps.filter((s) => s.state === 'failed').length;
  const spent = turn?.started && turn.ended - turn.started >= 1 ? lasted(turn.started, turn.ended) : '';
  const count = steps.filter(WORTH).length;
  const helpers = steps.filter((s) => s.kind === 'agent').length;
  return [
    `${count || steps.length} ${(count || steps.length) === 1 ? 'step' : 'steps'}`,
    helpers && `${helpers} ${helpers === 1 ? 'sub-agent' : 'sub-agents'}`,
    files.size && `${files.size} ${files.size === 1 ? 'file' : 'files'} changed`,
    failed && `${failed} ${failed === 1 ? 'step' : 'steps'} failed`,
    refused && `${refused} not allowed`,
    spent,
  ]
    .filter(Boolean)
    .join(', ');
}

const MOST_WRONG = 3;

// What a finished turn did, folded into one line. What failed or was not allowed stays in sight below it.
export function doneSteps(room, turn, who = '') {
  const steps = stepsOf(room, turn.id);
  if (!steps.length) return '';
  const list = h('ol', { class: 'steps' });
  const spent = turn.started && turn.ended - turn.started >= 1 ? lasted(turn.started, turn.ended) : '';
  const words = [spent && `${who ? 'worked' : 'Worked'} for ${spent}`, summary(steps, null)].filter(Boolean).join(', ');
  const box = h(
    'details',
    { class: 'did' },
    h('summary', {}, h('span', {}, who ? `${who}${spent ? '' : ':'} ` : '', words), icon('right', 's')),
    list,
  );
  box.addEventListener('toggle', () => {
    if (box.open) stepList(list, own(steps), room);
  });
  const wrong = steps.filter((s) => s.state === 'failed' || s.state === 'denied');
  const below = wrong.length ? stepList(h('ol', { class: 'steps wrong' }), wrong.slice(0, MOST_WRONG), room) : '';
  const more = wrong.length > MOST_WRONG ? h('p', { class: 'more' }, `and ${wrong.length - MOST_WRONG} more`) : '';
  return h('div', { class: 'worked' }, box, below, more);
}
