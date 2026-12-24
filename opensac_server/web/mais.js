/* Mais telas do app: conferência de mercadoria, saídas do estoque, banco, tabelas de preço, contas (nova, parcelar, pagas),
   caixas anteriores, consulta do produto, cartões sem bandeira, devoluções feitas, usuários, senha, auditoria e diagnóstico.
   Usa os ajudantes do index.html e do gestao.js. */
"use strict";

const SETA = '<span aria-hidden="true">›</span>';
const item = (titulo, sub, lado = "", attr = "", nome = "button") => `<${nome} class="item" ${attr}><div class="meio"><div class="titulo">${titulo}</div>
  ${sub ? `<div class="sub">${sub}</div>` : ""}</div>${lado ? `<div class="lado num">${lado}</div>` : nome === "button" ? SETA : ""}</${nome}>`;
const lista = (linhas, vazio) => (linhas.length ? `<div class="lista">${linhas.join("")}</div>` : `<p class="vazio">${vazio}</p>`);
const opcoesHtml = (pares, atual) => pares.map(([v, r]) => `<option value="${esc(v)}" ${String(v) === String(atual ?? "") ? "selected" : ""}>${esc(r)}</option>`).join("");
const seletor = (id, rotulo, pares, atual, extra = "") => `<label class="campo" for="${id}">${rotulo}</label><select class="campo-ent" id="${id}" ${extra}>${opcoesHtml(pares, atual)}</select>`;
const entrada = (id, rotulo, valor = "", tipo = "text", extra = "") => `<label class="campo" for="${id}">${rotulo}</label>
  <input class="campo-ent${tipo === "num" ? " num" : ""}" id="${id}" ${tipo === "num" ? 'inputmode="decimal"' : `type="${tipo}"`} value="${esc(valor)}" ${extra}>`;
const dois = (a, b) => `<div class="duas"><div>${a}</div><div>${b}</div></div>`;
const erroHtml = '<div class="erro" id="mErro" role="alert"></div>';
const diaIso = (n) => { const d = new Date(); d.setDate(d.getDate() + n); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const ehHoje = (iso) => (iso === hojeIso() ? null : iso);  // data de hoje não precisa de permissão para mudar a data

/* ---------- Conferência de mercadoria: bipar o que chegou (compra) ou o que vai sair (venda) ---------- */
async function telaConferencia() {
  carregando();
  try {
    const l = await api("/api/conferencias");
    $("conteudo").innerHTML = `<p class="sub">Confere produto por produto, com a câmera, se a mercadoria bate com a venda ou a compra.</p>
      <button class="botao" id="cfNova">Nova conferência</button><h2>Conferências</h2>
      ${lista(l.map((c) => item(`${c.venda_id ? "Venda " + c.venda_id : "Compra " + c.compra_id} ${c.situacao === "concluida" ? tag("concluída", COR_OK) : tag("em aberto", COR_ALERTA)}`,
        `nº ${c.id} · ${dataBr(c.data)} · ${c.itens} produto(s)${c.diferencas ? ` · <b>${c.diferencas} com diferença</b>` : " · tudo certo"}`, "", `data-cf="${c.id}"`)), "Nenhuma conferência ainda.")}`;
    $("cfNova").onclick = novaConferencia;
    $("conteudo").querySelectorAll("[data-cf]").forEach((b) => b.onclick = () => fichaConferencia(Number(b.dataset.cf)));
  } catch (e) { falhou(e); }
}
function novaConferencia() {
  let tipo = "compra";
  abrirFolha("Nova conferência", `${segmento("Conferir", [["compra", "Compra"], ["venda", "Venda"]], tipo)}
    ${entrada("cfNum", "Número da compra ou da venda", "", "text", 'inputmode="numeric"')}${erroHtml}<button class="botao" id="cfOk" style="margin-top:10px">Começar</button>`, (f) => {
    f.querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => { tipo = b.dataset.seg; f.querySelectorAll("[data-seg]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); });
    f.querySelector("#cfOk").onclick = tentar(f.querySelector("#mErro"), async () => {
      const n = parseInt(f.querySelector("#cfNum").value, 10);
      if (!n) throw new Error("Digite o número.");
      const r = await post("/api/conferencias", { tipo, numero: n });
      telaConferencia(); fichaConferencia(r.id);
    });
  });
}
function fichaConferencia(id) {
  abrirFolha("Conferência nº " + id, '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo");
    let c, pref = {};
    try { [c, pref] = await Promise.all([api("/api/conferencias?id=" + id), obter("preferencias", "/api/preferencias").catch(() => ({}))]); }
    catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; return; }
    const aberta = c.situacao !== "concluida", digita = pref.conferencia_quantidade === "1", acao = (a, mais = {}) => post("/api/conferencias/acao", { id, acao: a, ...mais });
    const faltam = c.itens.filter((i) => Math.abs(i.origem - i.conferida) > 0.0005);
    corpo.innerHTML = `<p class="sub">${c.venda_id ? "Venda " + c.venda_id : "Compra " + c.compra_id} · ${dataBr(c.documento.data)}${c.documento.parte ? " · " + esc(c.documento.parte) : ""} ${aberta ? "" : tag("concluída", COR_OK)}</p>
      ${aberta ? `${digita ? entrada("cfQtd", "Quantidade (vazio = 1 por leitura; negativa tira)", "", "num") : ""}
        <div class="linha-acoes" style="margin-top:10px"><input class="campo-ent" id="cfCod" placeholder="Código do produto" autocomplete="off" style="flex:1">
          <button class="quadrado" id="cfLer" aria-label="Ler código de barras">${ICONE_CAMERA}</button><button class="quadrado" id="cfAdd" aria-label="Contar">${ICONE_MAIS}</button></div>` : ""}
      ${erroHtml}<h2>${faltam.length ? `${faltam.length} produto(s) com diferença` : "Tudo confere"}</h2>
      ${lista(c.itens.map((i) => { const dif = i.conferida - i.origem, certo = Math.abs(dif) < 0.0005;
        return item(`${esc(i.descricao)} ${certo ? tag("certo", COR_OK) : dif < 0 ? tag("falta " + qtdBr(+(-dif).toFixed(3)), COR_ALERTA) : tag("sobra " + qtdBr(+dif.toFixed(3)), COR_ERRO)}`,
          `código ${esc(i.codigo)}${i.codigo_barras ? " · " + esc(i.codigo_barras) : ""}`, `<b>${qtdBr(i.conferida)}</b> de ${qtdBr(i.origem)}`, "", "div"); }), "Sem produtos.")}
      ${entrada("cfObs", "Observação", c.observacoes || "")}
      <div class="pilha">${aberta ? '<button class="botao" id="cfFim">Concluir conferência</button><div class="duas"><button class="botao sec" id="cfZera">Recomeçar do zero</button><button class="botao sec" id="cfSai">Excluir</button></div>'
        : '<button class="botao sec" id="cfVolta">Reabrir a conferência</button>'}</div>`;
    const erro = corpo.querySelector("#mErro"), g = (x) => corpo.querySelector(x), refazer = () => fichaConferencia(id);
    aoFecharFolha = () => { if (abaAtual === "conferencia") telaConferencia(); };
    g("#cfObs").onchange = () => acao("observar", { texto: g("#cfObs").value }).then(() => avisar("Observação guardada.")).catch((e) => { erro.textContent = e.message; });
    if (!aberta) { g("#cfVolta").onclick = tentar(erro, async () => { await acao("estornar"); refazer(); }); return; }
    const contar = async (codigo) => {
      const q = digita ? g("#cfQtd").value.trim() : "";
      return acao("contar", { codigo, ...(q ? { quantidade: numero(q) } : {}) });
    };
    const digitado = tentar(erro, async () => { const t = g("#cfCod").value.trim(); if (!t) return;
      const campos = [...corpo.querySelectorAll("#cfQtd, #cfCod, #cfAdd")];
      campos.forEach((x) => { x.disabled = true; });  // enquanto grava não aceita digitação: a tela recarrega e a quantidade se perderia
      try { await contar(t); } catch (e) { campos.forEach((x) => { x.disabled = false; }); throw e; }
      refazer(); });
    g("#cfAdd").onclick = digitado; g("#cfCod").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); digitado(); } };
    g("#cfLer").onclick = () => {
      const q = digita ? numero(g("#cfQtd").value) : 0;
      aoFecharFolha = null;
      lerCodigo(async (codigo) => {
        try { const i = await acao("contar", { codigo, ...(q ? { quantidade: q } : {}) }); avisar(`${i.descricao || codigo}: ${qtdBr(i.conferida)} de ${qtdBr(i.origem)}`); return true; }
        catch (e) { avisar(e.message); return true; }
      }, refazer);
    };
    g("#cfFim").onclick = tentar(erro, async () => {
      if (faltam.length && !confirm(`Ainda há ${faltam.length} produto(s) com diferença. Concluir assim mesmo?`)) return;
      await acao("concluir"); aoFecharFolha = null; fecharFolha(); avisar("Conferência concluída."); telaConferencia();
    });
    g("#cfZera").onclick = tentar(erro, async () => { if (confirm("Zerar tudo o que já foi contado?")) { await acao("reiniciar"); refazer(); } });
    g("#cfSai").onclick = tentar(erro, async () => { if (confirm("Excluir esta conferência?")) { await acao("excluir"); aoFecharFolha = null; fecharFolha(); telaConferencia(); } });
  });
}

