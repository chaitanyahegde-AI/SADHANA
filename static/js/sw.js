/* Sadhana app: service worker.
   - Pages always come fresh from the server (prices, stock and carts must never be stale).
   - If there is no internet, a friendly "You're offline" page shows instead of Chrome's error.
   - Images, styles and scripts are kept on the phone so the app opens fast. */
var CACHE = "sadhana-v1";
var OFFLINE = "/offline";

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) {
    return c.addAll([OFFLINE, "/static/images/logo.png", "/static/images/app/icon-192.png"]);
  }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;                       // forms, payments: straight to the server
  var url = new URL(req.url);
  if (url.origin !== location.origin) return;

  if (req.mode === "navigate") {                          // a page
    e.respondWith(fetch(req).catch(function () { return caches.match(OFFLINE); }));
    return;
  }
  if (url.pathname.indexOf("/static/") === 0) {           // images, CSS, JS: phone copy first, refresh in the background
    e.respondWith(caches.open(CACHE).then(function (c) {
      return c.match(req).then(function (hit) {
        var fresh = fetch(req).then(function (res) {
          if (res.ok) c.put(req, res.clone());
          return res;
        }).catch(function () { return hit; });
        return hit || fresh;
      });
    }));
  }
});
