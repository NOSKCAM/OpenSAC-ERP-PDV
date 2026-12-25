"""Exportação para o SAC, parte 2: contas e recebimentos, compras, devoluções, saídas, ajustes, inventários, orçamentos e banco.

Regra do original seguida aqui: cada recebimento de conta é um PAGTO ligado à conta por PAGTOCRP; o resto de um pagamento
parcial aponta para a conta de origem (ORIGEM_ID) e para esse mesmo PAGTO; Pix, depósito e transferência têm um
lançamento em MOVBANCO ligado pelo PAGTO."""
from __future__ import annotations

import json
from datetime import date, datetime

from opensac_core.dinheiro import num_txt, reais
from opensac_vault import sac_comum as sc
from opensac_vault.importar_movimentos import ORCAMENTO_ESPELHO
from opensac_vault.pacote_sac import contas_nossas
from opensac_vault.sac_comum import NAO, SIM, Cursor

CONTA_VALE = 0.005


def _baixa(t) -> date | None:
    """Data da baixa: a do recebimento; quitada sem data (parcela zerada por devolução) baixa hoje."""
    return (sc.dia(t["data_recebimento"]) or date.today()) if t["quitado"] else None


def campos_da_conta(t, baixa_la: date | None = None) -> dict:
    """Valores de CRP que o OpenSAC manda. Conta aberta com parte paga (jeito antigo) vai só com o que falta."""
    parcial = not t["quitado"] and (t["pago"] or 0) > 0
    return {"VALOR": round(t["valor"] - (t["pago"] if parcial else 0), 2), "DATAVENCTO": sc.dia(t["vencimento"]),
            "PERCJURO": float(t["juro_mensal"] or 0), "DATABAIXA": baixa_la if t["quitado"] and baixa_la and not t["data_recebimento"] else _baixa(t),
            "VALORDESCTO": float(t["desconto"] or 0), "CAPITALPAGO": float(t["pago"] or 0) if t["quitado"] else 0.0,
            "JUROPAGO": float(t["juro_recebido"] or 0) if t["quitado"] else 0.0}


def _donos(con, pessoas: dict[int, int]) -> dict[str, dict[str, int]]:
    """parte da conta (id do cliente ou do fornecedor) -> pessoa no original."""
    return {tipo: {str(i): pessoas.get(p) for i, p in con.execute(f"SELECT id, pessoa_id FROM {tabela}")}
            for tipo, tabela in (("receber", "clientes"), ("pagar", "fornecedores"))}


def _fornecedor_nao_informado(cur: Cursor) -> int:
    return cur.um("SELECT FIRST 1 ID FROM PESSOA WHERE NOME = 'FORNECEDOR NAO INFORMADO'") or cur.inserir(
        "PESSOA", uuid=sc.uuid_longo(), codigo=cur.um("SELECT MAX(CODIGO) + 1 FROM PESSOA"), nome="FORNECEDOR NAO INFORMADO",
        tipopessoa=2, indicadorie=3, vendedor=NAO, cliente=NAO, fornecedor=SIM, transportador=NAO, datacad=date.today())


def _apagar_recebimento(cur: Cursor, crp: int) -> None:
    """Desfaz o PAGTO de uma conta (e o lançamento no banco), se ele não quitou outras contas ou vendas também."""
    for pagto, mov in cur.linhas("SELECT P.ID, P.MOVBANCO_ID FROM PAGTOCRP X JOIN PAGTO P ON P.ID = X.PAGTO_ID WHERE X.CRP_ID = ?", (crp,)):
        cur.execute("DELETE FROM PAGTOCRP WHERE PAGTO_ID = ? AND CRP_ID = ?", (pagto, crp))
        if cur.um("SELECT COUNT(*) FROM PAGTOCRP WHERE PAGTO_ID = ?", (pagto,)) or cur.um("SELECT COUNT(*) FROM PAGTOVENDA WHERE PAGTO_ID = ?", (pagto,)):
            continue
        cur.execute("UPDATE CRP SET PAGTO_ID = NULL WHERE PAGTO_ID = ?", (pagto,))
        cur.execute("DELETE FROM PAGTO WHERE ID = ?", (pagto,))
        if mov:
            cur.execute("DELETE FROM MOVBANCO WHERE ID = ?", (mov,))


