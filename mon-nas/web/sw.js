"use strict";
// Reçoit les notifications quand Mon NAS est fermé. Ne garde aucune page ni aucun fichier en mémoire.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data.json(); } catch { /* message vide */ }
  e.waitUntil(self.registration.showNotification(String(d.titre || "Mon NAS"), {
    body: String(d.texte || "Ouvre Mon NAS pour voir ce qui se passe."), tag: String(d.cle || "mon-nas"), renotify: true, icon: "/icone.png", badge: "/icone.png",
  }));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil((async () => {
    const pages = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    if (pages.length) { await pages[0].focus(); pages[0].postMessage("notifications"); }
    else await self.clients.openWindow("/#/?notifications");
  })());
});
