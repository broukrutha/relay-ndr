/* Shows a notification while no Relay page is open, and brings the right page
   back when it is tapped. It keeps nothing and answers no page requests. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (e) => {
  let news = {};
  try {
    news = e.data.json();
  } catch {}
  e.waitUntil(
    self.registration.showNotification(news.title || "Dellivery", {
      body: news.body || "",
      tag: news.tag || "relay",
      renotify: true,
      icon: "/assets/icon-192.png",
      badge: "/assets/badge-96.png",
      data: { url: news.url || "/" },
    }),
  );
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const asked = new URL(e.notification.data.url, self.location.origin);
  const here = asked.pathname + asked.hash; // never another site
  e.waitUntil(
    (async () => {
      const pages = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const same = pages.find((page) => new URL(page.url).pathname + new URL(page.url).hash === here);
      if (same) return same.focus();
      const desk = asked.pathname !== "/chat" && pages.find((page) => new URL(page.url).pathname === asked.pathname);
      if (desk) {
        desk.postMessage({ open: asked.hash.slice(1) });
        return desk.focus();
      }
      return self.clients.openWindow(here);
    })(),
  );
});
