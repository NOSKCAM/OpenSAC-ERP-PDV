"""O que só o OpenSAC guarda (quem fez, em que caixa, embalagem, senhas, listas...) e não pode se perder na mão dupla.

O Tecnobyte não tem onde guardar essas informações. Como a leitura ao vivo refaz os registros que mudaram lá, elas são
guardadas antes (`guardar`) e devolvidas depois (`repor`) nos registros que continuam os mesmos.
"""
from __future__ import annotations

import sqlite3

# campos que a leitura do Tecnobyte nunca preenche
CAMPOS = {
    "vendas": ("chave", "caixa_id", "convertido_em", "hora"),
    "titulos": ("caixa_id",),
    "compras": ("chave",),
    "devolucoes": ("chave", "caixa_id", "movimento_id", "parcelas_antes"),
    "baixas_estoque": ("chave",),
    "movimentos_bancarios": ("transferencia", "ofx_chave", "criado_em", "venda_id", "titulo_id", "compra_id", "transporte_id"),
    "cheques": ("cliente_id", "titulo_id"),
}
# campos que de lá vêm menos completos: volta o daqui se o que veio de lá não o desmente
COMPLETOS = {
    "vendas": (("forma_pagamento", "n.orcamento = 1 AND g.orcamento = 1"),
               ("observacoes", "g.chave IS NOT NULL AND n.observacoes LIKE '%Pagamento: %' AND instr(COALESCE(g.observacoes, ''), 'Pagamento: ') = 0")),
    "titulos": (("forma_recebimento", "g.quitado = 1 AND n.quitado = 1 AND COALESCE(n.forma_recebimento, '') = ''"),),
    "baixas_estoque": (("motivo", "n.motivo IS NULL"), ("observacoes", "g.observacoes IS NULL AND n.observacoes = g.motivo")),
    "devolucoes_abertas": (("usuario", "n.usuario = 'SAC'"),),
    "conferencias": (("usuario", "n.usuario IS NULL"),),
    "devolucoes": (("usuario", "n.usuario = 'SAC'"), ("abatido", "n.valor = g.valor"), ("a_devolver", "n.valor = g.valor")),
    # estornada aqui fica "não concluída" lá: continua estornada até alguém concluir de novo
    "compras": (("estornada", "g.estornada = 1 AND n.concluida = 0"), ("concluida", "g.estornada = 1 AND n.concluida = 0"),
                ("data_emissao", "g.data_emissao IS NULL AND n.data_emissao = n.data")),
    "movimentos_cancelados": tuple((c, "n.usuario LIKE 'importado%'") for c in ("usuario", "criado_em", "ofx_chave", "par", "cancelado_por", "cancelado_em")),
    "movimentos_bancarios": (("usuario", "n.usuario LIKE 'importado%'"),),
    "inventarios": (("resumo", "n.resumo LIKE 'importado%'"), ("concluido_em", "substr(n.concluido_em, 1, 19) = substr(g.concluido_em, 1, 19)")),
    "cheques": (("situacao", "n.situacao = 'carteira' AND g.situacao <> 'compensado'"),),
    "ajustes_estoque": (("usuario", "n.usuario = 'SAC'"), ("quando", "substr(n.quando, 1, 10) = substr(g.quando, 1, 10)"),
                        ("antes", "ABS((n.depois - n.antes) - (g.depois - g.antes)) < 0.0005"),
                        ("depois", "ABS((n.depois - n.antes) - (g.depois - g.antes)) < 0.0005")),
}
# partes de um registro: (principal, coluna que liga, [colunas que dizem se continua igual])
FILHAS = {
    "itens_venda": ("vendas", "venda_id", ("produto_id", "ROUND(quantidade, 3)", "ROUND(preco_unitario, 2)", "ROUND(desconto, 2)")),
    "itens_compra": ("compras", "compra_id", ("produto_id", "ROUND(quantidade, 3)", "ROUND(COALESCE(preco, 0), 2)")),
    "pagamentos_compra": ("compras", "compra_id", ("forma", "ROUND(valor, 2)")),
    "pagamentos_transporte": ("compra_transportes", "transporte_id", ("forma", "ROUND(valor, 2)")),
}
TABELAS = {*CAMPOS, *COMPLETOS, *FILHAS}
_JEITO = "CASE {0}forma WHEN 'cheque_pre' THEN 'cheque' WHEN 'debito' THEN 'cartao' WHEN 'credito' THEN 'cartao' ELSE {0}forma END"


