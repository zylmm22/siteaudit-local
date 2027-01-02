/* SiteAudit Local 手机端 Service Worker
 * 缓存全部移动端静态资源，实现断网仍可打开 /mobile/ 并读取 IndexedDB 中的任务与照片。
 * 不缓存 /api/ 与 /media/：任务同步始终走网络，离线数据由 IndexedDB 负责。
 */
// 资源内容有变更时递增版本号，旧缓存在 activate 阶段自动清理
const CACHE_NAME = 'siteaudit-mobile-v0.4.10';
const APP_SHELL = '/mobile/';
const PRECACHE = [
  '/mobile/',
  '/mobile/manifest.json',
  '/static/vendor/vue.global.prod.js',
  '/static/libs/jszip.min.js',
  '/static/libs/qrcode.min.js',
  '/static/libs/jsQR.js',
  '/static/js/audit-core.js',
  '/static/mobile/mobile.css',
  '/static/mobile/db.js',
  '/static/mobile/mobile-utils.js',
  '/static/mobile/mobile-state.js',
  '/static/mobile/mobile-check.js',
  '/static/mobile/mobile-sign-finish.js',
  '/static/mobile/mobile-template.js',
  '/static/mobile/mobile.js',
  '/static/mobile/icons/icon-192.png',
  '/static/mobile/icons/icon-512.png',
  '/static/mobile/icons/icon-maskable-512.png',
  '/static/mobile/icons/apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.indexOf('siteaudit-mobile-') === 0 && key !== CACHE_NAME)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/media/')) return;

  // 页面导航：在线优先并刷新应用壳缓存，离线回退到缓存的 /mobile/
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(APP_SHELL, copy));
          }
          return response;
        })
        .catch(() => caches.match(APP_SHELL).then((cached) => cached || caches.match('/mobile/')))
    );
    return;
  }

  // 静态资源：缓存优先
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request)
        .then((response) => {
          if (response && response.ok && url.pathname.startsWith('/static/')) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => new Response('', { status: 503, statusText: 'Offline' }));
    })
  );
});
