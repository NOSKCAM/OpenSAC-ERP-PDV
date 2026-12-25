"""Boleto bancário: cobranças (contrato com o banco), emissão a partir das contas a receber, Receber boleto
(pelo nosso número do extrato de cobrança) e consulta. Como no original; o recebimento usa a mesma baixa das
contas a receber (juro, desconto, restante) e lança a entrada na conta bancária da cobrança."""
from datetime import date

from opensac_core import boleto_internet, financeiro, integracoes
from opensac_core.boleto import ErroBoleto, codigo_barras, linha_digitavel
from opensac_core.boleto_bancos import BANCOS, DadosCobranca, nosso_numero
from opensac_core.boleto_internet import BANCOS_INTERNET
from opensac_core.integracoes import ErroIntegracao
from opensac_core.servicos import ErroNegocio

CAMPOS_COBRANCA = ("nome", "banco", "conta_bancaria_id", "agencia", "agencia_dv", "conta", "conta_dv", "carteira",
                   "cedente", "modalidade", "registrada", "proximo_numero", "juro_mensal", "multa", "ativo", "especie", "aceite",
                   "numero_minimo", "numero_maximo", "numeracao", "internet", "producao", "variacao")
NOMES = {**BANCOS, **BANCOS_INTERNET}
VIVOS_NO_BANCO = ("registrado", "processando", "incerto", "enviando")


def listar_cobrancas(con, ativas: bool = False) -> list[dict]:
    sql = "SELECT * FROM cobrancas_bancarias" + (" WHERE ativo = 1" if ativas else "") + " ORDER BY nome"
    return [dict(r) | {"banco_nome": NOMES.get(r["banco"], ""), "chaves_preenchidas": integracoes.preenchidas(boleto_internet.nome_segredo(r["id"]))
                       if r["internet"] else []} for r in con.execute(sql)]


def _cobranca(con, cobranca_id: int):
    c = con.execute("SELECT * FROM cobrancas_bancarias WHERE id = ?", (cobranca_id,)).fetchone()
    if c is None:
        raise ErroNegocio("cobrança bancária não encontrada")
    return c


def _dados(c) -> DadosCobranca:
    return DadosCobranca(c["banco"], c["agencia"] or "", c["conta"] or "", c["carteira"] or "", c["cedente"] or "",
                         c["modalidade"] or "01", bool(c["registrada"]))


