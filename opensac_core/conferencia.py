"""Conferência de mercadoria: confere, lendo o código de barras, os itens de uma venda ou de uma compra.

Como no original: fica gravada (aberta ou concluída), pode ser estornada e a contagem reiniciada. Não mexe no estoque."""
from __future__ import annotations

from datetime import datetime

from opensac_core import configuracao
from opensac_core.servicos import ErroNegocio


def _achar(con, conferencia_id: int, aberta: bool = False) -> dict:
    c = con.execute("SELECT * FROM conferencias WHERE id = ?", (int(conferencia_id),)).fetchone()
    if c is None or c["situacao"] == "excluida":
        raise ErroNegocio("conferência não encontrada")
    if aberta and c["situacao"] != "aberta":
        raise ErroNegocio("conferência já concluída: estorne para mexer nela")
    return dict(c)


def listar(con, limite: int | None = None) -> list[dict]:
    if limite is None:
        from opensac_core.relatorios_gerais import limite_linhas
        limite = limite_linhas(con)
    return [dict(l) for l in con.execute(
        "SELECT c.id, c.data, c.situacao, c.venda_id, c.compra_id, c.concluida_em, c.usuario, COALESCE(c.observacoes, '') observacoes, "
        "COUNT(i.produto_id) itens, COALESCE(SUM(ABS(i.origem - i.conferida) > 0.0005), 0) diferencas FROM conferencias c "
        "LEFT JOIN itens_conferencia i ON i.conferencia_id = c.id WHERE c.situacao <> 'excluida' GROUP BY c.id ORDER BY c.id DESC LIMIT ?", (limite,))]


def ver(con, conferencia_id: int) -> dict:
    c = _achar(con, conferencia_id)
    if c["venda_id"]:
        doc = con.execute("SELECT v.data, COALESCE(vd.nome, '') vendedor, COALESCE(cl.nome, '') parte FROM vendas v LEFT JOIN vendedores vd ON vd.id = v.vendedor_id "
                          "LEFT JOIN clientes cl ON cl.id = v.cliente_id WHERE v.id = ?", (c["venda_id"],)).fetchone()
    else:
        doc = con.execute("SELECT c.data, '' vendedor, COALESCE(f.nome, '') parte FROM compras c LEFT JOIN fornecedores f ON f.id = c.fornecedor_id "
                          "WHERE c.id = ?", (c["compra_id"],)).fetchone()
    c["documento"] = dict(doc) if doc else {"data": "", "vendedor": "", "parte": ""}
    c["itens"] = [dict(i) for i in con.execute(
        "SELECT i.produto_id, p.codigo, COALESCE(p.codigo_barras, '') codigo_barras, p.descricao, COALESCE(p.unidade, '') unidade, i.origem, i.conferida "
        "FROM itens_conferencia i JOIN produtos p ON p.id = i.produto_id WHERE i.conferencia_id = ? ORDER BY i.ordem", (c["id"],))]
    return c


def criar(con, tipo: str, numero: int, usuario: str | None = None) -> int:
    if tipo not in ("venda", "compra"):
        raise ErroNegocio("escolha venda ou compra")
    if tipo == "venda":
        existe = con.execute("SELECT 1 FROM vendas WHERE id = ?", (int(numero),)).fetchone()
        itens = con.execute("SELECT produto_id, SUM(quantidade) FROM itens_venda WHERE venda_id = ? GROUP BY produto_id ORDER BY MIN(id)", (int(numero),)).fetchall()
    else:
        existe = con.execute("SELECT 1 FROM compras WHERE id = ?", (int(numero),)).fetchone()
        itens = con.execute("SELECT produto_id, SUM(quantidade) FROM itens_compra WHERE compra_id = ? GROUP BY produto_id ORDER BY MIN(id)", (int(numero),)).fetchall()
    if not existe:
        raise ErroNegocio(f"{tipo} {numero} não encontrada")
    if not itens:
        raise ErroNegocio(f"a {tipo} {numero} não tem itens")
    with con:
        cid = con.execute(f"INSERT INTO conferencias (data, {tipo}_id, usuario) VALUES (date('now', 'localtime'), ?, ?)", (int(numero), usuario)).lastrowid
        con.executemany("INSERT INTO itens_conferencia (conferencia_id, produto_id, origem, ordem) VALUES (?,?,?,?)",
                        [(cid, p, round(q, 4), n) for n, (p, q) in enumerate(itens)])
    return int(cid)


