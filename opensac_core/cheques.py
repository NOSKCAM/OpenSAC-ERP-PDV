"""Cheques recebidos: em carteira → depositado → compensado (ou devolvido). Pode estar ligado a uma conta a receber."""
from datetime import date

from opensac_core import financeiro
from opensac_core.servicos import ErroNegocio

SITUACOES = ("carteira", "depositado", "compensado", "devolvido")
_PODE = {"carteira": {"depositado", "compensado", "devolvido"}, "depositado": {"compensado", "devolvido", "carteira"},
         "compensado": {"devolvido", "carteira", "depositado"}, "devolvido": {"carteira"}}  # sair de compensado = estornar a baixa
PENDENTES = ("carteira", "depositado")


def _data(valor, rotulo) -> str:
    try:
        return date.fromisoformat(str(valor)).isoformat()
    except ValueError:
        raise ErroNegocio(f"{rotulo} inválida (use AAAA-MM-DD)") from None


def criar(con, valor, bom_para, emitente="", banco="", agencia="", conta="", numero="", cliente_id=None, titulo_id=None,
          emissao=None, observacoes="", documento="", venda_id=None) -> int:
    from opensac_core import configuracao
    observacoes = configuracao.conferir_texto(con, "cheque_obs", observacoes)
    emitente = configuracao.maiusculo(con, emitente)
    valor = round(float(valor or 0), 2)
    if valor <= 0:
        raise ErroNegocio("o valor do cheque deve ser maior que zero")
    if not (numero or "").strip():
        raise ErroNegocio("informe o número do cheque")
    if con.execute("SELECT 1 FROM cheques WHERE banco = ? AND agencia = ? AND conta = ? AND numero = ?",
                   (banco, agencia, conta, numero)).fetchone():
        raise ErroNegocio("esse cheque (banco, agência, conta e número) já foi cadastrado")
    if cliente_id is not None and con.execute("SELECT 1 FROM clientes WHERE id = ?", (cliente_id,)).fetchone() is None:
        raise ErroNegocio(f"o cliente {cliente_id} não existe")
    if titulo_id is not None:
        t = con.execute("SELECT tipo, quitado FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
        if t is None or t["tipo"] != "receber":
            raise ErroNegocio("a conta a receber indicada não existe")
        if t["quitado"]:
            raise ErroNegocio("essa conta já está quitada")
        if con.execute("SELECT 1 FROM cheques WHERE titulo_id = ? AND situacao <> 'devolvido'", (titulo_id,)).fetchone():
            raise ErroNegocio("essa conta já tem um cheque ligado")
    if venda_id is not None and con.execute("SELECT 1 FROM vendas WHERE id = ?", (venda_id,)).fetchone() is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    cur = con.execute(
        "INSERT INTO cheques (cliente_id, titulo_id, emitente, banco, agencia, conta, numero, valor, emissao, bom_para, observacoes, "
        "documento, venda_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (cliente_id, titulo_id, emitente, banco, agencia, conta, numero.strip(), valor,
         _data(emissao or date.today().isoformat(), "data de emissão"), _data(bom_para, "data do bom para"), observacoes,
         (documento or "").strip(), venda_id))
    con.commit()
    return cur.lastrowid


def listar(con, situacao: str = "", pendentes_ate: str = "", texto: str = "", de: str = "", ate: str = "",
           valor_min=None, valor_max=None) -> list[dict]:
    """Lista e consultas do menu Consultas: situação ("pendentes" = em carteira ou depositados), pendentes até uma data
    (bom para) e a consulta personalizada (emitente/CPF/número/banco, período do bom para e faixa de valor)."""
    filtros, args = [], []
    if situacao == "pendentes" or pendentes_ate:
        filtros.append("ch.situacao IN ('carteira', 'depositado')")
    elif situacao:
        filtros.append("ch.situacao = ?"); args.append(situacao)
    if pendentes_ate:
        filtros.append("ch.bom_para <= ?"); args.append(_data(pendentes_ate, "data"))
    if (texto or "").strip():
        t = f"%{texto.strip()}%"
        filtros.append("(ch.emitente LIKE ? OR ch.documento LIKE ? OR ch.numero LIKE ? OR ch.banco LIKE ? OR c.nome LIKE ?)")
        args += [t] * 5
    if de:
        filtros.append("ch.bom_para >= ?"); args.append(_data(de, "data inicial"))
    if ate:
        filtros.append("ch.bom_para <= ?"); args.append(_data(ate, "data final"))
    if valor_min not in (None, ""):
        filtros.append("ch.valor >= ?"); args.append(float(valor_min))
    if valor_max not in (None, ""):
        filtros.append("ch.valor <= ?"); args.append(float(valor_max))
    onde = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    return [dict(l) for l in con.execute(
        "SELECT ch.*, COALESCE(c.nome, '') cliente FROM cheques ch LEFT JOIN clientes c ON c.id = ch.cliente_id "
        f"{onde} ORDER BY ch.bom_para, ch.id", args)]


