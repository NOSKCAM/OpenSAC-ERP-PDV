"""Contas a receber / a pagar: juros por atraso, recebimento com conta restante, estorno,
parcelamento manual e alteração de juro em lote.

Decisão própria do OpenSAC (o manual não dá a fórmula): juro simples pro-rata,
juro = valor × (juro_mensal / 100) × dias_de_atraso / 30.
"""
from datetime import date, timedelta

from opensac_core.dinheiro import arredondar, dividir, reais
from opensac_core.servicos import VALOR_MAX, ErroNegocio

MAX_PARCELAS = 200
RESTANTE = ("restante", "desconto", "cancelar")


def _dia(texto) -> date:
    try:
        return date.fromisoformat(texto) if texto else date.today()
    except ValueError:
        raise ErroNegocio(f"data inválida: {texto!r} (use AAAA-MM-DD)") from None


def juros_atraso(valor: float, juro_mensal: float, vencimento: str, hoje=None) -> float:
    atraso = (_dia(hoje) - _dia(vencimento)).days
    if atraso <= 0 or juro_mensal <= 0:
        return 0.0
    return arredondar(valor * juro_mensal / 100 * atraso / 30, 2)


def _titulo(con, titulo_id):
    t = con.execute("SELECT * FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if t is None:
        raise ErroNegocio("título não existe")
    return t


def calcular(con, titulo_id: int, data=None, desconto: float = 0.0, juro_mensal: float | None = None) -> dict:
    """Quanto é devido hoje: valor + juros do atraso − desconto. `juro_mensal` simula outra taxa (sem gravar)."""
    t = _titulo(con, titulo_id)
    saldo = round(t["valor"] - t["pago"], 2)
    taxa = t["juro_mensal"] if juro_mensal is None else _taxa(juro_mensal)
    juro = juros_atraso(saldo, taxa, t["vencimento"], data)
    return {"titulo_id": titulo_id, "valor": saldo, "juro": juro, "desconto": round(desconto, 2),
            "total": round(saldo + juro - desconto, 2), "dias_atraso": max(0, (_dia(data) - _dia(t["vencimento"])).days)}


def _taxa(juro) -> float:
    juro = float(juro)
    if not 0 <= juro <= 100:
        raise ErroNegocio("juro mensal deve ficar entre 0 e 100")
    return juro


def receber_titulo(con, titulo_id: int, valor_recebido: float, data=None, desconto: float = 0.0,
                   restante: str | None = None, juro_mensal: float | None = None, forma: str | None = None,
                   caixa_id: int | None = None, do_boleto: bool = False) -> dict:
    """Recebimento (ou pagamento) de um título.

    Se o valor recebido for menor que o total, `restante` decide: 'restante' gera uma nova conta com a
    diferença (origem = este título), 'desconto' perdoa a diferença, 'cancelar' (ou None) recusa e nada é gravado.
    Se for maior, só aceita com `restante` = 'juro': a diferença entra como juro, como no original.
    """
    t = _titulo(con, titulo_id)
    if forma and forma not in ("dinheiro", "pix", "debito", "credito", "cheque", "cheque_pre", "deposito", "transferencia"):
        raise ErroNegocio(f"forma de recebimento desconhecida: {forma}")
    if t["quitado"]:
        raise ErroNegocio("título já quitado")
    if valor_recebido <= 0:
        raise ErroNegocio("valor recebido deve ser positivo")
    if desconto < 0:
        raise ErroNegocio("desconto não pode ser negativo")
    if t["emissao"] and _dia(data).isoformat() < str(t["emissao"])[:10]:
        raise ErroNegocio(f"a data do pagamento não pode ser anterior à emissão da conta ({'/'.join(reversed(str(t['emissao'])[:10].split('-')))})")
    if t["tipo"] == "pagar" and _dia(data) > date.today():
        from opensac_core import configuracao
        if configuracao.obter(con, "pagar_data_futura") != "1":
            raise ErroNegocio("a data do pagamento não pode ser depois de hoje (para permitir: Configurações > Crediário)")
    if not do_boleto and con.execute("SELECT 1 FROM boletos WHERE titulo_id = ? AND cancelado = 0 AND recebido_em IS NULL",
                                     (titulo_id,)).fetchone():
        raise ErroNegocio("esta conta tem boleto em aberto: cancele o boleto antes. Se ele já foi pago, receba em Financeiro > Boletos")
    c = calcular(con, titulo_id, data, desconto, juro_mensal)
    if c["total"] < 0:
        raise ErroNegocio(f"o desconto ({desconto:.2f}) não pode ser maior que a conta ({c['total'] + desconto:.2f})")
    total, hoje = c["total"], _dia(data).isoformat()
    valor_recebido = round(valor_recebido, 2)
    a_mais = round(valor_recebido - total, 2)
    if a_mais > 0.005 and restante == "juro" and valor_recebido <= VALOR_MAX:
        c["juro"], total = round(c["juro"] + a_mais, 2), valor_recebido
    elif a_mais > 0.005:
        raise ErroNegocio(f"valor recebido ({valor_recebido:.2f}) maior que o total devido ({total:.2f})")
    falta = round(total - valor_recebido, 2)
    if falta > 0.005:
        if restante not in ("restante", "desconto"):
            raise ErroNegocio("valor menor que o total: escolha gerar conta restante ou dar a diferença como desconto"
                              if restante is None else "recebimento cancelado, nada foi registrado")
        if restante == "desconto":
            desconto = round(desconto + falta, 2)
            falta = 0.0
    # desconto maior que o valor da conta come também o juro: o juro recebido nunca passa do que entrou
    juro_rec = arredondar(min(c["juro"], total) * valor_recebido / total, 2) if total > 0 else 0.0
    capital = round(valor_recebido - juro_rec, 2)
    if falta > 0.005:
        # como no original: o pagamento abate valor e juro na mesma proporção; o resto do valor continua com a emissão e o
        # vencimento da conta, e o juro dele segue contando daquele vencimento (nunca juro sobre juro)
        falta = round(t["valor"] - t["pago"] - desconto - capital, 2)
        if falta <= 0:
            raise ErroNegocio(f"com esse desconto só falta juro, e não sobra valor para a conta restante: receba {total:.2f} "
                              "ou dê a diferença como desconto")
    taxa = t["juro_mensal"] if juro_mensal is None else _taxa(juro_mensal)
    con.execute("UPDATE titulos SET pago = ?, quitado = 1, data_recebimento = ?, desconto = ?, juro_recebido = ?, "
                "total_recebido = ?, juro_mensal = ?, forma_recebimento = ?, caixa_id = ? WHERE id = ?",
                (round(t["pago"] + capital, 2), hoje, desconto, juro_rec, valor_recebido, taxa, forma or "dinheiro",
                 caixa_id, titulo_id))
    novo = None
    if falta > 0.005:
        novo = con.execute(
            "INSERT INTO titulos (tipo, origem_id, parte, parcela, valor, vencimento, documento, emissao, juro_mensal, "
            "observacao, titulo_origem_id, transporte_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (t["tipo"], t["origem_id"], t["parte"], t["parcela"], falta, t["vencimento"], t["documento"], t["emissao"],
             taxa, t["observacao"], titulo_id, t["transporte_id"])).lastrowid
    if not do_boleto:  # o boleto já lança o dele
        from opensac_core import bancario
        bancario.lancar_sozinho(con, forma or "dinheiro", valor_recebido, hoje, titulo_id=titulo_id, saida=t["tipo"] == "pagar")
    con.commit()
    return {"quitado": True, "total": total, "recebido": valor_recebido, "juro": juro_rec,
            "desconto": desconto, "titulo_restante": novo, "restante": falta if novo else 0.0}