def contar(con, conferencia_id: int, codigo: str, quantidade=None) -> dict:
    """Cada leitura conta 1 (no original é sempre assim). Produto vendido por peso (0,350): a leitura completa a fração que falta.
    Com a opção “conferencia_quantidade” ligada, `quantidade` soma o que foi digitado (12, 0,350; negativo corrige). Devolve o item contado."""
    c = _achar(con, conferencia_id, aberta=True)
    codigo = str(codigo or "").strip()
    item = con.execute("SELECT i.produto_id, i.origem, i.conferida, p.codigo, p.descricao, COALESCE(p.unidade, '') unidade FROM itens_conferencia i "
                       "JOIN produtos p ON p.id = i.produto_id WHERE i.conferencia_id = ? AND ? IN (p.codigo_barras, p.codigo) "
                       "ORDER BY p.codigo_barras = ? DESC LIMIT 1", (c["id"], codigo, codigo)).fetchone() if codigo else None
    if item is None:
        raise ErroNegocio(f"Produto não encontrado: {codigo}")
    falta = round(item["origem"] - item["conferida"], 4)
    if quantidade in (None, ""):
        soma = falta if 0 < falta < 1 else 1
    else:
        if configuracao.obter(con, "conferencia_quantidade") != "1":
            raise ErroNegocio("para digitar a quantidade, ligue “Conferência de mercadoria: permitir digitar a quantidade” em Configurações gerais > Produtos")
        soma = float(quantidade)
        if not soma or not abs(soma) < 1e9:
            raise ErroNegocio("quantidade inválida")
    nova = round(item["conferida"] + soma, 4)
    if nova < 0:
        raise ErroNegocio("a quantidade conferida não pode ficar abaixo de zero")
    con.execute("UPDATE itens_conferencia SET conferida = ? WHERE conferencia_id = ? AND produto_id = ?", (nova, c["id"], item["produto_id"]))
    con.commit()
    return {**dict(item), "conferida": nova}


def reiniciar(con, conferencia_id: int) -> None:
    c = _achar(con, conferencia_id, aberta=True)
    con.execute("UPDATE itens_conferencia SET conferida = 0 WHERE conferencia_id = ?", (c["id"],))
    con.commit()


def concluir(con, conferencia_id: int, usuario: str | None = None) -> None:
    """Conclui mesmo com diferença: é só um registro do que foi conferido (igual ao original)."""
    c = _achar(con, conferencia_id, aberta=True)
    con.execute("UPDATE conferencias SET situacao = 'concluida', concluida_em = ?, usuario = ? WHERE id = ?",
                (datetime.now().isoformat(sep=" ", timespec="seconds"), usuario, c["id"]))
    con.commit()


def estornar(con, conferencia_id: int) -> None:
    c = _achar(con, conferencia_id)
    if c["situacao"] != "concluida":
        raise ErroNegocio("esta conferência não está concluída")
    con.execute("UPDATE conferencias SET situacao = 'aberta', concluida_em = NULL WHERE id = ?", (c["id"],))
    con.commit()


def observar(con, conferencia_id: int, texto: str) -> None:
    c = _achar(con, conferencia_id)
    con.execute("UPDATE conferencias SET observacoes = ? WHERE id = ?", (configuracao.conferir_texto(con, "conferencia_obs", texto) or None, c["id"]))
    con.commit()


def excluir(con, conferencia_id: int) -> None:
    """A que veio do Tecnobyte fica marcada (e some daqui) para a exportação apagar lá também."""
    c = _achar(con, conferencia_id, aberta=True)
    with con:
        con.execute("DELETE FROM itens_conferencia WHERE conferencia_id = ?", (c["id"],))
        con.execute("UPDATE conferencias SET situacao = 'excluida' WHERE id = ?" if c["sac_id"] else "DELETE FROM conferencias WHERE id = ?", (c["id"],))