def _colunas(con, tabela: str) -> list[str]:
    return [r[1] for r in con.execute(f"PRAGMA main.table_info({tabela})")]


def guardar(con: sqlite3.Connection, tabela: str, onde: str = "1 = 1", valores=()) -> None:
    con.execute(f"CREATE TEMP TABLE IF NOT EXISTS g_{tabela} AS SELECT * FROM main.{tabela} WHERE 0")
    con.execute(f"INSERT INTO temp.g_{tabela} SELECT * FROM main.{tabela} WHERE {onde}", valores)


def guardar_vendas(con, a: int, b: int) -> None:
    guardar(con, "vendas", "id BETWEEN ? AND ?", (a, b))
    for t in ("itens_venda", "pagamentos_venda", "dados_cartao", "recebiveis_cartao"):
        guardar(con, t, "venda_id BETWEEN ? AND ?", (a, b))


def _tem(con, tabela: str) -> bool:
    return con.execute("SELECT 1 FROM temp.sqlite_master WHERE name = ?", (f"g_{tabela}",)).fetchone() is not None


def repor(con: sqlite3.Connection) -> None:
    for (t,) in con.execute("SELECT name FROM temp.sqlite_master WHERE type = 'table' AND name LIKE 'g!_%' ESCAPE '!'").fetchall():
        colunas = _colunas(con, t[2:])
        chave = "id" if t[2:] in (*CAMPOS, *COMPLETOS, *_PARTES) else next(c for c in colunas if c.endswith("_id"))
        con.execute(f"CREATE INDEX temp.i{t} ON {t} ({chave})")
    for tabela in dict.fromkeys((*CAMPOS, *COMPLETOS)):
        if not _tem(con, tabela):
            continue
        colunas, par = _colunas(con, tabela), "sac_id" if tabela == "movimentos_cancelados" else "id"
        trocas = [f"{c} = COALESCE(g.{c}, n.{c})" for c in CAMPOS.get(tabela, ()) if c in colunas]
        trocas += [f"{c} = CASE WHEN {se} THEN g.{c} ELSE n.{c} END" for c, se in COMPLETOS.get(tabela, ()) if c in colunas]
        con.execute(f"UPDATE main.{tabela} AS n SET {', '.join(trocas)} FROM temp.g_{tabela} g WHERE g.{par} = n.{par}")
    _repor_sem_par(con)
    if _tem(con, "vendas"):
        _repor_vendas(con)
    for tabela, (principal, liga, iguais) in FILHAS.items():
        if tabela != "itens_venda" and _tem(con, tabela):
            _repor_filhas(con, tabela, liga, iguais, [r[0] for r in con.execute(f"SELECT DISTINCT {liga} FROM temp.g_{tabela}")])
    for (t,) in con.execute("SELECT name FROM temp.sqlite_master WHERE type = 'table' AND name LIKE 'g!_%' ESCAPE '!'").fetchall():
        con.execute(f"DROP TABLE temp.{t}")


# principal -> partes, dos que podem existir só aqui (estornado, cancelado ou excluído lá) e são refeitos por inteiro
_PARTES = {"compras": (("itens_compra", "compra_id"), ("pagamentos_compra", "compra_id")), "devolucoes": (("itens_devolucao", "devolucao_id"),),
           "devolucoes_abertas": (), "inventarios": (("itens_inventario", "inventario_id"),), "conferencias": (("itens_conferencia", "conferencia_id"),),
           "baixas_estoque": (("itens_baixa", "baixa_id"),), "cheques": (), "contas_bancarias": (),
           "movimentos_bancarios": (), "compra_transportes": (("pagamentos_transporte", "transporte_id"),)}
