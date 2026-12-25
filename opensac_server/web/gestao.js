/* Telas de gestão do app (as mesmas funções do computador, pelas mesmas rotas do servidor):
   compras, inventário, fornecedores, devolução, etiquetas, boletos, promoções, lembretes, telefones, cheques e cartões.
   Usa os ajudantes do index.html (api, post, abrirFolha, lerCodigo, imprimir, baixar, campos...). */
"use strict";

const chaveUnica = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now() + "-" + Math.random().toString(36).slice(2));
const qtdBr = (q) => String(Number(q || 0)).replace(".", ",");
const valorBr = (v) => Number(v || 0).toFixed(2).replace(".", ",");
const tag = (texto, cor) => `<span class="tag"${cor ? ` style="background:${cor};color:#fff"` : ""}>${esc(texto)}</span>`;
const COR_ALERTA = "var(--alerta,#b45309)", COR_ERRO = "var(--erro,#b91c1c)", COR_OK = "var(--verde,#15803d)";
async function caixaAbertoId() {
  try { const cx = await api("/api/caixa/aberto"); return cx && cx.caixa ? cx.caixa.id : null; } catch (e) { return null; }
}
function tentar(erro, fn) {  // botão: limpa o erro, roda, mostra a mensagem se falhar
  return async (ev) => {
    const b = ev && ev.currentTarget; erro.textContent = "";
    if (b) b.disabled = true;
    try { await fn(); } catch (e) { erro.textContent = e.message; } finally { if (b && b.isConnected) b.disabled = false; }
  };
}
function segmento(nome, opcoes, atual) {
  return `<div class="segmento" role="group" aria-label="${esc(nome)}">${opcoes.map(([v, r]) =>
    `<button data-seg="${v}" aria-pressed="${v === atual}">${esc(r)}</button>`).join("")}</div>`;
}

/* ---------- escolher produto: busca (nome, código, código de barras) ou câmera ---------- */
const produtoPorCodigo = (produtos, c) => produtos.find((p) => String(p.codigo_barras || "") === c || String(p.codigo) === c);
function htmlSeletorProduto(px, texto = "Produto: nome, código ou código de barras") {
  return `<div class="linha-acoes" style="margin-top:10px"><div class="busca">${ICONE_BUSCA}
      <input id="${px}Busca" type="search" list="${px}Sug" placeholder="${esc(texto)}" autocomplete="off"></div>
    <button class="quadrado" id="${px}Ler" aria-label="Ler código de barras">${ICONE_CAMERA}</button>
    <button class="quadrado" id="${px}Add" aria-label="Escolher">${ICONE_MAIS}</button></div><datalist id="${px}Sug"></datalist>`;
}
// escolher(produto, daCamera). Com `voltar`, a câmera lê vários seguidos e, ao terminar, chama voltar() (reabre a ficha);
// sem `voltar`, o primeiro produto lido fecha a câmera e chama escolher.
function ligarSeletorProduto(raiz, px, produtos, escolher, voltar) {
  const busca = raiz.querySelector(`#${px}Busca`);
  if (!busca) return;
  busca.oninput = () => {
    const t = semAcento(busca.value.trim());
    raiz.querySelector(`#${px}Sug`).innerHTML = t.length < 2 ? "" : produtos
      .filter((p) => semAcento(p.descricao).includes(t) || semAcento(p.codigo).includes(t) || String(p.codigo_barras || "") === busca.value.trim())
      .slice(0, 30).map((p) => `<option value="${esc(p.descricao)}">${esc(p.codigo)}${p.codigo_barras ? " · " + esc(p.codigo_barras) : ""}</option>`).join("");
  };
  const escolherDaBusca = () => {
    const t = busca.value.trim();
    if (!t) return;
    const s = semAcento(t), parecidos = produtos.filter((p) => semAcento(p.descricao).includes(s));
    const p = produtos.find((x) => x.descricao === t) || produtoPorCodigo(produtos, t) || (parecidos.length === 1 ? parecidos[0] : null);
    if (!p) { avisar(parecidos.length ? "Mais de um produto: escolha na lista." : "Produto não encontrado."); return; }
    busca.value = ""; raiz.querySelector(`#${px}Sug`).innerHTML = "";
    escolher(p, false);
  };
  raiz.querySelector(`#${px}Add`).onclick = escolherDaBusca;
  busca.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); escolherDaBusca(); } };
  raiz.querySelector(`#${px}Ler`).onclick = () => {
    aoFecharFolha = null;  // a ficha atual some; quem volta é `voltar`
    lerCodigo((codigo) => {
      const p = produtoPorCodigo(produtos, codigo);
      if (!p) return false;
      if (voltar) { escolher(p, true); return true; }
      setTimeout(() => escolher(p, true), 0);  // abrir a próxima janela fecha a câmera
      return true;
    }, voltar || null);
  };
}

/* ====================================================================================================== */
/* 3. Fornecedores                                                                                         */
/* ====================================================================================================== */
const CAMPOS_FORNECEDOR = [["nome", "Nome / razão social", "texto"], ["nome_usual", "Nome fantasia", "texto"],
  ["documento", "CNPJ ou CPF", "texto"], ["celular", "Celular / WhatsApp", "fone"], ["telefone", "Telefone", "fone"],
  ["email", "E-mail", "texto"], ["logradouro", "Rua", "texto"], ["numero", "Número", "texto"], ["bairro", "Bairro", "texto"],
  ["localidade", "Cidade", "texto"], ["uf", "UF", "texto"]];
function linkFone(fone) {
  const n = String(fone || "").replace(/\D/g, "");
  return n ? `<a class="add" style="display:grid;place-items:center;text-decoration:none;font-size:15px" href="tel:${n}" aria-label="Ligar">☎</a>
    <a class="add" style="display:grid;place-items:center;text-decoration:none;font-size:15px" href="https://wa.me/55${n.replace(/^55(?=\d{10,11}$)/, "")}" target="_blank" rel="noopener" aria-label="WhatsApp">WA</a>` : "";
}
async function telaFornecedores() { desta();
  $("conteudo").innerHTML = `<div class="linha-acoes"><div class="busca">${ICONE_BUSCA}<input id="buscaForn" type="search" placeholder="Nome, fantasia, CNPJ ou telefone"></div>
    ${pode("fornecedores:editar") ? `<button class="quadrado" id="novoForn" aria-label="Cadastrar fornecedor">${ICONE_MAIS}</button>` : ""}</div>
    <div id="listaForn"><p class="vazio">Carregando…</p></div>`;
  if ($("novoForn")) $("novoForn").onclick = () => fichaFornecedor(null);
  try {
    const lista = await obter("fornecedores", "/api/fornecedores?leve=1");
    const desenhar = () => {
      const t = semAcento($("buscaForn").value.trim());
      const achados = t ? lista.filter((f) => [f.nome, f.nome_usual, f.documento, f.telefone, f.celular, f.id].some((x) => semAcento(x).includes(t))) : lista;
      $("listaForn").innerHTML = achados.length ? (emTabela() ? grade("fornecedores", achados) : '<div class="lista">' + achados.slice(0, mostrar).map((f) => `<div class="item">
          <button class="meio" data-forn="${f.id}" style="background:none;border:0;text-align:left;padding:0"><div class="titulo">${esc(f.nome)}</div>
          <div class="sub">${esc([f.nome_usual, f.documento, f.celular || f.telefone].filter(Boolean).join(" · ") || "código " + f.id)}</div></button>
          ${linkFone(f.celular || f.telefone)}</div>`).join("") + "</div>")
        + verMais(achados.length)
        : '<p class="vazio">Nenhum fornecedor encontrado.</p>';
    };
    $("buscaForn").addEventListener("input", desenhar);
    $("listaForn").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-forn]");
      if (b && !ev.target.closest("a")) fichaFornecedor(lista.find((x) => String(x.id) === b.dataset.forn));
    });
    desenhar();
  } catch (e) { falhou(e); }
}
function fichaFornecedor(forn) {
  const novo = !forn, editar = pode("fornecedores:editar");
  abrirFolha(novo ? "Novo fornecedor" : forn.nome, `
    ${campos(CAMPOS_FORNECEDOR.map(([k, r, t]) => [k, r, t, forn ? forn[k] : ""]), "pessoa")}
    <div class="erro" id="fErro" role="alert"></div>
    ${editar ? `<button class="botao" id="fSalvar">${novo ? "Cadastrar fornecedor" : "Salvar alterações"}</button>` : ""}
    ${novo || !pode("compras:ver") ? "" : '<button class="botao sec" id="fCompras" style="margin-top:8px">Compras deste fornecedor</button>'}`, (f) => {
    if (!editar) f.querySelectorAll("input").forEach((i) => { i.disabled = true; });
    const uf = f.querySelector("#f_uf"); if (uf) uf.maxLength = 2;
    const sv = f.querySelector("#fSalvar");
    if (sv) sv.onclick = tentar(f.querySelector("#fErro"), async () => {
      const dados = lerCampos(f, CAMPOS_FORNECEDOR);
      if (!dados.nome) throw new Error("Informe o nome.");
      if (novo) await post("/api/fornecedores", dados); else await post("/api/fornecedores/atualizar", { id: forn.id, ...dados });
      delete cache.fornecedores; fecharFolha(); avisar(novo ? "Fornecedor cadastrado." : "Fornecedor salvo.");
      if (abaAtual === "fornecedores") telaFornecedores();
    });
    const cp = f.querySelector("#fCompras");
    if (cp) cp.onclick = () => { fecharFolha(); filtroCompras = forn.nome; irPara("compras"); };
  });
}

/* ====================================================================================================== */
/* 1. Compras (entrada de mercadoria)                                                                      */
/* ====================================================================================================== */
let filtroCompras = "";
const FORMAS_PAGAR_COMPRA = [["crediario", "A prazo (contas a pagar)"], ["dinheiro", "Dinheiro do caixa"], ["pix", "PIX"],
  ["debito", "Cartão de débito"], ["credito", "Cartão de crédito"], ["outros", "Outra forma"]];
