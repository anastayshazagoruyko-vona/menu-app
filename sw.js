// Offline support: serve the cached app at once, refresh the cache from the network in the background.
const CACHE = 'menu-v4';
const FILES = ['./', 'index.html', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'apple-touch-icon.png',
  'img/d-baked_fish.jpg','img/d-baked_potato.jpg','img/d-buck_chicken.jpg','img/d-buck_egg.jpg','img/d-buck_veg.jpg','img/d-bulgur_salad.jpg','img/d-casserole.jpg','img/d-chicken_broccoli.jpg','img/d-chicken_potato.jpg','img/d-chicken_soup.jpg','img/d-cottage_fruit.jpg','img/d-cutlets.jpg','img/d-deruny.jpg','img/d-egg_toast.jpg','img/d-egg_veg.jpg','img/d-fish_cakes.jpg','img/d-fish_soup.jpg','img/d-fish_tomato.jpg','img/d-frittata.jpg','img/d-omelette.jpg','img/d-pate_sandwich.jpg','img/d-pilaf.jpg','img/d-shakshuka.jpg','img/d-smoothie.jpg','img/d-stew.jpg','img/d-stuffed_zuc.jpg','img/d-syrniki.jpg','img/d-tuna_salad.jpg','img/d-tuna_sandwich.jpg','img/d-vareniki.jpg','img/d-yogurt_bowl.jpg','img/d-zuc_fritters.jpg','img/i-banana.jpg','img/i-bread.jpg','img/i-broccoli.jpg','img/i-buck.jpg','img/i-bulgur.jpg','img/i-carrot.jpg','img/i-chicken.jpg','img/i-cottage.jpg','img/i-cucumber.jpg','img/i-egg.jpg','img/i-flour.jpg','img/i-garlic.jpg','img/i-greens.jpg','img/i-hake.jpg','img/i-honey.jpg','img/i-kiwi.jpg','img/i-mandarin.jpg','img/i-onion.jpg','img/i-orange.jpg','img/i-pate.jpg','img/i-pepper.jpg','img/i-pollock.jpg','img/i-potato.jpg','img/i-spinach.jpg','img/i-tomato.jpg','img/i-tuna.jpg','img/i-walnut.jpg','img/i-yogurt.jpg','img/i-zucchini.jpg'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  // Prices must be fresh: go to the network first, fall back to the last saved copy offline.
  if (url.origin !== location.origin) return;
  if (url.pathname.includes('/prices/')) {
    const key = url.origin + url.pathname;
    e.respondWith(
      fetch(e.request)
        .then(res => { if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(key, copy)); } return res; })
        .catch(() => caches.match(key))
    );
    return;
  }
  e.respondWith(
    caches.open(CACHE).then(async cache => {
      const hit = await cache.match(e.request);
      const net = fetch(e.request)
        .then(res => {
          if (res.ok || res.type === 'opaque') cache.put(e.request, res.clone());
          return res;
        })
        .catch(() => hit);
      return hit || net;
    })
  );
});
