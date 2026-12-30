// The page on a phone: Settings > Phone (on the computer) and Settings > Notices, the notices themselves, and staying
// connected when the phone sleeps.
import { h } from '../../parts/element.js';
import { ago, when } from '../../parts/words.js';
import { cancel, close, dialog } from '../../parts/dialog.js';
import { form } from '../../parts/field.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { addSection, redraw } from './settings.js';

const secure = location.protocol === 'https:';
const worker = 'serviceWorker' in navigator ? navigator.serviceWorker : null;
if (secure) worker?.register('/sw.js').catch(() => {});

/* ---------- staying connected ---------- */

// A phone stops a page that is out of sight, and its stream may die without saying so. Connect again when it is back.
let hidden = 0;
const back = () => { if (app.me?.device && hidden && Date.now() - hidden > 3000) hooks.reconnect(); hidden = 0; };
document.addEventListener('visibilitychange', () => (document.hidden ? (hidden = Date.now()) : back()));
window.addEventListener('pageshow', (e) => { if (e.persisted && app.me?.device) hooks.reconnect(); });
window.addEventListener('online', () => { if (app.me?.device) hooks.reconnect(); });

// With the keyboard open, iOS keeps the page as tall as before; the frame follows what can be seen instead.
const seen = window.visualViewport;
seen?.addEventListener('resize', () => {
  const open = seen.scale < 1.05 && window.innerHeight - seen.height > 120;
  document.body.classList.toggle('keyboard', open);
  if (open) { document.documentElement.style.setProperty('--seen', `${seen.height}px`); window.scrollTo(0, 0); }
});

/* ---------- notices on the computer ---------- */

const wants = () => { try { return localStorage.getItem('notices') === 'on' && Notification.permission === 'granted'; } catch { return false; } };
const opened = Date.now();
let told = 0;
let soon = 0;

async function tell() {
  soon = 0;
  let notice;
  try { notice = await api('/api/notice'); } catch { return; }
  if (!notice.id || notice.id <= told || notice.id < opened) return;
  told = notice.id;
  if (!document.hidden && document.hasFocus()) return;  // the person is looking already
  const shown = new Notification(notice.title, { body: notice.body, tag: 'openteam', icon: '/assets/icon-192.png' });
  shown.onclick = () => { window.focus(); location.hash = `room=${encodeURIComponent(notice.room)}`; shown.close(); };
}

hooks.stream = (source) => {
  // A phone gets its notices from the service worker.
  const look = () => { if (!soon && !app.me?.device && wants()) soon = setTimeout(tell, 1500); };
  for (const type of ['approval', 'run']) source.addEventListener(type, look);
};

/* ---------- Settings > Notices ---------- */

const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));

function toggle(name, on, change) {
  return h('button', { type: 'button', role: 'switch', class: 'sw', 'aria-checked': String(on), 'aria-label': name, onclick: change });
}

function line(title, text, control) {
  return h('div', { class: 'option' }, h('div', {}, h('strong', {}, title), h('p', {}, text)), control ?? '');
}

async function subscription() {
  if (!secure || !worker || !('PushManager' in window)) return null;
  return (await worker.ready).pushManager.getSubscription();
}

async function onPhone(box) {
  if (!secure || !worker || !('PushManager' in window)) {
    const apple = /iPhone|iPad/.test(navigator.userAgent);
    box.append(h('p', {}, apple ? 'On an iPhone, notices work once OpenTeam is on the home screen: press Share, then Add to Home Screen, and open it from there.' : 'This browser cannot show notices from OpenTeam. Use Chrome, Edge, Firefox or Safari.'));
    return;
  }
  const problem = h('p', { class: 'error', role: 'alert', hidden: true });
  const [state, mine] = await Promise.all([api('/api/push'), subscription()]);
  const on = state.on && !!mine && Notification.permission === 'granted';
  const change = async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    try {
      if (on) {
        await mine.unsubscribe();
        await api('/api/push', { endpoint: null });
      } else {
        if (await Notification.requestPermission() !== 'granted') throw new Error('Notices are blocked. Allow them for OpenTeam in the settings of this phone, then try again.');
        const made = await (await worker.ready).pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(state.key) });
        await api('/api/push', { endpoint: made.endpoint });
      }
      redraw();
    } catch (error) {
      // The browser's own words for a refused subscription say nothing to a person.
      problem.textContent = error instanceof DOMException ? 'This browser did not let OpenTeam turn notices on. Allow notices for OpenTeam in the settings of the phone, then try again.' : error.message;
      problem.hidden = false;
      button.disabled = false;
    }
  };
  box.append(line('Notices on this phone', on ? 'On. The phone says when something waits or a long task has ended.' : 'Say when something waits for you or a long task has ended.', toggle('Notices on this phone', on, change)),
    h('p', { class: 'quiet small' }, 'The notice goes through the push service of Apple, Google or Mozilla and carries no text. The phone then asks your computer what happened.'), problem);
}

