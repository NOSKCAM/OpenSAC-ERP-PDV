"""Importação do SAC, parte 2: promoções, compras com as contas a pagar, devoluções, inventários e orçamentos."""
from __future__ import annotations

import json

from opensac_core import promocoes
from opensac_core.transporte_compra import beneficiario
from opensac_vault import sac_comum as sc
from opensac_vault.pacote_sac import e_lista
from opensac_vault.sac_comum import SEM_DATA_FINAL, SEM_DATA_INICIAL, tem

FORMAS_COMPRA = {1: "dinheiro", 2: "cheque", 3: "cheque_pre", 4: "crediario", 5: "credito", 7: "deposito", 8: "transferencia", 9: "pix"}


def _d(v) -> str | None:
    return v.isoformat()[:10] if v else None


def _n(v) -> float:
    return float(v or 0)


def _t(v) -> str | None:
    return (str(v).strip() or None) if v is not None else None


def _vazia(con, tabela: str) -> bool:
    return con.execute(f"SELECT 1 FROM {tabela} LIMIT 1").fetchone() is None


def _linhas(cur, sql: str) -> list:
    cur.execute(sql)
    return cur.fetchall()


def importar_promocoes(cur, con, produtos) -> int:
    """Todas as do produto, uma por tabela de preço e período. A da tabela principal (PADRÃO) é a do preço normal."""
    padrao, tabelas = promocoes.principal(con), {r[0] for r in con.execute("SELECT id FROM tabelas_preco")}
    linhas = [(produtos[prod], None if tab == padrao or tab not in tabelas else tab, _n(coef), None if ini == SEM_DATA_INICIAL else _d(ini), None if fim >= SEM_DATA_FINAL else _d(fim))
              for prod, tab, coef, ini, fim in _linhas(cur, "SELECT PRODUTO_ID, TABELAPRECO_ID, COEFICIENTE, DATAINICIAL, DATAFINAL FROM PROMOCAO ORDER BY ID")
              if prod in produtos]
    con.executemany("INSERT INTO promocoes (produto_id, tabela_id, coeficiente, inicio, fim) VALUES (?,?,?,?,?)", linhas)
    promocoes.espelhar(con)
    return len(linhas)


def _compras(cur, con, produtos) -> dict[int, int]:
    fornecedores = dict(con.execute("SELECT p.sac_id, f.id FROM fornecedores f JOIN pessoas p ON p.id = f.pessoa_id "
                                    "WHERE p.sac_id IS NOT NULL").fetchall())
    mapa = {}
    for (cid, forn, nota, emissao, entrada, obs, itens, desc, frete, seguro, despesas, ipi, total, concluida) in _linhas(
            cur, "SELECT ID, FORNECEDOR_ID, NUMNOTA, DATAEMISSAO, DATAENTRADA, OBS, TOTALITENS, TOTALDESCTO, TOTALFRETE, TOTALSEGURO, "
                 "TOTALDESPESAS, TOTALIPI, TOTALCOMPRA, CONCLUIDA FROM COMPRA ORDER BY ID"):
        mapa[cid] = con.execute(
            "INSERT INTO compras (id, fornecedor_id, data, total, documento, observacoes, data_emissao, total_produtos, desconto, frete, "
            "outros, ipi, concluida, sac_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, fornecedores.get(forn), _d(entrada), _n(total), _t(nota), _t(obs), _d(emissao), _n(itens), _n(desc), _n(frete),
             round(_n(seguro) + _n(despesas), 2), _n(ipi), int(concluida == 1), cid)).lastrowid
    for (cid, prod, qtd, preco, desc, ipi, conv) in _linhas(
            cur, "SELECT COMPRA_ID, PRODUTO_ID, QTD, PRECOCOMPRA, VALORDESCTO, VALORIPI, CONVERSAO FROM COMPRAITEM ORDER BY ID"):
        if prod not in produtos or cid not in mapa:
            continue
        fator = _n(conv) or 1.0
        unidades = _n(qtd) * fator
        liquido = round(_n(qtd) * _n(preco) - _n(desc), 2)
        con.execute("INSERT INTO itens_compra (compra_id, produto_id, quantidade, custo_unitario, fator, preco, desconto, ipi) "
                    "VALUES (?,?,?,?,?,?,?,?)", (mapa[cid], produtos[prod], unidades, round(liquido / unidades, 6) if unidades else 0,
                                                 fator, _n(preco), _n(desc), _n(ipi)))
    for cid, forma, valor in _linhas(cur, "SELECT COMPRA_ID, FORMA, VALOR FROM COMPRAPAGTO ORDER BY ID"):
        if cid in mapa:
            con.execute("INSERT INTO pagamentos_compra (compra_id, forma, valor, origem) VALUES (?,?,?,'importado do SAC')",
                        (mapa[cid], FORMAS_COMPRA.get(forma, "dinheiro"), _n(valor)))
    return mapa


