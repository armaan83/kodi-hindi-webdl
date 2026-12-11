// SW for Latest WEB-DL PWA — cache the app shell so it's installable + offline
const CACHE = 'webdl-v1';
const SHELL = ['.', 'manifest.json', 'icon.png', 'icon-192.png', 'favicon.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  // Only handle same-origin / feed assets (never intercept youtube, webtorrent CDN, posters)
  if (url.origin !== location.origin) return;

  // Network-first, fall back to cache on failure (keeps feed fresh when online)
  e.respondWith(
    fetch(req)
      .then((res) => {
        const copy = res.clone();
        if (res.ok) {
          caches.open(CACHE).then((c) => c.put(req, copy));
        }
        return res;
      })
      .catch(() =>
        caches.match(req).then((hit) =>
          hit || new Response('Offline', { status: 503, statusText: 'Offline' })
        )
      )
  );
});