def exportar_contas(fb, cur: Cursor, con, pessoas: dict[int, int], compras: dict[int, int], origem: dict, meios: dict, log: list[str]) -> dict:
    """Contas a receber e a pagar (as das vendas novas já foram criadas junto com a venda e têm sac_id)."""
    donos = _donos(con, pessoas)
    la = {r[0]: r[1:] for r in cur.linhas(
        "SELECT ID, PESSOA_ID, VALOR, DATAVENCTO, PERCJURO, DATABAIXA, VALORDESCTO, CAPITALPAGO, JUROPAGO, OBS, VENDA_ID, SENTIDO, ORIGEM_ID "
        f"FROM CRP WHERE TIPO <> 3{cur.so('CRP', liga='AND')}")}
    com_pagto = {r[0] for r in cur.linhas(f"SELECT CRP_ID FROM PAGTOCRP{cur.so('CRP', 'CRP_ID')}")}
    vendas = {s: (e, i) for s, e, i in con.execute("SELECT sac_id, estornada, id FROM vendas WHERE sac_id IS NOT NULL")}
    titulos = con.execute("SELECT * FROM titulos ORDER BY id").fetchall()
    vivos = {t["sac_id"] for t in titulos if t["sac_id"]}
    r = {"titulos_baixados": 0, "titulos_novos": 0, "titulos_alterados": 0, "titulos_reabertos": 0, "titulos_removidos": 0}

    # 1) o que sumiu daqui: conta de venda estornada fica baixada com zero (como o original faz); as outras saem
    pessoas_la = set(pessoas.values())
    removidos = []
    for crp, (pessoa, *_x, venda, _sentido, pai) in la.items():
        if crp in vivos or pessoa not in pessoas_la or (venda and venda not in vendas):
            continue
        if not venda and (not origem["vendas"] or origem["desde"]):
            continue  # importação parcial: a conta pode só não ter sido trazida
        removidos.append((bool(venda and vendas[venda][0]), pai is not None, crp))
    for estornada, _resto, crp in sorted(removidos, key=lambda x: -x[2]):  # as contas-resto (mais novas) primeiro
        baixa_la = la[crp][4]
        if estornada:
            if baixa_la is None:
                cur.atualizar("CRP", crp, databaixa=date.today())
        else:
            _apagar_recebimento(cur, crp)
            if not sc.tentar(fb, cur, "DELETE FROM CRP WHERE ID = ?", (crp,)) and baixa_la is None:
                cur.atualizar("CRP", crp, databaixa=date.today(), obs="Excluída no OpenSAC")
            r["titulos_removidos"] += 1

    # 2) contas que já existem lá: só o que mudou; e as novas
    papeis = {i: r for i, *r in cur.linhas(f"SELECT ID, NUMDOCTO, DATAEMISSAO FROM CRP{cur.so('CRP')}")} if cur.vivo else {}
    tam_obs = cur.tamanhos("CRP")["OBS"]
    das_vendas_novas = {i for i, in con.execute("SELECT t.id FROM titulos t JOIN _vendas_novas n ON n.id = t.origem_id WHERE t.tipo = 'receber'")}
    receber_agora = []
    novos = {}
    transportes = dict(con.execute("SELECT id, sac_id FROM compra_transportes").fetchall())
    for t in titulos:
        dono = donos[t["tipo"]].get(str(t["parte"]))
        obs = (t["observacao"] or "").strip()[:tam_obs] or None
        crp = t["sac_id"]
        if crp and crp in la:
            velho = la[crp]
            campos = campos_da_conta(t, velho[4])
            antes = dict(zip(("VALOR", "DATAVENCTO", "PERCJURO", "DATABAIXA", "VALORDESCTO", "CAPITALPAGO", "JUROPAGO"), velho[1:8], strict=True))
            muda = {k: v for k, v in campos.items()
                    if (abs(float(v or 0) - float(antes[k] or 0)) > 0.0001 if isinstance(v, float) else v != antes[k])}
            if dono and dono != velho[0]:
                muda["PESSOA_ID"] = dono
            if obs != ((velho[8] or "").strip() or None):
                muda["OBS"] = obs
            if muda or (crp in papeis and velho[4] is None):
                documento, emissao = papeis.get(crp, (None, None))
                if crp in papeis and (t["documento"] or None) != ((documento or "").strip() or None):
                    muda["NUMDOCTO"] = t["documento"] or None
                if crp in papeis and t["emissao"] and sc.dia(t["emissao"]) != emissao:
                    muda["DATAEMISSAO"] = sc.dia(t["emissao"])
            if muda:
                if campos["DATABAIXA"] is None and antes["DATABAIXA"] is not None:
                    _apagar_recebimento(cur, crp)
                    com_pagto.discard(crp)
                    r["titulos_reabertos"] += 1
                elif campos["DATABAIXA"] is not None and antes["DATABAIXA"] is None:
                    r["titulos_baixados"] += 1
                elif crp in com_pagto and "DATABAIXA" in muda:  # recebida de novo em outra data
                    cur.execute("UPDATE PAGTO SET DATAPAGTO = ? WHERE ID IN (SELECT PAGTO_ID FROM PAGTOCRP WHERE CRP_ID = ?)", (campos["DATABAIXA"], crp))
                else:
                    r["titulos_alterados"] += 1
                cur.atualizar("CRP", crp, **muda)
        elif crp is None:
            if dono is None and t["tipo"] == "pagar":  # lá toda conta tem pessoa: a da compra, ou "FORNECEDOR NAO INFORMADO"
                compra = compras.get(t["origem_id"])
                dono = (cur.um("SELECT FORNECEDOR_ID FROM COMPRA WHERE ID = ?", (compra,)) if compra else None) or _fornecedor_nao_informado(cur)
            if dono is None:
                log.append(f"conta {t['id']} sem pessoa ligada não foi exportada")
                continue
            venda = con.execute("SELECT sac_id FROM vendas WHERE id = ?", (t["origem_id"],)).fetchone() if t["tipo"] == "receber" and t["origem_id"] else None
            crp = cur.inserir("CRP", cur.mesmo(t["id"]), pessoa_id=dono, sentido=1 if t["tipo"] == "receber" else 2, tipo=1, numdocto=t["documento"] or None,
                              numparcela=t["parcela"], dataemissao=sc.dia(t["emissao"] or t["vencimento"]), obs=obs,
                              venda_id=venda[0] if venda else None, compra_id=compras.get(t["origem_id"]) if t["tipo"] == "pagar" else None,
                              **({"transporte_id": transportes[t["transporte_id"]]} if transportes.get(t["transporte_id"]) else {}),
                              **campos_da_conta(t))
            novos[t["id"]] = crp
            r["titulos_novos"] += 1
        if crp and t["quitado"] and crp not in com_pagto and (t["total_recebido"] or 0) > CONTA_VALE and t["forma_recebimento"] != "cancelada":
            mudou = crp not in la or la[crp][4] is None or t["id"] in das_vendas_novas  # conta antiga que o original já não ligava a pagamento fica como está
            if mudou:
                receber_agora.append((t["id"], crp, t))
    con.executemany("UPDATE titulos SET sac_id = ? WHERE id = ?", [(c, i) for i, c in novos.items()])

    # 3) um PAGTO por recebimento, e as contas-resto ligadas a ele
    pagto_do_titulo = {}
    for tid, crp, t in receber_agora:
        meio = meios.get(t["forma_recebimento"] or "dinheiro", 1)
        pagto = cur.inserir("PAGTO", datapagto=_baixa(t), meiopagto=meio, qtdparcelas=1, uuid=sc.uuid_curto() if meio == meios["pix"] else None)
        cur.inserir("PAGTOCRP", pagto_id=pagto, crp_id=crp)
        pagto_do_titulo[tid] = pagto
    for tid, pai, filho_sac, pai_sac in con.execute(
            "SELECT f.id, p.id, f.sac_id, p.sac_id FROM titulos f JOIN titulos p ON p.id = f.titulo_origem_id "
            "WHERE f.sac_id IS NOT NULL AND p.sac_id IS NOT NULL").fetchall():
        if filho_sac in la and la[filho_sac][11] == pai_sac:
            continue
        cur.atualizar("CRP", filho_sac, origem_id=pai_sac, **({"pagto_id": pagto_do_titulo[pai]} if pai in pagto_do_titulo else {}))
    return r


# ---------- compras ----------
def _ratear(total: float, pesos: list[float]) -> list[float]:
    """Divide um valor pelos itens na proporção do total de cada um; o centavo que sobra fica no último."""
    soma = sum(pesos)
    partes = [round(total * p / soma, 2) if soma else 0.0 for p in pesos]
    if partes:
        partes[-1] = round(total - sum(partes[:-1]), 2)
    return partes


