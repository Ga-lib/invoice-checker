// Keeps the design files on the device, and shows a page when there is no internet.
// Never stores anything from /api, because that is private.
const CACHE = "invoice-check-1";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add("/offline.html")));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match("/offline.html")));
  } else if (url.pathname.startsWith("/assets/")) {
    // These names change with their content, so a stored copy is never old.
    event.respondWith(
      caches.match(request).then(
        (saved) =>
          saved ??
          fetch(request).then((reply) => {
            if (reply.ok) {
              const copy = reply.clone();
              event.waitUntil(caches.open(CACHE).then((cache) => cache.put(request, copy)));
            }
            return reply;
          }),
      ),
    );
  }
});
