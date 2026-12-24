"""Exporta o que foi feito no OpenSAC para um backup do Tecnobyte SAC (o caminho de volta).

Funciona como "mesclar": parte do MESMO backup que foi importado (o modelo), restaura, grava por cima o que é novo, mudou ou
foi desfeito no OpenSAC e gera um backup novo no formato que o original restaura. Vai tudo que o original sabe guardar:
pessoas, produtos, tabelas e promoções, vendas, contas e recebimentos, cheques, compras, devoluções, perdas/consumo/doações,
ajustes, inventários, orçamentos, banco e configurações. Quem veio do original leva o "sac_id" (o número lá).

Segurança: o modelo e o banco do OpenSAC NÃO são alterados (trabalha em cópias), então dá para exportar quantas vezes quiser.
Se o backup escolhido não for o que foi importado, recusa. No fim confere estoque, contas, banco e total das vendas.

Não vai, porque o original não tem onde guardar: caixas e sangrias, embalagens, listas de pedido, fornecedor do produto,
boletos, usuários e senhas daqui.

Precisa do `gbak` e do servidor Firebird da MESMA versão do original (2.5): o PC que tem o original já tem. Uso:
    python -m opensac_vault.exportar_sac <modelo.bkp> <banco_opensac.db> <novo_backup.bkp>
"""
from __future__ import annotations

import argparse
import contextlib
import os
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
import zipfile
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from opensac_core import pessoas
from opensac_core.db import conectar
from opensac_vault import caixa_sac, pacote_sac
from opensac_vault import exportar_cadastros as cad
from opensac_vault import exportar_movimentos as mov
from opensac_vault import sac_comum as sc
from opensac_vault.firebird import ErroFirebird, _extrair_backup, localizar_gbak
from opensac_vault.importar_sac import (
    _conectar_firebird,
    importar,
    separar_hora,
    tabela_operadora,
)
from opensac_vault.sac_comum import cursor as _cursor
from opensac_vault.sac_comum import tamanhos_texto as _tamanhos_texto

MEIO = {"dinheiro": 1, "cheque": 2, "cheque_pre": 2, "crediario": 4, "pix": 9, "debito": 5, "credito": 5,
        "deposito": 7, "transferencia": 8}  # códigos conferidos nas consultas do próprio original: 7, 8 e 9
CRP_CARTAO = 3   # CRP.TIPO: 1 crediário, 2 cheque, 3 cartão (repasse da operadora)
TIPO_LOJA = 3    # PLANOCARTAO.TIPOPAGTO: crédito loja, o único que vira uma conta por parcela
SITUACAO = {"aberta": 1, "concluida": 4, "estornada": 6}


def _destino(caminho: Path) -> str:
    """Caminho do banco como o gbak/servidor enxergam (OPENSAC_FBHOST = 'localhost/3057' para servidor em outra porta)."""
    host = os.environ.get("OPENSAC_FBHOST")
    return f"{host}:{caminho}" if host else str(caminho)


def _gbak(*args: str) -> None:
    r = subprocess.run([localizar_gbak(), *args, "-user", "SYSDBA", "-password", os.environ.get("OPENSAC_FBSENHA", "masterkey")],
                       capture_output=True, text=True, timeout=7200, check=False)
    if r.returncode != 0:
        linhas = (r.stderr or r.stdout).strip().splitlines()
        uteis = [x for x in linhas if "Exiting before completion" not in x]
        raise ErroFirebird("gbak falhou: " + (" | ".join(uteis[-3:]) if uteis else "sem detalhe"))


def _tamanho_coluna(cur, tabela: str, coluna: str, padrao: int = 200) -> int:
    """Quantos caracteres a coluna de texto aceita no original (para não estourar ao juntar textos)."""
    cur.execute("SELECT F.RDB$CHARACTER_LENGTH FROM RDB$RELATION_FIELDS RF JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME = RF.RDB$FIELD_SOURCE "
                "WHERE RF.RDB$RELATION_NAME = ? AND RF.RDB$FIELD_NAME = ?", (tabela, coluna))
    linha = cur.fetchone()
    return int(linha[0]) if linha and linha[0] else padrao


def obs_com_pagamento(observacoes: str | None, texto_pagto: str, limite: int, hora: str | None = None) -> str | None:
    """Observação da venda + como foi pago ("Pagamento: Pix R$ 60,00 + Dinheiro R$ 40,00"), cortada no tamanho do campo.
    O pagamento vem primeiro quando não cabe tudo: é o que o original não tem como mostrar de outro jeito.
    Com hora, a observação começa com "Hora 14:32:05 | " (o original só guarda a data; a importação entende de volta)."""
    if hora:
        marca = f"Hora {hora}"
        resto = obs_com_pagamento(observacoes, texto_pagto, max(limite - len(marca) - 3, 0))
        return f"{marca} | {resto}" if resto else marca
    obs = (observacoes or "").strip()
    if not texto_pagto:
        return obs[:limite] or None
    pagto = f"Pagamento: {texto_pagto}"
    junto = f"{obs} | {pagto}" if obs else pagto
    if len(junto) <= limite:
        return junto
    return (f"{pagto} | {obs}" if obs else pagto)[:limite]


def _novo_id(cur, gerador: str) -> int:
    cur.execute(f"SELECT NEXT VALUE FOR {gerador} FROM RDB$DATABASE")
    return cur.fetchone()[0]


