"use strict";
// Lets the site install on a phone. Caches only the page's own files, never /api answers or documents.
const CACHE = "app-v10";
const FILES = ["/", "/static/style.css", "/static/phrases.js", "/static/i18n.js", "/static/app.js", "/static/app.webmanifest", "/static/icon-192.png"];
self.addEventListener("install", e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n.startsWith("app-") && n !== CACHE).map(n => caches.delete(n)))).then(() => clients.claim())));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || !FILES.includes(url.pathname)) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(url.pathname, copy)); } return r; }).catch(() => caches.match(url.pathname)));
});