def exportar_compras(fb, cur: Cursor, con, pessoas, produtos, meios, log: list[str]) -> tuple[dict[int, int], int]:
    donos = _donos(con, pessoas)["pagar"]
    la = {r[0]: r[1] for r in cur.linhas(f"SELECT ID, CONCLUIDA FROM COMPRA{cur.so('COMPRA')}")}
    textos = {i: tuple((x or "").strip() for x in r) for i, *r in cur.linhas(f"SELECT ID, OBS, NUMNOTA FROM COMPRA{cur.so('COMPRA')}")}
    if not cur.vivo:
        maior = max([*la, *(r[0] for r in con.execute("SELECT id FROM compras")), 0])
        cur.execute(f"SET GENERATOR SQ_COMPRA_ID TO {int(maior)}")
    mapa, n, sem_fornecedor = {}, 0, None
    tem_transporte = sc.tem(cur._cur, "COMPRATRANSP")
    ficam = {r[0] for r in con.execute("SELECT sac_id FROM compras WHERE sac_id IS NOT NULL AND estornada = 0")}
    for sac in la.keys() - ficam:  # estornada aqui: no original a compra volta a "não concluída", que não conta no estoque
        cur.execute("DELETE FROM COMPRAPAGTO WHERE COMPRA_ID = ?", (sac,))
        cur.atualizar("COMPRA", sac, concluida=NAO)
        if tem_transporte:
            cur.execute("DELETE FROM COMPRATRANSPPAGTO WHERE COMPRATRANSP_ID IN (SELECT ID FROM COMPRATRANSP WHERE COMPRA_ID = ?)", (sac,))
            cur.execute("UPDATE COMPRATRANSP SET CONCLUIDO = 2 WHERE COMPRA_ID = ?", (sac,))
        for (crp,) in cur.linhas("SELECT ID FROM CRP WHERE COMPRA_ID = ? ORDER BY ID DESC", (sac,)):
            _apagar_recebimento(cur, crp)
            sc.tentar(fb, cur, "DELETE FROM CRP WHERE ID = ?", (crp,))
    for c in con.execute("SELECT * FROM compras WHERE estornada = 0 ORDER BY id").fetchall():
        if c["sac_id"] in la and la[c["sac_id"]] == SIM:
            mapa[c["id"]] = c["sac_id"]
            if (c["observacoes"] or "").strip() != textos[c["sac_id"]][0]:  # concluída: só a observação muda
                cur.atualizar("COMPRA", c["sac_id"], obs=c["observacoes"] or None)
            continue
        fornecedor = donos.get(str(c["fornecedor_id"]))
        if fornecedor is None:
            sem_fornecedor = sem_fornecedor or _fornecedor_nao_informado(cur)
            fornecedor = sem_fornecedor
        if c["sac_id"] in la:  # estava aberta lá: regrava os itens
            cid = c["sac_id"]
            cur.execute("DELETE FROM COMPRAPAGTO WHERE COMPRA_ID = ?", (cid,))
            cur.execute("DELETE FROM COMPRAITEM WHERE COMPRA_ID = ?", (cid,))
            cur.atualizar("COMPRA", cid, fornecedor_id=fornecedor, numnota=c["documento"], obs=c["observacoes"], totalcompra=float(c["total"]),
                          dataentrada=sc.dia(c["data"]), dataemissao=sc.dia(c["data_emissao"] or c["data"]), concluida=SIM if c["concluida"] else NAO)
        else:
            cid = cur.inserir("COMPRA", c["id"] if c["id"] not in la else None, fornecedor_id=fornecedor, numnota=c["documento"],
                              dataemissao=sc.dia(c["data_emissao"] or c["data"]), dataentrada=sc.dia(c["data"]), obs=c["observacoes"],
                              totalservicos=0.0, totalcompra=float(c["total"]), concluida=SIM if c["concluida"] else NAO)
        itens = con.execute("SELECT * FROM itens_compra WHERE compra_id = ? ORDER BY id", (c["id"],)).fetchall()
        linhas = []
        for i in itens:
            fator = i["fator"] or 1.0
            qtd = round(i["quantidade"] / fator, 4)
            preco = i["preco"] if i["preco"] is not None else round(i["custo_unitario"] * fator, 4)
            linhas.append((i, qtd, preco, fator, round(qtd * preco, 2)))
        brutos = [x[4] for x in linhas]
        for (i, qtd, preco, fator, bruto), frete, outros in zip(linhas, _ratear(c["frete"], brutos), _ratear(c["outros"], brutos), strict=True):
            cur.inserir("COMPRAITEM", compra_id=cid, produto_id=produtos[i["produto_id"]], qtd=qtd, precocompra=float(preco), valorbruto=bruto,
                        valordescto=float(i["desconto"] or 0), valorfrete=frete, valorseguro=0.0, valordespesas=outros, valoricms_st=0.0,
                        valoricmsdes=0.0, valorfcp_st=0.0, valoripi=float(i["ipi"] or 0), valorii=0.0, conversao=round(fator, 3), deduzicmsdes=1)
        for p in con.execute("SELECT forma, valor FROM pagamentos_compra WHERE compra_id = ? ORDER BY id", (c["id"],)):
            cur.inserir("COMPRAPAGTO", compra_id=cid, forma=meios.get(p["forma"], 1), valor=float(p["valor"]))
        mapa[c["id"]] = cid
        n += 1
    con.executemany("UPDATE compras SET sac_id = ? WHERE id = ?", [(s, i) for i, s in mapa.items()])
    if tem_transporte:
        _exportar_transportes(fb, cur, con, pessoas, mapa, meios)
    elif con.execute("SELECT 1 FROM compra_transportes").fetchone():
        log.append("este banco do original é de uma versão sem o transporte da compra: o frete pago à parte não foi")
    return mapa, n


def _exportar_transportes(fb, cur: Cursor, con, pessoas, compras: dict[int, int], meios) -> None:
    """Transporte de cada compra: só regrava lá o que está diferente."""
    transportadoras = {t: pessoas.get(p) for t, p in con.execute("SELECT id, pessoa_id FROM transportadores")}
    la = {r[0]: r[1:] for r in cur.linhas(f"SELECT COMPRA_ID, ID, TRANSP_ID, MODFRETE, CONCLUIDO FROM COMPRATRANSP{cur.so('COMPRA', 'COMPRA_ID')}")}
    vivos = set()
    for t in con.execute("SELECT * FROM compra_transportes ORDER BY id").fetchall():
        compra = compras.get(t["compra_id"])
        if compra is None:
            continue
        vivos.add(compra)
        dados = {"transp_id": transportadoras.get(t["transportador_id"]), "modfrete": t["modalidade"], "concluido": SIM if t["concluido"] else NAO}
        if compra in la:
            sac = la[compra][0]
            if tuple(dados.values()) != tuple(la[compra][1:]):
                cur.atualizar("COMPRATRANSP", sac, **dados)
        else:
            sac = cur.inserir("COMPRATRANSP", cur.mesmo(t["id"]), compra_id=compra, **dados)
        pagos = [(meios.get(p["forma"], 1), round(float(p["valor"]), 2))
                 for p in con.execute("SELECT forma, valor FROM pagamentos_transporte WHERE transporte_id = ? ORDER BY id", (t["id"],))]
        if pagos != [(f, round(float(v), 2)) for f, v in cur.linhas("SELECT FORMA, VALOR FROM COMPRATRANSPPAGTO WHERE COMPRATRANSP_ID = ? ORDER BY ID", (sac,))]:
            cur.execute("DELETE FROM COMPRATRANSPPAGTO WHERE COMPRATRANSP_ID = ?", (sac,))
            for forma, valor in pagos:
                cur.inserir("COMPRATRANSPPAGTO", compratransp_id=sac, forma=forma, valor=valor)
        con.execute("UPDATE compra_transportes SET sac_id = ? WHERE id = ?", (sac, t["id"]))
    for compra in set(compras.values()) & (la.keys() - vivos):  # retirado aqui (sem ocorrência)
        sc.tentar(fb, cur, "DELETE FROM COMPRATRANSP WHERE ID = ?", (la[compra][0],))


