// Notices when something waits or has ended, their sound, and staying connected when a phone sleeps. Settings > General
// turns them on.
import { button } from '../../parts/button.js';
import { toggle } from '../../parts/choice.js';
import { app } from '../../app/state.js';
import { store } from '../../app/store.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { act, line, redraw, wrongAt } from './page.js';
import { h } from '../../parts/element.js';

const secure = location.protocol === 'https:';
const worker = 'serviceWorker' in navigator ? navigator.serviceWorker : null;
const pushes = secure && worker && 'PushManager' in window;
if (secure) worker?.register('/sw.js').catch(() => {});

/* ---------- staying connected ---------- */

// A phone stops a page that is out of sight, and its stream may die without saying so. Connect again when it is back.
let hidden = 0;
const back = () => {
  if (app.me?.device && hidden && Date.now() - hidden > 3000) hooks.reconnect();
  hidden = 0;
};
document.addEventListener('visibilitychange', () => (document.hidden ? (hidden = Date.now()) : back()));
window.addEventListener('pageshow', (e) => {
  if (e.persisted && app.me?.device) hooks.reconnect();
});
window.addEventListener('online', () => {
  if (app.me?.device) hooks.reconnect();
});

// With the keyboard open, iOS keeps the page as tall as before; the frame follows what can be seen instead.
const seen = window.visualViewport;
seen?.addEventListener('resize', () => {
  const open = seen.scale < 1.05 && window.innerHeight - seen.height > 120;
  document.body.classList.toggle('keyboard', open);
  if (open) {
    document.documentElement.style.setProperty('--seen', `${seen.height}px`);
    window.scrollTo(0, 0);
  }
});

/* ---------- notices on the computer ---------- */

const allowed = () => 'Notification' in window && Notification.permission === 'granted';
// Two kinds, each with its own switch. `notices` is what the one switch of before was kept as.
const KINDS = { waiting: 'openteam.notices.waiting', ended: 'openteam.notices.ended' };
const SOUND = 'openteam.notices.sound';
const wants = (kind) => allowed() && (store.get(KINDS[kind]) ?? store.get('notices')) === 'on';
const sounds = () => store.get(SOUND) === 'on';

/* ---------- the sound: two soft notes, made here, no file ---------- */

let audio = null;
function awake() {
  try {
    audio ??= new AudioContext();
    audio.resume();
  } catch {
    /* no sound here */
  }
  return audio;
}
// A browser lets a page make a sound only once the person has touched it.
for (const type of ['pointerdown', 'keydown'])
  window.addEventListener(type, () => sounds() && awake(), { once: true, capture: true });
function chime() {
  if (!awake()) return;
  const at = audio.currentTime;
  const loud = audio.createGain();
  loud.gain.setValueAtTime(0.0001, at);
  loud.gain.exponentialRampToValueAtTime(0.07, at + 0.02);
  loud.gain.exponentialRampToValueAtTime(0.0001, at + 0.6);
  loud.connect(audio.destination);
  for (const [pitch, after] of [
    [587, 0],
    [880, 0.13],
  ]) {
    const note = audio.createOscillator();
    note.frequency.value = pitch;
    note.connect(loud);
    note.start(at + after);
    note.stop(at + 0.6);
  }
}

// Shown by the browser, always without its own sound: the choice is "With a sound".
function show(title, body, tag) {
  const shown = new Notification(title, { body, tag, silent: true, icon: '/assets/icon-192.png' });
  if (sounds()) chime();
  return shown;
}

const opened = Date.now();
let told = 0;
let soon = 0;

async function tell() {
  soon = 0;
  let notice;
  try {
    notice = await api('/api/notice');
  } catch {
    return;
  }
  if (!notice.id || notice.id <= told || notice.id < opened) return;
  told = notice.id;
  if (!document.hidden && document.hasFocus()) return; // the person is looking already
  // The answer says what it is about in its words only.
  if (!wants(notice.kind === 'ended' ? 'ended' : 'waiting')) return;
  const shown = show(notice.title, notice.body, 'openteam');
  shown.onclick = () => {
    window.focus();
    location.hash = `room=${encodeURIComponent(notice.room)}`;
    shown.close();
  };
}

hooks.stream = (from) => {
  // A phone gets its notices from the service worker.
  const look = () => {
    if (!soon && !app.me?.device && Object.keys(KINDS).some(wants)) soon = setTimeout(tell, 1500);
  };
  for (const type of ['approval', 'run']) from.addEventListener(type, look);
};

