"""Produtos > Relatórios (Tabela de preços, Estoque sintético e analítico) e Produtos > Consultas (Últimas compras,
Movimentação de estoque, Alteração manual de estoque), como no manual do original."""
from datetime import date, timedelta

from opensac_core.dinheiro import arredondar
from opensac_core.servicos import ErroNegocio

AGRUPAR = {"grupo": "Grupo", "fabricante": "Fabricante"}


def _produtos(con, grupo=None, fabricante=None, agrupar=None) -> list[dict]:
    onde, args = ["ativo = 1"], []
    for campo, valor in (("grupo", grupo), ("fabricante", fabricante)):
        if valor:
            onde.append(f"{campo} = ?")
            args.append(valor)
    ordem = f"COALESCE({agrupar}, ''), descricao" if agrupar in AGRUPAR else "descricao"
    return [dict(p) for p in con.execute(f"SELECT * FROM produtos WHERE {' AND '.join(onde)} ORDER BY {ordem}", args)]


def _pronto(titulo, colunas, linhas, somar=(), subtitulo=""):
    from opensac_core.relatorios_gerais import _pronto as pronto
    return pronto(titulo, colunas, linhas, somar, subtitulo)


def _filtro_texto(grupo, fabricante) -> str:
    return " · ".join(x for x in (f"grupo {grupo}" if grupo else "", f"fabricante {fabricante}" if fabricante else "") if x)