def cancelar_titulo(con, titulo_id: int, motivo: str = "", data=None) -> None:
    """Cancela a conta sem receber nada: sai das contas em aberto com o recebimento zerado (como a baixa com valor zerado
    do original) e continua na história. Estornar traz a conta de volta."""
    t = _titulo(con, titulo_id)
    if t["quitado"]:
        raise ErroNegocio("esta conta já foi baixada")
    if t["pago"] > 0:
        raise ErroNegocio("esta conta já tem recebimento parcial: estorne antes de cancelar")
    if con.execute("SELECT 1 FROM boletos WHERE titulo_id = ? AND cancelado = 0", (titulo_id,)).fetchone():
        raise ErroNegocio("esta conta tem boleto em aberto: cancele o boleto antes")
    if con.execute("SELECT 1 FROM cheques WHERE titulo_id = ? AND situacao <> 'compensado'", (titulo_id,)).fetchone():
        raise ErroNegocio("há cheque ligado a esta conta: resolva o cheque antes")
    from opensac_core import configuracao
    obs = configuracao.conferir_texto(con, "conta_obs", motivo) or t["observacao"]
    con.execute("UPDATE titulos SET quitado = 1, pago = 0, data_recebimento = ?, desconto = 0, juro_recebido = 0, total_recebido = 0, "
                "forma_recebimento = 'cancelada', observacao = ? WHERE id = ?", (_dia(data).isoformat(), obs, titulo_id))
    con.commit()


