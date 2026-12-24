/* Ramo da loja (mercado, roupa, oficina, salão…): os campos a mais em produto, cliente e venda. Quem manda é o servidor (opensac_core/ramos.py).
   Sem ramo escolhido, RAMO.campos é vazio e nenhuma tela muda. */
"use strict";
let RAMO = { ramo: "", nome: "", servicos: false, campos: [] };
const ONDE_CAMPO = { venda: "Na venda", produto: "No produto", cliente: "No cliente" };
const TIPO_CAMPO = { texto: "Texto", numero: "Número", data: "Data", sim_nao: "Sim ou não", lista: "Lista para escolher" };
async function carregarRamo() {
  if (demo || !pode("produtos:ver")) { RAMO = { ramo: "", nome: "", servicos: false, campos: [] }; return; }
  try { RAMO = await api("/api/ramo"); } catch (e) { /* servidor antigo: sem ramo */ }
}
const camposRamo = (onde) => RAMO.campos.filter((c) => c.onde === onde && c.ativo);

/* ---------- os campos dentro das fichas ---------- */
function htmlCamposRamo(onde, valores = {}) {
  return camposRamo(onde).map((c) => {
    const v = valores[c.id] ?? "", id = "rx_" + c.id, rotulo = `<label class="campo" for="${id}">${esc(c.nome)}</label>`;
    if (c.tipo === "sim_nao") return `<label class="marca-check"><input type="checkbox" id="${id}" data-extra="${c.id}" ${v === "1" ? "checked" : ""}> ${esc(c.nome)}</label>`;
    if (c.tipo === "lista") {
      const op = c.opcoes.split(";"); if (v && !op.includes(v)) op.push(v);
      return `${rotulo}<select class="campo-ent" id="${id}" data-extra="${c.id}"><option value=""></option>${op.map((o) => `<option ${o === v ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
    }
    return `${rotulo}<input class="campo-ent${c.tipo === "numero" ? " num" : ""}" id="${id}" data-extra="${c.id}" maxlength="200" autocomplete="off"
      ${c.tipo === "data" ? 'type="date"' : c.tipo === "numero" ? 'inputmode="decimal"' : ""} value="${esc(c.tipo === "numero" ? String(v).replace(".", ",") : v)}">`;
  }).join("");
}
function lerCamposRamo(raiz) {
  const r = {};
  raiz.querySelectorAll("[data-extra]").forEach((c) => { r[c.dataset.extra] = c.type === "checkbox" ? (c.checked ? "1" : "") : c.value.trim(); });
  return r;
}
const valoresRamo = async (onde, id) => (id && camposRamo(onde).length ? (await api(`/api/ramo/valores?onde=${onde}&id=${id}`)).valores : {});
const textoCampo = (c, v) => (c.tipo === "data" ? dataBr(v) : c.tipo === "sim_nao" ? "Sim" : c.tipo === "numero" ? String(v).replace(".", ",") : v);
// a venda já feita: mostra o que foi preenchido e deixa completar (a garantia, a situação do conserto…)
async function dadosDaVenda(raiz, id) {
  if (!raiz || !camposRamo("venda").length) return;
  let valores; try { valores = await valoresRamo("venda", id); } catch (e) { return; }
  const cheios = camposRamo("venda").filter((c) => valores[c.id]);
  raiz.innerHTML = `<h2>${esc(RAMO.nome || "Dados da venda")}</h2>${cheios.length ? `<div class="lista">${cheios.map((c) =>
    `<div class="item"><div class="meio"><div class="sub">${esc(c.nome)}</div><div class="titulo">${esc(textoCampo(c, valores[c.id]))}</div></div></div>`).join("")}</div>` : '<p class="sub">Nada preenchido.</p>'}
    ${pode("vendas:criar") ? '<button class="botao sec" id="rxMudar" style="margin:8px 0">Preencher ou mudar</button>' : ""}`;
  const b = raiz.querySelector("#rxMudar");
  if (b) b.onclick = () => {
    raiz.innerHTML = htmlCamposRamo("venda", valores) + '<div class="erro" id="rxErro" role="alert"></div><button class="botao" id="rxSalvar">Salvar</button>';
    raiz.querySelector("#rxSalvar").onclick = tentar(raiz.querySelector("#rxErro"), async () => {
      await post("/api/ramo/valores", { onde: "venda", id: Number(id), extras: lerCamposRamo(raiz) }); avisar("Salvo."); dadosDaVenda(raiz, id);
    });
  };
}

/* ---------- a tela ---------- */
async function telaRamo() {
  carregando();
  try {
    const d = await api("/api/ramo?tudo=1"), edita = pode("configuracoes:editar");
    RAMO = d;
    const abertos = d.pedidos.filter((p) => !p.feito);
    $("conteudo").innerHTML = `
      <div class="destaque"><div class="rotulo">Ramo da loja</div><div class="valor" style="font-size:26px">${esc(d.nome || "Nenhum")}</div>
        <div class="detalhe">${d.ramo ? "" : "Sem ramo, o OpenSAC fica como sempre foi."}</div></div>
      ${edita ? `<button class="botao" id="rmEscolher" style="margin-top:10px">${d.ramo ? "Trocar de ramo" : "Escolher o ramo"}</button>` : ""}
      ${d.ramo || d.campos.length ? Object.entries(ONDE_CAMPO).map(([onde, titulo]) => `<h2>${titulo}</h2><div class="lista">${d.campos.filter((c) => c.onde === onde).map((c) => `
        <button class="item" data-campo="${c.id}" ${edita ? "" : "disabled"}><div class="meio"><div class="titulo">${esc(c.nome)}</div>
          <div class="sub">${TIPO_CAMPO[c.tipo]}${c.impresso ? ", sai impresso" : ""}</div></div>${c.ativo ? "" : '<span class="tag alerta">desligado</span>'}</button>`).join("") || '<p class="vazio">Nenhum campo.</p>'}</div>`).join("") : ""}
      ${edita && (d.ramo || d.campos.length) ? '<button class="botao sec" id="rmNovo" style="margin-top:10px">Adicionar um campo</button><div class="duas" style="margin-top:8px"><button class="botao sec" id="rmGrupo">Adicionar grupo</button><button class="botao sec" id="rmUnidade">Adicionar unidade</button></div>' : ""}
      <h2>Faltou alguma coisa?</h2><p class="sub">O que não der para adicionar aqui, conte em suas palavras. Fica anotado e dá para mandar a quem cuida do OpenSAC.</p>
      <button class="botao sec" id="rmPedir">Pedir o que falta</button>
      ${abertos.length ? `<div class="lista" style="margin-top:8px">${abertos.map((p) => `<div class="item"><div class="meio"><div class="titulo">${esc(p.texto)}</div>
        <div class="sub">${dataBr(p.quando.slice(0, 10))}${p.usuario ? ", " + esc(p.usuario) : ""}</div></div>${edita ? `<button class="botao sec" data-feito="${p.id}" style="width:auto;padding:0 12px">Resolvido</button>` : ""}</div>`).join("")}</div>
        <button class="botao sec" id="rmMandar" style="margin-top:8px">Mandar os pedidos</button>` : ""}
      <div class="erro" id="rmErro" role="alert"></div>`;
    const clique = (id, f) => { if ($(id)) $(id).onclick = f; }, erro = $("rmErro");
    clique("rmEscolher", () => escolherRamo(d));
    clique("rmNovo", () => fichaCampo(null));
    $("conteudo").querySelectorAll("[data-campo]").forEach((b) => b.onclick = () => fichaCampo(d.campos.find((c) => String(c.id) === b.dataset.campo)));
    clique("rmGrupo", tentar(erro, async () => { const nome = (prompt("Nome do grupo de produtos:") || "").trim(); if (!nome) return; await post("/api/classificacoes", { tipo: "grupo", nome }); delete cache.grupos; avisar("Grupo adicionado."); }));
    clique("rmUnidade", tentar(erro, async () => {
      const u = (prompt(`Unidades de hoje: ${d.unidades.join(", ")}\n\nSigla da nova (até 6 letras ou números):`) || "").trim(); if (!u) return;
      await post("/api/produtos/unidades", { sigla: u }); delete cache.preferencias; await carregarEu(); avisar("Unidade adicionada."); telaRamo();
    }));
    clique("rmPedir", tentar(erro, async () => { const texto = (prompt("O que falta para a sua loja?") || "").trim(); if (!texto) return; await post("/api/ramo/pedir", { texto }); avisar("Anotado."); telaRamo(); }));
    clique("rmMandar", async () => {
      const texto = `OpenSAC, pedidos da loja (${d.nome || "sem ramo"}):\n` + abertos.map((p) => "- " + p.texto).join("\n");
      if (navigator.share) { try { await navigator.share({ text: texto }); } catch (e) { /* desistiu */ } } else window.open("https://wa.me/?text=" + encodeURIComponent(texto), "_blank", "noopener");
    });
    $("conteudo").querySelectorAll("[data-feito]").forEach((b) => b.onclick = tentar(erro, async () => { await post("/api/ramo/pedir/feito", { id: Number(b.dataset.feito) }); telaRamo(); }));
  } catch (e) { falhou(e); }
}
// depois = o que fazer ao terminar; pular = o que fazer no "Agora não" (os primeiros passos seguem para a próxima pergunta)
async function escolherRamo(d, depois = telaRamo, pular = null) {
  d = d || await api("/api/ramo?tudo=1");
  abrirFolha("Qual é o ramo da loja?", `<p class="sub">Já vem com os campos, grupos e unidades de cada comércio. Dá para mudar tudo depois.</p>
    <div class="lista">${d.ramos.map((r) => `<button class="item" data-ramo="${r.codigo}"><div class="meio"><div class="titulo">${esc(r.nome)}</div>
      <div class="sub">${esc(r.campos.map((c) => c.nome).slice(0, 4).join(", ")) || "Você monta do seu jeito"}</div></div>${r.codigo === d.ramo ? '<span class="tag">atual</span>' : '<span aria-hidden="true">›</span>'}</button>`).join("")}</div>
    <button class="botao sec" id="rmNenhum" style="margin-top:10px">${d.ramo ? "Ficar sem ramo" : "Agora não"}</button><div class="erro" id="mErro" role="alert"></div>`, (f) => {
    f.querySelectorAll("[data-ramo]").forEach((b) => b.onclick = () => conferirRamo(d.ramos.find((r) => r.codigo === b.dataset.ramo), depois));
    f.querySelector("#rmNenhum").onclick = tentar(f.querySelector("#mErro"), async () => {
      if (!d.ramo) { fecharFolha(); if (pular) pular(); return; }
      if (!confirm("Ficar sem ramo? Os campos dele somem das telas. O que já foi preenchido continua guardado.")) return;
      await post("/api/ramo", { ramo: "" }); await carregarRamo(); fecharFolha(); depois();
    });
  });
}
function conferirRamo(r, depois) {
  const marcas = (nome, lista, rotulo = (x) => x) => (lista.length ? `<h2>${nome[1]}</h2><div class="lista" style="padding:2px 14px 6px">${lista.map((x, i) =>
    `<label class="marca-check" style="color:var(--tinta);margin:10px 0"><input type="checkbox" checked data-${nome[0]}="${i}"> <span>${esc(rotulo(x))}</span></label>`).join("")}</div>` : "");
  abrirFolha(r.nome, `<p class="sub">${r.codigo === "outro" ? "Dê um nome ao ramo. Depois adicione os campos que a loja usa." : "Desmarque o que não usa."}</p>
    ${r.codigo === "outro" ? '<label class="campo" for="rmNome">Nome do ramo</label><input class="campo-ent" id="rmNome" maxlength="40" placeholder="Floricultura, papelaria…">' : ""}
    ${Object.entries(ONDE_CAMPO).map(([onde, t]) => marcas(["campo", "Campos: " + t.toLowerCase()], r.campos.filter((c) => c.onde === onde), (c) => c.nome).replaceAll("data-campo=\"", `data-campo="${onde}:`)).join("")}
    ${marcas(["grupo", "Grupos de produto"], r.grupos)}${marcas(["unidade", "Unidades"], r.unidades)}
    ${r.servicos ? '<p class="sub">Neste ramo, o produto pode ser marcado como serviço: vende sem precisar de estoque.</p>' : ""}
    <div class="erro" id="mErro" role="alert"></div><button class="botao" id="rmUsar">Usar este ramo</button>`, (f) => {
    const ligados = (n) => [...f.querySelectorAll(`[data-${n}]:checked`)].map((c) => c.dataset[n]);
    f.querySelector("#rmUsar").onclick = tentar(f.querySelector("#mErro"), async () => {
      const campos = ligados("campo").map((x) => { const [onde, i] = x.split(":"); return [onde, r.campos.filter((c) => c.onde === onde)[i].nome]; });
      await post("/api/ramo", { ramo: r.codigo, nome: r.codigo === "outro" ? f.querySelector("#rmNome").value : "", campos, grupos: ligados("grupo").map((i) => r.grupos[i]), unidades: ligados("unidade").map((i) => r.unidades[i]) });
      delete cache.preferencias; delete cache.grupos; await carregarEu(); fecharFolha(); avisar("Pronto: " + (RAMO.nome || r.nome) + "."); depois();
    });
  });
}
function fichaCampo(c) {
  const v = c || { onde: "venda", tipo: "texto", impresso: 1, ativo: 1 }, op = (o, a) => Object.entries(o).map(([k, r]) => `<option value="${k}" ${k === a ? "selected" : ""}>${r}</option>`).join("");
  abrirFolha(c ? c.nome : "Novo campo", `<label class="campo" for="cxNome">Nome</label><input class="campo-ent" id="cxNome" maxlength="40" value="${esc(v.nome || "")}" placeholder="Placa, tamanho, mesa…">
    <label class="campo" for="cxOnde">Onde aparece</label><select class="campo-ent" id="cxOnde">${op(ONDE_CAMPO, v.onde)}</select>
    <label class="campo" for="cxTipo">O que se escreve</label><select class="campo-ent" id="cxTipo">${op(TIPO_CAMPO, v.tipo)}</select>
    <div id="cxLista"><label class="campo" for="cxOpcoes">Opções, separadas por ponto e vírgula</label><input class="campo-ent" id="cxOpcoes" maxlength="500" value="${esc(v.opcoes || "")}" placeholder="Pequeno;Médio;Grande"></div>
    <label class="marca-check"><input type="checkbox" id="cxImp" ${v.impresso ? "checked" : ""}> Sai impresso no pedido</label>
    ${c ? `<label class="marca-check"><input type="checkbox" id="cxAtivo" ${v.ativo ? "checked" : ""}> Aparece nas telas</label>` : ""}
    <div class="erro" id="mErro" role="alert"></div><button class="botao" id="cxSalvar">${c ? "Salvar" : "Adicionar"}</button>
    ${c ? '<button class="botao sec" id="cxExcluir" style="margin-top:8px;color:var(--erro)">Excluir campo</button>' : ""}`, (f) => {
    const g = (x) => f.querySelector(x), erro = g("#mErro"), fim = async (t) => { await carregarRamo(); fecharFolha(); avisar(t); telaRamo(); };
    const ver = () => { g("#cxLista").hidden = g("#cxTipo").value !== "lista"; g("#cxImp").parentElement.hidden = g("#cxOnde").value === "cliente"; };
    g("#cxTipo").onchange = g("#cxOnde").onchange = ver; ver();
    g("#cxSalvar").onclick = tentar(erro, async () => {
      await post("/api/ramo/campos", { id: c ? c.id : null, nome: g("#cxNome").value, onde: g("#cxOnde").value, tipo: g("#cxTipo").value, opcoes: g("#cxOpcoes").value,
        impresso: g("#cxImp").checked && g("#cxOnde").value !== "cliente", ativo: c ? g("#cxAtivo").checked : true });
      await fim(c ? "Campo salvo." : "Campo adicionado.");
    });
    if (c) g("#cxExcluir").onclick = tentar(erro, async () => { if (!confirm(`Excluir o campo ${c.nome}?`)) return; await post("/api/ramo/campos/excluir", { id: c.id }); await fim("Campo excluído."); });
  });
}