def importar_vinculos(cur, con, produtos: dict[int, int], vendedores: dict[int, int]) -> int:
    """Produtos vinculados ao vendedor."""
    if not tem(cur, "PRODUTOVENDEDOR"):
        return 0
    pares = [(produtos[p], vendedores[v]) for p, v in _linhas(cur, "SELECT PRODUTO_ID, VENDEDOR_ID FROM PRODUTOVENDEDOR")
             if p in produtos and v in vendedores]
    con.executemany("INSERT OR IGNORE INTO produto_vendedores (produto_id, vendedor_id) VALUES (?, ?)", pares)
    return len(pares)


def _transportes(cur, con, compras: dict[int, int]) -> None:
    """Transporte das compras (modalidade do frete, transportadora e pagamento à parte)."""
    if not tem(cur, "COMPRATRANSP"):
        return
    transportadoras = dict(con.execute("SELECT p.sac_id, t.id FROM transportadores t JOIN pessoas p ON p.id = t.pessoa_id WHERE p.sac_id IS NOT NULL").fetchall())
    mapa = {}
    for tid, compra, transp, modalidade, concluido in _linhas(cur, "SELECT ID, COMPRA_ID, TRANSP_ID, MODFRETE, CONCLUIDO FROM COMPRATRANSP ORDER BY ID"):
        if compra in compras:
            mapa[tid] = con.execute("INSERT INTO compra_transportes (id, compra_id, modalidade, transportador_id, concluido, sac_id) VALUES (?,?,?,?,?,?)",
                                    (sc.numero(con, tid), compras[compra], modalidade, transportadoras.get(transp), int(concluido == 1), tid)).lastrowid
    for tid, forma, valor in _linhas(cur, "SELECT COMPRATRANSP_ID, FORMA, VALOR FROM COMPRATRANSPPAGTO ORDER BY ID"):
        if tid in mapa:
            con.execute("INSERT INTO pagamentos_transporte (transporte_id, forma, valor, origem) VALUES (?,?,?,'importado do SAC')",
                        (mapa[tid], FORMAS_COMPRA.get(forma, "dinheiro"), _n(valor)))


