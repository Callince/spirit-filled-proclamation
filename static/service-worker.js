// Spirit-Filled Proclamation — Service Worker (PWA + push)
const CACHE = 'sfp-v2';  // bumped so 'activate' purges the stale v1 shell
const SHELL = ['/', '/static/css/style.css', '/static/js/main.js', '/static/img/logo.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL).catch(() => {})));
  self.skipWaiting();
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then(keys =>
    Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))
  ));
  self.clients.claim();
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;

  // Network-first for everything; the SW cache is only the offline fallback.
  // (fetch() still honours the browser's HTTP cache.) Cache-first used to
  // freeze CSS/JS at whatever version a visitor first loaded.
  const isHTML = (req.headers.get('accept') || '').includes('text/html');
  e.respondWith(
    fetch(req).then(resp => {
      if (resp.ok && (isHTML || SHELL.includes(url.pathname))) {
        const copy = resp.clone();
        caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {});
      }
      return resp;
    }).catch(() => caches.match(req).then(r => r || (isHTML ? caches.match('/') : Response.error())))
  );
});

self.addEventListener('push', (e) => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch { data = { title: 'Prayer', body: e.data && e.data.text() }; }
  const opts = {
    body: data.body || 'Time to pray.',
    icon: data.icon || '/static/icons/icon-192.png',
    badge: data.badge || '/static/icons/icon-96.png',
    tag: data.tag || 'sfp',
    data: { url: data.url || '/' }
  };
  e.waitUntil(self.registration.showNotification(data.title || 'Spirit-Filled Proclamation', opts));
});

self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || '/';
  e.waitUntil(clients.openWindow(url));
});