# ---------- estoque ----------
def exportar_devolucoes(cur: Cursor, con, produtos, log: list[str]) -> int:
    # a estornada vai como cancelada (lá não conta no estoque nem nos totais) e com a observação dizendo que foi estorno
    for sac, cancelada, estornada, motivo in con.execute("SELECT sac_id, cancelada, estornada, motivo FROM devolucoes WHERE sac_id IS NOT NULL").fetchall():
        if cancelada:
            cur.execute("UPDATE DEVVENDA SET SITUACAO = 6 WHERE ID = ? AND SITUACAO <> 6", (sac,))
            cur.execute("UPDATE DEVVENDA SET OBS = ? WHERE ID = ? AND OBS IS DISTINCT FROM CAST(? AS VARCHAR(80))", (motivo, sac, motivo))
        elif estornada:
            cur.atualizar("DEVVENDA", sac, situacao=6, obs=sc.marcar_estorno(motivo))
        else:  # o cancelamento foi desfeito aqui
            cur.execute("UPDATE DEVVENDA SET SITUACAO = 4 WHERE ID = ? AND SITUACAO = 6", (sac,))
            cur.execute("UPDATE DEVVENDA SET OBS = ? WHERE ID = ? AND OBS IS DISTINCT FROM CAST(? AS VARCHAR(80))", (motivo, sac, motivo))
    # as em aberto vão sempre do jeito que estão agora; concluída ou excluída aqui sai de lá (a concluída vai pela lista de baixo)
    for (sac,) in con.execute("SELECT sac_id FROM devolucoes_abertas WHERE sac_id IS NOT NULL").fetchall():
        cur.execute("DELETE FROM DEVVENDA WHERE ID = ? AND SITUACAO = 1", (sac,))
    con.execute("UPDATE devolucoes_abertas SET sac_id = NULL")
    # venda estornada com a devolução dentro (desbloqueio nosso): o estoque todo já voltou pela venda, então a devolução
    # vai como cancelada, senão a mercadoria voltaria duas vezes nas contas de lá
    for (sac,) in con.execute("SELECT d.sac_id FROM devolucoes d JOIN vendas v ON v.id = d.venda_id "
                              "WHERE v.estornada = 1 AND d.estornada = 0 AND d.sac_id IS NOT NULL").fetchall():
        cur.execute("UPDATE DEVVENDA SET SITUACAO = 6 WHERE ID = ?", (sac,))
    n = 0
    prontas = [dict(d) | {"situacao": 6 if d["venda_estornada"] or d["estornada"] else 4} for d in con.execute(
        "SELECT d.*, v.sac_id venda_sac, v.estornada venda_estornada FROM devolucoes d JOIN vendas v ON v.id = d.venda_id "
        "WHERE d.sac_id IS NULL ORDER BY d.id")]
    guardadas = [dict(d) | {"situacao": 1} for d in con.execute(
        "SELECT a.*, v.sac_id venda_sac FROM devolucoes_abertas a JOIN vendas v ON v.id = a.venda_id WHERE a.concluida = 0 ORDER BY a.id")]
    for d in prontas + guardadas:
        aberta = d["situacao"] == 1
        did = cur.inserir("DEVVENDA", cur.mesmo(d["id"]), venda_id=d["venda_sac"], dataemissao=sc.dia(d["data"]), situacao=d["situacao"],
                          obs=sc.marcar_estorno(d["motivo"]) if d.get("estornada") and not d["cancelada"] else d["motivo"])
        # quanto de cada linha da venda ainda não voltou em outra devolução
        livres: dict[int, list] = {}
        for item, prod, qtd in cur.linhas(
                "SELECT I.ID, I.PRODUTO_ID, I.QTD - COALESCE((SELECT SUM(X.QTD) FROM DEVVENDAITEM X JOIN DEVVENDA D ON D.ID = X.DEVVENDA_ID "
                "WHERE X.VENDAITEM_ID = I.ID AND D.SITUACAO IN (4, 5)), 0) FROM VENDAITEM I WHERE I.VENDA_ID = ? ORDER BY I.ID", (d["venda_sac"],)):
            livres.setdefault(prod, []).append([item, float(qtd)])
        itens = [{"produto_id": p, "q": q} for p, q in json.loads(d["itens"])] if aberta else con.execute(
            "SELECT produto_id, SUM(quantidade) q FROM itens_devolucao WHERE devolucao_id = ? GROUP BY produto_id", (d["id"],)).fetchall()
        for i in itens:
            falta = i["q"]
            for item in livres.get(produtos[i["produto_id"]], []):
                usa = round(min(falta, item[1]), 3)
                if usa > 0:
                    cur.inserir("DEVVENDAITEM", devvenda_id=did, vendaitem_id=item[0], qtd=usa)
                    item[1] -= usa
                    falta = round(falta - usa, 3)
            if falta > 0.0005:
                log.append(f"devolução {d['id']}: {num_txt(falta)} do produto {i['produto_id']} não achou o item na venda do original")
        con.execute(f"UPDATE {'devolucoes_abertas' if aberta else 'devolucoes'} SET sac_id = ? WHERE id = ?", (did, d["id"]))
        n += 1
    return n


