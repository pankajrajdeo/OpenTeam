// Settings > Your phone: this page on a phone, over the person's own Tailscale network. Only on the computer itself.
import { h, icon } from '../../parts/element.js';
import { clock, since, when } from '../../parts/words.js';
import { button, copyButton, iconButton, submit, submitForGood } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { field, form } from '../../parts/field.js';
import { pick } from '../../parts/menu.js';
import { row, rows } from '../../parts/row.js';
import { app } from '../../app/state.js';
import { api } from '../../app/server.js';
import { act, backTo, line, notYet, only, part, redraw, source, titled, wrongAt } from './page.js';

export const remote = source('/api/remote');
let code = null; // { code, link, qr, until }: what is shown to pair a phone

export const enter = () => {
  if (!app.me.device) remote.load();
};
let asking = false;
// While the page is open: the steps that do not hold yet are checked again, and a phone that pairs takes the code away.
export async function tick() {
  if (app.me.device || !remote.data || asking) return;
  if (code && Date.now() > code.until) {
    code = null;
    redraw();
    return;
  }
  if (!code && remote.data.step >= 3) return;
  const before = remote.data.devices.length;
  asking = true;
  try {
    if ((await remote.load())?.devices.length > before && code) {
      code = null;
      redraw();
    }
  } finally {
    asking = false;
  }
}

function qr(dots) {
  const NS = 'http://www.w3.org/2000/svg';
  const size = dots.length + 8; // the white border that a camera needs
  const svg = document.createElementNS(NS, 'svg');
  for (const [key, value] of Object.entries({
    viewBox: `0 0 ${size} ${size}`,
    class: 'qr',
    role: 'img',
    'aria-label': 'QR code that opens OpenTeam on the phone',
  }))
    svg.setAttribute(key, value);
  const ground = document.createElementNS(NS, 'rect');
  for (const [key, value] of Object.entries({ width: size, height: size, fill: '#fff' }))
    ground.setAttribute(key, value);
  const cells = document.createElementNS(NS, 'path');
  cells.setAttribute(
    'd',
    dots.map((r, y) => [...r].map((cell, x) => (cell === '1' ? `M${x + 4} ${y + 4}h1v1h-1z` : '')).join('')).join(''),
  );
  cells.setAttribute('fill', '#000');
  svg.append(ground, cells);
  return svg;
}

const remove = (phone) =>
  dialog(
    `Remove ${phone.name}?`,
    form(
      async () => {
        await api(`/api/remote/devices/${phone.id}/revoke`, {});
        close();
        await remote.load();
      },
      h('p', {}, 'It is signed out at once. To use it again, you pair it again.'),
      h('div', { class: 'acts' }, cancel(), submitForGood('Remove phone')),
    ),
  );

function rename(phone) {
  const input = h('input', { name: 'name', value: phone.name, maxlength: 60, required: true, autocomplete: 'off' });
  dialog(
    'Rename phone',
    form(
      async () => {
        await api(`/api/remote/devices/${phone.id}`, { name: input.value });
        close();
        await remote.load();
      },
      field('Name', input),
      h('div', { class: 'acts' }, cancel(), submit('Save name')),
    ),
  );
  input.select();
}

function phoneRow(phone) {
  const more = iconButton(
    'more',
    `More for ${phone.name}`,
    () =>
      pick(more, `More for ${phone.name}`, [
        { title: 'Rename…', act: () => rename(phone) },
        { title: 'Remove…', bad: true, act: () => remove(phone) },
      ]),
    { class: 'low', title: 'More', 'aria-haspopup': 'menu', 'aria-expanded': 'false' },
  );
  return row({
    title: phone.name,
    about: [
      h(
        'span',
        {},
        `Last used ${since(phone.seen)}. Paired `,
        when(phone.paired),
        phone.notices ? '. Gets notices' : '',
      ),
      h('span', {}, phone.login),
    ],
    end: more,
  });
}

const show = () =>
  act('code', async () => {
    const made = await api('/api/remote/code', {});
    code = { ...made, until: Date.now() + made.minutes * 60000 };
  });

