/* Ferramentas do app: o que ficava só no programa do computador. Alterar vários produtos, parados, zerar estoque, importar de planilha,
   recibo/promissória/duplicata, pedidos em lote e romaneio, juro em lote, extrato do banco (OFX), administradoras, bancos/UF/NCM,
   logo, Tecnobyte, senha do backup, códigos e consulta SQL. As regras são as do servidor; aqui só tem tela. */
"use strict";

const FERRAMENTAS = [
  ["Produtos", [["lote", "Alterar vários produtos", "Reajustar preços, margem ou comissão de uma vez", "produtos:editar"],
    ["parados", "Produtos parados", "Sem estoque e sem movimento: ver e desativar", "produtos:editar"],
    ["barras", "Criar códigos de barras", "Para quem está sem nenhum", "produtos:editar"],
    ["zerar", "Zerar estoque", "De um grupo, de um fabricante ou de todos", "produtos:estoque"],
    ["importar", "Importar de planilha", "Produtos ou pessoas de um arquivo CSV ou texto", "produtos:editar|clientes:editar"]]],
  ["Vendedores", [["clivend", "Clientes de cada vendedor", "Ligar vários clientes a um vendedor", "clientes:editar"],
    ["prodvend", "Produtos de cada vendedor", "O que cada vendedor pode vender", "clientes:editar"],
    ["portatil", "Arquivo para o OpenSAC Portátil", "Clientes e produtos para o notebook do vendedor", "vendedores:editar"],
    ["volta", "Receber pedidos do Portátil", "Os pedidos viram vendas para concluir", "vendas:criar"], ["importadas", "Vendas que vieram do Portátil", "Consultar", "vendas:ver"]]],
  ["Documentos", [["recibo", "Recibo", "Avulso, com os dados que você digitar", "vendas:criar"], ["promissoria", "Nota promissória", "Avulsa", "vendas:criar"],
    ["duplicata", "Duplicata", "Avulsa", "vendas:criar"], ["pedidos", "Vários pedidos num PDF", "As vendas de um período, uma atrás da outra", "vendas:ver"],
    ["romaneio", "Romaneio de carga e entrega", "O que carregar e onde entregar", "vendas:ver"]]],
  ["Financeiro", [["juro", "Mudar o juro de várias contas", "A receber ou a pagar, por pessoa e vencimento", "financeiro:baixar"],
    ["ofx", "Importar extrato do banco", "Arquivo OFX que o banco fornece", "financeiro:baixar"],
    ["adm", "Administradoras de cartão", "Cielo, Stone, PagSeguro…", "configuracoes:editar"]]],
  ["Sistema", [["codigos", "Bancos, estados e NCM", "Consultar e completar as listas", "produtos:ver"], ["logo", "Logo da empresa", "Aparece no programa e nos impressos", "configuracoes:editar"],
    ["tecnobyte", "Trabalhar junto com o Tecnobyte", "Endereço do banco e testar a ligação", "configuracoes:editar"],
    ["senhabk", "Senha do backup", "Protege as cópias com senha", "configuracoes:editar"],
    ["geradores", "Ajustar a contagem dos códigos", "Quando um cadastro reclama de código repetido", "diagnostico:corrigir"],
    ["sql", "Consulta SQL", "Só leitura, para quem entende de banco de dados", "usuarios:gerenciar"]]]];