TABELAS |= {*_PARTES, *(t for partes in _PARTES.values() for t, _c in partes)}


def _repor_sem_par(con) -> None:
    for tabela, partes in _PARTES.items():
        if not _tem(con, tabela):
            continue
        sem_par = f"SELECT g.id FROM temp.g_{tabela} g WHERE g.sac_id IS NULL AND NOT EXISTS (SELECT 1 FROM main.{tabela} n WHERE n.id = g.id)"
        ids = [r[0] for r in con.execute(sem_par).fetchall()]
        for i in ids:
            con.execute(f"INSERT INTO main.{tabela} SELECT * FROM temp.g_{tabela} WHERE id = ?", (i,))
            for parte, coluna in partes:
                colunas = ", ".join(c for c in _colunas(con, parte) if c != "id")
                con.execute(f"INSERT INTO main.{parte} ({colunas}) SELECT {colunas} FROM temp.g_{parte} WHERE {coluna} = ?", (i,))
    if _tem(con, "pagamentos_compra"):  # como a compra estornada tinha sido paga: lá essa informação some
        colunas = ", ".join(c for c in _colunas(con, "pagamentos_compra") if c != "id")
        con.execute(f"INSERT INTO main.pagamentos_compra ({colunas}) SELECT {colunas} FROM temp.g_pagamentos_compra WHERE compra_id IN "
                    "(SELECT id FROM main.compras WHERE estornada = 1) AND compra_id NOT IN (SELECT compra_id FROM main.pagamentos_compra)")
    if _tem(con, "itens_inventario"):  # o que não foi contado só existe aqui
        con.execute("INSERT OR IGNORE INTO main.itens_inventario SELECT g.* FROM temp.g_itens_inventario g JOIN main.inventarios i ON i.id = g.inventario_id "
                    "WHERE g.contado IS NULL")
        con.execute("UPDATE main.itens_inventario AS n SET esperado = g.esperado FROM temp.g_itens_inventario g, main.inventarios i WHERE i.id = n.inventario_id "
                    "AND i.situacao = 'aberto' AND g.inventario_id = n.inventario_id AND g.produto_id = n.produto_id")


def _assinatura(con, tabela: str, liga: str, iguais, i: int) -> list[tuple]:
    return sorted(tuple(r) for r in con.execute(f"SELECT {', '.join(iguais)} FROM {tabela} WHERE {liga} = ?", (i,)))


def _repor_filhas(con, tabela: str, liga: str, iguais, ids) -> None:
    colunas = ", ".join(c for c in _colunas(con, tabela) if c != "id")
    for i in ids:
        if _assinatura(con, f"main.{tabela}", liga, iguais, i) == _assinatura(con, f"temp.g_{tabela}", liga, iguais, i):
            con.execute(f"DELETE FROM main.{tabela} WHERE {liga} = ?", (i,))
            con.execute(f"INSERT INTO main.{tabela} ({colunas}) SELECT {colunas} FROM temp.g_{tabela} WHERE {liga} = ? ORDER BY id", (i,))


