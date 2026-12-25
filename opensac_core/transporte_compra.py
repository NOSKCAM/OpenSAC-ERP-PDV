"""Transporte da compra, como no original: modalidade do frete, transportadora e, quando o frete é por conta de quem compra
(FOB), de terceiros ou próprio do destinatário, pagamento à parte. À parte, frete + outros valores saem do total da compra e são
pagos aqui; a prazo vira conta a pagar da transportadora, e a compra só pode ser concluída depois do transporte."""
from opensac_core import servicos as s
from opensac_core.db import numero_do_papel
from opensac_core.dinheiro import reais
from opensac_core.servicos import ErroNegocio

MODALIDADES = {1: "Por conta do remetente (CIF)", 2: "Por conta do destinatário (FOB)", 3: "Por conta de Terceiros",
               4: "Próprio do remetente", 5: "Próprio do destinatário", 6: "Sem ocorrência"}
A_PARTE = {2, 3, 5}
COM_TRANSPORTADORA = {2, 3}
SEM_OCORRENCIA = 6


def _linha(con, compra_id: int):
    return con.execute("SELECT * FROM compra_transportes WHERE compra_id = ?", (compra_id,)).fetchone()


def _pago(con, transporte_id: int) -> float:
    return round(con.execute("SELECT COALESCE(SUM(valor), 0) FROM pagamentos_transporte WHERE transporte_id = ?", (transporte_id,)).fetchone()[0], 2)


def a_parte(con, compra_id: int | None) -> bool:
    t = _linha(con, compra_id) if compra_id is not None else None
    return bool(t and t["modalidade"] in A_PARTE)


def conferir_valor(con, compra_id: int, valor: float) -> None:
    """Mudar o frete ou os outros valores da compra não pode contrariar o que já foi pago à transportadora."""
    t = _linha(con, compra_id)
    if t is None or t["modalidade"] not in A_PARTE:
        return
    pago = _pago(con, t["id"])
    if (t["concluido"] and abs(pago - valor) > 0.005) or pago > valor + 0.005:
        raise ErroNegocio(f"o transporte desta compra já tem {reais(pago)} pagos: estorne o transporte antes de mudar o frete ou os outros valores")


def obter(con, compra_id: int) -> dict | None:
    from opensac_core import configuracao
    t = _linha(con, compra_id)
    if t is None:
        return None
    c = con.execute("SELECT frete, outros FROM compras WHERE id = ?", (compra_id,)).fetchone()
    nome = con.execute("SELECT nome FROM transportadores WHERE id = ?", (t["transportador_id"],)).fetchone()
    total, pago, parte = round(c["frete"] + c["outros"], 2), _pago(con, t["id"]), t["modalidade"] in A_PARTE
    return {"id": t["id"], "modalidade": t["modalidade"], "modalidade_nome": MODALIDADES.get(t["modalidade"], ""), "a_parte": parte,
            "transportador_id": t["transportador_id"], "transportador": nome[0] if nome else "", "concluido": bool(t["concluido"]),
            "total": total, "pago": pago, "resto": round(max(total - pago, 0), 2) if parte else 0.0,
            "automatico": configuracao.obter(con, "compra_frete_automatico") == "1",
            "pagamentos": [dict(l) for l in con.execute("SELECT forma, valor, parcelas, origem, caixa_id, troco, quando FROM "
                                                        "pagamentos_transporte WHERE transporte_id = ? ORDER BY id", (t["id"],))]}


def _compra(con, compra_id: int):
    c = con.execute("SELECT * FROM compras WHERE id = ?", (compra_id,)).fetchone()
    if c is None:
        raise ErroNegocio(f"a compra {compra_id} não existe")
    if c["estornada"]:
        raise ErroNegocio(f"a compra {compra_id} foi estornada")
    return c