const COM_TECNOBYTE = ["recibo", "promissoria", "duplicata", "pedidos", "romaneio", "logo", "tecnobyte", "senhabk"];  // o que não grava nos dados da loja
const podeUma = (p) => p.split("|").some(pode);
const ferramentaLiberada = (i) => !(semServidor() && ["tecnobyte", "senhabk"].includes(i[0])) && (eu.tecnobyte ? COM_TECNOBYTE.includes(i[0]) && podeUma(i[3].replace("vendas:criar", "vendas:ver")) : podeUma(i[3]));
const marca = (id, texto, ligado = false) => `<label class="marca-check"><input type="checkbox" id="${id}" ${ligado ? "checked" : ""}> ${texto}</label>`;
const botao = (id, texto, sec = false, extra = "") => `<button class="botao${sec ? " sec" : ""}" id="${id}" style="margin-top:10px${extra}">${texto}</button>`;
const umDe = (produtos, campo) => [["", "Todos"], ...[...new Set(produtos.map((p) => (p[campo] || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt-BR")).map((g) => [g, g])];
const listaProdutos = () => obter("produtos", "/api/produtos"), somenteLoja = "No modo de teste isto só funciona com o servidor da loja.";

function telaFerramentas() {
  const F = { lote: loteProdutos, parados: produtosParados, barras: criarBarras, zerar: zerarEstoque, importar: importarPlanilha, clivend: clientesDoVendedor, prodvend: produtosDoVendedor, portatil: exportarPortatil, volta: importarPortatil, importadas: vendasImportadas,
    recibo: () => avulso("recibo"), promissoria: () => avulso("promissoria"), duplicata: () => avulso("duplicata"), pedidos: () => vendasEmLote("pedidos"), romaneio: () => vendasEmLote("romaneio"),
    juro: juroEmLote, ofx: importarOfx, adm: administradoras, codigos: codigosOficiais, logo: logoEmpresa, tecnobyte: ligarTecnobyte, senhabk: senhaBackup, geradores: ajustarGeradores, sql: consultaSql };
  $("conteudo").innerHTML = FERRAMENTAS.map(([titulo, itens]) => { const l = itens.filter(ferramentaLiberada);
    return l.length ? `<h2>${titulo}</h2>${lista(l.map(([k, t, s]) => item(t, s, "", `data-fer="${k}"`)), "")}` : ""; }).join("") || '<p class="vazio">Seu usuário não tem permissão para estas ferramentas.</p>';
  $("conteudo").querySelectorAll("[data-fer]").forEach((b) => b.onclick = () => F[b.dataset.fer]());
}
// folha que busca algo antes de montar; o erro aparece no lugar do conteúdo
function folhaCom(titulo, buscar, montar) {
  abrirFolha(titulo, '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo"), g = (x) => corpo.querySelector(x);
    try { const d = await buscar(); montar(corpo, g, d, (fn) => tentar(g("#mErro"), fn)); } catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}
async function baixarPost(caminho, corpo, nome) {  // PDF feito com dados digitados
  if (demo) throw new Error(somenteLoja);
  const r = await pedirLoja(caminho, { method: "POST", body: JSON.stringify(corpo), headers: { "Content-Type": "application/json", Authorization: "Bearer " + token } });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).erro || "Erro " + r.status);
  await entregarArquivo(await r.blob(), nome);
}
const lerTexto = async (arq) => { const b = await arq.arrayBuffer(); try { return new TextDecoder("utf-8", { fatal: true }).decode(b); } catch (_) { return new TextDecoder("windows-1252").decode(b); } };

/* ---------- Produtos ---------- */
function loteProdutos() {
  folhaCom("Alterar vários produtos", listaProdutos, (corpo, g, ps, faz) => {
    const ALVOS = { precos: [["venda", "Preço de venda"], ["custo", "Custo"], ["ambos", "Os dois"]], margem: [["margem", "Margem (sobre a venda)"], ["markup", "Markup (sobre o custo)"]] };
    corpo.innerHTML = `${seletor("lpAcao", "O que alterar", [["precos", "Reajustar preços em %"], ["margem", "Refazer o preço pela margem"], ["comissao", "Comissão"]])}
      <div id="lpAlvoCaixa"></div>${entrada("lpValor", "Percentual (negativo baixa o preço)", "", "num")}
      ${dois(seletor("lpGrupo", "Grupo", umDe(ps, "grupo")), seletor("lpFab", "Fabricante", umDe(ps, "fabricante")))}<div id="lpContem" hidden>${entrada("lpTexto", "Só com este texto no nome", "")}</div>
      <p class="sub" id="lpQuantos"></p>${erroHtml}${botao("lpOk", "Alterar")}`;
    const acao = () => g("#lpAcao").value;
    const conta = () => ps.filter((p) => (!g("#lpGrupo").value || (p.grupo || "") === g("#lpGrupo").value) && (!g("#lpFab").value || (p.fabricante || "") === g("#lpFab").value)
      && (acao() !== "comissao" || semAcento(p.descricao).includes(semAcento(g("#lpTexto").value.trim())))).length;
    const pintar = () => { g("#lpQuantos").textContent = `${conta()} produto(s) entram nesta alteração.`; };
    const trocar = () => { const a = ALVOS[acao()]; g("#lpAlvoCaixa").innerHTML = a ? seletor("lpAlvo", "Em", a) : ""; g("#lpContem").hidden = acao() !== "comissao"; pintar(); };
    g("#lpAcao").onchange = trocar; ["#lpGrupo", "#lpFab"].forEach((x) => { g(x).onchange = pintar; }); g("#lpTexto").oninput = pintar; trocar();
    g("#lpOk").onclick = faz(async () => {
      if (!g("#lpValor").value.trim()) throw new Error("Digite o percentual.");
      if (!confirm(`Alterar ${conta()} produto(s)? Não tem como desfazer sozinho.`)) return;
      const r = await post("/api/produtos/lote", { acao: acao(), alvo: g("#lpAlvo") ? g("#lpAlvo").value : "", valor: numero(g("#lpValor").value), grupo: g("#lpGrupo").value, fabricante: g("#lpFab").value,
        contem: acao() === "comissao" ? g("#lpTexto").value.trim() : "" });
      delete cache.produtos; fecharFolha(); avisar(`${r.produtos} produto(s) alterado(s).`);
    });
  });
}
function produtosParados() {
  abrirFolha("Produtos parados", `<p class="sub">Produtos ativos, sem estoque e sem movimento. Desativar tira da venda, mas não apaga.</p>
    ${seletor("ppFiltro", "Mostrar", [["recente", "Sem movimento nos últimos dias"], ["antiga", "Já vendeu, mas parou"], ["nunca", "Nunca teve movimento"]])}${entrada("ppDias", "Quantos dias sem movimento", "365", "num")}
    ${botao("ppVer", "Procurar", true)}${erroHtml}<div id="ppLista"></div>`, (f) => {
    const g = (x) => f.querySelector(x);
    let l = [], marcados = new Set();
    const pintar = () => {
      g("#ppLista").innerHTML = `${l.length ? botao("ppOk", `Desativar ${marcados.size} produto(s)`) + `<h2>${l.length} produto(s)</h2>` : ""}${lista(l.slice(0, mostrar).map((p) =>
        `<label class="item"><input type="checkbox" data-pp="${p.id}" ${marcados.has(p.id) ? "checked" : ""}><div class="meio"><div class="titulo">${esc(p.descricao)}</div><div class="sub">código ${esc(p.codigo)} · ${p.ultima ? "último movimento " + dataBr(p.ultima) : "nunca teve movimento"}</div></div></label>`), "Nenhum produto parado.")}${verMais(l.length)}`;
      g("#ppLista").querySelectorAll("[data-pp]").forEach((c) => c.onchange = () => { const i = Number(c.dataset.pp); if (c.checked) marcados.add(i); else marcados.delete(i); g("#ppOk").textContent = `Desativar ${marcados.size} produto(s)`; });
      const mais = g("[data-vermais]"); if (mais) mais.onclick = (e) => { e.stopPropagation(); mostrar *= 5; pintar(); };
      if (g("#ppOk")) g("#ppOk").onclick = tentar(g("#mErro"), async () => {
        if (!marcados.size) throw new Error("Marque pelo menos um produto.");
        if (!confirm(`Desativar ${marcados.size} produto(s)?`)) return;
        const r = await post("/api/produtos/desativar", { produtos: [...marcados] }); delete cache.produtos; avisar(`${r.produtos} produto(s) desativado(s).`); buscar();
      });
    };
    const buscar = tentar(g("#mErro"), async () => {
      l = await api(`/api/produtos/parados?filtro=${g("#ppFiltro").value}&dias=${Math.round(numero(g("#ppDias").value)) || 365}`); marcados = new Set(l.map((p) => p.id)); mostrar = MOSTRAR; pintar();
    });
    g("#ppVer").onclick = buscar;
  });
}
function criarBarras() {
  folhaCom("Criar códigos de barras", listaProdutos, (corpo, g, ps, faz) => {
    const sem = ps.filter((p) => !p.codigo_barras).length;
    corpo.innerHTML = `<p><b>${sem}</b> produto(s) sem código de barras.</p><p class="sub">Cada um ganha um código interno de 13 números, só da sua loja. Depois é imprimir em Etiquetas de preço. Quem já tem código não muda.</p>${erroHtml}${sem ? botao("cbOk", "Criar os códigos") : ""}`;
    if (sem) g("#cbOk").onclick = faz(async () => { const r = await post("/api/produtos/criar-codigos-barras", {}); delete cache.produtos; fecharFolha(); avisar(`${r.produtos} código(s) criado(s).`); });
  });
}
function zerarEstoque() {
  folhaCom("Zerar estoque", listaProdutos, (corpo, g, ps, faz) => {
    corpo.innerHTML = `<p class="sub">O estoque fica em zero. Cada mudança fica guardada em Alteração manual de estoque.</p>${seletor("zeGrupo", "Grupo", umDe(ps, "grupo").map((x, i) => (i ? x : ["", "—"])))}
      ${seletor("zeFab", "Fabricante", umDe(ps, "fabricante").map((x, i) => (i ? x : ["", "—"])))}${marca("zeTudo", "Todos os produtos da loja")}${erroHtml}${botao("zeOk", "Zerar", false, ";background:var(--erro)")}`;
    g("#zeOk").onclick = faz(async () => {
      const tudo = g("#zeTudo").checked, grupo = g("#zeGrupo").value, fabricante = g("#zeFab").value;
      if (!tudo && !grupo && !fabricante) throw new Error("Escolha um grupo ou um fabricante, ou marque todos os produtos.");
      if (!confirm(tudo ? "Zerar o estoque de TODOS os produtos da loja?" : `Zerar o estoque de ${[grupo, fabricante].filter(Boolean).join(" / ")}?`)) return;
      const r = await post("/api/produtos/zerar-estoque", { grupo, fabricante, tudo }); delete cache.produtos; fecharFolha(); avisar(`Estoque zerado em ${r.produtos} produto(s).`);
    });
  });
}
function importarPlanilha() {
  abrirFolha("Importar de planilha", `<p class="sub">No Excel, use “Salvar como” e escolha <b>CSV (separado por ponto e vírgula)</b>. A primeira linha pode ter os nomes das colunas: código, descrição, preço, custo, unidade…</p>
    ${seletor("ipTipo", "O que tem no arquivo", [["produtos", "Produtos"], ["pessoas", "Pessoas (clientes, fornecedores…)"]])}
    <label class="campo" for="ipArq">Arquivo</label><input class="campo-ent" id="ipArq" type="file" accept=".csv,.txt,.tsv,text/csv,text/plain">${erroHtml}<div id="ipPrevia"></div>`, (f) => {
    const g = (x) => f.querySelector(x);
    const ver = tentar(g("#mErro"), async () => {
      const arq = g("#ipArq").files[0]; g("#ipPrevia").innerHTML = "";
      if (!arq) return;
      const texto = await lerTexto(arq), tipo = g("#ipTipo").value, r = await post("/api/importar-texto", { tipo, texto });
      const cols = r.colunas.filter((c) => r.linhas.some((l) => l[c.campo] !== undefined && l[c.campo] !== null && l[c.campo] !== "")).slice(0, 8);
      g("#ipPrevia").innerHTML = `<h2>${r.total} linha(s): ${r.novos} nova(s), ${r.total - r.novos} já existe(m)</h2><div class="rolagem" tabindex="0"><table class="tabela"><thead><tr><th></th>${cols.map((c) => `<th>${esc(c.rotulo)}</th>`).join("")}</tr></thead>
        <tbody>${r.linhas.slice(0, 20).map((l) => `<tr><td>${esc(l._situacao)}</td>${cols.map((c) => `<td>${esc(l[c.campo])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
        ${marca("ipAtu", "Atualizar também os que já existem")}${botao("ipOk", "Importar")}`;
      g("#ipOk").onclick = tentar(g("#mErro"), async () => {
        const x = await post("/api/importar-texto", { tipo, texto, gravar: true, atualizar: g("#ipAtu").checked });
        delete cache.produtos; delete cache.clientes; delete cache.fornecedores;
        g("#ipPrevia").innerHTML = `<p><b>Pronto.</b> ${x.criados} novo(s), ${x.atualizados} atualizado(s), ${x.pulados} já existia(m).</p>${x.erros.length ? `<h2>Não entraram: ${x.erros.length}</h2>${lista(x.erros.map((e) => item(esc(e), "", "", "", "div")), "")}` : ""}`;
      });
    });
    g("#ipArq").onchange = ver; g("#ipTipo").onchange = ver;
  });
}

/* ---------- Vendedores: marcar clientes ou produtos ---------- */
function marcarPara(titulo, sub, buscar, salvar) {  // buscar(vendedor) -> [{id, nome, sub, marcado}]
  folhaCom(titulo, () => obter("vendedores", "/api/vendedores"), (corpo, g, vs, faz) => {
    corpo.innerHTML = `<p class="sub">${sub}</p>${seletor("mvVend", "Vendedor", [["", "Escolha…"], ...vs.map((v) => [v.id, v.nome])])}${erroHtml}<div id="mvLista" hidden>
      <div class="busca" style="margin-top:10px">${ICONE_BUSCA}<input id="mvBusca" type="search" placeholder="Buscar"></div>${botao("mvOk", "Salvar")}<div id="mvItens"></div></div>`;
    let l = [], antes = new Set(), agora = new Set();
    const pintar = () => {
      const q = semAcento(g("#mvBusca").value.trim()), a = l.filter((x) => !q || semAcento(x.nome).includes(q) || semAcento(x.sub).includes(q));
      g("#mvItens").innerHTML = `<h2>${agora.size} marcado(s)</h2>${lista(a.slice(0, mostrar).map((x) => `<label class="item"><input type="checkbox" data-mv="${x.id}" ${agora.has(x.id) ? "checked" : ""}><div class="meio"><div class="titulo">${esc(x.nome)}</div><div class="sub">${esc(x.sub)}</div></div></label>`), "Nada encontrado.")}${verMais(a.length)}`;
      g("#mvItens").querySelectorAll("[data-mv]").forEach((c) => c.onchange = () => { const i = Number(c.dataset.mv); if (c.checked) agora.add(i); else agora.delete(i); g("#mvItens h2").textContent = `${agora.size} marcado(s)`; });
      const mais = g("[data-vermais]"); if (mais) mais.onclick = (e) => { e.stopPropagation(); mostrar *= 5; pintar(); };
    };
    const abrir = faz(async () => {
      const v = Number(g("#mvVend").value); g("#mvLista").hidden = !v; if (!v) return;
      l = await buscar(v); antes = new Set(l.filter((x) => x.marcado).map((x) => x.id)); agora = new Set(antes); mostrar = MOSTRAR; pintar();
    });
    g("#mvVend").onchange = abrir; g("#mvBusca").oninput = () => { mostrar = MOSTRAR; pintar(); };
    g("#mvOk").onclick = faz(async () => {
      const mais = [...agora].filter((i) => !antes.has(i)), menos = [...antes].filter((i) => !agora.has(i));
      if (!mais.length && !menos.length) { avisar("Nada mudou."); return; }
      await salvar(Number(g("#mvVend").value), mais, menos); avisar("Salvo."); await abrir();
    });
  });
}
const clientesDoVendedor = () => marcarPara("Clientes de cada vendedor", "Marque os clientes deste vendedor. O cliente que era de outro passa para este.",
  async (v) => { delete cache.clientes; return (await obter("clientes", "/api/clientes")).map((c) => ({ id: c.id, nome: c.nome, sub: c.vendedor_vinculado && c.vendedor_vinculado !== v ? "hoje é de outro vendedor" : c.telefone || "", marcado: c.vendedor_vinculado === v })); },
  async (v, mais, menos) => { if (mais.length) await post("/api/clientes/vincular-vendedor", { vendedor_id: v, clientes: mais }); if (menos.length) await post("/api/clientes/vincular-vendedor", { vendedor_id: null, clientes: menos }); delete cache.clientes; });
const produtosDoVendedor = () => marcarPara("Produtos de cada vendedor", "Marque o que este vendedor vende. Quem pode ver só os seus produtos é definido nas permissões do usuário.",
  async (v) => { const [ps, r] = await Promise.all([listaProdutos(), api("/api/produtos/do-vendedor?vendedor_id=" + v)]), tem = new Set(r.produtos.map((x) => (typeof x === "object" ? x.id || x.produto_id : x)));
    return ps.map((p) => ({ id: p.id, nome: p.descricao, sub: "código " + p.codigo, marcado: tem.has(p.id) })); },
  (v, mais, menos) => post("/api/produtos/do-vendedor", { vendedor_id: v, vincular: mais, desvincular: menos }));

/* ---------- OpenSAC Portátil: arquivo de ida e de volta ---------- */
const PT_MARCAS = [["cadastrar_clientes", "Cadastrar clientes"], ["preco_menor", "Mudar o preço para menor"], ["preco_maior", "Mudar o preço para maior"], ["alterar_data", "Mudar a data do pedido"], ["ver_custo", "Ver o preço de custo"], ["todas_tabelas", "Usar todas as tabelas de preço"]];
const PT_QUAIS = [["todos", "Todos"], ["vinculados", "Só os ligados ao vendedor"], ["sem_outros", "Os do vendedor e os sem vendedor"]];
function exportarPortatil() {
  folhaCom("Arquivo para o OpenSAC Portátil", () => obter("vendedores", "/api/vendedores"), (corpo, g, vs, faz) => {
    corpo.innerHTML = `${seletor("ptVend", "Vendedor", [["", "Escolha…"], ...vs.map((v) => [v.id, v.nome])])}${erroHtml}<div id="ptRegras" hidden><p class="sub" id="ptUltima"></p>
      ${dois(entrada("ptDesc", "Desconto máximo (%)", "", "num"), entrada("ptVal", "Vale por (dias)", "", "num"))}<h2>O vendedor pode</h2>${PT_MARCAS.map(([k, t]) => marca("pt_" + k, t)).join("")}
      <h2>O que vai no arquivo</h2>${seletor("pt_clientes", "Clientes", PT_QUAIS)}${seletor("pt_produtos", "Produtos", PT_QUAIS)}${seletor("pt_estoque", "Estoque", [["todos", "Todos"], ["positivo", "Só com estoque"], ["disponivel", "Só com estoque livre"]])}
      ${entrada("ptSenha", "Senha para abrir (opcional)", "", "password", 'autocomplete="new-password"')}${botao("ptOk", "Gerar o arquivo")}</div>`;
    g("#ptVend").onchange = faz(async () => {
      const v = g("#ptVend").value; g("#ptRegras").hidden = !v; if (!v) return;
      const o = await api("/api/vendedor-externo?vendedor=" + v);
      for (const [k] of PT_MARCAS) g("#pt_" + k).checked = !!o[k];
      for (const k of ["clientes", "produtos", "estoque"]) g("#pt_" + k).value = o[k];
      g("#ptDesc").value = valorBr(o.desconto_max); g("#ptVal").value = o.validade_dias; g("#ptUltima").textContent = o.exportado_em ? "Último arquivo: " + dataHora(o.exportado_em) : "Primeiro arquivo deste vendedor.";
    });
    g("#ptOk").onclick = faz(async () => {
      const opcoes = { desconto_max: numero(g("#ptDesc").value), validade_dias: Math.round(numero(g("#ptVal").value)) };
      for (const [k] of PT_MARCAS) opcoes[k] = g("#pt_" + k).checked;
      for (const k of ["clientes", "produtos", "estoque"]) opcoes[k] = g("#pt_" + k).value;
      const r = await post("/api/vendedor-externo/exportar", { vendedor_id: Number(g("#ptVend").value), opcoes, senha: g("#ptSenha").value });
      await entregarArquivo(new Blob([r.conteudo], { type: "application/octet-stream" }), r.nome); avisar("Arquivo pronto: " + r.nome);
    });
  });
}
function importarPortatil() {
  abrirFolha("Receber pedidos do Portátil", `<p class="sub">Escolha o arquivo que o vendedor mandou. Pode repetir o mesmo arquivo: o que já entrou não entra de novo.</p><label class="campo" for="pvArq">Arquivo do vendedor</label><input class="campo-ent" id="pvArq" type="file">${erroHtml}<div id="pvFim"></div>`, (f) => {
    const g = (x) => f.querySelector(x);
    g("#pvArq").onchange = tentar(g("#mErro"), async () => {
      const arq = g("#pvArq").files[0]; if (!arq) return;
      const r = await post("/api/vendedor-externo/importar", { conteudo: await arq.text() }); delete cache.clientes;
      g("#pvFim").innerHTML = `<p><b>${r.pedidos} pedido(s)</b> e ${r.clientes_novos} cliente(s) novo(s).${r.repetidos ? ` ${r.repetidos} já tinha(m) entrado.` : ""}</p>${r.falhas.length ? `<h2>Não entraram</h2>${lista(r.falhas.map((x) => item("Pedido " + esc(x.pedido), esc(x.erro), "", "", "div")), "")}` : ""}${botao("pvVer", "Ver os pedidos", true)}`;
      g("#pvVer").onclick = vendasImportadas;
    });
  });
}
function vendasImportadas() {
  folhaCom("Vendas que vieram do Portátil", () => api("/api/vendas/importadas"), (corpo, g, l) => {
    const pintar = () => {
      corpo.innerHTML = lista(l.slice(0, mostrar).map((v) => item(`nº ${v.id} · ${esc(v.cliente || "consumidor")} ${v.estornada ? tag("estornada") : v.pendente && !v.convertido_em ? tag("falta concluir") : ""}`, `${dataBr(v.data)} · ${esc(v.vendedor)} · pedido ${esc(v.pedido)}`, brl(v.total), `data-vi="${v.id}"`)), "Nenhuma venda importada.") + verMais(l.length);
      corpo.querySelectorAll("[data-vi]").forEach((b) => b.onclick = () => verVenda(b.dataset.vi, vendasImportadas));
      const mais = g("[data-vermais]"); if (mais) mais.onclick = (e) => { e.stopPropagation(); mostrar *= 5; pintar(); };
    };
    mostrar = MOSTRAR; pintar();
  });
}

/* ---------- Documentos avulsos ---------- */
const CAMPOS_AVULSO = {
  recibo: ["Recibo", [["tipo", "Tipo", [["recebimento", "Recebimento: a empresa recebeu"], ["pagamento", "Pagamento: a empresa pagou"], ["outro", "Outro"]]], ["pessoa", "Nome de quem pagou ou recebeu"], ["recebedor", "Quem recebe (só no tipo Outro)"],
    ["valor", "Valor", "num"], ["referente", "Referente a"], ["numero", "Número"], ["data", "Data", "date"], ["cidade", "Cidade"]]],
  promissoria: ["Nota promissória", [["numero", "Número"], ["valor", "Valor", "num"], ["emissao", "Emissão", "date"], ["vencimento", "Vencimento", "date"], ["emitente", "Quem vai pagar"], ["emitente_documento", "CPF/CNPJ de quem vai pagar"],
    ["emitente_endereco", "Endereço de quem vai pagar"], ["credor", "Quem vai receber (vazio = a empresa)"], ["credor_documento", "CPF/CNPJ de quem vai receber"], ["praca", "Local de pagamento"]]],
  duplicata: ["Duplicata", [["numero", "Número"], ["valor", "Valor", "num"], ["emissao", "Emissão", "date"], ["vencimento", "Vencimento", "date"], ["fatura_numero", "Número da fatura"], ["fatura_valor", "Valor da fatura", "num"], ["condicoes", "Condições de pagamento"],
    ["sacado", "Quem vai pagar"], ["sacado_documento", "CPF/CNPJ"], ["sacado_rg_ie", "RG / Inscrição estadual"], ["sacado_endereco", "Endereço"], ["sacado_cep", "CEP"], ["sacado_localidade", "Cidade"], ["sacado_uf", "Estado (UF)"], ["praca", "Local de pagamento"]]] };
function avulso(tipo) {
  const [titulo, cs] = CAMPOS_AVULSO[tipo];
  abrirFolha(titulo, `<p class="sub">Gera o PDF com o que você digitar. Nada fica gravado no sistema.</p>${cs.map(([k, r, t]) => (Array.isArray(t) ? seletor("av_" + k, r, t) : entrada("av_" + k, r, t === "date" ? hojeIso() : "", t || "text"))).join("")}
    ${tipo === "recibo" ? seletor("avPapel", "Papel", [["", "O das configurações"], ["bobina80", "Bobina 80 mm"], ["bobina58", "Bobina 58 mm"], ["a4", "Folha A4"], ["meia", "Meia folha"]]) : ""}${erroHtml}${botao("avOk", "Gerar PDF")}`, (f) => {
    f.querySelector("#avOk").onclick = tentar(f.querySelector("#mErro"), async () => {
      const dados = {};
      for (const [k, , t] of cs) { const v = f.querySelector("#av_" + k).value.trim(); if (v) dados[k] = t === "num" ? numero(v) : v; }
      const papel = f.querySelector("#avPapel");
      await baixarPost("/api/avulsos", { tipo, dados, papel: papel ? papel.value : "" }, tipo + ".pdf");
    });
  });
}
function vendasEmLote(tipo) {
  folhaCom(tipo === "pedidos" ? "Vários pedidos num PDF" : "Romaneio de carga e entrega", () => obter("vendedores", "/api/vendedores"), (corpo, g, vs, faz) => {
    corpo.innerHTML = `${dois(entrada("vlDe", "De", hojeIso(), "date"), entrada("vlAte", "Até", hojeIso(), "date"))}${seletor("vlVend", "Vendedor", [["", "Todos"], ...vs.map((v) => [v.id, v.nome])])}
      ${tipo === "pedidos" ? seletor("vlPapel", "Papel", [["", "O das configurações"], ["bobina80", "Bobina 80 mm"], ["bobina58", "Bobina 58 mm"], ["a4", "Folha A4"], ["meia", "Meia folha"]]) : ""}
      ${marca("vlSem", "Sem os valores")}${erroHtml}${botao("vlPdf", "PDF / compartilhar")}${botao("vlImp", "Imprimir", true)}`;
    const url = () => `/api/vendas/lote?tipo=${tipo}&de=${g("#vlDe").value}&ate=${g("#vlAte").value}${g("#vlVend").value ? "&vendedor_id=" + g("#vlVend").value : ""}${g("#vlSem").checked ? "&sem_valores=1" : ""}${g("#vlPapel") && g("#vlPapel").value ? "&papel=" + g("#vlPapel").value : ""}`;
    g("#vlPdf").onclick = faz(() => baixar(url(), tipo + ".pdf"));
    g("#vlImp").onclick = () => imprimir(url(), tipo === "pedidos" ? "Pedidos" : "Romaneio");
  });
}

/* ---------- Financeiro ---------- */
function juroEmLote() {
  let tipo = "receber";
  const abrir = () => folhaCom("Mudar o juro de várias contas", () => pessoasDaConta(tipo), (corpo, g, ps, faz) => {
    corpo.innerHTML = `${segmento("Contas", [["receber", "A receber"], ["pagar", "A pagar"]], tipo)}${seletor("jlPessoa", tipo === "receber" ? "Cliente" : "Fornecedor", [["", "Todos do período"], ...ps.map((p) => [p.id, p.nome])])}
      ${dois(entrada("jlDe", "Vencendo de", "", "date"), entrada("jlAte", "até", "", "date"))}${entrada("jlJuro", "Novo juro ao mês (%)", "", "num")}<p class="sub">Escolha a pessoa ou um período de vencimento. Muda só as contas em aberto.</p>${erroHtml}${botao("jlOk", "Mudar o juro")}`;
    corpo.querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => { tipo = b.dataset.seg; abrir(); });
    g("#jlOk").onclick = faz(async () => {
      if (!g("#jlJuro").value.trim()) throw new Error("Digite o juro (0 tira o juro).");
      if (!confirm("Mudar o juro de todas as contas em aberto que batem com o que foi escolhido?")) return;
      const r = await post("/api/contas/juro-lote", { tipo, juro: numero(g("#jlJuro").value), parte_id: g("#jlPessoa").value, venc_de: g("#jlDe").value, venc_ate: g("#jlAte").value });
      fecharFolha(); avisar(`${r.alterados} conta(s) com o juro novo.`);
    });
  });
  abrir();
}
function importarOfx() {
  folhaCom("Importar extrato do banco", () => api("/api/bancario/contas?ativas=1"), (corpo, g, contas) => {
    if (!contas.length) { corpo.innerHTML = '<p class="vazio">Cadastre primeiro a conta em Banco > Nova conta.</p>'; return; }
    corpo.innerHTML = `<p class="sub">No site ou aplicativo do banco, baixe o extrato no formato <b>OFX</b>. Aqui você confere e escolhe o que entra.</p>${seletor("ofConta", "Conta", contas.map((c) => [c.id, c.nome]))}
      <label class="campo" for="ofArq">Arquivo do banco</label><input class="campo-ent" id="ofArq" type="file" accept=".ofx,.ofc,application/x-ofx">${erroHtml}<div id="ofLista"></div>`;
    g("#ofArq").onchange = tentar(g("#mErro"), async () => {
      const arq = g("#ofArq").files[0]; g("#ofLista").innerHTML = "";
      if (!arq) return;
      const arquivo = await lerBase64(arq), r = await post("/api/bancario/ofx", { arquivo }), novos = r.lancamentos.filter((l) => !l.importado);
      g("#ofLista").innerHTML = `<h2>${r.lancamentos.length} lançamento(s), ${novos.length} novo(s)</h2>${novos.length ? botao("ofOk", "Importar os marcados") : ""}${lista(r.lancamentos.map((l) =>
        `<label class="item"><input type="checkbox" data-of="${esc(l.chave)}" ${l.importado ? "disabled" : "checked"}><div class="meio"><div class="titulo">${esc(l.descricao || "Lançamento")} ${l.importado ? tag("já importado") : ""}</div><div class="sub">${dataBr(l.data)}</div></div><div class="lado num">${brl(l.valor)}</div></label>`), "Extrato vazio.")}`;
      if (novos.length) g("#ofOk").onclick = tentar(g("#mErro"), async () => {
        const chaves = [...corpo.querySelectorAll("[data-of]:checked")].map((c) => c.dataset.of);
        if (!chaves.length) throw new Error("Marque pelo menos um lançamento.");
        const x = await post("/api/bancario/ofx", { arquivo, conta: Number(g("#ofConta").value), chaves }); fecharFolha(); avisar(`${x.importados} lançamento(s) importado(s).`);
      });
    });
  });
}
function administradoras() {
  folhaCom("Administradoras de cartão", async () => (await api("/api/bandeiras")).administradoras, (corpo, g, l) => {
    corpo.innerHTML = `${botao("adNova", "Nova administradora")}<h2>Administradoras</h2>${lista(l.map((a) => item(`${esc(a.nome)} ${a.ativo ? "" : tag("desativada")}`, `${a.vendas} venda(s)`, "", `data-ad="${a.id}"`)), "Nenhuma administradora.")}`;
    const ficha = (a) => abrirFolha(a ? "Alterar administradora" : "Nova administradora", `${entrada("adNome", "Nome (ex.: Cielo, Stone)", a ? a.nome : "", "text", 'maxlength="60"')}${marca("adAtivo", "Ativa", !a || !!a.ativo)}${erroHtml}${botao("adOk", "Salvar")}${a ? botao("adSai", "Excluir", true, ";color:var(--erro)") : ""}`, (f) => {
      const h = (x) => f.querySelector(x);
      h("#adOk").onclick = tentar(h("#mErro"), async () => { await post("/api/administradoras", { ...(a ? { id: a.id } : {}), nome: h("#adNome").value, ativo: h("#adAtivo").checked ? 1 : 0 }); avisar("Salva."); administradoras(); });
      if (a) h("#adSai").onclick = tentar(h("#mErro"), async () => { if (!confirm(`Excluir ${a.nome}?`)) return; await post("/api/administradoras/excluir", { id: a.id }); avisar("Excluída."); administradoras(); });
    });
    g("#adNova").onclick = () => ficha(null); corpo.querySelectorAll("[data-ad]").forEach((b) => b.onclick = () => ficha(l.find((a) => String(a.id) === b.dataset.ad)));
  });
}

/* ---------- Sistema ---------- */
function codigosOficiais() {
  let tipo = "banco", espera;
  abrirFolha("Bancos, estados e NCM", `${segmento("Lista", [["banco", "Bancos"], ["uf", "Estados"], ["ncm", "NCM"]], tipo)}<div class="busca" style="margin-top:10px">${ICONE_BUSCA}<input id="coBusca" type="search" placeholder="Código ou nome"></div>
    ${pode("configuracoes:editar") ? botao("coNovo", "Incluir na lista", true) : ""}${erroHtml}<div id="coLista"></div>`, (f) => {
    const g = (x) => f.querySelector(x);
    let l = [];
    const buscar = tentar(g("#mErro"), async () => {
      const t = tipo; l = await api(`/api/codigos?tipo=${t}&busca=${encodeURIComponent(g("#coBusca").value.trim())}`); if (t !== tipo) return;
      g("#coLista").innerHTML = lista(l.map((c, i) => item(esc(c.nome), "código " + esc(c.codigo) + (c.ibge ? " · IBGE " + esc(c.ibge) : ""), "", `data-co="${i}"`)), "Nada encontrado.") + (l.length >= 500 ? '<p class="sub">Mostrando 500. Busque pelo nome para achar os outros.</p>' : "");
      if (pode("configuracoes:editar")) f.querySelectorAll("[data-co]").forEach((b) => b.onclick = () => ficha(l[Number(b.dataset.co)]));
    });
    const ficha = (c) => abrirFolha(c ? "Alterar" : "Incluir", `${entrada("coCod", "Código", c ? c.codigo : "")}${entrada("coNome", "Nome", c ? c.nome : "")}${tipo === "uf" ? entrada("coIbge", "Código do IBGE", c ? c.ibge : "") : ""}${erroHtml}${botao("coOk", "Salvar")}${c ? botao("coSai", "Excluir", true, ";color:var(--erro)") : ""}`, (h) => {
      const q = (x) => h.querySelector(x);
      q("#coOk").onclick = tentar(q("#mErro"), async () => { await post("/api/codigos", { tipo, antigo: c ? c.codigo : null, dados: { codigo: q("#coCod").value, nome: q("#coNome").value, ibge: q("#coIbge") ? q("#coIbge").value : "", pais: c && c.pais } }); avisar("Salvo."); codigosOficiais(); });
      if (c) q("#coSai").onclick = tentar(q("#mErro"), async () => { if (!confirm(`Excluir ${c.nome}?`)) return; await post("/api/codigos", { tipo, codigo: c.codigo, excluir: true }); avisar("Excluído."); codigosOficiais(); });
    });
    f.querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => { tipo = b.dataset.seg; f.querySelectorAll("[data-seg]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); buscar(); });
    g("#coBusca").oninput = () => { clearTimeout(espera); espera = setTimeout(buscar, 300); };
    if (g("#coNovo")) g("#coNovo").onclick = () => ficha(null);
    buscar();
  });
}
// PNG de 8 bits sem transparência (o PDF usa a imagem direto; o navegador só faz PNG com transparência)
async function pngSemTransparencia(tela) {
  const { width: l, height: a } = tela, px = tela.getContext("2d").getImageData(0, 0, l, a).data, cru = new Uint8Array(a * (l * 3 + 1));
  for (let y = 0, n = 0; y < a; y++) { n++; for (let x = 0; x < l; x++) { const i = (y * l + x) * 4, v = px[i + 3] / 255; for (let k = 0; k < 3; k++) cru[n++] = Math.round(px[i + k] * v + 255 * (1 - v)); } }
  const dados = new Uint8Array(await new Response(new Blob([cru]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
  const crc = (b) => { let c = ~0; for (const x of b) { c ^= x; for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1; } return ~c >>> 0; };
  const parte = (tipo, corpo) => { const b = new Uint8Array(corpo.length + 12), v = new DataView(b.buffer); v.setUint32(0, corpo.length); b.set(new TextEncoder().encode(tipo), 4); b.set(corpo, 8); v.setUint32(corpo.length + 8, crc(b.subarray(4, corpo.length + 8))); return b; };
  const cab = new Uint8Array(13), v = new DataView(cab.buffer); v.setUint32(0, l); v.setUint32(4, a); cab.set([8, 2, 0, 0, 0], 8);
  return lerBase64(new Blob([new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]), parte("IHDR", cab), parte("IDAT", dados), parte("IEND", new Uint8Array(0))]));
}
function logoEmpresa() {
  abrirFolha("Logo da empresa", `<p class="sub">Aparece no programa e nos impressos. Fica melhor com fundo branco ou transparente.</p><label class="campo" for="lgArq">Imagem</label><input class="campo-ent" id="lgArq" type="file" accept="image/*">
    <div id="lgVer" style="text-align:center;margin:12px 0"></div>${erroHtml}${botao("lgOk", "Usar esta logo")}${botao("lgSai", "Tirar a logo", true, ";color:var(--erro)")}`, (f) => {
    const g = (x) => f.querySelector(x);
    let pronto = null;
    g("#lgArq").onchange = tentar(g("#mErro"), async () => {
      const arq = g("#lgArq").files[0]; if (!arq) return;
      const img = await createImageBitmap(arq).catch(() => { throw new Error("Este arquivo não é uma imagem que o celular abra."); });
      const e = Math.min(1, 480 / img.width, 280 / img.height), tela = document.createElement("canvas");  // o mesmo tamanho que o programa do computador usa
      tela.width = Math.max(1, Math.round(img.width * e)); tela.height = Math.max(1, Math.round(img.height * e));
      tela.getContext("2d").drawImage(img, 0, 0, tela.width, tela.height);
      pronto = { tela: tela.toDataURL("image/png").split(",")[1], impressao: await pngSemTransparencia(tela) };
      g("#lgVer").replaceChildren(tela); tela.style.cssText = "max-width:100%;max-height:160px;background:#fff;border-radius:8px";
    });
    g("#lgOk").onclick = tentar(g("#mErro"), async () => { if (!pronto) throw new Error("Escolha a imagem."); await post("/api/empresa/logo", pronto); fecharFolha(); avisar("Logo salva."); });
    g("#lgSai").onclick = tentar(g("#mErro"), async () => { if (!confirm("Tirar a logo do programa e dos impressos?")) return; await post("/api/empresa/logo/remover", {}); fecharFolha(); avisar("Logo retirada."); });
  });
}
function ligarTecnobyte() {
  folhaCom("Trabalhar junto com o Tecnobyte", () => api("/api/tecnobyte"), (corpo, g, t, faz) => {
    corpo.innerHTML = `<p class="sub">Sem a mão dupla, o app só consulta os dados do Tecnobyte: nada é gravado nele. O endereço é o que vale no computador servidor.</p>${marca("tbAtivo", "Ligado", t.ativo)}
      ${entrada("tbBanco", "Arquivo do banco no servidor", t.banco || "", "text", 'autocapitalize="none"')}${(t.sugestoes || []).map((s, i) => botao("tbSug" + i, "Usar " + esc(typeof s === "string" ? s : s.banco || s.caminho), true)).join("")}
      ${dois(entrada("tbServ", "Computador", t.servidor), entrada("tbPorta", "Porta", t.porta, "num"))}${marca("tbHora", "Trazer na hora tudo o que mudar lá (confere a cada 5 segundos)", t.na_hora)}${entrada("tbMin", "Conferência completa a cada (minutos)", t.minutos, "num")}
      ${entrada("tbSenha", t.senha_guardada ? "Senha do banco (já guardada; vazio = manter)" : "Senha do banco (vazio = a de fábrica)", "", "password", 'autocomplete="off"')}
      ${marca("tbBandeja", "Ícone do servidor perto do relógio do Windows (dá para fechar o OpenSAC no computador: a leitura continua)", t.bandeja)}
      ${marca("tbDupla", "Mão dupla: gravar no Tecnobyte o que for feito no OpenSAC (PC e celular), com a mesma sequência de números", t.mao_dupla)}
      ${(t.esperando || []).length ? `<h2>Vendas feitas com o Tecnobyte desligado</h2>${lista(t.esperando.map((v) => item(brl(v.total), `${esc(dataHora(v.quando))}${v.erro ? " · " + esc(v.erro) : ""}`, v.numero ? "nº " + (v.numero > 9e8 ? v.numero - 9e8 : v.numero) : v.situacao === "recusada" ? "recusada" : "esperando", "", "div") + (v.situacao === "recusada" ? botao("tbDesc" + v.id, "Descartar esta venda", true) : "")), "")}` : ""}
      <p class="sub">${t.erro ? `<span class="erro">${esc(t.erro)}</span>` : t.atualizado_em ? "Atualizado em " + esc(dataHora(t.atualizado_em)) : t.ativo ? "Preparando a primeira cópia…" : ""}</p>${erroHtml}${botao("tbTeste", "Testar a ligação", true)}${botao("tbOk", "Salvar")}${t.ativo ? botao("tbJa", (t.esperando || []).some((v) => v.situacao === "recusada") ? "Atualizar agora e mandar as recusadas de novo" : "Atualizar agora", true) : ""}`;
    (t.sugestoes || []).forEach((s, i) => { g("#tbSug" + i).onclick = () => { g("#tbBanco").value = typeof s === "string" ? s : s.banco || s.caminho; }; });
    const dados = () => ({ ativo: g("#tbAtivo").checked, na_hora: g("#tbHora").checked, bandeja: g("#tbBandeja").checked, mao_dupla: g("#tbDupla").checked, banco: g("#tbBanco").value, servidor: g("#tbServ").value, porta: numero(g("#tbPorta").value), minutos: numero(g("#tbMin").value), ...(g("#tbSenha").value ? { senha: g("#tbSenha").value } : {}) });
    g("#tbTeste").onclick = faz(async () => { const r = await post("/api/tecnobyte/testar", dados()); avisar(`Abriu: ${r.produtos} produtos, ${r.pessoas} pessoas, última venda ${r.ultima_venda || "nenhuma"}.`); });
    g("#tbOk").onclick = faz(async () => {
      const dupla = g("#tbAtivo").checked && g("#tbDupla").checked;
      if (dupla && !t.mao_dupla) {
        const so = (await api("/api/tecnobyte?contar=1")).so_da_loja || {}, nomes = { vendas: "vendas e orçamentos", produtos: "produtos", pessoas: "pessoas", titulos: "contas avulsas", compras: "compras" };
        const aviso = Object.keys(so).length ? `\n\nAtenção: isto só existe no OpenSAC e não vai para o Tecnobyte (fica no backup guardado): ${Object.entries(so).map(([k, n]) => n + " " + nomes[k]).join(", ")}.` : "";
        if (!confirm(`Ligar a mão dupla? O OpenSAC passa a gravar no banco do Tecnobyte e a usar os dados e a numeração dele. Antes, é feito um backup dos dois. A preparação pode demorar.${aviso}`)) return;
      } else if (!dupla && t.mao_dupla && !confirm("Desligar a mão dupla? O OpenSAC fica com os dados de agora e para de gravar no Tecnobyte. Cada programa segue sozinho, com a sua numeração.")) return;
      await comSenha("/api/tecnobyte", dados(), "Mudar a ligação com o Tecnobyte."); avisar("Salvo. Entre de novo no app para ver os dados."); ligarTecnobyte(); });
    (t.esperando || []).filter((v) => v.situacao === "recusada").forEach((v) => { g("#tbDesc" + v.id).onclick = faz(async () => {
      if (!confirm(`Descartar a venda de ${brl(v.total)}? Ela não entra no Tecnobyte nem fica no OpenSAC.`)) return;
      await post("/api/tecnobyte/descartar", { id: v.id }); ligarTecnobyte(); }); });
    if (t.ativo) g("#tbJa").onclick = faz(async () => { await post("/api/tecnobyte/atualizar", {}); avisar("Pedido enviado ao servidor."); });
  });
}
function senhaBackup() {
  abrirFolha("Senha do backup", `<p class="sub">Opcional. Com senha, a cópia só abre com ela. <b>Se esquecer a senha, ninguém consegue abrir a cópia.</b></p>${entrada("sbA", "Senha", "", "password", 'autocomplete="new-password"')}${entrada("sbB", "Repita a senha", "", "password", 'autocomplete="new-password"')}${erroHtml}${botao("sbOk", "Guardar a senha")}`, (f) => {
    f.querySelector("#sbOk").onclick = tentar(f.querySelector("#mErro"), async () => {
      const a = f.querySelector("#sbA").value; if (a !== f.querySelector("#sbB").value) throw new Error("As duas senhas não são iguais.");
      await comSenha("/api/backup/senha", { senha: a }, "Mudar a senha das cópias de segurança."); fecharFolha(); avisar("Senha guardada. Ligue “Backup com senha” nas Configurações para usar.");
    });
  });
}
function ajustarGeradores() {
  abrirFolha("Ajustar a contagem dos códigos", `<p class="sub">A contagem automática volta a seguir o último código de cada cadastro. Nenhum código existente muda.</p>${erroHtml}${botao("agOk", "Ajustar agora")}<div id="agFim"></div>`, (f) => {
    f.querySelector("#agOk").onclick = tentar(f.querySelector("#mErro"), async () => { const r = await post("/api/ajustar-geradores", {});
      f.querySelector("#agFim").innerHTML = `<h2>${r.ajustados.length ? "Ajustados" : "Já estava tudo certo"}</h2>${r.ajustados.length ? lista(r.ajustados.map((a) => item(esc(a.area), "", `${a.antes || 0} → ${a.agora}`, "", "div")), "") : ""}`; });
  });
}
function consultaSql() {
  abrirFolha("Consulta SQL", `<p class="sub">Só leitura: nada é alterado. Cada consulta fica em “Quem fez o quê”. Use <b>:nome</b> para um valor que muda.</p><label class="campo" for="sqTexto">Consulta</label>
    <textarea class="campo-ent" id="sqTexto" rows="5" autocapitalize="none" autocomplete="off" spellcheck="false" style="font-family:monospace">SELECT codigo, descricao, estoque FROM produtos LIMIT 50</textarea><div id="sqPar"></div>${erroHtml}${botao("sqOk", "Consultar")}<div id="sqRes"></div>`, (f) => {
    const g = (x) => f.querySelector(x), nomes = () => [...new Set([...g("#sqTexto").value.replace(/'[^']*'/g, "").matchAll(/:([A-Za-z_]\w*)/g)].map((m) => m[1]))];
    const pars = () => { const v = Object.fromEntries([...f.querySelectorAll("[data-sq]")].map((e) => [e.dataset.sq, e.value])); g("#sqPar").innerHTML = nomes().map((n) => entrada("sq_" + n, n, v[n] || "", "text", `data-sq="${n}"`)).join(""); };
    g("#sqTexto").oninput = pars;
    g("#sqOk").onclick = tentar(g("#mErro"), async () => {
      const r = await post("/api/consulta-sql", { sql: g("#sqTexto").value, valores: Object.fromEntries([...f.querySelectorAll("[data-sq]")].map((e) => [e.dataset.sq, e.value])) });
      g("#sqRes").innerHTML = `<h2>${r.linhas.length} linha(s)${r.tem_mais ? " (há mais)" : ""}</h2><div class="rolagem" tabindex="0"><table class="tabela"><thead><tr>${r.colunas.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
        <tbody>${r.linhas.map((l) => `<tr>${(Array.isArray(l) ? l : r.colunas.map((c) => l[c])).map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    });
  });
}

/* ---------- Partes usadas por outras telas ---------- */
// observação de compra, devolução ou saída, alterada depois de concluída
function mudarObservacao(caminho, chave, id, atual, voltar) {
  abrirFolha("Observação", `<label class="campo" for="obTexto">Observação</label><textarea class="campo-ent" id="obTexto" rows="4">${esc(atual || "")}</textarea>${erroHtml}${botao("obOk", "Salvar")}`, (f) => {
    f.querySelector("#obOk").onclick = tentar(f.querySelector("#mErro"), async () => { await post(caminho, { [chave]: Number(id), observacoes: f.querySelector("#obTexto").value.trim() }); avisar("Observação salva."); voltar(); });
  });
}
const FRETES = [[1, "Por conta do remetente (CIF)"], [2, "Por conta do destinatário (FOB)"], [3, "Por conta de terceiros"], [4, "Próprio do remetente"], [5, "Próprio do destinatário"], [6, "Sem transporte"]];
const FORMAS_PAGAR = [["dinheiro", "Dinheiro"], ["pix", "PIX"], ["debito", "Cartão de débito"], ["credito", "Cartão de crédito"], ["cheque", "Cheque à vista"], ["cheque_pre", "Cheque pré-datado"], ["crediario", "A prazo"], ["outros", "Outra forma"]];
function transporteCompra(c) {
  const volta = () => verCompra(c.id), t = c.transporte;
  folhaCom("Transporte da compra " + c.id, () => api("/api/pessoas/localizar?papel=transportador").catch(() => []), (corpo, g, ts, faz) => {
    const preso = !!(t && (t.concluido || t.pago > 0));
    corpo.innerHTML = `${seletor("trMod", "Quem paga o frete", FRETES, t ? t.modalidade : 6, preso ? "disabled" : "")}<div id="trQuem">${seletor("trT", "Transportadora", [["", "Nenhuma"], ...ts.map((x) => [x.id, x.nome])], t ? t.transportador_id : "", preso ? "disabled" : "")}</div>${erroHtml}
      ${preso ? "" : botao("trOk", "Salvar")}${t && t.a_parte ? `<h2>Pagamento do frete</h2><p class="sub">Total ${brl(t.total)} · pago ${brl(t.pago)}${t.resto > 0 ? ` · falta <b>${brl(t.resto)}</b>` : ""}</p>
        ${t.resto > 0 ? seletor("trForma", "Forma", FORMAS_PAGAR, "dinheiro") + entrada("trParc", "Parcelas (a prazo)", "1", "num") + botao("trPagar", "Pagar o frete") : ""}` : ""}${preso && pode("compras:estornar") ? botao("trEst", "Estornar o transporte", true, ";color:var(--erro)") : ""}${botao("trVolta", "Voltar à compra", true)}`;
    const quem = () => { g("#trQuem").hidden = !["2", "3"].includes(g("#trMod").value); }; g("#trMod").onchange = quem; quem(); g("#trVolta").onclick = volta;
    if (g("#trOk")) g("#trOk").onclick = faz(async () => { const m = Number(g("#trMod").value); await post("/api/compras/transporte", { compra_id: c.id, modalidade: m, transportador_id: [2, 3].includes(m) && g("#trT").value ? Number(g("#trT").value) : null }); avisar("Transporte salvo."); volta(); });
    if (g("#trPagar")) g("#trPagar").onclick = faz(async () => { const forma = g("#trForma").value;
      await post("/api/compras/transporte/concluir", { compra_id: c.id, caixa_id: await caixaAbertoId(), pagamentos: [{ forma, valor: t.resto, parcelas: ["crediario", "cheque_pre"].includes(forma) ? numero(g("#trParc").value) || 1 : 1, origem: forma === "dinheiro" ? "caixa" : "" }] }); avisar("Frete pago."); volta(); });
    if (g("#trEst")) g("#trEst").onclick = faz(async () => { if (!confirm("Estornar o pagamento do transporte?")) return; const r = await post("/api/compras/transporte/estornar", { compra_id: c.id, caixa_id: await caixaAbertoId() }); avisar(["Transporte estornado.", ...(r.avisos || [])].join(" ")); volta(); });
  });
}
function extrasCliente(cliente) {
  folhaCom("Contatos e referências", () => api("/api/clientes/extras?id=" + cliente.id), (corpo, g, d, faz) => {
    const linhas = (tipo) => d[tipo].map((x, i) => `<div class="lista" style="padding:4px 12px 12px;margin-top:8px">${entrada(`ex_${tipo}_${i}_nome`, "Nome", x.nome || "")}${tipo === "referencias" ? entrada(`ex_${tipo}_${i}_telefone`, "Telefone", x.telefone || "", "tel") : ""}
      ${entrada(`ex_${tipo}_${i}_observacao`, "Observação", x.observacao || "")}<button class="botao sec" data-exsai="${tipo}:${i}" style="margin-top:8px;color:var(--erro)">Tirar</button></div>`).join("");
    const ler = () => { for (const t of ["contatos", "referencias"]) d[t].forEach((x, i) => { for (const k of ["nome", "telefone", "observacao"]) { const e = g(`#ex_${t}_${i}_${k}`); if (e) x[k] = e.value; } }); };
    const pintar = () => {
      corpo.innerHTML = `<p class="sub">${esc(cliente.nome)}</p><h2>Contatos</h2>${linhas("contatos")}${botao("exC", "Mais um contato", true)}<h2>Referências</h2>${linhas("referencias")}${botao("exR", "Mais uma referência", true)}${erroHtml}${botao("exOk", "Salvar")}`;
      g("#exC").onclick = () => { ler(); d.contatos.push({}); pintar(); }; g("#exR").onclick = () => { ler(); d.referencias.push({}); pintar(); };
      corpo.querySelectorAll("[data-exsai]").forEach((b) => b.onclick = () => { ler(); const [t, i] = b.dataset.exsai.split(":"); d[t].splice(Number(i), 1); pintar(); });
      g("#exOk").onclick = tentar(g("#mErro"), async () => { ler(); await post("/api/clientes/extras", { id: cliente.id, contatos: d.contatos.map((x, i) => ({ ...x, ordem: i + 1 })), referencias: d.referencias }); avisar("Salvo."); fichaCliente(cliente); });
    };
    pintar();
  });
}
function alterarMovimento(m, voltar) {
  const preso = !!m.compensacao;
  abrirFolha("Alterar lançamento", `${entrada("maDesc", "Histórico", m.descricao || "")}${preso ? '<p class="sub">Já compensado: só o histórico pode mudar.</p>' : `${entrada("maDoc", "Documento", m.documento || "")}${entrada("maData", "Data", m.data, "date")}${entrada("maValor", "Valor", valorBr(Math.abs(m.valor)), "num")}`}${erroHtml}${botao("maOk", "Salvar")}`, (f) => {
    const g = (x) => f.querySelector(x);
    g("#maOk").onclick = tentar(g("#mErro"), async () => { await post("/api/bancario/alterar", { id: m.id, descricao: g("#maDesc").value, ...(preso ? {} : { documento: g("#maDoc").value, data: g("#maData").value, valor: numero(g("#maValor").value) }) }); avisar("Lançamento alterado."); voltar(); });
  });
}
