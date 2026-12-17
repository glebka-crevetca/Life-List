const CACHE='diary-shell-v081-1';const ASSETS=['/static/v81.js','/static/v81.css','/static/v8.js','/static/v8.css','/static/v6.js','/static/v6.css','/static/offline.html','/static/style.css','/static/v3.css','/static/v3.js','/static/v4.js','/static/v4.css','/static/emoji.js','/static/pet4.js','/static/pet5.js','/static/pet5.css','/static/boot.js','/static/app.js','/static/icon-192.png','/static/icon-512.png','/static/icon.svg','/static/cat.svg','/static/manifest.webmanifest'];self.addEventListener('install',e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(ASSETS)));self.skipWaiting()});self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('diary-shell-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(u.origin!==location.origin||e.request.method!=='GET'||u.pathname.startsWith('/api/'))return;if(e.request.mode==='navigate'){e.respondWith(fetch(e.request).catch(()=>caches.match('/static/offline.html')));return}if(ASSETS.includes(u.pathname)||/^\/static\/items\/[a-z0-9_]+\.svg$/.test(u.pathname))e.respondWith(caches.open(CACHE).then(async c=>{let hit=await c.match(u.pathname);if(hit)return hit;let res=await fetch(e.request);if(res.ok)await c.put(u.pathname,res.clone());return res}));});

self.addEventListener('push',event=>{
  let payload={};try{payload=event.data?.json()||{}}catch{}
  const route=/^[a-z_]{1,30}$/.test(payload.route||'')?payload.route:'home';
  event.waitUntil(self.registration.showNotification(payload.title||'Life List',{
    body:payload.body||'Новое уведомление',icon:'/static/icon-192.png',badge:'/static/icon-192.png',
    tag:payload.tag||'lifelist-notice',data:{route}
  }));
});
self.addEventListener('notificationclick',event=>{
  event.notification.close();
  let route=event.notification.data?.route||'home';
  event.waitUntil((async()=>{
    const all=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    for(const client of all){if(new URL(client.url).origin===self.location.origin){await client.focus();client.postMessage({type:'lifelist-notification',route});return}}
    await self.clients.openWindow('/?notice='+encodeURIComponent(route));
  })());
});
