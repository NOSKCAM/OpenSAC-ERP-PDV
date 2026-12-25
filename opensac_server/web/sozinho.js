/* Entrada do app: "Conectar ao servidor" ou "Usar só neste aparelho" (modo sozinho).
   No modo sozinho o programa da loja roda aqui mesmo, no navegador (sozinho/motor.js); as telas são as mesmas e só muda para onde vai o pedido. */
"use strict";
let modo = localStorage.getItem("modo") || (localStorage.getItem("servidor") ? "servidor" : "");
let mudandoModo = false, sozinho = modo === "sozinho";
const CASCA_SOZINHO = "opensac-casca-sozinho-1";
const ARQUIVOS_SOZINHO = ["motor.js", "comum.js", "volta.js", "programa.zip", ...["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"].map((a) => "pyodide/" + a)].map((a) => "sozinho/" + a);
// o que depende de um servidor ligado o tempo todo
const SEM_SOZINHO = ["remoto", "notificacoes"];

const Motor = {
  tarefa: null, pronto: null, pedidos: new Map(), n: 0, aoAndar: null,
  mandar(tarefa, dados) {
    return new Promise((ok, falha) => { const id = ++Motor.n; Motor.pedidos.set(id, [ok, falha]); Motor.tarefa.postMessage({ id, tarefa, dados }); });
  },
  ligar() {
    if (localStorage.getItem("excluindo")) return apagarDadosDaqui().then(() => { localStorage.setItem("modo", modo); return Motor.ligar(); });  // fechou no meio da exclusão: termina antes de abrir
    if (!Motor.pronto) {
      const w = Motor.tarefa = new Worker("sozinho/motor.js", { type: "module" });
      w.onmessage = ({ data }) => {
        if (data.etapa) { if (Motor.aoAndar) Motor.aoAndar(data.etapa); return; }
        const p = Motor.pedidos.get(data.id); if (!p) return;
        Motor.pedidos.delete(data.id);
        if (data.erro) p[1](new Error(data.erro)); else p[0](data.r);
      };
      w.onerror = () => { for (const p of Motor.pedidos.values()) p[1](new Error("O programa não abriu neste aparelho. Confira a internet na primeira vez e atualize o navegador.")); Motor.desligar(); };
      Motor.pronto = Motor.mandar("ligar").then((r) => {
        if (navigator.storage && navigator.storage.persist) navigator.storage.persist();  // pede ao navegador para nunca apagar estes dados sozinho
        guardarParaSemInternet(); return r;
      }).catch((e) => { Motor.desligar(); throw e; });
    }
    return Motor.pronto;
  },
  desligar() { if (Motor.tarefa) Motor.tarefa.terminate(); Motor.tarefa = Motor.pronto = null; Motor.pedidos.clear(); },
};
async function guardarParaSemInternet() {  // depois da primeira vez abre sem internet
  if (!window.caches) return;
  try { await (await caches.open(CASCA_SOZINHO)).addAll(ARQUIVOS_SOZINHO); } catch (e) { /* sem internet agora: já estava guardado ou tenta na próxima */ }
}
// Todo pedido do app passa por aqui: ou vai pela rede, ou para o programa que está neste aparelho
async function pedirLoja(caminho, opcoes = {}) {
  if (ponte) return Terminal.pedir(caminho, opcoes);
  if (!sozinho) {
    try { return await fetch(base + caminho, { ...opcoes, headers: { "ngrok-skip-browser-warning": "1", ...opcoes.headers } }); }
    catch (e) { throw new Error(base ? "Sem conexão com o servidor da loja. Confira a internet e o endereço." : "Sem conexão com o servidor."); }  // o navegador explica em inglês
  }
  await Motor.ligar();
  const aut = (opcoes.headers || {}).Authorization || "";
  if ((opcoes.method || "GET") !== "GET" && !caminho.startsWith("/api/log")) localStorage.setItem("copiaMudou", "1");  // tem o que copiar (copias.js)
  const r = await Motor.mandar("pedir", { metodo: opcoes.method || "GET", caminho, corpo: opcoes.body, token: aut.replace("Bearer ", "") });
  return new Response(r.bytes, { status: r.codigo, headers: { "Content-Type": r.tipo } });
}

