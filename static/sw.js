// Minimal service worker: makes the app installable. No offline cache of content —
// answers and documents must never be stored on the device by the browser.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', () => {});
