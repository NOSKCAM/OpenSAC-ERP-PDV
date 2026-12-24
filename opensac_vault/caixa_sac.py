"""O caixa do OpenSAC guardado no Tecnobyte: a conta bancária “CAIXA OPENSAC”, só com lançamentos comuns.

O original não tem abertura, sangria e fechamento de caixa. Na exportação, cada um vira um lançamento nessa conta (à parte das
contas da loja, sem virar dívida de ninguém) e, na importação, a conta é lida de volta como caixa.
- Nº do documento: “CX1 ABERTURA”, “CX1 SANGRIA”, “CX1 SUPRIMENTO” ou “CX1 FECHAMENTO”.  Histórico: o motivo (até 50 letras).
- O fechamento zera a conta: caixa fechado não muda o total das contas nos relatórios de lá.
- Depois do fechamento, linhas de valor zero (“CX1 TOTAIS”) mostram as vendas e o esperado e o contado de cada forma.
- Transação: o que o OpenSAC precisa para remontar (número, hora, quem fez, esperado e contado)."""
from __future__ import annotations

import json
from datetime import datetime

from opensac_core.caixa import CONFERIR, resumo
from opensac_vault import sac_comum as sc

CONTA = "CAIXA OPENSAC"
_MARCA = "OSAC"
_LIMITE = 100  # tamanho de MOVBANCO.TRANSACAO


def _transacao(chave: str, meio, quando: str, usuario, *resto: str) -> str:
    sem_nome = "|".join([_MARCA, chave, str(meio), quando, "", *resto])
    nome = str(usuario or "").replace("|", " ")[:max(0, _LIMITE - len(sem_nome))]
    return "|".join([_MARCA, chave, str(meio), quando, nome, *resto])


def _valores(texto) -> str:
    v = json.loads(texto or "{}")
    return ",".join(f"{float(v.get(f) or 0):.2f}".removesuffix(".00") for f in CONFERIR)


def _reais(v) -> str:
    return f"{float(v or 0):.2f}".replace(".", ",")


def _totais(con, c) -> list[str]:
    """O fechamento por extenso, para quem olha a conta no original."""
    r = resumo(con, c["id"])
    linhas = [f"VENDAS: {r['vendas']} TOTAL {_reais(r['total_vendido'])}"]
    esperado, contado = json.loads(c["esperado"] or "{}"), json.loads(c["contado"] or "{}")
    linhas += [f"{f.upper()}: ESPERADO {_reais(esperado.get(f))} CONTADO {_reais(contado.get(f))}" for f in CONFERIR
               if esperado.get(f) or contado.get(f)]
    return linhas


def _lancamentos(con):
    """(chave, dia, documento, histórico, valor, transação) de tudo o que passou pelos caixas."""
    for c in con.execute("SELECT * FROM caixas ORDER BY id").fetchall():
        saldo, cx = float(c["troco_inicial"] or 0), f"CX{c['numero']}"
        yield c["aberto_em"], f"{cx} ABERTURA", "TROCO INICIAL", saldo, _transacao(f"A{c['id']}", c["numero"], c["aberto_em"], c["aberto_por"])
        for m in con.execute("SELECT * FROM caixa_movimentos WHERE caixa_id = ? ORDER BY id", (c["id"],)).fetchall():
            valor = float(m["valor"]) * (-1 if m["tipo"] == "sangria" else 1)
            saldo += valor
            yield (m["quando"], f"{cx} {m['tipo'].upper()}", m["motivo"] or m["tipo"].upper(), valor,
                   _transacao(f"M{m['id']}", c["id"], m["quando"], m["usuario"]))
        if c["fechado_em"]:
            dif = f"{c['diferenca'] or 0:.2f}".replace(".", ",")
            yield (c["fechado_em"], f"{cx} FECHAMENTO", c["observacoes"] or f"FECHAMENTO - DIFERENCA {dif}", -round(saldo, 2),
                   _transacao(f"F{c['id']}", c["numero"], c["fechado_em"], c["fechado_por"], _valores(c["esperado"]), _valores(c["contado"])))
            for n, texto in enumerate(_totais(con, c)):
                yield c["fechado_em"], f"{cx} TOTAIS", texto, 0.0, _transacao(f"T{c['id']}.{n}", c["numero"], c["fechado_em"], c["fechado_por"])


