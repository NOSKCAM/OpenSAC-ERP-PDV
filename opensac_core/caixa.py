"""Abertura e fechamento de caixa.

Cada computador que vende usa um número de caixa. Abrir: troco inicial. Durante o dia: sangria (tira dinheiro da
gaveta) e suprimento (põe troco). As vendas e os recebimentos de contas feitos com o caixa aberto ficam ligados a ele.
Fechar: o sistema calcula o esperado em cada forma, quem fecha informa o contado, e fica guardada a diferença.
Crediário e cheque pré-datado aparecem só para informação: não entram na gaveta.
"""
from __future__ import annotations

import json
from datetime import datetime

from opensac_core import configuracao, tecnobyte
from opensac_core.dinheiro import reais
from opensac_core.servicos import FORMAS_PAGAMENTO, ErroNegocio

CONFERIR = ("dinheiro", "pix", "debito", "credito", "cheque")  # formas que se contam no fechamento
A_PRAZO = ("crediario", "cheque_pre")


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _valor(v, nome="valor") -> float:
    try:
        v = round(float(v), 2)
    except (TypeError, ValueError):
        raise ErroNegocio(f"{nome} inválido") from None
    if v < 0:
        raise ErroNegocio(f"{nome} não pode ser negativo")
    return v


def aberto(con, numero: int = 1) -> dict | None:
    c = con.execute("SELECT * FROM caixas WHERE numero = ? AND fechado_em IS NULL ORDER BY id DESC LIMIT 1",
                    (int(numero),)).fetchone()
    return dict(c) if c else None


def obter(con, caixa_id: int) -> dict:
    c = con.execute("SELECT * FROM caixas WHERE id = ?", (int(caixa_id),)).fetchone()
    if c is None:
        raise ErroNegocio(f"o caixa {caixa_id} não existe")
    return dict(c)


def abrir(con, numero: int = 1, troco_inicial=0, usuario: str = "") -> int:
    numero = int(numero)
    if not 1 <= numero <= 99:
        raise ErroNegocio("número do caixa entre 1 e 99")
    atual = aberto(con, numero)
    if atual:
        raise ErroNegocio(f"o caixa {numero} já está aberto desde {atual['aberto_em'].replace('T', ' ')}")
    novo = con.execute("INSERT INTO caixas (numero, aberto_em, aberto_por, troco_inicial) VALUES (?, ?, ?, ?)",
                       (numero, _agora(), usuario or None, _valor(troco_inicial, "troco inicial"))).lastrowid
    if configuracao.obter(con, "tecnobyte_ativo") == "1":  # as vendas feitas no Tecnobyte a partir de agora entram neste caixa
        tecnobyte.ao_abrir_caixa(con, novo)
    con.commit()
    return novo


def _exigir_aberto(con, caixa_id: int) -> dict:
    c = obter(con, caixa_id)
    if c["fechado_em"]:
        raise ErroNegocio(f"o caixa {c['numero']} (nº {caixa_id}) já foi fechado")
    return c


def movimentar(con, caixa_id: int, tipo: str, valor, motivo: str = "", usuario: str = "", gravar: bool = True) -> int:
    """Sangria (tira dinheiro) ou suprimento (põe troco). Sangria não passa do dinheiro que deve haver na gaveta."""
    if tipo not in ("sangria", "suprimento"):
        raise ErroNegocio("tipo deve ser sangria ou suprimento")
    _exigir_aberto(con, caixa_id)
    valor = _valor(valor)
    if valor <= 0:
        raise ErroNegocio("o valor precisa ser maior que zero")
    if tipo == "sangria":
        gaveta = resumo(con, caixa_id)["esperado"]["dinheiro"]
        if valor > gaveta + 0.005:
            raise ErroNegocio(f"sangria maior que o dinheiro do caixa ({reais(gaveta)})")
    novo = con.execute("INSERT INTO caixa_movimentos (caixa_id, tipo, valor, motivo, usuario, quando) VALUES (?, ?, ?, ?, ?, ?)",
                       (caixa_id, tipo, valor, (motivo or "").strip()[:500] or None, usuario or None, _agora())).lastrowid
    if gravar:  # gravar=False: faz parte de outra operação (ex.: devolução), que grava tudo junto
        con.commit()
    return novo