def mudar_situacao(con, cheque_id: int, nova: str, data=None) -> str:
    """Muda a situação. Compensar (baixar) grava a data da baixa e baixa a conta ligada; sair de compensado
    (devolvido, de volta à carteira ou ao depósito) estorna essa baixa."""
    ch = con.execute("SELECT * FROM cheques WHERE id = ?", (cheque_id,)).fetchone()
    if ch is None:
        raise ErroNegocio(f"o cheque {cheque_id} não existe")
    if nova not in SITUACOES or nova not in _PODE[ch["situacao"]]:
        raise ErroNegocio(f"cheque {ch['situacao']} não pode ir para {nova}")
    baixa = ch["data_baixa"]
    if nova == "compensado":
        baixa = _data(data or date.today().isoformat(), "data da baixa")
        if ch["emissao"] and baixa < ch["emissao"][:10]:
            raise ErroNegocio("a data da baixa não pode ser anterior à emissão do cheque")
        if ch["titulo_id"]:
            financeiro.receber_titulo(con, ch["titulo_id"], ch["valor"], baixa, restante="restante", forma="cheque")
    if ch["situacao"] == "compensado":
        baixa = None
        if ch["titulo_id"]:
            financeiro.estornar_recebimento(con, ch["titulo_id"])
    con.execute("UPDATE cheques SET situacao = ?, data_baixa = ? WHERE id = ?", (nova, baixa, cheque_id))
    con.commit()
    return nova


def excluir(con, cheque_id: int) -> None:
    """Exclui. Cheque baixado não: como no original, primeiro estorna a baixa."""
    ch = con.execute("SELECT situacao, titulo_id FROM cheques WHERE id = ?", (cheque_id,)).fetchone()
    if ch is None:
        raise ErroNegocio(f"o cheque {cheque_id} não existe")
    if ch["situacao"] == "compensado":
        raise ErroNegocio("cheque baixado não pode ser excluído: estorne a baixa antes")
    con.execute("DELETE FROM cheques WHERE id = ?", (cheque_id,))
    con.commit()


def relatorio_periodo(con, de=None, ate=None, **_o) -> dict:
    """Relatório do manual: quantidade e total de cheques recebidos (emissão), baixados (data da baixa) e
    a receber (pendentes com bom para) no período."""
    from opensac_core.relatorios_gerais import _periodo, _pronto
    de, ate = _periodo(de, ate)
    def um(rotulo, sql):
        n, total = con.execute(f"SELECT COUNT(*), COALESCE(SUM(valor), 0) FROM cheques WHERE {sql}", (de, ate)).fetchone()
        return {"grupo": rotulo, "quantidade": n, "total": round(total, 2)}
    linhas = [um("Recebidos (emitidos no período)", "emissao BETWEEN ? AND ?"),
              um("Baixados (compensados no período)", "situacao = 'compensado' AND data_baixa BETWEEN ? AND ?"),
              um("A receber (bom para no período)", "situacao IN ('carteira', 'depositado') AND bom_para BETWEEN ? AND ?")]
    br = lambda iso: "/".join(reversed(iso.split("-")))  # noqa: E731
    return _pronto("Cheques recebidos, baixados e a receber", [("grupo", "Cheques", "texto"), ("quantidade", "Quantidade", "num"),
                                                               ("total", "Total", "brl")], linhas, (), f"{br(de)} a {br(ate)}")


def _numeros(dados: dict, quantos: int) -> list[str]:
    """Número do 1º cheque e os seguintes (000123, 000124…), mantendo os zeros à esquerda."""
    numero = str(dados.get("numero") or "").strip()
    if not numero:
        raise ErroNegocio("informe o número do cheque")
    if quantos == 1:
        return [numero]
    if not numero.isdigit():
        raise ErroNegocio("com várias parcelas o número do cheque deve ter só dígitos (os seguintes são numerados em sequência)")
    return [str(int(numero) + i).zfill(len(numero)) for i in range(quantos)]


def conferir_da_venda(con, dados: dict, quantos: int) -> None:
    """Confere os dados do cheque antes de gravar a venda (assim não fica venda sem o cheque)."""
    for numero in _numeros(dados, quantos):
        if con.execute("SELECT 1 FROM cheques WHERE banco = ? AND agencia = ? AND conta = ? AND numero = ?",
                       (dados.get("banco", ""), dados.get("agencia", ""), dados.get("conta", ""), numero)).fetchone():
            raise ErroNegocio(f"o cheque nº {numero} (banco, agência e conta) já foi cadastrado")


def da_venda(con, venda_id: int, dados: dict) -> list[int]:
    """Configurações gerais > Vendas > “Solicitar dados adicionais… cheque”: grava em Cheques recebidos o cheque da
    venda à vista ou um por parcela do pré-datado (bom para = vencimento, ligado à parcela)."""
    v = con.execute("SELECT cliente_id, total, data, forma_pagamento FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    if v is None or v["forma_pagamento"] not in ("cheque", "cheque_pre"):
        return []
    parcelas = con.execute("SELECT id, valor, vencimento FROM titulos WHERE tipo = 'receber' AND origem_id = ? ORDER BY parcela",
                           (venda_id,)).fetchall() if v["forma_pagamento"] == "cheque_pre" else []
    partes = [(p["valor"], p["vencimento"], p["id"]) for p in parcelas] or [(v["total"], v["data"], None)]
    comum = {k: str(dados.get(k) or "").strip() for k in ("emitente", "banco", "agencia", "conta")}
    return [criar(con, valor, bom, numero=numero, cliente_id=v["cliente_id"], titulo_id=titulo, emissao=v["data"],
                  venda_id=venda_id, documento=str(dados.get("documento") or "").strip(), **comum)
            for (valor, bom, titulo), numero in zip(partes, _numeros(dados, len(partes)), strict=True)]
