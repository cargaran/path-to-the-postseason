// cargaran-path-to-the-postseason-v6 — app-shell service worker.
// Cache-first shell; ESPN cross-origin GETs: network-first, fall back to cache.
// sports-search-fix-v1
// how-it-works-link-v1
// team-logos-v1
// bowl-predictions-v1
const CACHE = 'cargaran-path-to-the-postseason-v6';
const SHELL = ['./', './index.html', './data.js', './manifest.json', './icon-192.png', './icon-512.png', './icon-512-maskable.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (url.hostname === 'site.api.espn.com') {
    event.respondWith(
      fetch(event.request).then((res) => {
        const copy = res.clone();
        caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        return res;
      }).catch(() => caches.match(event.request, { ignoreSearch: true }))
    );
    return;
  }
  if (url.origin !== self.location.origin) return; // other cross-origin: network only
  event.respondWith(caches.match(event.request, { ignoreSearch: true }).then((hit) => hit || fetch(event.request)));
});