def resumo(con, caixa_id: int) -> dict:
    """Tudo o que passou pelo caixa e o esperado em cada forma."""
    c = obter(con, caixa_id)
    vendas = {r["forma"]: round(r["total"], 2) for r in con.execute(
        "SELECT g.forma, SUM(g.total) total FROM v_pagamentos g JOIN vendas v ON v.id = g.venda_id "
        "WHERE v.caixa_id = ? AND g.orcamento = 0 AND g.estornada = 0 GROUP BY g.forma", (caixa_id,))}
    qtd, estornadas = con.execute("SELECT COUNT(CASE WHEN estornada = 0 THEN 1 END), COUNT(CASE WHEN estornada = 1 THEN 1 END) "
                                  "FROM vendas WHERE caixa_id = ? AND orcamento = 0", (caixa_id,)).fetchone()
    recebido = {r["forma"]: round(r["total"], 2) for r in con.execute(
        "SELECT COALESCE(forma_recebimento, 'dinheiro') forma, SUM(total_recebido) total FROM titulos "
        "WHERE caixa_id = ? AND tipo = 'receber' GROUP BY 1", (caixa_id,))}
    pago = {r["forma"]: round(r["total"], 2) for r in con.execute(
        "SELECT COALESCE(forma_recebimento, 'dinheiro') forma, SUM(total_recebido) total FROM titulos "
        "WHERE caixa_id = ? AND tipo = 'pagar' GROUP BY 1", (caixa_id,))}
    movs = [dict(m) for m in con.execute("SELECT * FROM caixa_movimentos WHERE caixa_id = ? ORDER BY id", (caixa_id,))]
    sangrias = round(sum(m["valor"] for m in movs if m["tipo"] == "sangria"), 2)
    suprimentos = round(sum(m["valor"] for m in movs if m["tipo"] == "suprimento"), 2)
    de_la = tecnobyte.do_caixa(con, c)
    if de_la:  # soma o que foi vendido, recebido e pago no Tecnobyte com este caixa aberto
        qtd += de_la["quantidade"]
        for aqui, la in ((vendas, "vendas"), (recebido, "recebido"), (pago, "pago")):
            for f, v in de_la[la].items():
                aqui[f] = round(aqui.get(f, 0) + v, 2)
    esperado = {}
    for f in CONFERIR:
        esperado[f] = round(vendas.get(f, 0) + recebido.get(f, 0) - pago.get(f, 0), 2)
    esperado["dinheiro"] = round(esperado["dinheiro"] + c["troco_inicial"] + suprimentos - sangrias, 2)
    if c["fechado_em"] and not qtd and not estornadas and c["esperado"]:  # veio do Tecnobyte: as vendas não dizem de que caixa são
        esperado = {**esperado, **json.loads(c["esperado"])}
    linhas = []
    for f in CONFERIR + A_PRAZO:
        if f in A_PRAZO and not vendas.get(f):
            continue
        linhas.append({"forma": f, "nome": FORMAS_PAGAMENTO[f], "vendas": vendas.get(f, 0.0), "recebido": recebido.get(f, 0.0),
                       "pago": pago.get(f, 0.0), "esperado": esperado.get(f), "conferir": f in CONFERIR})
    return {"caixa": c, "linhas": linhas, "esperado": esperado, "movimentos": movs, "sangrias": sangrias,
            "suprimentos": suprimentos, "vendas": qtd, "estornadas": estornadas,
            "total_vendido": round(sum(vendas.values()), 2), "a_prazo": round(sum(vendas.get(f, 0) for f in A_PRAZO), 2),
            "tecnobyte": de_la and {"vendas": de_la["quantidade"], "total": round(sum(de_la["vendas"].values()), 2),
                                    "lido_em": de_la["lido_em"], "aviso": de_la["aviso"]}}


def fechar(con, caixa_id: int, contado: dict, usuario: str = "", observacoes: str = "") -> dict:
    """Guarda esperado × contado de cada forma. Forma não informada conta como o esperado (não gera diferença)."""
    _exigir_aberto(con, caixa_id)
    r = resumo(con, caixa_id)
    conferido = {}
    for f in CONFERIR:
        v = (contado or {}).get(f)
        conferido[f] = r["esperado"][f] if v in (None, "") else _valor(v, f"valor contado em {FORMAS_PAGAMENTO[f]}")
    diferenca = round(sum(conferido[f] - r["esperado"][f] for f in CONFERIR), 2)
    con.execute("UPDATE caixas SET fechado_em = ?, fechado_por = ?, esperado = ?, contado = ?, diferenca = ?, observacoes = ? "
                "WHERE id = ?", (_agora(), usuario or None, json.dumps(r["esperado"]), json.dumps(conferido), diferenca,
                                 (observacoes or "").strip()[:200] or None, caixa_id))
    con.commit()
    r = resumo(con, caixa_id)
    r["contado"], r["diferenca"] = conferido, diferenca
    return r


def listar(con, numero: int | None = None, limite: int = -1) -> list[dict]:
    sql, args = "SELECT * FROM caixas", []
    if numero:
        sql += " WHERE numero = ?"; args.append(int(numero))
    sql += " ORDER BY id DESC LIMIT ?"; args.append(int(limite))
    return [dict(c) for c in con.execute(sql, args)]


def exigir_para_vender(con, caixa_id) -> int | None:
    """Com "só vender com o caixa aberto" ligado, recusa venda sem caixa aberto. Devolve o caixa (ou None)."""
    if caixa_id not in (None, ""):
        _exigir_aberto(con, int(caixa_id))
        return int(caixa_id)
    if configuracao.obter(con, "caixa_obrigatorio") == "1":
        raise ErroNegocio("abra o caixa antes de vender (Movimentação > Caixa)")
    return None