def _contas_a_pagar(cur, con, compras: dict[int, int], faixa: tuple[int, int] | None = None, espelho: bool = False) -> int:
    fichas = dict(con.execute("SELECT sac_id, id FROM pessoas WHERE sac_id IS NOT NULL").fetchall())
    transportes = dict(con.execute("SELECT sac_id, id FROM compra_transportes WHERE sac_id IS NOT NULL").fetchall())
    transporte_de = dict(_linhas(cur, "SELECT ID, TRANSPORTE_ID FROM CRP WHERE TRANSPORTE_ID IS NOT NULL"
                                        + (f" AND ID BETWEEN {int(faixa[0])} AND {int(faixa[1])}" if faixa else ""))) if tem(cur, "CRP", "TRANSPORTE_ID") else {}
    donos = dict(con.execute("SELECT p.sac_id, f.id FROM fornecedores f JOIN pessoas p ON p.id = f.pessoa_id WHERE p.sac_id IS NOT NULL").fetchall())
    n = 0
    for (cid, compra, pessoa, parcela, emissao, venc, valor, juro, baixa, obs, doc, desc, cap, jp, origem) in _linhas(
            cur, "SELECT ID, COMPRA_ID, PESSOA_ID, NUMPARCELA, DATAEMISSAO, DATAVENCTO, VALOR, PERCJURO, DATABAIXA, OBS, NUMDOCTO, "
                 "VALORDESCTO, CAPITALPAGO, JUROPAGO, ORIGEM_ID FROM CRP WHERE SENTIDO + 0 = 2"  # + 0: o índice desse campo só atrapalha
                 + (f" AND ID BETWEEN {int(faixa[0])} AND {int(faixa[1])}" if faixa else "") + " ORDER BY ID"):
        if pessoa not in donos:
            if pessoa not in fichas:
                continue
            donos[pessoa] = beneficiario(con, fichas[pessoa])  # transportadora ou outra pessoa que não é fornecedor
        pai = con.execute("SELECT id FROM titulos WHERE sac_id = ?", (origem,)).fetchone() if origem else None
        con.execute(
            "INSERT INTO titulos (id, tipo, origem_id, parte, parcela, valor, vencimento, pago, quitado, documento, emissao, juro_mensal, observacao, "
            "data_recebimento, desconto, juro_recebido, total_recebido, sac_id, titulo_origem_id, transporte_id) VALUES (?,'pagar',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid if espelho else None, compras.get(compra), str(donos[pessoa]), parcela or 1, _n(valor), _d(venc), _n(cap), int(baixa is not None), _t(doc), _d(emissao),
             _n(juro), _t(obs), _d(baixa), _n(desc), _n(jp), round(_n(cap) + _n(jp), 2), cid, pai[0] if pai else None, transportes.get(transporte_de.get(cid))))
        n += 1
    return n


def _devolucoes(cur, con, produtos) -> int:
    n, estornadas_aqui = 0, []
    for did, venda, data, obs, total in _linhas(cur, "SELECT ID, VENDA_ID, DATAEMISSAO, OBS, TOTAL FROM DEVVENDA WHERE SITUACAO IN (4, 5, 6) ORDER BY ID"):
        aqui = con.execute("SELECT id FROM vendas WHERE sac_id = ?", (venda,)).fetchone()
        if aqui is None:
            continue
        estorno, obs = sc.tirar_estorno(_t(obs))
        novo = con.execute("INSERT INTO devolucoes (id, venda_id, data, motivo, valor, abatido, a_devolver, usuario, sac_id) "
                           "VALUES (?,?,?,?,?,0,?,'SAC',?)", (sc.numero(con, did), aqui[0], _d(data), obs, _n(total), _n(total), did)).lastrowid
        if estorno:
            estornadas_aqui.append((novo,))
        for prod, qtd, preco in _linhas(cur, "SELECT V.PRODUTO_ID, D.QTD, V.TOTALVENDA / V.QTD FROM DEVVENDAITEM D "
                                             f"JOIN VENDAITEM V ON V.ID = D.VENDAITEM_ID WHERE D.DEVVENDA_ID = {int(did)}"):
            if prod in produtos:
                con.execute("INSERT INTO itens_devolucao (devolucao_id, produto_id, quantidade, preco_unitario) VALUES (?,?,?,?)",
                            (novo, produtos[prod], _n(qtd), _n(preco)))
        n += 1
    for (did,) in _linhas(cur, "SELECT ID FROM DEVVENDA WHERE SITUACAO = 6"):  # cancelada: só histórico, dá para desfazer
        con.execute("UPDATE devolucoes SET estornada = 1, cancelada = 1 WHERE sac_id = ?", (did,))
    con.executemany("UPDATE devolucoes SET cancelada = 0 WHERE id = ? AND estornada = 1", estornadas_aqui)  # estornada de vez: não se desfaz
    for did, venda, data, obs in _linhas(cur, "SELECT ID, VENDA_ID, DATAEMISSAO, OBS FROM DEVVENDA WHERE SITUACAO = 1 ORDER BY ID"):
        aqui = con.execute("SELECT id FROM vendas WHERE sac_id = ?", (venda,)).fetchone()
        itens: dict[int, float] = {}
        for prod, qtd in _linhas(cur, "SELECT V.PRODUTO_ID, D.QTD FROM DEVVENDAITEM D JOIN VENDAITEM V ON V.ID = D.VENDAITEM_ID "
                                      f"WHERE D.DEVVENDA_ID = {int(did)}"):
            if prod in produtos:
                itens[produtos[prod]] = itens.get(produtos[prod], 0) + _n(qtd)
        if aqui and itens:
            con.execute("INSERT OR IGNORE INTO devolucoes_abertas (id, venda_id, data, motivo, itens, usuario, sac_id) VALUES (?,?,?,?,?,'SAC',?)",
                        (sc.numero(con, did), aqui[0], _d(data), _t(obs), json.dumps([[p, q] for p, q in itens.items()]), did))
    return n


