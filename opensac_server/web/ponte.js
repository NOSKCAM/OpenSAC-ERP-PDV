/* Ligação entre aparelhos no modo sozinho: um guarda os dados ("principal") e os outros usam a loja dele, como servidor e terminal no computador.
   Os aparelhos conversam direto um com o outro (WebRTC, sempre cifrado). Só para se acharem trocam dois recados por um correio público,
   embaralhados com a chave que está no QR Code: o correio não consegue ler nem se passar por ninguém. */
"use strict";
const CORREIO = localStorage.getItem("correio") || "https://ntfy.sh", PEDACO = 60000;
let ponte = modo === "ponte";
const semServidor = () => (sozinho || ponte) && !demo;
const b64 = (b) => { let s = ""; for (const x of new Uint8Array(b)) s += String.fromCharCode(x); return btoa(s).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, ""); };
const de64 = (t) => Uint8Array.from(atob(t.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
const passar = async (b, por) => new Uint8Array(await new Response(new Blob([b]).stream().pipeThrough(por)).arrayBuffer());
const sorteio = (n) => b64(crypto.getRandomValues(new Uint8Array(n)));
const nomeAparelho = () => (/iPhone/.test(navigator.userAgent) ? "iPhone" : /iPad/.test(navigator.userAgent) ? "iPad" : /Android/.test(navigator.userAgent) ? "Celular Android" : "Computador");

// Recados cifrados numa sala de nome sorteado
class Correio {
  constructor({ sala, chave }, aoReceber) { this.url = `${CORREIO}/${sala}`; this.chave = crypto.subtle.importKey("raw", de64(chave), "AES-GCM", false, ["encrypt", "decrypt"]); this.aoReceber = aoReceber; this.vistos = new Set(); }
  abrir() {
    return new Promise((ok, falha) => {
      this.fonte = new EventSource(this.url + "/sse");
      this.fonte.onopen = ok; this.fonte.onerror = () => falha(new Error("Sem internet para procurar o outro aparelho."));  // depois de aberto, o navegador religa sozinho
      this.fonte.onmessage = async (e) => {
        try {
          const b = de64(JSON.parse(e.data).message), iv = b64(b.subarray(0, 12));
          if (this.vistos.has(iv)) return; this.vistos.add(iv);
          const claro = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b.subarray(0, 12) }, await this.chave, b.subarray(12));
          this.aoReceber(JSON.parse(new TextDecoder().decode(await passar(claro, new DecompressionStream("deflate-raw")))));
        } catch (x) { /* recado de quem não tem a chave: ignora */ }
      };
    });
  }
  async mandar(recado) {
    const iv = crypto.getRandomValues(new Uint8Array(12)); this.vistos.add(b64(iv));
    const c = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await this.chave, await passar(new TextEncoder().encode(JSON.stringify(recado)), new CompressionStream("deflate-raw"))));
    const tudo = new Uint8Array(12 + c.length); tudo.set(iv); tudo.set(c, 12);
    const r = await fetch(this.url, { method: "POST", body: b64(tudo) });
    if (!r.ok) throw new Error("O serviço que apresenta os aparelhos não respondeu. Tente de novo daqui a pouco.");
  }
  fechar() { if (this.fonte) this.fonte.close(); }
}
const novaConexao = () => new RTCPeerConnection({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });
const caminhosProntos = (pc) => new Promise((ok) => {  // manda tudo num recado só
  if (pc.iceGatheringState === "complete") return ok();
  pc.addEventListener("icegatheringstatechange", () => { if (pc.iceGatheringState === "complete") ok(); }); setTimeout(ok, 2500);
});
// Mensagem = cabeçalho (JSON) + bytes, cortada em pedaços: [número do pedido (4)][é o último? (1)][dados]
function montarCanal(canal, aoChegar) {
  canal.binaryType = "arraybuffer"; canal.bufferedAmountLowThreshold = 1 << 20;
  const chegando = new Map();
  canal.onmessage = async ({ data }) => {
    const v = new DataView(data), n = v.getUint32(0), partes = chegando.get(n) || [];
    partes.push(data.slice(5)); chegando.set(n, partes);
    if (!v.getUint8(4)) return;
    chegando.delete(n);
    const tudo = new Uint8Array(await new Blob(partes).arrayBuffer()), corte = tudo.indexOf(10);
    aoChegar(n, JSON.parse(new TextDecoder().decode(tudo.subarray(0, corte))), tudo.subarray(corte + 1));
  };
  return async (n, cabeca, bytes = new Uint8Array(0)) => {
    const c = new TextEncoder().encode(JSON.stringify(cabeca) + "\n"), tudo = new Uint8Array(c.length + bytes.length); tudo.set(c); tudo.set(bytes, c.length);
    for (let p = 0; p < tudo.length; p += PEDACO) {
      if (canal.bufferedAmount > 4 << 20) await new Promise((ok) => { canal.addEventListener("bufferedamountlow", ok, { once: true }); canal.addEventListener("close", ok, { once: true }); });
      if (canal.readyState !== "open") return;
      const parte = tudo.subarray(p, p + PEDACO), m = new Uint8Array(5 + parte.length), v = new DataView(m.buffer);
      v.setUint32(0, n); v.setUint8(4, p + PEDACO >= tudo.length ? 1 : 0); m.set(parte, 5); canal.send(m);
    }
  };
}