/* ---------- Saídas do estoque: perda, consumo interno e doação ---------- */
const TIPOS_SAIDA = [["perda", "Perda"], ["consumo", "Consumo interno"], ["doacao", "Doação"]];
const MOTIVOS_PERDA = ["DANIFICADO", "VENCIDO", "FURTADO", "PERDA DE PESO", "OUTRO"];
let tipoSaida = "perda", saida = null;
async function telaSaidas() {
  carregando();
  try {
    const l = await api("/api/baixas?tipo=" + tipoSaida), nome = Object.fromEntries(TIPOS_SAIDA)[tipoSaida];
    $("conteudo").innerHTML = `${segmento("Tipo", TIPOS_SAIDA, tipoSaida)}
      ${pode("estoque:baixar") ? `<button class="botao" id="sdNova">Registrar ${esc(nome.toLowerCase())}</button>` : ""}<h2>${esc(nome)} (${l.length})</h2>
      ${lista(l.map((b) => item(`nº ${b.id} · ${dataBr(b.data)} ${b.estornada ? tag("estornada") : ""}`, esc([b.motivo, b.destinatario].filter(Boolean).join(" · ") || "sem observação"),
        brl(b.total_venda), `data-sd="${b.id}"`)), "Nada registrado.")}`;
    $("conteudo").querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => { tipoSaida = b.dataset.seg; telaSaidas(); });
    if ($("sdNova")) $("sdNova").onclick = () => { saida = { tipo: tipoSaida, itens: new Map(), chave: chaveUnica() }; fichaSaida(); };
    $("conteudo").querySelectorAll("[data-sd]").forEach((b) => b.onclick = () => verSaida(b.dataset.sd));
  } catch (e) { falhou(e); }
}
function verSaida(id) {
  abrirFolha("Saída nº " + id, '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo");
    try {
      const b = await api("/api/baixas/detalhe?id=" + id);
      corpo.innerHTML = `<p class="sub">${dataBr(b.data)} · ${esc([Object.fromEntries(TIPOS_SAIDA)[b.tipo], b.motivo, b.destinatario].filter(Boolean).join(" · "))} ${b.estornada ? tag("estornada") : ""}</p>
        ${b.observacoes ? `<p class="sub">${esc(b.observacoes)}</p>` : ""}${lista(b.itens.map((i) => item(esc(i.descricao), `código ${esc(i.codigo)}`, `${qtdBr(i.quantidade)} ${esc(i.unidade || "")}<br>${brl(i.total_venda)}`, "", "div")), "Sem produtos.")}
        ${erroHtml}${pode("estoque:baixar") ? '<button class="botao sec" id="sdObsMud" style="margin-top:10px">Mudar a observação</button>' : ""}${!b.estornada && pode("estoque:baixar") ? `<button class="botao sec" id="sdEst" style="margin-top:10px;color:var(--erro)">Estornar (volta ao estoque)</button>` : ""}`;
      const e = corpo.querySelector("#sdEst"), o = corpo.querySelector("#sdObsMud");
      if (o) o.onclick = () => mudarObservacao("/api/baixas/observacoes", "baixa_id", id, b.observacoes, () => verSaida(id));
      if (e) e.onclick = tentar(corpo.querySelector("#mErro"), async () => {
        if (!confirm("Estornar? Os produtos voltam ao estoque.")) return;
        await post("/api/baixas/estornar", { baixa_id: Number(id) }); delete cache.produtos; fecharFolha(); avisar("Estornada: o estoque voltou."); telaSaidas();
      });
    } catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}
async function fichaSaida() {
  let produtos;
  try { produtos = await obter("produtos", "/api/produtos?leve=1"); } catch (e) { avisar(e.message); return; }
  const s = saida;
  abrirFolha("Registrar " + Object.fromEntries(TIPOS_SAIDA)[s.tipo].toLowerCase(), `${htmlSeletorProduto("s")}<div id="sdItens"></div>
    ${s.tipo === "perda" ? seletor("sdMot", "Motivo", [["", "Escolha"], ...MOTIVOS_PERDA.map((m) => [m, m[0] + m.slice(1).toLowerCase()])], s.motivo) : ""}
    ${s.tipo === "doacao" ? entrada("sdDest", "Quem recebe a doação", s.destinatario || "") : ""}
    ${entrada("sdObs", "Observação", s.observacoes || "")}${entrada("sdData", "Data", s.data || hojeIso(), "date")}${erroHtml}
    <button class="botao" id="sdOk" style="margin-top:10px">Tirar do estoque</button>`, (f) => {
    const g = (x) => f.querySelector(x);
    const guardar = () => { for (const [c, k] of [["#sdMot", "motivo"], ["#sdDest", "destinatario"], ["#sdObs", "observacoes"], ["#sdData", "data"]]) if (g(c)) s[k] = g(c).value.trim(); };
    const desenhar = () => {
      g("#sdItens").innerHTML = lista([...s.itens.values()].map(({ p, q }) => `<div class="item"><div class="meio"><div class="titulo">${esc(p.descricao)}</div><div class="sub">estoque ${qtdBr(p.estoque)}</div></div>
        <input class="campo-ent num" data-q="${p.id}" inputmode="decimal" value="${qtdBr(q)}" aria-label="Quantidade" style="width:84px"><button class="quadrado" data-x="${p.id}" aria-label="Tirar">×</button></div>`), "Busque ou leia o código dos produtos.");
      f.querySelectorAll("[data-q]").forEach((c) => c.oninput = () => { s.itens.get(Number(c.dataset.q)).q = numero(c.value); });
      f.querySelectorAll("[data-x]").forEach((b) => b.onclick = () => { s.itens.delete(Number(b.dataset.x)); desenhar(); });
    };
    ligarSeletorProduto(f, "s", produtos, (p, daCamera) => {
      const a = s.itens.get(p.id); s.itens.set(p.id, { p, q: (a ? a.q : 0) + 1 });
      if (daCamera) avisar("+1 " + p.descricao); else desenhar();
    }, () => fichaSaida());
    g("#sLer").addEventListener("click", guardar, true);
    desenhar();
    g("#sdOk").onclick = tentar(g("#mErro"), async () => {
      guardar();
      const itens = [...s.itens.values()].map(({ p, q }) => ({ produto_id: p.id, quantidade: q }));
      if (!itens.length) throw new Error("Escolha ao menos um produto.");
      if (itens.some((i) => !(i.quantidade > 0))) throw new Error("Confira as quantidades.");
      const r = await post("/api/baixas", { tipo: s.tipo, itens, motivo: s.motivo || null, destinatario: s.destinatario || null, observacoes: s.observacoes || null, data: ehHoje(s.data), chave: s.chave });
      delete cache.produtos; fecharFolha(); avisar(`Registrada: nº ${r.id}.`); telaSaidas();
    });
  });
}

/* ---------- Banco: contas, extrato, lançar, transferir e compensar ---------- */
async function telaBanco() {
  carregando();
  try {
    const contas = await api("/api/bancario/contas"), baixa = pode("financeiro:baixar"), ativas = contas.filter((c) => c.ativo);
    $("conteudo").innerHTML = `<div class="destaque"><div class="rotulo">Saldo das contas</div><div class="valor num">${brl(ativas.reduce((t, c) => t + c.saldo, 0))}</div></div>
      <h2>Contas</h2>${lista(contas.map((c) => item(`${esc(c.nome)} ${c.ativo ? "" : tag("desativada")}`, esc([c.banco_nome || c.banco, c.agencia && "ag. " + c.agencia, c.numero && "conta " + c.numero].filter(Boolean).join(" · ")) || "sem número",
        `<b>${brl(c.saldo)}</b>`, `data-bc="${c.id}"`)), "Nenhuma conta cadastrada.")}
      <div class="pilha">${baixa ? `<button class="botao" id="bcNova">Nova conta</button>${ativas.length > 1 ? '<button class="botao sec" id="bcTransf">Transferir entre contas</button>' : ""}` : ""}
        <button class="botao sec" id="bcPend">O que falta compensar</button><button class="botao sec" id="bcCanc">Lançamentos cancelados</button>
        ${baixa && !eu.tecnobyte ? '<button class="botao sec" id="bcOfx">Importar extrato do banco (OFX)</button>' : ""}</div>`;
    $("conteudo").querySelectorAll("[data-bc]").forEach((b) => b.onclick = () => extratoBanco(contas.find((c) => String(c.id) === b.dataset.bc)));
    if ($("bcNova")) $("bcNova").onclick = () => fichaContaBanco(null);
    if ($("bcTransf")) $("bcTransf").onclick = () => transferirBanco(ativas);
    $("bcPend").onclick = pendentesBanco; $("bcCanc").onclick = canceladosBanco;
    if ($("bcOfx")) $("bcOfx").onclick = importarOfx;
  } catch (e) { falhou(e); }
}
const linhaBanco = (m, comConta) => item(esc(m.descricao), `${dataBr(m.data)}${m.documento ? " · doc. " + esc(m.documento) : ""}${comConta ? " · " + esc(m.conta) : ""} · ${m.compensacao ? "compensado " + dataBr(m.compensacao) : "<b>a compensar</b>"}`,
  `<b style="color:${m.valor < 0 ? COR_ERRO : COR_OK}">${brl(m.valor)}</b>${m.saldo === undefined ? "" : `<br><span class="sub">${brl(m.saldo)}</span>`}`, `data-mb="${m.id}"`);
function ligarMovimentos(f, movs, voltar) {
  f.querySelectorAll("[data-mb]").forEach((b) => b.onclick = () => {
    const m = movs.find((x) => String(x.id) === b.dataset.mb);
    if (!pode("financeiro:baixar")) return;
    abrirFolha("Lançamento", `<p><b>${esc(m.descricao)}</b><br>${brl(m.valor)} · ${dataBr(m.data)}</p>
      ${m.compensacao ? '<button class="botao sec" id="mbVolta">Desfazer a compensação</button>' : `${entrada("mbData", "Data em que caiu no banco", hojeIso(), "date")}<button class="botao" id="mbComp" style="margin-top:10px">Compensar</button>`}
      <button class="botao sec" id="mbAlt" style="margin-top:8px">Alterar</button><button class="botao sec" id="mbCanc" style="margin-top:8px;color:var(--erro)">Cancelar este lançamento</button>
      ${m.compensacao ? "" : '<button class="botao sec" id="mbExc" style="margin-top:8px;color:var(--erro)">Excluir (não fica na lista de cancelados)</button>'}${erroHtml}`, (g) => {
      const erro = g.querySelector("#mErro"), x = (s) => g.querySelector(s);
      if (x("#mbComp")) x("#mbComp").onclick = tentar(erro, async () => { await post("/api/bancario/compensar", { id: m.id, data: x("#mbData").value }); avisar("Compensado."); voltar(); });
      if (x("#mbVolta")) x("#mbVolta").onclick = tentar(erro, async () => { await post("/api/bancario/compensar", { id: m.id, estornar: true }); voltar(); });
      x("#mbAlt").onclick = () => alterarMovimento(m, voltar);
      if (x("#mbExc")) x("#mbExc").onclick = tentar(erro, async () => { if (!confirm("Excluir este lançamento?")) return; await post("/api/bancario/excluir", { id: m.id }); avisar("Lançamento excluído."); voltar(); });
      x("#mbCanc").onclick = tentar(erro, async () => { if (!confirm("Cancelar este lançamento? O valor sai do saldo da conta.")) return; await post("/api/bancario/cancelar", { id: m.id }); avisar("Lançamento cancelado."); voltar(); });
    });
  });
}
function extratoBanco(conta, de = hojeIso().slice(0, 8) + "01", ate = hojeIso()) {
  abrirFolha(conta.nome, '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo"), voltar = () => extratoBanco(conta, de, ate);
    aoFecharFolha = () => { if (abaAtual === "banco") telaBanco(); };
    try {
      const r = await api(`/api/bancario/extrato?conta=${conta.id}&inicio=${de}&fim=${ate}`), baixa = pode("financeiro:baixar");
      corpo.innerHTML = `${dois(entrada("exDe", "De", de, "date"), entrada("exAte", "Até", ate, "date"))}
        <div class="destaque" style="padding:12px 16px;margin-top:10px"><div class="rotulo">Saldo em ${dataBr(r.fim)}</div><div class="valor num" style="font-size:28px">${brl(r.saldo_final)}</div>
          <div class="detalhe">antes ${brl(r.saldo_anterior)} · entrou ${brl(r.entradas)} · saiu ${brl(r.saidas)}</div></div>
        ${baixa ? `<div class="duas" style="margin:10px 0"><button class="botao" id="exLan">Lançar</button><button class="botao sec" id="exAlt">Alterar a conta</button></div>` : ""}
        ${lista(r.movimentos.slice().reverse().map((m) => linhaBanco(m)), "Nenhum lançamento neste período.")}`;
      const mudar = () => { const a = corpo.querySelector("#exDe").value, b = corpo.querySelector("#exAte").value; if (a && b && a <= b) extratoBanco(conta, a, b); };
      corpo.querySelector("#exDe").onchange = corpo.querySelector("#exAte").onchange = mudar;
      if (baixa) { corpo.querySelector("#exLan").onclick = () => lancarBanco(conta, voltar); corpo.querySelector("#exAlt").onclick = () => fichaContaBanco(conta); }
      ligarMovimentos(f, r.movimentos, voltar);
    } catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}
function lancarBanco(conta, voltar) {
  let tipo = "credito";
  abrirFolha("Lançar em " + conta.nome, `${segmento("Tipo", [["credito", "Entrou"], ["debito", "Saiu"]], tipo)}${entrada("lbValor", "Valor", "", "num")}${entrada("lbDesc", "Descrição")}
    ${entrada("lbDoc", "Documento (opcional)")}${dois(entrada("lbData", "Data", hojeIso(), "date"), entrada("lbComp", "Caiu no banco em", hojeIso(), "date"))}
    <p class="sub">Deixe “caiu no banco em” vazio se ainda não caiu.</p>${erroHtml}<button class="botao" id="lbOk">Lançar</button>`, (f) => {
    const g = (x) => f.querySelector(x);
    f.querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => { tipo = b.dataset.seg; f.querySelectorAll("[data-seg]").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); });
    g("#lbOk").onclick = tentar(g("#mErro"), async () => {
      await post("/api/bancario/lancar", { conta: conta.id, tipo, valor: numero(g("#lbValor").value), descricao: g("#lbDesc").value, documento: g("#lbDoc").value || null, data: g("#lbData").value, compensacao: g("#lbComp").value || null });
      avisar("Lançado."); voltar();
    });
  });
}
function transferirBanco(contas) {
  const pares = contas.map((c) => [c.id, `${c.nome} (${brl(c.saldo)})`]);
  abrirFolha("Transferir entre contas", `${seletor("tbDe", "Sai de", pares, contas[0].id)}${seletor("tbPara", "Vai para", pares, contas[1].id)}${entrada("tbValor", "Valor", "", "num")}
    ${entrada("tbDesc", "Descrição (opcional)")}${entrada("tbData", "Data", hojeIso(), "date")}${erroHtml}<button class="botao" id="tbOk" style="margin-top:10px">Transferir</button>`, (f) => {
    const g = (x) => f.querySelector(x);
    g("#tbOk").onclick = tentar(g("#mErro"), async () => {
      await post("/api/bancario/transferir", { origem: Number(g("#tbDe").value), destino: Number(g("#tbPara").value), valor: numero(g("#tbValor").value), descricao: g("#tbDesc").value || null, data: g("#tbData").value });
      fecharFolha(); avisar("Transferência feita."); telaBanco();
    });
  });
}
function canceladosBanco() {
  folhaCom("Lançamentos cancelados", () => api("/api/bancario/cancelados"), (corpo, g, l) => {
    corpo.innerHTML = lista(l.map((m) => item(esc(m.descricao), `${dataBr(m.data)} · ${esc(m.conta)} · cancelado ${esc(dataHora(m.cancelado_em))}${m.cancelado_por ? " por " + esc(m.cancelado_por) : ""}`, brl(m.valor), "", "div")), "Nenhum lançamento cancelado.");
  });
}
function pendentesBanco() {
  abrirFolha("Falta compensar", '<p class="vazio">Carregando…</p>', async (f) => {
    try {
      const l = await api("/api/bancario/consulta?pendentes=1");
      f.querySelector(".corpo").innerHTML = `<p class="sub">Lançado aqui, mas ainda sem a data em que caiu no banco. Toque para compensar.</p>${lista(l.map((m) => linhaBanco(m, true)), "Nada pendente.")}`;
      ligarMovimentos(f, l, pendentesBanco);
      aoFecharFolha = () => { if (abaAtual === "banco") telaBanco(); };
    } catch (e) { f.querySelector(".corpo").innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}
function fichaContaBanco(c) {
  abrirFolha(c ? "Alterar conta" : "Nova conta", `${entrada("cbNome", "Nome da conta", c ? c.nome : "")}${entrada("cbBanco", "Banco (número, ex.: 001)", c ? c.banco || "" : "")}
    ${dois(entrada("cbAg", "Agência", c ? c.agencia || "" : ""), entrada("cbNum", "Conta", c ? c.numero || "" : ""))}${entrada("cbIni", "Saldo inicial", c ? valorBr(c.saldo_inicial) : "0,00", "num")}
    <label class="marca-check"><input type="checkbox" id="cbAtivo" ${!c || c.ativo ? "checked" : ""}> Conta ativa</label>${erroHtml}<button class="botao" id="cbOk">Salvar conta</button>${c ? '<button class="botao sec" id="cbSai" style="margin-top:8px;color:var(--erro)">Excluir conta</button>' : ""}`, (f) => {
    const g = (x) => f.querySelector(x);
    if (c) g("#cbSai").onclick = tentar(g("#mErro"), async () => { if (!confirm(`Excluir a conta ${c.nome}?`)) return; await post("/api/bancario/contas/excluir", { id: c.id }); aoFecharFolha = null; fecharFolha(); avisar("Conta excluída."); telaBanco(); });
    g("#cbOk").onclick = tentar(g("#mErro"), async () => {
      await post("/api/bancario/contas", { ...(c ? { id: c.id } : {}), nome: g("#cbNome").value, banco: g("#cbBanco").value, agencia: g("#cbAg").value, numero: g("#cbNum").value,
        saldo_inicial: numero(g("#cbIni").value), ativo: g("#cbAtivo").checked ? 1 : 0 });
      fecharFolha(); avisar("Conta salva."); telaBanco();
    });
  });
}

/* ---------- Tabelas de preço ---------- */
const ajusteTexto = (a) => (a ? `${a < 0 ? "desconto" : "acréscimo"} de ${qtdBr(Math.abs(a))}%` : "preço normal");
async function telaTabelas() {
  carregando();
  try {
    const l = await api("/api/tabelas-preco"), editar = pode("tabelas:editar");
    $("conteudo").innerHTML = `<p class="sub">Outro preço para o mesmo produto: atacado, funcionário, à vista…</p>${editar ? '<button class="botao" id="tpNova">Nova tabela</button>' : ""}<h2>Tabelas</h2>
      ${lista(l.map((t) => item(`${esc(t.nome)} ${t.ativo ? "" : tag("desativada")}`, ajusteTexto(t.ajuste_pct), "", `data-tp="${t.id}"`)), "Nenhuma tabela de preço.")}`;
    if (editar) $("tpNova").onclick = () => fichaTabela(null);
    $("conteudo").querySelectorAll("[data-tp]").forEach((b) => b.onclick = () => precosDaTabela(Number(b.dataset.tp)));
  } catch (e) { falhou(e); }
}
function fichaTabela(t) {
  abrirFolha(t ? "Alterar tabela" : "Nova tabela", `${entrada("ftNome", "Nome da tabela", t ? t.nome : "")}${entrada("ftAj", "Ajuste em % (negativo = desconto)", t ? qtdBr(t.ajuste_pct) : "0", "text")}
    <label class="marca-check"><input type="checkbox" id="ftAtivo" ${!t || t.ativo ? "checked" : ""}> Tabela ativa</label>${erroHtml}<button class="botao" id="ftOk">Salvar tabela</button>${t ? '<button class="botao sec" id="ftSai" style="margin-top:8px;color:var(--erro)">Excluir tabela</button>' : ""}`, (f) => {
    const g = (x) => f.querySelector(x);
    if (t) g("#ftSai").onclick = tentar(g("#mErro"), async () => {
      if (!confirm(`Excluir a tabela ${t.nome} e os preços dela?`)) return;
      await post("/api/tabelas-preco/excluir", { id: t.id }); fecharFolha(); avisar("Tabela excluída."); telaTabelas();
    });
    g("#ftOk").onclick = tentar(g("#mErro"), async () => {
      await post("/api/tabelas-preco", { ...(t ? { id: t.id } : {}), nome: g("#ftNome").value, ajuste_pct: numero(g("#ftAj").value), ativo: g("#ftAtivo").checked });
      fecharFolha(); avisar("Tabela salva."); telaTabelas();
    });
  });
}
function precosDaTabela(id) {
  abrirFolha("Tabela de preço", '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo");
    let t;
    try { t = await api("/api/tabelas-preco?id=" + id); } catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; return; }
    const editar = pode("tabelas:editar");
    corpo.innerHTML = `<p class="sub"><b>${esc(t.nome)}</b>: ${ajusteTexto(t.ajuste_pct)}</p>${editar ? '<button class="botao sec" id="ptAlt">Alterar nome e ajuste</button>' : ""}
      <div class="busca" style="margin-top:10px">${ICONE_BUSCA}<input id="ptBusca" type="search" placeholder="Produto ou código"></div>${erroHtml}<div id="ptLista"></div>`;
    if (editar) corpo.querySelector("#ptAlt").onclick = () => fichaTabela(t);
    const desenhar = () => {
      const q = semAcento(corpo.querySelector("#ptBusca").value.trim()), achados = t.produtos.filter((p) => !q || semAcento(p.descricao).includes(q) || semAcento(p.codigo).includes(q));
      corpo.querySelector("#ptLista").innerHTML = lista(achados.slice(0, mostrar).map((p) => item(`${esc(p.descricao)} ${p.fixo !== null ? tag("preço próprio", COR_OK) : ""}`, `código ${esc(p.codigo)} · normal ${brl(p.base)}`, `<b>${brl(p.preco)}</b>`, `data-pt="${p.produto_id}"`)), "Nenhum produto.")
        + verMais(achados.length);
      if (editar) corpo.querySelectorAll("[data-pt]").forEach((b) => b.onclick = tentar(corpo.querySelector("#mErro"), async () => {
        const p = t.produtos.find((x) => String(x.produto_id) === b.dataset.pt);
        const v = prompt(`${p.descricao}\nPreço nesta tabela (vazio = segue o ajuste em %):`, p.fixo === null ? "" : valorBr(p.fixo));
        if (v === null) return;
        await post("/api/tabelas-preco/precos", { id, precos: { [p.produto_id]: v.trim() ? numero(v) : null } });
        const busca = corpo.querySelector("#ptBusca").value;
        t = await api("/api/tabelas-preco?id=" + id); corpo.querySelector("#ptBusca").value = busca; desenhar(); avisar("Preço salvo.");
      }));
    };
    corpo.querySelector("#ptBusca").oninput = desenhar; desenhar();
  });
}

/* ---------- Contas: nova, parcelar, alterar, excluir, recibo e desfazer o recebimento ---------- */
async function pessoasDaConta(tipo) { return obter(tipo === "pagar" ? "fornecedores" : "clientes", tipo === "pagar" ? "/api/fornecedores?leve=1" : "/api/clientes?leve=1"); }
async function novaConta(tipo, depois, conta = null) {
  let pessoas;
  try { pessoas = await pessoasDaConta(tipo); } catch (e) { avisar(e.message); return; }
  const vezes = {}, chaveNome = (p) => semAcento(p.nome).trim();
  for (const p of pessoas) vezes[chaveNome(p)] = (vezes[chaveNome(p)] || 0) + 1;
  const nomeUnico = (p) => p.nome + (vezes[chaveNome(p)] > 1 ? ` (código ${p.id})` : "");  // nome repetido: o código separa
  const quem = tipo === "pagar" ? "Fornecedor" : "Cliente", dono = conta && pessoas.find((p) => String(p.id) === String(conta.parte));
  abrirFolha(conta ? "Alterar conta" : tipo === "pagar" ? "Nova conta a pagar" : "Nova conta a receber", `<label class="campo" for="ncQuem">${quem}</label>
    <input class="campo-ent" id="ncQuem" list="ncLista" value="${esc(dono ? nomeUnico(dono) : "")}" autocomplete="off"><datalist id="ncLista"></datalist>
    ${dois(entrada("ncValor", conta ? "Valor" : "Valor total", conta ? valorBr(conta.valor) : "", "num"), entrada("ncVenc", conta ? "Vencimento" : "1º vencimento", conta ? conta.vencimento : diaIso(30), "date"))}
    ${conta ? "" : dois(entrada("ncParc", "Parcelas", "1", "num"), entrada("ncInt", "Dias entre elas", "30", "num"))}
    ${dois(entrada("ncDoc", "Documento", conta ? conta.documento || "" : ""), entrada("ncJuro", "Juros ao mês (%)", conta ? qtdBr(conta.juro_mensal) : "0", "num"))}
    ${conta ? entrada("ncObs", "Observação", conta.observacao || "") : ""}${erroHtml}<button class="botao" id="ncOk" style="margin-top:10px">${conta ? "Salvar alterações" : "Lançar conta"}</button>`, (f) => {
    const g = (x) => f.querySelector(x);
    g("#ncQuem").oninput = () => { const t = semAcento(g("#ncQuem").value.trim());
      g("#ncLista").innerHTML = t.length < 2 ? "" : pessoas.filter((p) => semAcento(p.nome).includes(t)).slice(0, 30).map((p) => `<option value="${esc(nomeUnico(p))}">código ${p.id}</option>`).join(""); };
    g("#ncOk").onclick = tentar(g("#mErro"), async () => {
      const t = semAcento(g("#ncQuem").value.trim()), p = pessoas.find((x) => semAcento(nomeUnico(x)).trim() === t);
      if (!p) throw new Error(vezes[t] > 1 ? "Há mais de um cadastro com esse nome: escolha na lista o que tem o código certo." : `Escolha o ${quem.toLowerCase()} da lista.`);
      const valor = numero(g("#ncValor").value), venc = g("#ncVenc").value, juro = numero(g("#ncJuro").value), documento = g("#ncDoc").value.trim() || null;
      if (!(valor > 0) || !venc) throw new Error("Informe o valor e o vencimento.");
      const n = conta ? 1 : parseInt(g("#ncParc").value, 10) || 1;
      if (n > 1) {
        const prazo = Math.round((new Date(venc) - new Date(hojeIso())) / 864e5);
        if (prazo < 0) throw new Error("Com parcelas, o 1º vencimento não pode ser antes de hoje.");
        await post("/api/contas/parcelar", { tipo, parte_id: p.id, valor, parcelas: n, prazo, intervalo: parseInt(g("#ncInt").value, 10) || 30, documento, juro_mensal: juro });
      } else await post("/api/contas/salvar", { ...(conta ? { id: conta.id, emissao: conta.emissao } : {}), tipo, parte_id: p.id, valor, vencimento: venc, documento, juro_mensal: juro, observacao: conta ? g("#ncObs").value : "" });
      fecharFolha(); avisar(conta ? "Conta alterada." : n > 1 ? `${n} parcelas lançadas.` : "Conta lançada."); depois();
    });
  });
}
function contaFeita(c, tipo, depois) {  // recebida ou paga: recibo e desfazer
  abrirFolha(c.nome || "Conta", `<p class="sub">Parcela ${esc(c.parcela)} · venceu ${dataBr(c.vencimento)}</p><div class="destaque" style="padding:12px 16px"><div class="rotulo">${c.forma_recebimento === "cancelada" ? "Cancelada" : tipo === "pagar" ? "Paga" : "Recebida"} em ${dataBr(c.data_recebimento)}</div>
      <div class="valor num" style="font-size:28px">${brl(c.total_recebido || c.pago || c.valor)}</div><div class="detalhe">${esc(c.forma_recebimento || "")}</div></div>${erroHtml}
    <div class="pilha">${c.forma_recebimento !== "cancelada" ? '<div class="duas"><button class="botao sec" id="cfRec">Recibo em PDF</button><button class="botao sec" id="cfRecImp">Imprimir recibo</button></div>' : ""}
      ${pode("financeiro:baixar") ? '<button class="botao sec" id="cfDesf" style="color:var(--erro)">Desfazer (a conta volta a ficar em aberto)</button>' : ""}</div>`, (f) => {
    const g = (x) => f.querySelector(x), erro = g("#mErro"), url = "/api/contas/recibo?id=" + c.id;
    if (g("#cfRec")) { g("#cfRec").onclick = tentar(erro, () => baixar(url, `recibo-${c.id}.pdf`)); g("#cfRecImp").onclick = () => imprimir(url, "Recibo"); }
    if (g("#cfDesf")) g("#cfDesf").onclick = tentar(erro, async () => { if (!confirm("Desfazer? A conta volta a ficar em aberto.")) return; await post("/api/contas/estornar", { titulo_id: c.id }); fecharFolha(); avisar("Conta em aberto de novo."); depois(); });
  });
}
async function excluirConta(c, depois) {
  if (!confirm(`Excluir a conta de ${brl(c.valor)}? Ela some de vez.`)) return;
  await post("/api/contas/excluir", { id: c.id }); fecharFolha(); avisar("Conta excluída."); depois();
}

/* ---------- Caixas anteriores ---------- */
function caixasAnteriores() {
  abrirFolha("Caixas anteriores", '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo");
    try {
      const l = (await api("/api/caixa/lista")).filter((c) => c.fechado_em);
      corpo.innerHTML = lista(l.map((c) => item("Caixa nº " + c.id, `aberto ${dataBr(c.aberto_em)} ${esc(String(c.aberto_em).slice(11, 16))} · fechado ${dataBr(c.fechado_em)} ${esc(String(c.fechado_em).slice(11, 16))}`, "", `data-cx="${c.id}"`)), "Nenhum caixa fechado ainda.");
      corpo.querySelectorAll("[data-cx]").forEach((b) => b.onclick = async () => {
        const id = b.dataset.cx;
        try {
          const r = await api("/api/caixa/resumo?id=" + id);
          abrirFolha("Caixa nº " + id, `<div class="destaque" style="padding:12px 16px"><div class="rotulo">Vendido</div><div class="valor num" style="font-size:28px">${brl(r.total_vendido)}</div><div class="detalhe">${r.vendas} venda(s)</div></div>
            ${lista(r.linhas.map((x) => item(esc(x.nome), "", x.conferir ? brl(x.esperado) : brl(x.vendas) + " a prazo", "", "div")), "Sem movimento.")}${erroHtml}
            <div class="duas" style="margin-top:10px"><button class="botao sec" id="caPdf">PDF</button><button class="botao sec" id="caImp">Imprimir</button></div><button class="botao sec" id="caVolta" style="margin-top:8px">‹ Voltar</button>`, (g) => {
            g.querySelector("#caPdf").onclick = tentar(g.querySelector("#mErro"), () => baixar("/api/caixa/pdf?id=" + id, `caixa-${id}.pdf`));
            g.querySelector("#caImp").onclick = () => imprimir("/api/caixa/pdf?id=" + id, "Caixa nº " + id); g.querySelector("#caVolta").onclick = caixasAnteriores;
          });
        } catch (e) { avisar(e.message); }
      });
    } catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}

/* ---------- Produto: consultas, estoque exato, embalagens e preço em cada tabela ---------- */
function consultaProduto(p, tipo = "vendas") {
  const abas = [["vendas", "Vendas"], ...(pode("produtos:editar") ? [["compras", "Compras"]] : []), ["movimentacao", "Movimento"], ["precos", "Preços"]];
  abrirFolha(p.descricao, segmento("Consulta", abas, tipo) + '<div id="cpLista"><p class="vazio">Carregando…</p></div><button class="botao sec" id="cpVolta" style="margin-top:12px">‹ Voltar ao produto</button>', async (f) => {
    f.querySelectorAll("[data-seg]").forEach((b) => b.onclick = () => consultaProduto(p, b.dataset.seg));
    f.querySelector("#cpVolta").onclick = () => fichaProduto(p);
    const alvo = f.querySelector("#cpLista");
    try {
      if (tipo === "precos") {
        const d = await api("/api/produtos/detalhe?id=" + p.id);
        alvo.innerHTML = lista([item("Preço normal", "", `<b>${brl(p.preco)}</b>`, "", "div"), ...d.tabelas.map((t) => item(esc(t.nome), t.preco_promocao ? `em promoção · normal ${brl(t.preco_tabela)}` : "", `<b>${brl(t.preco_promocao || t.preco_tabela)}</b>`, "", "div"))], "")
          + (d.ultima_compra ? `<p class="sub">Última compra: ${dataBr(d.ultima_compra.data)}, ${qtdBr(d.ultima_compra.quantidade)} a ${brl(d.ultima_compra.custo_unitario)}</p>` : "");
        return;
      }
      const l = await api(`/api/produtos/consulta?tipo=${tipo}&produto_id=${p.id}&limite=1000`);
      alvo.innerHTML = lista(l.map((x) => (tipo === "vendas" ? item(esc(x.cliente), `${dataBr(x.data)} · venda ${x.venda}${x.vendedor ? " · " + esc(x.vendedor) : ""}`, `${qtdBr(x.quantidade)} × ${brl(x.preco_unitario)}`, "", "div")
        : tipo === "compras" ? item(esc(x.fornecedor || "Compra " + x.compra), `${dataBr(x.data)} · compra ${x.compra}${x.documento ? " · nota " + esc(x.documento) : ""}`, `${qtdBr(x.quantidade)} × ${brl(x.custo_unitario)}`, "", "div")
          : item(`${esc(x.tipo)} ${x.documento || ""}`, dataBr(x.data), x.entrada ? `<b style="color:${COR_OK}">+${qtdBr(x.entrada)}</b>` : `<b style="color:${COR_ERRO}">−${qtdBr(x.saida)}</b>`, "", "div"))), "Nada encontrado.");
    } catch (e) { alvo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}
function ajustarEstoque(p) {
  abrirFolha("Corrigir estoque", `<p class="sub">${esc(p.descricao)}<br>No sistema: <b>${qtdBr(p.estoque)}</b> ${esc(p.unidade || "")}</p>${entrada("aeNovo", "Quantidade certa", "", "num")}${entrada("aeMot", "Motivo")}
    ${erroHtml}<button class="botao" id="aeOk" style="margin-top:10px">Salvar estoque</button>`, (f) => {
    f.querySelector("#aeOk").onclick = tentar(f.querySelector("#mErro"), async () => {
      const t = f.querySelector("#aeNovo").value.trim();
      if (!t) throw new Error("Digite a quantidade certa.");
      await post("/api/produtos/estoque", { produto_id: p.id, estoque: numero(t), motivo: f.querySelector("#aeMot").value });
      delete cache.produtos; fecharFolha(); avisar("Estoque corrigido."); if (abaAtual === "produtos") telaProdutos();
    });
  });
}
function embalagensDoProduto(p) {
  let l = (p.embalagens || []).map((e) => ({ ...e }));
  abrirFolha("Embalagens", `<p class="sub">${esc(p.descricao)}: vender também por caixa, fardo… A unidade é ${esc(p.unidade || "UN")}.</p><div id="emLista"></div><button class="botao sec" id="emMais">+ embalagem</button>
    <div id="emPadrao"></div>${erroHtml}<button class="botao" id="emOk" style="margin-top:10px">Salvar embalagens</button>`, (f) => {
    const g = (x) => f.querySelector(x), padrao = () => (g("#emPad") ? g("#emPad").value : p.venda_embalagem || "");
    const ler = () => { l = [...f.querySelectorAll("[data-em]")].map((d) => ({ nome: d.querySelector(".n").value.trim().toUpperCase(), fator: numero(d.querySelector(".q").value), preco: numero(d.querySelector(".v").value) })); };
    const mostrarPadrao = (pad) => { g("#emPadrao").innerHTML = seletor("emPad", "Na venda, já vem em", [["", p.unidade || "UN"], ...l.filter((e) => e.nome).map((e) => [e.nome, e.nome])], pad); };
    const desenhar = () => {
      const pad = padrao();
      g("#emLista").innerHTML = l.map((e, k) => `<div data-em="${k}" class="linha-acoes" style="margin:8px 0;align-items:end">
        <div style="flex:1"><label class="campo" for="n${k}">Nome</label><input class="campo-ent n" id="n${k}" maxlength="10" value="${esc(e.nome)}" placeholder="CX"></div>
        <div style="width:76px"><label class="campo" for="q${k}">Tem</label><input class="campo-ent num q" id="q${k}" inputmode="decimal" value="${e.fator ? qtdBr(e.fator) : ""}"></div>
        <div style="width:96px"><label class="campo" for="v${k}">Preço</label><input class="campo-ent num v" id="v${k}" inputmode="decimal" value="${e.preco ? valorBr(e.preco) : ""}"></div>
        <button class="quadrado" data-x="${k}" aria-label="Tirar">×</button></div>`).join("") || '<p class="vazio">Nenhuma embalagem.</p>';
      mostrarPadrao(pad);
      f.querySelectorAll("[data-x]").forEach((b) => b.onclick = () => { ler(); l.splice(Number(b.dataset.x), 1); desenhar(); });
      f.querySelectorAll(".n").forEach((c) => c.onchange = () => { ler(); mostrarPadrao(padrao()); });
    };
    g("#emMais").onclick = () => { ler(); l.push({ nome: "", fator: 0, preco: 0 }); desenhar(); };
    desenhar();
    g("#emOk").onclick = tentar(g("#mErro"), async () => {
      ler(); await post("/api/produtos/embalagens", { id: p.id, embalagens: l, venda_padrao: padrao() || null });
      delete cache.produtos; fecharFolha(); avisar("Embalagens salvas."); if (abaAtual === "produtos") telaProdutos();
    });
  });
}

/* ---------- Cartões: vendas sem bandeira escolhida ---------- */
function cartoesSemPlano() {
  abrirFolha("Cartões sem bandeira", '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo");
    try {
      const [l, b] = await Promise.all([api("/api/cartoes/sem-plano"), api("/api/bandeiras?ativas=1")]), chave = (x) => `${x.venda_id}|${x.pagamento_id ?? ""}`;
      corpo.innerHTML = `<p class="sub">Vendas no cartão em que ninguém escolheu a bandeira. Marque, escolha a bandeira e a taxa e o prazo ficam certos.</p>
        ${lista(l.map((x) => `<label class="item"><input type="checkbox" data-sp="${chave(x)}" style="width:22px;height:22px;accent-color:var(--marca)"><div class="meio"><div class="titulo">Venda ${x.venda_id} · ${esc(x.cliente)}</div>
          <div class="sub">${dataBr(x.data)} · ${x.forma === "debito" ? "débito" : `crédito ${x.parcelas}x`}</div></div><div class="lado num"><b>${brl(x.total)}</b></div></label>`), "Nenhuma: está tudo com bandeira.")}
        ${l.length && pode("financeiro:baixar") ? `${seletor("spBand", "Bandeira", [["", "Escolha"], ...b.bandeiras.map((x) => [x.id, x.nome])])}
          ${(b.administradoras || []).length ? seletor("spAdm", "Administradora (opcional)", [["", "Não informar"], ...b.administradoras.map((x) => [x.id, x.nome])]) : ""}${erroHtml}<button class="botao" id="spOk" style="margin-top:10px">Pôr a bandeira nas marcadas</button>` : ""}`;
      const ok = corpo.querySelector("#spOk");
      if (ok) ok.onclick = tentar(corpo.querySelector("#mErro"), async () => {
        const marcadas = [...corpo.querySelectorAll("[data-sp]:checked")].map((c) => l.find((x) => chave(x) === c.dataset.sp));
        if (!marcadas.length) throw new Error("Marque ao menos uma venda.");
        const adm = corpo.querySelector("#spAdm");
        const r = await post("/api/cartoes/sem-plano", { pagamentos: marcadas.map((x) => ({ venda_id: x.venda_id, pagamento_id: x.pagamento_id })), bandeira_id: Number(corpo.querySelector("#spBand").value) || null, administradora_id: adm && adm.value ? Number(adm.value) : null });
        fecharFolha(); avisar(`${r.resolvidos} pagamento(s) acertados.`); if (abaAtual === "cartoes") telaCartoes();
      });
    } catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}

/* ---------- Devoluções já feitas ---------- */
function devolucoesFeitas(texto = "") {
  abrirFolha("Devoluções feitas", '<p class="vazio">Carregando…</p>', async (f) => {
    const corpo = f.querySelector(".corpo");
    try {
      const l = await api("/api/devolucoes?texto=" + encodeURIComponent(texto));
      corpo.innerHTML = `<div class="busca">${ICONE_BUSCA}<input id="dfBusca" type="search" placeholder="Número ou cliente" value="${esc(texto)}" enterkeyhint="search"></div>${erroHtml}
        ${lista(l.map((x) => `<div class="item"><div class="meio"><div class="titulo">nº ${x.id} · ${esc(x.cliente || "consumidor")} ${x.situacao === "concluída" ? "" : tag(x.situacao)}</div>
          <div class="sub">${dataBr(x.data)} · venda ${x.venda_id}${x.motivo ? " · " + esc(x.motivo) : ""}<br>${esc(x.itens || "")}</div></div><div class="lado num"><b>${brl(x.valor)}</b>
          ${x.situacao === "concluída" && pode("vendas:devolver") ? `<br><button class="botao sec" data-df="${x.id}" style="width:auto;min-height:34px;padding:4px 10px;margin-top:4px">Estornar</button>` : x.situacao === "cancelada" && pode("vendas:devolver") ? `<br><button class="botao sec" data-dv="${x.id}" style="width:auto;min-height:34px;padding:4px 10px;margin-top:4px">Desfazer</button>` : ""}${pode("vendas:devolver") ? `<br><button class="botao sec" data-dobs="${x.id}" style="width:auto;min-height:34px;padding:4px 10px;margin-top:4px">Observação</button>` : ""}</div></div>`), "Nenhuma devolução.")}`;
      corpo.querySelectorAll("[data-dobs]").forEach((b) => b.onclick = () => mudarObservacao("/api/devolucoes/observacoes", "devolucao_id", b.dataset.dobs, l.find((x) => String(x.id) === b.dataset.dobs).motivo, () => devolucoesFeitas(texto)));
      corpo.querySelector("#dfBusca").onchange = (e) => devolucoesFeitas(e.target.value.trim());
      corpo.querySelectorAll("[data-dv]").forEach((b) => b.onclick = tentar(corpo.querySelector("#mErro"), async () => {
        if (!confirm("Desfazer o cancelamento? A devolução volta a valer: o produto volta ao estoque.")) return;
        await post("/api/devolucoes/desfazer-cancelamento", { devolucao_id: Number(b.dataset.dv), caixa_id: await caixaAbertoId() }); delete cache.produtos; avisar("A devolução voltou a valer."); devolucoesFeitas(texto);
      }));
      corpo.querySelectorAll("[data-df]").forEach((b) => b.onclick = tentar(corpo.querySelector("#mErro"), async () => {
        if (!confirm("Estornar esta devolução? O produto sai do estoque de novo e as parcelas voltam ao que eram.")) return;
        await post("/api/devolucoes/estornar", { devolucao_id: Number(b.dataset.df), caixa_id: await caixaAbertoId() }); delete cache.produtos; avisar("Devolução estornada."); devolucoesFeitas(texto);
      }));
    } catch (e) { corpo.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}

/* ---------- Relatório na tela ---------- */
function verRelatorio(r, q) {
  abrirFolha(r.titulo, '<p class="vazio">Gerando…</p>', async (f) => {
    try {
      const x = await api("/api/relatorios?limite=300&" + q), alinha = (c) => (c.tipo === "brl" || c.tipo === "num" ? ' style="text-align:right;white-space:nowrap"' : "");
      const fmt = (v, t) => (v === null || v === undefined || v === "" ? "" : t === "brl" ? brl(v) : t === "num" ? qtdBr(v) : t === "data" ? dataBr(String(v)) : esc(v));
      f.querySelector(".corpo").innerHTML = `${x.subtitulo ? `<p class="sub">${esc(x.subtitulo)}</p>` : ""}${x.total_linhas ? `<p class="sub">As primeiras ${x.linhas.length} de ${x.total_linhas} linhas. O PDF vem completo.</p>` : ""}
        <div class="rolagem" tabindex="0"><table class="tabela"><thead><tr>${x.colunas.map((c) => `<th${alinha(c)}>${esc(c.rotulo)}</th>`).join("")}</tr></thead>
        <tbody>${x.linhas.map((l) => `<tr>${x.colunas.map((c) => `<td${alinha(c)}>${fmt(l[c.chave], c.tipo)}</td>`).join("")}</tr>`).join("")}</tbody>
        ${x.totais && Object.keys(x.totais).length ? `<tfoot><tr>${x.colunas.map((c, i) => `<td${alinha(c)}>${c.chave in x.totais ? fmt(x.totais[c.chave], c.tipo === "num" ? "num" : "brl") : i ? "" : "Total"}</td>`).join("")}</tr></tfoot>` : ""}</table></div>
        ${x.linhas.length ? "" : '<p class="vazio">Nada neste período.</p>'}`;
    } catch (e) { f.querySelector(".corpo").innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
  });
}

/* ---------- Usuários: criar, alterar, senha e excluir. E a própria senha ---------- */
async function fichaUsuario(u, nomeDeLa = "") {
  let r;
  try { r = await api("/api/usuarios"); } catch (e) { avisar(e.message); return; }
  const papeis = r.papeis.map((p) => [p.papel, p.nome]);
  abrirFolha(u ? "Alterar " + u.login : "Novo usuário", `${u ? "" : entrada("usLogin", "Login (sem espaços)", nomeDeLa.replace(/\s+/g, ""), "text", 'autocapitalize="none" autocomplete="off"')}${entrada("usNome", "Nome", u ? u.nome : nomeDeLa)}
    ${seletor("usPapel", "O que pode fazer", papeis, u ? u.papel : "vendedor")}${u ? "" : entrada("usSenha", "Senha", "", "password", 'autocomplete="new-password"')}
    ${entrada("usDesc", "Desconto máximo (%) — vazio = o da loja", u && u.desconto_max !== null && u.desconto_max !== undefined ? qtdBr(u.desconto_max) : "", "num")}
    ${u ? `<label class="marca-check"><input type="checkbox" id="usAtivo" ${u.ativo ? "checked" : ""}> Pode entrar no sistema</label>` : ""}
    ${u && u.papel !== "admin" && r.catalogo ? '<button class="botao sec" id="usPerm">Escolher permissão por permissão</button>' : ""}${erroHtml}<button class="botao" id="usOk">${u ? "Salvar alterações" : "Criar usuário"}</button>
    ${u ? '<div class="duas" style="margin-top:8px"><button class="botao sec" id="usNova">Trocar a senha</button><button class="botao sec" id="usSai" style="color:var(--erro)">Excluir</button></div>' : ""}`, (f) => {
    const g = (x) => f.querySelector(x), erro = g("#mErro"), fim = (t) => { fecharFolha(); avisar(t); telaUsuarios(); };
    const desconto = () => (g("#usDesc").value.trim() ? numero(g("#usDesc").value) : null);
    g("#usOk").onclick = tentar(erro, async () => {
      if (u) { await post("/api/usuarios/atualizar", { login: u.login, nome: g("#usNome").value, papel: g("#usPapel").value, desconto_max: desconto(), ativo: g("#usAtivo").checked }); fim("Usuário salvo."); return; }
      await post("/api/usuarios", { login: g("#usLogin").value.trim(), senha: g("#usSenha").value, papel: g("#usPapel").value, nome: g("#usNome").value, desconto_max: desconto() }); fim("Usuário criado.");
    });
    if (!u) return;
    if (g("#usPerm")) g("#usPerm").onclick = () => permissoesDoUsuario(r.usuarios.find((x) => x.login === u.login) || u, r);
    g("#usNova").onclick = () => abrirFolha("Nova senha de " + u.login, `${entrada("snNova", "Senha nova", "", "password", 'autocomplete="new-password"')}${erroHtml}<button class="botao" id="snOk" style="margin-top:10px">Trocar a senha</button>`, (h) => {
      h.querySelector("#snOk").onclick = tentar(h.querySelector("#mErro"), async () => { await post("/api/usuarios/senha", { login: u.login, nova: h.querySelector("#snNova").value }); fim("Senha trocada. Quem usava este login entra de novo."); });
    });
    g("#usSai").onclick = tentar(erro, async () => { if (!confirm(`Excluir o usuário ${u.login}?`)) return; await post("/api/usuarios/excluir", { login: u.login }); fim("Usuário excluído."); });
  });
}
function permissoesDoUsuario(u, r) {  // o que difere do papel vira liberado à parte ou bloqueado
  const doPapel = new Set((r.papeis.find((p) => p.papel === u.papel) || {}).permissoes || []), tem = new Set(u.permissoes || []);
  abrirFolha("Permissões de " + (u.nome || u.login), `<p class="sub">Marcado = pode. Já vêm marcadas as do papel dele.</p>
    ${r.catalogo.map((a) => `<h2>${esc(a.area)}</h2>${a.itens.map((i) => `<label class="marca-check"><input type="checkbox" data-pm="${esc(i.permissao)}" ${tem.has(i.permissao) ? "checked" : ""}> ${esc(i.rotulo)}</label>`).join("")}`).join("")}
    ${erroHtml}<button class="botao" id="pmOk" style="position:sticky;bottom:0;margin-top:10px">Salvar permissões</button>`, (f) => {
    f.querySelector("#pmOk").onclick = tentar(f.querySelector("#mErro"), async () => {
      const marcadas = [...f.querySelectorAll("[data-pm]")].map((c) => [c.dataset.pm, c.checked]);
      await post("/api/usuarios/atualizar", { login: u.login, extras: marcadas.filter(([p, m]) => m && !doPapel.has(p)).map(([p]) => p), negadas: marcadas.filter(([p, m]) => !m && doPapel.has(p)).map(([p]) => p) });
      fecharFolha(); avisar("Permissões salvas. Valem na próxima entrada."); telaUsuarios();
    });
  });
}
function trocarMinhaSenha() {
  abrirFolha("Trocar minha senha", `${entrada("msAtual", "Senha de hoje", "", "password", 'autocomplete="current-password"')}${entrada("msNova", "Senha nova", "", "password", 'autocomplete="new-password"')}
    ${entrada("msDeNovo", "Senha nova outra vez", "", "password", 'autocomplete="new-password"')}<p class="sub">Todos os aparelhos saem e entram de novo com a senha nova.</p>${erroHtml}<button class="botao" id="msOk">Trocar senha</button>`, (f) => {
    const g = (x) => f.querySelector(x);
    g("#msOk").onclick = tentar(g("#mErro"), async () => {
      if (!g("#msNova").value || g("#msNova").value !== g("#msDeNovo").value) throw new Error("As duas senhas novas não estão iguais.");
      await post("/api/trocar-senha", { atual: g("#msAtual").value, nova: g("#msNova").value });
      fecharFolha(); avisar("Senha trocada. Entre com a nova."); encerrar();
    });
  });
}

/* ---------- Unificar dois cadastros da mesma pessoa ---------- */
async function unificarPessoa(cliente) {
  let l;
  try { l = await api("/api/pessoas/localizar?papel=cliente"); } catch (e) { avisar(e.message); return; }
  const fica = (l.find((c) => c.id === cliente.id) || {}).pessoa_id;  // unificar é pelo número da pessoa, não do cliente
  if (!fica) { avisar("Cadastro não encontrado. Atualize a lista de clientes."); return; }
  abrirFolha("Unificar cadastros", `<p class="sub">Fica: <b>${esc(cliente.nome)}</b> (código ${cliente.id}). Escolha o cadastro repetido: as vendas e contas dele passam para este e ele some.</p>
    <div class="busca">${ICONE_BUSCA}<input id="upBusca" type="search" placeholder="Nome ou código do repetido"></div>${erroHtml}<div id="upLista"></div>`, (f) => {
    const desenhar = () => {
      const t = semAcento(f.querySelector("#upBusca").value.trim());
      f.querySelector("#upLista").innerHTML = t.length < 2 && !/^\d+$/.test(t) ? "" : lista(l.filter((c) => c.id !== cliente.id && (semAcento(c.nome).includes(t) || String(c.id) === t)).slice(0, 40)
        .map((c) => item(esc(c.nome), `código ${c.id}${c.telefones ? " · " + esc(c.telefones) : ""}`, "", `data-up="${c.id}"`)), "Ninguém encontrado.");
      f.querySelectorAll("[data-up]").forEach((b) => b.onclick = tentar(f.querySelector("#mErro"), async () => {
        const sai = l.find((c) => String(c.id) === b.dataset.up);
        if (!confirm(`Juntar ${sai.nome} (código ${sai.id}) em ${cliente.nome} (código ${cliente.id})?\n\nNão dá para desfazer.`)) return;
        await post("/api/pessoas/unificar", { manter: fica, excluir: sai.pessoa_id }); delete cache.clientes; fecharFolha(); avisar("Cadastros unificados."); if (abaAtual === "clientes") telaClientes();
      }));
    };
    f.querySelector("#upBusca").oninput = desenhar;
    f.querySelector("#upBusca").value = cliente.nome.split(" ")[0]; desenhar();
  });
}

/* ---------- Quem fez o quê (auditoria) e diagnóstico ---------- */
async function telaAuditoria() {
  carregando();
  try {
    const r = await api("/api/auditoria?limite=1000");
    $("conteudo").innerHTML = `<p class="sub">${r.integra ? tag("registro íntegro", COR_OK) : tag("registro alterado por fora", COR_ERRO)} Últimas ${r.registros.length} ações.</p>
      <div class="busca">${ICONE_BUSCA}<input id="auBusca" type="search" placeholder="Usuário ou ação"></div><div id="auLista"></div>`;
    const desenhar = () => { const t = semAcento($("auBusca").value.trim());
      $("auLista").innerHTML = lista(r.registros.filter((x) => !t || semAcento([x.usuario, x.acao, x.detalhe].join(" ")).includes(t))
        .map((x) => item(esc(String(x.acao).replace(/-/g, " ")), `${dataBr(x.quando)} ${esc(String(x.quando).slice(11, 16))} · ${esc(x.usuario || "sistema")}${x.detalhe ? "<br>" + esc(x.detalhe) : ""}`, "", "", "div")), "Nada encontrado."); };
    $("auBusca").oninput = desenhar; desenhar();
  } catch (e) { falhou(e); }
}
// o que o próprio aparelho tem a dizer; funciona até sem conexão. Cada ponto: [título, "ok" | "aviso" | "erro", detalhe, o que fazer]
async function conferirAparelho() {
  const r = [], por = (...x) => r.push(x), dias = (t) => Math.floor((Date.now() - Number(t)) / 864e5);
  if (!sozinho && !demo) {
    const t = performance.now();
    try {
      const x = await pedirLoja("/api/publico"), ms = Math.round(performance.now() - t); if (!x.ok) throw new Error();
      por(ponte ? "Aparelho principal" : "Servidor da loja", "ok", "Respondeu.", "");
      por("Velocidade da conexão", ms < 1500 ? "ok" : "aviso", `${ms} ms para responder.`, "A internet ou o Wi-Fi está lento. Chegue mais perto do roteador ou troque de rede.");
    } catch (e) {
      por(ponte ? "Aparelho principal" : "Servidor da loja", "erro", navigator.onLine ? "Não respondeu." : "Este aparelho está sem internet.", !navigator.onLine ? "Ligue o Wi-Fi ou os dados do celular."
        : ponte ? "Deixe o OpenSAC aberto no aparelho principal, com a tela ligada, e tente de novo." : "Veja se o computador da loja está ligado, com o servidor do OpenSAC aberto, e se o endereço está certo.");
    }
  }
  if (sozinho) {
    const erro = localStorage.getItem("copiaErro"), u = localStorage.getItem("copiaUltima"), fora = localStorage.getItem("copiaFora");
    por("Backup automático", erro ? "erro" : u ? "ok" : "aviso", erro ? "O último não deu certo: " + erro : u ? `Último em ${new Date(Number(u)).toLocaleString("pt-BR")}.` : "Ainda não foi feito nenhum.", "Abra Mais > Cópias de segurança e toque em “Fazer uma cópia agora”.");
    por("Cópia fora deste aparelho", fora && dias(fora) >= COPIA_FORA_DIAS ? "aviso" : "ok", fora && dias(fora) ? `Faz ${dias(fora)} dia(s).` : "Em dia.", "Em Mais > Cópias de segurança, abra uma cópia e guarde no Google Drive, no WhatsApp ou num pen drive.");
    const fica = navigator.storage && navigator.storage.persisted && await navigator.storage.persisted();
    por("Dados protegidos neste navegador", fica ? "ok" : "aviso", fica ? "O navegador não apaga os dados por conta própria." : "Se faltar espaço, o navegador pode apagar os dados.", "Instale o OpenSAC na tela inicial e mantenha a cópia fora do aparelho em dia. Não limpe os dados do navegador.");
  }
  if (navigator.storage && navigator.storage.estimate) {
    const e = await navigator.storage.estimate().catch(() => null), livre = e && e.quota ? e.quota - e.usage : null;
    if (livre !== null) por("Espaço neste aparelho", livre > 3e8 ? "ok" : livre > 5e7 ? "aviso" : "erro", `${tamanhoBr(e.usage)} em uso, ${tamanhoBr(livre)} livres para o OpenSAC.`, "Apague fotos, vídeos ou aplicativos que não usa.");
  }
  const licenca = async (nome) => { try { return (await navigator.permissions.query({ name: nome })).state; } catch (e) { return ""; } };
  if (await licenca("camera") === "denied") por("Câmera", "aviso", "Está bloqueada para o OpenSAC.", "Toque no cadeado ao lado do endereço (ou nos ajustes do celular) e permita a câmera, para ler código de barras.");
  if (!sozinho && !ponte && "Notification" in window && Notification.permission === "denied") por("Avisos no aparelho", "aviso", "Estão bloqueados.", "Permita as notificações do OpenSAC nos ajustes do celular ou do navegador.");
  if (sozinho && Principal.ligado() && !navigator.onLine) por("Outros aparelhos", "aviso", "Sem internet, eles não conseguem se ligar a este.", "Ligue o Wi-Fi ou os dados.");
  if (!("serviceWorker" in navigator) && !demo) por("Abrir sem internet", "aviso", "Este navegador não guarda o aplicativo.", "Use o Chrome, o Edge ou o Safari atualizados, com o endereço começando em https.");
  return r;
}
const ORDEM_ACHADO = { erro: 0, aviso: 1, ok: 2 };
const linhasAchados = (l) => lista([...l].sort((a, b) => ORDEM_ACHADO[a[1]] - ORDEM_ACHADO[b[1]]).map(([titulo, st, detalhe, fazer, itens]) => item(
  `${esc(titulo)} ${st === "ok" ? tag("certo", COR_OK) : tag(st, st === "erro" ? COR_ERRO : COR_ALERTA)}`,
  [esc(detalhe), st === "ok" ? "" : esc(fazer), ...(itens || []).slice(0, 5).map(esc)].filter(Boolean).join("<br>"), "", "", "div")), "");
async function solucionarEntrada() {  // da tela de entrar, para quem não consegue nem chegar no menu
  abrirFolha("Solucionador de problemas", '<p class="vazio">Conferindo…</p>', () => {});
  const l = await conferirAparelho();
  abrirFolha("Solucionador de problemas", `${linhasAchados(l)}<h2>Não consegue entrar?</h2><p class="sub">Confira o usuário e a senha: maiúscula e minúscula fazem diferença na senha. Quem esqueceu pede ao administrador para criar outra em Usuários.</p>
    <button class="botao sec" id="slDeNovo" style="margin-top:10px">Conferir de novo</button>`, (f) => { f.querySelector("#slDeNovo").onclick = solucionarEntrada; });
}
async function telaDiagnostico() {
  carregando();
  const aqui = await conferirAparelho(); let dados = null, erro = "";
  if (pode("diagnostico:ver")) try { dados = await api("/api/diagnostico"); } catch (e) { erro = e.message; }
  if (abaAtual !== "diagnostico") return;
  const ruins = (dados || []).filter((a) => a.status !== "ok"), n = ruins.length + aqui.filter((a) => a[1] !== "ok").length, corrige = pode("diagnostico:corrigir") && ruins.some((a) => a.corrigivel);
  $("conteudo").innerHTML = `<p class="sub">${n ? `${n} ponto(s) para olhar.` : "Tudo certo."}</p>${corrige ? '<button class="botao" id="dgCorr">Corrigir o que dá para corrigir sozinho</button>' : ""}${erroHtml}
    <h2>Este aparelho</h2>${linhasAchados(aqui)}
    ${dados ? `<h2>Dados da loja</h2>${linhasAchados(dados.map((a) => [a.titulo, a.status, a.detalhe, a.sugestao, a.itens]))}` : ""}
    <button class="botao sec" id="dgDeNovo" style="margin-top:12px">Conferir de novo</button><button class="botao sec" id="dgAjuda" style="margin-top:8px">Procurar na ajuda</button>`;
  $("mErro").textContent = erro;
  $("dgDeNovo").onclick = telaDiagnostico; $("dgAjuda").onclick = listaAjudas;
  if (corrige) $("dgCorr").onclick = tentar($("mErro"), async () => { if (!confirm(sozinho ? "Corrigir agora? Uma cópia é guardada antes." : "Corrigir agora? O servidor guarda uma cópia antes.")) return; const r = await post("/api/diagnostico/corrigir", {}); avisar((r.feito || []).join("; ") || "Nada a corrigir."); telaDiagnostico(); });
}
