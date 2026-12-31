// Notices when something waits or has ended, and staying connected when a phone sleeps. Settings > Notices turns them on.
import { toggle } from '../../parts/choice.js';
import { app } from '../../app/state.js';
import { hooks } from '../../app/hooks.js';
import { api } from '../../app/server.js';
import { act, line, redraw, wrongAt } from './page.js';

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

const wants = () => {
  try {
    return localStorage.getItem('notices') === 'on' && Notification.permission === 'granted';
  } catch {
    return false;
  }
};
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
  const shown = new Notification(notice.title, { body: notice.body, tag: 'openteam', icon: '/assets/icon-192.png' });
  shown.onclick = () => {
    window.focus();
    location.hash = `room=${encodeURIComponent(notice.room)}`;
    shown.close();
  };
}

hooks.stream = (from) => {
  // A phone gets its notices from the service worker.
  const look = () => {
    if (!soon && !app.me?.device && wants()) soon = setTimeout(tell, 1500);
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

async function turnHere() {
  const yes = !wants() && (await Notification.requestPermission()) === 'granted';
  try {
    localStorage.setItem('notices', yes ? 'on' : 'off');
  } catch {
    /* storage is off */
  }
  redraw();
}

export function noticeLine() {
  if (app.me.device) {
    if (!pushes)
      return line(
        NAME,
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
      NAME,
      `${SAYS}. The OpenTeam app shows them. You allow them or turn them off in System Settings, under Notifications.`,
    );
  if (!('Notification' in window)) return line(NAME, 'This browser cannot show notices.');
  if (Notification.permission === 'denied')
    return line(NAME, 'Your browser blocks notices from this page. Allow them in the site settings of the browser.');
  return line(NAME, `${SAYS}, while this page is open but out of sight`, toggle(NAME, wants(), turnHere));
}
