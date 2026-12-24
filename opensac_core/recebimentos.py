"""Recebimentos por forma de pagamento: dinheiro, Pix, débito, crédito, cheque e crediário, por dia, semana ou mês.

Dois relatórios no formato de relatorios_gerais:
- por_periodo: tabela cruzada (uma linha por dia/semana/mês, uma coluna por forma) para conferir se os valores batem;
- vendas_por_forma: as vendas das formas escolhidas, agrupadas por forma com subtotal (serve para imprimir várias de uma vez).
Só leem a coluna `data` (com índice) e agrupam no SQL: o custo é por dia do período, não por venda.
"""
from datetime import date, timedelta

from opensac_core.relatorios_gerais import _periodo, _pronto, _rows
from opensac_core.servicos import FORMAS_PAGAMENTO, ErroNegocio

AGRUPAMENTOS = {"dia": "Por dia", "semana": "Por semana", "mes": "Por mês"}
_SEM_FORMA = "outros"
_ROTULOS = {**FORMAS_PAGAMENTO, _SEM_FORMA: "Não informado"}
_CURTOS = {"dinheiro": "Dinheiro", "pix": "PIX", "debito": "Débito", "credito": "Crédito", "cheque": "Cheque",
           "cheque_pre": "Cheque pré", "crediario": "Crediário", "deposito": "Depósito",
           "transferencia": "Transferência", _SEM_FORMA: "Outros"}


def _formas(formas) -> list[str]:
    if not formas:
        return [f for f in FORMAS_PAGAMENTO if f != "varias"]
    lista = [f.strip() for f in (formas.split(",") if isinstance(formas, str) else formas) if f and f.strip()]
    ruins = [f for f in lista if f not in _ROTULOS or f == "varias"]
    if ruins:
        raise ErroNegocio(f"forma de pagamento desconhecida: {ruins[0]}")
    return lista or [f for f in FORMAS_PAGAMENTO if f != "varias"]


def _balde(dia: str, agrupar: str) -> tuple[str, str]:
    """(chave para ordenar, rótulo) do período a que o dia pertence."""
    d = date.fromisoformat(dia)
    if agrupar == "mes":
        return dia[:7], f"{d.month:02d}/{d.year}"
    if agrupar == "semana":
        seg = d - timedelta(days=d.weekday())
        dom = seg + timedelta(days=6)
        return seg.isoformat(), f"Semana de {seg:%d/%m} a {dom:%d/%m/%Y}"
    return dia, f"{d:%d/%m/%Y}"