def salvar(con, compra_id: int, modalidade: int, transportador_id: int | None = None) -> dict | None:
    """Grava a modalidade e a transportadora e acerta o total da compra. “Sem ocorrência” retira os dados do transporte."""
    c, t = _compra(con, compra_id), _linha(con, compra_id)
    if modalidade not in MODALIDADES:
        raise ErroNegocio("escolha a modalidade de frete")
    if transportador_id is not None and modalidade not in COM_TRANSPORTADORA:
        raise ErroNegocio("esta modalidade de frete não tem transportadora")
    if transportador_id is not None and con.execute("SELECT 1 FROM transportadores WHERE id = ?", (transportador_id,)).fetchone() is None:
        raise ErroNegocio(f"a transportadora {transportador_id} não está cadastrada")
    if t and (t["concluido"] or _pago(con, t["id"]) > 0):
        raise ErroNegocio("o transporte desta compra já tem pagamento: estorne o transporte antes de alterar")
    era, fica = bool(t and t["modalidade"] in A_PARTE), modalidade in A_PARTE
    if c["concluida"] and era != fica:
        raise ErroNegocio("a compra já foi concluída: estorne a compra para mudar quem paga o frete")
    total = c["total"]
    if era != fica:
        total = round(total + (c["frete"] + c["outros"]) * (1 if era else -1), 2)
        pago = s._pago_da_compra(con, compra_id)
        if pago > total + 0.005:
            raise ErroNegocio(f"já foram pagos {reais(pago)} desta compra: sem o frete o total dela ficaria menor que isso")
    with con:
        if modalidade == SEM_OCORRENCIA:
            con.execute("DELETE FROM compra_transportes WHERE compra_id = ?", (compra_id,))
        elif t:
            con.execute("UPDATE compra_transportes SET modalidade = ?, transportador_id = ? WHERE id = ?", (modalidade, transportador_id, t["id"]))
        else:
            con.execute("INSERT INTO compra_transportes (compra_id, modalidade, transportador_id) VALUES (?, ?, ?)",
                        (compra_id, modalidade, transportador_id))
        con.execute("UPDATE compras SET total = ? WHERE id = ?", (total, compra_id))
    return obter(con, compra_id)


def beneficiario(con, pessoa_id: int) -> int:
    """Contas a pagar guardam o número do fornecedor. Quem não é fornecedor (a transportadora) ganha um registro inativo
    só para a conta ter dono: a ficha da pessoa não muda e ela não aparece na lista de fornecedores das compras."""
    p = con.execute("SELECT nome, nome_usual, documento FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    f = con.execute("SELECT id FROM fornecedores WHERE pessoa_id = ? OR (documento = ? AND documento <> '') ORDER BY pessoa_id IS NULL",
                    (pessoa_id, p["documento"])).fetchone()
    return f["id"] if f else con.execute("INSERT INTO fornecedores (id, nome, nome_usual, documento, ativo, pessoa_id) VALUES (?, ?, ?, ?, 0, ?)",
                                         (numero_do_papel(con, "fornecedores", pessoa_id), p["nome"], p["nome_usual"], p["documento"] or None, pessoa_id)).lastrowid


def _dono_da_conta(con, transportador_id: int | None) -> int:
    if transportador_id is None:
        raise ErroNegocio("a prazo precisa da transportadora (a conta a pagar fica em nome dela); nesta modalidade pague de outra forma")
    pessoa = con.execute("SELECT pessoa_id FROM transportadores WHERE id = ?", (transportador_id,)).fetchone()[0]
    if pessoa is None:
        from opensac_core import pessoas
        pessoas.importar(con)
        pessoa = con.execute("SELECT pessoa_id FROM transportadores WHERE id = ?", (transportador_id,)).fetchone()[0]
    return beneficiario(con, pessoa)