function pairing() {
  if (!code)
    return [
      h('p', {}, 'Install Tailscale on the phone too, and sign in with the same account as here.'),
      button('Show a code', show),
      wrongAt('code'),
    ];
  const [address] = code.link.split('#');
  return h(
    'div',
    { class: 'pairing' },
    qr(code.qr),
    h(
      'div',
      {},
      h('p', {}, 'Scan this with the camera of the phone. Or open the address there and type the code.'),
      h('p', { class: 'pair-code' }, `${code.code.slice(0, 4)}-${code.code.slice(4)}`),
      h('div', { class: 'copyline' }, h('code', {}, address), copyButton(address)),
      h('p', { class: 'quiet small' }, `Works once, until ${clock.format(code.until)}`),
      button(
        'Hide the code',
        () => {
          code = null;
          redraw();
        },
        { class: 'low' },
      ),
    ),
  );
}

const out = (href, words) => h('a', { class: 'b', href, target: '_blank', rel: 'noopener noreferrer' }, words);
const ADMIN = 'https://login.tailscale.com/admin/dns';

// One step: done with a tick, the first that does not hold open with the one thing to do, a later one only named.
function step(title, at, now, ...body) {
  const is = at < now ? 'done' : at === now ? 'now' : 'later';
  return h(
    'li',
    { class: is, 'data-step': is, ...(is === 'now' && { 'aria-current': 'step' }) },
    is === 'done' ? h('span', { class: 'tick', 'aria-hidden': 'true' }, icon('done', 's')) : '',
    h('h3', {}, title, h('span', { class: 'sr' }, { done: ': done', now: ': to do now', later: ': not yet' }[is])),
    is === 'now' ? body : '',
  );
}

export function draw() {
  const head = [backTo('chat', 'Phone and chat apps'), titled('Your phone')];
  if (app.me.device)
    return [titled('Your phone'), h('p', {}, 'This phone is paired.'), only('Phones are added and removed')];
  const waits = notYet(remote, 'Asking Tailscale');
  if (waits) return [head, waits];
  const { data } = remote;
  const turn = () =>
    act('power', async () => {
      const now = await api('/api/remote', { on: !data.on });
      remote.data = now;
      if (!now.on) code = null;
      if (now.note) throw new Error(now.note);
    });
  const power = [
    line(
      'Open for your phone',
      data.on ? `At ${data.url ?? `https://${data.name}/`}` : 'Nothing outside this computer reaches OpenTeam',
      toggle('Open for your phone', data.on, turn),
    ),
    wrongAt('power'),
  ];
  const again = () => h('p', { class: 'quiet small' }, 'This page checks again by itself.');
  const trouble = () => h('p', {}, `${data.problem} ${(data.next ?? '').replace(/, then try again\.$/, '.')}`); // the page tries by itself
  const steps = [
    [
      data.step > 0 ? 'Tailscale is installed' : 'Install Tailscale',
      h(
        'p',
        {},
        'Tailscale is the free app that makes a private network between your computer and your phone. It goes on this computer first.',
      ),
      out('https://tailscale.com/download', 'Get Tailscale'),
      again(),
    ],
    [data.step > 1 ? 'Signed in to Tailscale' : 'Sign in to Tailscale', trouble(), again()],
    [
      data.step > 2 ? 'Name and certificate ready' : 'Get a name and a certificate',
      trouble(),
      out(ADMIN, 'Open the Tailscale settings'),
      again(),
    ],
    ['Scan this code', h('div', { class: 'stacked' }, power, data.on ? pairing() : '')],
  ];
  return [
    head,
    h(
      'p',
      { class: 'quiet' },
      'Use this page from your phone, over your own private Tailscale network. A phone can write, answer, stop, attach files and say yes or no. Everything else stays on this computer.',
    ),
    h(
      'ol',
      { class: 'howto checked' },
      steps.map(([title, ...body], at) => step(title, at, data.step, ...body)),
    ),
    data.on && data.step < 3 ? power : '', // it can always be switched off
    h(
      'details',
      { class: 'more', 'data-key': 'how' },
      h('summary', {}, 'What the switch does'),
      h(
        'p',
        { class: 'quiet' },
        data.on
          ? 'Switched off, the entry in Tailscale goes, and no phone comes in any more.'
          : 'It runs this command, which shows OpenTeam to your own Tailscale devices only.',
      ),
      data.on ? '' : h('div', { class: 'copyline' }, h('code', {}, data.command), copyButton(data.command)),
    ),
    data.devices.length
      ? part(
          'Paired phones',
          null,
          rows(data.devices.map(phoneRow)),
          h('p', { class: 'quiet small' }, 'A phone that is not used for 30 days is signed out.'),
        )
      : '',
  ];
}