def exportar_saidas(cur: Cursor, con, produtos) -> int:
    """Perda, consumo interno e doação."""
    tipos = {v: k for k, v in sc.TIPOS_SAIDA.items()}
    vivas = {r[0] for r in con.execute("SELECT sac_id FROM baixas_estoque WHERE sac_id IS NOT NULL AND estornada = 0")}
    if con.execute("SELECT 1 FROM baixas_estoque WHERE sac_id IS NOT NULL").fetchone():
        for (sac,) in cur.linhas(f"SELECT ID FROM OUTRASAIDA WHERE SITUACAO = 2{cur.so('OUTRASAIDA', liga='AND')}"):
            if sac not in vivas and con.execute("SELECT 1 FROM baixas_estoque WHERE sac_id = ?", (sac,)).fetchone():
                cur.execute("DELETE FROM OUTRASAIDA WHERE ID = ?", (sac,))
    if cur.vivo:
        con.execute("UPDATE baixas_estoque SET sac_id = NULL WHERE estornada = 1")  # saiu de lá: fica só no histórico daqui
        for sac, obs in con.execute("SELECT sac_id, observacoes FROM baixas_estoque WHERE sac_id IS NOT NULL").fetchall():
            cur.execute("UPDATE OUTRASAIDA SET OBS = ? WHERE ID = ? AND OBS IS DISTINCT FROM CAST(? AS VARCHAR(40))", (obs, sac, obs))
    n = 0
    for b in con.execute("SELECT * FROM baixas_estoque WHERE sac_id IS NULL AND estornada = 0 ORDER BY id").fetchall():
        tipo = tipos.get(b["tipo"])
        if tipo is None:
            continue
        obs = b["observacoes"] or (b["motivo"] if tipo != 2 else None)  # lá só a perda tem motivo
        letra = (sc.codigo(sc.MOTIVOS_PERDA, b["motivo"]) or "O") if tipo == 2 else None
        sid = cur.inserir("OUTRASAIDA", cur.mesmo(b["id"]), dataemissao=sc.dia(b["data"]), tipo=tipo, motivo=letra, donatario=b["destinatario"], situacao=2, obs=obs)
        for i in con.execute("SELECT * FROM itens_baixa WHERE baixa_id = ? ORDER BY id", (b["id"],)).fetchall():
            cur.inserir("OUTRASAIDAITEM", outrasaida_id=sid, produto_id=produtos[i["produto_id"]], qtd=float(i["quantidade"]),
                        precocusto=float(i["custo_unitario"] or 0), precovenda=float(i["preco_unitario"] or 0))
        con.execute("UPDATE baixas_estoque SET sac_id = ? WHERE id = ?", (sid, b["id"]))
        n += 1
    return n


def exportar_ajustes(cur: Cursor, con, produtos) -> int:
    """Alteração manual de estoque. A que o inventário fez não vai: no original ela é o próprio inventário."""
    usuario = cur.um("SELECT MIN(ID) FROM USUARIO WHERE ATIVO = 1")
    n = 0
    for a in con.execute("SELECT * FROM ajustes_estoque WHERE sac_id IS NULL AND COALESCE(motivo, '') NOT LIKE 'inventário %' "
                         "AND COALESCE(motivo, '') NOT LIKE 'estorno do inventário %' ORDER BY id").fetchall():
        qtd = round(a["depois"] - a["antes"], 3)
        if not qtd or a["produto_id"] not in produtos:
            continue
        novo = cur.inserir("AJUSTEESTOQUE", cur.mesmo(a["id"]), dataemissao=sc.dia(a["quando"]), produto_id=produtos[a["produto_id"]], qtd=qtd, obs=a["motivo"], usuario_id=usuario)
        con.execute("UPDATE ajustes_estoque SET sac_id = ? WHERE id = ?", (novo, a["id"]))
        n += 1
    return n


def _inventarios_vivos(cur: Cursor, con, produtos) -> int:
    """Mão dupla: o inventário aberto também vai, com o que já foi contado (lá o item só existe com a quantidade)."""
    la = {i for i, in cur.linhas(f"SELECT ID FROM INVENTARIO{cur.so('INVENTARIO')}")}
    n = 0
    for i in con.execute("SELECT * FROM inventarios ORDER BY id").fetchall():
        sac, pronto = i["sac_id"], i["situacao"] == "concluido"
        if sac:
            cur.execute("DELETE FROM INVENTARIOITEM WHERE INVENTARIO_ID = ?", (sac,))
        if i["situacao"] == "cancelado":
            cur.execute("DELETE FROM INVENTARIO WHERE ID = ?", (sac,))
            con.execute("UPDATE inventarios SET sac_id = NULL WHERE id = ?", (i["id"],))
            continue
        quando = datetime.fromisoformat(i["concluido_em"]).replace(microsecond=0) if pronto and i["concluido_em"] else None
        dados = {"obs": i["descricao"], "situacao": 2 if pronto else 1, "datahoraconclusao": quando}
        if sac in la:
            cur.atualizar("INVENTARIO", sac, **dados)
        else:
            sac = cur.inserir("INVENTARIO", cur.mesmo(i["id"]), dataemissao=sc.dia(i["data"]), tipo=2, **dados)
            con.execute("UPDATE inventarios SET sac_id = ? WHERE id = ?", (sac, i["id"]))
        for t in con.execute(f"SELECT * FROM itens_inventario WHERE inventario_id = ? AND {'ajuste' if pronto else 'contado'} IS NOT NULL", (i["id"],)).fetchall():
            cur.inserir("INVENTARIOITEM", inventario_id=sac, produto_id=produtos[t["produto_id"]], qtd=float(t["contado"] or 0),
                        diferenca=float(t["ajuste"]) if pronto else None)
        n += 1
    return n


def exportar_inventarios(cur: Cursor, con, produtos, log: list[str]) -> int:
    if cur.vivo:
        return _inventarios_vivos(cur, con, produtos)
    for (sac,) in con.execute("SELECT sac_id FROM inventarios WHERE sac_id IS NOT NULL AND situacao <> 'concluido'").fetchall():
        cur.execute("DELETE FROM INVENTARIOITEM WHERE INVENTARIO_ID = ?", (sac,))  # estornado aqui
        cur.execute("DELETE FROM INVENTARIO WHERE ID = ?", (sac,))
    abertos = con.execute("SELECT COUNT(*) FROM inventarios WHERE situacao = 'aberto'").fetchone()[0]
    if abertos:  # lá, inventário aberto trava o estoque dos produtos dele
        log.append(f"{abertos} inventário(s) não concluído(s) não foram: conclua antes de exportar se quiser levar")
    n = 0
    for i in con.execute("SELECT * FROM inventarios WHERE sac_id IS NULL AND situacao = 'concluido' ORDER BY id").fetchall():
        quando = datetime.fromisoformat(i["concluido_em"]) if i["concluido_em"] else datetime.fromisoformat(f"{i['data'][:10]}T12:00:00")
        iid = cur.inserir("INVENTARIO", cur.mesmo(i["id"]), dataemissao=sc.dia(i["data"]), obs=i["descricao"], tipo=2, situacao=2, datahoraconclusao=quando.replace(microsecond=0))
        for t in con.execute("SELECT * FROM itens_inventario WHERE inventario_id = ? AND ajuste IS NOT NULL", (i["id"],)).fetchall():
            cur.inserir("INVENTARIOITEM", inventario_id=iid, produto_id=produtos[t["produto_id"]], qtd=float(t["contado"] or 0), diferenca=float(t["ajuste"]))
        con.execute("UPDATE inventarios SET sac_id = ? WHERE id = ?", (iid, i["id"]))
        n += 1
    return n


