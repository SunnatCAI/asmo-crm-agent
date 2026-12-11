// ASMO kassa: internet yo'qligida ham kassa sahifasi ochilishi uchun.
// Sahifa va kassalar ro'yxati avval serverdan olinadi (yangisi), server javob bermasa saqlangan nusxa beriladi.
// /api/ so'rovlari keshlanmaydi: sotuvlar navbati sahifaning o'zida (localStorage) saqlanadi.
const CACHE = "asmo-pos-v1";
const SHELL = ["/", "/registers"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin || !SHELL.includes(url.pathname)) return;
  event.respondWith(
    fetch(event.request).then((response) => {
      if (response.ok) {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put(url.pathname, copy));
      }
      return response;
    }).catch(() => caches.match(url.pathname))
  );
});
