// Guarda só a "casca" (HTML/ícone) para abrir rápido. Dados da API nunca são guardados:
// sem o servidor, o app não mostra nada do banco.
const CASCA = "opensac-casca-v35", SOZINHO = "opensac-casca-sozinho-1";  // SOZINHO: o programa do modo sem servidor (sozinho.js)
self.addEventListener("install", (e) => e.waitUntil(
  caches.open(CASCA).then((c) => c.addAll(["./", "icone.jpg", "manifest.webmanifest", "demo.js", "gestao.js", "mais.js", "ferramentas.js", "icones.js", "sozinho.js", "copias.js", "ponte.js", "ramo.js", "passos.js", "ajuda_app.js", "telagrande.js", "telagrande.css", "logo.png"])).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CASCA && k !== SOZINHO).map((k) => caches.delete(k))))
    .then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/") || e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));  // rede primeiro: atualização aparece na hora
});

// Notificações do servidor da loja (Web Push): chegam mesmo com o app fechado.
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { texto: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.titulo || "OpenSAC", {
    body: d.texto || "", icon: "icone.jpg", badge: "icone.jpg", tag: d.tag || undefined, renotify: !!d.tag,
    data: { tela: d.tela || "inicio" } }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const tela = (e.notification.data && e.notification.data.tela) || "inicio";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((lista) => {
    for (const c of lista) { c.postMessage({ irPara: tela }); return c.focus(); }
    return self.clients.openWindow("./#" + tela);
  }));
});