/* ---------- tela de entrada ---------- */
function telaEntrada(erro) {
  $("telaApp").hidden = $("telaBloqueio").hidden = $("telaLogin").hidden = true;
  $("telaEntrada").hidden = false;
  $("erroEntrada").textContent = erro || "";
  if (localStorage.getItem("empresaExcluida")) { localStorage.removeItem("empresaExcluida"); avisar("Empresa excluída deste aparelho."); }
}
function escolherModo(novo) {
  modo = novo; sozinho = novo === "sozinho"; ponte = novo === "ponte";
  localStorage.setItem("modo", novo);
  $("telaEntrada").hidden = true; $("nomeLoja").textContent = "OpenSAC"; $("erroLogin").textContent = "";
}
async function entrarSozinho() {
  escolherModo("sozinho");
  await prepararLogin();
}
async function mudarModo() {  // volta para a escolha; os dados de cada lado ficam onde estão
  if (ponte && !Terminal.pronto) { token = null; localStorage.removeItem("token"); sessionStorage.removeItem("token"); }  // o principal não está ligado: não há a quem avisar
  mudandoModo = true;
  try { if (token) await sair(false); } finally { mudandoModo = false; }
  Principal.desligar(); Terminal.desligar(); Motor.desligar();
  telaEntrada();
}
// Login do modo sozinho: abre o programa mostrando o andamento e, na primeira vez, pergunta se há dados para trazer
async function prepararSozinho() {
  const aviso = $("abrindoSozinho"), form = $("formLogin");
  aviso.hidden = false; form.hidden = true;
  Motor.aoAndar = (t) => { aviso.textContent = t; };
  aviso.textContent = "Abrindo…";
  try {
    const r = await Motor.ligar();
    const p = await (await pedirLoja("/api/publico")).json();
    if (p.empresa) $("nomeLoja").textContent = p.empresa;
    $("primeiroAcesso").hidden = !r.novo;
    if (r.novo) { $("login").value = "ADM"; $("senha").value = ""; $("manter").checked = true; }
    form.hidden = false;
    if (r.novo && !localStorage.getItem("sozinhoPerguntou")) perguntarDados();
  } catch (e) { localStorage.removeItem("modo"); modo = ""; sozinho = false; telaEntrada(e.message); }
  finally { aviso.hidden = true; Motor.aoAndar = null; }
}

