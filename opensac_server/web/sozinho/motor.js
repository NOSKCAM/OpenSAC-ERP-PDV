/* Modo sozinho: roda o programa da loja (o mesmo Python do servidor) dentro do navegador, numa tarefa separada da tela.
   O banco fica num arquivo particular do navegador (OPFS), gravado direto no disco a cada venda: fechar no meio não perde o que foi concluído. */
import { abrirPython, ligarDireto } from "./comum.js";

const PASTA = "/dados", BANCO = "loja.db", NOVO = "novo.db", TEMP = "temp.db", FOTO = "foto.db", GUARDAR = 9;
const DIRETOS = [BANCO, BANCO + "-journal", NOVO, NOVO + "-journal", TEMP, FOTO];
// Dois lugares para o banco, "a" e "b": o que não está em uso guarda os dados de antes da última troca. O arquivo "ativo" diz qual vale.
let py, programa, pasta, ativo, marcador;
const alcas = {}, guardados = new Map();  // arquivos do banco abertos; os outros arquivos: caminho -> "tamanho|data"
const avisar = (etapa) => postMessage({ etapa });
const esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));

async function abrirAlca(nome) {
  const arq = await pasta.getFileHandle(nome, { create: true });
  for (let n = 0; ; n++) {  // ao recarregar a página, a anterior leva um instante para soltar o arquivo
    try { return await arq.createSyncAccessHandle(); }
    catch (e) { if (n >= 12) throw Object.assign(new Error("O OpenSAC já está aberto em outra aba ou janela deste aparelho. Feche a outra e tente de novo."), { ocupado: true }); await esperar(250); }
  }
}
// Configurações e outros arquivos pequenos: ficam na memória e são copiados para o disco quando mudam
function* andar(caminho) {
  for (const n of py.FS.readdir(caminho)) {
    if (n === "." || n === ".." || (caminho === PASTA && DIRETOS.includes(n))) continue;
    const c = `${caminho}/${n}`, s = py.FS.stat(c);
    if (py.FS.isDir(s.mode)) yield* andar(c); else yield [c, `${s.size}|${+s.mtime}`];
  }
}
async function pastaDe(caminho, criar) {
  let d = await pasta.getDirectoryHandle("arquivos", { create: true });
  const partes = caminho.slice(PASTA.length + 1).split("/"), nome = partes.pop();
  for (const p of partes) d = await d.getDirectoryHandle(p, { create: criar });
  return [d, nome];
}
async function guardarArquivos() {
  const agora = new Map(andar(PASTA));
  for (const [c, marca] of agora) if (guardados.get(c) !== marca) {
    const [d, nome] = await pastaDe(c, true), h = await (await d.getFileHandle(nome, { create: true })).createSyncAccessHandle();
    try { h.truncate(0); h.write(py.FS.readFile(c), { at: 0 }); h.flush(); } finally { h.close(); }
    guardados.set(c, marca);
  }
  for (const c of [...guardados.keys()]) if (!agora.has(c)) { const [d, nome] = await pastaDe(c, true); await d.removeEntry(nome).catch(() => {}); guardados.delete(c); }
}
async function trazerArquivos(d, caminho) {
  for await (const [nome, h] of d.entries()) {
    const c = `${caminho}/${nome}`;
    if (h.kind === "directory") { py.FS.mkdirTree(c); await trazerArquivos(h, c); }
    else py.FS.writeFile(c, new Uint8Array(await (await h.getFile()).arrayBuffer()));
  }
}

const hexBytes = (x) => Uint8Array.from(x.match(/../g) || [], (b) => parseInt(b, 16));
async function chamar(fazer) {  // a conta da senha é feita pelo navegador (rápida, mas só de modo assíncrono): calcula e repete o pedido
  const sozinho = py.pyimport("opensac_server.sozinho");
  for (let n = 0; n < 8; n++) {
    sozinho.comecar(n > 0);
    try { return fazer(); } catch (e) {
      const m = /FaltaChave: (\[.*\])/.exec(e.message || "");
      if (!m) throw e;
      const [nome, senha, sal, voltas, tam] = JSON.parse(m[1]);
      const chave = await crypto.subtle.importKey("raw", hexBytes(senha), "PBKDF2", false, ["deriveBits"]);
      const r = new Uint8Array(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: { sha512: "SHA-512", sha256: "SHA-256" }[nome], salt: hexBytes(sal), iterations: voltas }, chave, tam * 8));
      sozinho.guardar_chave(m[1], [...r].map((b) => b.toString(16).padStart(2, "0")).join(""));
    }
  }
  throw new Error("Não consegui conferir a senha neste navegador.");
}

