// Varsha: keeps the pages and the forecast you opened last readable without a connection, and shows notifications.
const STORE = "varsha-3";
const HOME = new URL("./", self.location).pathname;

self.addEventListener("install", (e) => e.waitUntil(self.skipWaiting()));
self.addEventListener("activate", (e) =>
  e.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((n) => n.startsWith("varsha-") && n !== STORE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  ),
);

const keep = async (request, response) => {
  if (response.ok && response.type === "basic") {
    const store = await caches.open(STORE);
    await store.put(request, response.clone());
    const all = await store.keys();
    if (all.length > 400) await Promise.all(all.slice(0, 80).map((r) => store.delete(r)));
  }
  return response;
};

/** What was kept earlier, marked so that the page can say so. */
const kept = async (key) => {
  const r = await caches.match(key);
  return r && new Response(r.body, { status: r.status, headers: [...r.headers, ["X-Saved-Copy", "1"]] });
};

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin || !url.pathname.startsWith(HOME) || url.pathname.startsWith(`${HOME}api/`)) return;
  // A page is stored under its path: the place and crop are in the query and are read by the page itself.
  const key = e.request.mode === "navigate" ? new Request(url.origin + url.pathname) : e.request;
  if (url.pathname.includes("/_next/static/")) {
    e.respondWith(caches.match(key).then((hit) => hit || fetch(e.request).then((r) => keep(key, r))));
    return;
  }
  e.respondWith(
    fetch(e.request)
      .then((r) => keep(key, r))
      .catch(async () => {
        const home = url.origin + HOME;
        const other = e.request.mode === "navigate" && url.pathname !== HOME && (await caches.match(home));
        return (await kept(key)) || (other ? Response.redirect(home) : Response.error());
      }),
  );
});

self.addEventListener("push", (e) => {
  const x = e.data ? e.data.json() : {};
  e.waitUntil(self.registration.showNotification(x.title || "Varsha", { body: x.body || "", lang: x.lang, icon: `${HOME}icon-192.png`, badge: `${HOME}badge.png`, tag: "varsha-advice", data: { url: x.url } }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const target = new URL(e.notification.data?.url || HOME, self.location);
  if (target.origin === self.location.origin) e.waitUntil(self.clients.openWindow(target.href));
});
