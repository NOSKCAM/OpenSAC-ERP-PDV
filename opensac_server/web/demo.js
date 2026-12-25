"use strict";
// Modo de teste: o app funciona sem servidor, com dados de exemplo guardados só neste aparelho.
// Nada daqui vai para loja nenhuma. Sair do modo de teste apaga tudo.
(function () {
  const CHAVE = "demo_dados";
  const hoje = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
  const diasAtras = (n) => { const d = new Date(); d.setDate(d.getDate() - n); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
  const r2 = (v) => Math.round(v * 100) / 100;

  /* mesma regra do servidor: valor maior que zero, e a sangria não passa do dinheiro da gaveta */
  const horaLocal = () => new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 19);
  function movimentarCaixa(tipo, valor, motivo) {
    if (!d.caixa) erro("o caixa está fechado");
    const v = r2(Number(valor) || 0), ha = GET["/api/caixa/resumo"]().esperado.dinheiro;
    if (v < 0) erro("valor não pode ser negativo");
    if (!v) erro("o valor precisa ser maior que zero");
    if (tipo === "sangria" && v > ha + 0.005) erro(`sangria maior que o dinheiro do caixa (${ha.toLocaleString("pt-BR", { style: "currency", currency: "BRL" })})`);
    d.caixa[tipo === "sangria" ? "sangrias" : "suprimentos"] = r2(d.caixa[tipo === "sangria" ? "sangrias" : "suprimentos"] + v);
    (d.caixa.movimentos ||= []).push({ id: d.caixa.movimentos.length + 1, tipo, valor: v, motivo: motivo || "", quando: horaLocal(), usuario: "" });
    return { id: d.caixa.movimentos.length };
  }

  function inicial() {
    const produtos = [
      ["Arroz branco 5kg", 25.9, 40, "7891000100103"], ["Feijão carioca 1kg", 8.5, 3, "7891000200204"],
      ["Café torrado 500g", 18.9, 25, "7891000300305"], ["Açúcar cristal 2kg", 9.75, 30, "7891000400406"],
      ["Óleo de soja 900ml", 7.49, 2, "7891000500507"], ["Macarrão espaguete 500g", 4.99, 60, "7891000600608"],
      ["Leite integral 1L", 5.39, 48, "7891000700709"], ["Sabão em pó 1kg", 12.9, 15, "7891000800800"]]
      .map(([descricao, preco, estoque, codigo_barras], i) => ({ id: i + 1, codigo: String(i + 1), descricao, preco, estoque,
        codigo_barras, unidade: "UN", estoque_minimo: 5, ativo: 1 }));
    const clientes = [["Maria da Silva", "81999990001"], ["João Pereira", "81988880002"], ["Ana Souza", "81977770003"]]
      .map(([nome, celular], i) => ({ id: i + 1, nome, celular, ativo: 1 }));
    return { produtos, clientes, vendedores: [{ id: 1, nome: "Vendedor exemplo", ativo: 1 }], vendas: [], caixa: null, caixas: 0,
      usuarios: [{ login: "teste", nome: "Você (administrador)", papel: "admin", ativo: 1 }, { login: "carla", nome: "Carla (vendedora)", papel: "vendedor", ativo: 1 }],
      acesso: {},
      config: { pdv_imprimir_ao_concluir: "1", devolucao_atualizar_data: "0", venda_bloquear_desc_promo: "0", venda_estornar_com_devolucao: "0", venda_rodape_html: "", orcamento_rodape_html: "", pedido_layout: "", recibo_layout: "", carne_layout: "", promissoria_layout: "",
        compra_frete_automatico: "0", produto_sem_vinculo_para_todos: "0", backup_criptografado: "0", empresa_nome: "Loja de exemplo", empresa_documento: "", empresa_ie: "", empresa_endereco: "", empresa_telefone: "", empresa_email: "",
        venda_exige_vendedor: "1", venda_sem_estoque: "1", venda_imprimir_ao_concluir: "0", venda_alterar_preco: "0", venda_preco_zerado: "0",
        venda_alterar_data: "0", conferencia_quantidade: "0", venda_desconto_maximo: "100", pagamento_dividido: "original", venda_titulo: "", venda_rodape: "",
        caixa_obrigatorio: "0", caixa_troco_padrao: "", juros_padrao: "3", crediario_parcelas: "1", crediario_prazo_inicial: "30",
        crediario_intervalo: "30", crediario_bloquear_limite: "0", crediario_bloquear_atraso: "1", crediario_dia_fixo: "0", crediario_mesmo_dia: "0", pagar_data_futura: "0", devolucao_alterar_data: "0", crediario_atraso_max: "0", crediario_alterar_data_receb: "0",
        taxa_debito: "0", taxa_credito: "0", taxa_pix: "0", cartao_dias_debito: "1", cartao_dias_credito: "30", pix_chave: "", pix_nome: "", pix_cidade: "",
        backup_automatico: "1", backup_hora: "22:00", backup_manter: "7", backup_sugerir_ao_sair: "1",
        boleto_local_pagamento: "Pagável em qualquer banco até o vencimento", boleto_especie: "DM", boleto_aceite: "N",
        boleto_instrucao1: "", boleto_instrucao2: "", boleto_instrucao3: "" },
      titulos: [{ id: 1, tipo: "receber", parte: 1, parcela: 1, valor: 150, pago: 0, quitado: 0, vencimento: diasAtras(20), juro_mensal: 3 },
                { id: 2, tipo: "receber", parte: 2, parcela: 2, valor: 80, pago: 0, quitado: 0, vencimento: hoje(), juro_mensal: 3 },
                { id: 3, tipo: "pagar", parte: 0, parcela: 1, valor: 320, pago: 0, quitado: 0, vencimento: diasAtras(-5), juro_mensal: 0, nome: "Distribuidora exemplo" }] };
  }
  function relatorio(q) {  // "Ver na tela" no modo de teste
    const col = (chave, rotulo, tipo) => ({ chave, rotulo, tipo }), soma = (l, c) => r2(l.reduce((s, x) => s + (x[c] || 0), 0));
    if (q.get("nome") === "estoque") {
      const linhas = d.produtos.map((p) => ({ codigo: p.codigo, descricao: p.descricao, estoque: p.estoque, preco: p.preco, total: r2(p.estoque * p.preco) }));
      return { colunas: [col("codigo", "Código"), col("descricao", "Produto"), col("estoque", "Estoque", "num"), col("preco", "Preço", "brl"), col("total", "Total", "brl")], linhas, totais: { total: soma(linhas, "total") } };
    }
    const linhas = d.vendas.filter((v) => v.situacao === "concluída" && (!q.get("de") || v.data >= q.get("de")) && (!q.get("ate") || v.data <= q.get("ate")))
      .map((v) => ({ id: v.id, data: v.data, cliente: v.cliente || "Consumidor final", total: v.total }));
    return { colunas: [col("id", "Nº"), col("data", "Data", "data"), col("cliente", "Cliente"), col("total", "Total", "brl")], linhas, totais: linhas.length ? { total: soma(linhas, "total") } : {} };
  }
  let d = JSON.parse(localStorage.getItem(CHAVE) || "null") || inicial();
  const guardar = () => localStorage.setItem(CHAVE, JSON.stringify(d));
  const erro = (m) => { throw new Error(m); };
  const nomeParte = (t) => t.nome || (d.clientes.find((c) => c.id === t.parte) || {}).nome || "";
  const atraso = (t) => Math.max(0, Math.round((new Date(hoje()) - new Date(t.vencimento)) / 864e5));
  const calc = (t) => {
    const saldo = r2(t.valor - t.pago), dias = atraso(t), juro = r2(saldo * (t.juro_mensal / 100) * dias / 30);
    return { titulo_id: t.id, valor: saldo, juro, desconto: 0, total: r2(saldo + juro), dias_atraso: dias };
  };
  const somar = (lista) => ({ quantidade: lista.length, valor: r2(lista.reduce((s, t) => s + t.valor - t.pago, 0)) });
  const novoId = (lista) => lista.reduce((m, x) => Math.max(m, x.id), 0) + 1;
  const DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];
  const mins = (h) => { const [a, b] = h.split(":").map(Number); return a * 60 + b; };
  function situacao(login) {
    d.acesso = d.acesso || {};
    const a = d.acesso[login] || { horarios: [] };
    const agora = new Date(), dia = (agora.getDay() + 6) % 7, minuto = agora.getHours() * 60 + agora.getMinutes();
    const iso = (x) => { const y = new Date(x); y.setMinutes(y.getMinutes() - y.getTimezoneOffset()); return y.toISOString().slice(0, 19); };
    const lib = a.liberado_ate && a.liberado_ate > iso(agora) ? a.liberado_ate : null;
    const no = a.horarios.some((f) => f.dia === dia && mins(f.inicio) <= minuto && minuto < mins(f.fim));
    let proximo = null;
    if (!no) for (let p = 0; p < 8 && !proximo; p++) {
      const dd = (dia + p) % 7;
      const f = a.horarios.find((x) => x.dia === dd && (p || mins(x.inicio) > minuto));
      if (f) proximo = `${p === 0 ? "hoje" : p === 1 ? "amanhã" : DIAS[dd]} às ${f.inicio}`;
    }
    return { restrito: a.horarios.length > 0, no_horario: no, liberado_ate: lib, liberado_por: lib ? "teste" : null,
      permitido: !a.horarios.length || no || !!lib, proximo, horarios: a.horarios.slice().sort((x, y) => x.dia - y.dia || mins(x.inicio) - mins(y.inicio)) };
  }
  const FORMAS = { dinheiro: "Dinheiro", pix: "PIX", debito: "Cartão de débito", credito: "Cartão de crédito", cheque: "Cheque à vista", crediario: "Crediário" };

  const GET = {
    "/api/eu": () => ({ login: "teste", papel: "admin", permissoes: ["*"], canal: "app", acesso: null }),
    "/api/usuarios": () => ({ usuarios: d.usuarios || inicial().usuarios }),
    "/api/acesso": (q) => situacao(q.get("login")),
    "/api/configuracoes": () => ({ ...(d.config || inicial().config) }),
    "/api/painel": () => {
      const abertas = d.titulos.filter((t) => !t.quitado);
      const doDia = d.vendas.filter((v) => v.data === hoje() && v.situacao === "concluída");
      return { vendas_hoje: { quantidade: doDia.length, total: r2(doDia.reduce((s, v) => s + v.total, 0)) },
        receber_hoje: somar(abertas.filter((t) => t.tipo === "receber" && t.vencimento === hoje())),
        receber_atrasado: somar(abertas.filter((t) => t.tipo === "receber" && t.vencimento < hoje())),
        pagar_hoje: somar(abertas.filter((t) => t.tipo === "pagar" && t.vencimento === hoje())),
        pagar_atrasado: somar(abertas.filter((t) => t.tipo === "pagar" && t.vencimento < hoje())),
        estoque_baixo: d.produtos.filter((p) => p.estoque < p.estoque_minimo) };
    },
    "/api/produtos": () => d.produtos.map((p) => ({ ...p, preco_vigente: p.preco })),
    "/api/clientes": () => d.clientes,
    "/api/vendedores": () => d.vendedores,
    "/api/produtos/proximo-codigo": () => ({ codigo: String(novoId(d.produtos)) }),
    "/api/vendas/proximo": () => ({ numero: novoId(d.vendas) }),
    "/api/vendas": (q) => {
      if (q.get("id")) {
        const v = d.vendas.find((x) => x.id === Number(q.get("id"))) || erro("venda não existe");
        return { ...v, cliente: v.cliente ? { nome: v.cliente } : null };
      }
      const t = (q.get("texto") || "").toLowerCase();
      return d.vendas.filter((v) => (!q.get("de") || v.data >= q.get("de")) && (!q.get("ate") || v.data <= q.get("ate"))
        && (!t || String(v.id) === t || (v.cliente || "").toLowerCase().includes(t))).slice().reverse();
    },
    "/api/contas/lista": (q) => d.titulos.filter((t) => t.tipo === q.get("tipo") && (q.get("situacao") === "recebidas" ? t.quitado : !t.quitado)
      && (!q.get("parte_id") || String(t.parte) === q.get("parte_id"))).map((t) => {
        const c = t.quitado ? null : calc(t);
        return { ...t, nome: nomeParte(t), dias_atraso: atraso(t), origem_id: t.venda_id || null,
                 emissao: t.emissao || (d.vendas.find((v) => v.id === t.venda_id) || {}).data || null,
                 saldo: r2(t.valor - (t.pago || 0)), total: c ? c.total : null };
      }),
    "/api/contas/calcular": (q) => calc(d.titulos.find((t) => t.id === Number(q.get("titulo_id")))),
    "/api/caixa/aberto": () => ({ caixa: d.caixa, obrigatorio: false, troco_padrao: "" }),
    "/api/caixa/resumo": (q) => {
      const c = [d.caixa, ...(d.caixasFechados || [])].find((x) => x && (!q || !q.get("id") || x.id === Number(q.get("id")))) || erro("caixa fechado");
      const vendas = {}, esperado = {};
      for (const v of d.vendas.filter((x) => x.caixa_id === c.id && x.situacao === "concluída"))
        for (const p of v.partes || [{ forma: v.forma, valor: v.total }]) vendas[p.forma] = r2((vendas[p.forma] || 0) + p.valor);
      for (const f of ["dinheiro", "pix", "debito", "credito", "cheque"]) esperado[f] = r2((vendas[f] || 0) + (c.recebido[f] || 0) - ((c.pago || {})[f] || 0));
      esperado.dinheiro = r2(esperado.dinheiro + c.troco_inicial + c.suprimentos - c.sangrias);
      const linhas = Object.keys(esperado).map((f) => ({ forma: f, nome: FORMAS[f], vendas: vendas[f] || 0, recebido: c.recebido[f] || 0, pago: (c.pago || {})[f] || 0, esperado: esperado[f], conferir: true }));
      if (vendas.crediario) linhas.push({ forma: "crediario", nome: "Crediário", vendas: vendas.crediario, conferir: false });
      const qtd = d.vendas.filter((x) => x.caixa_id === c.id);
      return { caixa: c, linhas, esperado, movimentos: c.movimentos || [], sangrias: c.sangrias, suprimentos: c.suprimentos, vendas: qtd.filter((v) => v.situacao === "concluída").length,
        estornadas: qtd.filter((v) => v.situacao === "estornada").length,
        total_vendido: r2(Object.values(vendas).reduce((s, v) => s + v, 0)) };
    },
    "/api/notificacoes": () => ({ chave: "", inscrito: false, venda_minima: 500, hora_resumo: "08:00",
      eventos: { venda_grande: true, venda_estornada: true, caixa: true, contas_do_dia: true, estoque_baixo: true, impressao_erro: true, fora_horario: true, backup: false },
      lista: [["venda_grande", "Venda grande", "Venda concluída a partir do valor escolhido"], ["venda_estornada", "Venda estornada", "Alguém estornou (cancelou) uma venda"],
        ["caixa", "Caixa aberto e fechado", "Quem abriu ou fechou e a diferença no fechamento"], ["contas_do_dia", "Contas do dia", "Resumo de manhã: a receber hoje, atrasadas e a pagar hoje"],
        ["estoque_baixo", "Estoque baixo", "Produto vendido que ficou no estoque mínimo ou abaixo"], ["impressao_erro", "Impressão com erro", "O que você mandou imprimir pelo celular não saiu"],
        ["fora_horario", "Tentativa fora do horário", "Usuário tentou entrar no app fora do horário dele"], ["backup", "Backup", "Backup automático feito ou com problema"]]
        .map(([id, titulo, texto]) => ({ id, titulo, texto })) }),
    "/api/preferencias": () => ({ conferencia_quantidade: (d.config || {}).conferencia_quantidade || "0", empresa_nome: "Loja de exemplo", taxa_credito: "0", taxa_debito: "0", taxa_pix: "0", pagamento_dividido: ((d.config || {}).pagamento_dividido || "original"),
      crediario_parcelas: "1", crediario_alterar: "1", crediario_prazo_inicial: "30", crediario_intervalo: "30", textos_limite_original: "1",
      venda_exige_vendedor: "1", caixa_obrigatorio: "0" }),
    "/api/bandeiras": () => ({ administradoras: [{ id: 1, nome: "Cielo", ativo: 1, vendas: 0 }, { id: 2, nome: "Stone", ativo: 1, vendas: 0 }], por_bandeira: (d.config || {}).cartao_por_bandeira === "1", bandeiras: lst("bandeiras", () => [
      { id: 1, nome: "Visa", taxa_debito: 1.5, taxa_credito: 3.2, dias_debito: 1, dias_credito: 30, ativo: 1, vendas: 0 },
      { id: 2, nome: "Mastercard", taxa_debito: 1.6, taxa_credito: 3.4, dias_debito: 1, dias_credito: 30, ativo: 1, vendas: 0 }]) }),
    // QR de exemplo: NÃO é um Pix de verdade (só mostra como fica)
    "/api/pix": () => ({ codigo: "OpenSAC modo de teste: este codigo nao e um Pix de verdade", matriz: ["111111100110101110010111001111111","100000100001100101101111001000001","101110100011101001110011001011101","101110100000110100110001101011101","101110100011010010100101001011101","100000101001011000111010101000001","111111101010101010101010101111111","000000000011000001010101000000000","100101101000001110001110110100000","111110011001101011001100111101011","110010111100100000110000011110101","110011000000001110110101111101011","001010100000000001000101111000001","011010001101100111011110111110111","000000110111010001001011100111010","111101010000011101111101010000001","110110110101000011111110111000000","100110010101001010100101110001010","111100111111101000001000011111101","101000010011011011001111110110001","110100110001011010000100010001000","011011001101010110001101111001010","110100110011110101111010100001101","010010010101101010000100001101011","100100100000001101100100111110000","000000001111100001011111100010110","111111100001100001000000101011010","100000101010111111110110100010000","101110100001001000110100111111111","101110101010100100000100011101100","101110100101001010101000100111001","100000100100100111000101111001000","111111101000001010000111110011010"].map((l) => [...l].map(Number)) }),
    "/api/impressoras": () => ({ computadores: [{ computador: "SERVIDOR-EXEMPLO", servidor: true,
      impressoras: [{ nome: "Impressora de exemplo (não imprime)", padrao: true }] }] }),
    "/api/relatorios": (q) => q.get("nome") ? relatorio(q) : [{ nome: "vendas", titulo: "Listagem de vendas", periodo: true }, { nome: "estoque", titulo: "Posição de estoque", periodo: false }],
  };

  const POST = {
    "/api/vendas": (c) => {
      const itens = c.itens.map((i) => {
        const p = d.produtos.find((x) => x.id === i.produto_id);
        let preco = c.tabela_id ? GET["/api/tabelas-preco"](new URLSearchParams({ id: c.tabela_id })).produtos.find((x) => x.produto_id === p.id).preco : p.preco_vigente || p.preco;
        if (i.preco != null) preco = i.preco;
        return { produto_id: p.id, descricao: p.descricao, unidade: p.unidade, quantidade: i.quantidade, preco, desconto: i.desconto || 0, total: r2(preco * i.quantidade - (i.desconto || 0)) };
      });
      const total = r2(itens.reduce((s, i) => s + i.total, 0));
      const cli = d.clientes.find((x) => x.id === c.cliente_id);
      if (!c.orcamento && c.forma === "crediario" && !cli) erro("venda no crediário precisa de cliente");
      const formaFinal = c.forma === "varias" ? (c.pagamentos.length > 1 ? "varias" : c.pagamentos[0].forma) : c.forma;
      if (c.forma === "varias") {
        const soma = r2(c.pagamentos.reduce((s, p) => s + p.valor, 0));
        if (Math.abs(soma - total) > 0.01) erro("a soma das partes não fecha com o total da venda");
        c.recebido = c.pagamentos.reduce((s, p) => s + (p.recebido || p.valor), 0);
      }
      const antes = d.vendas.find((v) => v.id === c.origem_id);
      if (antes) { if (antes.situacao !== "não concluída") erro("a venda não está mais em aberto"); d.vendas.splice(d.vendas.indexOf(antes), 1); }
      const venda = { id: antes ? antes.id : novoId(d.vendas), data: hoje(), vendedor_id: c.vendedor_id, observacoes: c.observacoes, cliente: cli ? cli.nome : "", itens, total, forma: formaFinal,
        situacao: c.pendente ? "não concluída" : c.orcamento ? "orçamento" : "concluída", caixa_id: c.caixa_id, troco: c.recebido > total ? r2(c.recebido - total) : 0 };
      if (!c.orcamento) {
        for (const i of itens) d.produtos.find((x) => x.id === i.produto_id).estoque -= i.quantidade;
        const partes = c.forma === "varias" ? c.pagamentos : [{ forma: c.forma, valor: total, parcelas: c.parcelas, cliente_id: cli && cli.id }];
        venda.partes = partes.map((p) => ({ forma: p.forma, valor: p.valor }));
        for (const p of partes.filter((x) => x.forma === "crediario")) {
          const n = p.parcelas || 1;
          for (let k = 1; k <= n; k++) {
            const venc = new Date(); venc.setMonth(venc.getMonth() + k);
            d.titulos.push({ id: novoId(d.titulos), tipo: "receber", parte: p.cliente_id, parcela: k, valor: k < n ? r2(p.valor / n) : r2(p.valor - r2(p.valor / n) * (n - 1)), pago: 0, quitado: 0,
              vencimento: venc.toISOString().slice(0, 10), juro_mensal: 3, venda_id: venda.id });
          }
        }
      }
      d.vendas.push(venda);
      return { id: venda.id, total, troco: venda.troco };
    },
    "/api/vendas/estornar": (c) => {
      const v = d.vendas.find((x) => x.id === c.venda_id);
      v.situacao = "estornada";
      for (const i of v.itens) d.produtos.find((x) => x.id === i.produto_id).estoque += i.quantidade;
      d.titulos = d.titulos.filter((t) => t.venda_id !== v.id || t.pago);
      return { ok: true };
    },
    "/api/produtos": (c) => { const id = novoId(d.produtos); d.produtos.push({ ativo: 1, ...c, id, estoque: c.estoque || 0 }); return { id }; },
    "/api/produtos/atualizar": (c) => { Object.assign(d.produtos.find((x) => x.id === c.id), c); return { ok: true }; },
    "/api/produtos/entrada": (c) => { d.produtos.find((x) => x.id === c.produto_id).estoque += c.quantidade; return { entrou: c.quantidade }; },
    "/api/clientes": (c) => { const id = novoId(d.clientes); d.clientes.push({ ativo: 1, ...c, id }); return { id }; },
    "/api/clientes/atualizar": (c) => { Object.assign(d.clientes.find((x) => x.id === c.id), c); return { ok: true }; },
    "/api/vendas/avisos": (c) => { const cli = d.clientes.find((x) => x.id === c.cliente_id); return [...(cli && cli.aviso ? [`Aviso sobre ${cli.nome}: ${cli.aviso}`] : []),
      ...c.produto_ids.map((i) => d.produtos.find((p) => p.id === i)).filter((p) => p && p.estoque_minimo > 0 && p.estoque <= p.estoque_minimo)
        .map((p) => `${p.descricao}: estoque ${p.estoque} está no mínimo (${p.estoque_minimo}) ou abaixo`)]; },
    "/api/imprimir": () => erro("No modo de teste nada é impresso: com o servidor da loja, sai na impressora escolhida"),
    "/api/contas/cancelar": (c) => { Object.assign(d.titulos.find((x) => x.id === c.titulo_id),
      { quitado: 1, pago: 0, total_recebido: 0, data_recebimento: hoje(), forma_recebimento: "cancelada" }); return { ok: true }; },
    "/api/contas/receber-titulo": (c) => {
      const t = d.titulos.find((x) => x.id === c.titulo_id), k = calc(t);
      if (c.valor < k.total && c.restante !== "restante") erro("valor menor que o total");
      if (c.valor < k.total) d.titulos.push({ ...t, id: novoId(d.titulos), valor: r2(k.total - c.valor), pago: 0, vencimento: hoje() });
      t.pago = t.valor; t.quitado = 1; t.data_recebimento = hoje(); t.total_recebido = Math.min(c.valor, k.total); t.forma_recebimento = c.forma;
      if (d.caixa) { const onde = t.tipo === "receber" ? d.caixa.recebido : (d.caixa.pago ||= {}); onde[c.forma] = r2((onde[c.forma] || 0) + t.total_recebido); }
      return { quitado: true, recebido: c.valor };
    },
    "/api/caixa/abrir": (c) => {
      if (d.caixa) erro("o caixa já está aberto");
      d.caixa = { id: ++d.caixas, aberto_em: horaLocal(), troco_inicial: Number(c.troco_inicial) || 0, sangrias: 0, suprimentos: 0, recebido: {} };
      return { id: d.caixa.id };
    },
    "/api/caixa/movimento": (c) => movimentarCaixa(c.tipo, c.valor, c.motivo),
    "/api/caixa/fechar": (c) => {
      const r = GET["/api/caixa/resumo"]();
      let dif = 0;
      for (const [f, v] of Object.entries(c.contado || {})) dif += v - (r.esperado[f] || 0);
      Object.assign(d.caixa, { fechado_em: horaLocal(), diferenca: r2(dif) });
      (d.caixasFechados ||= []).unshift(d.caixa); d.caixa = null;
      return { diferenca: r2(dif) };
    },
    "/api/acesso/horarios": (c) => {
      for (const f of c.horarios) if (mins(f.fim) <= mins(f.inicio)) erro(`em ${DIAS[f.dia]}, o fim precisa ser depois do início`);
      d.acesso = d.acesso || {}; d.acesso[c.login] = { ...(d.acesso[c.login] || {}), horarios: c.horarios }; return situacao(c.login);
    },
    "/api/acesso/liberar": (c) => {
      const ate = new Date(Date.now() + c.minutos * 60000); ate.setMinutes(ate.getMinutes() - ate.getTimezoneOffset());
      d.acesso = d.acesso || {}; d.acesso[c.login] = { horarios: [], ...(d.acesso[c.login] || {}), liberado_ate: ate.toISOString().slice(0, 19) };
      return situacao(c.login);
    },
    "/api/acesso/encerrar": (c) => { if (d.acesso && d.acesso[c.login]) delete d.acesso[c.login].liberado_ate; return situacao(c.login); },
    "/api/configuracoes": ({ _senha, ...c }) => { d.config = { ...(d.config || inicial().config), ...c }; return d.config; },  // teste: qualquer senha
    "/api/logout": () => ({ ok: true }), "/api/sair-todos": () => ({ ok: true }),
  };

  // ---------- telas de gestão (compras, inventário, fornecedores, devolução, etiquetas, boletos, promoções, cheques, cartões, listas) ----------
  const lst = (k, padrao) => { if (!d[k]) d[k] = padrao(); return d[k]; };
  const fornecedores = () => lst("fornecedores", () => [{ id: 1, nome: "Distribuidora exemplo", nome_usual: "Distribuidora", celular: "81966660001", ativo: 1 }]);
  const produto = (id) => d.produtos.find((x) => x.id === Number(id)) || erro("produto não encontrado");
  const devolvidas = (vendaId, prodId) => lst("devolucoes", () => []).filter((x) => x.venda_id === vendaId && x.produto_id === prodId)
    .reduce((t, x) => t + x.quantidade, 0);
  const promos = () => lst("promos", () => []), tabelas = () => lst("tabelas", () => [{ id: 1, nome: "Padrão", ajuste_pct: 0, ativo: 1, fixos: {} }, { id: 2, nome: "Atacado", ajuste_pct: -10, ativo: 1, fixos: {} }]);
  const precoTabela = (p, t) => (t ? t.fixos[p.id] ?? r2(p.preco * (1 + t.ajuste_pct / 100)) : p.preco);
  const espelhar = () => { for (const p of d.produtos) { const x = promos().find((y) => y.produto_id === p.id && !y.tabela_id && situacaoPromo(y) === "vigente"); p.preco_promocao = x ? r2(p.preco * x.coeficiente) : 0; if (x) p.preco_vigente = p.preco_promocao; else delete p.preco_vigente; } };
  const conferencias = () => lst("conferencias", () => []), acharConf = (id) => conferencias().find((c) => c.id === Number(id)) || erro("conferência não encontrada");
  const bancos = () => lst("bancos", () => [{ id: 1, nome: "Banco exemplo", banco: "001", banco_nome: "Banco do Brasil", agencia: "1234", numero: "5678-9", saldo_inicial: 500, ativo: 1 }, { id: 2, nome: "Poupança", banco: "104", banco_nome: "Caixa", agencia: "", numero: "", saldo_inicial: 0, ativo: 1 }]);
  const movs = () => lst("movBanco", () => [{ id: 1, conta_id: 1, data: hoje(), descricao: "Pix recebido", valor: 120, documento: "", vencimento: hoje(), compensacao: hoje() }, { id: 2, conta_id: 1, data: hoje(), descricao: "Depósito em cheque", valor: 80, documento: "000101", vencimento: hoje(), compensacao: null }]);
  const saldo = (c) => r2(c.saldo_inicial + movs().filter((m) => m.conta_id === c.id).reduce((t, m) => t + m.valor, 0));
  const saidas = () => lst("saidas", () => []), usuarios = () => { if (!d.usuarios) d.usuarios = inicial().usuarios; return d.usuarios; };
  const PAPEIS = [["admin", "Administrador (faz tudo)"], ["gerente", "Gerente"], ["vendedor", "Vendedor"], ["financeiro", "Financeiro"], ["leitura", "Somente consulta"]];
  const situacaoPromo = (p) => (hoje() < p.promocao_inicio ? "futura" : hoje() > p.promocao_fim ? "vencida" : "vigente");
  Object.assign(GET, {
    "/api/fornecedores": () => fornecedores(),
    "/api/compras": (q) => {
      const compras = lst("compras", () => []);
      if (q.get("id")) return compras.find((c) => c.id === Number(q.get("id"))) || erro("compra não encontrada");
      const t = (q.get("texto") || "").toLowerCase();
      return compras.filter((c) => !t || c.fornecedor.toLowerCase().includes(t) || String(c.documento).includes(t) || String(c.id) === t).slice().reverse();
    },
    "/api/inventarios": (q) => {
      const invs = lst("inventarios", () => []);
      if (!q.get("id")) return invs.map((i) => ({ ...i, itens: d.produtos.length, contados: Object.keys(i.contagem).length, linhas: undefined })).reverse();
      const i = invs.find((x) => x.id === Number(q.get("id"))) || erro("inventário não encontrado");
      let linhas = d.produtos.map((p) => ({ produto_id: p.id, codigo: p.codigo, descricao: p.descricao, unidade: p.unidade,
        esperado: i.esperado[p.id] ?? p.estoque, contado: i.contagem[p.id] ?? null }));
      if (q.get("diferencas") === "1") linhas = linhas.filter((l) => l.contado !== null && l.contado !== l.esperado);
      return { ...i, total_linhas: linhas.length, linhas };
    },
    "/api/devolucoes/vendas-do-produto": (q) => d.vendas.filter((v) => v.situacao === "concluída" && v.itens.some((i) => i.produto_id === Number(q.get("produto_id"))))
      .map((v) => { const vend = v.itens.filter((i) => i.produto_id === Number(q.get("produto_id"))).reduce((t, i) => t + i.quantidade, 0);
        const volta = devolvidas(v.id, Number(q.get("produto_id")));
        return { venda_id: v.id, data: v.data, cliente: v.cliente, vendida: vend, devolvida: volta, disponivel: vend - volta }; })
      .filter((v) => v.disponivel > 0).reverse(),
    "/api/devolucoes/abertas": () => ({ abertas: lst("devAbertas", () => []).map((a) => { const v = d.vendas.find((x) => x.id === a.venda_id);
      const itens = a.itens.map((i) => { const it = v.itens.find((x) => x.produto_id === i.produto_id);
        return { ...i, descricao: produto(i.produto_id).descricao, total: r2(it.total / it.quantidade * i.quantidade) }; });
      return { ...a, cliente: v.cliente?.nome || v.cliente || "", itens, valor: r2(itens.reduce((t, i) => t + i.total, 0)) }; }) }),
    "/api/devolucoes/itens": (q) => {
      const v = d.vendas.find((x) => x.id === Number(q.get("venda_id"))) || erro(`a venda ${q.get("venda_id")} não existe`);
      return v.itens.map((i) => { const volta = devolvidas(v.id, i.produto_id);
        return { produto_id: i.produto_id, codigo: String(i.produto_id), descricao: i.descricao, vendida: i.quantidade, devolvida: volta,
          disponivel: i.quantidade - volta, preco: r2(i.total / i.quantidade) }; });
    },
    "/api/layouts": () => ({}),
    "/api/promocoes": () => promos().map((x) => { const p = produto(x.produto_id), t = tabelas().find((y) => y.id === x.tabela_id), preco = precoTabela(p, t);
      return { ...p, ...x, id: p.id, promocao_id: x.id, tabela: t ? t.nome : "Preço normal", preco, preco_promocao: r2(preco * x.coeficiente), desconto: r2(100 - x.coeficiente * 100), situacao: situacaoPromo(x) }; }),
    "/api/boletos": () => [],
    "/api/boletos/cobrancas": () => [],
    "/api/lembretes": () => ({ data: hoje(), aniversarios: [{ id: 1, nome: "Maria da Silva", nome_usual: "Maria" }],
      receber: d.titulos.filter((t) => t.tipo === "receber" && !t.quitado && t.vencimento <= hoje()).map((t) => ({ ...t, nome_parte: nomeParte(t), saldo: r2(t.valor - t.pago) })),
      pagar: d.titulos.filter((t) => t.tipo === "pagar" && !t.quitado && t.vencimento <= hoje()).map((t) => ({ ...t, nome_parte: nomeParte(t), saldo: r2(t.valor - t.pago) })) }),
    "/api/pessoas/telefones": () => [...d.clientes.map((c) => ({ pessoa_id: c.id, nome: c.nome, nome_usual: "", tipo: "Cliente", telefones: c.celular ? c.celular + " (Celular)" : "" })),
      ...fornecedores().map((f) => ({ pessoa_id: 100 + f.id, nome: f.nome, nome_usual: f.nome_usual || "", tipo: "Fornecedor", telefones: f.celular ? f.celular + " (Celular)" : "" }))],
    "/api/cheques": (q) => {
      const s = q.get("situacao");
      return lst("cheques", () => [{ id: 1, numero: "000101", valor: 230, bom_para: hoje(), emitente: "João Pereira", banco: "001", agencia: "1234", conta: "5678-9", situacao: "carteira", cliente: "João Pereira" }])
        .filter((c) => (s === "pendentes" ? ["carteira", "depositado"].includes(c.situacao) : !s || c.situacao === s));
    },
    "/api/cartoes": (q) => {
      const mes = q.get("mes") || hoje().slice(0, 7);
      const linhas = lst("cartoes", () => [{ id: 1, venda_id: 1, cliente: "consumidor", forma: "credito", parcela: 1, parcelas: 2, bruto: 100, taxa_operadora: 3, liquido: 97, previsto: hoje(), recebido_em: null },
        { id: 2, venda_id: 2, cliente: "Ana Souza", forma: "debito", parcela: 1, parcelas: 1, bruto: 50, taxa_operadora: 1, liquido: 49, previsto: diasAtras(3), recebido_em: null }])
        .filter((l) => l.previsto.slice(0, 7) === mes).map((l) => ({ ...l, atrasado: !l.recebido_em && l.previsto < hoje() }));
      const soma = (f) => r2(linhas.filter(f).reduce((t, l) => t + l.liquido, 0));
      return { mes, semanas: [], linhas, resumo: { qtd: linhas.length, bruto: r2(linhas.reduce((t, l) => t + l.bruto, 0)), taxa: r2(linhas.reduce((t, l) => t + l.taxa_operadora, 0)),
        liquido: soma(() => true), recebido: soma((l) => l.recebido_em), pendente: soma((l) => !l.recebido_em), atrasado: soma((l) => l.atrasado) } };
    },
    "/api/listas": (q) => {
      const listas = lst("listas", () => [{ id: 1, nome: "Pedido Distribuidora exemplo", fornecedor_id: 1, telefone: "", criada: hoje() + " 08:00:00", alterada: hoje() + " 08:00:00",
        enviada: 0, enviada_em: null, itens: [{ produto_id: 2, descricao: "Feijão carioca 1kg", quantidade: 12, unidade: "UN" }] }]);
      const comForn = (l) => ({ ...l, fornecedor: (fornecedores().find((f) => f.id === Number(l.fornecedor_id)) || {}).nome || "" });
      if (q.get("id")) return comForn(listas.find((l) => l.id === Number(q.get("id"))));
      return listas.map((l) => ({ ...comForn(l), itens: l.itens.length })).sort((a, b) => a.enviada - b.enviada || b.id - a.id);
    },
    "/api/listas/contatos": (q) => {
      const usados = (d.listas || []).filter((l) => l.contato && String(l.fornecedor_id) === q.get("fornecedor_id")).map((l) => ({ nome: l.contato, telefone: l.telefone || "" }));
      return { contatos: usados.filter((c, n) => usados.findIndex((x) => x.nome === c.nome) === n), empresa: (d.config || {}).empresa_nome || "Loja de exemplo" }; },
    "/api/listas/whatsapp": (q) => { const l = d.listas.find((x) => x.id === Number(q.get("id"))), f = fornecedores().find((x) => x.id === Number(l.fornecedor_id));
      const cabecalho = l.cabecalho || [f ? `*Lista para ${f.nome}*` : `*Lista: ${l.nome}*`, l.contato && "Contato: " + l.contato, "De: " + ((d.config || {}).empresa_nome || "Loja de exemplo")].filter(Boolean).join("\n");
      const texto = cabecalho + "\n\n" + l.itens.map((i) => `${i.quantidade} ${i.unidade} ${i.descricao}`).join("\n");
      return { texto, link: "https://wa.me/?text=" + encodeURIComponent(texto) }; },
  });
  Object.assign(POST, {
    "/api/fornecedores": (c) => { const id = novoId(fornecedores()); d.fornecedores.push({ ...c, id, ativo: 1 }); return { id }; },
    "/api/fornecedores/atualizar": (c) => { Object.assign(fornecedores().find((x) => x.id === c.id), c); return { ok: true }; },
    "/api/compras": (c) => {
      const compras = lst("compras", () => []), id = novoId(compras);
      const itens = c.itens.map((i) => { const p = produto(i.produto_id); p.estoque += i.quantidade; p.custo = i.custo;
        return { produto_id: p.id, descricao: p.descricao, unidade: p.unidade, quantidade: i.quantidade, custo: i.custo, total: r2(i.quantidade * i.custo) }; });
      const total = r2(itens.reduce((t, i) => t + i.total, 0));
      const forn = fornecedores().find((f) => f.id === Number(c.fornecedor_id));
      compras.push({ id, data: hoje(), fornecedor: forn ? forn.nome : "", documento: c.documento || "", total, itens, situacao: "concluída" });
      if (!c.pagamentos) for (let k = 1; k <= (c.parcelas || 1); k++) {
        const v = new Date(); v.setMonth(v.getMonth() + k);
        d.titulos.push({ id: novoId(d.titulos), tipo: "pagar", parte: 0, nome: forn ? forn.nome : "", parcela: k, valor: r2(total / (c.parcelas || 1)), pago: 0, quitado: 0, vencimento: v.toISOString().slice(0, 10), juro_mensal: 0 });
      }
      return { id, total, concluida: true, resto: 0, pago: total };
    },
    "/api/compras/estornar": (c) => { const cp = d.compras.find((x) => x.id === c.compra_id); cp.situacao = "estornada";
      for (const i of cp.itens) produto(i.produto_id).estoque -= i.quantidade; return { ok: true, avisos: [] }; },
    "/api/inventarios": (c) => { const invs = lst("inventarios", () => []), id = novoId(invs);
      invs.push({ id, data: hoje(), descricao: c.descricao || "Inventário " + id, situacao: "aberto", resumo: null, contagem: {},
        esperado: Object.fromEntries(d.produtos.map((p) => [p.id, p.estoque])) }); return { id }; },
    "/api/inventarios/contar": (c) => { const i = d.inventarios.find((x) => x.id === c.inventario_id);
      i.contagem[c.produto_id] = (c.somar ? i.contagem[c.produto_id] || 0 : 0) + Number(c.contado); return { contado: i.contagem[c.produto_id] }; },
    "/api/inventarios/concluir": (c) => { const i = d.inventarios.find((x) => x.id === c.inventario_id);
      i.antes = Object.fromEntries(d.produtos.map((p) => [p.id, p.estoque])); i.zerou = !!c.zerar_nao_contados;
      for (const p of d.produtos) { if (i.contagem[p.id] !== undefined) p.estoque = i.contagem[p.id]; else if (c.zerar_nao_contados) p.estoque = 0; }
      i.situacao = "concluido"; i.resumo = `${Object.keys(i.contagem).length} produto(s) ajustados`; return { resumo: i.resumo }; },
    "/api/inventarios/estornar": (c) => { const i = d.inventarios.find((x) => x.id === c.inventario_id);
      for (const p of d.produtos) if (i.contagem[p.id] !== undefined || i.zerou) p.estoque = i.antes[p.id] ?? p.estoque;
      i.situacao = "aberto"; i.resumo = null; return { produtos: Object.keys(i.contagem).length }; },
    "/api/inventarios/cancelar": (c) => { d.inventarios.find((x) => x.id === c.inventario_id).situacao = "cancelado"; return { ok: true }; },
    "/api/devolucoes/abertas": (c) => { const l = lst("devAbertas", () => []);
      l.push({ id: Date.now(), venda_id: c.venda_id, motivo: c.motivo, itens: c.itens.map((i) => ({ ...i })) }); return { id: l[l.length - 1].id }; },
    "/api/devolucoes/abertas/excluir": (c) => { d.devAbertas = lst("devAbertas", () => []).filter((x) => x.id !== c.devolucao_id); return { ok: true }; },
    "/api/devolucoes/abertas/concluir": (c) => { const a = lst("devAbertas", () => []).find((x) => x.id === c.devolucao_id);
      const r = POST["/api/devolucoes"]({ venda_id: a.venda_id, itens: a.itens, caixa_id: c.caixa_id });
      d.devAbertas = d.devAbertas.filter((x) => x !== a); return r; },
    "/api/devolucoes": (c) => {
      let valor = 0;
      const v = d.vendas.find((x) => x.id === c.venda_id);
      for (const i of c.itens) { const it = v.itens.find((x) => x.produto_id === i.produto_id); valor += r2(it.total / it.quantidade * i.quantidade); }
      valor = r2(valor);
      if (c.caixa_id && d.caixa && valor) movimentarCaixa("sangria", valor, "Devolução da venda " + v.id); // sem dinheiro na gaveta, nada é gravado
      for (const i of c.itens) {
        produto(i.produto_id).estoque += i.quantidade;
        lst("devolucoes", () => []).push({ venda_id: v.id, produto_id: i.produto_id, quantidade: i.quantidade }); }
      return { id: d.devolucoes.length, valor, abatido: 0, a_devolver: valor, saiu_do_caixa: !!(c.caixa_id && d.caixa) };
    },
    "/api/promocoes/produto": (c) => { const p = produto(c.produto_id), l = promos(), tabela_id = c.tabela_id || null, preco = precoTabela(p, tabelas().find((t) => t.id === tabela_id));
      if (c.fim < c.inicio) erro("a promoção termina antes de começar");
      if (!(c.preco < preco)) erro("o preço da promoção precisa ser menor que o preço sem promoção");
      if (l.some((x) => x.id !== c.promocao_id && x.produto_id === p.id && x.tabela_id === tabela_id && x.promocao_inicio <= c.fim && x.promocao_fim >= c.inicio)) erro("este produto já tem promoção nesse período nesta tabela");
      const novo = { produto_id: p.id, tabela_id, coeficiente: c.preco / preco, promocao_inicio: c.inicio, promocao_fim: c.fim };
      if (c.promocao_id) Object.assign(l.find((x) => x.id === c.promocao_id), novo); else l.push({ id: novoId(l), ...novo });
      espelhar(); return { preco_promocao: r2(Number(c.preco)) }; },
    "/api/promocoes/encerrar": (c) => { d.promos = promos().filter((x) => !c.promocao_ids.includes(x.id)); espelhar(); return { produtos: c.promocao_ids.length }; },
    "/api/cheques": (c) => { const lista = lst("cheques", () => []), id = novoId(lista);
      lista.push({ ...c, id, situacao: "carteira", cliente: "" }); return { id }; },
    "/api/cheques/situacao": (c) => { d.cheques.find((x) => x.id === c.id).situacao = c.situacao; return { situacao: c.situacao }; },
    "/api/cheques/excluir": (c) => { d.cheques = d.cheques.filter((x) => x.id !== c.id); return { ok: true }; },
    "/api/cartoes/receber": (c) => { let n = 0; for (const l of lst("cartoes", () => []))
      if ((c.ids && c.ids.includes(l.id)) || (!c.ids && l.previsto.slice(0, 7) === c.mes && l.previsto <= c.ate && !l.recebido_em)) { l.recebido_em = hoje(); n++; }
      return { marcados: n }; },
    "/api/cartoes/desfazer": (c) => { let n = 0; for (const l of d.cartoes) if (c.ids.includes(l.id)) { l.recebido_em = null; n++; } return { desfeitos: n }; },
    "/api/bandeiras": (c) => { const lista = lst("bandeiras", () => []); const num = (k) => Number(String(c[k] || 0).replace(",", "."));
      if (!c.nome) erro("informe o nome da bandeira (ex.: Visa)");
      const b = { nome: c.nome, taxa_debito: num("taxa_debito"), taxa_credito: num("taxa_credito"), dias_debito: num("dias_debito"), dias_credito: num("dias_credito"), ativo: c.ativo === "0" ? 0 : 1, vendas: 0 };
      if (c.id) { Object.assign(lista.find((x) => x.id === c.id), b); return { id: c.id }; }
      const id = novoId(lista); lista.push({ ...b, id }); return { id }; },
    "/api/bandeiras/excluir": (c) => { d.bandeiras = d.bandeiras.filter((x) => x.id !== c.id); return { ok: true }; },
    // modo de teste: qualquer arquivo vira esta nota de exemplo (a leitura de verdade é feita no servidor da loja)
    "/api/compras/importar/ler": (c) => {
      const palavras = (t) => String(t).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/(\d)([a-z])/g, "$1 $2").match(/[a-z]{3,}|\d+/g) || [];
      const parecido = (a, b) => { const A = new Set(palavras(a)), B = new Set(palavras(b)); let n = 0; A.forEach((w) => { if (B.has(w)) n++; });
        return A.size && B.size ? 2 * n / (A.size + B.size) : 0; };
      if (typeof c.texto === "string") {  // modo de teste: separa a foto aqui mesmo (no servidor da loja é mais completo)
        const linhas = c.texto.split("\n").map((l) => l.trim()).filter((l) => /[a-zA-Z]{3}/.test(l) && /\d/.test(l) && !/^(total|data|pedido|qtd)/i.test(l)).map((l) => {
          const valores = (l.match(/\d+,\d{2}/g) || []).map((v) => Number(v.replace(",", ".")));
          const q = l.match(/^(\d+)\s/); const descricao = l.replace(/\d+,\d{2}/g, "").replace(/^(\d+)\s/, "").replace(/r\$/i, "").trim();
          const notas = d.produtos.map((p) => [parecido(descricao, p.descricao), p]).filter((x) => x[0] >= 0.3).sort((x, y) => y[0] - x[0]).slice(0, 4);
          const certo = notas[0] && notas[0][0] >= 0.8 && (!notas[1] || notas[1][0] <= notas[0][0] - 0.15);
          return { codigo_barras: "", codigo_fornecedor: "", descricao, unidade: "", quantidade: q ? Number(q[1]) : 1, custo: valores.length > 1 ? valores[valores.length - 2] : valores[0] || 0,
            desconto: 0, produto: certo ? { ...notas[0][1] } : null, achado_por: certo ? `parecido (${Math.round(notas[0][0] * 100)}%)` : "",
            sugestoes: certo ? [] : notas.map(([n, p]) => ({ ...p, semelhanca: Math.round(n * 100) / 100 })) };
        });
        if (!linhas.length) erro("não consegui ler nenhum produto na foto. Tire outra mais de perto, reta e com boa luz.");
        return { tipo: "foto", chave: "", numero: "", emissao: "", fornecedor: null, fornecedor_achado: null, linhas,
          achados: linhas.filter((l) => l.produto).length, perguntas: linhas.filter((l) => !l.produto).length };
      }
      const prod = (cod) => { const p = d.produtos.find((x) => x.codigo_barras === cod); return p ? { ...p } : null; };
      const linhas = [["7891000100103", "A10", "ARROZ BRANCO TIPO 1 5KG", "FD", 2, 120], ["7891000300305", "C30", "CAFE TORRADO 500G", "UN", 12, 11.5],
        ["", "B77", "BISCOITO RECHEADO CHOCOLATE 140G", "UN", 24, 2.1]].map(([codigo_barras, codigo_fornecedor, descricao, unidade, quantidade, custo]) => {
        const p = codigo_barras ? prod(codigo_barras) : null;
        return { codigo_barras, codigo_fornecedor, descricao, unidade, quantidade, custo, desconto: 0, ncm: "", produto: p, achado_por: p ? "código de barras" : "",
          sugestoes: p ? [] : d.produtos.filter((x) => /biscoito|macarr/i.test(x.descricao)).slice(0, 2).map((x) => ({ ...x, semelhanca: 0.4 })) };
      });
      return { tipo: "nfe", chave: "", numero: "4321", emissao: hoje(), total_nota: 628.4, fornecedor: { nome: "Distribuidora exemplo", documento: "" },
        fornecedor_achado: fornecedores()[0], linhas, achados: linhas.filter((l) => l.produto).length, perguntas: linhas.filter((l) => !l.produto).length };
    },
    "/api/compras/importar/gravar": (c) => {
      let novos = 0, precos = 0;
      const itens = c.itens.map((it) => {
        const conv = Number(it.conversao) || 1, custoUn = (it.custo * it.quantidade - (it.desconto || 0)) / (it.quantidade * conv);
        let p = it.produto_id ? produto(it.produto_id) : null;
        if (!p) { p = { id: novoId(d.produtos), codigo: String(novoId(d.produtos)), descricao: it.novo.descricao, preco: r2(custoUn), estoque: 0,
          codigo_barras: it.novo.codigo_barras || "", unidade: it.novo.unidade || "UN", estoque_minimo: 0, ativo: 1 }; d.produtos.push(p); novos++; }
        p.estoque += it.quantidade * conv; p.custo = r2(custoUn);
        if (it.margem !== null && it.margem !== undefined) { p.preco = r2(custoUn * (1 + it.margem / 100)); if (it.produto_id) precos++; }
        return { produto_id: p.id, descricao: p.descricao, unidade: p.unidade, quantidade: it.quantidade, custo: it.custo, total: r2(it.quantidade * it.custo) };
      });
      const compras = lst("compras", () => []), id = novoId(compras);
      compras.push({ id, data: hoje(), fornecedor: (fornecedores()[0] || {}).nome || "", documento: c.cabecalho.numero || "", itens, situacao: "concluída",
        total: r2(itens.reduce((t, i) => t + i.total, 0)) });
      return { compra_id: id, novos, precos };
    },
    "/api/boletos/emitir": () => erro("No modo de teste não há banco cadastrado: o boleto sai com o servidor da loja."),
    "/api/listas": (c) => { const listas = lst("listas", () => []); const agora = hoje() + " " + new Date().toTimeString().slice(0, 8);
      if (c.id) { Object.assign(listas.find((l) => l.id === c.id), { ...c, alterada: agora }); return { id: c.id }; }
      const id = novoId(listas); listas.push({ ...c, id, criada: agora, alterada: agora, enviada: 0, enviada_em: null }); return { id }; },
    "/api/listas/enviada": (c) => { Object.assign(d.listas.find((l) => l.id === c.id), { enviada: c.enviada ? 1 : 0, enviada_em: c.enviada ? hoje() + " " + new Date().toTimeString().slice(0, 8) : null }); return { ok: true }; },
    "/api/listas/excluir": (c) => { d.listas = d.listas.filter((l) => l.id !== c.id); return { ok: true }; },
  });

  // ---------- conferência, saídas, banco, tabelas de preço, contas feitas, usuários… ----------
  const contasAbertas = GET["/api/contas/lista"];
  Object.assign(GET, {
    "/api/usuarios": () => ({ usuarios: usuarios(), papeis: PAPEIS.map(([papel, nome]) => ({ papel, nome, permissoes: papel === "vendedor" ? ["vendas:criar"] : [] })),
      catalogo: [{ area: "Vendas", itens: [{ permissao: "vendas:criar", rotulo: "Vender" }, { permissao: "vendas:estornar", rotulo: "Estornar venda" }] }] }),
    "/api/conferencias": (q) => (q.get("id") ? acharConf(q.get("id")) : conferencias().slice().reverse().map((c) => ({ ...c, itens: c.itens.length, diferencas: c.itens.filter((i) => i.origem !== i.conferida).length }))),
    "/api/baixas": (q) => saidas().filter((b) => b.tipo === q.get("tipo")).slice().reverse(),
    "/api/baixas/detalhe": (q) => saidas().find((b) => b.id === Number(q.get("id"))),
    "/api/bancario/contas": () => bancos().map((c) => ({ ...c, saldo: saldo(c) })),
    "/api/bancario/extrato": (q) => { const c = bancos().find((x) => x.id === Number(q.get("conta"))), ini = q.get("inicio"), fim = q.get("fim"), da = movs().filter((m) => m.conta_id === c.id).sort((a, b) => a.data.localeCompare(b.data) || a.id - b.id);
      let s = r2(c.saldo_inicial + da.filter((m) => m.data < ini).reduce((t, m) => t + m.valor, 0)); const antes = s;
      const l = da.filter((m) => m.data >= ini && m.data <= fim).map((m) => ({ ...m, saldo: (s = r2(s + m.valor)) }));
      return { conta: c, inicio: ini, fim, saldo_anterior: antes, movimentos: l, entradas: r2(l.reduce((t, m) => t + Math.max(m.valor, 0), 0)), saidas: r2(l.reduce((t, m) => t - Math.min(m.valor, 0), 0)), saldo_final: s }; },
    "/api/bancario/consulta": () => movs().filter((m) => !m.compensacao).map((m) => ({ ...m, conta: bancos().find((c) => c.id === m.conta_id).nome })),
    "/api/tabelas-preco": (q) => { if (!q.get("id")) return tabelas().filter((t) => q.get("ativas") !== "1" || t.ativo); const t = tabelas().find((x) => x.id === Number(q.get("id")));
      return { ...t, produtos: d.produtos.map((p) => ({ produto_id: p.id, codigo: p.codigo, descricao: p.descricao, base: p.preco, fixo: t.fixos[p.id] ?? null, preco: precoTabela(p, t) })) }; },
    "/api/produtos/detalhe": (q) => { const p = produto(q.get("id")); return { ultima_compra: null, tabelas: tabelas().filter((t) => t.ativo).map((t) => { const x = promos().find((y) => y.produto_id === p.id && (y.tabela_id || 1) === t.id && situacaoPromo(y) === "vigente"), v = precoTabela(p, t);
      return { id: t.id, nome: t.nome, preco_tabela: v, preco_promocao: x ? r2(v * x.coeficiente) : 0 }; }) }; },
    "/api/produtos/consulta": (q) => { const id = Number(q.get("produto_id")), t = q.get("tipo");
      const v = d.vendas.filter((x) => x.situacao === "concluída").flatMap((x) => x.itens.filter((i) => i.produto_id === id).map((i) => ({ data: x.data, venda: x.id, cliente: (x.cliente && x.cliente.nome) || x.cliente || "consumidor", quantidade: i.quantidade, preco_unitario: r2(i.total / i.quantidade) })));
      const c = (d.compras || []).filter((x) => x.situacao === "concluída").flatMap((x) => x.itens.filter((i) => i.produto_id === id).map((i) => ({ data: x.data, compra: x.id, fornecedor: x.fornecedor, documento: x.documento, quantidade: i.quantidade, custo_unitario: i.custo })));
      return t === "vendas" ? v.reverse() : t === "compras" ? c.reverse() : [...v.map((x) => ({ data: x.data, tipo: "Venda", documento: x.venda, entrada: 0, saida: x.quantidade })), ...c.map((x) => ({ data: x.data, tipo: "Compra", documento: x.compra, entrada: x.quantidade, saida: 0 }))]; },
    "/api/contas/lista": (q) => (q.get("situacao") !== "recebidas" ? contasAbertas(q) : d.titulos.filter((t) => t.tipo === q.get("tipo") && t.quitado && (!q.get("parte_id") || String(t.parte) === q.get("parte_id")))
      .map((t) => ({ ...t, nome: nomeParte(t), data_recebimento: t.data_recebimento || hoje(), total_recebido: t.pago }))),
    "/api/caixa/lista": () => [...(d.caixa ? [d.caixa] : []), ...(d.caixasFechados || [])], "/api/cartoes/sem-plano": () => lst("semPlano", () => [{ venda_id: 2, pagamento_id: null, data: hoje(), cliente: "Ana Souza", forma: "debito", parcelas: 1, total: 50 }]),
    "/api/devolucoes": (q) => { const t = (q.get("texto") || "").toLowerCase(); return lst("devolucoes", () => []).map((x, i) => { const v = d.vendas.find((y) => y.id === x.venda_id) || { itens: [] }, it = v.itens.find((y) => y.produto_id === x.produto_id) || { total: 0, quantidade: 1 };
      return { id: i + 1, data: hoje(), venda_id: x.venda_id, cliente: (v.cliente && v.cliente.nome) || v.cliente || "", itens: produto(x.produto_id).descricao, valor: r2(it.total / it.quantidade * x.quantidade), motivo: "", situacao: "concluída" }; }).filter((x) => !t || x.cliente.toLowerCase().includes(t) || String(x.id) === t).reverse(); },
    "/api/pessoas/localizar": () => d.clientes.map((c) => ({ ...c, pessoa_id: c.id, telefones: c.celular || "" })),
    "/api/auditoria": () => ({ integra: true, registros: [{ id: 1, quando: hoje() + "T08:00:00", usuario: "teste", acao: "login", detalhe: "modo de teste" }] }),
    "/api/diagnostico": () => [{ id: "banco", titulo: "Banco de dados", status: "ok", detalhe: "Tudo certo.", itens: [] }],
  });
  Object.assign(POST, {
    "/api/conferencias": (c) => { const doc = (c.tipo === "venda" ? d.vendas : d.compras || []).find((x) => x.id === c.numero) || erro(`a ${c.tipo} ${c.numero} não existe`), id = novoId(conferencias()), soma = {};
      for (const i of doc.itens) soma[i.produto_id] = (soma[i.produto_id] || 0) + i.quantidade;
      conferencias().push({ id, data: hoje(), situacao: "aberta", venda_id: c.tipo === "venda" ? c.numero : null, compra_id: c.tipo === "compra" ? c.numero : null, observacoes: "", documento: { data: doc.data, parte: doc.fornecedor || (doc.cliente && doc.cliente.nome) || "" },
        itens: Object.entries(soma).map(([p, q]) => { const x = produto(p); return { produto_id: x.id, codigo: x.codigo, codigo_barras: x.codigo_barras, descricao: x.descricao, unidade: x.unidade, origem: q, conferida: 0 }; }) }); return { id }; },
    "/api/conferencias/acao": (c) => { const f = acharConf(c.id); if (c.acao === "contar") { const i = f.itens.find((x) => [x.codigo, x.codigo_barras].includes(c.codigo)) || erro("Produto não encontrado: " + c.codigo); const n = i.conferida + (Number(c.quantidade) || 1); if (n < 0) erro("a quantidade conferida não pode ficar abaixo de zero"); i.conferida = n; return i; }
      if (c.acao === "reiniciar") f.itens.forEach((i) => { i.conferida = 0; }); if (c.acao === "concluir") f.situacao = "concluida"; if (c.acao === "estornar") f.situacao = "aberta"; if (c.acao === "observar") f.observacoes = c.texto;
      if (c.acao === "excluir") d.conferencias = conferencias().filter((x) => x !== f); return { ok: true }; },
    "/api/baixas": (c) => { if (c.tipo === "perda" && !c.motivo) erro("escolha o motivo da perda"); if (c.tipo === "doacao" && !c.destinatario) erro("informe quem recebe a doação");
      const id = novoId(saidas()), itens = c.itens.map((i) => { const p = produto(i.produto_id); p.estoque = r2(p.estoque - i.quantidade); return { produto_id: p.id, codigo: p.codigo, descricao: p.descricao, unidade: p.unidade, quantidade: i.quantidade, total_venda: r2(p.preco * i.quantidade) }; });
      saidas().push({ id, tipo: c.tipo, data: c.data || hoje(), motivo: c.motivo, destinatario: c.destinatario, observacoes: c.observacoes, estornada: 0, itens, total_venda: r2(itens.reduce((t, i) => t + i.total_venda, 0)) }); return { id }; },
    "/api/baixas/estornar": (c) => { const b = saidas().find((x) => x.id === c.baixa_id); b.estornada = 1; for (const i of b.itens) produto(i.produto_id).estoque += i.quantidade; return { ok: true }; },
    "/api/bancario/contas": (c) => { if (!c.nome) erro("informe o nome da conta"); if (c.id) { Object.assign(bancos().find((x) => x.id === c.id), c); return { id: c.id }; } const id = novoId(bancos()); bancos().push({ ...c, id }); return { id }; },
    "/api/bancario/lancar": (c) => { if (!(c.valor > 0)) erro("informe o valor"); if (!c.descricao) erro("informe a descrição"); const id = novoId(movs()); movs().push({ id, conta_id: c.conta, data: c.data, vencimento: c.data, descricao: c.descricao, documento: c.documento, valor: c.tipo === "credito" ? c.valor : -c.valor, compensacao: c.compensacao }); return { id }; },
    "/api/bancario/transferir": (c) => { if (c.origem === c.destino) erro("escolha duas contas diferentes"); for (const [conta, v] of [[c.origem, -c.valor], [c.destino, c.valor]]) movs().push({ id: novoId(movs()), conta_id: conta, data: c.data, vencimento: c.data, descricao: c.descricao || "Transferência", valor: v, compensacao: c.data }); return { ok: true }; },
    "/api/bancario/compensar": (c) => { movs().find((m) => m.id === c.id).compensacao = c.estornar ? null : c.data || hoje(); return { ok: true }; },
    "/api/bancario/cancelar": (c) => { d.movBanco = movs().filter((m) => m.id !== c.id); return { lancamentos: 1 }; },
    "/api/tabelas-preco": (c) => { if (!c.nome) erro("informe o nome da tabela"); if (c.id) { Object.assign(tabelas().find((t) => t.id === c.id), c, { ativo: c.ativo ? 1 : 0 }); return { id: c.id }; } const id = novoId(tabelas()); tabelas().push({ id, nome: c.nome, ajuste_pct: c.ajuste_pct, ativo: 1, fixos: {} }); return { id }; },
    "/api/tabelas-preco/precos": (c) => { const t = tabelas().find((x) => x.id === c.id); for (const [p, v] of Object.entries(c.precos)) if (v === null) delete t.fixos[p]; else t.fixos[p] = v; return { alterados: 1 }; },
    "/api/contas/salvar": (c) => { const t = c.id ? d.titulos.find((x) => x.id === c.id) : { id: novoId(d.titulos), parcela: 1, pago: 0, quitado: 0 }; Object.assign(t, { tipo: c.tipo, parte: c.tipo === "receber" ? c.parte_id : 0, nome: c.tipo === "pagar" ? fornecedores().find((f) => f.id === c.parte_id).nome : undefined, valor: c.valor, vencimento: c.vencimento, documento: c.documento, juro_mensal: c.juro_mensal }); if (!c.id) d.titulos.push(t); return { id: t.id }; },
    "/api/contas/parcelar": (c) => { const cada = Math.floor(c.valor / c.parcelas * 100) / 100; for (let k = 0; k < c.parcelas; k++) { const r = POST["/api/contas/salvar"]({ ...c, valor: k ? cada : r2(c.valor - cada * (c.parcelas - 1)), vencimento: diasAtras(-(c.prazo + k * c.intervalo)) }); d.titulos.find((t) => t.id === r.id).parcela = k + 1; } return { ids: [] }; },
    "/api/contas/estornar": (c) => { Object.assign(d.titulos.find((t) => t.id === c.titulo_id), { quitado: 0, pago: 0, data_recebimento: null, forma_recebimento: null }); return { ok: true }; },
    "/api/contas/excluir": (c) => { d.titulos = d.titulos.filter((t) => t.id !== c.id); return { ok: true }; },
    "/api/produtos/estoque": (c) => { const p = produto(c.produto_id), anterior = p.estoque; p.estoque = c.estoque; return { anterior, estoque: c.estoque }; },
    "/api/produtos/embalagens": (c) => { Object.assign(produto(c.id), { embalagens: c.embalagens, venda_embalagem: c.venda_padrao }); return { ok: true }; },
    "/api/cartoes/sem-plano": (c) => { if (!c.bandeira_id) erro("escolha a bandeira do cartão"); const feitos = c.pagamentos.map((p) => p.venda_id); d.semPlano = d.semPlano.filter((x) => !feitos.includes(x.venda_id)); return { resolvidos: feitos.length }; },
    "/api/tabelas-preco/excluir": (c) => { tabelas().splice(tabelas().findIndex((t) => t.id === c.id), 1); return { ok: true }; },
    "/api/devolucoes/estornar": () => erro("No modo de teste isto só funciona com o servidor da loja."),
    "/api/vendas/observacoes": (c) => { d.vendas.find((v) => v.id === c.venda_id).observacoes = c.observacoes; return { ok: true }; },
    "/api/usuarios": (c) => { if (!c.login || !c.senha) erro("informe o login e a senha"); if (usuarios().some((u) => u.login === c.login)) erro("já existe um usuário com esse login"); usuarios().push({ login: c.login, nome: c.nome, papel: c.papel, desconto_max: c.desconto_max, ativo: 1 }); return { ok: true }; },
    "/api/usuarios/atualizar": (c) => { Object.assign(usuarios().find((u) => u.login === c.login), c); return { ok: true }; },
    "/api/usuarios/senha": () => ({ ok: true }), "/api/trocar-senha": () => ({ ok: true }),
    "/api/usuarios/excluir": (c) => { if (c.login === "teste") erro("não dá para excluir o próprio usuário"); d.usuarios = usuarios().filter((u) => u.login !== c.login); return { ok: true }; },
    "/api/pessoas/unificar": (c) => { for (const t of d.titulos) if (t.parte === c.excluir) t.parte = c.manter; d.clientes = d.clientes.filter((x) => x.id !== c.excluir); return { ok: true }; },
  });

  /* ---------- Ferramentas ---------- */
  const filtrados = (c) => d.produtos.filter((p) => (!c.grupo || p.grupo === c.grupo) && (!c.fabricante || p.fabricante === c.fabricante) && (!c.contem || p.descricao.toLowerCase().includes(c.contem.toLowerCase())));
  const adms = () => lst("administradoras", () => [{ id: 1, nome: "Cielo", ativo: 1, vendas: 0 }, { id: 2, nome: "Stone", ativo: 1, vendas: 0 }]);
  const CODIGOS = { banco: [["001", "Banco do Brasil"], ["104", "Caixa Econômica Federal"], ["237", "Bradesco"], ["341", "Itaú"]], uf: [["CE", "Ceará", "23"], ["PB", "Paraíba", "25"], ["PE", "Pernambuco", "26"]], ncm: [["10063021", "Arroz polido"], ["09012100", "Café torrado"]] };
  const codigosDe = (tipo) => lst("codigos", () => Object.fromEntries(Object.entries(CODIGOS).map(([k, l]) => [k, l.map(([codigo, nome, ibge]) => ({ codigo, nome, ibge }))])))[tipo];
  const bandeirasDemo = GET["/api/bandeiras"];
  Object.assign(GET, {
    "/api/bandeiras": (q) => ({ ...bandeirasDemo(q), administradoras: adms() }),
    "/api/produtos/parados": () => d.produtos.filter((p) => p.estoque <= 0).map((p) => ({ ...p, ultima: null })),
    "/api/produtos/do-vendedor": (q) => ({ produtos: lst("prodVend", () => ({}))[q.get("vendedor_id")] || [] }),
    "/api/codigos": (q) => codigosDe(q.get("tipo")).filter((c) => (c.codigo + c.nome).toLowerCase().includes((q.get("busca") || "").toLowerCase())),
    "/api/clientes/extras": (q) => JSON.parse(JSON.stringify(lst("extras", () => ({}))[q.get("id")] || { contatos: [], referencias: [] })),
    "/api/vendas/importadas": () => [], "/api/vendedor-externo": () => ({ desconto_max: 0, validade_dias: 30, cadastrar_clientes: true, clientes: "todos", produtos: "todos", estoque: "todos" }), "/api/bancario/cancelados": () => [],
    "/api/tecnobyte": () => ({ ativo: false, banco: "", servidor: "localhost", porta: 3050, minutos: 5, na_hora: true, sugestoes: [] }),
  });
  Object.assign(POST, {
    "/api/produtos/lote": (c) => { const l = filtrados(c); if (c.acao === "precos") for (const p of l) { if (c.alvo !== "custo") p.preco = p.preco_vigente = r2(p.preco * (1 + c.valor / 100)); if (c.alvo !== "venda") p.custo = r2((p.custo || 0) * (1 + c.valor / 100)); }
      if (c.acao === "margem") for (const p of l) if (p.custo > 0) p.preco = r2(c.alvo === "margem" ? p.custo / (1 - c.valor / 100) : p.custo * (1 + c.valor / 100)); if (c.acao === "comissao") for (const p of l) p.comissao = c.valor; return { produtos: l.length }; },
    "/api/produtos/zerar-estoque": (c) => { const l = c.tudo ? d.produtos : filtrados(c); for (const p of l) p.estoque = 0; return { produtos: l.length }; },
    "/api/produtos/desativar": (c) => { d.produtos = d.produtos.filter((p) => !c.produtos.includes(p.id)); return { produtos: c.produtos.length }; },
    "/api/produtos/criar-codigos-barras": () => { const l = d.produtos.filter((p) => !p.codigo_barras); for (const p of l) p.codigo_barras = "200" + String(p.id).padStart(10, "0"); return { produtos: l.length }; },
    "/api/produtos/do-vendedor": (c) => { const t = lst("prodVend", () => ({})), s = new Set([...(t[c.vendedor_id] || []), ...c.vincular]); for (const x of c.desvincular) s.delete(x); t[c.vendedor_id] = [...s]; return { ok: true }; },
    "/api/clientes/vincular-vendedor": (c) => { for (const x of d.clientes) if (c.clientes.includes(x.id)) x.vendedor_vinculado = c.vendedor_id; return { ok: true }; },
    "/api/clientes/extras": (c) => { lst("extras", () => ({}))[c.id] = { contatos: c.contatos, referencias: c.referencias }; return { ok: true }; },
    "/api/contas/juro-lote": (c) => { const l = d.titulos.filter((t) => t.tipo === c.tipo && !t.quitado && (!c.parte_id || String(t.parte) === String(c.parte_id)) && (!c.venc_de || t.vencimento >= c.venc_de) && (!c.venc_ate || t.vencimento <= c.venc_ate)); for (const t of l) t.juro_mensal = c.juro; return { alterados: l.length }; },
    "/api/administradoras": (c) => { if (!c.nome.trim()) erro("informe o nome"); const a = adms().find((x) => x.id === c.id); if (a) Object.assign(a, c); else adms().push({ ...c, id: novoId(adms()), vendas: 0 }); return { id: 1 }; },
    "/api/administradoras/excluir": (c) => { adms().splice(adms().findIndex((a) => a.id === c.id), 1); return { ok: true }; },
    "/api/codigos": (c) => { const l = codigosDe(c.tipo), i = l.findIndex((x) => x.codigo === (c.excluir ? c.codigo : c.antigo)); if (c.excluir) l.splice(i, 1); else if (i >= 0) l[i] = c.dados; else l.push(c.dados); return { ok: true }; },
    "/api/ajustar-geradores": () => ({ ajustados: [] }),
    "/api/bancario/alterar": (c) => { const m = movs().find((x) => x.id === c.id); Object.assign(m, { ...c, valor: c.valor === undefined ? m.valor : Math.sign(m.valor) * Math.abs(c.valor) }); return { id: c.id }; },
    "/api/bancario/excluir": (c) => { d.movBanco = movs().filter((m) => m.id !== c.id); return { apagados: 1 }; },
    "/api/bancario/contas/excluir": (c) => { if (movs().some((m) => m.conta_id === c.id)) erro("a conta tem lançamentos: desative em vez de excluir"); bancos().splice(bancos().findIndex((x) => x.id === c.id), 1); return { ok: true }; },
    "/api/baixas/observacoes": (c) => { saidas().find((b) => b.id === c.baixa_id).observacoes = c.observacoes; return { ok: true }; },
  });

  window.demoApi = async (caminho, opcoes = {}) => {
    const url = new URL(caminho, "https://demo.invalid");
    const metodo = (opcoes.method || "GET").toUpperCase();
    const tratar = (metodo === "GET" ? GET : POST)[url.pathname];
    if (!tratar) throw new Error("No modo de teste isto só funciona com o servidor da loja.");
    const r = tratar(metodo === "GET" ? url.searchParams : JSON.parse(opcoes.body || "{}"));
    if (metodo !== "GET") guardar();
    return JSON.parse(JSON.stringify(r));
  };
  window.demoApagar = () => localStorage.removeItem(CHAVE);
})();