/* ---------- excluir a empresa: guarda uma cópia fora do app, confirma e apaga tudo o que é dela neste aparelho ---------- */
const DA_EMPRESA = ["copiaErro", "copiaFora", "copiaHoras", "copiaMudou", "copiaUltima", "ponteDados", "ponteLigada", "sozinhoPerguntou", "token", "modo"];
async function apagarDadosDaqui() {
  localStorage.setItem("excluindo", "1");
  DA_EMPRESA.forEach((k) => localStorage.removeItem(k)); sessionStorage.removeItem("token");
  Motor.desligar();
  const raiz = await navigator.storage.getDirectory();
  for (let n = 0; ; n++) {  // o programa leva um instante para soltar os arquivos
    try { await raiz.removeEntry("opensac", { recursive: true }); break; }
    catch (e) {
      if (e.name === "NotFoundError") break;
      if (n >= 20) throw new Error("Não consegui apagar: o OpenSAC está aberto em outra aba. Feche a outra e abra de novo, que eu termino.");
      await new Promise((ok) => setTimeout(ok, 250));
    }
  }
  await guardarEm("readwrite", (s) => s.delete("copias")).catch(() => {});  // esquece a pasta das cópias; o que já está nela fica
  localStorage.removeItem("excluindo");
}
async function excluirEmpresa() {
  Principal.desligar();  // os outros aparelhos param de usar esta loja
  await apagarDadosDaqui();
  localStorage.setItem("empresaExcluida", "1");
  location.reload();  // nada da empresa fica na memória
}
async function folhaExcluirEmpresa() {
  if (Volta.tarefa) { avisar("Espere terminar o backup para o Tecnobyte."); return; }
  const nome = ((await (await pedirLoja("/api/publico")).json()).empresa || "").trim();
  abrirFolha("Excluir a empresa", `<p class="sub">Apaga deste aparelho ${nome && nome !== "OpenSAC" ? `a empresa <b>${esc(nome)}</b>` : "a empresa"}: produtos, clientes, vendas, contas, usuários e as cópias guardadas no app. O OpenSAC volta como na primeira vez.</p>
    <h2>1. Guarde uma cópia</h2>
    <button class="botao" id="exCopia" disabled>Preparando a cópia…</button>
    <label class="marca-check" style="margin-top:10px"><input type="checkbox" id="exSem"> Não quero guardar cópia</label>
    <h2>2. Confirme</h2>
    <label class="campo" for="exPalavra">Digite EXCLUIR</label><input class="campo-ent" id="exPalavra" autocomplete="off" autocapitalize="characters">
    <div class="erro" id="mErro" role="alert"></div>
    <button class="botao" id="exOk" style="background:var(--erro);margin-top:10px" disabled>Excluir a empresa</button>`, async (f) => {
    const g = (x) => f.querySelector(x); let guardou = false, arquivo = null, nomeCopia = "";
    const conferir = () => { g("#exOk").disabled = !((guardou || g("#exSem").checked) && g("#exPalavra").value.trim().toUpperCase() === "EXCLUIR"); };
    g("#exPalavra").oninput = g("#exSem").onchange = conferir;
    g("#exCopia").onclick = async () => { if (await levarArquivo(arquivo, nomeCopia)) { guardou = true; g("#exCopia").textContent = "Cópia guardada ✓ (guardar de novo)"; conferir(); } };
    g("#exOk").onclick = async () => {
      if (!guardou && !confirm("Excluir sem guardar cópia? Não dá para desfazer.")) return;
      g("#exOk").disabled = true; g("#exOk").textContent = "Excluindo…";
      try { if (copiaAndando) await copiaAndando.catch(() => {}); await excluirEmpresa(); }
      catch (e) { g("#mErro").textContent = e.message; g("#exOk").textContent = "Excluir a empresa"; conferir(); }
    };
    try { nomeCopia = (await copiarAgora()).nome; arquivo = await arquivoDaCopia(nomeCopia); g("#exCopia").disabled = false; g("#exCopia").textContent = "Guardar a cópia fora do app"; }
    catch (e) { g("#exCopia").textContent = "Não consegui fazer a cópia"; g("#mErro").textContent = e.message; }
  });
}

/* ---------- trazer os dados de outro programa ---------- */
const DE_ONDE = {
  tecnobyte: ["Tecnobyte SAC", "No Tecnobyte Backup, faça uma cópia e escolha aqui o arquivo que ele criou (termina em .bkp).", ".bkp,.fbk,.zip"],
  opensac: ["OpenSAC do computador", "No OpenSAC do computador, abra o Backup, faça uma cópia e escolha aqui o arquivo (termina em .zip, .bkp ou .db).", ".zip,.bkp,.db,.osb"] };