def _inventario_aberto(cur, con, produtos, iid: int, data, obs) -> int:
    """Ligado ao Tecnobyte: a contagem em andamento lá aparece aqui, com o que já foi contado."""
    con.execute("INSERT INTO inventarios (id, data, descricao, situacao, sac_id) VALUES (?,?,?,'aberto',?)", (iid, _d(data), _t(obs) or f"Inventário {iid}", iid))
    for prod, qtd in _linhas(cur, f"SELECT PRODUTO_ID, QTD FROM INVENTARIOITEM WHERE INVENTARIO_ID = {int(iid)}"):
        if prod in produtos:
            con.execute("INSERT OR IGNORE INTO itens_inventario (inventario_id, produto_id, esperado, contado) SELECT ?, id, estoque, ? FROM produtos WHERE id = ?",
                        (iid, _n(qtd), produtos[prod]))
    return 1


def _inventarios(cur, con, produtos, log) -> int:
    n = abertos = 0
    for iid, data, obs, situacao, quando in _linhas(cur, "SELECT ID, DATAEMISSAO, OBS, SITUACAO, DATAHORACONCLUSAO FROM INVENTARIO ORDER BY ID"):
        if situacao != 2:
            if sc.numero(con, iid):
                n += _inventario_aberto(cur, con, produtos, iid, data, obs)
            else:
                abertos += 1
            continue
        novo = con.execute("INSERT INTO inventarios (id, data, descricao, situacao, resumo, concluido_em, sac_id) VALUES (?,?,?,'concluido','importado do SAC',?,?)",
                           (sc.numero(con, iid), _d(data), _t(obs) or f"Inventário {iid}", quando.isoformat(timespec="microseconds") if quando else None, iid)).lastrowid
        for prod, qtd, dif in _linhas(cur, f"SELECT PRODUTO_ID, QTD, DIFERENCA FROM INVENTARIOITEM WHERE INVENTARIO_ID = {int(iid)}"):
            if prod in produtos:
                con.execute("INSERT OR IGNORE INTO itens_inventario (inventario_id, produto_id, esperado, contado, ajuste) VALUES (?,?,?,?,?)",
                            (novo, produtos[prod], round(_n(qtd) - _n(dif), 4), _n(qtd), _n(dif)))
        n += 1
    if abertos:
        log.append(f"{abertos} inventário(s) não concluído(s) no original ficaram de fora: termine lá ou conte de novo aqui")
    return n


def _conferencias(cur, con, produtos) -> int:
    """Conferência de mercadoria: não mexe em estoque; vem aberta ou concluída, como está lá."""
    if not tem(cur, "CONFMERCADORIA"):
        return 0
    aqui = {t: dict(con.execute(f"SELECT sac_id, id FROM {t} WHERE sac_id IS NOT NULL").fetchall()) for t in ("vendas", "compras")}
    n = 0
    for cid, data, venda, compra, situacao, quando, obs, login in _linhas(
            cur, "SELECT C.ID, C.DATAEMISSAO, C.VENDA_ID, C.COMPRA_ID, C.SITUACAO, C.DATAHORACONCLUSAO, C.OBS, U.NOME FROM CONFMERCADORIA C "
                 "LEFT JOIN USUARIO U ON U.ID = C.USUARIO_ID ORDER BY C.ID"):
        v, c = aqui["vendas"].get(venda), aqui["compras"].get(compra)
        if v is None and c is None:
            continue
        novo = con.execute("INSERT INTO conferencias (id, data, venda_id, compra_id, situacao, concluida_em, usuario, observacoes, sac_id) VALUES (?,?,?,?,?,?,?,?,?)",
                           (sc.numero(con, cid), _d(data), v, c, "concluida" if situacao == 2 else "aberta", quando.isoformat(sep=" ", timespec="seconds") if quando else None,
                            _t(login), _t(obs), cid)).lastrowid
        for ordem, (prod, origem, conferida) in enumerate(_linhas(
                cur, f"SELECT PRODUTO_ID, QTD_ORIGEM, QTD_CONFERIDA FROM CONFMERCADORIAITEM WHERE CONFMERCADORIA_ID = {int(cid)} ORDER BY ID")):
            if prod in produtos:
                con.execute("INSERT INTO itens_conferencia (conferencia_id, produto_id, origem, conferida, ordem) VALUES (?,?,?,?,?) ON CONFLICT DO UPDATE SET "
                            "origem = origem + excluded.origem, conferida = conferida + excluded.conferida", (novo, produtos[prod], _n(origem), _n(conferida), ordem))
        n += 1
    return n