def _plano_cartao(cur, p: dict):
    """Plano de cartão do original com a mesma instituição, bandeira, tipo e parcelas (None = o pagamento vai sem plano:
    o original aceita e oferece resolver em Contas a receber > Consultas > Cartões sem plano)."""
    if not p.get("administradora") or not p.get("bandeira"):
        return None
    if not hasattr(cur, "planos_cartao"):
        op = tabela_operadora(cur)
        cur.execute("SELECT PC.ID, PC.TIPOPAGTO, PC.QTDPARCELAS, PC.PRAZOINICIAL, PC.INTERVALO, PC.PERCTAXA, I.NOME, I.NOMEUSUAL, B.NOME "
                    f"FROM PLANOCARTAO PC JOIN {op} I ON I.ID = PC.{op}_ID "
                    "JOIN BANDCARTAO B ON B.ID = PC.BANDCARTAO_ID WHERE PC.ATIVO = 1 ORDER BY PC.TIPOPAGTO, PC.ID")
        cur.planos_cartao = cur.fetchall()
    adm, band, n = p["administradora"].strip().upper(), p["bandeira"].strip().upper(), int(p.get("parcelas") or 1)
    tipos = (1,) if p["forma"] == "debito" else (2,) if n == 1 else (TIPO_LOJA, 4)
    for pid, tipo, qtd, prazo, intervalo, taxa, nome, usual, bandeira in cur.planos_cartao:
        if (tipo in tipos and (qtd or 1) == n and (bandeira or "").strip().upper() == band
                and adm in ((nome or "").strip().upper(), (usual or "").strip().upper())):
            return {"id": pid, "tipo": tipo, "parcelas": n, "prazo": int(prazo or 0), "intervalo": int(intervalo or 0),
                    "taxa": Decimal(str(taxa or 0))}
    return None


def parcelas_do_plano(valor: float, plano: dict, dia: date) -> list[tuple[int, date, Decimal]]:
    """(nº, vencimento, valor) do que a operadora repassa, com a conta do original: tira a taxa do total e divide só no
    crédito loja; a diferença de centavos fica na 1ª parcela e vencimento no fim de semana passa para segunda."""
    centavo = Decimal("0.01")
    total = Decimal(str(round(valor, 2)))
    liquido = total - (total * plano["taxa"] / 100).quantize(centavo, ROUND_HALF_UP)
    n = plano["parcelas"] if plano["tipo"] == TIPO_LOJA else 1
    parcela = (liquido / n).quantize(centavo, ROUND_HALF_UP)
    saida = []
    vence = dia + timedelta(days=plano["prazo"])
    for i in range(n):
        util = vence + timedelta(days={5: 2, 6: 1}.get(vence.weekday(), 0))
        saida.append((i + 1, util, liquido - parcela * (n - 1) if i == 0 else parcela))
        vence += timedelta(days=plano["intervalo"])
    return saida