/* ---------- aparelho principal: atende os outros ---------- */
const Principal = {
  correio: null, ligados: new Map(), acordado: null,
  dados: () => JSON.parse(localStorage.getItem("ponteDados") || "null"),
  ligado: () => localStorage.getItem("ponteLigada") === "1",
  async ligar() {
    if (Principal.correio || !Principal.ligado() || !sozinho) return;
    if (!Principal.dados()) localStorage.setItem("ponteDados", JSON.stringify({ sala: "opensac-" + sorteio(18), chave: sorteio(32) }));
    const c = Principal.correio = new Correio(Principal.dados(), (r) => { if (r.tipo === "oferta") Principal.atender(c, r).catch(() => {}); });
    Principal.naoDormir();
    try { await c.abrir(); } catch (e) { c.fechar(); Principal.correio = null; if (Principal.ligado()) setTimeout(Principal.ligar, 15000); throw e; }
  },
  async atender(correio, { de, nome, oferta }) {
    const pc = novaConexao(), velho = Principal.ligados.get(de); if (velho) velho.pc.close();
    const sair = () => { pc.close(); if ((Principal.ligados.get(de) || {}).pc === pc) { Principal.ligados.delete(de); Principal.mostrar(); } };
    pc.onconnectionstatechange = () => { if (["failed", "closed"].includes(pc.connectionState)) sair(); };
    pc.ondatachannel = ({ channel }) => {
      Principal.ligados.set(de, { pc, nome: String(nome).slice(0, 30), desde: new Date() }); Principal.mostrar();
      channel.onclose = sair;
      const responder = montarCanal(channel, async (n, p, bytes) => {
        if (!sozinho || !Principal.ligado()) { sair(); return; }
        try {
          await Motor.ligar();
          const r = await Motor.mandar("pedir", { metodo: p.metodo, caminho: String(p.caminho), corpo: new TextDecoder().decode(bytes), token: p.token });
          if (p.metodo !== "GET") localStorage.setItem("copiaMudou", "1");
          await responder(n, { codigo: r.codigo, tipo: r.tipo }, r.bytes);
        } catch (e) { await responder(n, { codigo: 500, tipo: "application/json" }, new TextEncoder().encode(JSON.stringify({ erro: "Erro no aparelho principal: " + e.message }))); }
      });
    };
    await pc.setRemoteDescription(oferta); await pc.setLocalDescription(await pc.createAnswer()); await caminhosProntos(pc);
    await correio.mandar({ tipo: "resposta", para: de, resposta: pc.localDescription });
    setTimeout(() => { if (pc.connectionState !== "connected") sair(); }, 30000);
  },
  desligar() { if (Principal.correio) Principal.correio.fechar(); Principal.correio = null; for (const { pc } of [...Principal.ligados.values()]) pc.close(); Principal.ligados.clear(); if (Principal.acordado) Principal.acordado.release().catch(() => {}); Principal.acordado = null; },
  async naoDormir() { try { if (Principal.correio && navigator.wakeLock && document.visibilityState === "visible") Principal.acordado = await navigator.wakeLock.request("screen"); } catch (e) { /* o aparelho não deixou */ } },
  mostrar() {
    const d = $("apLigados"); if (!d) return;
    d.innerHTML = Principal.ligados.size ? `<div class="lista">${[...Principal.ligados.values()].map((a) => `<div class="item"><div class="meio"><div class="titulo">${esc(a.nome)}</div><div class="sub">ligado desde ${a.desde.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}</div></div></div>`).join("")}</div>` : '<p class="vazio">Nenhum aparelho ligado agora.</p>';
  },
};
document.addEventListener("visibilitychange", () => Principal.naoDormir());