ORCAMENTO_ESPELHO = 900_000_000  # na ponte ao vivo o orçamento usa outra faixa de números: a próxima venda de lá vem com o seguinte


def _orcamentos(cur, con, clientes, produtos, espelho: bool = False) -> int:
    vendedores = dict(con.execute("SELECT p.sac_id, v.id FROM vendedores v JOIN pessoas p ON p.id = v.pessoa_id WHERE p.sac_id IS NOT NULL").fetchall())
    n = 0
    for oid, vend, tabela, cli, data, obs, total, desc in _linhas(
            cur, "SELECT ID, VENDEDOR_ID, TABELAPRECO_ID, CLIENTE_ID, DATAEMISSAO, OBS, TOTALVENDA, TOTALDESCTO FROM PREVENDA ORDER BY ID"):
        if e_lista(obs):
            continue  # lista de pedido do OpenSAC posta à vista lá: volta como lista
        novo = con.execute("INSERT INTO vendas (id, cliente_id, data, total, orcamento, vendedor_id, observacoes, desconto, tabela_preco_id, prevenda_sac_id) "
                           "VALUES (?,?,?,?,1,?,?,?,?,?)", (ORCAMENTO_ESPELHO + oid if espelho else None, clientes.get(cli), _d(data), _n(total), vendedores.get(vend), _t(obs), _n(desc), tabela, oid)).lastrowid
        for prod, qtd, preco, d in _linhas(cur, f"SELECT PRODUTO_ID, QTD, PRECOVENDA, TOTALDESCTO FROM PREVENDAITEM WHERE PREVENDA_ID = {int(oid)} ORDER BY ID"):
            if prod in produtos:
                con.execute("INSERT INTO itens_venda (venda_id, produto_id, quantidade, preco_unitario, desconto) VALUES (?,?,?,?,?)",
                            (novo, produtos[prod], _n(qtd), _n(preco), _n(d)))
        n += 1
    return n


def importar_movimentos(fb, con, clientes: dict[int, int], produtos: dict[int, int], log: list[str], espelho: bool = False) -> dict:
    """Cada parte só entra se aqui ainda estiver vazia."""
    cur = fb.cursor()
    r = {"promocoes": importar_promocoes(cur, con, produtos) if _vazia(con, "promocoes") else 0}
    compras: dict[int, int] = {}
    if _vazia(con, "compras"):
        compras = _compras(cur, con, produtos)
        _transportes(cur, con, compras)
        r["compras"] = len(compras)
    if con.execute("SELECT 1 FROM titulos WHERE tipo = 'pagar' LIMIT 1").fetchone() is None:
        r["contas_a_pagar"] = _contas_a_pagar(cur, con, compras, espelho=espelho)
    if _vazia(con, "devolucoes"):
        r["devolucoes"] = _devolucoes(cur, con, produtos)
    if _vazia(con, "inventarios"):
        r["inventarios"] = _inventarios(cur, con, produtos, log)
    if _vazia(con, "conferencias"):
        r["conferencias"] = _conferencias(cur, con, produtos)
    if con.execute("SELECT 1 FROM vendas WHERE orcamento = 1 AND pendente = 0 LIMIT 1").fetchone() is None:
        r["orcamentos"] = _orcamentos(cur, con, clientes, produtos, espelho)
    con.commit()
    return r