def exportar_conferencias(cur: Cursor, con, produtos, compras: dict[int, int]) -> int:
    """Lá a quantidade é inteira: a de peso (0,350) vai arredondada para cima dos dois lados, para continuar batendo.
    A exata vai no pacote e volta."""
    if not sc.tem(cur._cur, "CONFMERCADORIA"):
        return 0
    usuarios = {(l or "").strip().upper(): i for i, l in cur.linhas("SELECT ID, NOME FROM USUARIO")}
    for (cid,) in con.execute("SELECT sac_id FROM conferencias WHERE situacao = 'excluida'").fetchall():
        cur.execute("DELETE FROM CONFMERCADORIAITEM WHERE CONFMERCADORIA_ID = ?", (cid,))
        cur.execute("DELETE FROM CONFMERCADORIA WHERE ID = ?", (cid,))
    n = 0
    for c in con.execute("SELECT c.*, v.sac_id venda_sac, x.sac_id compra_sac FROM conferencias c LEFT JOIN vendas v ON v.id = c.venda_id "
                         "LEFT JOIN compras x ON x.id = c.compra_id WHERE c.situacao <> 'excluida' ORDER BY c.id").fetchall():
        venda, compra = c["venda_sac"], c["compra_sac"] or compras.get(c["compra_id"])
        if not (venda or compra):
            continue  # a venda ou a compra não foi para lá
        fim = datetime.fromisoformat(c["concluida_em"]).replace(microsecond=0) if c["concluida_em"] else None
        dados = {"situacao": 2 if c["situacao"] == "concluida" else 1, "datahoraconclusao": fim, "obs": c["observacoes"],
                 "usuario_id": usuarios.get((c["usuario"] or "").upper())}
        cid = c["sac_id"]
        if cid is None:
            cid = cur.inserir("CONFMERCADORIA", cur.mesmo(c["id"]), dataemissao=sc.dia(c["data"]), venda_id=venda, compra_id=compra, **dados)
            con.execute("UPDATE conferencias SET sac_id = ? WHERE id = ?", (cid, c["id"]))
            n += 1
        else:
            cur.atualizar("CONFMERCADORIA", cid, **dados)
            cur.execute("DELETE FROM CONFMERCADORIAITEM WHERE CONFMERCADORIA_ID = ?", (cid,))
        for i in con.execute("SELECT * FROM itens_conferencia WHERE conferencia_id = ? ORDER BY ordem", (c["id"],)).fetchall():
            cur.inserir("CONFMERCADORIAITEM", confmercadoria_id=cid, produto_id=produtos[i["produto_id"]], qtd_origem=sc.inteira(i["origem"]),
                        qtd_conferida=sc.inteira(i["conferida"]))
    return n


# ---------- orçamentos ----------
def exportar_orcamentos(cur: Cursor, con, clientes, vendedor, produtos, tabelas) -> int:
    """Orçamento é PREVENDA no original. O que veio de lá e foi apagado aqui sai de lá também."""
    vivos = {r[0] for r in con.execute("SELECT prevenda_sac_id FROM vendas WHERE prevenda_sac_id IS NOT NULL")}
    if vivos or cur.vivo:  # sem nenhum, pode ser banco importado por versão que não trazia os orçamentos
        for (pid,) in cur.linhas(f"SELECT ID FROM PREVENDA{cur.so('PREVENDA')}"):
            if pid not in vivos:
                cur.execute("DELETE FROM PREVENDA WHERE ID = ?", (pid,))
    n = 0
    for v in con.execute("SELECT * FROM vendas WHERE orcamento = 1 AND pendente = 0 AND estornada = 0 AND prevenda_sac_id IS NULL ORDER BY id").fetchall():
        pid = cur.inserir("PREVENDA", cur.mesmo(v["id"]) and cur.mesmo(v["id"]) - ORCAMENTO_ESPELHO, vendedor_id=vendedor(v["vendedor_id"]), tabelapreco_id=tabelas.get(v["tabela_preco_id"], 1),
                          cliente_id=clientes.get(v["cliente_id"]), dataemissao=sc.dia(v["data"]), obs=v["observacoes"])
        for i in con.execute("SELECT i.*, p.custo custo_hoje FROM itens_venda i JOIN produtos p ON p.id = i.produto_id WHERE i.venda_id = ? ORDER BY i.id",
                             (v["id"],)).fetchall():
            bruto = i["quantidade"] * i["preco_unitario"]
            cur.inserir("PREVENDAITEM", prevenda_id=pid, produto_id=produtos[i["produto_id"]], qtd=float(i["quantidade"]),
                        precocusto=float(i["custo"] if i["custo"] is not None else i["custo_hoje"]), precovenda=float(i["preco_unitario"]),
                        percdescto=round((i["desconto"] or 0) / bruto * 100, 4) if bruto else 0.0)
        con.execute("UPDATE vendas SET prevenda_sac_id = ? WHERE id = ?", (pid, v["id"]))
        n += 1
    return n


# ---------- banco ----------
def mapa_de_la(con) -> set[int]:
    return {r[0] for r in con.execute("SELECT sac_id FROM contas_bancarias WHERE sac_id IS NOT NULL")}