def _pagto_cartao(cur, p: dict, vid: int, dia: date, valor: float, cliente: int | None, estornada: bool) -> None:
    """Pagamento em cartão como o original grava: comprovante, autorização, parcelas e, com plano, o que a operadora repassa."""
    if p.get("data_cartao"):
        dia = date.fromisoformat(p["data_cartao"][:10])
    if not hasattr(cur, "tam_pagto"):
        cur.tam_pagto = _tamanhos_texto(cur, "PAGTO")
    plano = _plano_cartao(cur, p)
    cur.cartoes_sem_plano = getattr(cur, "cartoes_sem_plano", 0) + (plano is None)
    pagto = _novo_id(cur, "SQ_PAGTO_ID")
    dados = {"ID": pagto, "DATAPAGTO": dia, "MEIOPAGTO": MEIO["credito"], "QTDPARCELAS": int(p.get("parcelas") or 1),
             "NUMDOCTO": (p.get("comprovante") or "")[:cur.tam_pagto.get("NUMDOCTO", 20)] or None,
             "NUMAUT": (p.get("autorizacao") or "")[:cur.tam_pagto.get("NUMAUT", 128)] or None,
             "PLANOCARTAO_ID": plano["id"] if plano else None}
    cols = [k for k, x in dados.items() if x is not None]
    cur.execute(f"INSERT INTO PAGTO ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(dados[k] for k in cols))
    cur.execute("INSERT INTO PAGTOVENDA (ID, PAGTO_ID, VENDA_ID, VALOR) VALUES (NEXT VALUE FOR SQ_PAGTOVENDA_ID, ?, ?, ?)",
                (pagto, vid, round(valor, 2)))
    for n, vence, parcela in parcelas_do_plano(valor, plano, dia) if plano else []:
        linha = {"ID": _novo_id(cur, "SQ_CRP_ID"), "PESSOA_ID": cliente, "SENTIDO": 1, "TIPO": CRP_CARTAO, "NUMPARCELA": n,
                 "DATAEMISSAO": dia, "DATAVENCTO": vence, "VALOR": parcela, "PERCJURO": 0, "VALORDESCTO": 0, "CAPITALPAGO": 0,
                 "JUROPAGO": 0, "VENDA_ID": vid, "PAGTO_ID": pagto, "DATABAIXA": date.today() if estornada else None}
        cols = [k for k, x in linha.items() if x is not None]
        cur.execute(f"INSERT INTO CRP ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(linha[k] for k in cols))


def _venda_nova(cur, v, itens, titulos, pessoa, produto, vendedor_orig: int, log: list[str],
                partes: list[dict] | None = None, obs: str | None = None, numero: int | None = None,
                tabela: int | None = None) -> tuple[int, list[tuple[int, int]]]:
    """partes: pagamento dividido (pagamentos_venda). Cada forma vira um pagamento no original; os crediários (de
    um ou mais clientes) vão juntos num pagamento só, porque o original não tem dois crediários na mesma venda.
    obs: observação já com o texto do pagamento."""
    cliente = pessoa.get(v["cliente_id"]) if v["cliente_id"] else None
    situacao = SITUACAO["estornada" if v["estornada"] else "aberta" if (v["orcamento"] or v["pendente"]) else "concluida"]
    vid = numero or _novo_id(cur, "SQ_VENDA_ID")  # o mesmo número que saiu impresso no pedido, quando está livre lá
    extras = [(v[c] if c in v.keys() else 0) or 0 for c in ("frete", "seguro", "despesas")]
    # acréscimo cobrado do cliente no cartão/Pix: o original não tem campo próprio, vai em despesas para o total bater
    extras[2] = round(extras[2] + ((v["taxa"] if "taxa" in v.keys() else 0) or 0), 2)
    cur.execute("INSERT INTO VENDA (ID, VENDEDOR_ID, TABELAPRECO_ID, DATAEMISSAO, OBS, INDCOMPRADOR, AMBIENTE, SITUACAO, "
                "VALORFRETE, VALORSEGURO, VALORDESPESAS) VALUES (?,?,?,?,?,2,1,?,?,?,?)",
                (vid, vendedor_orig, tabela or v["tabela_preco_id"] or 1, date.fromisoformat(v["data"][:10]),
                 obs if obs is not None else v["observacoes"], situacao, *extras))
    if cliente:
        cur.execute("INSERT INTO VENDACLIENTE (ID, VENDA_ID, CLIENTE_ID) VALUES (NEXT VALUE FOR SQ_VENDACLIENTE_ID, ?, ?)", (vid, cliente))
    for i in itens:
        bruto = i["quantidade"] * i["preco_unitario"]
        perc = round((i["desconto"] or 0) / bruto * 100, 4) if bruto else 0
        # custo, comissão, ST e ICMS do dia da venda; o que não foi guardado sai do cadastro do produto
        do_dia = {"PRECOCUSTO": i["custo"], "PERCCOMISSAO": i["comissao"], "ST": (i["situacao_tributaria"] or "")[:1] or None, "ALIQUOTAICMS": i["icms"]}
        guardados = {c: valor for c, valor in do_dia.items() if valor is not None}
        cur.execute(f"INSERT INTO VENDAITEM (ID, VENDA_ID, PRODUTO_ID, QTD, PRECOVENDA, PERCDESCTO, {', '.join(do_dia)}) "
                    f"SELECT NEXT VALUE FOR SQ_VENDAITEM_ID, ?, ID, ?, ?, ?, {', '.join('?' if c in guardados else c for c in do_dia)} "
                    "FROM PRODUTO WHERE ID = ?", (vid, i["quantidade"], i["preco_unitario"], perc, *guardados.values(), produto[i["produto_id"]]))
    if situacao == SITUACAO["aberta"]:
        return vid, []
    forma = v["forma_pagamento"] or "dinheiro"
    if forma == "varias" and partes:
        return vid, _pagamentos_divididos(cur, v, vid, partes, titulos, pessoa, situacao, log)
    if forma in ("debito", "credito"):
        parte = (partes or [{}])[0] | {"forma": forma}
        _pagto_cartao(cur, parte, vid, date.fromisoformat(v["data"][:10]), v["total"], cliente, situacao == SITUACAO["estornada"])
        return vid, []
    valor = v["recebido"] if forma == "dinheiro" and (v["recebido"] or 0) >= v["total"] else v["total"]
    pagto = _novo_id(cur, "SQ_PAGTO_ID")
    parcelas = max(len({t["parcela"] for t in titulos}), 1)  # a conta-resto de um recebimento parcial repete a parcela
    cur.execute("INSERT INTO PAGTO (ID, UUID, DATAPAGTO, MEIOPAGTO, QTDPARCELAS) VALUES (?,?,?,?,?)" if forma == "pix" else
                "INSERT INTO PAGTO (ID, DATAPAGTO, MEIOPAGTO, QTDPARCELAS) VALUES (?,?,?,?)",
                (pagto, *([sc.uuid_curto()] if forma == "pix" else []), date.fromisoformat(v["data"][:10]), MEIO.get(forma, 1), parcelas))
    cur.execute("INSERT INTO PAGTOVENDA (ID, PAGTO_ID, VENDA_ID, VALOR) VALUES (NEXT VALUE FOR SQ_PAGTOVENDA_ID, ?, ?, ?)", (pagto, vid, valor))
    pares = [(t["id"], _crp(cur, t, pessoa, vid, pagto, situacao == SITUACAO["estornada"])) for t in titulos]
    return vid, [(a, b) for a, b in pares if b]


def _pagamentos_divididos(cur, v, vid: int, partes, titulos, pessoa, situacao: int, log: list[str]) -> list[tuple[int, int]]:
    dia = date.fromisoformat(v["data"][:10])
    a_prazo = [p for p in partes if p["forma"] in ("crediario", "cheque_pre")]
    a_vista = [p for p in partes if p["forma"] not in ("crediario", "cheque_pre")]
    pares = []
    for p in a_vista:
        valor = p["recebido"] if p["forma"] == "dinheiro" and (p["recebido"] or 0) >= p["valor"] else p["valor"] + (p["taxa"] or 0)
        if p["forma"] in ("debito", "credito"):
            _pagto_cartao(cur, p, vid, dia, valor, pessoa.get(v["cliente_id"]), situacao == SITUACAO["estornada"])
            continue
        pagto = _novo_id(cur, "SQ_PAGTO_ID")
        cur.execute("INSERT INTO PAGTO (ID, DATAPAGTO, MEIOPAGTO, QTDPARCELAS) VALUES (?,?,?,1)", (pagto, dia, MEIO.get(p["forma"], 1)))
        cur.execute("INSERT INTO PAGTOVENDA (ID, PAGTO_ID, VENDA_ID, VALOR) VALUES (NEXT VALUE FOR SQ_PAGTOVENDA_ID, ?, ?, ?)",
                    (pagto, vid, round(valor, 2)))
    if a_prazo:
        meio = MEIO["crediario"] if any(p["forma"] == "crediario" for p in a_prazo) else MEIO["cheque_pre"]
        if len(a_prazo) > 1:
            log.append(f"venda {vid}: {len(a_prazo)} partes a prazo juntas num pagamento (o original não tem dois crediários)")
        pagto = _novo_id(cur, "SQ_PAGTO_ID")
        cur.execute("INSERT INTO PAGTO (ID, DATAPAGTO, MEIOPAGTO, QTDPARCELAS) VALUES (?,?,?,?)",
                    (pagto, dia, meio, max(len(titulos), 1)))
        cur.execute("INSERT INTO PAGTOVENDA (ID, PAGTO_ID, VENDA_ID, VALOR) VALUES (NEXT VALUE FOR SQ_PAGTOVENDA_ID, ?, ?, ?)",
                    (pagto, vid, round(sum(p["valor"] for p in a_prazo), 2)))
        # cada parcela leva o próprio dono (crediário no nome de outro cliente continua no nome dele lá)
        pares = [(t["id"], _crp(cur, t, pessoa, vid, pagto, situacao == SITUACAO["estornada"])) for t in titulos]
    return [(a, b) for a, b in pares if b]


def _crp(cur, t, pessoa: dict[int, int], venda_orig: int | None, pagto: int | None, baixar_hoje: bool = False) -> int | None:
    dono = pessoa.get(int(t["parte"])) if str(t["parte"]).isdigit() else None  # parte = id do cliente no OpenSAC
    if dono is None:
        return None
    quitado = "quitado" in t.keys() and t["quitado"]
    baixa = sc.dia(t["data_recebimento"]) or (date.today() if baixar_hoje or quitado else None)
    novo = cur.mesmo(t["id"]) or _novo_id(cur, "SQ_CRP_ID")
    if not hasattr(cur, "lim_obs_crp"):
        cur.lim_obs_crp = _tamanho_coluna(cur, "CRP", "OBS", 40)
    obs = (t["observacao"] or "").strip()[:cur.lim_obs_crp] if "observacao" in t.keys() else ""
    cur.execute("INSERT INTO CRP (ID, PESSOA_ID, SENTIDO, TIPO, NUMDOCTO, NUMPARCELA, DATAEMISSAO, DATAVENCTO, VALOR, PERCJURO, DATABAIXA, "
                "VALORDESCTO, CAPITALPAGO, JUROPAGO, VENDA_ID, PAGTO_ID, OBS) VALUES (?,?,1,1,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (novo, dono, t["documento"] or f"{venda_orig or 0}-{t['parcela']}", t["parcela"],
                 date.fromisoformat((t["emissao"] or t["vencimento"])[:10]), date.fromisoformat(t["vencimento"][:10]), t["valor"],
                 t["juro_mensal"] or 0, baixa, t["desconto"] or 0, t["pago"] if baixa else 0, t["juro_recebido"] or 0, venda_orig, pagto,
                 obs or None))
    return novo


class _Vendedores:
    """Vendedor daqui -> pessoa no original; sem vendedor (ou sem ligação), o primeiro vendedor de lá."""

    def __init__(self, cur, con, por_pessoa: dict[int, int]):
        self.padrao = cur.um("SELECT FIRST 1 ID FROM PESSOA WHERE VENDEDOR = 1 ORDER BY ID")
        self.mapa = {r["id"]: por_pessoa.get(r["pessoa_id"]) for r in con.execute("SELECT id, pessoa_id FROM vendedores")}

    def __call__(self, vendedor_id) -> int:
        return self.mapa.get(vendedor_id) or self.padrao


def _obs_da_venda(con, v, limite: int) -> str | None:
    """Cortada no tamanho do campo do original (no OpenSAC pode ser maior, se o limite estiver desligado)."""
    from opensac_core.servicos import texto_pagamento
    dividida = v["forma_pagamento"] == "varias" and not v["orcamento"]
    marca = f"{sc.ESTORNADA} - " if v["estornada"] else ""  # lá ela aparece como cancelada: a observação diz que foi estorno
    obs = obs_com_pagamento(v["observacoes"], texto_pagamento(con, v["id"]) if dividida else "", limite - len(marca), v["hora"])
    return sc.marcar_estorno(obs, limite) if marca else obs


def _vendas_novas(cur, con, pessoa, produto, vendedor, tabelas, log: list[str], numeros: dict[int, int]) -> int:
    """Vendas feitas aqui. Orçamento não entra (vai como PREVENDA) nem venda não concluída que já virou outra."""
    from opensac_core.servicos import pagamentos_da_venda
    limite_obs = _tamanho_coluna(cur, "VENDA", "OBS")
    maior_la = 0
    if not cur.vivo:
        maior_la = cur.um("SELECT MAX(ID) FROM VENDA") or 0
        maior = max(maior_la, con.execute("SELECT COALESCE(MAX(id), 0) FROM vendas").fetchone()[0])
        cur.execute(f"SET GENERATOR SQ_VENDA_ID TO {int(maior)}")  # a próxima venda de lá continua depois da última daqui
    con.execute("CREATE TEMP TABLE _vendas_novas (id INTEGER PRIMARY KEY)")
    vendas = con.execute("SELECT * FROM vendas WHERE sac_id IS NULL AND (orcamento = 0 OR (pendente = 1 AND convertido_em IS NULL AND estornada = 0)) "
                         "ORDER BY id").fetchall()
    for v in vendas:
        itens = con.execute("SELECT * FROM itens_venda WHERE venda_id = ? ORDER BY id", (v["id"],)).fetchall()
        titulos = con.execute("SELECT * FROM titulos WHERE tipo = 'receber' AND origem_id = ? AND sac_id IS NULL ORDER BY id", (v["id"],)).fetchall()
        com_partes = not v["orcamento"] and v["forma_pagamento"] in ("varias", "debito", "credito")
        partes = pagamentos_da_venda(con, v["id"]) if com_partes else None
        vid, pares = _venda_nova(cur, v, itens, titulos, pessoa, produto, vendedor(v["vendedor_id"]), log, partes, _obs_da_venda(con, v, limite_obs),
                                 numeros.get(v["id"]) or (v["id"] if v["id"] > maior_la else None), tabelas.get(v["tabela_preco_id"]))
        con.execute("UPDATE vendas SET sac_id = ? WHERE id = ?", (vid, v["id"]))
        con.execute("INSERT INTO _vendas_novas VALUES (?)", (v["id"],))
        con.executemany("UPDATE titulos SET sac_id = ? WHERE id = ?", [(crp, tid) for tid, crp in pares])
    if n := getattr(cur, "cartoes_sem_plano", 0):
        log.append(f"{n} pagamento(s) em cartão foram sem plano, porque o original não tem plano dessa bandeira: lá, resolva em "
                   "Contas a receber > Consultas > Cartões sem plano (sem isso ele não separa débito de crédito)")
    _marcar_importadas(cur, con)
    return len(vendas)


def _abertas_concluidas(fb, cur, con) -> dict[int, int]:
    """Venda que estava aberta no original e foi concluída aqui: a aberta sai de lá e a concluída entra com o mesmo número."""
    abertas = {i for i, in cur.linhas(f"SELECT ID FROM VENDA WHERE SITUACAO = ?{cur.so('VENDA', liga='AND')}", (SITUACAO["aberta"],))}
    r = {}
    for v in con.execute("SELECT id, sac_id FROM vendas WHERE sac_id IS NOT NULL AND orcamento = 0").fetchall() if abertas else ():
        if v["sac_id"] not in abertas:
            continue
        _apagar_venda_aberta(fb, cur, v["sac_id"])
        con.execute("UPDATE vendas SET sac_id = NULL WHERE id = ?", (v["id"],))
        # se lá alguma coisa segurou a venda aberta (ela fica estornada), a concluída vai com número novo
        r[v["id"]] = None if cur.um("SELECT ID FROM VENDA WHERE ID = ?", (v["sac_id"],)) else v["sac_id"]
    return r


def _marcar_importadas(cur, con) -> None:
    """Pedidos do OpenSAC Portátil: aparecem também em “Vendas importadas” do original (IMPORTACAO / IMPORTACAOVENDA)."""
    novas = con.execute("SELECT i.*, v.sac_id FROM vendas_importadas i JOIN vendas v ON v.id = i.venda_id WHERE v.sac_id IS NOT NULL").fetchall()
    if not novas or not sc.tem(cur, "IMPORTACAOVENDA", "UUID"):
        return
    la = {v for v, in cur.linhas("SELECT VENDA_ID FROM IMPORTACAOVENDA")}
    lote = None
    for n in novas:
        if n["sac_id"] in la:
            continue
        codigo = n["uuid"] if len(n["uuid"]) == 36 else str(uuid.uuid5(uuid.NAMESPACE_OID, n["uuid"]))
        if lote is None:  # o original só aceita uma importação por segundo: os pedidos gravados no mesmo segundo ficam na mesma
            quando = datetime.now().replace(microsecond=0)
            lote = cur.um("SELECT MAX(ID) FROM IMPORTACAO WHERE DATAIMP = ? AND HORAIMP = ? AND SISTEMA = 'Vendor'", (quando.date(), quando.time()))
            lote = lote or cur.inserir("IMPORTACAO", dataimp=quando.date(), horaimp=quando.time(), sistema="Vendor")
        cur.inserir("IMPORTACAOVENDA", importacao_id=lote, venda_id=n["sac_id"],
                    codigo=int(n["pedido"]) if str(n["pedido"]).isdigit() else n["venda_id"], uuid=codigo)


def _apagar_venda_aberta(fb, cur, vid: int) -> None:
    for (pagto,) in cur.linhas("SELECT PAGTO_ID FROM PAGTOVENDA WHERE VENDA_ID = ?", (vid,)):
        cur.execute("DELETE FROM CRP WHERE PAGTO_ID = ?", (pagto,))
        cur.execute("DELETE FROM PAGTO WHERE ID = ?", (pagto,))
    if not sc.tentar(fb, cur, "DELETE FROM VENDA WHERE ID = ?", (vid,)):
        cur.execute("UPDATE VENDA SET SITUACAO = 6 WHERE ID = ?", (vid,))


def _vendas_do_original(fb, cur, con, pessoa, produto, vendedor, origem: dict) -> dict:
    """O que mudou nas vendas que vieram de lá: estorno, observação, cliente, vendedor e as que estavam abertas."""
    r = {"vendas_estornadas": 0, "vendas_alteradas": 0, "vendas_abertas_fechadas": 0}
    la = {i: (s, _texto(o), v) for i, s, o, v in cur.linhas(f"SELECT ID, SITUACAO, OBS, VENDEDOR_ID FROM VENDA{cur.so('VENDA')}")}
    clientes = dict(cur.linhas(f"SELECT VENDA_ID, CLIENTE_ID FROM VENDACLIENTE{cur.so('VENDA', 'VENDA_ID')}"))
    limite = _tamanho_coluna(cur, "VENDA", "OBS")
    novas = {n[0] for n in con.execute("SELECT id FROM _vendas_novas")}
    vistas = set()
    for v in con.execute("SELECT id, sac_id, estornada, orcamento, pendente, convertido_em, observacoes, hora, vendedor_id, cliente_id, forma_pagamento FROM vendas "
                         "WHERE sac_id IS NOT NULL"):
        sid = v["sac_id"]
        vistas.add(sid)  # antes de pular as novas: senão a venda aberta feita aqui seria apagada como descartada
        if v["id"] in novas or sid not in la:
            continue
        situacao, obs_la, vend_la = la[sid]
        if situacao == SITUACAO["aberta"]:
            if v["convertido_em"] or not v["orcamento"]:  # concluída aqui: a venda nova já foi, esta não pode ficar aberta lá
                _apagar_venda_aberta(fb, cur, sid)
                r["vendas_abertas_fechadas"] += 1
                continue
            r["vendas_alteradas"] += _itens_da_aberta(cur, con, v["id"], sid, produto)
        elif v["estornada"] and situacao in (4, 5):
            cur.execute("UPDATE VENDA SET SITUACAO = 6 WHERE ID = ?", (sid,))
            cur.execute("UPDATE CRP SET DATABAIXA = CURRENT_DATE WHERE VENDA_ID = ? AND DATABAIXA IS NULL", (sid,))
            r["vendas_estornadas"] += 1
        muda = {}
        marcada, sem_marca = sc.tirar_estorno(obs_la)
        hora, texto = separar_hora(sem_marca)
        # igual ao que o próprio OpenSAC tinha mandado (cortado ou com “Pagamento: ...” junto): não mexe
        if cur.vivo and v["hora"] and not hora:  # a hora é gravada logo depois da venda
            sem_marca = muda["obs"] = _obs_da_venda(con, v, limite)
        elif (v["observacoes"] or None) != texto and obs_la != _obs_da_venda(con, v, limite):
            sem_marca = obs_com_pagamento(v["observacoes"], "", limite, hora)
            muda["obs"] = sem_marca
        if marcada or (v["estornada"] and situacao in (4, 5)):
            muda["obs"] = sc.marcar_estorno(sem_marca, limite)
            if muda["obs"] == obs_la:
                del muda["obs"]
        if v["vendedor_id"] and vendedor(v["vendedor_id"]) != vend_la:
            muda["vendedor_id"] = vendedor(v["vendedor_id"])
        cur.atualizar("VENDA", sid, **muda)
        dono = pessoa.get(v["cliente_id"])
        if dono and dono != clientes.get(sid):
            cur.execute("UPDATE VENDACLIENTE SET CLIENTE_ID = ? WHERE VENDA_ID = ?", (dono, sid))
            if not cur.rowcount:
                cur.inserir("VENDACLIENTE", venda_id=sid, cliente_id=dono)
            muda["cliente"] = dono
        r["vendas_alteradas"] += bool(muda)
    if origem["vendas"] and not origem["desde"]:  # venda aberta descartada aqui
        for sid, (situacao, _o, _v) in la.items():
            if situacao == SITUACAO["aberta"] and sid not in vistas:
                _apagar_venda_aberta(fb, cur, sid)
                r["vendas_abertas_fechadas"] += 1
    return r


def _texto(v) -> str | None:
    return (v or "").strip() or None


def _itens_da_aberta(cur, con, venda_id: int, sid: int, produto) -> int:
    """Venda ainda aberta nos dois lados: se os itens mudaram aqui, regrava lá. Devolve 1 se mexeu."""
    def linha(p, q, preco, desc):
        return p, round(float(q), 3), round(float(preco), 4), round(float(desc or 0), 2)
    la = [linha(*x) for x in cur.linhas("SELECT PRODUTO_ID, QTD, PRECOVENDA, TOTALDESCTO FROM VENDAITEM WHERE VENDA_ID = ? ORDER BY ID", (sid,))]
    itens = con.execute("SELECT i.*, p.custo custo_hoje, p.comissao comissao_hoje FROM itens_venda i JOIN produtos p ON p.id = i.produto_id "
                        "WHERE i.venda_id = ? ORDER BY i.id", (venda_id,)).fetchall()
    if [linha(produto[i["produto_id"]], i["quantidade"], i["preco_unitario"], i["desconto"]) for i in itens] == la:
        return 0
    cur.execute("DELETE FROM VENDAITEM WHERE VENDA_ID = ?", (sid,))
    for i in itens:
        bruto = i["quantidade"] * i["preco_unitario"]
        cur.inserir("VENDAITEM", venda_id=sid, produto_id=produto[i["produto_id"]], qtd=float(i["quantidade"]), precovenda=float(i["preco_unitario"]),
                    precocusto=float(i["custo"] if i["custo"] is not None else i["custo_hoje"]),
                    perccomissao=float(i["comissao"] if i["comissao"] is not None else i["comissao_hoje"]),
                    percdescto=round((i["desconto"] or 0) / bruto * 100, 4) if bruto else 0.0)
    return 1


def _cartoes_recebidos(cur, con) -> None:
    """Cartão que a operadora já pagou aqui: dá baixa lá quando a venda inteira foi recebida."""
    for v in con.execute("SELECT v.sac_id, MAX(r.recebido_em) dia FROM recebiveis_cartao r JOIN vendas v ON v.id = r.venda_id "
                         "WHERE r.forma <> 'pix' AND v.sac_id > 0 AND v.estornada = 0 "
                         "GROUP BY v.id HAVING COUNT(*) = COUNT(r.recebido_em)").fetchall():
        cur.execute("UPDATE CRP SET DATABAIXA = ?, CAPITALPAGO = VALOR WHERE VENDA_ID = ? AND TIPO = ? AND SENTIDO = 1 AND DATABAIXA IS NULL",
                    (date.fromisoformat(v["dia"][:10]), v["sac_id"], CRP_CARTAO))
    if getattr(cur, "vivo", False):  # "Desfazer recebimento": a venda de que nada mais consta como recebido volta a aberta lá
        for (sac,) in con.execute("SELECT v.sac_id FROM recebiveis_cartao r JOIN vendas v ON v.id = r.venda_id WHERE r.forma <> 'pix' AND v.sac_id > 0 "
                                  "AND v.estornada = 0 GROUP BY v.id HAVING COUNT(r.recebido_em) = 0").fetchall():
            cur.execute("UPDATE CRP SET DATABAIXA = NULL, CAPITALPAGO = 0 WHERE VENDA_ID = ? AND TIPO = ? AND SENTIDO = 1 AND DATABAIXA IS NOT NULL", (sac, CRP_CARTAO))


def _cheques(fb, con: sqlite3.Connection, log: list[str], cur=None) -> tuple[int, int]:
    """Cheques recebidos novos no OpenSAC vão para CHEQUERECEBIDO; compensados depois dão baixa lá também.
    Cheque que já existe lá (importado antes de o OpenSAC guardar o número do original) não é duplicado."""
    cur = cur or _cursor(fb)
    tam = _tamanhos_texto(cur, "CHEQUERECEBIDO")

    def txt(valor, coluna):
        return str(valor or "")[:tam.get(coluna, 50)]
    vendas = dict(con.execute("SELECT id, sac_id FROM vendas WHERE sac_id > 0").fetchall())
    novos = 0
    for c in con.execute("SELECT * FROM cheques WHERE sac_id IS NULL ORDER BY id").fetchall():
        chave = (txt(c["banco"], "BANCO"), txt(c["agencia"], "AGENCIA"), txt(c["conta"], "CONTA"), txt(c["numero"], "NUMERO"))
        cur.execute("SELECT FIRST 1 ID FROM CHEQUERECEBIDO WHERE BANCO = ? AND AGENCIA = ? AND CONTA = ? AND NUMERO = ? AND VALOR = ?",
                    (*chave, c["valor"]))
        achado = cur.fetchone()
        if achado:
            con.execute("UPDATE cheques SET sac_id = ? WHERE id = ?", (achado[0], c["id"]))
            continue
        baixa = c["data_baixa"] if c["situacao"] == "compensado" and c["data_baixa"] else None
        dados = {"ID": (cur.mesmo(c["id"]) if hasattr(cur, "mesmo") else None) or _novo_id(cur, "SQ_CHEQUERECEBIDO_ID"), "BANCO": chave[0], "AGENCIA": chave[1], "CONTA": chave[2],
                 "NUMERO": chave[3], "DATAEMISSAO": date.fromisoformat(c["emissao"][:10]),
                 "DATAVENCTO": date.fromisoformat(c["bom_para"][:10]), "VALOR": c["valor"],
                 "CPF_CNPJ": txt(c["documento"], "CPF_CNPJ"), "NOME": txt(c["emitente"], "NOME"),
                 "OBS": txt(c["observacoes"], "OBS") or None, "TOTALRECDO": c["valor"] if baixa else 0,
                 "DATABAIXA": date.fromisoformat(baixa[:10]) if baixa else None, "VENDA_ID": vendas.get(c["venda_id"])}
        cols = [k for k, v in dados.items() if v is not None]  # nulo fica de fora (o driver recusa NULL em CHAR no 2.5)
        cur.execute(f"INSERT INTO CHEQUERECEBIDO ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [dados[k] for k in cols])
        con.execute("UPDATE cheques SET sac_id = ? WHERE id = ?", (dados["ID"], c["id"]))
        novos += 1
    baixados = 0
    for c in con.execute("SELECT sac_id, data_baixa, valor FROM cheques WHERE sac_id > 0 AND situacao = 'compensado' "
                         "AND data_baixa IS NOT NULL").fetchall():
        cur.execute("UPDATE CHEQUERECEBIDO SET DATABAIXA = ?, TOTALRECDO = ? WHERE ID = ? AND DATABAIXA IS NULL",
                    (date.fromisoformat(c["data_baixa"][:10]), c["valor"], c["sac_id"]))
        baixados += max(cur.rowcount, 0)
    for (sac,) in con.execute("SELECT sac_id FROM cheques WHERE sac_id > 0 AND situacao <> 'compensado'").fetchall():  # a baixa foi estornada aqui
        cur.execute("UPDATE CHEQUERECEBIDO SET DATABAIXA = NULL, TOTALRECDO = 0 WHERE ID = ? AND DATABAIXA IS NOT NULL", (sac,))
    if getattr(cur, "vivo", False):  # excluído aqui agora
        vivos = {r[0] for r in con.execute("SELECT sac_id FROM cheques WHERE sac_id > 0")}
        for (sac,) in cur.linhas(f"SELECT ID FROM CHEQUERECEBIDO{cur.so('CHEQUERECEBIDO')}"):
            if sac not in vivos:
                cur.execute("DELETE FROM CHEQUERECEBIDO WHERE ID = ?", (sac,))
    if novos:
        log.append(f"{novos} cheque(s) recebido(s) novo(s) enviado(s) para o original")
    return novos, baixados


def _copia_do_banco(banco: Path, pasta: Path) -> sqlite3.Connection:
    """Cópia fiel, mesmo com o servidor aberto. Tudo que a exportação marca fica só nela: exportar de novo dá o mesmo resultado."""
    destino = pasta / "opensac_copia.db"
    with contextlib.closing(sqlite3.connect(f"file:{Path(banco).resolve()}?mode=ro", uri=True)) as de, contextlib.closing(sqlite3.connect(destino)) as para:
        de.backup(para)
    con = conectar(str(destino))
    pessoas.importar(con)  # cliente ou fornecedor sem ficha em Pessoas ganha uma, para as contas dele terem dono lá
    con.commit()
    return con


SALDO_SERVICO = 999.0


def abastecer_servicos(con) -> int:
    """Serviço não tem estoque, mas lá todo produto tem: sem saldo, ele ficaria negativo e a venda seria recusada.
    Só na cópia que vai para lá, o serviço com pouco saldo ganha um ajuste de estoque até SALDO_SERVICO."""
    baixos = con.execute("SELECT id, estoque FROM produtos WHERE servico = 1 AND estoque < ?", (SALDO_SERVICO / 2,)).fetchall()
    con.executemany("INSERT INTO ajustes_estoque (produto_id, antes, depois, motivo) VALUES (?, ?, ?, 'SERVICO: NAO CONTROLA ESTOQUE')", [(i, e, SALDO_SERVICO) for i, e in baixos])
    con.executemany("UPDATE produtos SET estoque = ? WHERE id = ?", [(SALDO_SERVICO, i) for i, _e in baixos])
    return len(baixos)


def _mesclar(fb, con, base, progresso, log: list[str]) -> dict:
    """Grava no banco do original (já restaurado) tudo que o OpenSAC tem de novo, na ordem das dependências."""
    cur = _cursor(fb)
    origem = sc.conferir_marca(con, fb, log)
    abastecer_servicos(con)
    progresso("anotando como está o original...")
    antes = mov.retrato(cur)
    progresso("pessoas e produtos...")
    por_pessoa, r = cad.exportar_pessoas(cur, con, base, log)
    pessoa = {x["id"]: por_pessoa.get(x["pessoa_id"]) for x in con.execute("SELECT id, pessoa_id FROM clientes")}
    produto, r2 = cad.exportar_produtos(fb, cur, con, base, log)
    r |= r2
    r["vinculos"] = cad.exportar_vinculos(cur, con, por_pessoa, produto, log)
    tabelas = cad.exportar_tabelas(cur, con, base, produto)
    r["promocoes"] = cad.exportar_promocoes(cur, con, produto, tabelas)
    vendedor = _Vendedores(cur, con, por_pessoa)
    progresso("vendas...")
    numeros = _abertas_concluidas(fb, cur, con)
    r["vendas_novas"] = _vendas_novas(cur, con, pessoa, produto, vendedor, tabelas, log, numeros)
    r |= _vendas_do_original(fb, cur, con, pessoa, produto, vendedor, origem)
    r["vendas_abertas_fechadas"] += len(numeros)
    r["orcamentos"] = mov.exportar_orcamentos(cur, con, pessoa, vendedor, produto, tabelas)
    progresso("compras, contas e cheques...")
    compras, r["compras"] = mov.exportar_compras(fb, cur, con, por_pessoa, produto, MEIO, log)
    r |= mov.exportar_contas(fb, cur, con, por_pessoa, compras, origem, MEIO, log)
    _cartoes_recebidos(cur, con)
    r["cheques_novos"], r["cheques_baixados"] = _cheques(fb, con, log, cur)
    progresso("devoluções, saídas, ajustes, inventários e banco...")
    r["devolucoes"] = mov.exportar_devolucoes(cur, con, produto, log)
    r["saidas"] = mov.exportar_saidas(cur, con, produto)
    r["ajustes"] = mov.exportar_ajustes(cur, con, produto)
    r["inventarios"] = mov.exportar_inventarios(cur, con, produto, log)
    r["conferencias"] = mov.exportar_conferencias(cur, con, produto, compras)
    r["banco"] = mov.exportar_banco(cur, con, base, compras, log)
    r["caixas"] = caixa_sac.exportar_caixas(cur, con)
    r["configuracoes"] = cad.exportar_configuracoes(cur, con, base)
    r["pessoas_apagadas"] = cad.excluir_pessoas_removidas(fb, cur, con, base, log)
    r["estoques"] = cad.gravar_estoque(cur, con, produto)  # por último: os ajustes mexem no estoque sozinhos
    if iniciais := mov.explicar_estoque_inicial(cur, antes):
        log.append(f"{iniciais} produto(s) novo(s) já nasceram com estoque: lá vai como ajuste de estoque inicial")
        cad.gravar_estoque(cur, con, produto)
    progresso("listas de pedido, histórico e o que só o OpenSAC tem...")
    r |= pacote_sac.exportar(cur, con, produto, vendedor)
    if cur.cortados:
        log.append(f"{sum(cur.cortados.values())} texto(s) maiores que o campo do original foram cortados lá (inteiros só no OpenSAC): "
                   + ", ".join(sorted(cur.cortados)))
    progresso("conferindo...")
    r["diferencas"] = mov.conferir(cur, con, antes)
    return r


def exportar(modelo: Path, banco: Path, destino: Path, progresso=print) -> dict:
    """Gera `destino` (.bkp) = modelo + o que o OpenSAC tem de novo. Devolve o resumo; `diferencas` vazio = tudo conferiu."""
    destino = Path(destino)
    if destino.exists():
        raise ErroFirebird(f"o arquivo de destino já existe e não será sobrescrito: {destino}")
    log: list[str] = []
    with tempfile.TemporaryDirectory() as pasta:
        pasta = Path(pasta)
        fdb = pasta / "trabalho.fdb"
        if Path(modelo).suffix.lower() == ".fdb":  # banco já restaurado: trabalha numa cópia
            shutil.copyfile(modelo, fdb)
        else:
            progresso("restaurando o modelo...")
            _gbak("-c", str(_extrair_backup(Path(modelo), pasta)), _destino(fdb))
        con = _copia_do_banco(Path(banco), pasta)
        progresso("lendo os cadastros do modelo para comparar...")
        importar(fdb, pasta / "base.db", vendas=False, progresso=lambda _t: None, so_cadastros=True)
        base = conectar(str(pasta / "base.db"))
        fb = _conectar_firebird(fdb)
        try:
            resumo = _mesclar(fb, con, base, progresso, log)
            fb.commit()
        except Exception:
            fb.rollback()
            raise
        finally:
            with contextlib.suppress(Exception):
                fb.close()
            base.close()
            con.close()
        progresso("gerando o backup...")
        novo_fbk = pasta / "copia.fbk"
        _gbak("-b", _destino(fdb), str(novo_fbk))
        parcial = destino.with_name(destino.name + ".parcial")
        try:
            with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(novo_fbk, "copia.fbk")
            parcial.rename(destino)  # só aparece com o nome certo quando está inteiro
        finally:
            parcial.unlink(missing_ok=True)
    return {**resumo, "avisos": log}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("modelo", type=Path, help="último backup do original (.bkp/.fbk)")
    ap.add_argument("banco", type=Path, help="banco do OpenSAC")
    ap.add_argument("destino", type=Path, help="novo backup a gerar (.bkp)")
    a = ap.parse_args()
    r = exportar(a.modelo, a.banco, a.destino)
    print(r)


if __name__ == "__main__":
    main()
