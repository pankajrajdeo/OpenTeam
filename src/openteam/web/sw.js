// Installed only where the page is served over HTTPS, that is, on a paired phone. It keeps no conversation: only the
// few files of the page that says the computer cannot be reached.
const SHELL = 'openteam-shell-5';
const FILES = [
  '/offline.html',
  '/app/theme.js',
  '/styles/tokens.css',
  '/styles/base.css',
  '/styles/parts.css',
  '/styles/pair.css',
  '/assets/icon.svg',
  '/assets/icon-192.png',
];

self.addEventListener('install', (e) =>
  e.waitUntil(
    caches
      .open(SHELL)
      .then((c) => c.addAll(FILES))
      .then(() => self.skipWaiting()),
  ),
);
self.addEventListener('activate', (e) =>
  e.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((n) => n !== SHELL).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  ),
);

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (e.request.mode === 'navigate') {
    // 502 to 504 come from Tailscale when the computer is awake and OpenTeam is not.
    e.respondWith(
      fetch(e.request)
        .then((r) => (r.status >= 502 && r.status <= 504 ? caches.match('/offline.html') : r))
        .catch(() => caches.match('/offline.html')),
    );
  } else if (FILES.includes(url.pathname)) {
    e.respondWith(fetch(e.request).catch(() => caches.match(url.pathname)));
  }
});

// A push carries nothing. What to say is asked of the computer, with this phone's own sign-in.
self.addEventListener('push', (e) =>
  e.waitUntil(
    (async () => {
      let notice = {};
      try {
        notice = await (await fetch('/api/notice', { credentials: 'same-origin', cache: 'no-store' })).json();
      } catch {
        /* it is out of reach */
      }
      await self.registration.showNotification(notice.title ?? 'OpenTeam needs you', {
        body: notice.body ?? '',
        tag: 'openteam',
        renotify: true,
        icon: '/assets/icon-192.png',
        data: { url: notice.url ?? '/' },
      });
    })(),
  ),
);

self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  e.waitUntil(
    (async () => {
      const url = new URL(e.notification.data?.url ?? '/', location.origin).href;
      const [open] = await self.clients.matchAll({ type: 'window' });
      if (!open) return self.clients.openWindow(url);
      await open.focus();
      return open.navigate(url).catch(() => {});
    })(),
  );
});