def _agencia(cur: Cursor, banco, agencia) -> int | None:
    """Número da agência no original, criando o banco e a agência que faltarem."""
    banco, agencia = (banco or "").strip(), (agencia or "").strip()
    if not agencia:
        return None
    bid = None
    if banco:
        codigo = int(banco) if banco.isdigit() and int(banco) < 32768 else None
        bid = cur.um("SELECT FIRST 1 ID FROM BANCO WHERE CODIGO = ?", (codigo,)) if codigo is not None else \
            cur.um("SELECT FIRST 1 ID FROM BANCO WHERE UPPER(NOME) = UPPER(CAST(? AS VARCHAR(60)))", (banco[:40],))
        if bid is None:
            bid = cur.inserir("BANCO", codigo=codigo if codigo is not None else cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM BANCO"), nome=banco)
    numero, _, digito = agencia.partition("-")
    numero, digito = numero.strip()[:10], digito.strip()[:1] or None
    for i, b, d in cur.linhas("SELECT ID, BANCO_ID, DIGITO FROM AGENCIABANCO WHERE NUMERO = ?", (numero,)):
        if b == bid and ((d or "").strip() or None) == digito:
            return i
    return cur.inserir("AGENCIABANCO", codigo=cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM AGENCIABANCO"), numero=numero, digito=digito, banco_id=bid)


def _contas_bancarias(cur: Cursor, con, base, log: list[str]) -> dict[int, int]:
    antes = {r["sac_id"]: dict(r) for r in base.execute("SELECT * FROM contas_bancarias WHERE sac_id IS NOT NULL")}
    mapa = {}
    for c in con.execute("SELECT * FROM contas_bancarias ORDER BY id").fetchall():
        numero, _, digito = (c["numero"] or "").partition("-")
        dados = {"nome": c["nome"], "conta": numero.strip() or None, "digito": digito.strip()[:2] or None, "ativa": SIM if c["ativo"] else NAO}
        velha = antes.get(c["sac_id"])
        if c["sac_id"] is None:
            mapa[c["id"]] = cur.inserir("CONTABANCO", cur.mesmo(c["id"]), codigo=cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM CONTABANCO"),
                                       agencia_id=_agencia(cur, c["banco"], c["agencia"]), **dados)
            if c["banco"] and not (c["agencia"] or "").strip():
                log.append(f"conta bancária {c['nome']}: sem a agência, o original não guarda o banco dela")
            con.execute("UPDATE contas_bancarias SET sac_id = ? WHERE id = ?", (mapa[c["id"]], c["id"]))
            continue
        mapa[c["id"]] = c["sac_id"]
        if velha and any(c[k] != velha[k] for k in ("nome", "numero", "ativo")):
            cur.atualizar("CONTABANCO", c["sac_id"], **dados)
        if velha and any((c[k] or "") != (velha[k] or "") for k in ("banco", "agencia")):
            cur.atualizar("CONTABANCO", c["sac_id"], agencia_id=_agencia(cur, c["banco"], c["agencia"]))
    for sac in antes.keys() - mapa_de_la(con):  # excluída aqui (só deixa sem movimento)
        cur.execute("DELETE FROM CONTABANCO WHERE ID = ? AND NOT EXISTS (SELECT 1 FROM MOVBANCO WHERE CONTA_ID = CONTABANCO.ID)", (sac,))
    for c in con.execute("SELECT * FROM contas_bancarias WHERE ABS(saldo_inicial) > 0.004").fetchall():  # o original não tem saldo inicial
        dia = sc.dia(con.execute("SELECT MIN(data) FROM movimentos_bancarios WHERE conta_id = ?", (c["id"],)).fetchone()[0]) or date.today()
        cur.inserir("MOVBANCO", conta_id=mapa[c["id"]], dataemissao=dia, datavencto=dia, datacomp=dia, tipo=5, historico="SALDO INICIAL",
                    valor=float(c["saldo_inicial"]), situacao=sc.MOV_COMPENSADO)
    return mapa


def exportar_banco(cur: Cursor, con, base, compras: dict[int, int], log: list[str]) -> int:
    nossas = contas_nossas(cur)  # caixa e histórico são à parte
    la = {r[0]: r[1:] for r in cur.linhas(f"SELECT ID, SITUACAO, DATACOMP, CONTA_ID FROM MOVBANCO{cur.so('MOVBANCO')}") if r[3] not in nossas}  # antes de criar os daqui
    contas = _contas_bancarias(cur, con, base, log)
    aqui = {m["sac_id"]: m for m in con.execute("SELECT * FROM movimentos_bancarios WHERE sac_id IS NOT NULL")}
    cancelados = {m[0] for m in con.execute("SELECT sac_id FROM movimentos_cancelados WHERE sac_id IS NOT NULL")}
    if con.execute("SELECT 1 FROM contas_bancarias WHERE sac_id IS NOT NULL").fetchone():
        for mid, (situacao, comp, _conta) in la.items():
            if mid not in aqui:
                if situacao == sc.MOV_CANCELADO:
                    continue
                if mid in cancelados:
                    cur.atualizar("MOVBANCO", mid, situacao=sc.MOV_CANCELADO, datacomp=None)  # Opções > Cancelar lançamento
                elif cur.um("SELECT COUNT(*) FROM PAGTO WHERE MOVBANCO_ID = ?", (mid,)):
                    cur.atualizar("MOVBANCO", mid, situacao=sc.MOV_CANCELADO)  # venda estornada: o pagamento continua no histórico
                else:
                    cur.execute("DELETE FROM MOVBANCO WHERE ID = ?", (mid,))
            elif sc.dia(aqui[mid]["compensacao"]) != comp or situacao == sc.MOV_CANCELADO:  # compensou, estornou ou desfez o cancelamento
                nova = sc.dia(aqui[mid]["compensacao"])
                cur.atualizar("MOVBANCO", mid, datacomp=nova, situacao=sc.MOV_COMPENSADO if nova else sc.MOV_PENDENTE)
    for tabela in ("movimentos_bancarios", "movimentos_cancelados"):
        for m in con.execute(f"SELECT * FROM {tabela} WHERE sac_id IS NOT NULL AND alterado = 1").fetchall():
            if m["sac_id"] in la:
                cur.atualizar("MOVBANCO", m["sac_id"], conta_id=contas[m["conta_id"]], dataemissao=sc.dia(m["data"]), datavencto=sc.dia(m["vencimento"] or m["data"]),
                              historico=m["descricao"], numdocto=m["documento"], valor=float(m["valor"]))
        con.execute(f"UPDATE {tabela} SET alterado = 0 WHERE alterado = 1")
    for m in con.execute("SELECT * FROM movimentos_cancelados WHERE sac_id IS NULL ORDER BY id").fetchall():
        mid = cur.inserir("MOVBANCO", conta_id=contas[m["conta_id"]], dataemissao=sc.dia(m["data"]), datavencto=sc.dia(m["vencimento"] or m["data"]), tipo=5,
                          historico=m["descricao"], numdocto=m["documento"], valor=float(m["valor"]), situacao=sc.MOV_CANCELADO)
        con.execute("UPDATE movimentos_cancelados SET sac_id = ? WHERE id = ?", (mid, m["id"]))
    chaves = dict(cur.linhas("SELECT CONTABANCO_ID, MIN(ID) FROM CHAVEPIX WHERE ATIVA = 1 GROUP BY 1"))
    n = 0
    for m in con.execute("SELECT m.*, v.sac_id venda_sac, t.sac_id titulo_sac, x.sac_id transporte_sac FROM movimentos_bancarios m "
                         "LEFT JOIN compra_transportes x ON x.id = m.transporte_id LEFT JOIN vendas v ON v.id = m.venda_id "
                         "LEFT JOIN titulos t ON t.id = m.titulo_id WHERE m.sac_id IS NULL ORDER BY m.id").fetchall():
        inicio = m["descricao"].upper()
        sozinho = m["venda_id"] or m["titulo_id"] or m["compra_id"] or m["transporte_id"]
        forma = next((f for f, palavra in (("pix", "PIX"), ("deposito", "DEP"), ("transferencia", "TRANSF")) if inicio.startswith(palavra)), None) if sozinho else None
        conta, comp = contas[m["conta_id"]], sc.dia(m["compensacao"])
        mid = cur.inserir("MOVBANCO", cur.mesmo(m["id"]), conta_id=conta, dataemissao=sc.dia(m["data"]), datavencto=sc.dia(m["vencimento"] or m["data"]),
                          tipo=sc.TIPO_MOVIMENTO.get(forma, 5), historico=m["descricao"], chavepix_id=chaves.get(conta) if forma == "pix" else None,
                          numdocto=m["documento"], valor=float(m["valor"]), datacomp=comp, compra_id=compras.get(m["compra_id"]),
                          **({"transporte_id": m["transporte_sac"]} if m["transporte_sac"] else {}),
                          situacao=sc.MOV_COMPENSADO if comp else sc.MOV_PENDENTE)
        # liga ao pagamento da venda ou da conta, como o original faz
        ligacao = ("PAGTOVENDA", "VENDA_ID", m["venda_sac"]) if m["venda_id"] else ("PAGTOCRP", "CRP_ID", m["titulo_sac"]) if m["titulo_id"] else None
        if ligacao and ligacao[2]:
            pagto = cur.um(f"SELECT FIRST 1 P.ID FROM {ligacao[0]} X JOIN PAGTO P ON P.ID = X.PAGTO_ID WHERE X.{ligacao[1]} = ? AND P.MOVBANCO_ID IS NULL "
                           "AND P.MEIOPAGTO IN (7, 8, 9) ORDER BY P.ID", (ligacao[2],))
            if pagto:
                cur.atualizar("PAGTO", pagto, movbanco_id=mid)
        con.execute("UPDATE movimentos_bancarios SET sac_id = ? WHERE id = ?", (mid, m["id"]))
        n += 1
    return n


# ---------- conferência ----------
_MOVIMENTO = "SELECT PRODUTO_ID, SUM(IIF(SENTIDO = 1, QTD, -QTD)) FROM MOVESTOQUE GROUP BY PRODUTO_ID"


def retrato(cur: Cursor) -> dict[int, tuple[float, float]]:
    """produto -> (estoque, soma de todas as entradas e saídas registradas)."""
    mov = {r[0]: float(r[1] or 0) for r in cur.linhas(_MOVIMENTO)}
    return {i: (float(e), mov.get(i, 0.0)) for i, e in cur.linhas("SELECT ID, ESTOQUE FROM PRODUTO")}


def explicar_estoque_inicial(cur: Cursor, antes: dict) -> int:
    """Produto novo cadastrado já com estoque não tem entrada nenhuma: vira um ajuste, para o movimento de lá fechar com o estoque."""
    faltam = {i: round(e - m, 3) for i, (e, m) in retrato(cur).items() if i not in antes and abs(e - m) > 0.0005}
    usuario = cur.um("SELECT MIN(ID) FROM USUARIO WHERE ATIVO = 1") if faltam else None
    for i, qtd in faltam.items():
        cur.inserir("AJUSTEESTOQUE", dataemissao=date.today(), produto_id=i, qtd=qtd, obs="ESTOQUE INICIAL", usuario_id=usuario)
    return len(faltam)


def conferir(cur: Cursor, con, antes: dict[int, tuple[float, float]]) -> list[str]:
    """Depois de gravar tudo: os totais do original têm que ser os daqui. Devolve as diferenças (vazio = tudo bateu)."""
    erros = []
    agora = retrato(cur)
    # o que o estoque mudou tem que ser igual ao que as vendas, compras, ajustes... gravados explicam
    sem_explicacao = [i for i, (e, m) in agora.items() if abs((e - antes.get(i, (0, 0))[0]) - (m - antes.get(i, (0, 0))[1])) > 0.01]
    if sem_explicacao:
        erros.append(f"{len(sem_explicacao)} produto(s) com estoque diferente do que os movimentos explicam")
    estoque_aqui = float(con.execute("SELECT SUM(ROUND(estoque, 3)) FROM produtos").fetchone()[0] or 0)
    ids = {r[0] for r in con.execute("SELECT sac_id FROM produtos")}
    estoque_la = sum(e for i, (e, _m) in agora.items() if i in ids)
    if abs(estoque_aqui - estoque_la) > 0.05:
        erros.append(f"estoque total: {estoque_aqui:.3f} aqui e {estoque_la:.3f} lá")
    for sentido, tipo, nome in ((1, "receber", "contas a receber"), (2, "pagar", "contas a pagar")):
        aqui = float(con.execute("SELECT COALESCE(SUM(valor - pago), 0) FROM titulos WHERE tipo = ? AND quitado = 0", (tipo,)).fetchone()[0])
        la = float(cur.um("SELECT COALESCE(SUM(VALOR), 0) FROM CRP WHERE SENTIDO = ? AND TIPO <> 3 AND DATABAIXA IS NULL", (sentido,)))
        if abs(aqui - la) > 0.01:
            erros.append(f"{nome} em aberto: {reais(aqui)} aqui e {reais(la)} lá")
    for conta, nome, saldo in con.execute("SELECT id, nome, saldo_inicial FROM contas_bancarias").fetchall():
        aqui = saldo + float(con.execute("SELECT COALESCE(SUM(valor), 0) FROM movimentos_bancarios WHERE conta_id = ?", (conta,)).fetchone()[0])
        la = float(cur.um("SELECT COALESCE(SUM(M.VALOR), 0) FROM MOVBANCO M JOIN CONTABANCO C ON C.ID = M.CONTA_ID WHERE C.NOME = ? AND M.SITUACAO <> 3", (nome[:40],)))
        if abs(aqui - la) > 0.01:
            erros.append(f"saldo da conta {nome}: {reais(aqui)} aqui e {reais(la)} lá")
    # venda por venda, só as que mudaram de lugar agora
    novas = con.execute("SELECT v.sac_id, v.total FROM vendas v JOIN _vendas_novas n ON n.id = v.id").fetchall()
    diferentes = [s for s, total in novas if abs(float(cur.um("SELECT TOTALVENDA FROM VENDA WHERE ID = ?", (s,)) or 0) - total) > 0.011]
    if diferentes:
        erros.append(f"{len(diferentes)} venda(s) com total diferente lá (ex.: {', '.join(map(str, diferentes[:5]))})")
    return erros