def salvar_cobranca(con, dados: dict, cobranca_id: int | None = None) -> int:
    d = {k: dados.get(k) for k in CAMPOS_COBRANCA if k in dados}
    if not str(d.get("nome") or "").strip():
        raise ErroNegocio("informe o nome da cobrança")
    banco = str(d.get("banco") or "").strip().zfill(3)
    antes = dict(_cobranca(con, cobranca_id)) if cobranca_id else {"internet": banco in BANCOS_INTERNET, "producao": 1}
    d["internet"], d["producao"] = (int(bool(d.get(k, antes[k]))) for k in ("internet", "producao"))  # quem não manda não muda
    if d["internet"] and not boleto_internet.campos(banco):
        raise ErroNegocio("pela internet, só: " + ", ".join(f"{k} {NOMES[k]}" for k in sorted(boleto_internet.POR_BANCO)))
    if not d["internet"] and banco in BANCOS_INTERNET:
        raise ErroNegocio(f"o {NOMES[banco]} só tem boleto registrado pela internet: marque essa opção")
    if d["internet"]:
        d["numeracao"] = "manual"  # o banco não aceita repetir número: cada boleto precisa de um novo
    if banco not in NOMES:
        raise ErroNegocio("banco não aceito para boleto. Aceitos: " + ", ".join(f"{k} {v}" for k, v in NOMES.items()))
    d["banco"] = banco
    for k in d.keys() & {"registrada", "ativo"}:
        d[k] = int(d[k] not in (None, "", 0, "0", False))
    for k, nome in (("juro_mensal", "juro ao mês"), ("multa", "multa")):
        if k in d:
            try:
                d[k] = float(d[k] or 0)
            except (TypeError, ValueError):
                raise ErroNegocio(f"{nome}: informe um número") from None
            if not 0 <= d[k] <= 100:
                raise ErroNegocio(f"{nome}: entre 0 e 100%")
    if "proximo_numero" in d:
        d["proximo_numero"] = int(d["proximo_numero"] or 1)
    if int(d.get("proximo_numero") or 1) < 1:
        raise ErroNegocio("o próximo número do boleto precisa ser 1 ou mais")
    minimo, maximo = int(d.get("numero_minimo") or 1), int(d.get("numero_maximo") or 0)
    if "numero_minimo" in d or "numero_maximo" in d:
        d["numero_minimo"], d["numero_maximo"] = max(minimo, 1), max(maximo, 0)
        if maximo and maximo < minimo:
            raise ErroNegocio("o número máximo precisa ser maior que o mínimo (0 = sem máximo)")
        if "proximo_numero" in d and int(d["proximo_numero"]) < minimo:
            d["proximo_numero"] = minimo  # a numeração do banco começa no mínimo
    if d.get("numeracao", "manual") not in ("manual", "automatica"):
        raise ErroNegocio("numeração: automatica (nº do boleto = código da conta a receber) ou manual (faixa do banco)")
    if str(d.get("aceite") or "").upper() not in ("", "S", "N"):
        raise ErroNegocio("aceite: S, N ou vazio (vazio = o das Configurações gerais)")
    if "aceite" in d:
        d["aceite"] = str(d["aceite"] or "").upper()
    if len(str(d.get("especie") or "")) > 5:
        raise ErroNegocio("espécie do documento: até 5 letras (DM, NP, RC, DS…)")
    if cobranca_id:
        if (antes["internet"] and any(str(d.get(k, antes[k]) or "") != str(antes[k] or "") for k in ("banco", "internet", "producao", "cedente", "modalidade"))
                and con.execute(f"SELECT 1 FROM boletos WHERE cobranca_id = ? AND cancelado = 0 AND recebido_em IS NULL AND situacao_banco IN "
                                f"({', '.join('?' * len(VIVOS_NO_BANCO))})", (cobranca_id, *VIVOS_NO_BANCO)).fetchone()):
            raise ErroNegocio("há boleto em aberto registrado no banco por esta cobrança: receba ou cancele antes de mudar o banco ou o contrato")
    try:  # confere agora se os dados bastam para montar um boleto (melhor que descobrir na hora de imprimir)
        d["internet"] or nosso_numero(DadosCobranca(banco, str(d.get("agencia") or ""), str(d.get("conta") or ""), str(d.get("carteira") or ""),
                                   str(d.get("cedente") or ""), str(d.get("modalidade") or "01")), 1)
    except ErroBoleto as e:
        raise ErroNegocio(str(e)) from None
    if cobranca_id:
        if con.execute("SELECT 1 FROM boletos WHERE cobranca_id = ? AND numero >= ?",
                                       (cobranca_id, int(d.get("proximo_numero") or 1))).fetchone():
            raise ErroNegocio("já existe boleto com esse número ou maior nesta cobrança: o próximo número não pode voltar")
        con.execute(f"UPDATE cobrancas_bancarias SET {', '.join(f'{k} = ?' for k in d)} WHERE id = ?",
                    (*d.values(), cobranca_id))
    else:
        cobranca_id = con.execute(f"INSERT INTO cobrancas_bancarias ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})",
                                  tuple(d.values())).lastrowid
    con.commit()
    return cobranca_id