function onComputer(box) {
  if (!('Notification' in window)) { box.append(h('p', {}, 'This browser cannot show notices.')); return; }
  const on = wants();
  const blocked = Notification.permission === 'denied';
  box.append(line('Notices on this computer', blocked ? 'Your browser blocks notices from this page. Allow them in the site settings of the browser.'
    : 'Say when something waits for you or a long task has ended, while this page is open but out of sight.',
  blocked ? null : toggle('Notices on this computer', on, async () => {
    const yes = !on && await Notification.requestPermission() === 'granted';
    try { localStorage.setItem('notices', yes ? 'on' : 'off'); } catch { /* storage is off */ }
    redraw();
  })));
}

addSection({ id: 'notices', title: 'Notices', order: 70, live: false, draw(box) {
  box.append(h('h2', {}, 'Notices'));
  if (!app.me.device) return onComputer(box);
  onPhone(box).catch((error) => box.append(h('p', { class: 'error', role: 'alert' }, error.message)));
} });

/* ---------- Settings > Phone ---------- */

let pairingCode = null;  // {code, link, qr, until}: kept while the section is drawn again

function qr(rows) {
  const NS = 'http://www.w3.org/2000/svg';
  const size = rows.length + 8;  // the white border that a camera needs
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${size} ${size}`);
  svg.setAttribute('class', 'qr');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'QR code that opens OpenTeam on the phone');
  const ground = document.createElementNS(NS, 'rect');
  for (const [key, value] of Object.entries({ width: size, height: size, fill: '#fff' })) ground.setAttribute(key, value);
  const dots = document.createElementNS(NS, 'path');
  dots.setAttribute('d', rows.map((row, y) => [...row].map((cell, x) => (cell === '1' ? `M${x + 4} ${y + 4}h1v1h-1z` : '')).join('')).join(''));
  dots.setAttribute('fill', '#000');
  svg.append(ground, dots);
  return svg;
}

function removePhone(phone, done) {
  dialog(`Remove ${phone.name}?`, form(async () => {
    await api(`/api/remote/devices/${phone.id}/revoke`, {});
    close();
    done();
  }, h('p', {}, 'It is signed out at once. To use it again, pair it again.'),
  h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main bad' }, 'Remove phone'))));
}

function renamePhone(phone, done) {
  const input = h('input', { name: 'name', value: phone.name, maxlength: 60, required: true, autocomplete: 'off' });
  dialog('Rename phone', form(async (data) => {
    await api(`/api/remote/devices/${phone.id}`, { name: data.get('name') });
    close();
    done();
  }, h('label', { class: 'f' }, 'Name', input), h('div', { class: 'acts' }, cancel(), h('button', { type: 'submit', class: 'b main' }, 'Save name'))));
  input.select();
}

function phonePage(box) {
  const body = h('div', {});
  let now = null;
  let problem = '';
  let timer = 0;
  const again = async () => { try { now = await api('/api/remote'); draw(); } catch (error) { problem = error.message; draw(); } };
  const run = async (e, work) => {
    const button = e.currentTarget;
    button.disabled = true;
    problem = '';
    try { await work(); } catch (error) { problem = error.message; }
    button.disabled = false;
    draw();
  };
  const watch = () => {
    clearTimeout(timer);
    if (!pairingCode) return;
    timer = setTimeout(async () => {
      if (!body.isConnected) return;
      if (Date.now() > pairingCode.until) { pairingCode = null; return draw(); }
      const before = now.devices.length;
      try { now = await api('/api/remote'); } catch { return watch(); }
      if (now.devices.length > before) { pairingCode = null; draw(); } else watch();
    }, 2000);
  };
  const draw = () => {
    if (!now) { body.replaceChildren(problem ? h('p', { class: 'error', role: 'alert' }, problem) : h('p', { class: 'quiet small' }, 'Asking Tailscale…')); return; }
    const power = toggle('Phone access', now.on, (e) => run(e, async () => {
      now = await api('/api/remote', { on: !now.on });
      if (!now.on) pairingCode = null;
      problem = now.note ?? '';
    }));
    power.disabled = !now.on && !!now.problem;
    body.replaceChildren(...[
      line('Phone access', now.on ? `On. Your phone reaches this page at ${now.url ?? `https://${now.name}/`}` : 'Off. Nothing outside this computer reaches OpenTeam.', power),
      now.problem ? h('p', { class: 'error', role: 'alert' }, `${now.problem} ${now.next ?? ''}`) : '',
      problem ? h('p', { class: 'error', role: 'alert' }, problem) : '',
      now.problem && !now.on ? h('button', { type: 'button', class: 'b add', onclick: (e) => run(e, async () => { now = await api('/api/remote'); }) }, 'Check again') : '',
      h('p', { class: 'quiet small' }, now.on ? 'Switching it off removes this entry from Tailscale and closes the door for every phone.' : 'Switching it on runs this command, which shows OpenTeam to your own Tailscale devices only:'),
      now.on ? '' : h('pre', { class: 'command' }, h('code', {}, now.command)),
      now.on ? h('h3', {}, 'Pair a phone') : '',
      now.on && !pairingCode ? h('p', {}, 'Install Tailscale on the phone and sign in with the same account as here. Then show a code and scan it.') : '',
      now.on && !pairingCode ? h('button', { type: 'button', class: 'b add', onclick: (e) => run(e, async () => {
        const made = await api('/api/remote/code', {});
        pairingCode = { ...made, until: Date.now() + made.minutes * 60000 };
        watch();
      }) }, 'Show a code') : '',
      now.on && pairingCode ? h('div', { class: 'pairing' }, qr(pairingCode.qr), h('div', {},
        h('p', {}, 'Scan this with the camera of the phone, or open the address there and type the code.'),
        h('p', { class: 'pair-code' }, `${pairingCode.code.slice(0, 4)}-${pairingCode.code.slice(4)}`),
        h('p', { class: 'quiet small path' }, pairingCode.link.split('#')[0]),
        h('p', { class: 'quiet small' }, `Works once, until ${new Date(pairingCode.until).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}.`),
        h('button', { type: 'button', class: 'b', onclick: () => { pairingCode = null; draw(); } }, 'Hide'))) : '',
      h('h3', {}, 'Paired phones'),
      now.devices.length ? '' : h('p', {}, 'None yet.'),
      ...now.devices.map((phone) => h('div', { class: 'member phone' },
        h('div', {}, h('strong', {}, phone.name), h('p', {}, phone.login), h('p', {}, 'Paired ', when(phone.paired), ` · last used ${ago(phone.seen) === 'now' ? 'just now' : `${ago(phone.seen)} ago`}`, phone.notices ? ' · gets notices' : '')),
        h('div', { class: 'acts' }, h('button', { type: 'button', class: 'b plain', 'aria-label': `Rename ${phone.name}`, onclick: () => renamePhone(phone, again) }, 'Rename'),
          h('button', { type: 'button', class: 'b plain bad', 'aria-label': `Remove ${phone.name}`, onclick: () => removePhone(phone, again) }, 'Remove')))),
      h('p', { class: 'quiet small' }, 'A phone can write, answer, stop, attach files, and allow an action once or refuse it. Everything else is done on this computer. A phone that is not used for 30 days is signed out.'),
    ].filter(Boolean));
  };
  box.append(h('h2', {}, 'Phone'), h('p', {}, 'Use this page from your phone, over your own private Tailscale network.'), body);
  draw();
  watch();
  again();
}

addSection({ id: 'phone', title: 'Phone', order: 60, live: false, draw(box) {
  if (app.me.device) box.append(h('h2', {}, 'Phone'), h('p', {}, 'This phone is paired. Phones are managed on the computer.'));
  else phonePage(box);
} });