async function ligar() {
  if (!navigator.storage || !navigator.storage.getDirectory || !self.FileSystemFileHandle || !FileSystemFileHandle.prototype.createSyncAccessHandle)
    throw new Error("Este navegador é antigo e não guarda dados de forma segura. Atualize o navegador ou use o Chrome.");
  pasta = await (await navigator.storage.getDirectory()).getDirectoryHandle("opensac", { create: true });
  marcador = await abrirAlca("ativo");
  const lida = new Uint8Array(1); marcador.read(lida, { at: 0 });
  ativo = lida[0] === 98 ? "b" : "a";
  const outro = ativo === "a" ? "b" : "a";
  for (const p of ["", "-journal"]) { alcas[BANCO + p] = await abrirAlca(`${ativo}.db${p}`); alcas[NOVO + p] = await abrirAlca(`${outro}.db${p}`); }
  for (const n of [TEMP, FOTO]) { alcas[n] = await abrirAlca(n); alcas[n].truncate(0); }
  avisar("Carregando o programa…");
  py = await abrirPython();
  py.FS.mkdirTree(PASTA);
  await trazerArquivos(await pasta.getDirectoryHandle("arquivos", { create: true }), PASTA);
  for (const [c, m] of andar(PASTA)) guardados.set(c, m);
  for (const n of DIRETOS) ligarDireto(py.FS, `${PASTA}/${n}`, () => alcas[n]);
  avisar("Abrindo os dados…");
  const sozinho = py.pyimport("opensac_server.sozinho");
  programa = await chamar(() => sozinho.ligar(`${PASTA}/${BANCO}`));
  await guardarArquivos();
  return { novo: programa.novo };
}
async function pedir({ metodo, caminho, corpo, token }) {
  const dados = corpo ? new TextEncoder().encode(corpo) : new Uint8Array(0);
  const [codigo, tipo, bytes] = await chamar(() => {
    const pb = py.toPy(dados), r = programa.pedir(metodo, caminho, pb, token || "");
    try { const b = r.get(2), v = b.toJs(); b.destroy(); return [r.get(0), r.get(1), v]; } finally { r.destroy(); pb.destroy(); }
  });
  if (metodo !== "GET") await guardarArquivos();
  return { codigo, tipo, bytes };
}
function trocar() {  // uma gravação de 1 byte: ou vale tudo o que chegou, ou continua tudo como estava
  for (const n of DIRETOS) alcas[n].flush();
  marcador.write(new Uint8Array([ativo === "a" ? 98 : 97]), { at: 0 }); marcador.flush();
}
async function trazer({ origem, arquivo }, id) {
  const FS = py.FS, WORKERFS = FS.filesystems.WORKERFS, sozinho = py.pyimport("opensac_server.sozinho");
  FS.mkdirTree("/entrada"); FS.mount(WORKERFS, { files: [arquivo] }, "/entrada");  // lê direto do aparelho, sem carregar tudo na memória
  const progresso = (t) => postMessage({ id, etapa: t });
  let r;
  try { r = JSON.parse(await chamar(() => sozinho.trazer(origem, `/entrada/${arquivo.name}`, `${PASTA}/${NOVO}`, `${PASTA}/${TEMP}`, progresso))); }
  finally { FS.unmount("/entrada"); }
  const junto = "/loja_modelo_tecnobyte.bkp";  // o arquivo único do computador traz o do Tecnobyte dentro
  await guardarModelo(origem === "tecnobyte" ? arquivo : FS.analyzePath(junto).exists ? new Blob([FS.readFile(junto)]) : null);  // sem nenhum: fica o que já estava, e a volta confere se é o certo
  for (const [c] of andar(PASTA)) FS.unlink(c);  // sessões e arquivos do banco anterior não valem para o novo
  await guardarArquivos();
  trocar();
  return r;
}
// o backup do Tecnobyte fica guardado: a volta para ele parte sempre do mesmo arquivo
async function guardarModelo(arquivo) {
  if (!arquivo) return;
  const h = await (await pasta.getFileHandle("modelo_tecnobyte.bkp", { create: true })).createSyncAccessHandle();
  try { h.truncate(0); for (let p = 0; p < arquivo.size; p += 1 << 22) h.write(new Uint8Array(await arquivo.slice(p, p + (1 << 22)).arrayBuffer()), { at: p }); h.flush(); } finally { h.close(); }
}

