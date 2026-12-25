/* Cópias de segurança do modo sozinho: sozinhas durante o dia, enquanto o app está aberto. Ficam dentro do app e, no computador,
   também numa pasta escolhida uma vez. São o mesmo .zip do OpenSAC do computador: abrem lá e as de lá abrem aqui. */
"use strict";
const COPIA_FORA_DIAS = 3, NA_PASTA = 30;
const horasCopia = () => Number(localStorage.getItem("copiaHoras") || 4);
const quandoCopia = (nome) => { const [, a, m, d, h, n] = /(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)/.exec(nome); return `${d}/${m}/${a} às ${h}:${n}`; };
const tamanhoBr = (b) => (b < 1e6 ? Math.max(1, Math.round(b / 1e3)) + " KB" : (b / (b < 1e9 ? 1e6 : 1e9)).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + (b < 1e9 ? " MB" : " GB"));
const guardarEm = (modo, fazer) => new Promise((ok, falha) => {  // a pasta escolhida só pode ficar guardada no IndexedDB
  const p = indexedDB.open("opensac", 1);
  p.onupgradeneeded = () => p.result.createObjectStore("pasta"); p.onerror = () => falha(p.error);
  p.onsuccess = () => { const r = fazer(p.result.transaction("pasta", modo).objectStore("pasta")); r.onsuccess = () => { ok(r.result); p.result.close(); }; r.onerror = () => falha(r.error); };
});
const pastaEscolhida = () => (window.showDirectoryPicker ? guardarEm("readonly", (s) => s.get("copias")).catch(() => null) : Promise.resolve(null));
const pastaLiberada = async (p, pedir) => (await p.queryPermission({ mode: "readwrite" })) === "granted" || (pedir && (await p.requestPermission({ mode: "readwrite" })) === "granted");
async function arquivoDaCopia(nome) {
  let d = await navigator.storage.getDirectory();
  for (const n of ["opensac", "copias"]) d = await d.getDirectoryHandle(n);
  return (await d.getFileHandle(nome)).getFile();
}
async function levarParaPasta(nome, pedir = false) {
  const p = await pastaEscolhida();
  if (!p || !(await pastaLiberada(p, pedir))) return false;
  const w = await (await p.getFileHandle(nome, { create: true })).createWritable();
  await (await arquivoDaCopia(nome)).stream().pipeTo(w);
  localStorage.setItem("copiaFora", String(Date.now()));
  const velhas = [];
  for await (const n of p.keys()) if (/^opensac-\d{8}-\d{6}\.zip$/.test(n)) velhas.push(n);  // só as que o próprio app fez
  for (const n of velhas.sort().slice(0, -NA_PASTA)) await p.removeEntry(n).catch(() => {});
  return true;
}
let copiaAndando = null;
function copiarAgora() {
  copiaAndando = copiaAndando || (async () => {
    localStorage.removeItem("copiaMudou");  // o que mudar daqui em diante entra na próxima
    try {
      const c = await Motor.mandar("copiar");
      localStorage.setItem("copiaUltima", String(Date.now())); localStorage.removeItem("copiaErro");
      c.naPasta = await levarParaPasta(c.nome).catch(() => false);
      return c;
    } catch (e) { localStorage.setItem("copiaMudou", "1"); localStorage.setItem("copiaErro", e.message); throw e; }
  })().finally(() => { copiaAndando = null; });
  return copiaAndando;
}
async function copiaAutomatica() {
  if (!sozinho || demo || !token || !Motor.pronto || !localStorage.getItem("copiaMudou")) return;
  if (Date.now() - Number(localStorage.getItem("copiaUltima") || 0) < horasCopia() * 3600e3) return;
  await copiarAgora().catch(() => {});
}
setInterval(copiaAutomatica, 5 * 60e3);
// Aviso no Início: cópia que falhou, pasta que o navegador desligou ou muito tempo sem guardar uma fora do aparelho
async function avisoCopia() {
  copiaAutomatica();
  if (!pode("configuracoes:editar")) return;
  const erro = localStorage.getItem("copiaErro"), p = await pastaEscolhida(); let texto = "", fazer = () => irPara("copias");
  if (!localStorage.getItem("copiaFora")) localStorage.setItem("copiaFora", String(Date.now()));  // conta a partir do primeiro uso
  if (erro) texto = "A cópia de segurança falhou: " + erro;
  else if (p && !(await pastaLiberada(p))) { texto = `Toque para voltar a guardar as cópias na pasta ${p.name}`; fazer = async () => { if (await pastaLiberada(p, true)) { $("avisoCopia").remove(); const c = await copiarAgora(); avisar(c.naPasta ? "Cópia guardada na pasta." : "Cópia guardada no app."); } }; }
  else if (Date.now() - Number(localStorage.getItem("copiaFora")) > COPIA_FORA_DIAS * 864e5) texto = "Guarde uma cópia fora deste aparelho: se ele quebrar ou sumir, os dados vão junto";
  if (!texto || abaAtual !== "inicio" || $("avisoCopia")) return;
  $("conteudo").insertAdjacentHTML("afterbegin", `<div class="lista" id="avisoCopia" style="margin-bottom:12px"><button class="item"><div class="meio"><div class="titulo">${esc(texto)}</div></div><span aria-hidden="true">›</span></button></div>`);
  $("avisoCopia").querySelector("button").onclick = () => Promise.resolve(fazer()).catch((e) => avisar(e.message));
}
/* ---------- voltar para o Tecnobyte: um arquivo só, que abre lá e no OpenSAC do computador ---------- */
const Volta = { tarefa: null, etapa: "", erro: "", falta: false, pronto: null };
async function voltarTecnobyte(modelo) {
  if (Volta.tarefa) return;
  Object.assign(Volta, { etapa: "Guardando uma cópia…", erro: "", falta: false, pronto: null, tarefa: true }); mostrarVolta();
  const acabou = (o) => { if (Volta.tarefa && Volta.tarefa.terminate) Volta.tarefa.terminate(); Object.assign(Volta, { tarefa: null, etapa: "" }, o); mostrarVolta(); };
  try {
    const { nome } = await copiarAgora(), t = Volta.tarefa = new Worker("sozinho/volta.js", { type: "module" });
    t.onmessage = ({ data }) => {
      if (data.etapa) { Volta.etapa = data.etapa; mostrarVolta(); }
      else if (data.falta) acabou({ falta: true });
      else if (data.erro) acabou({ erro: data.erro, falta: /não é o backup|Escolha o mesmo/.test(data.erro) });
      else { acabou({ pronto: data.r }); if (!$("cpVolta")) avisar("O backup para o Tecnobyte está pronto, em Cópias de segurança."); }
    };
    t.onerror = () => acabou({ erro: "O programa não abriu. Confira a internet e tente de novo." });
    t.postMessage({ copia: nome, modelo });
  } catch (e) { acabou({ erro: e.message }); }
}
function mostrarVolta() {
  const d = $("cpVolta"); if (!d) return;
  d.innerHTML = Volta.tarefa ? `<p class="sub" role="status">${esc(Volta.etapa)}</p><p class="sub">Pode continuar vendendo. Só não feche o OpenSAC.</p>`
    : Volta.pronto ? `<p class="sub">Pronto e conferido (${tamanhoBr(Volta.pronto.arquivo.size)}). No Tecnobyte, use Restaurar backup. No OpenSAC do computador, também em Restaurar.</p>
      ${Volta.pronto.avisos.length ? `<details><summary>Avisos (${Volta.pronto.avisos.length})</summary><p class="sub">${Volta.pronto.avisos.map(esc).join("<br>")}</p></details>` : ""}<button class="botao" id="cpGuardarSac">Guardar o arquivo</button>`
    : `<p class="sub">Faz um arquivo que abre no Tecnobyte com tudo o que foi vendido e cadastrado aqui. Numa loja grande leva alguns minutos.</p>${Volta.erro ? `<p class="erro">${esc(Volta.erro)}</p>` : ""}
      ${Volta.falta ? '<p class="sub">Preciso do último backup do Tecnobyte, o mesmo que você trouxe para cá.</p><input type="file" id="cpArqSac" hidden><button class="botao sec" id="cpEscolherSac">Escolher o backup do Tecnobyte</button>' : '<button class="botao sec" id="cpSac">Fazer o backup para o Tecnobyte</button>'}`;
  const clique = (id, f) => { if ($(id)) $(id).onclick = f; };
  clique("cpSac", () => voltarTecnobyte());
  clique("cpEscolherSac", () => $("cpArqSac").click());
  if ($("cpArqSac")) $("cpArqSac").onchange = () => { if ($("cpArqSac").files[0]) voltarTecnobyte($("cpArqSac").files[0]); };
  clique("cpGuardarSac", () => { const h = new Date(), z = (n) => String(n).padStart(2, "0"); return levarArquivo(Volta.pronto.arquivo, `opensac-tecnobyte-${h.getFullYear()}-${z(h.getMonth() + 1)}-${z(h.getDate())}.bkp`); });
}
async function telaCopias() {
  carregando();
  const vez = visita;
  try {
    await Motor.ligar();
    const [l, p] = [await Motor.mandar("copias"), await pastaEscolhida()];
    if (vez !== visita) return;
    const erro = localStorage.getItem("copiaErro");
    $("conteudo").innerHTML = `<p class="sub">O app faz as cópias sozinho enquanto está aberto e guarda as 9 últimas.</p>
      ${erro ? `<p class="erro">A última cópia falhou: ${esc(erro)}</p>` : ""}
      <button class="botao" id="cpAgora">Fazer uma cópia agora</button>
      <label class="campo" for="cpHoras" style="margin-top:12px">Fazer sozinho a cada</label><select class="campo-ent" id="cpHoras">${[1, 2, 4, 6, 12].map((h) => `<option value="${h}" ${h === horasCopia() ? "selected" : ""}>${h} hora${h > 1 ? "s" : ""}</option>`).join("")}</select>
      <h2>Fora deste aparelho</h2>
      ${window.showDirectoryPicker ? `<p class="sub">${p ? `Cada cópia também vai para a pasta <b>${esc(p.name)}</b>.` : "Escolha uma pasta uma vez (pode ser um pen drive ou a pasta do Google Drive). Cada cópia vai para lá também."}</p>
        <button class="botao sec" id="cpPasta">${p ? "Trocar a pasta" : "Escolher a pasta"}</button>${p ? '<button class="botao sec" id="cpSemPasta" style="margin-top:8px">Parar de usar a pasta</button>' : ""}`
        : '<p class="sub">Toque numa cópia e em “Guardar fora do app”: mande para o Google Drive, para o e-mail ou para o WhatsApp.</p>'}
      <h2>Cópias guardadas no app</h2>
      ${l.length ? `<div class="lista">${l.map((c) => `<button class="item" data-copia="${c.nome}"><div class="meio"><div class="titulo num">${quandoCopia(c.nome)}</div></div><div class="lado num">${tamanhoBr(c.tamanho)}</div></button>`).join("")}</div>` : '<p class="vazio">Nenhuma cópia ainda.</p>'}
      ${pode("*") ? '<h2>Levar para o Tecnobyte</h2><div id="cpVolta"></div>' : ""}
      <h2>Trazer ou levar</h2>
      <p class="sub">Para usar estes dados no OpenSAC do computador, guarde uma cópia fora do app e abra lá com o Backup, em Restaurar.</p>
      ${pode("*") ? `<button class="botao sec" id="cpTrazer">Trazer dados de um backup</button>
        <h2>Excluir a empresa</h2><p class="sub">Guarda uma cópia e apaga todos os dados deste aparelho, para parar de usar ou começar outra empresa.</p>
        <button class="botao sec" id="cpExcluir" style="color:var(--erro)">Excluir a empresa deste aparelho</button>` : ""}`;
    mostrarVolta();
    $("cpAgora").onclick = async () => {
      const b = $("cpAgora"); b.disabled = true; b.textContent = "Fazendo a cópia…";
      try { const c = await copiarAgora(); avisar(c.naPasta ? "Cópia feita, no app e na pasta." : "Cópia feita."); } catch (e) { avisar(e.message); }
      if (vez === visita) telaCopias();
    };
    $("cpHoras").onchange = () => { localStorage.setItem("copiaHoras", $("cpHoras").value); avisar("Guardado."); };
    if ($("cpPasta")) $("cpPasta").onclick = async () => {
      let nova; try { nova = await showDirectoryPicker({ id: "opensac", mode: "readwrite" }); } catch (e) { if (e.name !== "AbortError") avisar("Não consegui usar esta pasta. Escolha outra."); return; }
      await guardarEm("readwrite", (s) => s.put(nova, "copias"));
      try { const c = await copiarAgora(); avisar(c.naPasta ? "Pronto: a primeira cópia já está na pasta." : "Não consegui gravar nesta pasta. Escolha outra."); } catch (e) { avisar(e.message); }
      telaCopias();
    };
    if ($("cpSemPasta")) $("cpSemPasta").onclick = async () => { await guardarEm("readwrite", (s) => s.delete("copias")); telaCopias(); };
    if ($("cpTrazer")) $("cpTrazer").onclick = () => perguntarDados(true);
    if ($("cpExcluir")) $("cpExcluir").onclick = folhaExcluirEmpresa;
    $("conteudo").querySelectorAll("[data-copia]").forEach((b) => b.onclick = () => folhaCopia(b.dataset.copia));
  } catch (e) { falhou(e); }
}
function folhaCopia(nome) {
  abrirFolha("Cópia de " + quandoCopia(nome), `<button class="botao" id="cpFora">Guardar fora do app</button>
    ${pode("*") ? '<button class="botao sec" id="cpVoltar" style="margin-top:8px">Voltar a loja para esta cópia</button>' : ""}
    <p class="vazio" id="cpAnda" role="status" hidden></p><div class="erro" id="mErro" role="alert"></div>`, async (f) => {
    const g = (x) => f.querySelector(x); let arquivo = null;
    g("#cpFora").disabled = true;  // o arquivo precisa estar na mão antes do toque: depois de esperar, o celular não deixa compartilhar
    try { arquivo = await arquivoDaCopia(nome); g("#cpFora").disabled = false; } catch (e) { g("#mErro").textContent = "Não achei esta cópia."; }
    g("#cpFora").onclick = async () => { if (await levarArquivo(arquivo, nome)) { localStorage.setItem("copiaFora", String(Date.now())); fecharFolha(); } };
    if (g("#cpVoltar")) g("#cpVoltar").onclick = async () => {
      if (!confirm(`Voltar a loja para como estava em ${quandoCopia(nome)}? O que foi feito depois sai. Antes, guardo uma cópia de agora.`)) return;
      g("#cpAnda").hidden = false; g("#cpAnda").textContent = "Guardando uma cópia de agora…"; g("#cpVoltar").disabled = true;
      Motor.aoAndar = (t) => { g("#cpAnda").textContent = t; };
      try { await trazerDados("opensac", arquivo); fecharFolha(); avisar("A loja voltou para esta cópia. Entre de novo."); }
      catch (e) { g("#mErro").textContent = e.message; g("#cpAnda").hidden = true; g("#cpVoltar").disabled = false; }
      finally { Motor.aoAndar = null; }
    };
  });
}
async function levarArquivo(arquivo, nome) {  // celular: a folha de compartilhar; computador: baixa
  const f = new File([arquivo], nome, { type: "application/zip" });
  if (matchMedia("(pointer: coarse)").matches && navigator.canShare && navigator.canShare({ files: [f] })) {
    try { await navigator.share({ files: [f], title: nome }); return true; } catch (e) { if (e.name === "AbortError") return false; }
  }
  const a = document.createElement("a"); a.href = URL.createObjectURL(f); a.download = nome; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  return true;
}
