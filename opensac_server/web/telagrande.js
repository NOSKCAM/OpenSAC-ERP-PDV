/* Tela grande: no computador o mesmo app ganha o menu e a faixa de ícones do programa, listas em tabela e teclas de atalho.
   As telas são as mesmas do celular; aqui só muda o jeito de mostrar. Desliga em Aparência > Tela do computador. */
"use strict";

const telaLarga = matchMedia("(min-width: 1000px)");
const emTabela = () => telaLarga.matches && JSON.parse(localStorage.getItem("aparencia") || "{}").tela !== "celular";
const naoDigita = (el) => !el || !el.matches("input, select, textarea") || el.matches('input[type="search"]');

/* ---------- tabelas ---------- */
// coluna: [título, valor (também usado para ordenar), tipo, html]. tipo: "larga", "num", "din", "data" ou "" (texto)
const fones = (x) => [["Telefone", (p) => p.celular || p.telefone || ""], ["", null, "", x]];
const TABELAS = {
  produtos: { attr: "ver", colunas: [["Código", (p) => p.codigo], ["Descrição", (p) => p.descricao, "larga"], ["Un.", (p) => p.unidade], ["Preço", (p) => p.preco_vigente ?? p.preco, "din"],
    ["Estoque", (p) => p.estoque ?? 0, "num"], ["Grupo", (p) => p.grupo], ["Fabricante", (p) => p.fabricante], ["Código de barras", (p) => p.codigo_barras],
    ["", null, "", (p) => `<button class="add" data-add="${p.id}" aria-label="Pôr no pedido" title="Pôr no pedido">+</button>`]] },
  clientes: { attr: "cli", colunas: [["Código", (c) => c.id, "num"], ["Nome", (c) => c.nome, "larga"], ["Apelido", (c) => c.nome_usual], ["CPF / CNPJ", (c) => c.documento], ["Cidade", (c) => c.localidade], ["Bairro", (c) => c.bairro],
    ...fones((c) => linkFone(c.celular || c.telefone))] },
  fornecedores: { attr: "forn", colunas: [["Código", (c) => c.id, "num"], ["Nome", (c) => c.nome, "larga"], ["Fantasia", (c) => c.nome_usual], ["CPF / CNPJ", (c) => c.documento], ["Cidade", (c) => c.localidade],
    ...fones((c) => linkFone(c.celular || c.telefone))] },
  vendas: { attr: "venda", colunas: [["Nº", (v) => v.numero || v.id, "num"], ["Data", (v) => v.data + " " + (v.hora || ""), "", (v) => dataBr(v.data) + (v.hora ? " " + esc(v.hora.slice(0, 5)) : "")], ["Cliente", (v) => v.cliente || "Consumidor final", "larga"],
    ["Vendedor", (v) => v.vendedor], ["Pagamento", (v) => v.forma], ["Total", (v) => v.total, "din"], ["Situação", (v) => v.situacao, "", (v) => situacao(v.situacao)]] },
  compras: { attr: "comp", colunas: [["Nº", (c) => c.id, "num"], ["Data", (c) => c.data, "data"], ["Fornecedor", (c) => c.fornecedor || "Sem fornecedor", "larga"], ["Nota", (c) => c.documento], ["Total", (c) => c.total, "din"],
    ["Situação", (c) => c.situacao, "", (c) => situacao(c.situacao)]] },
  contas: { attr: "conta", colunas: [["Vencimento", (c) => c.vencimento, "data"], ["Nome", (c) => c.nome, "larga"], ["Documento", (c) => c.documento || (c.origem_id ? "venda " + c.origem_id : "")], ["Parcela", (c) => c.parcela], ["Emissão", (c) => c.emissao, "data"],
    ["Valor", (c) => c.valor, "din"], ["Já pago", (c) => c.pago || 0, "din"], ["Falta", (c) => c.valor - (c.pago || 0), "din"], ["Atraso", (c) => Math.max(0, c.dias_atraso || 0), "num", (c) => ((c.dias_atraso || 0) > 0 ? `<span class="tag erro">${c.dias_atraso} dias</span>` : "")]] },
  feitas: { attr: "feita", colunas: [["Pagamento", (c) => c.data_recebimento, "data"], ["Nome", (c) => c.nome, "larga"], ["Parcela", (c) => c.parcela], ["Vencimento", (c) => c.vencimento, "data"], ["Valor", (c) => c.valor, "din"],
    ["Pago", (c) => c.total_recebido || c.pago || c.valor, "din"], ["Forma", (c) => c.forma_recebimento]] },
  venda: { attr: "item", fixa: true, colunas: [["Código", (i) => i.produto.codigo], ["Descrição", (i) => i.produto.descricao, "larga"], ["Un.", (i) => i.produto.unidade],
    ["Quantidade", (i) => i.qtd, "num", (i) => `<div class="qtd"><button data-menos="${i.produto.id}" aria-label="Menos">−</button><span class="num">${qtdBr(i.qtd)}</span><button data-mais="${i.produto.id}" aria-label="Mais">+</button></div>`],
    ["Preço", (i) => precoVenda(i.produto), "din"], ["Desconto", (i) => i.desconto || 0, "din"], ["Total", (i) => arredondar(precoVenda(i.produto) * i.qtd) - (i.desconto || 0), "din"]] },
};
const ordemDe = {}, marcadaEm = {};
const comparar = (a, b) => (typeof a === "number" && typeof b === "number" ? a - b : String(a ?? "").localeCompare(String(b ?? ""), "pt-BR", { numeric: true }));
function celula([, valor, tipo, html], x) {
  if (html) return html(x);
  const v = valor(x);
  return tipo === "din" ? brl(v) : tipo === "data" ? (v ? dataBr(v) : "") : tipo === "num" ? qtdBr(v) : esc(v ?? "");
}
function grade(nome, dados) {
  const { attr, colunas, fixa } = TABELAS[nome], ordem = ordemDe[nome], id = (x) => (x.produto ? x.produto.id : x.id);
  const alinha = (t) => (t === "num" || t === "din" ? "d" : t === "larga" ? "larga" : "");
  const linhas = ordem ? dados.slice().sort((a, b) => comparar(colunas[ordem.c][1](a), colunas[ordem.c][1](b)) * (ordem.desce ? -1 : 1)) : dados;
  return `<div class="grade-pc"><table data-grade="${nome}"><thead><tr>${colunas.map((c, n) => `<th class="${alinha(c[2])}"${ordem && ordem.c === n ? ` aria-sort="${ordem.desce ? "descending" : "ascending"}"` : ""}>${
    fixa || !c[1] ? `<span>${c[0]}</span>` : `<button data-ordem="${n}" title="Ordenar por ${c[0].toLowerCase()}">${c[0]}${ordem && ordem.c === n ? (ordem.desce ? " ▼" : " ▲") : ""}</button>`}</th>`).join("")}</tr></thead>
    <tbody>${linhas.slice(0, fixa ? undefined : mostrar).map((x) => `<tr class="linha-pc${marcadaEm[nome] === String(id(x)) ? " marcada" : ""}" data-${attr}="${id(x)}">${
      colunas.map((c) => { const h = celula(c, x); return `<td class="${alinha(c[2])}"${c[3] ? "" : ` title="${h}"`}>${h}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function marcar(linha) {
  const t = linha.closest("[data-grade]"), nome = t.dataset.grade;
  t.querySelectorAll(".marcada").forEach((l) => l.classList.remove("marcada"));
  linha.classList.add("marcada"); marcadaEm[nome] = linha.dataset[TABELAS[nome].attr];
  linha.scrollIntoView({ block: "nearest" });
}
const marcada = () => $("conteudo").querySelector(".linha-pc.marcada");
// um clique marca, dois abrem (no toque, um já abre). O segundo clique segue para a própria tela, que sabe o que abrir.
document.addEventListener("click", (ev) => {
  const linha = ev.target.closest(".linha-pc");
  if (!linha || !ev.isTrusted || ev.target.closest("a, button")) return;
  marcar(linha);
  if (ev.pointerType !== "touch" && ev.detail !== 2) ev.stopPropagation();
}, true);
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-ordem]");
  if (!b) return;
  const nome = b.closest("[data-grade]").dataset.grade, c = Number(b.dataset.ordem), o = ordemDe[nome];
  ordemDe[nome] = { c, desce: !!o && o.c === c && !o.desce };
  $("conteudo").querySelector(".busca input").dispatchEvent(new Event("input"));  // a tela se redesenha pela própria busca
});

/* ---------- menu e faixa de ícones ---------- */
const FAIXA = [["inicio", "Início"], ["vender", "Vender"], ["vendas", "Vendas"], ["produtos", "Produtos"], ["clientes", "Clientes"], ["contas:receber", "A receber"], ["contas:pagar", "A pagar"], ["compras", "Compras"],
  ["devolucao", "Devolução"], ["caixa", "Caixa"], ["banco", "Banco"], ["promocoes", "Promoções"], ["listas", "Listas"], ["relatorios", "Relatórios"], ["config", "Ajustes"]];
// "tela", "contas:modo", "fer:ferramenta" ou "acao:nome"; null = linha separadora. Só aparece o que a pessoa pode usar.
const MENU_PC = [
  ["Cadastro", ["produtos", "promocoes", "tabelas", null, "clientes", "fornecedores", "telefones", null, "fer:adm", "fer:codigos"]],
  ["Movimentação", ["vender", "vendas", "devolucao", null, "contas:receber", "contas:pagar", "contas:atrasos", "caixa", "banco", "boletos", "cheques", "cartoes", null, "compras", "listas", "inventario", "conferencia", "saidas"]],
  ["Relatórios", ["relatorios", "etiquetas", "lembretes", null, "fer:pedidos", "fer:romaneio"]],
  ["Ferramentas", ["config", "ramo", "aparencia", "notificacoes", null, "usuarios", "auditoria", "diagnostico", "remoto", "copias", "aparelhos", null, "fer:recibo", "fer:promissoria", "fer:duplicata", null, "fer:lote", "fer:importar", "fer:ofx", "fer:tecnobyte", "ferramentas", null, "acao:calculadora", "acao:conta"]],
  ["Ajuda", ["acao:ajuda", "acao:manual", "acao:atalhos"]]];
const ACOES_PC = { calculadora: ["Calculadora", () => calculadoraPc(), "Ctrl+Alt+C"], conta: ["Sua conta e sair", () => folhaConta()], ajuda: ["Ajuda desta tela", () => abrirAjuda(abaAtual), "F1"],
  manual: ["Manual do OpenSAC", () => abrirManual()], atalhos: ["Teclas de atalho", () => atalhosPc()] };
const NOMES_PC = { "contas:receber": "Contas a receber", "contas:pagar": "Contas a pagar", "contas:atrasos": "Contas em atraso", ferramentas: "Todas as ferramentas", vendas: "Vendas realizadas", clientes: "Clientes" };
function podeAbrir(chave) {
  const [tipo, nome] = chave.split(":");
  if (tipo === "acao") return true;
  if (tipo === "fer") return ferramentaLiberada(FERRAMENTAS.flatMap(([, l]) => l).find((i) => i[0] === nome));
  const daBarra = document.querySelector(`.abas [data-aba="${tipo}"]`);
  return daBarra ? !daBarra.hidden : opcoesMais().some(([k]) => k === tipo);
}
const nomeDe = (chave) => { const [tipo, nome] = chave.split(":"); return tipo === "acao" ? ACOES_PC[nome][0] : tipo === "fer" ? FERRAMENTAS.flatMap(([, l]) => l).find((i) => i[0] === nome)[1] : NOMES_PC[chave] || TELAS[tipo]; };
function abrirPc(chave) {
  const [tipo, nome] = chave.split(":");
  fecharMenuPc();
  if (tipo === "acao") { ACOES_PC[nome][1](); return; }
  if (tipo === "contas") modoContas = nome;
  if (tipo !== "fer") { irPara(tipo); return; }
  if (abaAtual !== "ferramentas") irPara("ferramentas");
  $("conteudo").querySelector(`[data-fer="${nome}"]`).click();
}
function fecharMenuPc() { document.querySelectorAll(".menu-pc .caixa").forEach((c) => c.remove()); document.querySelectorAll(".menu-pc .abre").forEach((b) => b.setAttribute("aria-expanded", "false")); }
let menuAbertoEm = 0;  // passar o mouse já abre: o clique logo em seguida não pode fechar
function abrirMenuPc(botao) {
  menuAbertoEm = Date.now();
  fecharMenuPc();
  const itens = MENU_PC.find(([t]) => t === botao.textContent)[1].filter((k) => k === null || podeAbrir(k));
  const caixa = document.createElement("div"); caixa.className = "caixa"; caixa.setAttribute("role", "menu");
  caixa.innerHTML = itens.filter((k, n) => k || (n && itens[n - 1] && itens.slice(n).some(Boolean))).map((k) => (k ? `<button role="menuitem" data-pc="${k}">${nomeDe(k)}${k.startsWith("acao:") && ACOES_PC[k.slice(5)][2] ? `<kbd>${ACOES_PC[k.slice(5)][2]}</kbd>` : ""}</button>` : "<hr>")).join("");
  botao.after(caixa); botao.setAttribute("aria-expanded", "true");
}
const TRACO_PAGAR = '<path d="M6 2h9l5 5v15H6zM15 2v5h5M10 12h6M10 17h6"/>';  // “A pagar”: papel com sinal de menos, diferente do “A receber”
let faixaPronta = "";
function aplicarTelaGrande() {
  const raiz = document.documentElement, ligada = emTabela();
  raiz.classList.toggle("grande", ligada); raiz.dataset.tela = abaAtual;
  if (!ligada) return;
  const itens = FAIXA.filter(([k]) => podeAbrir(k)), chave = grupoIcones() + itens.map(([k]) => k);
  if (chave !== faixaPronta) {
    faixaPronta = chave;
    const tracos = Object.fromEntries(opcoesMais().map(([k, , , t]) => [k, t]));
    $("faixaPc").innerHTML = itens.map(([k, t]) => { const tela = k === "contas:pagar" ? "pagar" : k.split(":")[0]; return `<button data-pc="${k}" title="${t}">${iconeTela(tela, tela === "pagar" ? TRACO_PAGAR : TRACO_BARRA[tela] || tracos[tela])}<span>${t}</span></button>`; }).join("");
  }
  const atual = abaAtual === "contas" ? "contas:" + (modoContas === "pagar" ? "pagar" : "receber") : abaAtual;
  $("faixaPc").querySelectorAll("button").forEach((b) => { if (b.dataset.pc === atual) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
}
function aoTrocarTela() {
  aplicarTelaGrande();
  const busca = $("conteudo").querySelector(".busca input");
  if (emTabela() && busca && !document.activeElement?.closest(".menu-pc")) busca.focus({ preventScroll: true });
}
(() => {
  const menu = document.createElement("nav"), faixa = document.createElement("nav");
  menu.className = "menu-pc"; menu.setAttribute("aria-label", "Menu");
  menu.innerHTML = MENU_PC.map(([t]) => `<div><button class="abre" aria-haspopup="menu" aria-expanded="false">${t}</button></div>`).join("");
  faixa.className = "faixa-pc"; faixa.id = "faixaPc"; faixa.setAttribute("aria-label", "Atalhos");
  document.querySelector(".topo img").after(menu); document.querySelector(".topo").after(faixa);
  document.addEventListener("click", (ev) => {
    const abre = ev.target.closest(".menu-pc .abre"), vai = ev.target.closest(".menu-pc [data-pc], .faixa-pc [data-pc]");
    if (vai) abrirPc(vai.dataset.pc); else if (abre && abre.getAttribute("aria-expanded") !== "true") abrirMenuPc(abre); else if (!abre || Date.now() - menuAbertoEm > 600) fecharMenuPc();
  });
  menu.addEventListener("mouseover", (ev) => { const b = ev.target.closest(".abre"); if (b && menu.querySelector(".caixa") && b.getAttribute("aria-expanded") !== "true") abrirMenuPc(b); });
  menu.addEventListener("keydown", (ev) => {
    const abres = [...menu.querySelectorAll(".abre")], itens = [...menu.querySelectorAll(".caixa button")], n = itens.indexOf(document.activeElement);
    if (["ArrowDown", "ArrowUp"].includes(ev.key)) {
      if (!itens.length) { abrirMenuPc(document.activeElement); menu.querySelector(".caixa button").focus(); }
      else itens[(n + (ev.key === "ArrowDown" ? 1 : n < 0 ? 0 : -1) + itens.length) % itens.length].focus();
    } else if (["ArrowLeft", "ArrowRight"].includes(ev.key)) {
      const atual = abres.findIndex((b) => b.parentElement.contains(document.activeElement)), b = abres[(atual + (ev.key === "ArrowRight" ? 1 : -1) + abres.length) % abres.length], tinha = itens.length;
      b.focus(); if (tinha) { abrirMenuPc(b); menu.querySelector(".caixa button").focus(); }
    } else return;
    ev.preventDefault(); ev.stopPropagation();
  });
  telaLarga.addEventListener("change", () => {
    aplicarTelaGrande();
    if (!$("telaApp").hidden && !$("camadaFolha").firstChild) irPara(abaAtual);
  });
})();

/* ---------- teclas ---------- */
const ATALHOS_PC = [["F1", "Ajuda da tela"], ["F2", "Vender: ir para o pagamento. Contas: receber ou pagar a conta marcada"], ["F3", "Cadastrar cliente novo"], ["F7", "Vender: tabela de preço"],
  ["Ctrl + L", "Localizar (em Vender, localiza uma venda)"], ["Insert", "Novo cadastro na tela aberta"], ["Ctrl + Insert", "Vender: começar uma venda nova"], ["↑ ↓", "Escolher na lista"],
  ["Enter ou dois cliques", "Abrir o que está marcado"], ["Ctrl + Delete", "Vender: tirar o item marcado"], ["Ctrl + S", "Salvar a janela aberta"], ["Esc", "Fechar a janela"], ["Ctrl + Alt + C", "Calculadora"]];
function atalhosPc() { abrirFolha("Teclas de atalho", `<div class="lista">${ATALHOS_PC.map(([t, o]) => `<div class="item"><div class="meio">${o}</div><div class="lado"><b>${t}</b></div></div>`).join("")}</div>`); }
const BOTAO_NOVO = "#novoProd, #novoCli, #novoForn, #novaComp, #cNova, #novoCheq";
function andar(passo) {  // setas: sugestões do Vender primeiro, depois a tabela da tela
  const sugestoes = [...$("conteudo").querySelectorAll("#vSugestoes [data-p]")], linhas = sugestoes.length ? sugestoes : [...$("conteudo").querySelectorAll(".linha-pc")];
  if (!linhas.length) return false;
  const n = linhas.findIndex((l) => l.classList.contains("marcada")), alvo = linhas[Math.max(0, Math.min(linhas.length - 1, n < 0 ? (passo > 0 ? 0 : linhas.length - 1) : n + passo))];
  if (!sugestoes.length) { marcar(alvo); return true; }
  sugestoes.forEach((l) => l.classList.toggle("marcada", l === alvo));
  return true;
}
function vendaNovaPc() {
  if (carrinho.itens.size && !confirm("Começar uma venda nova? Os itens desta venda serão tirados.")) return;
  carrinho.itens.clear(); for (const k of ["pedCli", "pedObs", "tabela"]) delete vendaAtual[k];
  irPara("vender");
}
function teclaPc(ev) {
  const t = ev.key, c = ev.ctrlKey || ev.metaKey, em = document.activeElement, folha = $("camadaFolha").querySelector(".folha");
  if (c && ev.altKey) { if (t.toLowerCase() !== "c") return false; calculadoraPc(); return true; }
  if (c && t.toLowerCase() === "s") {
    const b = folha ? [...folha.querySelectorAll(".botao:not(.sec):not(:disabled)")].filter((x) => x.offsetParent) : [];
    if (b.length === 1 && !ev.repeat) b[0].click();
    return true;  // nunca abre o "salvar página" do navegador
  }
  if (t === "F1") { if (!folha) abrirAjuda(abaAtual); return true; }
  if (folha || ev.repeat && !t.startsWith("Arrow")) return false;
  if (c && t.toLowerCase() === "l") { if (abaAtual === "vender") irPara("vendas"); const b = $("conteudo").querySelector(".busca input"); if (b) { b.focus(); b.select(); } return true; }
  if (t === "F2" && !ev.shiftKey) { if ($("vPagar")) $("vPagar").click(); else if (abaAtual === "contas" && marcada()) marcada().click(); return true; }
  if (t === "F3") { if (pode("clientes:editar")) fichaCliente(null); return true; }
  if (t === "F7" && $("vTab")) { $("vTab").focus(); return true; }
  if (t === "Insert") { if (abaAtual === "vender") { if (c) vendaNovaPc(); } else { const b = $("conteudo").querySelector(BOTAO_NOVO); if (b) b.click(); } return true; }
  if (c && t === "Delete" && abaAtual === "vender" && marcada()) { carrinho.itens.delete(Number(marcada().dataset.item)); desenharItens(); return true; }
  if (c || ev.altKey || !naoDigita(em) || em && em.closest(".menu-pc")) return false;
  if (t === "ArrowDown" || t === "ArrowUp") return andar(t === "ArrowDown" ? 1 : -1);
  if (t === "Enter" && !(em && em.closest("button, a"))) {
    const s = $("conteudo").querySelector("#vSugestoes .marcada");
    if (s) { s.click(); return true; }
    if (abaAtual === "vender" && em && em.id === "vBusca" && em.value.trim()) return false;  // código exato: a própria tela põe o item
    if (marcada()) { marcada().click(); return true; }
  }
  return false;
}
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") { fecharMenuPc(); return; }
  if (!emTabela() || $("telaApp").hidden || document.querySelector("dialog[open]")) return;
  if (teclaPc(ev)) { ev.preventDefault(); ev.stopPropagation(); }
}, true);
// Enter com parte do nome: o código exato já entrou; sobrou lista, então marca a primeira e o próximo Enter põe
document.addEventListener("keydown", (ev) => { if (emTabela() && ev.key === "Enter" && ev.target.id === "vBusca" && !$("conteudo").querySelector("#vSugestoes .marcada")) andar(1); });

/* ---------- calculadora ---------- */
function calcular(texto) {  // + - × ÷ e parênteses, sem executar código
  const s = texto.replace(/\s/g, "").replace(/\.(?=\d{3}(\D|$))/g, "").replace(/,/g, ".").replace(/[x×]/gi, "*").replace(/÷/g, "/"); let i = 0;
  const fator = () => {
    if (s[i] === "-") { i++; return -fator(); }
    if (s[i] === "(") { i++; const v = soma(); if (s[i++] !== ")") throw new Error("Falta fechar o parêntese."); return v; }
    const m = /^\d*\.?\d+|^\d+\.?/.exec(s.slice(i)); if (!m) throw new Error("Conta incompleta."); i += m[0].length;
    if (s[i] === "%") { i++; return Number(m[0]) / 100; }
    return Number(m[0]);
  };
  const vezes = () => { let v = fator(); while (s[i] === "*" || s[i] === "/") { const op = s[i++], b = fator(); if (op === "/" && !b) throw new Error("Não dá para dividir por zero."); v = op === "*" ? v * b : v / b; } return v; };
  const soma = () => { let v = vezes(); while (s[i] === "+" || s[i] === "-") v = s[i++] === "+" ? v + vezes() : v - vezes(); return v; };
  const r = soma(); if (i < s.length) throw new Error("Conta incompleta."); return Math.round(r * 1e8) / 1e8;
}
function calculadoraPc() {
  abrirFolha("Calculadora", `<input class="campo-ent grande num" id="calcConta" autocomplete="off" aria-label="Conta" style="text-align:right"><div class="erro" id="calcErro" role="alert"></div>
    <div class="calc-pc">${["7", "8", "9", "÷", "4", "5", "6", "×", "1", "2", "3", "-", "0", ",", "%", "+", "(", ")", "C", "="].map((b) => `<button data-calc="${b}">${b}</button>`).join("")}</div>`, (f) => {
    const e = f.querySelector("#calcConta"), erro = f.querySelector("#calcErro");
    const conta = () => { erro.textContent = ""; if (!e.value.trim()) return; try { e.value = String(calcular(e.value)).replace(".", ","); } catch (x) { erro.textContent = x.message; } };
    f.querySelectorAll("[data-calc]").forEach((b) => b.onclick = () => { if (b.dataset.calc === "C") e.value = ""; else if (b.dataset.calc === "=") conta(); else e.value += b.dataset.calc; e.focus(); });
    e.onkeydown = (ev) => { if (ev.key === "Enter" || ev.key === "=") { ev.preventDefault(); conta(); } };
    e.focus();
  });
}