async function telaCompras() { desta();
  $("conteudo").innerHTML = `<div class="linha-acoes"><div class="busca">${ICONE_BUSCA}<input id="buscaComp" type="search" placeholder="Fornecedor, nº da nota ou da compra" value="${esc(filtroCompras)}"></div>
    ${pode("compras:criar") ? `<button class="quadrado" id="novaComp" aria-label="Nova compra">${ICONE_MAIS}</button>` : ""}</div>
    ${pode("compras:criar") ? `<div style="display:flex;gap:8px;margin:10px 0 4px"><button class="botao sec" id="fotoComp" style="flex:1">Foto da lista</button>
      <button class="botao sec" id="importComp" style="flex:1">Arquivo (nota XML, planilha)</button></div>
      <input type="file" id="fotoArq" accept="image/*" capture="environment" multiple hidden>
      <input type="file" id="arqComp" accept=".xml,.csv,.txt,.xlsx,text/xml,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden>` : ""}
    <div id="listaComp"><p class="vazio">Carregando…</p></div>`;
  filtroCompras = "";
  if ($("novaComp")) $("novaComp").onclick = () => fichaCompra(null);
  if ($("fotoComp")) {
    $("fotoComp").onclick = () => $("fotoArq").click();
    $("fotoArq").onchange = () => { const fotos = [...$("fotoArq").files]; $("fotoArq").value = ""; if (fotos.length) lerFotosLista(fotos); };
  }
  if ($("importComp")) {
    $("importComp").onclick = () => $("arqComp").click();
    $("arqComp").onchange = () => { const arq = $("arqComp").files[0]; $("arqComp").value = ""; if (arq) importarCompra(arq); };
  }
  let espera;
  const carregar = async () => {
    if (!$("listaComp")) return;  // já foi para outra tela
    try {
      const lista = await api(`/api/compras?limite=${mostrar + 1}&texto=` + encodeURIComponent($("buscaComp").value.trim()));
      if (!$("listaComp")) return;
      $("listaComp").innerHTML = lista.length ? (emTabela() ? grade("compras", lista.slice(0, mostrar)) : '<div class="lista">' + lista.slice(0, mostrar).map((c) => `<button class="item" data-comp="${c.id}">
        <div class="meio"><div class="titulo">${esc(c.fornecedor || "Sem fornecedor")} ${c.situacao === "concluída" ? "" : tag(c.situacao, c.situacao === "estornada" ? COR_ERRO : COR_ALERTA)}</div>
        <div class="sub">Compra ${c.id} · ${dataBr(c.data)}${c.documento ? " · nota " + esc(c.documento) : ""}</div></div>
        <div class="lado num"><b>${brl(c.total)}</b></div></button>`).join("") + "</div>") + (lista.length > mostrar ? '<button class="botao sec" data-vermais>Mostrar mais</button>' : "")
        : '<p class="vazio">Nenhuma compra. Toque em + para dar entrada numa nota.</p>';
      $("listaComp").querySelectorAll("[data-comp]").forEach((b) => b.onclick = () => verCompra(b.dataset.comp));
    } catch (e) { if ($("listaComp")) $("listaComp").innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  };
  $("buscaComp").oninput = () => { clearTimeout(espera); espera = setTimeout(carregar, 300); };
  carregar();
}
async function fichaCompra(_x, rascunho) {
  let produtos = [], fornecedores = [];
  try { [produtos, fornecedores] = await Promise.all([obter("produtos", "/api/produtos?leve=1"), obter("fornecedores", "/api/fornecedores?leve=1")]); }
  catch (e) { avisar(e.message); return; }
  const c = rascunho || { fornecedor_id: "", documento: "", itens: [], forma: "crediario", parcelas: 1, chave: chaveUnica() };
  const total = () => c.itens.reduce((t, i) => t + arredondar(numero(i.quantidade) * numero(i.custo)), 0);
  abrirFolha("Entrada de mercadoria", "", (f) => {
    const corpo = f.querySelector(".corpo");
    const guardar = () => {
      c.fornecedor_id = corpo.querySelector("#cForn").value; c.documento = corpo.querySelector("#cDoc").value.trim();
      c.forma = corpo.querySelector("#cForma").value; c.parcelas = Math.max(1, Math.min(48, parseInt(corpo.querySelector("#cParc").value, 10) || 1));
      corpo.querySelectorAll("[data-q]").forEach((e) => { c.itens[Number(e.dataset.q)].quantidade = e.value; });
      corpo.querySelectorAll("[data-c]").forEach((e) => { c.itens[Number(e.dataset.c)].custo = e.value; });
    };
    const por = (p, daCamera) => {
      if (!daCamera) guardar();
      const ja = c.itens.find((i) => i.produto_id === p.id);
      if (ja) ja.quantidade = qtdBr(numero(ja.quantidade) + 1);
      else c.itens.push({ produto_id: p.id, descricao: p.descricao, unidade: p.unidade || "UN", quantidade: "1", custo: valorBr(p.custo) });
      if (daCamera) avisar("Na nota: " + p.descricao); else desenhar();
    };
    const desenhar = () => {
      corpo.innerHTML = `<label class="campo" for="cForn">Fornecedor</label><select class="campo-ent" id="cForn"><option value="">(sem fornecedor)</option>
          ${fornecedores.map((x) => `<option value="${x.id}" ${String(x.id) === String(c.fornecedor_id) ? "selected" : ""}>${esc(x.nome)}</option>`).join("")}</select>
        <label class="campo" for="cDoc">Nº da nota</label><input class="campo-ent" id="cDoc" maxlength="20" value="${esc(c.documento)}">
        <h2>Itens (${c.itens.length})</h2>
        <div class="lista">${c.itens.map((i, n) => `<div class="item"><div class="meio"><div class="titulo">${esc(i.descricao)}</div>
            <div class="sub">qtd (${esc(i.unidade)}) × custo</div></div>
            <input class="campo-ent num" style="width:4.6em" inputmode="decimal" data-q="${n}" value="${esc(i.quantidade)}" aria-label="Quantidade">
            <input class="campo-ent num" style="width:5.6em" inputmode="decimal" data-c="${n}" value="${esc(i.custo)}" aria-label="Custo">
            <button class="quadrado" data-tira="${n}" aria-label="Tirar">✕</button></div>`).join("") || '<p class="vazio">Leia os códigos dos produtos da nota.</p>'}</div>
        ${htmlSeletorProduto("c")}
        <div class="destaque" style="margin-top:12px;padding:12px 16px"><div class="rotulo">Total da nota</div><div class="valor num" id="cTotal">${brl(total())}</div></div>
        <label class="campo" for="cForma">Pagamento</label><select class="campo-ent" id="cForma">
          ${FORMAS_PAGAR_COMPRA.map(([v, r]) => `<option value="${v}" ${v === c.forma ? "selected" : ""}>${r}</option>`).join("")}</select>
        <label class="campo" for="cParc">Parcelas (contas a pagar)</label><input class="campo-ent num" id="cParc" inputmode="numeric" value="${c.parcelas}">
        <p class="sub">Ao salvar, o estoque dos produtos aumenta e o custo é atualizado. A prazo vira contas a pagar; dinheiro sai do caixa aberto.</p>
        <div class="erro" id="cErro" role="alert"></div><button class="botao" id="cSalvar">Salvar entrada</button>`;
      const parc = corpo.querySelector("#cParc"), forma = corpo.querySelector("#cForma");
      const mostrarParc = () => { parc.hidden = parc.previousElementSibling.hidden = forma.value !== "crediario"; };
      forma.onchange = mostrarParc; mostrarParc();
      corpo.querySelectorAll("[data-q],[data-c]").forEach((e) => e.oninput = () => { guardar(); corpo.querySelector("#cTotal").textContent = brl(total()); });
      corpo.querySelectorAll("[data-tira]").forEach((b) => b.onclick = () => { guardar(); c.itens.splice(Number(b.dataset.tira), 1); desenhar(); });
      ligarSeletorProduto(corpo, "c", produtos, por, () => fichaCompra(null, c));
      corpo.querySelector("#cSalvar").onclick = tentar(corpo.querySelector("#cErro"), async () => {
        guardar();
        if (!c.itens.length) throw new Error("Ponha pelo menos um produto.");
        const itens = c.itens.map((i) => ({ produto_id: i.produto_id, quantidade: numero(i.quantidade), custo: numero(i.custo) }));
        if (itens.some((i) => i.quantidade <= 0)) throw new Error("Tem item com quantidade zero.");
        const corpoCompra = { fornecedor_id: c.fornecedor_id || null, documento: c.documento || null, itens, chave: c.chave,
          parcelas: c.forma === "crediario" ? c.parcelas : 1 };
        if (c.forma !== "crediario") {
          corpoCompra.pagamentos = [{ forma: c.forma, valor: Math.round(total() * 100) / 100, parcelas: 1, origem: c.forma === "dinheiro" ? "caixa" : "" }];
          corpoCompra.caixa_id = await caixaAbertoId();
        }
        const r = await post("/api/compras", corpoCompra);
        delete cache.produtos; fecharFolha();
        avisar(r.concluida ? `Compra ${r.id} salva: estoque atualizado.` : `Compra ${r.id} guardada; falta pagar ${brl(r.resto)}.`);
        if (abaAtual === "compras") telaCompras();
      });
    };
    desenhar();
  });
}
async function verCompra(id) {
  let c;
  try { c = await api("/api/compras?id=" + id); } catch (e) { avisar(e.message); return; }
  abrirFolha(`Compra ${c.id}`, `<p class="sub">${esc(c.fornecedor || "Sem fornecedor")} · ${dataBr(c.data)}${c.documento ? " · nota " + esc(c.documento) : ""}
      · <b>${esc(c.situacao)}</b></p>
    <div class="lista">${c.itens.map((i) => `<div class="item"><div class="meio"><div class="titulo">${esc(i.descricao)}</div>
      <div class="sub">${qtdBr(i.quantidade)} ${esc(i.unidade || "")} × ${brl(i.custo)}</div></div><div class="lado num">${brl(i.total)}</div></div>`).join("")}
      <div class="item"><div class="meio"><b>Total</b></div><div class="lado num"><b>${brl(c.total)}</b></div></div></div>
    ${c.transporte ? `<p class="sub">Frete: ${esc(c.transporte.modalidade_nome)}${c.transporte.transportador ? " · " + esc(c.transporte.transportador) : ""}
      · ${brl(c.transporte.total)} ${c.transporte.a_parte ? "pago à parte" : "dentro do total"}</p>` : ""}
    ${c.observacoes ? `<p class="sub">${esc(c.observacoes)}</p>` : ""}<div class="erro" id="vcErro" role="alert"></div>
    <button class="botao sec" id="vcPdf" style="margin-top:10px">PDF / compartilhar</button>
    <button class="botao sec" id="vcImp" style="margin-top:8px">Imprimir</button>
    ${pode("compras:criar") ? `<button class="botao sec" id="vcObs" style="margin-top:8px">Mudar a observação</button>${c.situacao === "estornada" ? "" : '<button class="botao sec" id="vcTra" style="margin-top:8px">Transporte / frete</button>'}` : ""}
    ${c.situacao === "não concluída" && pode("compras:criar") ? `<h2>Concluir a compra</h2><p class="sub">Falta pagar <b>${brl(c.resto)}</b>. Ao concluir, os produtos entram no estoque.</p>
      ${seletor("vcForma", "Forma de pagamento", [["dinheiro", "Dinheiro"], ["pix", "PIX"], ["debito", "Cartão de débito"], ["credito", "Cartão de crédito"], ["crediario", "A prazo"]], "crediario")}${entrada("vcParc", "Parcelas (a prazo)", "1", "num")}
      <button class="botao" id="vcPagar">Pagar e concluir</button>` : ""}
    ${c.situacao !== "estornada" && pode("compras:estornar") ? `<button class="botao sec" id="vcEst" style="margin-top:8px;color:${COR_ERRO}">Estornar compra</button>` : ""}`, (f) => {
    const erro = f.querySelector("#vcErro");
    f.querySelector("#vcPdf").onclick = tentar(erro, () => baixar(`/api/compras/pdf?id=${c.id}`, `compra-${c.id}.pdf`));
    f.querySelector("#vcImp").onclick = () => imprimir(`/api/compras/pdf?id=${c.id}`, `Compra ${c.id}`);
    if (f.querySelector("#vcObs")) f.querySelector("#vcObs").onclick = () => mudarObservacao("/api/compras/observacoes", "compra_id", c.id, c.observacoes, () => verCompra(id));
    if (f.querySelector("#vcTra")) f.querySelector("#vcTra").onclick = () => transporteCompra(c);
    if (f.querySelector("#vcPagar")) f.querySelector("#vcPagar").onclick = tentar(erro, async () => {
      const forma = f.querySelector("#vcForma").value;
      const r = await post("/api/compras/pagar", { compra_id: c.id, caixa_id: await caixaAbertoId(),
        pagamentos: c.resto > 0 ? [{ forma, valor: c.resto, parcelas: forma === "crediario" ? numero(f.querySelector("#vcParc").value) || 1 : 1, origem: forma === "dinheiro" ? "caixa" : "" }] : [] });
      delete cache.produtos; avisar(r.concluida ? "Compra concluída: os produtos entraram no estoque." : `Ainda falta ${brl(r.resto)}.`); verCompra(id);
      if (abaAtual === "compras") telaCompras();
    });
    const est = f.querySelector("#vcEst");
    if (est) est.onclick = tentar(erro, async () => {
      if (!confirm(`Estornar a compra ${c.id}? O estoque volta e as contas a pagar são desfeitas.`)) return;
      const t = c.transporte, junto = !!(t && t.a_parte && (t.concluido || t.pago));
      if (junto && !confirm("Esta compra tem transporte pago à parte. Estornar o transporte junto?")) return;
      const r = await post("/api/compras/estornar", { compra_id: c.id, caixa_id: await caixaAbertoId(), com_transporte: junto });
      delete cache.produtos; fecharFolha(); avisar("Compra estornada." + (r.avisos && r.avisos.length ? " " + r.avisos.join(" ") : ""));
      if (abaAtual === "compras") telaCompras();
    });
  });
}

/* ====================================================================================================== */
/* 2. Inventário (contagem com a câmera)                                                                   */
/* ====================================================================================================== */
async function telaInventario() {
  carregando();
  try {
    const lista = await api("/api/inventarios");
    $("conteudo").innerHTML = `<div class="linha-acoes"><p class="sub" style="flex:1">Conte o estoque lendo os códigos com a câmera. Ao concluir, o estoque fica igual ao contado.</p>
      ${pode("estoque:baixar") ? `<button class="quadrado" id="novoInv" aria-label="Novo inventário">${ICONE_MAIS}</button>` : ""}</div>
      ${lista.length ? '<div class="lista">' + lista.map((i) => `<button class="item" data-inv="${i.id}"><div class="meio">
        <div class="titulo">${esc(i.descricao || "Inventário " + i.id)} ${i.situacao === "aberto" ? tag("aberto", COR_ALERTA) : tag(i.situacao)}</div>
        <div class="sub">${dataBr(i.data)} · ${i.contados} de ${i.itens} produtos contados</div></div><span aria-hidden="true">›</span></button>`).join("") + "</div>"
        : '<p class="vazio">Nenhum inventário ainda.</p>'}`;
    if ($("novoInv")) $("novoInv").onclick = async () => {
      const nome = prompt("Nome do inventário (ex.: Contagem de dezembro):", "Contagem de " + dataBr(hojeIso()));
      if (nome === null) return;
      try { const r = await post("/api/inventarios", { descricao: nome.trim() }); contagemInventario(r.id); } catch (e) { avisar(e.message); }
    };
    $("conteudo").querySelectorAll("[data-inv]").forEach((b) => b.onclick = () => contagemInventario(Number(b.dataset.inv)));
  } catch (e) { falhou(e); }
}
async function contagemInventario(id, estado) {
  let produtos, cab;
  try { [produtos, cab] = await Promise.all([obter("produtos", "/api/produtos?leve=1"), api(`/api/inventarios?id=${id}&limite=1`)]); }
  catch (e) { avisar(e.message); return; }
  const st = estado || { qtd: "1", ultimos: [] };
  const aberto = cab.situacao === "aberto" && pode("estoque:baixar");
  const contar = async (p, daCamera, corpo) => {
    const qtd = numero(st.qtd) || 1;
    try {
      const r = await post("/api/inventarios/contar", { inventario_id: id, produto_id: p.id, contado: qtd, somar: true });
      st.ultimos.unshift({ descricao: p.descricao, total: r.contado });
      st.ultimos = st.ultimos.slice(0, 15);
      avisar(`${p.descricao}: ${qtdBr(r.contado)} contado(s)`);
      if (!daCamera && corpo) desenharUltimos(corpo);
    } catch (e) { avisar(e.message); }
  };
  const desenharUltimos = (corpo) => {
    corpo.querySelector("#iUlt").innerHTML = st.ultimos.length ? '<div class="lista">' + st.ultimos.map((u) =>
      `<div class="item"><div class="meio"><div class="titulo">${esc(u.descricao)}</div></div><div class="lado num">${qtdBr(u.total)}</div></div>`).join("") + "</div>"
      : '<p class="vazio">Leia o código de cada produto. Cada leitura soma a quantidade ao lado.</p>';
  };
  abrirFolha(cab.descricao || "Inventário " + id, `<p class="sub">${dataBr(cab.data)} · ${esc(cab.situacao)} · ${cab.total_linhas} produtos no inventário</p>
    ${aberto ? `<label class="campo" for="iQtd">Quantidade a somar em cada leitura</label>
      <input class="campo-ent num" id="iQtd" inputmode="decimal" value="${esc(st.qtd)}" style="max-width:8em">
      ${htmlSeletorProduto("i")}<h2>Últimas contagens</h2><div id="iUlt"></div>` : (cab.resumo ? `<p>${esc(cab.resumo)}</p>` : "")}
    <button class="botao sec" id="iDif" style="margin-top:10px">Ver diferenças (contado × sistema)</button><div id="iDifLista"></div>
    <div class="erro" id="iErro" role="alert"></div>
    ${aberto ? `<label class="linha-check" style="display:flex;gap:8px;align-items:center;margin-top:12px"><input type="checkbox" id="iZerar"> Zerar o estoque dos produtos não contados</label>
      <button class="botao" id="iConcluir" style="margin-top:8px">Concluir inventário</button>
      <button class="botao sec" id="iCancelar" style="margin-top:8px;color:${COR_ERRO}">Cancelar inventário</button>` : ""}
    ${cab.situacao === "concluido" && pode("estoque:baixar") ? `<button class="botao sec" id="iEstornar" style="margin-top:8px;color:${COR_ERRO}">Estornar inventário</button>` : ""}`, (f) => {
    const corpo = f.querySelector(".corpo"), erro = corpo.querySelector("#iErro");
    if (aberto) {
      corpo.querySelector("#iQtd").oninput = (e) => { st.qtd = e.target.value; };
      desenharUltimos(corpo);
      ligarSeletorProduto(corpo, "i", produtos, (p, cam) => contar(p, cam, corpo), () => contagemInventario(id, st));
      corpo.querySelector("#iConcluir").onclick = tentar(erro, async () => {
        const zerar = corpo.querySelector("#iZerar").checked;
        if (!confirm("Concluir? O estoque de cada produto contado passa a ser o contado" + (zerar ? " e os não contados ficam com zero." : "."))) return;
        const r = await post("/api/inventarios/concluir", { inventario_id: id, zerar_nao_contados: zerar });
        delete cache.produtos; fecharFolha(); avisar("Inventário concluído. " + (r.resumo || ""));
        if (abaAtual === "inventario") telaInventario();
      });
      corpo.querySelector("#iCancelar").onclick = tentar(erro, async () => {
        if (!confirm("Cancelar este inventário? As contagens são descartadas e o estoque não muda.")) return;
        await post("/api/inventarios/cancelar", { inventario_id: id });
        fecharFolha(); avisar("Inventário cancelado."); if (abaAtual === "inventario") telaInventario();
      });
    }
    if (corpo.querySelector("#iEstornar")) corpo.querySelector("#iEstornar").onclick = tentar(erro, async () => {
      if (!confirm("Estornar? O ajuste de estoque é desfeito e o inventário volta a ficar aberto para corrigir a contagem.")) return;
      await post("/api/inventarios/estornar", { inventario_id: id });
      delete cache.produtos; if (abaAtual === "inventario") telaInventario();
      contagemInventario(id);
    });
    corpo.querySelector("#iDif").onclick = tentar(erro, async () => {
      const r = await api(`/api/inventarios?id=${id}&diferencas=1&limite=0`);
      corpo.querySelector("#iDifLista").innerHTML = r.linhas.length ? '<div class="lista" style="margin-top:8px">' + r.linhas.map((l) =>
        `<div class="item"><div class="meio"><div class="titulo">${esc(l.descricao)}</div><div class="sub">sistema ${qtdBr(l.esperado)} · contado ${qtdBr(l.contado)}</div></div>
         <div class="lado num"><b style="color:${l.contado > l.esperado ? COR_OK : COR_ERRO}">${l.contado > l.esperado ? "+" : ""}${qtdBr(Math.round((l.contado - l.esperado) * 1000) / 1000)}</b></div></div>`).join("") + "</div>"
        + (r.total_linhas > r.linhas.length ? `<p class="mais">Mostrando ${r.linhas.length} de ${r.total_linhas}.</p>` : "")
        : '<p class="vazio">Nenhuma diferença entre o contado e o sistema.</p>';
    });
  });
}

/* ====================================================================================================== */
/* 4. Devolução / troca                                                                                    */
/* ====================================================================================================== */
async function telaDevolucao() { desta();
  let produtos = [];
  try { produtos = await obter("produtos", "/api/produtos?leve=1"); } catch (e) { falhou(e); return; }
  $("conteudo").innerHTML = `<p class="sub">Ache a venda pelo número ou pelo produto que o cliente trouxe. O estoque volta e o valor
      abate as parcelas em aberto; o que sobrar sai do caixa aberto (ou fica para devolver ao cliente).</p>
    <label class="campo" for="dVenda">Número da venda</label>
    <div class="linha-acoes"><input class="campo-ent num" id="dVenda" inputmode="numeric" style="flex:1">
      <button class="botao" id="dAbrir" style="width:auto;padding:0 18px">Abrir</button></div>
    <h2>Ou pelo produto</h2>${htmlSeletorProduto("d", "Produto devolvido")}<div id="dVendas"></div><div id="dAbertas"></div>
    <button class="botao sec" id="dFeitas" style="margin-top:14px">Ver as devoluções já feitas</button>`;
  $("dFeitas").onclick = () => devolucoesFeitas();
  devolucoesAbertas();
  $("dAbrir").onclick = () => { const n = parseInt($("dVenda").value, 10); if (n) fichaDevolucao(n); };
  $("dVenda").onkeydown = (e) => { if (e.key === "Enter") $("dAbrir").click(); };
  ligarSeletorProduto($("conteudo"), "d", produtos, async (p, daCamera) => {
    if (daCamera) fecharFolha();  // fecha a câmera e mostra as vendas aqui
    const caixa = $("dVendas");
    if (!caixa) return;
    caixa.innerHTML = '<p class="vazio">Procurando…</p>';
    try {
      const vendas = await api("/api/devolucoes/vendas-do-produto?produto_id=" + p.id);
      caixa.innerHTML = `<p class="sub">Vendas recentes com <b>${esc(p.descricao)}</b>:</p>` + (vendas.length ? '<div class="lista">' + vendas.map((v) =>
        `<button class="item" data-dv="${v.venda_id}"><div class="meio"><div class="titulo">Venda ${v.venda_id} · ${dataBr(v.data)}</div>
         <div class="sub">${esc(v.cliente || "consumidor")} · pode devolver ${qtdBr(v.disponivel)}</div></div><span aria-hidden="true">›</span></button>`).join("") + "</div>"
        : '<p class="vazio">Nenhuma venda com esse produto para devolver.</p>');
      caixa.querySelectorAll("[data-dv]").forEach((b) => b.onclick = () => fichaDevolucao(Number(b.dataset.dv)));
    } catch (e) { caixa.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}
async function devolucoesAbertas() {
  let abertas;
  try { abertas = (await api("/api/devolucoes/abertas")).abertas; } catch { return; }  // sem permissão de devolver: não mostra
  const caixa = $("dAbertas");
  if (!caixa) return;
  caixa.innerHTML = !abertas.length ? "" : `<h2>Guardadas para concluir</h2><div class="lista">${abertas.map((d) =>
    `<button class="item" data-da="${d.id}"><div class="meio"><div class="titulo">Venda ${d.venda_id} · ${esc(d.cliente || "consumidor")}</div>
     <div class="sub">${d.itens.map((i) => qtdBr(i.quantidade) + " × " + esc(i.descricao)).join(", ")}</div></div>
     <div class="lado num">${brl(d.valor)}</div></button>`).join("")}</div>`;
  caixa.querySelectorAll("[data-da]").forEach((b) => b.onclick = () => {
    const d = abertas.find((x) => x.id === Number(b.dataset.da));
    abrirFolha(`Devolução guardada da venda ${d.venda_id}`, `<div class="lista">${d.itens.map((i) => `<div class="item"><div class="meio">${qtdBr(i.quantidade)} × ${esc(i.descricao)}</div>
      <div class="lado num">${brl(i.total)}</div></div>`).join("")}</div>${d.motivo ? `<p class="sub">Motivo: ${esc(d.motivo)}</p>` : ""}
      <div class="erro" id="daErro" role="alert"></div><button class="botao" id="daOk">Concluir (${brl(d.valor)})</button>
      <button class="botao sec" id="daFora">Excluir</button>`, (f) => {
      f.querySelector("#daOk").onclick = tentar(f.querySelector("#daErro"), async () => {
        if (!confirm("Concluir a devolução? O estoque volta.")) return;
        const r = await post("/api/devolucoes/abertas/concluir", { devolucao_id: d.id, caixa_id: await caixaAbertoId() });
        delete cache.produtos;
        devolucaoFeita(r);
        devolucoesAbertas();
      });
      f.querySelector("#daFora").onclick = tentar(f.querySelector("#daErro"), async () => {
        if (!confirm("Excluir a devolução guardada?")) return;
        await post("/api/devolucoes/abertas/excluir", { devolucao_id: d.id });
        fecharFolha(); devolucoesAbertas();
      });
    });
  });
}
function devolucaoFeita(r) {
  abrirFolha("Devolução feita", `<div class="lista"><div class="item"><div class="meio">Valor devolvido</div><div class="lado num"><b>${brl(r.valor)}</b></div></div>
    ${r.abatido ? `<div class="item"><div class="meio">Abatido das parcelas</div><div class="lado num">${brl(r.abatido)}</div></div>` : ""}
    ${r.a_devolver ? `<div class="item"><div class="meio">Devolver ao cliente</div><div class="lado num"><b>${brl(r.a_devolver)}</b></div></div>` : ""}</div>
    <p class="sub">${r.saiu_do_caixa ? "O dinheiro devolvido saiu do caixa aberto (sangria)." : r.a_devolver ? "Sem caixa aberto: o valor não saiu do caixa." : ""}</p>
    <button class="botao" id="dFim">Fechar</button>`, (g) => { g.querySelector("#dFim").onclick = fecharFolha; });
}
async function fichaDevolucao(vendaId) {
  let itens;
  try { itens = await api("/api/devolucoes/itens?venda_id=" + vendaId); } catch (e) { avisar(e.message); return; }
  const chave = chaveUnica();
  abrirFolha(`Devolução da venda ${vendaId}`, `${itens.some((i) => i.disponivel > 0) ? "" : '<p class="vazio">Tudo desta venda já foi devolvido.</p>'}
    <div class="lista">${itens.map((i, n) => `<div class="item"><div class="meio"><div class="titulo">${esc(i.descricao)}</div>
      <div class="sub">vendido ${qtdBr(i.vendida)}${i.devolvida ? " · já voltou " + qtdBr(i.devolvida) : ""} · ${brl(i.preco)} cada</div></div>
      <input class="campo-ent num" style="width:5em" inputmode="decimal" data-dq="${n}" value="0" aria-label="Quantidade a devolver" ${i.disponivel > 0 ? "" : "disabled"}></div>`).join("")}</div>
    <label class="campo" for="dMotivo">Motivo</label><input class="campo-ent" id="dMotivo" maxlength="80" placeholder="Troca, defeito…">
    <div class="destaque" style="margin-top:12px;padding:12px 16px"><div class="rotulo">Valor da devolução</div><div class="valor num" id="dTotal">${brl(0)}</div></div>
    <div class="erro" id="dErro" role="alert"></div><button class="botao" id="dOk">Devolver</button>
    <button class="botao sec" id="dGuardar">Guardar para concluir depois</button>`, (f) => {
    const ler = () => [...f.querySelectorAll("[data-dq]")].map((e) => ({ i: itens[Number(e.dataset.dq)], q: numero(e.value) })).filter((x) => x.q > 0);
    f.querySelectorAll("[data-dq]").forEach((e) => e.oninput = () => {
      f.querySelector("#dTotal").textContent = brl(ler().reduce((t, x) => t + x.q * x.i.preco, 0));
    });
    const conferidos = () => {
      const escolhidos = ler();
      if (!escolhidos.length) throw new Error("Diga quanto volta de pelo menos um item.");
      const passou = escolhidos.find((x) => x.q > x.i.disponivel + 1e-9);
      if (passou) throw new Error(`${passou.i.descricao}: só dá para devolver ${qtdBr(passou.i.disponivel)}.`);
      return escolhidos.map((x) => ({ produto_id: x.i.produto_id, quantidade: x.q }));
    };
    f.querySelector("#dGuardar").onclick = tentar(f.querySelector("#dErro"), async () => {
      await post("/api/devolucoes/abertas", { venda_id: vendaId, itens: conferidos(), motivo: f.querySelector("#dMotivo").value.trim() || null });
      fecharFolha(); avisar("Devolução guardada."); devolucoesAbertas();
    });
    f.querySelector("#dOk").onclick = tentar(f.querySelector("#dErro"), async () => {
      const voltam = conferidos();
      if (!confirm("Confirmar a devolução? O estoque volta.")) return;
      const r = await post("/api/devolucoes", { venda_id: vendaId, itens: voltam,
        motivo: f.querySelector("#dMotivo").value.trim() || null, chave, caixa_id: await caixaAbertoId() });
      delete cache.produtos;
      devolucaoFeita(r);
    });
  });
}

/* ====================================================================================================== */
/* 5. Etiquetas de preço                                                                                   */
/* ====================================================================================================== */
const etiq = { itens: [], layout: localStorage.getItem("etqLayout") || "", colunas: localStorage.getItem("etqCol") || "3",
  linhas: localStorage.getItem("etqLin") || "8", comeco: "1" };
async function telaEtiquetas() { desta();
  let produtos, layouts = {};
  try { [produtos, layouts] = await Promise.all([obter("produtos", "/api/produtos?leve=1"), api("/api/layouts").catch(() => ({}))]); }
  catch (e) { falhou(e); return; }
  const guardar = () => {
    etiq.layout = $("eLay").value; etiq.colunas = $("eCol").value; etiq.linhas = $("eLin").value; etiq.comeco = $("eCom").value;
    localStorage.setItem("etqLayout", etiq.layout); localStorage.setItem("etqCol", etiq.colunas); localStorage.setItem("etqLin", etiq.linhas);
    $("conteudo").querySelectorAll("[data-eq]").forEach((e) => { etiq.itens[Number(e.dataset.eq)].qtd = Math.max(1, parseInt(e.value, 10) || 1); });
  };
  const url = () => `/api/etiquetas/pdf?ids=${etiq.itens.map((i) => i.id + ":" + i.qtd).join(",")}&colunas=${parseInt(etiq.colunas, 10) || 3}`
    + `&linhas=${parseInt(etiq.linhas, 10) || 8}&comeco=${parseInt(etiq.comeco, 10) || 1}${etiq.layout ? "&layout=" + encodeURIComponent(etiq.layout) : ""}`;
  const desenhar = () => {
    $("conteudo").innerHTML = `<p class="sub">Escolha os produtos (busca ou câmera) e quantas etiquetas de cada.</p>
      ${htmlSeletorProduto("e")}
      <div class="lista" style="margin-top:10px">${etiq.itens.map((i, n) => `<div class="item"><div class="meio"><div class="titulo">${esc(i.descricao)}</div>
        <div class="sub">${brl(i.preco)}</div></div><input class="campo-ent num" style="width:4.5em" inputmode="numeric" data-eq="${n}" value="${i.qtd}" aria-label="Quantas etiquetas">
        <button class="quadrado" data-etira="${n}" aria-label="Tirar">✕</button></div>`).join("") || '<p class="vazio">Nenhum produto escolhido.</p>'}</div>
      <label class="campo" for="eLay">Modelo</label><select class="campo-ent" id="eLay"><option value="">Simples (descrição e preço)</option>
        ${Object.keys(layouts).map((n) => `<option value="${esc(n)}" ${n === etiq.layout ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>
      <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px">
        <div><label class="campo" for="eCol">Colunas</label><input class="campo-ent num" id="eCol" inputmode="numeric" value="${esc(etiq.colunas)}"></div>
        <div><label class="campo" for="eLin">Linhas</label><input class="campo-ent num" id="eLin" inputmode="numeric" value="${esc(etiq.linhas)}"></div>
        <div><label class="campo" for="eCom">Começar na</label><input class="campo-ent num" id="eCom" inputmode="numeric" value="${esc(etiq.comeco)}"></div></div>
      <p class="sub">“Começar na” aproveita folha já usada: a 1ª etiqueta sai nessa posição.</p>
      <div class="erro" id="eErro" role="alert"></div>
      <button class="botao" id="eImp" ${etiq.itens.length ? "" : "disabled"}>Imprimir na impressora da loja</button>
      <button class="botao sec" id="ePdf" style="margin-top:8px" ${etiq.itens.length ? "" : "disabled"}>PDF / compartilhar</button>
      ${etiq.itens.length ? '<button class="botao sec" id="eLimpar" style="margin-top:8px">Limpar a lista</button>' : ""}`;
    ligarSeletorProduto($("conteudo"), "e", produtos, (p, cam) => {
      if (!cam) guardar();
      const ja = etiq.itens.find((i) => i.id === p.id);
      if (ja) ja.qtd += 1; else etiq.itens.push({ id: p.id, descricao: p.descricao, preco: p.preco_vigente ?? p.preco, qtd: 1 });
      if (cam) avisar("Etiqueta: " + p.descricao); else desenhar();
    }, () => { if (abaAtual === "etiquetas") desenhar(); });
    $("conteudo").querySelectorAll("[data-etira]").forEach((b) => b.onclick = () => { guardar(); etiq.itens.splice(Number(b.dataset.etira), 1); desenhar(); });
    $("eImp").onclick = () => { guardar(); imprimir(url(), "Etiquetas"); };
    $("ePdf").onclick = tentar($("eErro"), () => { guardar(); return baixar(url(), "etiquetas.pdf"); });
    if ($("eLimpar")) $("eLimpar").onclick = () => { etiq.itens = []; desenhar(); };
  };
  desenhar();
}

/* ====================================================================================================== */
/* 6. Boletos                                                                                              */
/* ====================================================================================================== */
let situacaoBoletos = "aberto";
async function telaBoletos() { desta();
  $("conteudo").innerHTML = `<div class="linha-acoes">${segmento("Situação", [["aberto", "Em aberto"], ["recebido", "Recebidos"], ["cancelado", "Cancelados"]], situacaoBoletos)}
      ${pode("financeiro:baixar") ? `<button class="quadrado" id="novoBol" aria-label="Gerar boleto">${ICONE_MAIS}</button>` : ""}</div>
    <div id="listaBol"><p class="vazio">Carregando…</p></div>`;
  $("conteudo").querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => { situacaoBoletos = b.dataset.seg; telaBoletos(); });
  if ($("novoBol")) $("novoBol").onclick = gerarBoletos;
  try {
    const lista = await api("/api/boletos?situacao=" + situacaoBoletos);
    const hoje = hojeIso();
    $("listaBol").innerHTML = lista.length ? '<div class="lista">' + lista.map((b) => `<button class="item" data-bol="${b.id}">
      <div class="meio"><div class="titulo">${esc(b.cliente.nome)} ${b.situacao === "aberto" && b.vencimento < hoje ? tag("vencido", COR_ERRO) : ""}</div>
      <div class="sub">Nº ${b.numero} · ${esc(b.cobranca)} · vence ${dataBr(b.vencimento)}${b.recebido_em ? " · recebido " + dataBr(b.recebido_em) : ""}</div></div>
      <div class="lado num"><b>${brl(b.valor)}</b></div></button>`).join("") + "</div>"
      : '<p class="vazio">Nenhum boleto.</p>';
    $("listaBol").querySelectorAll("[data-bol]").forEach((x) => x.onclick = () => verBoleto(lista.find((b) => String(b.id) === x.dataset.bol)));
  } catch (e) { $("listaBol").innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
}
function verBoleto(b) {
  const aberto = b.situacao === "aberto", baixa = pode("financeiro:baixar");
  abrirFolha(`Boleto nº ${b.numero}`, `<div class="lista">
      <div class="item"><div class="meio">Cliente</div><div class="lado">${esc(b.cliente.nome)}</div></div>
      <div class="item"><div class="meio">Vencimento</div><div class="lado">${dataBr(b.vencimento)}</div></div>
      <div class="item"><div class="meio">Valor</div><div class="lado num"><b>${brl(b.valor)}</b></div></div>
      <div class="item"><div class="meio">Situação</div><div class="lado">${esc(b.situacao)}${b.recebido_em ? " em " + dataBr(b.recebido_em) : ""}</div></div></div>
    <label class="campo">Linha digitável</label><div class="campo-ent" style="user-select:all;word-break:break-all;font-family:monospace">${esc(b.linha_digitavel)}</div>
    <button class="botao sec" id="bCopiar" style="margin-top:8px">Copiar linha digitável</button>
    <button class="botao" id="bPdf" style="margin-top:8px">Mandar o boleto (WhatsApp, e-mail…)</button>
    <button class="botao sec" id="bImp" style="margin-top:8px">Imprimir</button>
    ${aberto && baixa ? `<h2>Receber</h2><label class="campo" for="bValor">Valor recebido</label>
      <input class="campo-ent num" id="bValor" inputmode="decimal" value="${valorBr(b.valor)}">
      <label class="campo" for="bData">Data</label><input class="campo-ent" id="bData" type="date" value="${hojeIso()}">
      <button class="botao" id="bReceber" style="margin-top:8px">Receber boleto</button>
      <label class="campo" for="bVenc">Novo vencimento</label><input class="campo-ent" id="bVenc" type="date" value="${b.vencimento}"><button class="botao sec" id="bMudaVenc" style="margin-top:8px">Mudar o vencimento</button>
      <button class="botao sec" id="bCancelar" style="margin-top:8px;color:${COR_ERRO}">Cancelar boleto</button>` : ""}
    <div class="erro" id="bErro" role="alert"></div>`, (f) => {
    const erro = f.querySelector("#bErro");
    f.querySelector("#bCopiar").onclick = async () => {
      try { await navigator.clipboard.writeText(b.linha_digitavel); avisar("Linha digitável copiada."); } catch (e) { avisar("Toque e segure a linha para copiar."); }
    };
    f.querySelector("#bPdf").onclick = tentar(erro, () => baixar(`/api/boletos/pdf?ids=${b.id}`, `boleto-${b.numero}.pdf`));
    f.querySelector("#bImp").onclick = () => imprimir(`/api/boletos/pdf?ids=${b.id}`, `Boleto ${b.numero}`);
    const rec = f.querySelector("#bReceber");
    if (rec) rec.onclick = tentar(erro, async () => {
      const valor = numero(f.querySelector("#bValor").value);
      if (valor <= 0) throw new Error("Informe o valor recebido.");
      await post("/api/boletos/receber", { id: b.id, valor, data: f.querySelector("#bData").value || null });
      fecharFolha(); avisar("Boleto recebido."); if (abaAtual === "boletos") telaBoletos();
    });
    const mv = f.querySelector("#bMudaVenc");
    if (mv) mv.onclick = tentar(erro, async () => { await post("/api/boletos/vencimento", { id: b.id, vencimento: f.querySelector("#bVenc").value }); fecharFolha(); avisar("Vencimento mudado: mande o boleto de novo."); if (abaAtual === "boletos") telaBoletos(); });
    const can = f.querySelector("#bCancelar");
    if (can) can.onclick = tentar(erro, async () => {
      if (!confirm(`Cancelar o boleto nº ${b.numero}? A conta a receber continua em aberto.`)) return;
      await post("/api/boletos/cancelar", { id: b.id });
      fecharFolha(); avisar("Boleto cancelado."); if (abaAtual === "boletos") telaBoletos();
    });
  });
}
async function gerarBoletos() {
  let clientes, cobrancas;
  try { [clientes, cobrancas] = await Promise.all([obter("clientes", "/api/clientes?leve=1"), api("/api/boletos/cobrancas?ativas=1")]); }
  catch (e) { avisar(e.message); return; }
  if (!cobrancas.length) { avisar("Nenhuma cobrança bancária cadastrada. Cadastre no computador: Financeiro > Boletos > Cobranças."); return; }
  abrirFolha("Gerar boleto", `<label class="campo" for="gCli">Cliente</label>
    <div class="busca">${ICONE_BUSCA}<input id="gCli" type="search" list="gCliSug" placeholder="Nome do cliente" autocomplete="off"></div><datalist id="gCliSug"></datalist>
    <div id="gContas"></div>
    <label class="campo" for="gCob">Cobrança (banco)</label><select class="campo-ent" id="gCob">
      ${cobrancas.map((c) => `<option value="${c.id}">${esc(c.nome)}</option>`).join("")}</select>
    <div class="erro" id="gErro" role="alert"></div><button class="botao" id="gOk" style="margin-top:10px">Gerar boletos</button>`, (f) => {
    const busca = f.querySelector("#gCli");
    let contas = [];
    busca.oninput = async () => {
      const t = semAcento(busca.value.trim());
      f.querySelector("#gCliSug").innerHTML = t.length < 2 ? "" : clientes.filter((c) => semAcento(c.nome).includes(t) || semAcento(c.nome_usual).includes(t))
        .slice(0, 30).map((c) => `<option value="${esc(c.nome)}">${esc(c.documento || "")}</option>`).join("");
      const cli = clientes.find((c) => c.nome === busca.value.trim());
      if (!cli) return;
      const caixa = f.querySelector("#gContas");
      caixa.innerHTML = '<p class="vazio">Carregando as contas…</p>';
      try {
        contas = await api(`/api/contas/lista?tipo=receber&situacao=abertas&parte_id=${cli.id}`);
        caixa.innerHTML = contas.length ? `<h2>Contas em aberto</h2><div class="lista">${contas.map((c) => `<label class="item" style="cursor:pointer">
            <input type="checkbox" data-tit="${c.id}" checked style="width:22px;height:22px">
            <div class="meio"><div class="titulo">${c.origem_id ? "Venda " + c.origem_id + " · " : ""}parcela ${esc(c.parcela)}</div>
            <div class="sub">vence ${dataBr(c.vencimento)}</div></div><div class="lado num">${brl(c.saldo ?? c.valor - (c.pago || 0))}</div></label>`).join("")}</div>`
          : '<p class="vazio">Este cliente não tem contas a receber em aberto. Boleto é para venda a prazo.</p>';
      } catch (e) { caixa.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
    };
    f.querySelector("#gOk").onclick = tentar(f.querySelector("#gErro"), async () => {
      const titulos = [...f.querySelectorAll("[data-tit]:checked")].map((e) => Number(e.dataset.tit));
      if (!titulos.length) throw new Error("Escolha o cliente e as contas.");
      const feitos = await post("/api/boletos/emitir", { titulos, cobranca_id: Number(f.querySelector("#gCob").value) });
      const ids = feitos.map((b) => b.id).join(",");
      abrirFolha("Boletos gerados", `<p>${feitos.length} boleto(s): nº ${feitos.map((b) => b.numero).join(", ")}.</p>
        <div class="erro" id="gfErro" role="alert"></div>
        <button class="botao" id="gfPdf">Mandar os boletos (WhatsApp, e-mail…)</button>
        <button class="botao sec" id="gfImp" style="margin-top:8px">Imprimir</button>`, (g) => {
        g.querySelector("#gfPdf").onclick = tentar(g.querySelector("#gfErro"), () => baixar(`/api/boletos/pdf?ids=${ids}`, "boletos.pdf"));
        g.querySelector("#gfImp").onclick = () => imprimir(`/api/boletos/pdf?ids=${ids}`, "Boletos");
      });
      aoFecharFolha = () => { if (abaAtual === "boletos") telaBoletos(); };
    });
  });
}

/* ====================================================================================================== */
/* 7. Promoções                                                                                            */
/* ====================================================================================================== */
async function telaPromocoes() { desta();
  let lista, produtos;
  try { [lista, produtos] = await Promise.all([api("/api/promocoes"), obter("produtos", "/api/produtos?leve=1")]); } catch (e) { falhou(e); return; }
  const editar = pode("produtos:editar"), iguais = (id) => lista.filter((x) => x.id === id).length;
  const ordem = { vigente: 0, futura: 1, vencida: 2 };
  lista.sort((a, b) => ordem[a.situacao] - ordem[b.situacao]);
  $("conteudo").innerHTML = `${editar ? `<p class="sub">Para pôr um produto em promoção, busque ou leia o código:</p>${htmlSeletorProduto("p")}` : ""}
    <h2>Promoções (${lista.length})</h2>
    ${lista.length ? '<div class="lista">' + lista.map((p) => `<button class="item" data-promo="${p.promocao_id}"><div class="meio">
      <div class="titulo">${esc(p.descricao)} ${p.situacao === "vigente" ? tag("valendo", COR_OK) : p.situacao === "futura" ? tag("vai começar", COR_ALERTA) : tag("vencida")}</div>
      <div class="sub">${dataBr(p.promocao_inicio)} a ${dataBr(p.promocao_fim)} · de <s>${brl(p.preco)}</s>${p.tabela_id || iguais(p.id) > 1 ? ` · tabela ${esc(p.tabela)}` : ""}</div></div>
      <div class="lado num"><b>${brl(p.preco_promocao)}</b></div></button>`).join("") + "</div>" : '<p class="vazio">Nenhum produto em promoção.</p>'}`;
  if (editar) ligarSeletorProduto($("conteudo"), "p", produtos, (p) => fichaPromocao(p, null));
  $("conteudo").querySelectorAll("[data-promo]").forEach((b) => b.onclick = () => {
    const pr = lista.find((x) => String(x.promocao_id) === b.dataset.promo);
    fichaPromocao(produtos.find((x) => x.id === pr.id) || pr, pr);
  });
}
async function fichaPromocao(produto, promo) {  // promo null = nova (o produto pode ter várias: uma por tabela de preço e período)
  let tabelas = [], normal = null;
  try {
    const l = await api("/api/tabelas-preco?ativas=1"); normal = l.filter((t) => !t.ajuste_pct).sort((a, b) => a.id - b.id)[0] || null;
    if (l.some((t) => t !== normal)) tabelas = (await api("/api/produtos/detalhe?id=" + produto.id)).tabelas.filter((t) => !normal || t.id !== normal.id);
  } catch (e) { /* sem permissão para as tabelas: só o preço normal */ }
  const precoDe = (id) => (id ? (tabelas.find((t) => String(t.id) === String(id)) || {}).preco_tabela : produto.preco) || 0;
  const editar = pode("produtos:editar"), fim = new Date(); fim.setDate(fim.getDate() + 7);
  const fimIso = new Date(fim.getTime() - fim.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  abrirFolha(produto.descricao, `${tabelas.length ? seletor("prTab", "Tabela de preço", [["", normal ? normal.nome : "Preço normal"], ...tabelas.map((t) => [t.id, t.nome])], promo ? promo.tabela_id : "", editar ? "" : "disabled") : ""}
    <p class="sub">Preço sem promoção: <b id="prNormal">${brl(precoDe(promo && promo.tabela_id))}</b>${promo ? ` · promoção ${esc(promo.situacao)}` : ""}</p>
    <label class="campo" for="prPreco">Preço da promoção</label>
    <input class="campo-ent num grande" id="prPreco" inputmode="decimal" value="${promo ? valorBr(promo.preco_promocao) : ""}" ${editar ? "" : "disabled"}>
    <label class="campo" for="prDesc">ou desconto (%)</label><input class="campo-ent num" id="prDesc" inputmode="decimal" ${editar ? "" : "disabled"}>
    <div class="duas">
      <div><label class="campo" for="prIni">Começa</label><input class="campo-ent" id="prIni" type="date" value="${(promo && promo.promocao_inicio) || hojeIso()}" ${editar ? "" : "disabled"}></div>
      <div><label class="campo" for="prFim">Termina</label><input class="campo-ent" id="prFim" type="date" value="${(promo && promo.promocao_fim) || fimIso}" ${editar ? "" : "disabled"}></div></div>
    <div class="erro" id="prErro" role="alert"></div>
    ${editar ? `<button class="botao" id="prOk" style="margin-top:10px">Salvar promoção</button>
      ${promo ? `<button class="botao sec" id="prFimBtn" style="margin-top:8px;color:${COR_ERRO}">Encerrar promoção</button>` : ""}` : ""}`, (f) => {
    const preco = f.querySelector("#prPreco"), desc = f.querySelector("#prDesc");
    const tab = f.querySelector("#prTab"), tabela = () => (tab && tab.value ? Number(tab.value) : null);
    desc.oninput = () => { const d = numero(desc.value); if (d > 0 && d < 100) preco.value = valorBr(precoDe(tabela()) * (1 - d / 100)); };
    if (tab) tab.onchange = () => { f.querySelector("#prNormal").textContent = brl(precoDe(tabela())); desc.oninput(); };
    const ok = f.querySelector("#prOk"), erro = f.querySelector("#prErro");
    if (ok) ok.onclick = tentar(erro, async () => {
      const p = numero(preco.value);
      if (p <= 0) throw new Error("Informe o preço da promoção ou o desconto.");
      await post("/api/promocoes/produto", { produto_id: produto.id, promocao_id: promo ? promo.promocao_id : null, tabela_id: tabela(), preco: p, inicio: f.querySelector("#prIni").value, fim: f.querySelector("#prFim").value });
      delete cache.produtos; fecharFolha(); avisar("Promoção salva."); if (abaAtual === "promocoes") telaPromocoes();
    });
    const enc = f.querySelector("#prFimBtn");
    if (enc) enc.onclick = tentar(erro, async () => {
      if (!confirm("Encerrar a promoção? O produto volta ao preço normal.")) return;
      await post("/api/promocoes/encerrar", { promocao_ids: [promo.promocao_id] });
      delete cache.produtos; fecharFolha(); avisar("Promoção encerrada."); if (abaAtual === "promocoes") telaPromocoes();
    });
  });
}

/* ====================================================================================================== */
/* 8. Lembretes e Lista telefônica                                                                         */
/* ====================================================================================================== */
async function telaLembretes() {
  carregando();
  try {
    const l = await api("/api/lembretes");
    const conta = (c, tipo) => `<div class="item"><div class="meio"><div class="titulo">${esc(c.nome_parte || c.nome_usual || "—")}</div>
      <div class="sub">${c.vencimento < l.data ? "venceu" : "vence hoje"} ${dataBr(c.vencimento)}${c.origem_id ? " · " + (tipo === "receber" ? "venda " : "compra ") + c.origem_id : ""}</div></div>
      <div class="lado num"><b>${brl(c.saldo ?? c.total ?? (c.valor - (c.pago || 0)))}</b></div></div>`;
    const bloco = (titulo, itens, html) => `<h2>${titulo} (${itens.length})</h2>` + (itens.length ? '<div class="lista">' + itens.map(html).join("") + "</div>" : '<p class="vazio">Nada.</p>');
    $("conteudo").innerHTML = `<p class="sub">Hoje, ${dataBr(l.data)}: contas vencidas ou que vencem hoje e aniversariantes.</p>
      ${bloco("Aniversariantes", l.aniversarios, (a) => `<div class="item"><div class="meio"><div class="titulo">🎂 ${esc(a.nome)}</div>
        <div class="sub">${esc(a.nome_usual || "")}</div></div></div>`)}
      ${bloco("A receber", l.receber, (c) => conta(c, "receber"))}
      ${bloco("A pagar", l.pagar, (c) => conta(c, "pagar"))}
      <button class="botao sec" id="lemContas" style="margin-top:12px">Abrir contas a receber e a pagar</button>`;
    $("lemContas").onclick = () => irPara("contas");
  } catch (e) { falhou(e); }
}
async function telaTelefones() { desta();
  $("conteudo").innerHTML = `<div class="busca">${ICONE_BUSCA}<input id="buscaTel" type="search" placeholder="Nome, apelido ou número"></div><div id="listaTel"><p class="vazio">Carregando…</p></div>`;
  try {
    const lista = await obter("telefones", "/api/pessoas/telefones");
    const desenhar = () => {
      const t = semAcento($("buscaTel").value.trim()), d = t.replace(/\D/g, "");
      const achados = t ? lista.filter((p) => semAcento(p.nome).includes(t) || semAcento(p.nome_usual).includes(t) || (d && String(p.telefones).replace(/\D/g, "").includes(d))) : lista;
      $("listaTel").innerHTML = achados.length ? '<div class="lista">' + achados.slice(0, mostrar).map((p) => {
        const nums = String(p.telefones || "").split(/,|;/).map((x) => x.trim()).filter(Boolean);
        return `<div class="item"><div class="meio"><div class="titulo">${esc(p.nome)}</div>
          <div class="sub">${esc(p.tipo || "")}${p.nome_usual ? " · " + esc(p.nome_usual) : ""}<br>${nums.map(esc).join("<br>")}</div></div>
          ${linkFone(nums[0])}</div>`; }).join("") + "</div>"
        + verMais(achados.length)
        : '<p class="vazio">Ninguém encontrado.</p>';
    };
    $("buscaTel").oninput = desenhar;
    desenhar();
  } catch (e) { falhou(e); }
}

/* ====================================================================================================== */
/* 9. Cheques e cartões a receber                                                                          */
/* ====================================================================================================== */
let situacaoCheques = "pendentes";
const NOME_SITUACAO_CHEQUE = { carteira: "na carteira", depositado: "depositado", compensado: "compensado", devolvido: "devolvido" };
const PODE_CHEQUE = { carteira: ["depositado", "compensado", "devolvido"], depositado: ["compensado", "devolvido", "carteira"],
  compensado: ["devolvido", "carteira", "depositado"], devolvido: ["carteira"] };
const ACAO_CHEQUE = { depositado: "Depositar", compensado: "Compensado (baixar)", devolvido: "Voltou (devolvido)", carteira: "Voltar para a carteira" };
async function telaCheques() { desta();
  $("conteudo").innerHTML = `<div class="linha-acoes">${segmento("Situação", [["pendentes", "A compensar"], ["compensado", "Compensados"], ["devolvido", "Devolvidos"]], situacaoCheques)}
      ${pode("financeiro:baixar") ? `<button class="quadrado" id="novoCheq" aria-label="Novo cheque">${ICONE_MAIS}</button>` : ""}</div>
    <div id="listaCheq"><p class="vazio">Carregando…</p></div>`;
  $("conteudo").querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => { situacaoCheques = b.dataset.seg; telaCheques(); });
  if ($("novoCheq")) $("novoCheq").onclick = () => fichaCheque(null);
  try {
    const lista = await api("/api/cheques?situacao=" + situacaoCheques), hoje = hojeIso();
    const soma = lista.reduce((t, c) => t + Number(c.valor || 0), 0);
    $("listaCheq").innerHTML = lista.length ? `<p class="sub">${lista.length} cheque(s) · ${brl(soma)}</p><div class="lista">` + lista.map((c) => `<button class="item" data-cheq="${c.id}">
      <div class="meio"><div class="titulo">${esc(c.emitente || c.cliente || "Cheque " + c.numero)} ${["carteira", "depositado"].includes(c.situacao) && c.bom_para <= hoje ? tag("já pode depositar", COR_OK) : ""}</div>
      <div class="sub">nº ${esc(c.numero)} · bom para ${dataBr(c.bom_para)} · ${esc(NOME_SITUACAO_CHEQUE[c.situacao] || c.situacao)}</div></div>
      <div class="lado num"><b>${brl(c.valor)}</b></div></button>`).join("") + "</div>" : '<p class="vazio">Nenhum cheque.</p>';
    $("listaCheq").querySelectorAll("[data-cheq]").forEach((b) => b.onclick = () => fichaCheque(lista.find((c) => String(c.id) === b.dataset.cheq)));
  } catch (e) { $("listaCheq").innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
}
const CAMPOS_CHEQUE = [["valor", "Valor", "numero"], ["bom_para", "Bom para", "data"], ["emitente", "Emitente", "texto"],
  ["numero", "Número do cheque", "texto"], ["banco", "Banco", "texto"], ["agencia", "Agência", "texto"], ["conta", "Conta", "texto"],
  ["documento", "CPF/CNPJ do emitente", "texto"], ["observacoes", "Observações", "texto"]];
function fichaCheque(ch) {
  const baixa = pode("financeiro:baixar");
  if (!ch) {
    abrirFolha("Novo cheque", `${campos(CAMPOS_CHEQUE.map(([k, r, t]) => [k, r, t, k === "bom_para" ? hojeIso() : ""]))}
      <div class="erro" id="chErro" role="alert"></div><button class="botao" id="chOk">Guardar cheque</button>`, (f) => {
      f.querySelector("#chOk").onclick = tentar(f.querySelector("#chErro"), async () => {
        const d = lerCampos(f, CAMPOS_CHEQUE);
        if (!(d.valor > 0) || !d.numero) throw new Error("Informe o valor e o número do cheque.");
        await post("/api/cheques", d);
        fecharFolha(); avisar("Cheque guardado na carteira."); if (abaAtual === "cheques") telaCheques();
      });
    });
    return;
  }
  abrirFolha(`Cheque nº ${ch.numero}`, `<div class="lista">
      <div class="item"><div class="meio">Valor</div><div class="lado num"><b>${brl(ch.valor)}</b></div></div>
      <div class="item"><div class="meio">Bom para</div><div class="lado">${dataBr(ch.bom_para)}</div></div>
      <div class="item"><div class="meio">Emitente</div><div class="lado">${esc(ch.emitente || "—")}</div></div>
      <div class="item"><div class="meio">Banco / agência / conta</div><div class="lado">${esc([ch.banco, ch.agencia, ch.conta].filter(Boolean).join(" / ") || "—")}</div></div>
      ${ch.cliente ? `<div class="item"><div class="meio">Cliente</div><div class="lado">${esc(ch.cliente)}</div></div>` : ""}
      <div class="item"><div class="meio">Situação</div><div class="lado"><b>${esc(NOME_SITUACAO_CHEQUE[ch.situacao] || ch.situacao)}</b></div></div></div>
    ${baixa ? (PODE_CHEQUE[ch.situacao] || []).map((s) => `<button class="botao ${s === "compensado" ? "" : "sec"}" data-sit="${s}" style="margin-top:8px">${ACAO_CHEQUE[s]}</button>`).join("")
      + `<button class="botao sec" id="chExc" style="margin-top:8px;color:${COR_ERRO}">Excluir cheque</button>` : ""}
    <div class="erro" id="chErro" role="alert"></div>`, (f) => {
    const erro = f.querySelector("#chErro");
    f.querySelectorAll("[data-sit]").forEach((b) => b.onclick = tentar(erro, async () => {
      await post("/api/cheques/situacao", { id: ch.id, situacao: b.dataset.sit });
      fecharFolha(); avisar("Cheque: " + NOME_SITUACAO_CHEQUE[b.dataset.sit] + "."); if (abaAtual === "cheques") telaCheques();
    }));
    const exc = f.querySelector("#chExc");
    if (exc) exc.onclick = tentar(erro, async () => {
      if (!confirm("Excluir este cheque?")) return;
      await post("/api/cheques/excluir", { id: ch.id });
      fecharFolha(); avisar("Cheque excluído."); if (abaAtual === "cheques") telaCheques();
    });
  });
}
let mesCartoes = hojeIso().slice(0, 7);
async function telaCartoes() {
  carregando();
  try {
    const r = await api("/api/cartoes?mes=" + mesCartoes), baixa = pode("financeiro:baixar");
    const nomeForma = { credito: "Crédito", debito: "Débito", pix: "PIX" };
    const mudarMes = (n) => { const [a, m] = mesCartoes.split("-").map(Number); const d = new Date(a, m - 1 + n, 1);
      mesCartoes = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; telaCartoes(); };
    const [a, m] = r.mes.split("-");
    $("conteudo").innerHTML = `<div class="linha-acoes"><button class="quadrado" id="ctAnt" aria-label="Mês anterior">‹</button>
        <div style="flex:1;text-align:center;font-weight:700">${m}/${a}</div><button class="quadrado" id="ctProx" aria-label="Próximo mês">›</button></div>
      <div class="destaque" style="margin-top:10px"><div class="rotulo">A cair no mês (líquido)</div><div class="valor num">${brl(r.resumo.liquido)}</div>
        <div class="detalhe">recebido ${brl(r.resumo.recebido)} · falta ${brl(r.resumo.pendente)}${r.resumo.atrasado ? ` · <b>atrasado ${brl(r.resumo.atrasado)}</b>` : ""} · taxas ${brl(r.resumo.taxa)}</div></div>
      ${r.linhas.length ? '<div class="lista" style="margin-top:10px">' + r.linhas.map((l) => `<div class="item">
        <div class="meio"><div class="titulo">${esc(nomeForma[l.forma] || l.forma)} ${l.parcelas > 1 ? `${l.parcela}/${l.parcelas}` : ""} · ${esc(l.cliente)}
          ${l.recebido_em ? tag("recebido", COR_OK) : l.atrasado ? tag("atrasado", COR_ERRO) : ""}</div>
        <div class="sub">cai ${dataBr(l.previsto)} · venda ${l.venda_id} · bruto ${brl(l.bruto)}${l.comprovante ? ` · comprovante ${esc(l.comprovante)}` : ""}${l.autorizacao ? ` · autorização ${esc(l.autorizacao)}` : ""}</div></div>
        <div class="lado num"><b>${brl(l.liquido)}</b>${baixa ? `<br><button class="botao sec" data-ct="${l.id}" data-rec="${l.recebido_em ? 1 : 0}"
          style="width:auto;min-height:34px;padding:4px 10px;margin-top:4px">${l.recebido_em ? "Desfazer" : "Caiu"}</button>` : ""}</div></div>`).join("") + "</div>"
        : '<p class="vazio">Nenhum repasse de cartão neste mês.</p>'}
      <button class="botao sec" id="ctSem" style="margin-top:10px">Cartões sem bandeira escolhida</button>
      ${baixa && r.resumo.pendente > 0 ? '<button class="botao" id="ctTudo" style="margin-top:10px">Marcar até hoje como recebido</button>' : ""}`;
    $("ctSem").onclick = cartoesSemPlano;
    $("ctAnt").onclick = () => mudarMes(-1); $("ctProx").onclick = () => mudarMes(1);
    $("conteudo").querySelectorAll("[data-ct]").forEach((b) => b.onclick = async () => {
      try {
        await post(b.dataset.rec === "1" ? "/api/cartoes/desfazer" : "/api/cartoes/receber", { ids: [Number(b.dataset.ct)] });
        telaCartoes();
      } catch (e) { avisar(e.message); }
    });
    if ($("ctTudo")) $("ctTudo").onclick = async () => {
      if (!confirm("Marcar como recebidos todos os repasses deste mês previstos até hoje?")) return;
      try { const x = await post("/api/cartoes/receber", { mes: r.mes, ate: hojeIso() }); avisar(`${x.marcados} repasse(s) marcados.`); telaCartoes(); }
      catch (e) { avisar(e.message); }
    };
  } catch (e) { falhou(e); }
}

/* ---------- Bandeiras do cartão (taxa da operadora e dias para cair, por bandeira) ---------- */
async function folhaBandeiras() {
  let dados;
  try { dados = await api("/api/bandeiras"); } catch (e) { avisar(e.message); return; }
  const editar = pode("configuracoes:editar");
  const pct = (v) => String(Number(v || 0)).replace(".", ",");
  abrirFolha("Bandeiras do cartão", `<p class="sub">${dados.por_bandeira ? "A loja usa a taxa e o prazo de cada bandeira."
      : "Hoje a loja usa uma taxa só para todas. Para usar estas, ligue “Taxa e prazo diferentes para cada bandeira” nas configurações."}</p>
    <div class="lista">${dados.bandeiras.map((b) => `<button class="item" data-band="${b.id}"><div class="meio">
      <div class="titulo">${esc(b.nome)} ${b.ativo ? "" : tag("desativada", COR_ALERTA)}</div>
      <div class="sub">Débito ${pct(b.taxa_debito)}% · cai em ${b.dias_debito} dia(s)<br>Crédito ${pct(b.taxa_credito)}% · cai em ${b.dias_credito} dia(s)</div></div>
      <span aria-hidden="true">›</span></button>`).join("") || '<p class="vazio">Nenhuma bandeira cadastrada.</p>'}</div>
    ${editar ? '<button class="botao" id="bandNova" style="margin-top:12px">Nova bandeira</button>' : ""}`, (f) => {
    f.querySelectorAll("[data-band]").forEach((b) => b.onclick = () => fichaBandeira(dados.bandeiras.find((x) => x.id === Number(b.dataset.band))));
    const n = f.querySelector("#bandNova"); if (n) n.onclick = () => fichaBandeira(null);
  });
}
function fichaBandeira(b) {
  const editar = pode("configuracoes:editar");
  const v = (k, padrao) => b ? String(b[k]).replace(".", ",") : padrao;
  const campo = (k, rot, val, modo) => `<label class="campo" for="bd_${k}">${rot}</label>
    <input class="campo-ent" id="bd_${k}" inputmode="${modo}" value="${esc(val)}" ${editar ? "" : "disabled"}>`;
  abrirFolha(b ? b.nome : "Nova bandeira", `${campo("nome", "Nome (ex.: Visa)", b ? b.nome : "", "text")}
    ${campo("taxa_debito", "Taxa da operadora no débito (%)", v("taxa_debito", "0"), "decimal")}
    ${campo("dias_debito", "Dias para o débito cair na conta", v("dias_debito", "1"), "numeric")}
    ${campo("taxa_credito", "Taxa da operadora no crédito (%)", v("taxa_credito", "0"), "decimal")}
    ${campo("dias_credito", "Dias para o crédito cair na conta", v("dias_credito", "30"), "numeric")}
    <label class="marca-check" style="margin:12px 0"><input type="checkbox" id="bd_ativo" ${!b || b.ativo ? "checked" : ""} ${editar ? "" : "disabled"}> Ativa (aparece na hora de vender)</label>
    <div class="erro" id="bdErro" role="alert"></div>
    ${editar ? `<button class="botao" id="bdOk">Salvar</button>${b && !b.vendas ? '<button class="botao sec" id="bdExcluir" style="margin-top:8px">Excluir</button>' : ""}` : ""}`, (f) => {
    const ok = f.querySelector("#bdOk");
    if (ok) ok.onclick = tentar(f.querySelector("#bdErro"), async () => {
      const corpo = { nome: f.querySelector("#bd_nome").value.trim(), ativo: f.querySelector("#bd_ativo").checked ? "1" : "0" };
      for (const k of ["taxa_debito", "dias_debito", "taxa_credito", "dias_credito"]) corpo[k] = f.querySelector("#bd_" + k).value.trim();
      if (b) corpo.id = b.id;
      await post("/api/bandeiras", corpo);
      avisar("Bandeira salva."); folhaBandeiras();
    });
    const ex = f.querySelector("#bdExcluir");
    if (ex) ex.onclick = tentar(f.querySelector("#bdErro"), async () => {
      if (!confirm(`Excluir a bandeira ${b.nome}?`)) return;
      await post("/api/bandeiras/excluir", { id: b.id }); avisar("Bandeira excluída."); folhaBandeiras();
    });
  });
}

/* ---------- Importar a nota (XML da NF-e) ou a lista/planilha do fornecedor ---------- */
const MOSTRAR_IMPORT = 150;
const numImp = (v) => (typeof v === "number" ? v : numero(v));  // número do servidor já vem certo; o digitado usa vírgula
function lerBase64(arq) {
  return new Promise((ok, falha) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",")[1] || "");
    r.onerror = () => falha(new Error("não deu para ler o arquivo"));
    r.readAsDataURL(arq);
  });
}
async function importarCompra(arq) {
  if (arq.size > 3 * 1024 * 1024) { avisar("Arquivo grande demais (máximo 3 MB)."); return; }
  avisar("Lendo " + arq.name + "…");
  let r;
  try { r = await post("/api/compras/importar/ler", { nome: arq.name, conteudo: await lerBase64(arq) }); }
  catch (e) { avisar(e.message); return; }
  conferirImportacao(r);
}
async function conferirImportacao(r) {
  let produtos, fornecedores;
  try { [produtos, fornecedores] = await Promise.all([obter("produtos", "/api/produtos?leve=1"), obter("fornecedores", "/api/fornecedores?leve=1")]); }
  catch (e) { avisar(e.message); return; }
  const rotulo = (p) => `${p.codigo} · ${p.descricao}`;
  const porRotulo = new Map(produtos.map((p) => [rotulo(p), p]));
  const podeCadastrar = pode("produtos:editar");
  const itens = r.linhas.map((ln) => ({ ...ln, escolhido: ln.produto ? rotulo(ln.produto) : "", conversao: 1, margem: "" }));
  for (const it of itens) for (const s of it.sugestoes || []) if (!porRotulo.has(rotulo(s))) porRotulo.set(rotulo(s), s);
  // os que o programa não teve certeza vêm primeiro, com a pergunta
  itens.sort((a, b) => (a.escolhido ? 1 : 0) - (b.escolhido ? 1 : 0));
  let mostrar = MOSTRAR_IMPORT;
  const custoUn = (it) => (numImp(it.custo) * numImp(it.quantidade) - numImp(it.desconto || 0)) / (numImp(it.quantidade) * (numImp(it.conversao) || 1) || 1);
  const total = () => itens.reduce((t, it) => t + arredondar(numImp(it.custo) * numImp(it.quantidade)) - numImp(it.desconto || 0), 0);
  abrirFolha("Conferir a mercadoria", "", (f) => {
    const corpo = f.querySelector(".corpo");
    const forn = r.fornecedor_achado;
    corpo.innerHTML = `${r.ja_importada ? `<p class="erro">Esta nota já foi importada (compra ${r.ja_importada}). Salvar de novo não repete a entrada.</p>` : ""}
      <p class="sub">${r.tipo === "nfe" ? `Nota ${esc(r.numero)} de ${dataBr(r.emissao)} · total ${brl(r.total_nota)}` : r.tipo === "foto" ? "Lista lida da foto" : "Lista importada"} ·
        ${r.linhas.length} item(ns): ${r.achados} achado(s) no estoque${r.perguntas ? `, ${r.perguntas} para você dizer qual é` : ""}.</p>
      <label class="campo" for="iForn">Fornecedor</label><select class="campo-ent" id="iForn">
        <option value="">Sem fornecedor</option>
        ${!forn && r.fornecedor && r.fornecedor.nome ? `<option value="novo" selected>Cadastrar: ${esc(r.fornecedor.nome)}</option>` : ""}
        ${fornecedores.map((x) => `<option value="${x.id}" ${forn && forn.id === x.id ? "selected" : ""}>${esc(x.nome)}</option>`).join("")}</select>
      ${r.tipo === "nfe" ? "" : '<label class="campo" for="iDoc">Nº da nota (se tiver)</label><input class="campo-ent" id="iDoc">'}
      ${pode("produtos:editar") ? `<div class="destaque" style="padding:12px 16px;margin-top:12px"><div class="rotulo">Preço de venda pela margem (opcional)</div>
        <div style="display:flex;gap:8px;align-items:center;margin-top:6px"><input class="campo-ent num" id="iMargem" inputmode="decimal" placeholder="ex.: 40" style="flex:1">
        <span>% em cima do custo</span></div><button class="botao sec" id="iAplicar" style="margin-top:8px">Pôr esta margem em todos</button>
        <div style="margin-top:6px;font-size:.9em">Vazio = não muda o preço. Dá para mudar item por item abaixo.</div></div>` : ""}
      <datalist id="iProds">${produtos.map((p) => `<option value="${esc(rotulo(p))}">`).join("")}</datalist>
      <div id="iItens" style="margin-top:12px"></div>
      <div class="destaque" style="margin-top:12px"><div class="rotulo">Total da mercadoria</div><div class="valor" id="iTotal"></div></div>
      <label class="campo" for="iForma">Pagamento</label><select class="campo-ent" id="iForma">
        ${FORMAS_PAGAR_COMPRA.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select>
      <label class="campo" for="iParc">Parcelas (contas a pagar)</label><input class="campo-ent num" id="iParc" inputmode="numeric" value="1">
      <div class="erro" id="iErro" role="alert"></div>
      <button class="botao" id="iSalvar" style="margin-top:10px">Dar entrada no estoque</button>`;
    const lista = corpo.querySelector("#iItens");
    const precoNovo = (it) => it.margem === "" ? "" : brl(Math.round(custoUn(it) * (1 + numImp(it.margem) / 100) * 100) / 100);
    const linhaPreco = (it, p) => {
      if (!precoNovo(it)) return p ? "Preço hoje " + brl(p.preco) : "";
      const novo = Math.round(custoUn(it) * (1 + numImp(it.margem) / 100) * 100) / 100;
      const baixa = p && novo < numImp(p.preco) - 0.004;
      return (p ? "Preço hoje " + brl(p.preco) + " → " : "Preço ") + `<b style="${baixa ? "color:var(--erro)" : ""}">novo ${brl(novo)}${baixa ? " (mais barato que hoje!)" : ""}</b>`;
    };
    const desenhar = () => {
      const faltam = itens.filter((it) => !it.escolhido).length;
      lista.innerHTML = (faltam ? `<p class="aviso-caixa"><b>${faltam} item(ns) para você dizer qual é.</b> Toque no produto certo, busque outro ou marque que é produto novo.</p>` : "")
        + '<div class="lista">' + itens.slice(0, mostrar).map((it, n) => {
        const novo = it.escolhido === "novo", p = novo ? null : porRotulo.get(it.escolhido);
        const outraUnid = it.unidade && it.unidade !== "UN" && (!p || it.unidade !== (p.unidade || "UN"));
        const pergunta = !it.escolhido;
        return `<div class="item" style="display:block;${pergunta ? "border-left:4px solid var(--alerta)" : ""}">
          <div class="titulo">${esc(it.descricao || it.codigo_fornecedor || "Item " + (n + 1))}</div>
          <div class="sub">${it.codigo_barras ? "barras " + esc(it.codigo_barras) + " · " : ""}${it.codigo_fornecedor ? "cód. " + esc(it.codigo_fornecedor) + " · " : ""}
            ${qtdBr(it.quantidade)} ${esc(it.unidade || "")}${numImp(it.custo) ? " × " + brl(it.custo) : ""}${it.desconto ? " − desc. " + brl(it.desconto) : ""}</div>
          ${pergunta ? `<div style="margin-top:8px;font-weight:600">Esse produto é qual?</div>
            ${(it.sugestoes || []).map((s) => `<button class="botao sec" data-isug="${n}" data-rot="${esc(rotulo(s))}" style="margin-top:6px;text-align:left;justify-content:flex-start">
              ${esc(s.descricao)} <span class="sub">· ${Math.round(s.semelhanca * 100)}% parecido</span></button>`).join("")
              || '<div class="sub">Não achei nenhum parecido no estoque.</div>'}`
          : `<div style="margin-top:6px">${novo ? tag("produto novo: será cadastrado", COR_ALERTA) : tag(it.achado_por && it.produto && it.escolhido === rotulo(it.produto) ? it.achado_por : "escolhido", COR_OK)}
             <b>${novo ? esc(it.descricao) : esc(p ? p.descricao : it.escolhido)}</b>
             <button class="botao sec" data-itroca="${n}" style="width:auto;min-height:32px;padding:4px 10px;margin-left:6px">Trocar</button></div>`}
          ${pergunta ? `<input class="campo-ent" id="iP${n}" data-ip="${n}" list="iProds" placeholder="Buscar outro produto" style="margin-top:6px">
            ${podeCadastrar ? `<button class="botao sec" data-inovo="${n}" style="margin-top:6px">É produto novo (cadastrar)</button>` : ""}` : ""}
          ${pergunta ? "" : `<div style="display:flex;gap:8px;margin-top:6px">
            ${outraUnid ? `<label style="flex:1">Cada ${esc(it.unidade)} tem<input class="campo-ent num" data-iconv="${n}" inputmode="decimal" value="${it.conversao}"></label>` : ""}
            ${pode("produtos:editar") ? `<label style="flex:1">Margem %<input class="campo-ent num" data-imarg="${n}" inputmode="decimal" value="${esc(it.margem)}"></label>` : ""}
          </div>
          <div class="sub" data-iprec="${n}">${linhaPreco(it, p)}</div>`}</div>`;
      }).join("") + "</div>" + (itens.length > mostrar ? `<button class="botao sec" id="iMais" style="margin-top:8px">Mostrar mais ${Math.min(MOSTRAR_IMPORT, itens.length - mostrar)} item(ns)</button>` : "");
      lista.querySelectorAll("[data-isug]").forEach((b) => b.onclick = () => { itens[b.dataset.isug].escolhido = b.dataset.rot; desenhar(); });
      lista.querySelectorAll("[data-inovo]").forEach((b) => b.onclick = () => { itens[b.dataset.inovo].escolhido = "novo"; desenhar(); });
      lista.querySelectorAll("[data-itroca]").forEach((b) => b.onclick = () => { itens[b.dataset.itroca].escolhido = ""; desenhar(); });
      lista.querySelectorAll("[data-ip]").forEach((i) => i.onchange = () => { if (porRotulo.has(i.value.trim())) { itens[i.dataset.ip].escolhido = i.value.trim(); desenhar(); } });
      lista.querySelectorAll("[data-iconv]").forEach((i) => i.oninput = () => { itens[i.dataset.iconv].conversao = numImp(i.value) || 1; atualizarLinha(i.dataset.iconv); });
      lista.querySelectorAll("[data-imarg]").forEach((i) => i.oninput = () => { itens[i.dataset.imarg].margem = i.value.trim(); atualizarLinha(i.dataset.imarg); });
      const mais = lista.querySelector("#iMais"); if (mais) mais.onclick = () => { mostrar += MOSTRAR_IMPORT; desenhar(); };
      corpo.querySelector("#iTotal").textContent = brl(total());
    };
    const atualizarLinha = (n) => {
      const it = itens[n], p = porRotulo.get(it.escolhido), el = lista.querySelector(`[data-iprec="${n}"]`);
      if (el) el.innerHTML = linhaPreco(it, p);
    };
    const ap = corpo.querySelector("#iAplicar");
    if (ap) ap.onclick = () => { const m = corpo.querySelector("#iMargem").value.trim(); itens.forEach((it) => { it.margem = m; }); desenhar(); };
    const forma = corpo.querySelector("#iForma"), parc = corpo.querySelector("#iParc");
    forma.onchange = () => { parc.disabled = forma.value !== "crediario"; if (parc.disabled) parc.value = "1"; };
    desenhar();
    corpo.querySelector("#iSalvar").onclick = tentar(corpo.querySelector("#iErro"), async () => {
      const falta = itens.findIndex((it) => !it.escolhido);
      if (falta >= 0) { desenhar(); throw new Error(`falta dizer qual é o produto de ${itens.filter((it) => !it.escolhido).length} item(ns) (estão em cima, em laranja)`); }
      const novos = itens.filter((it) => it.escolhido === "novo").length;
      if (novos && !confirm(`${novos} produto(s) novo(s) serão cadastrados. Continuar?`)) return;
      const baixam = itens.filter((it) => { const p = porRotulo.get(it.escolhido); return p && it.margem !== "" && Math.round(custoUn(it) * (1 + numImp(it.margem) / 100) * 100) / 100 < numImp(p.preco) - 0.004; }).length;
      if (baixam && !confirm(`Atenção: o preço de ${baixam} produto(s) vai ficar MAIS BARATO que o de hoje. Continuar assim?`)) return;
      const fv = corpo.querySelector("#iForn").value;
      const cabecalho = { chave: r.chave || "", numero: r.numero || (corpo.querySelector("#iDoc") ? corpo.querySelector("#iDoc").value.trim() : ""), emissao: r.emissao || "" };
      if (fv === "novo") cabecalho.criar_fornecedor = r.fornecedor; else if (fv) cabecalho.fornecedor_id = Number(fv);
      const corpoGravar = { cabecalho, parcelas: Math.max(1, parseInt(parc.value, 10) || 1), chave: r.chave ? "" : chaveUnica(),
        itens: itens.map((it) => {
          const p = it.escolhido === "novo" ? null : porRotulo.get(it.escolhido);
          return { ...(p ? { produto_id: p.id } : { novo: { descricao: it.descricao || it.codigo_fornecedor, codigo_barras: it.codigo_barras, unidade: it.unidade, ncm: it.ncm } }),
            codigo_fornecedor: it.codigo_fornecedor, quantidade: it.quantidade, custo: it.custo, desconto: it.desconto || 0,
            conversao: it.conversao, margem: it.margem === "" ? null : numImp(it.margem) };
        }) };
      if (forma.value !== "crediario") {
        corpoGravar.pagamentos = [{ forma: forma.value, valor: Math.round(total() * 100) / 100, parcelas: 1, origem: forma.value === "dinheiro" ? "caixa" : "" }];
        corpoGravar.caixa_id = await caixaAbertoId();
      }
      const g = await post("/api/compras/importar/gravar", corpoGravar);
      delete cache.produtos; delete cache.fornecedores;
      fecharFolha();
      avisar(`Entrada feita: compra ${g.compra_id}` + (g.novos ? `, ${g.novos} produto(s) novo(s)` : "") + (g.precos ? `, ${g.precos} preço(s) mudado(s)` : "") + ".");
      if (abaAtual === "compras") telaCompras(); else irPara("compras");
    });
  });
}