def _repor_vendas(con) -> None:
    """Só as que nasceram aqui (têm a chave do pedido): taxa cobrada, formas de pagamento, cartão e itens com embalagem."""
    daqui = [tuple(r) for r in con.execute("SELECT n.id, n.orcamento, g.taxa, g.forma_pagamento, g.recebido, g.troco, g.bandeira_id FROM temp.g_vendas g JOIN main.vendas n "
                                           "ON n.id = g.id WHERE (g.chave IS NOT NULL OR g.orcamento = 1) AND ABS(n.total - g.total) < 0.005 AND n.orcamento = g.orcamento")]
    _repor_filhas(con, "itens_venda", *FILHAS["itens_venda"][1:], [v[0] for v in daqui])
    for vid, orcamento, taxa, forma, recebido, troco, bandeira in daqui:
        if orcamento:
            continue
        if taxa:
            con.execute("UPDATE vendas SET taxa = ?, despesas = MAX(0, ROUND(despesas - ?, 2)) WHERE id = ? AND taxa = 0", (taxa, taxa, vid))
        if _formas(con, "main.", vid) != _formas(con, "temp.g_", vid):
            continue  # trocaram o pagamento lá: vale o de lá
        con.execute("UPDATE vendas SET forma_pagamento = ?, recebido = ?, troco = ?, bandeira_id = COALESCE(?, bandeira_id) WHERE id = ?",
                    (forma, recebido, troco, bandeira, vid))
        velhos = {r[0]: r for r in con.execute("SELECT * FROM temp.g_pagamentos_venda WHERE venda_id = ? ORDER BY id", (vid,))}
        con.execute("DELETE FROM main.pagamentos_venda WHERE venda_id = ?", (vid,))
        for r in velhos.values():
            con.execute(f"INSERT INTO main.pagamentos_venda VALUES ({', '.join('?' * len(r))})", tuple(r))
        _repor_cartoes(con, vid)
        _repor_recebiveis(con, vid)


def _repor_cartoes(con, vid: int) -> None:
    """Dados do cartão: os daqui, com o comprovante, a autorização ou a operadora que tiverem sido trocados lá."""
    velhos, novos = ([dict(zip(_colunas(con, "dados_cartao"), tuple(r), strict=True)) for r in con.execute(f"SELECT * FROM {de}dados_cartao WHERE venda_id = ? ORDER BY id", (vid,))]
                     for de in ("temp.g_", "main."))
    if not velhos:
        return
    con.execute("DELETE FROM main.dados_cartao WHERE venda_id = ?", (vid,))
    for i, v in enumerate(velhos):
        if len(novos) == len(velhos):
            v |= {c: novos[i][c] for c in ("administradora_id", "comprovante", "autorizacao") if novos[i][c]}
        con.execute(f"INSERT INTO main.dados_cartao ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})", list(v.values()))


def _formas(con, de: str, vid: int) -> list[tuple]:
    partes = con.execute(f"SELECT {_JEITO.format('')}, ROUND(SUM(valor + taxa), 2) FROM {de}pagamentos_venda WHERE venda_id = ? GROUP BY 1 ORDER BY 1", (vid,)).fetchall()
    if partes:
        return [(f if f != "cheque" else "crediario", v) for f, v in map(tuple, partes)]
    f, total = con.execute(f"SELECT {_JEITO.format('forma_pagamento, ').replace('forma_pagamento, forma', 'forma_pagamento')}, ROUND(total, 2) "
                           f"FROM {de}vendas WHERE id = ?", (vid,)).fetchone()
    return [(f if f != "cheque" else "crediario", total)]


def _repor_recebiveis(con, vid: int) -> None:
    """O que a operadora vai pagar: fica o daqui, com a data de recebimento que tiver vindo de lá."""
    velhos = con.execute("SELECT * FROM temp.g_recebiveis_cartao WHERE venda_id = ? ORDER BY id", (vid,)).fetchall()
    if not velhos:
        return
    recebidas = dict(con.execute("SELECT parcela, MAX(recebido_em) FROM main.recebiveis_cartao WHERE venda_id = ? AND recebido_em IS NOT NULL GROUP BY 1", (vid,)).fetchall())
    con.execute("DELETE FROM main.recebiveis_cartao WHERE venda_id = ?", (vid,))
    nomes = _colunas(con, "recebiveis_cartao")
    for r in velhos:
        linha = dict(zip(nomes, tuple(r), strict=True))
        linha["recebido_em"] = linha["recebido_em"] or recebidas.get(linha["parcela"])
        con.execute(f"INSERT INTO main.recebiveis_cartao VALUES ({', '.join('?' * len(nomes))})", list(linha.values()))
