"""Relatórios de compras do manual: Esta compra, Listagem de compras, Produtos comprados e Total de compra por data
de entrada, por mês de entrada e por fornecedor. Só compras não estornadas; tudo somado no banco (SQL)."""
from opensac_core import relatorios_gerais as rg
from opensac_core.dinheiro import arred_sql
from opensac_core.relatorios_gerais import _periodo, _pronto, _rows
from opensac_core.servicos import ErroNegocio

_BASE = "FROM compras c LEFT JOIN fornecedores f ON f.id = c.fornecedor_id WHERE c.estornada = 0 AND c.concluida = 1 AND c.data BETWEEN ? AND ?"
_ITENS = ("FROM itens_compra i JOIN compras c ON c.id = i.compra_id JOIN produtos p ON p.id = i.produto_id "
          "WHERE c.estornada = 0 AND c.concluida = 1 AND c.data BETWEEN ? AND ?")


def _br(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def listagem(con, de=None, ate=None, **_o) -> dict:
    """Todas as compras do período (as mais recentes, se o limite estiver ligado); totais do período todo."""
    de, ate = _periodo(de, ate)
    n, total = con.execute(f"SELECT COUNT(*), COALESCE(SUM(c.total), 0) {_BASE}", (de, ate)).fetchone()
    linhas = _rows(con, "SELECT c.id, c.data, COALESCE(f.nome, '') fornecedor, COALESCE(c.documento, '') documento, "
                        "(SELECT COUNT(*) FROM itens_compra i WHERE i.compra_id = c.id) itens, c.total "
                        f"{_BASE} ORDER BY c.data DESC, c.id DESC LIMIT ?", (de, ate, rg.limite_linhas(con)))
    linhas.reverse()
    aviso = f"mostrando as {len(linhas)} mais recentes de {n}; o total é do período todo" if n > len(linhas) else ""
    rel = _pronto("Listagem de compras", [("id", "Nº", "num"), ("data", "Entrada", "data"), ("fornecedor", "Fornecedor", "texto"),
                                          ("documento", "Nota / documento", "texto"), ("itens", "Itens", "num"),
                                          ("total", "Total", "brl")], linhas, (),
                  " · ".join(x for x in (f"{_br(de)} a {_br(ate)}", "sem as estornadas", aviso) if x))
    rel["totais"] = {"total": round(total, 2)}
    return rel


def produtos_comprados(con, de=None, ate=None, **_o) -> dict:
    """Quanto entrou de cada produto no período, na unidade do produto, com o custo médio."""
    de, ate = _periodo(de, ate)
    linhas = _rows(con, "SELECT p.codigo, p.descricao, p.unidade, COUNT(DISTINCT c.id) compras, ROUND(SUM(i.quantidade), 6) quantidade, "
                        f"ROUND(SUM({arred_sql('i.quantidade * i.custo_unitario')}), 2) total {_ITENS} "
                        "GROUP BY p.id ORDER BY total DESC LIMIT ?", (de, ate, rg.limite_linhas(con)))
    for l in linhas:
        l["medio"] = round(l["total"] / l["quantidade"], 4) if l["quantidade"] else 0
    return _pronto("Produtos comprados", [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
                                          ("compras", "Compras", "num"), ("quantidade", "Quantidade", "num"),
                                          ("medio", "Custo médio", "brl"), ("total", "Total", "brl")],
                   linhas, ("total",), f"{_br(de)} a {_br(ate)} · quantidade na unidade do produto")


TOTAL_POR = {"data": ("data de entrada", "Entrada", "c.data", "data"),
             "mes": ("mês de entrada", "Mês", "substr(c.data, 1, 7)", "texto"),
             "fornecedor": ("fornecedor", "Fornecedor", "COALESCE(f.nome, '(sem fornecedor)')", "texto")}


def total_por(con, de=None, ate=None, agrupar: str = "data", **_o) -> dict:
    if agrupar not in TOTAL_POR:
        raise ErroNegocio(f"total de compra por {agrupar}? use data, mes ou fornecedor")
    de, ate = _periodo(de, ate)
    nome, rotulo, expr, tipo = TOTAL_POR[agrupar]
    ordem = "1" if agrupar != "fornecedor" else "total DESC"
    linhas = _rows(con, f"SELECT {expr} grupo, COUNT(*) compras, ROUND(SUM(c.total), 2) total {_BASE} GROUP BY 1 ORDER BY {ordem}",
                   (de, ate))
    geral = sum(l["total"] or 0 for l in linhas) or 1
    for l in linhas:
        l["percentual"] = round(100 * (l["total"] or 0) / geral, 2)
    return _pronto(f"Total de compra por {nome}", [("grupo", rotulo, tipo), ("compras", "Compras", "num"), ("total", "Total", "brl"),
                                                   ("percentual", "% do total", "brl")], linhas, ("compras", "total"),
                   f"{_br(de)} a {_br(ate)} · sem as estornadas")


def esta_compra(con, _de=None, _ate=None, compra_id=None, **_o) -> dict:
    """Itens de uma compra (menu Relatórios da compra)."""
    if not str(compra_id or "").isdigit():
        raise ErroNegocio("informe o número da compra")
    c = con.execute("SELECT c.id, c.data, c.documento, c.estornada, COALESCE(f.nome, '') fornecedor FROM compras c "
                    "LEFT JOIN fornecedores f ON f.id = c.fornecedor_id WHERE c.id = ?", (int(compra_id),)).fetchone()
    if not c:
        raise ErroNegocio(f"compra {compra_id} não encontrada")
    linhas = _rows(con, "SELECT p.codigo, p.descricao, COALESCE(i.embalagem, p.unidade) unidade, i.quantidade / i.fator quantidade, "
                        f"ROUND(i.custo_unitario * i.fator, 4) custo, {arred_sql('i.quantidade * i.custo_unitario')} total "
                        "FROM itens_compra i JOIN produtos p ON p.id = i.produto_id WHERE i.compra_id = ? ORDER BY i.id", (c["id"],))
    sub = " · ".join(x for x in (f"entrada {_br(c['data'])}", c["fornecedor"], f"nota {c['documento']}" if c["documento"] else "",
                                 "ESTORNADA" if c["estornada"] else "") if x)
    return _pronto(f"Compra {c['id']}", [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
                                         ("quantidade", "Quantidade", "num"), ("custo", "Custo", "brl"), ("total", "Total", "brl")],
                   linhas, ("total",), sub)