def estornar_recebimento(con, titulo_id: int) -> None:
    t = _titulo(con, titulo_id)
    filho = con.execute("SELECT id, valor, pago, quitado FROM titulos WHERE titulo_origem_id = ?", (titulo_id,)).fetchone()
    if filho is not None and (filho["quitado"] or filho["pago"] > 0):
        raise ErroNegocio("a conta restante já foi recebida: estorne primeiro o recebimento dela")
    if not t["quitado"] and t["pago"] == 0:
        raise ErroNegocio("este título não tem recebimento para estornar")
    valor = t["valor"]
    if t["quitado"] and t["forma_recebimento"] != "cancelada" and t["tipo"] == "receber":
        vale = [r[0] for r in con.execute("SELECT estornada = 0 FROM devolucoes WHERE venda_id = ? AND abatido > 0", (t["origem_id"],))]
        if vale and filho is not None:  # a devolução mexeu na conta restante: volta a ser devido o recebido mais o que ela vale agora
            valor = round(t["pago"] + t["desconto"] + filho["valor"], 2)
        elif any(vale):  # a devolução tirou a conta restante inteira: ela não volta a ser devida
            valor = min(valor, round(t["pago"] + t["desconto"], 2))
    con.execute("DELETE FROM movimentos_bancarios WHERE titulo_id = ?", (titulo_id,))
    # a baixa veio do cheque: ele volta a ficar em carteira (senão continuaria compensado com a conta em aberto)
    con.execute("UPDATE cheques SET situacao = 'carteira', data_baixa = NULL WHERE titulo_id = ? AND situacao = 'compensado'", (titulo_id,))
    if filho is not None:
        con.execute("DELETE FROM titulos WHERE id = ?", (filho["id"],))
    con.execute("UPDATE titulos SET valor = ?, pago = 0, quitado = 0, data_recebimento = NULL, desconto = 0, juro_recebido = 0, "
                "total_recebido = 0, forma_recebimento = NULL, caixa_id = NULL WHERE id = ?", (valor, titulo_id))
    con.commit()


