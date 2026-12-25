"""Relatórios de vendas do manual: Total de vendas por (data, mês, produto, fabricante, grupo, vendedor, grupo de
clientes, cliente, localidade, UF, país), Comissão do vendedor (por vendedor, produto ou venda) e Resumo do movimento.

Filtros (as 3 páginas do original): Principal (período, vendedor), Clientes (cliente, grupo, localidade, UF, país) e
Produtos (produto, fabricante, grupo). Tudo agrupado no banco (SQL), nunca linha a linha: serve para 500 mil vendas.
"""
from opensac_core import relatorios_gerais as rg
from opensac_core.dinheiro import BRUTO_ITEM_VENDA, arred_sql
from opensac_core.relatorios_gerais import _periodo, _pronto, _rows
from opensac_core.servicos import ErroNegocio


def _br(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def _periodo_br(de, ate) -> str:
    return f"{_br(de)} a {_br(ate)}"

# chave -> (rótulo, expressão SQL, precisa dos itens)
AGRUPAMENTOS = {
    "data": ("Data", "v.data", False),
    "mes": ("Mês", "substr(v.data, 1, 7)", False),
    "vendedor": ("Vendedor", "COALESCE(vd.nome, '(sem vendedor)')", False),
    "cliente": ("Cliente", "COALESCE(c.nome, 'Consumidor final')", False),
    "grupo_clientes": ("Grupo de clientes", "COALESCE(gc.nome, '(sem grupo)')", False),
    "localidade": ("Localidade", "COALESCE(NULLIF(c.localidade, ''), '(sem localidade)')", False),
    "uf": ("UF", "COALESCE(NULLIF(c.uf, ''), '(sem UF)')", False),
    "pais": ("País", "COALESCE(NULLIF(c.pais, ''), '(sem país)')", False),
    "produto": ("Produto", "p.codigo || ' - ' || p.descricao", True),
    "fabricante": ("Fabricante", "COALESCE(NULLIF(p.fabricante, ''), '(sem fabricante)')", True),
    "grupo": ("Grupo de produtos", "COALESCE(NULLIF(p.grupo, ''), '(sem grupo)')", True),
}
# filtro -> (expressão SQL, precisa dos itens)
FILTROS = {
    "vendedor_id": ("v.vendedor_id = ?", False), "cliente_id": ("v.cliente_id = ?", False),
    "grupo_clientes": ("gc.nome = ?", False), "localidade": ("c.localidade = ?", False),
    "uf": ("c.uf = ?", False), "pais": ("c.pais = ?", False),
    "produto": ("p.codigo = ?", True), "fabricante": ("p.fabricante = ?", True), "grupo": ("p.grupo = ?", True),
}
_JUNCOES = ("FROM vendas v LEFT JOIN vendedores vd ON vd.id = v.vendedor_id LEFT JOIN clientes c ON c.id = v.cliente_id "
            "LEFT JOIN grupos_clientes gc ON gc.id = c.grupo_id")
_JUNCOES_ITENS = " JOIN itens_venda i ON i.venda_id = v.id JOIN produtos p ON p.id = i.produto_id"
_TOTAL_ITEM = f"({BRUTO_ITEM_VENDA} - i.desconto)"  # cada linha já arredondada, como na venda
_COMISSAO_ITEM = arred_sql(f"{_TOTAL_ITEM} * COALESCE(i.comissao, p.comissao, 0) / 100")


def _nome_do_filtro(con, chave, valor):
    """Vendedor/cliente aparecem pelo nome no subtítulo (não pelo número)."""
    tabela = {"vendedor_id": "vendedores", "cliente_id": "clientes"}.get(chave)
    if tabela and con is not None:
        linha = con.execute(f"SELECT nome FROM {tabela} WHERE id = ?", (int(valor),)).fetchone()
        return linha[0] if linha else valor
    return valor


def _condicoes(filtros: dict, de_item: bool | None = None, con=None) -> tuple[list, list, bool, list]:
    """Condições SQL dos filtros pedidos (de_item: só os de item / só os da venda / todos quando None)."""
    partes, args, itens, nomes = [], [], False, []
    for chave, valor in filtros.items():
        if valor in (None, "") or chave not in FILTROS or (de_item is not None and FILTROS[chave][1] != de_item):
            continue
        expr, e_item = FILTROS[chave]
        partes.append(expr)
        args.append(int(valor) if chave.endswith("_id") else str(valor))
        itens |= e_item
        nomes.append(f"{chave.replace('_id', '').replace('_', ' ')}: {_nome_do_filtro(con, chave, valor)}")
    return partes, args, itens, nomes


def _onde(de, ate, filtros: dict, con=None) -> tuple[str, list, bool, str]:
    """WHERE das vendas concluídas do período + filtros pedidos; diz se precisa dos itens e descreve os filtros."""
    partes, args, itens, nomes = _condicoes(filtros, con=con)
    partes = ["v.orcamento = 0", "v.estornada = 0", "v.pendente = 0", "v.data BETWEEN ? AND ?", *partes]
    return " AND ".join(partes), [de, ate, *args], itens, ("filtro " + ", ".join(nomes)) if nomes else ""


def total_por(con, de=None, ate=None, agrupar: str = "data", **filtros) -> dict:
    """Total de vendas agrupado. Com agrupamento/filtro de produto o total é o dos itens (sem o desconto no total)."""
    if agrupar not in AGRUPAMENTOS:
        raise ErroNegocio(f"agrupamento desconhecido: {agrupar}")
    de, ate = _periodo(de, ate)
    rotulo, expr, de_item = AGRUPAMENTOS[agrupar]
    onde, args, itens, desc_filtros = _onde(de, ate, filtros, con)
    itens |= de_item
    if itens:
        sql = (f"SELECT {expr} grupo, COUNT(DISTINCT v.id) vendas, SUM(i.quantidade) quantidade, "
               f"ROUND(SUM({_TOTAL_ITEM}), 2) total {_JUNCOES}{_JUNCOES_ITENS} WHERE {onde} GROUP BY 1")
    else:
        sql = f"SELECT {expr} grupo, COUNT(*) vendas, ROUND(SUM(v.total), 2) total {_JUNCOES} WHERE {onde} GROUP BY 1"
    linhas = _rows(con, sql, args)
    ordem_por_nome = agrupar in ("data", "mes")
    linhas.sort(key=(lambda l: l["grupo"]) if ordem_por_nome else (lambda l: -(l["total"] or 0)))
    geral = sum(l["total"] or 0 for l in linhas) or 1
    for l in linhas:
        l["percentual"] = round(100 * (l["total"] or 0) / geral, 2)
    colunas = [("grupo", rotulo, "data" if agrupar == "data" else "texto"), ("vendas", "Vendas", "num")]
    colunas += [("quantidade", "Quantidade", "num")] if itens else []
    colunas += [("total", "Total", "brl"), ("percentual", "% do total", "brl")]
    obs = "total dos itens, sem o desconto dado no total da venda" if itens else "total das vendas concluídas"
    sub = " · ".join(x for x in (_periodo_br(de, ate), obs, desc_filtros) if x)
    return _pronto(f"Total de vendas por {rotulo.lower()}", colunas, linhas, ("vendas", "total"), sub)


def listagem(con, de=None, ate=None, **filtros) -> dict:
    """Listagem de vendas: uma linha por venda (as mais recentes até o limite); totais sempre do período todo.
    Filtro de produto/fabricante/grupo traz as vendas que têm algum item que bate."""
    from opensac_core.servicos import FORMAS_PAGAMENTO
    de, ate = _periodo(de, ate)
    onde, args, _i, desc = _onde(de, ate, {k: v for k, v in filtros.items() if k in FILTROS and not FILTROS[k][1]}, con)
    partes, args_item, _i, nomes = _condicoes(filtros, de_item=True)
    if partes:  # a venda entra se algum item bate (sem repetir a venda)
        onde += (" AND v.id IN (SELECT i.venda_id FROM itens_venda i JOIN produtos p ON p.id = i.produto_id "
                 f"WHERE {' AND '.join(partes)})")
        args += args_item
        desc = ("filtro " + ", ".join(nomes)) if not desc else f"{desc}, {', '.join(nomes)}"
    n, descontos, taxa, total = con.execute(f"SELECT COUNT(*), COALESCE(SUM(v.desconto),0), COALESCE(SUM(v.taxa),0), "
                                            f"COALESCE(SUM(v.total),0) {_JUNCOES} WHERE {onde}", args).fetchone()
    linhas = _rows(con, f"SELECT v.id, v.data, COALESCE(c.nome, 'Consumidor final') cliente, COALESCE(vd.nome, '') vendedor, "
                        f"COALESCE(v.forma_pagamento, '') forma, v.desconto, v.taxa, v.total {_JUNCOES} WHERE {onde} "
                        f"ORDER BY v.data DESC, v.id DESC LIMIT ?", [*args, rg.limite_linhas(con)])
    linhas.reverse()
    for l in linhas:
        l["forma"] = FORMAS_PAGAMENTO.get(l["forma"], l["forma"])
    aviso = f"mostrando as {len(linhas)} mais recentes de {n}; os totais são do período todo" if n > len(linhas) else ""
    sub = " · ".join(x for x in (_periodo_br(de, ate), "vendas concluídas (sem estornadas, pendentes e orçamentos)", desc, aviso) if x)
    rel = _pronto("Listagem de vendas", [("id", "Nº", "num"), ("data", "Data", "data"), ("cliente", "Cliente", "texto"),
                                         ("vendedor", "Vendedor", "texto"), ("forma", "Pagamento", "texto"),
                                         ("desconto", "Desconto", "brl"), ("taxa", "Taxa", "brl"), ("total", "Total", "brl")],
                  linhas, (), sub)
    rel["totais"] = {"desconto": round(descontos, 2), "taxa": round(taxa, 2), "total": round(total, 2)}
    return rel


def produtos_vendidos(con, de=None, ate=None, **filtros) -> dict:
    """Produtos vendidos no período (quantidade, preço médio, total), com os mesmos filtros."""
    de, ate = _periodo(de, ate)
    onde, args, _i, desc = _onde(de, ate, filtros, con)
    linhas = _rows(con, f"SELECT p.codigo, p.descricao, p.unidade, SUM(i.quantidade) quantidade, COUNT(DISTINCT v.id) vendas, "
                        f"ROUND(SUM({_TOTAL_ITEM}), 2) total {_JUNCOES}{_JUNCOES_ITENS} WHERE {onde} "
                        f"GROUP BY p.id ORDER BY total DESC LIMIT ?", [*args, rg.limite_linhas(con)])
    for l in linhas:
        l["medio"] = round(l["total"] / l["quantidade"], 2) if l["quantidade"] else 0
    sub = " · ".join(x for x in (_periodo_br(de, ate), "total dos itens, sem o desconto dado no total da venda", desc) if x)
    return _pronto("Produtos vendidos", [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
                                         ("vendas", "Vendas", "num"), ("quantidade", "Quantidade", "num"),
                                         ("medio", "Preço médio", "brl"), ("total", "Total", "brl")],
                   linhas, ("total",), sub)  # quantidade não soma: unidades diferentes (UN, KG…)


def produtos_devolvidos(con, de=None, ate=None, **_o) -> dict:
    """Devoluções > Relatórios > Produtos devolvidos: quanto voltou de cada produto no período (sem as estornadas)."""
    de, ate = _periodo(de, ate)
    linhas = _rows(con, "SELECT p.codigo, p.descricao, p.unidade, COUNT(DISTINCT d.id) devolucoes, SUM(i.quantidade) quantidade, "
                        f"SUM({arred_sql('i.quantidade * i.preco_unitario')}) total FROM devolucoes d JOIN itens_devolucao i ON i.devolucao_id = d.id "
                        "JOIN produtos p ON p.id = i.produto_id WHERE d.estornada = 0 AND SUBSTR(d.data, 1, 10) BETWEEN ? AND ? "
                        "GROUP BY p.id ORDER BY p.descricao", (de, ate))
    return _pronto("Produtos devolvidos", [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
                                           ("devolucoes", "Devoluções", "num"), ("quantidade", "Quantidade", "num"), ("total", "Total", "brl")],
                   linhas, ("total",), _periodo_br(de, ate))


def extrato_devolucao(con, _de=None, _ate=None, devolucao_id=None, **_o) -> dict:
    """Devoluções > Relatórios > Extrato: uma devolução com a venda, o cliente e os itens."""
    if not str(devolucao_id or "").isdigit():
        raise ErroNegocio("informe o número da devolução")
    d = con.execute("SELECT d.*, COALESCE(c.nome, 'Consumidor final') cliente, COALESCE(vd.nome, '') vendedor FROM devolucoes d JOIN vendas v ON v.id = d.venda_id "
                    "LEFT JOIN clientes c ON c.id = v.cliente_id LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE d.id = ?", (int(devolucao_id),)).fetchone()
    if not d:
        raise ErroNegocio(f"devolução {devolucao_id} não encontrada")
    linhas = _rows(con, "SELECT p.codigo, p.descricao, p.unidade, i.quantidade, i.preco_unitario preco, "
                        f"{arred_sql('i.quantidade * i.preco_unitario')} total FROM itens_devolucao i JOIN produtos p ON p.id = i.produto_id "
                        "WHERE i.devolucao_id = ? ORDER BY i.id", (d["id"],))
    sub = " · ".join(x for x in ("data " + "/".join(reversed(d["data"][:10].split("-"))), f"venda {d['venda_id']}", d["cliente"],
                                 f"vendedor {d['vendedor']}" if d["vendedor"] else "", d["motivo"] or "",
                                 "CANCELADA" if d["cancelada"] else "ESTORNADA" if d["estornada"] else "") if x)
    return _pronto(f"Devolução nº {d['id']}", [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
                                               ("quantidade", "Quantidade", "num"), ("preco", "Preço", "brl"), ("total", "Total", "brl")], linhas, ("total",), sub)


def lucro_da_venda(con, _de=None, _ate=None, venda_id=None, **_o) -> dict:
    """Lucro bruto e comissão de UMA venda ou orçamento (menu Relatórios da tela de vendas).
    Custo e % de comissão são os do dia da venda; o desconto já vem dentro de cada item."""
    if not str(venda_id or "").isdigit():
        raise ErroNegocio("informe o número da venda")
    v = con.execute("SELECT id, orcamento, desconto, taxa, total FROM vendas WHERE id = ?", (int(venda_id),)).fetchone()
    if not v:
        raise ErroNegocio(f"venda {venda_id} não encontrada")
    linhas = _rows(con, f"SELECT p.codigo, p.descricao, i.quantidade, ROUND({_TOTAL_ITEM}, 2) venda, "
                        f"{arred_sql('i.quantidade * COALESCE(i.custo, p.custo, 0)')} custo, COALESCE(i.comissao, p.comissao, 0) pct_comissao, "
                        f"{_COMISSAO_ITEM} comissao "
                        f"FROM itens_venda i JOIN produtos p ON p.id = i.produto_id WHERE i.venda_id = ? ORDER BY i.id", (v["id"],))
    for l in linhas:
        l["lucro"] = round(l["venda"] - l["custo"], 2)
        l["margem"] = round(100 * l["lucro"] / l["venda"], 2) if l["venda"] else 0
    rel = _pronto(f"Lucro bruto e comissão {'do orçamento' if v['orcamento'] else 'da venda'} {v['id']}",
                  [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("quantidade", "Qtd.", "num"),
                   ("venda", "Venda", "brl"), ("custo", "Custo", "brl"), ("lucro", "Lucro bruto", "brl"), ("margem", "Margem %", "brl"),
                   ("pct_comissao", "Comissão %", "brl"), ("comissao", "Comissão", "brl")],
                  linhas, ("venda", "custo", "lucro", "comissao"),
                  "custo e % de comissão do dia da venda; a taxa de cartão/Pix não entra no lucro")
    total = rel["totais"]["venda"]
    rel["totais"]["margem"] = round(100 * rel["totais"]["lucro"] / total, 2) if total else 0
    return rel


COMISSAO_POR = {"vendedor": ("Vendedor", "COALESCE(vd.nome, '(sem vendedor)')"),
                "produto": ("Produto", "p.codigo || ' - ' || p.descricao"),
                "venda": ("Venda", "printf('%d · %s', v.id, COALESCE(vd.nome, '(sem vendedor)'))")}


def comissao(con, de=None, ate=None, agrupar: str = "vendedor", **filtros) -> dict:
    """Comissão = % de comissão do produto no dia da venda sobre o total de cada item vendido."""
    if agrupar not in COMISSAO_POR:
        raise ErroNegocio(f"comissão por {agrupar}? use vendedor, produto ou venda")
    de, ate = _periodo(de, ate)
    rotulo, expr = COMISSAO_POR[agrupar]
    onde, args, _itens, desc_filtros = _onde(de, ate, filtros, con)
    linhas = _rows(con, f"SELECT {expr} grupo, COUNT(DISTINCT v.id) vendas, ROUND(SUM({_TOTAL_ITEM}), 2) total, "
                        f"ROUND(SUM({_COMISSAO_ITEM}), 2) comissao "
                        f"{_JUNCOES}{_JUNCOES_ITENS} WHERE {onde} GROUP BY 1 "
                        f"ORDER BY {'MIN(v.id)' if agrupar == 'venda' else 'comissao DESC'} LIMIT ?", [*args, rg.limite_linhas(con)])
    sub = " · ".join(x for x in (_periodo_br(de, ate), "comissão pelo % do dia da venda", desc_filtros) if x)
    return _pronto(f"Comissão do vendedor por {rotulo.lower()}", [("grupo", rotulo, "texto"), ("vendas", "Vendas", "num"),
                   ("total", "Total dos itens", "brl"), ("comissao", "Comissão", "brl")], linhas, ("total", "comissao"), sub)


def resumo_movimento(con, de=None, ate=None, **_o) -> dict:
    """Relatório geral do período: vendas, descontos, estornos, orçamentos, formas de pagamento, contas e compras."""
    de, ate = _periodo(de, ate)

    def um(sql, *a):
        r = con.execute(sql, (de, ate, *a)).fetchone()
        return (r[0] or 0, round(r[1] or 0, 2)) if len(r) > 1 else (r[0] or 0, None)

    linhas = []

    def linha(grupo, item, qtd, valor):
        linhas.append({"grupo": grupo, "item": item, "quantidade": qtd, "valor": valor})

    base = "FROM vendas WHERE orcamento = 0 AND data BETWEEN ? AND ?"
    n, total = um(f"SELECT COUNT(*), SUM(total) {base} AND estornada = 0 AND pendente = 0")
    linha("Vendas", "Vendas concluídas", n, total)
    linha("Vendas", "Descontos dados", *um(f"SELECT COUNT(*), SUM(desconto) {base} AND estornada = 0 AND pendente = 0 AND desconto > 0"))
    linha("Vendas", "Vendas estornadas (canceladas)", *um(f"SELECT COUNT(*), SUM(total) {base} AND estornada = 1"))
    linha("Vendas", "Vendas não concluídas (pendentes)", *um(
        "SELECT COUNT(*), SUM(total) FROM vendas WHERE orcamento = 1 AND pendente = 1 AND convertido_em IS NULL AND estornada = 0 "
        "AND data BETWEEN ? AND ?"))  # a venda aberta fica com orcamento = 1 até concluir
    linha("Vendas", "Orçamentos feitos", *um("SELECT COUNT(*), SUM(total) FROM vendas WHERE orcamento = 1 AND pendente = 0 AND data BETWEEN ? AND ?"))
    from opensac_core.servicos import FORMAS_PAGAMENTO
    for r in _rows(con, "SELECT COALESCE(NULLIF(g.forma, ''), 'outros') forma, COUNT(DISTINCT g.venda_id) n, "
                        "ROUND(SUM(g.total), 2) valor FROM v_pagamentos g JOIN vendas v ON v.id = g.venda_id "
                        "WHERE g.orcamento = 0 AND g.estornada = 0 AND v.pendente = 0 AND g.data BETWEEN ? AND ? "
                        "GROUP BY 1 ORDER BY valor DESC", (de, ate)):
        linha("Formas de pagamento das vendas", FORMAS_PAGAMENTO.get(r["forma"], "Não informado"), r["n"], r["valor"])
    for tipo, nome in (("receber", "Contas a receber"), ("pagar", "Contas a pagar")):
        linha(nome, "Recebidas" if tipo == "receber" else "Pagas", *um(
            "SELECT COUNT(*), SUM(COALESCE(total_recebido, valor)) FROM titulos WHERE quitado = 1 AND COALESCE(forma_recebimento, '') <> 'cancelada' "
            "AND data_recebimento BETWEEN ? AND ? AND tipo = ?", tipo))
        linha(nome, "Lançadas no período", *um("SELECT COUNT(*), SUM(valor) FROM titulos WHERE emissao BETWEEN ? AND ? AND tipo = ? "
                                                 "AND titulo_origem_id IS NULL", tipo))
    linha("Compras", "Compras", *um("SELECT COUNT(*), SUM(total) FROM compras WHERE estornada = 0 AND concluida = 1 AND data BETWEEN ? AND ?"))
    custo = con.execute(f"SELECT ROUND(SUM({arred_sql('i.quantidade * COALESCE(i.custo, p.custo, 0)')}), 2) FROM vendas v {_JUNCOES_ITENS} WHERE v.orcamento = 0 "
                        "AND v.estornada = 0 AND v.pendente = 0 AND v.data BETWEEN ? AND ?", (de, ate)).fetchone()[0] or 0
    linha("Resultado", "Custo dos produtos vendidos (custo do dia da venda)", None, round(custo, 2))
    linha("Resultado", "Lucro bruto estimado (vendas − custo)", None, round((total or 0) - custo, 2))
    rel = _pronto("Resumo do movimento", [("grupo", "Grupo", "texto"), ("item", "Item", "texto"),
                                          ("quantidade", "Quantidade", "num"), ("valor", "Valor", "brl")], linhas, (),
                  f"{_periodo_br(de, ate)} · custo do dia da venda")
    return rel


def comissao_recebida(con, de=None, ate=None, so_baixados: bool = False) -> dict:
    """Comissão do vendedor só sobre o que o cliente já pagou no período: à vista conta no dia da venda e o crediário no dia do
    recebimento (só o capital). so_baixados: cheque conta quando compensa e cartão quando a operadora deposita."""
    de, ate = _periodo(de, ate)
    fora = ("'crediario', 'cheque_pre'" + (", 'cheque', 'debito', 'credito'" if so_baixados else ""))
    partes = [("SELECT venda_id, total - taxa valor FROM v_pagamentos WHERE orcamento = 0 AND estornada = 0 AND data BETWEEN ? AND ? "
               f"AND forma NOT IN ({fora})"),
              ("SELECT origem_id, total_recebido - juro_recebido FROM titulos WHERE tipo = 'receber' AND quitado = 1 "
               "AND origem_id IS NOT NULL AND data_recebimento BETWEEN ? AND ?" +
               (" AND COALESCE(forma_recebimento, '') NOT IN ('cheque', 'cheque_pre') "
                # conta baixada por cheque: conta pelo cheque, logo abaixo (até a 1.0.9 ela ficava como recebida em dinheiro)
                "AND id NOT IN (SELECT titulo_id FROM cheques WHERE titulo_id IS NOT NULL AND situacao = 'compensado')" if so_baixados else "")),
              "SELECT venda_id, -(valor - abatido) FROM devolucoes WHERE estornada = 0 AND data BETWEEN ? AND ?"]
    if so_baixados:
        partes += ["SELECT venda_id, bruto FROM recebiveis_cartao WHERE forma <> 'pix' AND recebido_em BETWEEN ? AND ?",
                   "SELECT COALESCE(c.venda_id, t.origem_id) venda_id, c.valor FROM cheques c LEFT JOIN titulos t ON t.id = c.titulo_id "
                   "WHERE COALESCE(c.venda_id, t.origem_id) IS NOT NULL AND c.situacao = 'compensado' AND c.data_baixa BETWEEN ? AND ?"]
    linhas = _rows(con, f"WITH rec AS (SELECT venda_id, SUM(valor) valor FROM ({' UNION ALL '.join(partes)}) GROUP BY venda_id), "
                        f"itens AS (SELECT i.venda_id, SUM({_TOTAL_ITEM}) total, SUM({_COMISSAO_ITEM}) comissao FROM itens_venda i "
                        "JOIN produtos p ON p.id = i.produto_id WHERE i.venda_id IN (SELECT venda_id FROM rec) GROUP BY i.venda_id) "
                        "SELECT COALESCE(vd.nome, '(sem vendedor)') grupo, COUNT(*) vendas, ROUND(SUM(r.valor), 2) recebido, "
                        "ROUND(SUM(CASE WHEN t.total > 0 THEN r.valor * t.comissao / t.total ELSE 0 END), 2) comissao "
                        "FROM rec r JOIN vendas v ON v.id = r.venda_id JOIN itens t ON t.venda_id = v.id "
                        "LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE v.estornada = 0 AND v.orcamento = 0 "
                        "GROUP BY v.vendedor_id ORDER BY comissao DESC", [x for _ in partes for x in (de, ate)])
    for l in linhas:
        l["pct"] = round(100 * l["comissao"] / l["recebido"], 2) if l["recebido"] else 0
    sub = _periodo_br(de, ate) + (" · só cheques compensados e cartões já depositados" if so_baixados else "")
    return _pronto("Comissão do vendedor sobre o total recebido",
                   [("grupo", "Vendedor", "texto"), ("vendas", "Vendas", "num"), ("recebido", "Total recebido", "brl"),
                    ("comissao", "Comissão", "brl"), ("pct", "Comissão %", "brl")], linhas, ("vendas", "recebido", "comissao"), sub)