def _inicio(transacao: str) -> str:
    return "|".join(transacao.split("|")[:4])  # sem o nome, que pode ter sido cortado


def exportar_caixas(cur, con) -> int:
    """Grava os lançamentos que ainda não estão lá. Devolve quantos entraram."""
    if not con.execute("SELECT 1 FROM caixas LIMIT 1").fetchone():
        return 0
    conta = cur.um("SELECT ID FROM CONTABANCO WHERE NOME = ?", (CONTA,))
    if conta is None:
        conta = cur.inserir("CONTABANCO", codigo=cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM CONTABANCO"), nome=CONTA, ativa=sc.SIM)
    ja = {_inicio(t) for (t,) in cur.linhas("SELECT TRANSACAO FROM MOVBANCO WHERE CONTA_ID = ? AND TRANSACAO IS NOT NULL", (conta,))}
    n = 0
    for quando, documento, historico, valor, transacao in _lancamentos(con):
        if _inicio(transacao) in ja:
            continue
        dia = sc.dia(quando[:10])
        cur.inserir("MOVBANCO", conta_id=conta, dataemissao=dia, datavencto=dia, datacomp=dia, tipo=5, historico=historico[:50],
                    numdocto=documento, valor=round(valor, 2), situacao=sc.MOV_COMPENSADO, transacao=transacao)
        n += 1
    return n


def conta_do_caixa(cur) -> int | None:
    cur.execute("SELECT ID FROM CONTABANCO WHERE NOME = ?", (CONTA,))
    r = cur.fetchone()
    return r[0] if r else None


def importar_caixas(cur, con) -> int:
    """Remonta os caixas a partir da conta “CAIXA OPENSAC”. Devolve quantos voltaram."""
    conta = conta_do_caixa(cur)
    if conta is None or con.execute("SELECT 1 FROM caixas LIMIT 1").fetchone():
        return 0
    cur.execute("SELECT TRANSACAO, HISTORICO, VALOR, NUMDOCTO FROM MOVBANCO WHERE CONTA_ID = ? AND SITUACAO <> 3 ORDER BY ID", (conta,))
    n = 0
    for transacao, historico, valor, documento in cur.fetchall():
        p = str(transacao or "").split("|")
        if len(p) < 5 or p[0] != _MARCA or p[1][:1] not in ("A", "M", "F"):
            continue  # lançamento feito à mão no original nessa conta
        tipo, ident, quando, usuario, texto = p[1][0], int(p[1][1:]), _hora(p[3]), p[4] or None, (historico or "").strip() or None
        if tipo == "A":
            n += con.execute("INSERT OR IGNORE INTO caixas (id, numero, aberto_em, aberto_por, troco_inicial) VALUES (?,?,?,?,?)",
                             (ident, int(p[2]), quando, usuario, float(valor))).rowcount
        elif tipo == "M":
            nome = "sangria" if float(valor) < 0 else "suprimento"
            con.execute("INSERT OR IGNORE INTO caixa_movimentos (id, caixa_id, tipo, valor, motivo, usuario, quando) VALUES (?,?,?,?,?,?,?)",
                        (ident, int(p[2]), nome, abs(float(valor)), None if texto == nome.upper() else texto, usuario, quando))
        elif tipo == "F":
            esperado, contado = ({f: float(v) for f, v in zip(CONFERIR, lista.split(","))} for lista in p[5:7])
            con.execute("UPDATE caixas SET fechado_em = ?, fechado_por = ?, esperado = ?, contado = ?, diferenca = ?, observacoes = ? WHERE id = ?",
                        (quando, usuario, json.dumps(esperado), json.dumps(contado), round(sum(contado.values()) - sum(esperado.values()), 2),
                         None if (texto or "").startswith("FECHAMENTO - DIFERENCA") else texto, ident))
    return n


def _hora(texto: str) -> str:
    return datetime.fromisoformat(texto).isoformat(timespec="seconds")