/* ---------- cópias de segurança: o mesmo .zip do OpenSAC do computador ---------- */
let copiando = null;
const TABELA_CRC = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n; });
function crc32(b, c) { for (let i = 0; i < b.length; i++) c = TABELA_CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return c; }
function cabecalhos(nome, crc, fechado, aberto, onde) {  // os dois do formato zip: antes do arquivo e no índice do fim
  const n = new TextEncoder().encode(nome), d = new Date(), hora = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1), dia = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  const montar = (campos) => { const v = new DataView(new ArrayBuffer(campos.reduce((s, [t]) => s + t, 0))); let p = 0; for (const [t, x] of campos) { if (t === 4) v.setUint32(p, x, true); else v.setUint16(p, x, true); p += t; } const r = new Uint8Array(p + n.length); r.set(new Uint8Array(v.buffer)); r.set(n, p); return r; };
  const comum = [[2, 20], [2, 0], [2, 8], [2, hora], [2, dia], [4, crc], [4, fechado], [4, aberto], [2, n.length], [2, 0]];
  return [montar([[4, 0x04034b50], ...comum]), montar([[4, 0x02014b50], [2, 20], ...comum, [2, 0], [2, 0], [2, 0], [4, 0], [4, onde]])];
}
async function copiasGuardadas() {
  const d = await pasta.getDirectoryHandle("copias", { create: true }), l = [];
  for await (const [nome, h] of d.entries()) if (/^opensac-\d{8}-\d{6}\.zip$/.test(nome)) l.push({ nome, tamanho: (await h.getFile()).size }); else if (!copiando) await d.removeEntry(nome).catch(() => {});
  return [d, l.sort((a, b) => (a.nome < b.nome ? 1 : -1))];
}
// 1ª parte, na fila dos pedidos: uma foto do banco parado. 2ª parte, fora da fila: compacta e confere enquanto a loja continua vendendo
async function fotografar() {
  if (copiando) throw new Error("Já estou fazendo uma cópia.");
  copiando = true;
  try { const soma = py.pyimport("opensac_server.sozinho").fotografar(`${PASTA}/${BANCO}`, `${PASTA}/${FOTO}`); alcas[FOTO].flush(); return soma; }
  catch (e) { copiando = null; alcas[FOTO].truncate(0); throw e; }
}
async function compactar(soma) {
  const d = new Date(), z = (n) => String(n).padStart(2, "0"), dia = `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())}`, hora = [d.getHours(), d.getMinutes(), d.getSeconds()].map(z);
  const nome = `opensac-${dia.replaceAll("-", "")}-${hora.join("")}.zip`, [dir, antigas] = await copiasGuardadas();
  const manifesto = new TextEncoder().encode(JSON.stringify({ criado_em: `${dia}T${hora.join(":")}`, sha256: soma, banco: "opensac.db" }, null, 2));
  const arq = await dir.getFileHandle("fazendo.tmp", { create: true }), h = await arq.createSyncAccessHandle();
  let pos = 0; const indice = [];
  const gravar = (b, em) => { if (h.write(b, { at: em }) !== b.length) throw new Error("Sem espaço neste aparelho para a cópia."); };
  const por = async (nome, tam, ler) => {
    const onde = pos; pos += cabecalhos(nome, 0, 0, 0, 0)[0].length;
    const inicio = pos, c = new CompressionStream("deflate-raw"), w = c.writable.getWriter(), l = c.readable.getReader(); let crc = -1;
    const saida = (async () => { for (let r; !(r = await l.read()).done;) { gravar(r.value, pos); pos += r.value.length; } })();
    for (let p = 0; p < tam; p += 1 << 20) { const b = ler(p, Math.min(1 << 20, tam - p)); crc = crc32(b, crc); await w.write(b); }
    await w.close(); await saida;
    const [a, b] = cabecalhos(nome, ~crc >>> 0, pos - inicio, tam, onde); gravar(a, onde); indice.push(b);
    let volta = -1;  // confere: abre o que gravou e compara
    const lido = (await arq.getFile()).slice(inicio, pos).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
    for (let r; !(r = await lido.read()).done;) volta = crc32(r.value, volta);
    if (volta !== crc) throw new Error("A cópia não passou na conferência. Tente de novo.");
  };
  try {
    h.truncate(0);
    await por("opensac.db", alcas[FOTO].getSize(), (p, n) => { const b = new Uint8Array(n); alcas[FOTO].read(b, { at: p }); return b; });
    await por("manifesto.json", manifesto.length, (p, n) => manifesto.slice(p, p + n));
    const onde = pos; for (const b of indice) { gravar(b, pos); pos += b.length; }
    const fim = new DataView(new ArrayBuffer(22)); fim.setUint32(0, 0x06054b50, true); fim.setUint16(8, 2, true); fim.setUint16(10, 2, true); fim.setUint32(12, pos - onde, true); fim.setUint32(16, onde, true);
    gravar(new Uint8Array(fim.buffer), pos); h.flush();
  } finally { h.close(); }
  await arq.move(nome);
  for (const a of antigas.slice(GUARDAR - 1)) await dir.removeEntry(a.nome).catch(() => {});
  return { nome, tamanho: (await arq.getFile()).size };
}
const copias = async () => (await copiasGuardadas())[1];
const qr = ({ texto }) => JSON.parse(py.pyimport("opensac_server.sozinho").qr(texto));
const TAREFAS = { qr, ligar, pedir, trazer, copias, copiar: fotografar };
let fila = Promise.resolve();  // um pedido de cada vez, na ordem
onmessage = (ev) => {
  const { id, tarefa, dados } = ev.data;
  fila = fila.then(async () => {
    try {
      const r = await TAREFAS[tarefa](dados || {}, id);
      if (tarefa === "copiar") { compactar(r).finally(() => { copiando = null; alcas[FOTO].truncate(0); }).then((c) => postMessage({ id, r: c }), (e) => { console.error(e); postMessage({ id, erro: e.name === "QuotaExceededError" ? "Sem espaço neste aparelho para a cópia." : String(e.message || e) }); }); return; }
      postMessage({ id, r }, r && r.bytes ? [r.bytes.buffer] : []); }
    catch (e) { console.error(e); postMessage({ id, erro: String(e.message || e).trim().split("\n").pop().replace(/^[\w.]*(ErroNegocio|Error): /, "") }); }
  });
};