function perguntarDados(jaTem) {
  abrirFolha(jaTem ? "Trazer dados" : "Já usa outro programa?", `
    <p class="sub">${jaTem ? "Os dados do backup entram no lugar dos que estão neste aparelho." : "Você já tem dados de algum destes programas? Trago clientes, produtos, vendas, crediário e estoque. O programa de lá não é mexido."}</p>
    <div class="lista">${Object.entries(DE_ONDE).map(([k, [nome]]) => `<button class="item" data-de="${k}"><div class="meio"><div class="titulo">Sim, do ${nome}</div></div><span aria-hidden="true">›</span></button>`).join("")}</div>
    ${jaTem ? "" : '<button class="botao sec" id="comecarVazio" style="margin-top:10px">Não, começar do zero</button>'}`, (f) => {
    f.querySelectorAll("[data-de]").forEach((b) => b.onclick = () => escolherBackup(b.dataset.de, jaTem));
    const v = f.querySelector("#comecarVazio");
    if (v) v.onclick = () => { localStorage.setItem("sozinhoPerguntou", "1"); fecharFolha(); $("senha").focus(); };
  });
}
function escolherBackup(origem, jaTem) {
  const [nome, texto, tipos] = DE_ONDE[origem];
  // no celular o filtro por extensão esconde arquivos .bkp: lá mostra todos
  abrirFolha("Trazer do " + nome, `<p class="sub">${texto}</p>
    <input type="file" id="arqBackup" hidden ${matchMedia("(pointer: coarse)").matches ? "" : `accept="${tipos}"`}>
    <button class="botao" id="btnArq">Escolher o arquivo</button>
    <p class="vazio" id="andaBackup" role="status" hidden></p><div class="erro" id="erroBackup" role="alert"></div>`, (f) => {
    const g = (x) => f.querySelector(x), campo = g("#arqBackup");
    g("#btnArq").onclick = () => campo.click();
    campo.onchange = async () => {
      const arquivo = campo.files[0]; if (!arquivo) return;
      campo.value = "";
      if (jaTem && !confirm(`Trocar os dados deste aparelho pelos do arquivo ${arquivo.name}?`)) return;
      g("#btnArq").hidden = true; g("#erroBackup").textContent = ""; g("#andaBackup").hidden = false; g("#andaBackup").textContent = "Lendo o arquivo…";
      Motor.aoAndar = (t) => { g("#andaBackup").textContent = t; };
      try {
        const r = await trazerDados(origem, arquivo);
        const n = (v) => Number(v).toLocaleString("pt-BR");
        abrirFolha("Pronto, seus dados estão aqui", `<div class="lista">${[["Produtos", r.produtos], ["Clientes", r.clientes], ["Vendas", r.vendas]].map(([t, v]) =>
          `<div class="item"><div class="meio"><div class="titulo">${t}</div></div><div class="lado num">${n(v)}</div></div>`).join("")}</div>
          <p class="sub">${origem === "tecnobyte" ? "Entre com usuário ADM e senha 12345. As senhas do Tecnobyte não vêm; crie os outros usuários em Usuários." : "Entre com o mesmo usuário e senha do computador."}</p>
          ${r.avisos.length ? `<details><summary>Avisos (${r.avisos.length})</summary><p class="sub">${r.avisos.map(esc).join("<br>")}</p></details>` : ""}
          <button class="botao" id="okBackup">Entrar</button>`, (h) => { h.querySelector("#okBackup").onclick = () => { fecharFolha(); $("senha").focus(); }; });
      } catch (e) { g("#erroBackup").textContent = e.message; g("#andaBackup").hidden = true; g("#btnArq").hidden = false; }
      finally { Motor.aoAndar = null; }
    };
  });
}
async function trazerDados(origem, arquivo) {
  await Motor.ligar();
  if (localStorage.getItem("copiaMudou")) await copiarAgora();  // o que está aqui agora não se perde
  else if (copiaAndando) await copiaAndando;
  const r = await Motor.mandar("trazer", { origem, arquivo });
  localStorage.setItem("sozinhoPerguntou", "1"); localStorage.setItem("copiaMudou", "1");
  Motor.desligar();  // o programa abre de novo já com os dados que chegaram
  token = null; localStorage.removeItem("token"); sessionStorage.removeItem("token");
  for (const k in cache) delete cache[k];
  $("telaApp").hidden = true; $("telaLogin").hidden = false; $("blocoServidor").hidden = true;
  const andar = Motor.aoAndar;
  await prepararSozinho();
  Motor.aoAndar = andar;
  $("login").value = origem === "tecnobyte" ? "ADM" : "";
  return r;
}
// Sem servidor não há "impressoras da loja": abre a janela de imprimir do próprio navegador
async function imprimirAqui(caminho) {
  const aba = window.open("", "_blank");  // abre no toque; depois de esperar, o navegador bloqueia
  try {
    const r = await pedirLoja(caminho, { headers: { Authorization: "Bearer " + token } });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).erro || "Erro " + r.status);
    const blob = await r.blob(), url = URL.createObjectURL(blob);
    if (!aba) { await entregarArquivo(blob, "imprimir.pdf"); return; }
    aba.location = url;
    setTimeout(() => { try { aba.focus(); aba.print(); } catch (e) { /* no celular a pessoa imprime pelo menu da aba */ } }, 900);
    setTimeout(() => URL.revokeObjectURL(url), 600000);
  } catch (e) { if (aba) aba.close(); avisar(e.message); }
}
