"""Relatórios de perdas, consumo interno e doações (menu Relatórios de cada tela, como no manual):
Extrato, Total por motivo (perdas), Total por produto e Guia de doação. Só registros não estornados; somas no banco."""
from opensac_core import relatorios_gerais as rg
from opensac_core.dinheiro import arred_sql
from opensac_core.relatorios_gerais import _periodo, _pronto, _rows
from opensac_core.servicos import TIPOS_BAIXA, ErroNegocio

_ITENS = ("FROM itens_baixa i JOIN baixas_estoque b ON b.id = i.baixa_id JOIN produtos p ON p.id = i.produto_id "
          "WHERE b.tipo = ? AND b.estornada = 0 AND b.data BETWEEN ? AND ?")
_NOME = {"perda": "perdas", "consumo": "consumo interno", "doacao": "doações"}


def _br(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def _tipo(tipo: str) -> str:
    if tipo not in TIPOS_BAIXA:
        raise ErroNegocio(f"tipo desconhecido: {tipo}")
    return tipo


def extrato(con, de=None, ate=None, tipo: str = "perda", **_o) -> dict:
    """Cada produto de cada registro do período, com custo e venda (totais do período todo)."""
    tipo, (de, ate) = _tipo(tipo), _periodo(de, ate)
    detalhe = {"perda": "b.motivo", "doacao": "b.destinatario"}.get(tipo, "NULL")
    linhas = _rows(con, f"SELECT b.id, b.data, COALESCE({detalhe}, '') detalhe, p.codigo, p.descricao, p.unidade, i.quantidade, "
                        f"{arred_sql('i.quantidade * i.custo_unitario')} custo, {arred_sql('i.quantidade * i.preco_unitario')} venda, "
                        f"COALESCE(b.observacoes, '') observacoes {_ITENS} ORDER BY b.data, b.id, i.id LIMIT ?",
                   (tipo, de, ate, rg.limite_linhas(con)))
    colunas = [("id", "Nº", "num"), ("data", "Data", "data")]
    if tipo != "consumo":
        colunas.append(("detalhe", "Motivo" if tipo == "perda" else "Donatário", "texto"))
    colunas += [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
                ("quantidade", "Quantidade", "num"), ("custo", "Total custo", "brl"), ("venda", "Total venda", "brl"),
                ("observacoes", "Observações", "texto")]
    rel = _pronto(f"Extrato de {_NOME[tipo]}", colunas, linhas, (), f"{_br(de)} a {_br(ate)} · sem os estornados")
    custo, venda = con.execute(f"SELECT COALESCE(SUM({arred_sql('i.quantidade * i.custo_unitario')}), 0), "
                               f"COALESCE(SUM({arred_sql('i.quantidade * i.preco_unitario')}), 0) {_ITENS}", (tipo, de, ate)).fetchone()
    rel["totais"] = {"custo": round(custo, 2), "venda": round(venda, 2)}
    return rel


def total_por_produto(con, de=None, ate=None, tipo: str = "perda", **_o) -> dict:
    tipo, (de, ate) = _tipo(tipo), _periodo(de, ate)
    linhas = _rows(con, "SELECT p.codigo, p.descricao, p.unidade, ROUND(SUM(i.quantidade), 6) quantidade, "
                        f"ROUND(SUM({arred_sql('i.quantidade * i.custo_unitario')}), 2) custo, ROUND(SUM({arred_sql('i.quantidade * i.preco_unitario')}), 2) venda "
                        f"{_ITENS} GROUP BY p.id ORDER BY custo DESC", (tipo, de, ate))
    return _pronto(f"Total de {_NOME[tipo]} por produto", [
        ("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
        ("quantidade", "Quantidade", "num"), ("custo", "Total custo", "brl"), ("venda", "Total venda", "brl")],
        linhas, ("custo", "venda"), f"{_br(de)} a {_br(ate)} · sem os estornados")


def total_por_motivo(con, de=None, ate=None, **_o) -> dict:
    de, ate = _periodo(de, ate)
    linhas = _rows(con, "SELECT COALESCE(b.motivo, 'OUTRO') motivo, COUNT(DISTINCT b.id) registros, "
                        f"ROUND(SUM({arred_sql('i.quantidade * i.custo_unitario')}), 2) custo, ROUND(SUM({arred_sql('i.quantidade * i.preco_unitario')}), 2) venda "
                        f"{_ITENS} GROUP BY 1 ORDER BY custo DESC", ("perda", de, ate))
    return _pronto("Total de perdas por motivo", [("motivo", "Motivo", "texto"), ("registros", "Registros", "num"),
                                                  ("custo", "Total custo", "brl"), ("venda", "Total venda", "brl")],
                   linhas, ("registros", "custo", "venda"), f"{_br(de)} a {_br(ate)} · sem os estornados")


def guia_doacao(con, _de=None, _ate=None, baixa_id=None, **_o) -> dict:
    """Relatórios > Esta movimentação: a guia de uma doação, uma perda ou um consumo, com os itens e totais."""
    if not str(baixa_id or "").isdigit():
        raise ErroNegocio("informe o número do registro")
    b = con.execute("SELECT id, tipo, data, destinatario, motivo, observacoes, estornada FROM baixas_estoque WHERE id = ?",
                    (int(baixa_id),)).fetchone()
    if not b:
        raise ErroNegocio(f"registro {baixa_id} não encontrado")
    doacao = b["tipo"] == "doacao"
    linhas = _rows(con, "SELECT p.codigo, p.descricao, p.unidade, i.quantidade, i.custo_unitario custo_un, i.preco_unitario venda_un, "
                        f"{arred_sql('i.quantidade * i.custo_unitario')} custo, {arred_sql('i.quantidade * i.preco_unitario')} venda "
                        "FROM itens_baixa i JOIN produtos p ON p.id = i.produto_id WHERE i.baixa_id = ? ORDER BY i.id", (b["id"],))
    sub = " · ".join(x for x in (f"data {_br(b['data'])}", f"donatário: {b['destinatario'] or ''}" if doacao else b["motivo"] or "", b["observacoes"] or "",
                                 "ESTORNADA" if b["estornada"] else "") if x)
    rel = _pronto(f"{'Guia de doação' if doacao else TIPOS_BAIXA[b['tipo']]} nº {b['id']}", [
        ("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
        ("quantidade", "Quantidade", "num"), ("custo_un", "Preço custo", "brl"), ("venda_un", "Preço venda", "brl"),
        ("custo", "Total custo", "brl"), ("venda", "Total venda", "brl")], linhas, ("custo", "venda"), sub)
    rel["totais"] = {"itens": len(linhas)} | rel["totais"]
    return rel