/* ---------- Foto da lista: o celular lê o texto (Tesseract, sem internet depois da 1ª vez; a foto não sai do aparelho) ---------- */
let ocrPronto = null;
function carregarOcr() {
  if (!ocrPronto) ocrPronto = new Promise((ok, falha) => {
    if (window.Tesseract) { ok(); return; }
    const s = document.createElement("script");
    s.src = "ocr/tesseract.min.js"; s.onload = ok; s.onerror = () => { ocrPronto = null; falha(new Error("não deu para abrir o leitor de foto (sem internet?)")); };
    document.head.appendChild(s);
  });
  return ocrPronto;
}
function prepararFoto(arq) {
  // diminui a foto (celular tira 12 MP) e passa para cinza com contraste: lê mais rápido e erra menos
  return new Promise((ok, falha) => {
    const img = new Image(), url = URL.createObjectURL(arq);
    img.onload = () => {
      const escala = Math.min(1, 2200 / Math.max(img.width, img.height));
      const c = document.createElement("canvas"); c.width = Math.round(img.width * escala); c.height = Math.round(img.height * escala);
      const ctx = c.getContext("2d"); ctx.filter = "grayscale(1) contrast(1.4)"; ctx.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url); c.toBlob((b) => (b ? ok(b) : falha(new Error("foto inválida"))), "image/png");
    };
    img.onerror = () => { URL.revokeObjectURL(url); falha(new Error("não deu para abrir a foto")); };
    img.src = url;
  });
}
async function lerFotosLista(fotos) {
  abrirFolha("Lendo a foto da lista", `<p class="sub" id="ocrMsg">Preparando o leitor… Na primeira vez ele baixa uns 10 MB; depois fica guardado no celular.</p>
    <div style="height:10px;background:var(--linha);border-radius:6px;overflow:hidden;margin-top:10px"><div id="ocrBarra" style="height:100%;width:0;background:var(--marca);transition:width .3s"></div></div>`, async (f) => {
    const msg = f.querySelector("#ocrMsg"), barra = f.querySelector("#ocrBarra");
    let worker;
    try {
      await carregarOcr();
      let atual = 0;
      worker = await Tesseract.createWorker("por", 1, {
        workerPath: "ocr/worker.min.js", corePath: "ocr/", langPath: "ocr", workerBlobURL: false,
        logger: (m) => {
          if (m.status === "recognizing text") { msg.textContent = `Lendo a foto ${atual + 1} de ${fotos.length}…`; barra.style.width = Math.round(((atual + m.progress) / fotos.length) * 100) + "%"; }
          else if (/loading|initializ/.test(m.status)) msg.textContent = "Preparando o leitor…";
        } });
      const textos = [];
      for (; atual < fotos.length; atual++) textos.push((await worker.recognize(await prepararFoto(fotos[atual]))).data.text);
      await worker.terminate(); worker = null;
      const texto = textos.join("\n").replace(/\n\s*\n/g, "\n").trim();
      if (!f.isConnected) return;
      corrigirTextoLido(texto);
    } catch (e) {
      if (worker) worker.terminate().catch(() => {});
      msg.innerHTML = `<span class="erro">${esc(e.message || String(e))}</span>`;
    }
  });
}
function corrigirTextoLido(texto) {
  abrirFolha("Texto lido da foto", `<p class="sub">Confira: cada produto numa linha, com a quantidade e o valor. Corrija o que o leitor errou
      (ex.: “O” no lugar de “0”). Linhas de total, data e cabeçalho são puladas sozinhas.</p>
    <textarea class="campo-ent" id="ocrTexto" rows="14" style="width:100%;font-family:monospace;font-size:14px;white-space:pre">${esc(texto)}</textarea>
    <div class="erro" id="ocrErro" role="alert"></div>
    <button class="botao" id="ocrOk" style="margin-top:10px">Continuar: achar os produtos</button>`, (f) => {
    f.querySelector("#ocrOk").onclick = tentar(f.querySelector("#ocrErro"), async () => {
      const r = await post("/api/compras/importar/ler", { texto: f.querySelector("#ocrTexto").value });
      conferirImportacao(r);
    });
  });
}