def tabela_precos(con, de=None, ate=None, grupo=None, fabricante=None, agrupar=None, tabelas=None, estoque=None, **_o):
    """Simples ou agrupada por grupo/fabricante; até 5 tabelas de preço lado a lado, como no original (ou quantas quiser, com
    a opção `relatorio_tabelas_sem_limite`); vazio = só o preço de venda."""
    from opensac_core import configuracao, tabelas_preco
    from opensac_core.cadastros import preco_vigente
    ids = [int(t) for t in str(tabelas or "").split(",") if t.strip().isdigit()]
    if configuracao.obter(con, "relatorio_tabelas_sem_limite") != "1":
        ids = ids[:5]
    nomes = {t["id"]: t["nome"] for t in tabelas_preco.listar(con)}
    if any(i not in nomes for i in ids):
        raise ErroNegocio("tabela de preço não encontrada")
    colunas = [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto")]
    if agrupar in AGRUPAR:
        colunas.insert(0, (agrupar, AGRUPAR[agrupar], "texto"))
    if estoque:
        colunas.append(("estoque", "Estoque", "num"))
    colunas += [(f"t{i}", nomes[i], "brl") for i in ids] if ids else [("preco", "Preço", "brl")]
    linhas = []
    for p in _produtos(con, grupo, fabricante, agrupar):
        linha = {k: p[k] for k in ("codigo", "descricao", "unidade", "estoque")} | {"preco": preco_vigente(p)}
        if agrupar in AGRUPAR:
            linha[agrupar] = p[agrupar] or "(sem)"
        for i in ids:
            linha[f"t{i}"] = tabelas_preco.preco_unitario(con, i, p)
        linhas.append(linha)
    return _pronto("Tabela de preços", colunas, linhas, (), _filtro_texto(grupo, fabricante) or "produtos ativos")


def estoque_sintetico(con, de=None, ate=None, grupo=None, fabricante=None, agrupar=None, base=None, **_o):
    """Quantidade em estoque e valor a preço de custo ou de venda (base=venda), à escolha."""
    from opensac_core.cadastros import preco_vigente
    venda = base == "venda"
    linhas = []
    for p in _produtos(con, grupo, fabricante, agrupar):
        unit = preco_vigente(p) if venda else p["custo"]
        linhas.append({"codigo": p["codigo"], "descricao": p["descricao"], "unidade": p["unidade"], "estoque": p["estoque"],
                       "unitario": unit, "valor": arredondar(p["estoque"] * unit, 2), **({agrupar: p[agrupar] or "(sem)"} if agrupar in AGRUPAR else {})})
    rotulo = "Venda" if venda else "Custo"
    colunas = [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
               ("estoque", "Estoque", "num"), ("unitario", rotulo, "brl"), ("valor", f"Total a {rotulo.lower()}", "brl")]
    if agrupar in AGRUPAR:
        colunas.insert(0, (agrupar, AGRUPAR[agrupar], "texto"))
    return _pronto(f"Estoque sintético (a preço de {rotulo.lower()})", colunas, linhas, ("valor",),
                   _filtro_texto(grupo, fabricante) or "produtos ativos")


def estoque_analitico(con, de=None, ate=None, grupo=None, fabricante=None, agrupar=None, **_o):
    """Estoque, custo e venda (unitário e total) e a margem de lucro (sobre o preço de venda, como no original)."""
    from opensac_core.cadastros import preco_vigente
    linhas = []
    for p in _produtos(con, grupo, fabricante, agrupar):
        venda = preco_vigente(p)
        linhas.append({"codigo": p["codigo"], "descricao": p["descricao"], "estoque": p["estoque"], "custo": p["custo"],
                       "venda": venda, "total_custo": arredondar(p["estoque"] * p["custo"], 2),
                       "total_venda": arredondar(p["estoque"] * venda, 2),
                       "margem": arredondar((venda - p["custo"]) * 100 / venda, 2) if venda else 0.0,
                       **({agrupar: p[agrupar] or "(sem)"} if agrupar in AGRUPAR else {})})
    colunas = [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("estoque", "Estoque", "num"),
               ("custo", "Custo", "brl"), ("venda", "Venda", "brl"), ("margem", "Margem %", "num"),
               ("total_custo", "Total custo", "brl"), ("total_venda", "Total venda", "brl")]
    if agrupar in AGRUPAR:
        colunas.insert(0, (agrupar, AGRUPAR[agrupar], "texto"))
    return _pronto("Estoque analítico", colunas, linhas, ("total_custo", "total_venda"),
                   (_filtro_texto(grupo, fabricante) or "produtos ativos") + " · margem sobre o preço de venda")


def estoque_medio(con, de=None, ate=None, grupo=None, fabricante=None, **_o):
    """Entradas e saídas do período por produto, a média de saída por mês e a sugestão de compra, com a conta do original:
    o que saiu no período menos o estoque de hoje; para o próximo mês, essa falta dividida pelos meses do período."""
    from opensac_core.relatorios_gerais import _periodo
    de, ate = _periodo(de, ate)
    meses = (int(ate[:4]) - int(de[:4])) * 12 + int(ate[5:7]) - int(de[5:7]) + 1
    sql = """SELECT produto_id, SUM(MAX(q, 0)), SUM(MAX(-q, 0)) FROM (
        SELECT i.produto_id, -i.quantidade q FROM vendas v JOIN itens_venda i ON v.id = i.venda_id
            WHERE v.orcamento = 0 AND v.estornada = 0 AND v.pendente = 0 AND SUBSTR(v.data, 1, 10) BETWEEN :de AND :ate
        UNION ALL SELECT i.produto_id, i.quantidade FROM compras c JOIN itens_compra i ON c.id = i.compra_id
            WHERE c.estornada = 0 AND c.concluida = 1 AND SUBSTR(c.data, 1, 10) BETWEEN :de AND :ate
        UNION ALL SELECT i.produto_id, i.quantidade FROM devolucoes d JOIN itens_devolucao i ON d.id = i.devolucao_id
            WHERE d.estornada = 0 AND SUBSTR(d.data, 1, 10) BETWEEN :de AND :ate
        UNION ALL SELECT i.produto_id, -i.quantidade FROM baixas_estoque b JOIN itens_baixa i ON b.id = i.baixa_id
            WHERE b.estornada = 0 AND SUBSTR(b.data, 1, 10) BETWEEN :de AND :ate
        UNION ALL SELECT a.produto_id, a.depois - a.antes FROM ajustes_estoque a WHERE SUBSTR(a.quando, 1, 10) BETWEEN :de AND :ate
    ) GROUP BY produto_id"""
    mov = {r[0]: (r[1], r[2]) for r in con.execute(sql, {"de": de, "ate": ate})}
    linhas = []
    for p in _produtos(con, grupo, fabricante):
        if p["id"] in mov:
            entrou, saiu = mov[p["id"]]
            falta = max(saiu - p["estoque"], 0)
            linhas.append({"codigo": p["codigo"], "descricao": p["descricao"], "estoque": p["estoque"], "entrou": round(entrou, 3),
                           "saiu": round(saiu, 3), "media": round(saiu / meses, 3), "comprar": round(falta, 3), "comprar_mes": round(falta / meses, 3)})
    return _pronto("Estoque médio e sugestão de compra", [
        ("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("estoque", "Estoque", "num"), ("entrou", "Entrou", "num"),
        ("saiu", "Saiu", "num"), ("media", "Saída por mês", "num"), ("comprar", "Comprar p/ período igual", "num"),
        ("comprar_mes", "Comprar p/ 1 mês", "num")], linhas, (), f"{de} a {ate} ({meses} mês(es)) · só produtos com movimento")


def sugestao_compra(con, de=None, ate=None, dias=None, grupo=None, fabricante=None, exibir="", zeradas=False, **_o):
    """Produtos > Consultas > Sugestão de compra, com a conta do original: (vendido no período ÷ dias do período) × dias a
    suprir − estoque. Só aparece quem precisa de 1 ou mais (`zeradas` mostra todos). `exibir`: colunas a mais."""
    from opensac_core.relatorios_gerais import _periodo
    ate = ate or date.today().isoformat()
    de, ate = _periodo(de or (date.fromisoformat(ate) - timedelta(days=30)).isoformat(), ate)
    try:
        dias = int(dias or 30)
    except ValueError:
        dias = 0
    if not 1 <= dias <= 999:
        raise ErroNegocio("dias a suprir: de 1 a 999")
    periodo = (date.fromisoformat(ate) - date.fromisoformat(de)).days + 1
    vendido = dict(con.execute("""SELECT i.produto_id, SUM(i.quantidade) FROM vendas v JOIN itens_venda i ON v.id = i.venda_id
        WHERE v.orcamento = 0 AND v.estornada = 0 AND v.pendente = 0 AND SUBSTR(v.data, 1, 10) BETWEEN ? AND ? GROUP BY i.produto_id""", (de, ate)))
    comprado = dict(con.execute("""SELECT i.produto_id, SUM(i.quantidade) FROM compras c JOIN itens_compra i ON c.id = i.compra_id
        WHERE c.estornada = 0 AND c.concluida = 1 AND SUBSTR(c.data, 1, 10) BETWEEN ? AND ? GROUP BY i.produto_id""", (de, ate)))
    linhas = []
    for p in _produtos(con, grupo, fabricante):
        por_dia = round((vendido.get(p["id"]) or 0) * 1000) // periodo  # milésimos: o original corta a média na 3ª casa
        falta = max(round(por_dia * dias / 1000 - (p["estoque"] or 0), 3), 0)
        if falta >= 1 or zeradas:
            linhas.append({"codigo": p["codigo"], "gtin": p["codigo_barras"] or "", "referencia": p["referencia"] or "", "descricao": p["descricao"],
                           "fabricante": p["fabricante"] or "", "grupo": p["grupo"] or "", "compras": round(comprado.get(p["id"]) or 0, 3),
                           "vendas": round(vendido.get(p["id"]) or 0, 3), "estoque": p["estoque"], "comprar": int(falta + 0.5), "unidade": p["unidade"] or ""})
    a_mais = {x for x in (exibir or "").split(",") if x}
    colunas = [c for c in (("codigo", "Código", "texto"), ("gtin", "GTIN", "texto"), ("referencia", "Referência", "texto"), ("descricao", "Descrição", "texto"),
                           ("fabricante", "Fabricante", "texto"), ("grupo", "Grupo", "texto"), ("compras", "Compras no período", "num"),
                           ("vendas", "Vendas no período", "num"), ("estoque", "Estoque", "num"), ("comprar", "Comprar", "num"), ("unidade", "Unidade", "texto"))
               if c[0] in ("codigo", "descricao", "estoque", "comprar", "unidade") or c[0] in a_mais]
    return _pronto("Sugestão de compra", colunas, linhas, (), " · ".join(x for x in (
        f"vendas de {_data(de)} a {_data(ate)}", f"para {dias} dias", _filtro_texto(grupo, fabricante)) if x))


def _data(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


# ---------- consultas de um produto ----------
def registrar_ajuste(con, produto_id: int, antes: float, depois: float, usuario: str = "", motivo: str = "") -> None:
    """Guarda a alteração manual de estoque (Alterar estoque F5) para a consulta do manual."""
    con.execute("INSERT INTO ajustes_estoque (produto_id, antes, depois, usuario, motivo) VALUES (?, ?, ?, ?, ?)",
                (produto_id, antes, depois, usuario or None, motivo or None))  # quem chama grava (commit)


def ultimas_compras(con, produto_id: int, limite: int = 200) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT c.id compra, c.data, COALESCE(f.nome, '') fornecedor, c.documento, i.quantidade, i.custo_unitario "
        "FROM itens_compra i JOIN compras c ON c.id = i.compra_id LEFT JOIN fornecedores f ON f.id = c.fornecedor_id "
        "WHERE i.produto_id = ? AND c.estornada = 0 AND c.concluida = 1 ORDER BY c.data DESC, c.id DESC LIMIT ?",
        (produto_id, int(limite)))]


def ultimas_vendas(con, produto_id: int, limite: int = 200) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT v.id venda, v.data, COALESCE(c.nome, 'consumidor') cliente, COALESCE(d.nome, '') vendedor, i.quantidade, "
        "i.preco_unitario FROM itens_venda i JOIN vendas v ON v.id = i.venda_id LEFT JOIN clientes c ON c.id = v.cliente_id "
        "LEFT JOIN vendedores d ON d.id = v.vendedor_id WHERE i.produto_id = ? AND v.orcamento = 0 AND v.estornada = 0 "
        "ORDER BY v.data DESC, v.id DESC LIMIT ?", (produto_id, int(limite)))]