def parcelamento_manual(con, tipo: str, parte_id, valor_total: float, parcelas: int, prazo_primeira: int = 30,
                        intervalo: int = 30, data_base=None, origem_id=None, documento=None, juro_mensal: float = 0.0,
                        lista=None):
    """Divide em até 200 parcelas: 1ª vence em `prazo_primeira` dias, as demais a cada `intervalo` dias."""
    if tipo not in ("receber", "pagar"):
        raise ErroNegocio("tipo deve ser receber ou pagar")
    tabela, quem = ("clientes", "o cliente") if tipo == "receber" else ("fornecedores", "o fornecedor")
    parte = str(parte_id if parte_id is not None else "").strip()
    if not parte.isdigit() or con.execute(f"SELECT 1 FROM {tabela} WHERE id = ?", (int(parte),)).fetchone() is None:
        raise ErroNegocio(f"{quem} precisa estar cadastrado")
    if not 0 <= juro_mensal <= 100:
        raise ErroNegocio("juro mensal deve ficar entre 0 e 100")
    if not 1 <= parcelas <= MAX_PARCELAS:
        raise ErroNegocio(f"número de parcelas deve ficar entre 1 e {MAX_PARCELAS}")
    if valor_total <= 0:
        raise ErroNegocio("valor total deve ser positivo")
    if prazo_primeira < 0 or intervalo < 1 and parcelas > 1:
        raise ErroNegocio("prazo e intervalo inválidos")
    base = _dia(data_base)
    valores = dividir(valor_total, parcelas)
    if not lista:
        if valor_total > 0 and min(valores) <= 0:
            raise ErroNegocio(f"parcelas demais: {reais(valor_total)} não dá nem um centavo por parcela em {parcelas} vezes")
    vencs = [base + timedelta(days=prazo_primeira + intervalo * (n - 1)) for n in range(1, parcelas + 1)]
    if lista:  # parcelas acertadas à mão na tela: [(vencimento, valor), ...] — a soma tem de bater com o total
        if len(lista) != parcelas:
            raise ErroNegocio("a lista de parcelas não tem a quantidade informada")
        vencs = [_dia(v) for v, _ in lista]
        valores = [round(float(x), 2) for _, x in lista]
        if any(v <= 0 for v in valores):
            raise ErroNegocio("toda parcela precisa ter valor maior que zero")
        if abs(sum(valores) - valor_total) > 0.005:
            raise ErroNegocio(f"a soma das parcelas ({sum(valores):.2f}) é diferente do total ({valor_total:.2f})")
    ids = []
    for n, (v, venc) in enumerate(zip(valores, vencs), start=1):
        doc = f"{documento}-{n}" if documento else None
        ids.append(con.execute(
            "INSERT INTO titulos (tipo, origem_id, parte, parcela, valor, vencimento, documento, emissao, juro_mensal) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (tipo, origem_id, parte, n, v, venc.isoformat(), doc, base.isoformat(), juro_mensal)).lastrowid)
    con.commit()
    return ids


def alterar_juro_lote(con, tipo: str, novo_juro: float, parte_id=None, venc_de=None, venc_ate=None) -> int:
    """Muda o juro mensal dos títulos em aberto que casam com o filtro. Irreversível: exige ao menos um filtro."""
    if novo_juro < 0 or novo_juro > 100:
        raise ErroNegocio("juro mensal deve ficar entre 0 e 100")
    if parte_id is None and not venc_de and not venc_ate:
        raise ErroNegocio("informe ao menos um filtro (cliente/fornecedor ou período de vencimento)")
    sql, args = "UPDATE titulos SET juro_mensal = ? WHERE tipo = ? AND quitado = 0", [novo_juro, tipo]
    if parte_id is not None:
        sql += " AND parte = ?"; args.append(str(parte_id))
    if venc_de:
        sql += " AND vencimento >= ?"; args.append(_dia(venc_de).isoformat())
    if venc_ate:
        sql += " AND vencimento <= ?"; args.append(_dia(venc_ate).isoformat())
    n = con.execute(sql, args).rowcount
    con.commit()
    return n


def contas_da_parte(con, tipo: str, parte_id, incluir_quitadas: bool = False, hoje=None) -> list[dict]:
    """Contas de um cliente/fornecedor, já com juros do dia."""
    sql = "SELECT * FROM titulos WHERE tipo = ? AND parte = ?" + ("" if incluir_quitadas else " AND quitado = 0")
    saida = []
    for t in con.execute(sql + " ORDER BY vencimento", (tipo, str(parte_id))):
        d = dict(t)
        if not t["quitado"]:
            c = calcular(con, t["id"], hoje)
            d.update(juro=c["juro"], total=c["total"], dias_atraso=c["dias_atraso"])
        saida.append(d)
    return saida
