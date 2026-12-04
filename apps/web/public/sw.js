/* Hamkhuneh browser notifications (Phase 8). Shows a push the server sent (already in the member's language) and opens
   its page when clicked. Nothing else: no caching, no background sync. */
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }
  const title = data.title || "Hamkhuneh";
  event.waitUntil(self.registration.showNotification(title, { body: data.body || "", data: { link: data.link || "/" }, lang: (data.link || "").startsWith("/fa") ? "fa" : "en", dir: "auto" }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const link = (event.notification.data && event.notification.data.link) || "/";
  const url = new URL(link, self.location.origin);
  if (url.origin !== self.location.origin) return;
  event.waitUntil(self.clients.openWindow(url.href));
});