def emitir(con, titulo_ids: list[int], cobranca_id: int, hoje: str | None = None) -> list[dict]:
    """Gera (ou devolve o já gerado) boleto de cada conta a receber em aberto, numerando pela cobrança."""
    c = _cobranca(con, cobranca_id)
    if not c["ativo"]:
        raise ErroNegocio("esta cobrança bancária está inativa")
    hoje = hoje or date.today().isoformat()
    ids = []
    for tid in titulo_ids:
        t = con.execute("SELECT * FROM titulos WHERE id = ?", (tid,)).fetchone()
        if t is None or t["tipo"] != "receber":
            raise ErroNegocio(f"conta a receber {tid} não encontrada")
        if t["quitado"]:
            raise ErroNegocio(f"a conta {tid} já foi recebida: não precisa de boleto")
        saldo = round(t["valor"] - t["pago"], 2)
        ja = con.execute("SELECT id FROM boletos WHERE titulo_id = ? AND cobranca_id = ? AND cancelado = 0 "
                         "AND recebido_em IS NULL AND vencimento = ? AND abs(valor - ?) < 0.005",
                         (tid, cobranca_id, t["vencimento"], saldo)).fetchone()
        if ja:  # reimpressão: o mesmo boleto, mesmo número (nunca dois boletos vivos para a mesma conta)
            ids.append(ja["id"])
            continue
        for velho in con.execute("SELECT id FROM boletos WHERE titulo_id = ? AND cancelado = 0 AND recebido_em IS NULL "
                                 "AND situacao_banco IS NOT NULL", (tid,)).fetchall():
            cancelar(con, velho["id"])  # o registrado sai do banco antes: nunca dois boletos valendo para a mesma conta
        con.execute("UPDATE boletos SET cancelado = 1 WHERE titulo_id = ? AND cancelado = 0 AND recebido_em IS NULL", (tid,))
        automatica = c["numeracao"] == "automatica"  # como no original: o nº do boleto é o código da conta a receber
        numero = tid if automatica else con.execute("SELECT proximo_numero FROM cobrancas_bancarias WHERE id = ?",
                                                    (cobranca_id,)).fetchone()[0]
        if not automatica and c["numero_maximo"] and numero > c["numero_maximo"]:
            con.rollback()
            raise ErroNegocio(f"acabou a faixa de números desta cobrança (máximo {c['numero_maximo']}): peça uma faixa nova ao "
                              "banco e mude em Cadastro > Cobranças bancárias")
        try:
            nn, livre = nosso_numero(_dados(c), numero) if not c["internet"] else ("", "")
            barras = codigo_barras(c["banco"], date.fromisoformat(t["vencimento"]), saldo, livre) if livre else ""
        except ErroBoleto as e:
            con.rollback()
            raise ErroNegocio(str(e)) from None
        dados = (nn, hoje, t["vencimento"], saldo, barras, linha_digitavel(barras) if barras else "")
        usado = con.execute("SELECT id, titulo_id, cancelado FROM boletos WHERE cobranca_id = ? AND numero = ?",
                            (cobranca_id, numero)).fetchone()
        if usado and not (usado["cancelado"] and usado["titulo_id"] == tid):
            con.rollback()
            raise ErroNegocio(f"o número {numero} já foi usado por outro boleto desta cobrança: confira a numeração")
        if usado:  # automática: a mesma conta ganha de novo o mesmo número (valor ou vencimento mudou)
            con.execute("UPDATE boletos SET nosso_numero = ?, emissao = ?, vencimento = ?, valor = ?, codigo_barras = ?, "
                        "linha_digitavel = ?, cancelado = 0, recebido_em = NULL, valor_recebido = NULL WHERE id = ?",
                        (*dados, usado["id"]))
            ids.append(usado["id"])
        else:
            ids.append(con.execute(
                "INSERT INTO boletos (titulo_id, cobranca_id, numero, nosso_numero, emissao, vencimento, valor, codigo_barras, "
                "linha_digitavel, situacao_banco) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (tid, cobranca_id, numero, *dados, "novo" if c["internet"] else None)).lastrowid)
        if not automatica:
            con.execute("UPDATE cobrancas_bancarias SET proximo_numero = ? WHERE id = ?", (numero + 1, cobranca_id))
    con.commit()
    return [registrar(con, i) if c["internet"] else obter(con, i) for i in ids]


# ---------- boleto registrado pela internet ----------
def _gravar_do_banco(con, boleto_id: int, r: dict) -> None:
    con.execute("UPDATE boletos SET id_banco = COALESCE(?, id_banco), nosso_numero = COALESCE(NULLIF(?, ''), nosso_numero), "
                "codigo_barras = COALESCE(NULLIF(?, ''), codigo_barras), linha_digitavel = COALESCE(NULLIF(?, ''), linha_digitavel), "
                "pix = COALESCE(NULLIF(?, ''), pix), situacao_banco = ?, motivo_banco = NULL WHERE id = ?",
                (r.get("id_banco"), r.get("nosso_numero"), _numeros(r.get("codigo_barras")), r.get("linha_digitavel"), r.get("pix"),
                 r["situacao"], boleto_id))
    con.commit()


def _numeros(texto) -> str:
    return "".join(c for c in str(texto or "") if c.isdigit())


def registrar(con, boleto_id: int) -> dict:
    """Manda o boleto para o banco. Não levanta erro: o motivo fica no boleto, para corrigir e registrar de novo."""
    d = obter(con, boleto_id)
    if d["situacao"] != "aberto" or d["situacao_banco"] not in ("novo", "erro", "incerto", "enviando"):
        return d
    cobranca = dict(_cobranca(con, d["cobranca_id"]))
    if d["situacao_banco"] in ("novo", "erro") and not con.execute(
            "UPDATE boletos SET situacao_banco = 'enviando' WHERE id = ? AND situacao_banco IN ('novo', 'erro')", (boleto_id,)).rowcount:
        return obter(con, boleto_id)  # outro computador está registrando
    con.commit()
    try:
        banco = boleto_internet.abrir(cobranca)
        # caiu no meio da outra vez: pergunta ao banco antes, para não registrar dois
        achado = banco.procurar(d) if d["situacao_banco"] in ("incerto", "enviando") else None
        _gravar_do_banco(con, boleto_id, achado or banco.registrar(d))
    except ErroNegocio as e:
        duvida = d["situacao_banco"] in ("incerto", "enviando") or getattr(e, "incerto", False)
        con.execute("UPDATE boletos SET situacao_banco = ?, motivo_banco = ? WHERE id = ?", ("incerto" if duvida else "erro", str(e)[:300], boleto_id))
        con.commit()
    return obter(con, boleto_id)


def conferir_para_imprimir(boletos: list[dict]) -> None:
    for b in boletos:
        if b["situacao_banco"] and not b["linha_digitavel"]:
            raise ErroNegocio(f"o boleto {b['numero']} ainda não foi registrado no banco"
                              + (f": {b['motivo_banco']}" if b["motivo_banco"] else ": use Conciliar daqui a pouco"))


def _cancelar_no_banco(con, d: dict) -> None:
    if d["situacao_banco"] not in VIVOS_NO_BANCO:
        return
    banco = boleto_internet.abrir(dict(_cobranca(con, d["cobranca_id"])))
    if d["situacao_banco"] in ("incerto", "enviando"):
        try:
            achado = banco.procurar(d)
        except ErroIntegracao:
            raise
        except ErroNegocio:  # este banco não sabe procurar: a pessoa já conferiu no site dele
            return
        if achado is None or achado["situacao"] == "cancelado":
            return
        d = d | {"id_banco": achado["id_banco"]}
    banco.cancelar(d)


def mudar_vencimento(con, boleto_id: int, vencimento: str) -> dict:
    """Só boleto registrado: muda no banco, no boleto e na conta a receber."""
    d = obter(con, boleto_id)
    if d["situacao"] != "aberto" or d["situacao_banco"] != "registrado":
        raise ErroNegocio("só dá para mudar o vencimento de boleto em aberto registrado no banco pela internet")
    try:
        novo = date.fromisoformat(vencimento)
    except ValueError:
        raise ErroNegocio("vencimento inválido") from None
    if novo < date.today():
        raise ErroNegocio("o novo vencimento não pode ser no passado")
    banco = boleto_internet.abrir(dict(_cobranca(con, d["cobranca_id"])))
    if not banco.MUDA_VENCIMENTO:
        raise ErroNegocio(f"o {banco.NOME} não deixa mudar o vencimento por aqui: cancele o boleto, mude a conta e gere outro")
    banco.mudar_vencimento(d, novo.isoformat())
    con.execute("UPDATE boletos SET vencimento = ? WHERE id = ?", (novo.isoformat(), boleto_id))
    con.execute("UPDATE titulos SET vencimento = ? WHERE id = ?", (novo.isoformat(), d["titulo_id"]))
    con.commit()
    _gravar_do_banco(con, boleto_id, banco.consultar(d))  # o código de barras muda junto com o vencimento
    return obter(con, boleto_id)


def conciliar(con, cobranca_id: int | None = None, limite: int = 300) -> dict:
    """Pergunta ao banco como está cada boleto em aberto: o pago é recebido (e entra na conta bancária), o cancelado sai."""
    r = {"conferidos": 0, "pagos": 0, "valor": 0.0, "cancelados": 0, "problemas": []}
    for c in con.execute("SELECT * FROM cobrancas_bancarias WHERE internet = 1 AND (? IS NULL OR id = ?)", (cobranca_id, cobranca_id)).fetchall():
        banco = boleto_internet.abrir(dict(c))
        for l in con.execute(f"SELECT id FROM boletos WHERE cobranca_id = ? AND cancelado = 0 AND recebido_em IS NULL AND situacao_banco IN "
                             f"({', '.join('?' * len(VIVOS_NO_BANCO))}) ORDER BY vencimento LIMIT ?", (c["id"], *VIVOS_NO_BANCO, limite)).fetchall():
            d = obter(con, l["id"])
            try:
                achado = banco.consultar(d) if d["id_banco"] else banco.procurar(d)
                if achado is None:
                    con.execute("UPDATE boletos SET situacao_banco = 'erro', motivo_banco = 'o banco não tem este boleto: registre de novo' WHERE id = ?", (d["id"],))
                    con.commit()
                    continue
                r["conferidos"] += 1
                if achado["situacao"] == "pago":
                    r["valor"] = round(r["valor"] + _baixar_pago(con, d, achado, r["problemas"]), 2)
                    r["pagos"] += 1
                _gravar_do_banco(con, d["id"], achado)
                if achado["situacao"] == "cancelado":
                    con.execute("UPDATE boletos SET cancelado = 1 WHERE id = ?", (d["id"],))
                    con.commit()
                    r["cancelados"] += 1
            except ErroNegocio as e:
                con.rollback()
                r["problemas"].append(f"boleto {d['numero']}: {e}")
                if isinstance(e, ErroIntegracao) and not e.status:  # sem internet: não adianta insistir em um por um
                    return r
        con.execute("UPDATE cobrancas_bancarias SET conciliado_em = ? WHERE id = ?", (date.today().isoformat(), c["id"]))
        con.commit()
    return r


def _baixar_pago(con, d: dict, achado: dict, problemas: list[str]) -> float:
    if not achado.get("valor_pago"):
        problemas.append(f"boleto {d['numero']}: o banco não disse o valor pago; foi baixado pelo valor do boleto, confira no extrato")
    valor = round(float(achado.get("valor_pago") or d["valor"]), 2)
    saldo = con.execute("SELECT valor - pago FROM titulos WHERE id = ?", (d["titulo_id"],)).fetchone()[0]
    completo = valor >= round(saldo, 2) - 0.005  # quem cobra juro e multa é o banco: o que veio a mais é juro
    receber(con, d["id"], valor, achado.get("pago_em"), 0.0 if completo else None, "juro" if completo else "restante")
    return valor


def obter(con, boleto_id: int) -> dict:
    b = con.execute(
        "SELECT b.*, t.parte, t.documento, t.origem_id AS venda_id, t.parcela, t.quitado, t.juro_mensal, "
        "c.nome AS cobranca, c.banco, c.carteira, c.agencia, c.agencia_dv, c.conta, c.conta_dv, c.cedente, "
        "c.conta_bancaria_id, c.multa, c.especie, c.aceite FROM boletos b JOIN titulos t ON t.id = b.titulo_id "
        "JOIN cobrancas_bancarias c ON c.id = b.cobranca_id WHERE b.id = ?", (boleto_id,)).fetchone()
    if b is None:
        raise ErroNegocio("boleto não encontrado")
    d = dict(b)
    cli = con.execute("SELECT * FROM clientes WHERE id = ?", (d["parte"],)).fetchone()
    d["cliente"] = dict(cli) if cli else {"nome": "cliente não identificado"}
    d["situacao"] = "cancelado" if d["cancelado"] else "recebido" if d["recebido_em"] else "aberto"
    return d


def localizar(con, cobranca_id: int, numero: int, data: str | None = None) -> dict:
    """Receber boleto: acha pelo número (nosso número do extrato) e já calcula o juro até a data do recebimento."""
    b = con.execute("SELECT id FROM boletos WHERE cobranca_id = ? AND numero = ?", (cobranca_id, numero)).fetchone()
    if b is None:
        raise ErroNegocio("nenhum boleto com esse número nesta cobrança")
    d = obter(con, b["id"])
    if d["situacao"] == "aberto" and not d["quitado"]:
        d["calculo"] = financeiro.calcular(con, d["titulo_id"], data)
    return d


def receber(con, boleto_id: int, valor: float, data: str | None = None, juro_mensal: float | None = None,
            restante: str | None = None) -> dict:
    d = obter(con, boleto_id)
    if d["situacao"] != "aberto":
        raise ErroNegocio(f"este boleto está {d['situacao']}")
    r = financeiro.receber_titulo(con, d["titulo_id"], valor, data, 0.0, restante, juro_mensal, "deposito", do_boleto=True)
    dia = (data or date.today().isoformat())
    con.execute("UPDATE boletos SET recebido_em = ?, valor_recebido = ? WHERE id = ?", (dia, r["recebido"], boleto_id))
    if d["conta_bancaria_id"]:  # o dinheiro do boleto cai na conta do banco da cobrança
        con.execute("INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor) VALUES (?,?,?,?)",
                    (d["conta_bancaria_id"], dia, f"Boleto {d['nosso_numero']} - {d['cliente'].get('nome', '')}"[:120],
                     r["recebido"]))
    con.commit()
    return r


def cancelar(con, boleto_id: int) -> None:
    d = obter(con, boleto_id)
    if d["situacao"] == "recebido":
        raise ErroNegocio("boleto já recebido: estorne o recebimento na conta a receber antes")
    if d["situacao"] == "cancelado":
        return
    _cancelar_no_banco(con, d)
    con.execute("UPDATE boletos SET cancelado = 1, situacao_banco = CASE WHEN situacao_banco IS NULL THEN NULL ELSE 'cancelado' END WHERE id = ?",
                (boleto_id,))
    con.commit()


def consultar(con, filtros: dict, limite: int = -1) -> list[dict]:
    """Consultas > Boletos bancários: por emissão, vencimento, recebimento, cobrança, faixa de número e situação."""
    onde, args = [], []
    for campo in ("emissao", "vencimento", "recebido_em"):
        if filtros.get(f"{campo}_de"):
            onde.append(f"b.{campo} >= ?"); args.append(filtros[f"{campo}_de"])
        if filtros.get(f"{campo}_ate"):
            onde.append(f"b.{campo} <= ?"); args.append(filtros[f"{campo}_ate"])
    if filtros.get("cobranca_id"):
        onde.append("b.cobranca_id = ?"); args.append(int(filtros["cobranca_id"]))
    if filtros.get("numero_de"):
        onde.append("b.numero >= ?"); args.append(int(filtros["numero_de"]))
    if filtros.get("numero_ate"):
        onde.append("b.numero <= ?"); args.append(int(filtros["numero_ate"]))
    if filtros.get("titulo_id"):
        onde.append("b.titulo_id = ?"); args.append(int(filtros["titulo_id"]))
    # aba Cliente do original: nome (parte), grupo, UF, localidade e país
    por_cliente = []
    if str(filtros.get("cliente") or "").strip():
        por_cliente.append("cl.nome LIKE ?"); args.append(f"%{str(filtros['cliente']).strip()}%")
    for campo in ("uf", "localidade", "pais"):
        if str(filtros.get(campo) or "").strip():
            por_cliente.append(f"cl.{campo} LIKE ?"); args.append(str(filtros[campo]).strip())
    if filtros.get("grupo_id"):
        por_cliente.append("cl.grupo_id = ?"); args.append(int(filtros["grupo_id"]))
    if por_cliente:
        onde.append("b.titulo_id IN (SELECT t.id FROM titulos t JOIN clientes cl ON cl.id = CAST(t.parte AS INTEGER) WHERE "
                    + " AND ".join(por_cliente) + ")")
    situacao = filtros.get("situacao")
    if situacao == "aberto":
        onde.append("b.cancelado = 0 AND b.recebido_em IS NULL")
    elif situacao == "recebido":
        onde.append("b.recebido_em IS NOT NULL")
    elif situacao == "cancelado":
        onde.append("b.cancelado = 1")
    sql = ("SELECT b.id FROM boletos b" + (" WHERE " + " AND ".join(onde) if onde else "")
           + " ORDER BY b.vencimento, b.numero LIMIT ?")
    return [obter(con, r["id"]) for r in con.execute(sql, (*args, limite))]
