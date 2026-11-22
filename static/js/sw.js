// Daily Stretch service worker.
// Caches the app shell and exercise pictures so the player loads instantly. Pages and data
// always come from the network (they're personal and live). Push handling arrives with the
// reminders.
const CACHE = "stretch-__VERSION__";
const SHELL = [
  "/static/css/app.css?v=__VERSION__",
  "/static/js/app.js?v=__VERSION__",
  "/static/vendor/htmx.min.js?v=2.0.4",
  "/icons/icon-192.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("stretch-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/static/") || url.pathname.startsWith("/icons/")) {
    event.respondWith(
      caches.open(CACHE).then((cache) =>
        cache.match(event.request).then((hit) =>
          hit || fetch(event.request).then((resp) => {
            if (resp.ok) cache.put(event.request, resp.clone());
            return resp;
          })
        )
      )
    );
  }
});
