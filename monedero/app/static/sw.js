/* Service worker del Monedero.
   - Guarda en caché los recursos estáticos (CSS, JS, iconos) para que la app abra rápido.
   - Las páginas y la API van siempre a la red (el saldo nunca se muestra desde caché);
     si no hay conexión se enseña una página de aviso. */
const VERSION = "monedero-v1.4.0";
const STATIC = [
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/js/wallet.js",
  "/static/js/scanner.js",
  "/static/js/sell.js",
  "/static/js/topup.js",
  "/static/js/transfer.js",
  "/static/vendor/jsQR.js",
  "/static/offline.html",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(STATIC)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/static/")) {
    // stale-while-revalidate para estáticos
    event.respondWith(
      caches.open(VERSION).then((cache) =>
        cache.match(req, { ignoreSearch: true }).then((hit) => {
          const net = fetch(req).then((res) => {
            if (res.ok) cache.put(req, res.clone());
            return res;
          }).catch(() => hit);
          return hit || net;
        })
      )
    );
    return;
  }

  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match("/static/offline.html")));
  }
});