def alteracoes_manuais(con, produto_id: int | None = None, limite: int = 200) -> list[dict]:
    """De um produto ou de todos (produto_id None)."""
    onde, args = ("WHERE a.produto_id = ?", [produto_id]) if produto_id else ("", [])
    return [dict(r) for r in con.execute(
        f"SELECT a.quando, p.codigo, p.descricao, a.antes, a.depois, ROUND(a.depois - a.antes, 4) diferenca, "
        f"COALESCE(a.usuario, '') usuario, COALESCE(a.motivo, '') motivo FROM ajustes_estoque a "
        f"JOIN produtos p ON p.id = a.produto_id {onde} ORDER BY a.id DESC LIMIT ?", (*args, int(limite)))]


def movimentacao(con, produto_id: int, limite: int = 200) -> list[dict]:
    """Todas as entradas e saídas do produto (mais novas primeiro), com o documento de origem."""
    sql = """
    SELECT v.data, 'Venda' tipo, v.id documento, -i.quantidade quantidade FROM itens_venda i JOIN vendas v ON v.id = i.venda_id
        WHERE i.produto_id = :p AND v.orcamento = 0 AND v.estornada = 0
    UNION ALL SELECT c.data, 'Compra', c.id, i.quantidade FROM itens_compra i JOIN compras c ON c.id = i.compra_id
        WHERE i.produto_id = :p AND c.estornada = 0 AND c.concluida = 1
    UNION ALL SELECT d.data, 'Devolução de venda', d.venda_id, i.quantidade FROM itens_devolucao i
        JOIN devolucoes d ON d.id = i.devolucao_id JOIN vendas dv ON dv.id = d.venda_id
        WHERE i.produto_id = :p AND dv.estornada = 0 AND d.estornada = 0
    UNION ALL SELECT b.data, CASE b.tipo WHEN 'perda' THEN 'Perda' WHEN 'consumo' THEN 'Consumo interno' ELSE 'Doação' END,
        b.id, -i.quantidade FROM itens_baixa i JOIN baixas_estoque b ON b.id = i.baixa_id
        WHERE i.produto_id = :p AND b.estornada = 0
    UNION ALL SELECT substr(a.quando, 1, 10), 'Alteração manual', a.id, a.depois - a.antes FROM ajustes_estoque a
        WHERE a.produto_id = :p
    ORDER BY 1 DESC LIMIT :lim"""
    return [{"data": r[0], "tipo": r[1], "documento": r[2], "entrada": r[3] if r[3] > 0 else 0.0,
             "saida": -r[3] if r[3] < 0 else 0.0} for r in con.execute(sql, {"p": produto_id, "lim": int(limite)})]