def por_periodo(con, de=None, ate=None, formas=None, agrupar="mes"):
    if agrupar not in AGRUPAMENTOS:
        raise ErroNegocio("agrupar por dia, semana ou mes")
    de, ate = _periodo(de, ate)
    escolhidas = _formas(formas)
    # v_pagamentos: cada parte de venda dividida conta na sua forma; "qtd" conta vendas, não partes
    achados = _rows(con, "SELECT data, COALESCE(NULLIF(forma, ''), ?) forma, ROUND(SUM(total), 2) total, "
                         "ROUND(SUM(taxa), 2) taxa FROM v_pagamentos WHERE orcamento = 0 AND estornada = 0 "
                         "AND data BETWEEN ? AND ? GROUP BY data, 2", (_SEM_FORMA, de, ate))
    marcas = ",".join("?" * len(escolhidas))
    qtd_dia = {r["data"]: r["qtd"] for r in _rows(
        con, "SELECT v.data, COUNT(*) qtd FROM vendas v WHERE v.orcamento = 0 AND v.estornada = 0 AND v.data BETWEEN ? AND ? "
             f"AND (COALESCE(NULLIF(v.forma_pagamento, ''), ?) IN ({marcas}) OR (v.forma_pagamento = 'varias' AND EXISTS "
             f"(SELECT 1 FROM pagamentos_venda p WHERE p.venda_id = v.id AND p.forma IN ({marcas})))) GROUP BY v.data",
        (de, ate, _SEM_FORMA, *escolhidas, *escolhidas))}
    contados: set[str] = set()
    baldes: dict[str, dict] = {}
    taxas = 0.0
    usadas = set()
    for r in achados:
        if r["forma"] not in escolhidas:
            continue
        chave, rotulo = _balde(r["data"], agrupar)
        b = baldes.setdefault(chave, {"periodo": rotulo, "qtd": 0, "total": 0.0})
        b[r["forma"]] = round((b.get(r["forma"]) or 0) + r["total"], 2)
        if r["data"] not in contados:  # venda dividida aparece em várias formas, mas é uma venda só
            contados.add(r["data"])
            b["qtd"] += qtd_dia.get(r["data"], 0)
        b["total"] = round(b["total"] + r["total"], 2)
        taxas += r["taxa"] or 0
        usadas.add(r["forma"])
    colunas_forma = [f for f in escolhidas if f in usadas or f != _SEM_FORMA]
    linhas = []
    for chave in sorted(baldes):
        b = baldes[chave]
        linhas.append({"periodo": b["periodo"], **{f: b.get(f) for f in colunas_forma}, "qtd": b["qtd"], "total": b["total"]})
    colunas = ([("periodo", AGRUPAMENTOS[agrupar].replace("Por ", "").capitalize(), "texto")]
               + [(f, _CURTOS[f], "brl") for f in colunas_forma] + [("qtd", "Vendas", "num"), ("total", "Total", "brl")])
    sub = f"{de} a {ate} · sem estornadas e sem orçamentos"
    if taxas:
        sub += f" · taxas de cartão/Pix já somadas: R$ {taxas:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return _pronto("Recebimentos por forma de pagamento", colunas, linhas, (*colunas_forma, "qtd", "total"), sub)


def vendas_por_forma(con, de=None, ate=None, formas=None):
    de, ate = _periodo(de, ate)
    escolhidas = _formas(formas)
    marcas = ",".join("?" * len(escolhidas))
    linhas = _rows(con, "SELECT g.venda_id id, g.data, COALESCE(c.nome, 'consumidor') cliente, COALESCE(vd.nome, '') vendedor, "
                        "COALESCE(NULLIF(g.forma, ''), ?) forma, g.total valor FROM v_pagamentos g JOIN vendas v ON v.id = g.venda_id "
                        "LEFT JOIN clientes c ON c.id = v.cliente_id LEFT JOIN vendedores vd ON vd.id = v.vendedor_id "
                        f"WHERE g.orcamento = 0 AND g.estornada = 0 AND g.data BETWEEN ? AND ? "
                        f"AND COALESCE(NULLIF(g.forma, ''), ?) IN ({marcas}) ORDER BY g.data, g.venda_id",
                   (_SEM_FORMA, de, ate, _SEM_FORMA, *escolhidas))
    grupos: dict[str, list[dict]] = {f: [] for f in escolhidas}
    for l in linhas:
        grupos[l["forma"]].append(l)
    saida = []
    for f in escolhidas:
        if not grupos[f]:
            continue
        for l in grupos[f]:
            saida.append({**l, "forma": _ROTULOS[f]})
        soma = round(sum(l["valor"] for l in grupos[f]), 2)
        saida.append({"id": None, "data": None, "cliente": f"SUBTOTAL — {_ROTULOS[f]} ({len(grupos[f])} venda(s))",
                      "vendedor": "", "forma": "", "valor": soma})
    rel = _pronto("Vendas por forma de pagamento",
                  [("id", "Nº", "num"), ("data", "Data", "data"), ("cliente", "Cliente", "texto"), ("vendedor", "Vendedor", "texto"),
                   ("forma", "Pagamento", "texto"), ("valor", "Valor", "brl")], saida, (), f"{de} a {ate} · "
                   + ", ".join(_ROTULOS[f] for f in escolhidas))
    rel["totais"] = {"valor": round(sum(l["valor"] for l in linhas), 2)}
    return rel
