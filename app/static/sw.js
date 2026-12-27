"use strict";
// Keeps only the field-check page and its files for offline use. No personal data is cached.
const FILES = ["/static/verify.html", "/static/verify.js", "/static/phrases.js", "/static/style.css", "/static/manifest.webmanifest", "/static/icon-192.png"];
self.addEventListener("install", e => e.waitUntil(caches.open("field-v11").then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(clients.claim()));
self.addEventListener("fetch", e => {
  const path = new URL(e.request.url).pathname;
  if (e.request.method === "GET" && FILES.includes(path)) e.respondWith(fetch(e.request).catch(() => caches.match(path)));
});