def _gravar(con, compra_id: int, pagamentos: list, caixa_id=None, usuario="") -> dict:
    """Paga o transporte (sem commit). Pagou tudo: conclui. Faltou: fica não concluído com o que já foi pago."""
    from datetime import datetime

    from opensac_core import bancario
    c, t = _compra(con, compra_id), _linha(con, compra_id)
    if t is None or t["modalidade"] not in A_PARTE:
        raise ErroNegocio("o transporte desta compra não tem pagamento à parte")
    if t["concluido"]:
        raise ErroNegocio("o transporte desta compra já está concluído")
    if t["modalidade"] in COM_TRANSPORTADORA and t["transportador_id"] is None:
        raise ErroNegocio("informe a transportadora")
    falta = round(c["frete"] + c["outros"] - _pago(con, t["id"]), 2)
    partes, soma, troco = s._conferir_pagamentos(pagamentos, falta)
    agora = datetime.now().isoformat(timespec="seconds")
    numero = con.execute("SELECT COUNT(*) FROM titulos WHERE transporte_id = ?", (t["id"],)).fetchone()[0] + 1
    for p in partes:
        liquido = round(p["valor"] - p.get("troco", 0), 2)
        id_caixa = s._dinheiro_do_pagamento(con, p, liquido, caixa_id, f"Transporte da compra {compra_id}", usuario, agora)
        if p["forma"] in s.A_PRAZO:
            dono = _dono_da_conta(con, t["transportador_id"])
            antes = con.execute("SELECT COALESCE(MAX(id), 0) FROM titulos").fetchone()[0]
            s.gerar_parcelas(con, "pagar", compra_id, dono, liquido, p["parcelas"], c["data"], numero_inicial=numero)
            con.execute("UPDATE titulos SET origem_id = NULL, transporte_id = ?, observacao = ? WHERE id > ?",
                        (t["id"], f"Transporte da compra nº {compra_id}", antes))
            numero += p["parcelas"]
        con.execute("INSERT INTO pagamentos_transporte (transporte_id, forma, valor, parcelas, origem, caixa_id, troco, quando) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (t["id"], p["forma"], liquido, p["parcelas"], p["origem"] or None, id_caixa, p.get("troco", 0), agora))
        movimento = bancario.lancar_sozinho(con, p["forma"], liquido, agora, compra_id=compra_id, saida=True)
        if movimento:
            con.execute("UPDATE movimentos_bancarios SET compra_id = NULL, transporte_id = ?, descricao = REPLACE(descricao, 'COMPRA:', "
                        "'TRANSPORTE DA COMPRA:') WHERE id = ?", (t["id"], movimento))
    resto = round(falta - (soma - troco), 2)
    if resto <= 0.005:
        con.execute("UPDATE compra_transportes SET concluido = 1 WHERE id = ?", (t["id"],))
    return {"concluido": resto <= 0.005, "resto": max(resto, 0.0), "troco": troco}


def concluir(con, compra_id: int, pagamentos: list, caixa_id=None, usuario="") -> dict:
    try:
        r = _gravar(con, int(compra_id), pagamentos, caixa_id, usuario)
    except Exception:
        con.rollback()
        raise
    con.commit()
    return r


def exigir_para_concluir_compra(con, compra_id: int, usuario="") -> None:
    """A compra só conclui com o transporte à parte concluído. Com “Concluir o frete junto com a compra” ligado, o que falta
    do frete vira sozinho uma conta a pagar da transportadora."""
    t = obter(con, compra_id)
    if t is None or not t["a_parte"] or t["concluido"]:
        return
    if t["automatico"] and (t["transportador_id"] or not t["resto"]):
        _gravar(con, compra_id, [{"forma": "crediario", "valor": t["resto"]}] if t["resto"] else [], None, usuario)
        return
    raise ErroNegocio("esta compra tem transporte com pagamento à parte não concluído: conclua o transporte antes (botão Transporte)")


def _desfazer(con, compra_id: int, usuario="", caixa_id=None) -> list[str]:
    t = _linha(con, compra_id)
    if t is None or not (t["concluido"] or _pago(con, t["id"]) > 0):
        raise ErroNegocio("o transporte desta compra não tem pagamento para estornar")
    pago = con.execute("SELECT COALESCE(SUM(MAX(pago, quitado * valor)), 0) FROM titulos WHERE transporte_id = ? "
                       "AND COALESCE(forma_recebimento, '') <> 'cancelada'", (t["id"],)).fetchone()[0]
    if pago > 0:
        raise ErroNegocio(f"a conta a pagar da transportadora já tem {reais(pago)} pagos: estorne esse pagamento antes")
    do_caixa = con.execute("SELECT caixa_id, SUM(valor) valor FROM pagamentos_transporte WHERE transporte_id = ? AND caixa_id IS NOT NULL "
                           "GROUP BY caixa_id", (t["id"],)).fetchall()
    avisos = s._devolver_ao_caixa(con, do_caixa, f"Estorno do transporte da compra {compra_id}", caixa_id, usuario)
    con.execute("DELETE FROM titulos WHERE transporte_id = ?", (t["id"],))
    con.execute("DELETE FROM movimentos_bancarios WHERE transporte_id = ?", (t["id"],))
    con.execute("DELETE FROM pagamentos_transporte WHERE transporte_id = ?", (t["id"],))
    con.execute("UPDATE compra_transportes SET concluido = 0 WHERE id = ?", (t["id"],))
    return avisos


def estornar(con, compra_id: int, usuario="", caixa_id=None) -> list[str]:
    """Desfaz o pagamento do transporte: apaga as contas a pagar e devolve o dinheiro ao caixa. Devolve os avisos."""
    _compra(con, int(compra_id))
    try:
        avisos = _desfazer(con, int(compra_id), usuario, caixa_id)
    except Exception:
        con.rollback()
        raise
    con.commit()
    return avisos


def ao_estornar_compra(con, compra_id: int, junto: bool, usuario="", caixa_id=None) -> list[str]:
    """Chamado pelo estorno da compra (sem commit): transporte pago à parte sai junto só se a pessoa confirmou."""
    t = obter(con, compra_id)
    if t is None or not (t["a_parte"] and (t["concluido"] or t["pago"])):
        return []
    if not junto:
        raise ErroNegocio("esta compra tem transporte pago à parte: estorne o transporte antes, ou confirme o estorno dos dois juntos")
    return _desfazer(con, compra_id, usuario, caixa_id)