/* ---------- the setting ---------- */

const NAME = 'Notices';
const SAYS = 'When something waits for you, or a long task has ended';
const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
let phone = null; // { on, key, mine } on a phone, once it is known

export async function readPhone() {
  if (!app.me?.device || !pushes) return;
  await act('notices', async () => {
    const [state, mine] = await Promise.all([
      api('/api/push'),
      worker.ready.then((w) => w.pushManager.getSubscription()),
    ]);
    phone = { key: state.key, mine, on: state.on && !!mine && Notification.permission === 'granted' };
  });
}

const turnPhone = () =>
  act(
    'notices',
    async () => {
      try {
        if (phone.on) {
          await phone.mine.unsubscribe();
          await api('/api/push', { endpoint: null });
        } else {
          if ((await Notification.requestPermission()) !== 'granted')
            throw new Error(
              'Notices are blocked. Allow them for OpenTeam in the settings of this phone, then try again.',
            );
          const made = await (
            await worker.ready
          ).pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(phone.key) });
          await api('/api/push', { endpoint: made.endpoint });
        }
      } catch (error) {
        // The browser's own words for a refused subscription say nothing to a person.
        throw error instanceof DOMException
          ? new Error(
              'This browser did not let OpenTeam turn notices on. Allow notices for OpenTeam in the settings of the phone, then try again.',
            )
          : error;
      }
    },
    readPhone,
  );

// The browser asks the person once; a switch turns on only after a yes.
const permitted = async () => allowed() || (await Notification.requestPermission()) === 'granted';

async function turnKind(kind) {
  const on = !wants(kind);
  if (on && !(await permitted())) return redraw();
  // The other one keeps what it showed, also where only the old single switch was ever set.
  for (const other of Object.keys(KINDS))
    if (store.get(KINDS[other]) == null) store.set(KINDS[other], wants(other) ? 'on' : 'off');
  store.set(KINDS[kind], on ? 'on' : 'off');
  redraw();
}

function turnSound() {
  store.set(SOUND, sounds() ? null : 'on');
  if (sounds()) chime(); // heard once, so that one knows it
  redraw();
}

let tried = ''; // what "Send a test" did
async function test() {
  tried = '';
  if (await permitted()) {
    try {
      show('OpenTeam', 'This is a test. Notices look like this.', 'openteam-test');
      tried = 'Sent. If nothing showed, allow notices for your browser in the settings of this computer.';
    } catch {
      tried = 'This browser could not show the test.';
    }
  }
  redraw();
}

const SWITCHES = [
  ['waiting', 'When something waits for you', 'A question, something to allow, or news on a pull request.'],
  ['ended', 'When work has ended', 'After a long task. A quick answer stays quiet.'],
];

export function noticeRows() {
  if (app.me.device) {
    if (!pushes)
      return line(
        'Not available here',
        /iPhone|iPad/.test(navigator.userAgent)
          ? 'On an iPhone they work once OpenTeam is on the home screen: press Share, then Add to Home Screen, and open it from there.'
          : 'This browser cannot show notices from OpenTeam. Use Chrome, Edge, Firefox or Safari.',
      );
    return [
      line(
        NAME,
        `${SAYS}. The push service of Apple, Google or Mozilla only learns that there is something, not what.`,
        phone ? toggle(NAME, phone.on, turnPhone) : '',
      ),
      wrongAt('notices'),
    ];
  }
  if (navigator.userAgent.includes('OpenTeamApp'))
    return line(
      'Shown by the app',
      `${SAYS}. The OpenTeam app shows them. You allow them or turn them off in System Settings, under Notifications.`,
    );
  if (!('Notification' in window)) return line('Not available here', 'This browser cannot show notices.');
  if (Notification.permission === 'denied')
    return line('Blocked by your browser', 'Allow notices from this page in the site settings of the browser.');
  return [
    SWITCHES.map(([kind, name, about]) =>
      line(
        name,
        about,
        toggle(name, wants(kind), () => turnKind(kind), { 'data-key': kind }),
      ),
    ),
    line('With a sound', 'A short, soft one.', toggle('With a sound', sounds(), turnSound)),
    line(
      'Send a test',
      'Notices come while this page is open but out of sight.',
      button('Send a test', test, { class: 'low' }),
    ),
    tried ? h('p', { class: 'quiet small', role: 'status' }, tried) : '',
  ];
}
