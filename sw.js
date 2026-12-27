// cargaran-path-to-the-postseason-v8 — app-shell service worker.
// v8: predictions-vs-reality-v1 (graded picks tab + per-team call strip).
// v7 (Dec 17, 2026): page and data.js are NETWORK-FIRST (fresh whenever online, saved copy only offline),
// so the hourly auto-refresh reaches installed apps (Microsoft Store). Icons/manifest stay cache-first.
// ESPN cross-origin GETs: network-first, fall back to cache.
// sports-search-fix-v1
// how-it-works-link-v1
// team-logos-v1
// bowl-predictions-v1
// auto-refresh-v1
const CACHE = 'cargaran-path-to-the-postseason-v8';
const SHELL = ['./', './index.html', './data.js', './manifest.json', './icon-192.png', './icon-512.png', './icon-512-maskable.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
function networkFirst(request) {
  return fetch(request, { cache: 'no-store' }).then((res) => {
    if (res && res.ok) { const copy = res.clone(); caches.open(CACHE).then((cache) => cache.put(request, copy)); }
    return res;
  }).catch(() => caches.match(request, { ignoreSearch: true }));
}
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (url.hostname === 'site.api.espn.com') { event.respondWith(networkFirst(event.request)); return; }
  if (url.origin !== self.location.origin) return; // other cross-origin: network only
  const p = url.pathname;
  if (event.request.mode === 'navigate' || p.endsWith('/') || p.endsWith('/index.html') || p.endsWith('/data.js')) {
    event.respondWith(networkFirst(event.request)); return;
  }
  event.respondWith(caches.match(event.request, { ignoreSearch: true }).then((hit) => hit || fetch(event.request)));
});