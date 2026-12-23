// WealthIQ service worker: makes the app installable, keeps the app shell available
// offline, and shows browser push alerts. API responses are never cached.
const CACHE = 'wealthiq-shell-v1'
const SHELL = ['/', '/manifest.webmanifest', '/icons/icon-192.png']

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api')) return
  if (request.mode === 'navigate') {
    // Network first, so a new version always loads when online.
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone()
          caches.open(CACHE).then((cache) => cache.put('/', copy))
          return response
        })
        .catch(() => caches.match('/')),
    )
    return
  }
  if (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/')) {
    // Built assets have content hashes in their names, so cached copies never go stale.
    event.respondWith(
      caches.match(request).then(
        (cached) =>
          cached ||
          fetch(request).then((response) => {
            if (response.ok) {
              const copy = response.clone()
              caches.open(CACHE).then((cache) => cache.put(request, copy))
            }
            return response
          }),
      ),
    )
  }
})

self.addEventListener('push', (event) => {
  let payload = { title: 'WealthIQ', body: 'You have a new alert.', tag: 'wealthiq', page: 'overview' }
  try {
    payload = { ...payload, ...event.data.json() }
  } catch {
    // keep the default text
  }
  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body,
      tag: payload.tag,
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      data: { page: payload.page },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const page = (event.notification.data && event.notification.data.page) || 'overview'
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clients) => {
      const client = clients.find((item) => new URL(item.url).origin === self.location.origin)
      if (client) {
        client.postMessage({ type: 'navigate', page })
        return client.focus()
      }
      return self.clients.openWindow(`/?page=${encodeURIComponent(page)}`)
    }),
  )
})