/* ---------- os outros aparelhos: pedem ao principal ---------- */
const Terminal = {
  pronto: null, esperando: new Map(), n: 0, mandar: null,
  dados: () => JSON.parse(localStorage.getItem("ponteTerminal") || "null"),
  ligar() {
    if (!Terminal.pronto) Terminal.pronto = Terminal.tentar().catch((e) => { Terminal.pronto = null; throw e; });
    return Terminal.pronto;
  },
  async tentar() {
    const dados = Terminal.dados(), eu = sorteio(9); let pc, chegou;
    if (!dados) throw new Error("Leia o QR Code do aparelho principal.");
    const correio = new Correio(dados, (r) => { if (r.tipo === "resposta" && r.para === eu && chegou) chegou(r.resposta); });
    try {
      await correio.abrir();
      for (let vez = 0; vez < 2; vez++) {
        pc = novaConexao();
        const canal = pc.createDataChannel("loja"), aberto = new Promise((ok) => { canal.onopen = ok; });
        const resposta = new Promise((ok) => { chegou = ok; }), limite = (ms) => new Promise((ok) => setTimeout(() => ok(null), ms));
        await pc.setLocalDescription(await pc.createOffer()); await caminhosProntos(pc);
        await correio.mandar({ tipo: "oferta", de: eu, nome: nomeAparelho(), oferta: pc.localDescription });
        const r = await Promise.race([resposta, limite(9000)]);
        if (!r) { pc.close(); if (vez) throw new Error("O aparelho principal não respondeu. Veja se o OpenSAC está aberto nele, com “Outros aparelhos” ligado."); continue; }
        await pc.setRemoteDescription(r);
        if ((await Promise.race([aberto.then(() => true), limite(12000)])) !== true) { pc.close(); if (vez) throw new Error("Os aparelhos se acharam, mas não conseguiram conversar. Ponha os dois no mesmo Wi-Fi."); continue; }
        Terminal.mandar = montarCanal(canal, (n, c, bytes) => { const p = Terminal.esperando.get(n); if (p) { Terminal.esperando.delete(n); p.ok(new Response(bytes, { status: c.codigo, headers: { "Content-Type": c.tipo } })); } });
        const caiu = () => {
          pc.close(); Terminal.pronto = null;
          for (const p of Terminal.esperando.values()) p.falha(new Error(p.gravava ? "A ligação com o aparelho principal caiu. Antes de repetir, veja se foi gravado." : "A ligação com o aparelho principal caiu. Tente de novo."));
          Terminal.esperando.clear();
        };
        canal.onclose = caiu; let demora = null;
        pc.onconnectionstatechange = () => { clearTimeout(demora); if (pc.connectionState === "failed") caiu(); else if (pc.connectionState === "disconnected") demora = setTimeout(caiu, 8000); };
        Terminal.pc = pc;
        return;
      }
    } finally { correio.fechar(); }
  },
  async pedir(caminho, opcoes) {
    await Terminal.ligar();
    const metodo = opcoes.method || "GET", n = ++Terminal.n;
    return new Promise((ok, falha) => {
      Terminal.esperando.set(n, { ok, falha, gravava: metodo !== "GET" });
      Terminal.mandar(n, { metodo, caminho, token: ((opcoes.headers || {}).Authorization || "").replace("Bearer ", "") }, new TextEncoder().encode(opcoes.body || ""));
    });
  },
  desligar() { if (Terminal.pc) Terminal.pc.close(); Terminal.pc = Terminal.pronto = null; Terminal.esperando.clear(); },
};
function usarCodigo(texto) {  // o que está no QR Code: endereço do app com #ponte=sala.chave
  const m = /#?ponte=(opensac-[\w-]{20,40})\.([\w-]{43})$/.exec(String(texto).trim());
  if (!m) return false;
  localStorage.setItem("ponteTerminal", JSON.stringify({ sala: m[1], chave: m[2] }));
  token = null; localStorage.removeItem("token"); sessionStorage.removeItem("token");
  Motor.desligar(); Principal.desligar(); Terminal.desligar(); escolherModo("ponte");
  return true;
}
async function prepararPonte() {
  const aviso = $("abrindoSozinho"), form = $("formLogin");
  aviso.hidden = false; form.hidden = true; $("blocoServidor").hidden = true; aviso.textContent = "Procurando o aparelho principal…";
  try {
    const p = await (await pedirLoja("/api/publico")).json();
    if (p.empresa) $("nomeLoja").textContent = p.empresa;
    form.hidden = false; aviso.hidden = true;
  } catch (e) {
    aviso.innerHTML = `${esc(e.message)}<br><button class="botao" id="btnPonteDeNovo" style="margin-top:12px">Tentar de novo</button>`;
    $("btnPonteDeNovo").onclick = () => prepararLogin();
  }
}
async function telaAparelhos() {
  carregando();
  const vez = visita, ligada = Principal.ligado(); let qr = null, erro = "";
  if (ligada) try { await Principal.ligar(); } catch (e) { erro = e.message; }
  try {
    const { sala, chave } = Principal.dados() || {};
    if (ligada) qr = await Motor.mandar("qr", { texto: `${location.origin}${location.pathname}#ponte=${sala}.${chave}` });
    if (vez !== visita) return;
    $("conteudo").innerHTML = `<p class="sub">Outros celulares e computadores vendem e consultam nesta mesma loja. Os dados continuam só aqui, no aparelho principal.</p>
      ${erro ? `<p class="erro">${esc(erro)}</p>` : ""}
      ${ligada ? `<h2>Ligar um aparelho</h2><p class="sub">No outro aparelho, aponte a câmera para este código. Ou abra o OpenSAC lá e toque em “Conectar ao servidor” e “Ler o QR Code”.</p>
        ${svgQr(qr).replace("QR Code do Pix", "QR Code para ligar outro aparelho").replace(/width="220" height="220"/, 'width="270" height="270"')}
        <button class="botao sec" id="apLink">Mandar por mensagem</button>
        <h2>Ligados agora</h2><div id="apLigados" aria-live="polite"></div>
        <p class="sub">Deixe o OpenSAC aberto neste aparelho: se ele fechar ou a tela apagar, os outros param.</p>
        <button class="botao sec" id="apTrocar">Trocar o código (desliga todos)</button>
        <button class="botao sec" id="apParar" style="margin-top:8px">Não deixar mais outros aparelhos</button>`
        : '<button class="botao" id="apLigar">Deixar outros aparelhos usarem esta loja</button>'}`;
    Principal.mostrar();
    const clique = (id, f) => { if ($(id)) $(id).onclick = f; };
    clique("apLigar", () => { localStorage.setItem("ponteLigada", "1"); telaAparelhos(); });
    clique("apParar", () => { localStorage.setItem("ponteLigada", "0"); Principal.desligar(); telaAparelhos(); });
    clique("apTrocar", () => { if (!confirm("Trocar o código? Todos os aparelhos precisam ler o novo.")) return; Principal.desligar(); localStorage.removeItem("ponteDados"); telaAparelhos(); });
    clique("apLink", async () => {
      const url = `${location.origin}${location.pathname}#ponte=${sala}.${chave}`;
      try { if (navigator.share) await navigator.share({ title: "OpenSAC", url }); else { await navigator.clipboard.writeText(url); avisar("Endereço copiado. Mande só para quem trabalha na loja."); } } catch (e) { /* desistiu */ }
    });
  } catch (e) { falhou(e); }
}
