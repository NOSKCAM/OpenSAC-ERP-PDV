"""Contas bancárias (e caixa) e o movimento de cada uma: entradas, saídas, transferências e extrato com saldo.

Saldo = saldo inicial + soma dos movimentos. O extrato nunca carrega a conta inteira: vem só o período pedido,
com o saldo anterior calculado numa soma só (rápido mesmo com anos de lançamentos).
"""
import hashlib
import html
import re
from datetime import date, datetime

from opensac_core.dinheiro import arredondar
from opensac_core.servicos import ErroNegocio


def _limite(con) -> int:
    """Linhas do extrato: todas (como no original) ou o limite ligado em Configurações > Relatórios."""
    from opensac_core.relatorios_gerais import limite_linhas
    return limite_linhas(con)


def _texto(valor, campo: str, obrigatorio: bool = False) -> str | None:
    texto = " ".join(str(valor or "").split())
    if obrigatorio and not texto:
        raise ErroNegocio(f"{campo} é obrigatório")
    return texto or None


def _data(texto) -> str:
    try:
        return date.fromisoformat(str(texto)).isoformat() if texto else date.today().isoformat()
    except ValueError:
        raise ErroNegocio(f"data inválida: {texto!r} (use AAAA-MM-DD)") from None


def _numero(valor) -> float:
    """Aceita 1234.5, "1234,50" e "1.234,50"."""
    texto = str(valor if valor is not None else "").strip().replace("R$", "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    return round(float(texto), 2)


def _valor(valor) -> float:
    try:
        v = _numero(valor)
    except (TypeError, ValueError):
        raise ErroNegocio("valor inválido") from None
    if v <= 0:
        raise ErroNegocio("o valor precisa ser maior que zero")
    return v


def _conta(con, conta_id) -> dict:
    c = con.execute("SELECT * FROM contas_bancarias WHERE id = ?", (int(conta_id),)).fetchone()
    if c is None:
        raise ErroNegocio("conta bancária não encontrada")
    return dict(c)


# ---------- contas ----------

def listar_contas(con, so_ativas: bool = False) -> list[dict]:
    from opensac_core import codigos
    onde = "WHERE c.ativo = 1" if so_ativas else ""
    linhas = [dict(l) for l in con.execute(
        "SELECT c.*, c.saldo_inicial + COALESCE((SELECT SUM(valor) FROM movimentos_bancarios m WHERE m.conta_id = c.id), 0) "
        f"AS saldo FROM contas_bancarias c {onde} ORDER BY c.nome COLLATE NOCASE")]
    bancos = {b["codigo"]: b["nome"] for b in codigos.listar(con, "banco")}  # nome do banco pelo código (manual)
    for l in linhas:
        l["banco_nome"] = bancos.get(str(l.get("banco") or "").strip().zfill(3), "") if l.get("banco") else ""
    return linhas


def salvar_conta(con, dados: dict, conta_id: int | None = None) -> int:
    nome = _texto(dados.get("nome"), "o nome da conta", True)
    try:
        inicial = _numero(dados.get("saldo_inicial") or 0)
    except ValueError:
        raise ErroNegocio("saldo inicial inválido") from None
    campos = (nome, _texto(dados.get("banco"), "banco"), _texto(dados.get("agencia"), "agência"),
              _texto(dados.get("numero"), "número"), inicial, 0 if dados.get("ativo") in (0, "0", False) else 1)
    repetida = con.execute("SELECT id FROM contas_bancarias WHERE nome = ? COLLATE NOCASE AND id <> ?",
                           (nome, conta_id or 0)).fetchone()
    if repetida:
        raise ErroNegocio(f"já existe uma conta chamada {nome}")
    if conta_id:
        _conta(con, conta_id)
        con.execute("UPDATE contas_bancarias SET nome=?, banco=?, agencia=?, numero=?, saldo_inicial=?, ativo=? WHERE id=?",
                    (*campos, int(conta_id)))
    else:
        conta_id = con.execute("INSERT INTO contas_bancarias (nome, banco, agencia, numero, saldo_inicial, ativo) "
                               "VALUES (?,?,?,?,?,?)", campos).lastrowid
    con.commit()
    return int(conta_id)


def excluir_conta(con, conta_id: int) -> None:
    _conta(con, conta_id)
    if con.execute("SELECT 1 FROM movimentos_bancarios WHERE conta_id = :c UNION ALL SELECT 1 FROM movimentos_cancelados WHERE conta_id = :c LIMIT 1",
                   {"c": int(conta_id)}).fetchone():
        raise ErroNegocio("a conta tem movimentos: desative-a em vez de excluir (o histórico fica guardado)")
    con.execute("DELETE FROM contas_bancarias WHERE id = ?", (int(conta_id),))
    con.commit()


# ---------- movimentos ----------

def lancar(con, conta_id: int, tipo: str, valor, descricao: str, data: str | None = None,
           documento: str | None = None, usuario: str | None = None, vencimento: str | None = None,
           compensacao: str | None = None) -> int:
    """tipo: credito (entra dinheiro) ou debito (sai dinheiro). data = emissão; vencimento vem igual à emissão;
    compensação vazia = pendente (como no original, preenche quando aparecer no extrato do banco)."""
    if tipo not in ("credito", "debito"):
        raise ErroNegocio("tipo inválido: use crédito ou débito")
    conta = _conta(con, conta_id)
    if not conta["ativo"]:
        raise ErroNegocio(f"a conta {conta['nome']} está desativada")
    from opensac_core import configuracao
    descricao = configuracao.conferir_texto(con, "banco_historico", " ".join(str(descricao or "").split()))
    v = _valor(valor) * (1 if tipo == "credito" else -1)
    emissao = _data(data)
    mid = con.execute("INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor, documento, usuario, vencimento, compensacao) "
                      "VALUES (?,?,?,?,?,?,?,?)", (conta["id"], emissao, _texto(descricao, "a descrição", True), v,
                                                   _texto(documento, "documento"), usuario, _data(vencimento or emissao),
                                                   _data(compensacao) if compensacao else None)).lastrowid
    con.commit()
    return int(mid)


NO_BANCO = {"pix": "PIX RECEBIDO", "deposito": "DEPÓSITO RECEBIDO", "transferencia": "TRANSFERÊNCIA RECEBIDA"}


def conta_do_pix(con) -> int | None:
    """Conta que recebe Pix, depósito e transferência: a escolhida nas configurações ou, sem escolha, a única conta ativa.
    Com várias contas e nenhuma escolhida não lança nada (melhor faltar do que cair na conta errada)."""
    from opensac_core import configuracao
    escolhida = configuracao.obter(con, "pix_conta_id")
    ativas = [r[0] for r in con.execute("SELECT id FROM contas_bancarias WHERE ativo = 1 ORDER BY id")]
    if str(escolhida or "").isdigit():
        return int(escolhida) if int(escolhida) in ativas else None
    return ativas[0] if len(ativas) == 1 else None


def lancar_sozinho(con, forma: str, valor: float, data: str, venda_id: int | None = None, titulo_id: int | None = None,
                   compra_id: int | None = None, saida: bool = False) -> int | None:
    """Como no original: Pix, depósito e transferência entram sozinhos na conta bancária, já compensados e presos à venda,
    à conta recebida/paga ou à compra. Sem commit: faz parte da gravação de quem chamou."""
    conta = conta_do_pix(con) if forma in NO_BANCO and valor > 0 else None
    if conta is None:
        return None
    rotulo, numero = ("VENDA", venda_id) if venda_id else ("COMPRA", compra_id) if compra_id else ("CONTA", titulo_id)
    texto = NO_BANCO[forma].replace("RECEBID", "ENVIAD") if saida else NO_BANCO[forma]
    dia = str(data)[:10]
    return con.execute(
        "INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor, documento, vencimento, compensacao, venda_id, titulo_id, "
        "compra_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (conta, dia, f"{texto}, {rotulo}: {numero}", round(-valor if saida else valor, 2), str(numero), dia, dia, venda_id, titulo_id,
         compra_id)).lastrowid


def transferir(con, origem: int, destino: int, valor, data: str | None = None, descricao: str | None = None,
               usuario: str | None = None) -> tuple[int, int]:
    if int(origem) == int(destino):
        raise ErroNegocio("escolha duas contas diferentes")
    co, cd = _conta(con, origem), _conta(con, destino)
    v, dia = _valor(valor), _data(data)
    texto = _texto(descricao, "descrição") or "Transferência"
    with con:  # as duas pernas entram juntas ou nenhuma entra
        a = con.execute("INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor, usuario, vencimento, compensacao) "
                        "VALUES (?,?,?,?,?,?,?)", (co["id"], dia, f"{texto} para {cd['nome']}", -v, usuario, dia, dia)).lastrowid
        b = con.execute("INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor, transferencia, usuario, vencimento, "
                        "compensacao) VALUES (?,?,?,?,?,?,?,?)",
                        (cd["id"], dia, f"{texto} de {co['nome']}", v, a, usuario, dia, dia)).lastrowid
        con.execute("UPDATE movimentos_bancarios SET transferencia = ? WHERE id = ?", (b, a))
    return int(a), int(b)


def excluir_movimento(con, movimento_id: int) -> int:
    """Apaga o lançamento (e a outra perna, se for transferência). Devolve quantos apagou."""
    m = con.execute("SELECT id, transferencia, compensacao, venda_id, titulo_id, compra_id, "
                    "(SELECT compra_id FROM compra_transportes x WHERE x.id = transporte_id) transporte_da FROM movimentos_bancarios WHERE id = ?", (int(movimento_id),)).fetchone()
    if m is None:
        raise ErroNegocio("lançamento não encontrado")
    dono = next((f"{nome} {m[c]}" for c, nome in (("venda_id", "da venda"), ("titulo_id", "da conta"), ("compra_id", "da compra"),
                                                 ("transporte_da", "do transporte da compra"))
                 if m[c]), None)
    if dono:
        raise ErroNegocio(f"este lançamento veio {dono}: estorne lá, que ele sai daqui sozinho")
    ids = [m["id"]] + ([m["transferencia"]] if m["transferencia"] else [])
    if m["compensacao"] and not m["transferencia"]:  # transferência já nasce compensada: apaga as duas pernas
        raise ErroNegocio("lançamento compensado não pode ser excluído: estorne a compensação antes")  # como no original
    with con:
        con.execute(f"DELETE FROM movimentos_bancarios WHERE id IN ({','.join('?' * len(ids))})", ids)
    return len(ids)


def _origem(m) -> str | None:
    """De onde o lançamento veio, quando o programa criou sozinho: 'da venda 12', 'da compra 3'…"""
    return next((f"{nome} {m[c]}" for c, nome in (("venda_id", "da venda"), ("titulo_id", "da conta"), ("compra_id", "da compra"),
                                                 ("transporte_id", "do transporte de compra")) if m[c]), None)


def _movimento(con, movimento_id: int) -> dict:
    m = con.execute("SELECT * FROM movimentos_bancarios WHERE id = ?", (int(movimento_id),)).fetchone()
    if m is None:
        raise ErroNegocio("lançamento não encontrado")
    return dict(m)


def alterar(con, movimento_id: int, dados: dict) -> None:
    """Como no original: pendente muda tudo (o que veio de venda, conta ou compra não muda valor nem conta); compensado só o histórico."""
    from opensac_core import configuracao
    m = _movimento(con, movimento_id)
    novo = {}
    if "descricao" in dados:
        texto = configuracao.conferir_texto(con, "banco_historico", " ".join(str(dados["descricao"] or "").split()))
        novo["descricao"] = _texto(texto, "a descrição", True)
    if "documento" in dados:
        novo["documento"] = _texto(dados["documento"], "documento")
    for campo in ("data", "vencimento"):
        if dados.get(campo):
            novo[campo] = _data(dados[campo])
    if dados.get("valor") not in (None, ""):
        tipo = dados.get("tipo") or ("credito" if m["valor"] > 0 else "debito")
        if tipo not in ("credito", "debito"):
            raise ErroNegocio("tipo inválido: use crédito ou débito")
        novo["valor"] = _valor(dados["valor"]) * (1 if tipo == "credito" else -1)
    if dados.get("conta_id"):
        novo["conta_id"] = _conta(con, dados["conta_id"])["id"]
    novo = {k: v for k, v in novo.items() if v != m[k]}
    if not novo:
        return
    if m["compensacao"] and set(novo) - {"descricao"}:
        raise ErroNegocio("movimento bancário já compensado: só o histórico pode mudar (estorne a compensação para mudar o resto)")
    if set(novo) & {"valor", "conta_id"} and (_origem(m) or m["transferencia"]):
        raise ErroNegocio(f"o valor e a conta deste lançamento vêm {_origem(m) or 'da transferência'} e não mudam aqui")
    with con:
        con.execute(f"UPDATE movimentos_bancarios SET {', '.join(f'{k} = ?' for k in novo)}, alterado = 1 WHERE id = ?",
                    (*novo.values(), m["id"]))


def origem(con, movimento_id: int) -> dict:
    """Consultas > Consultar origem: a venda ou a compra (com os itens) que criou o lançamento."""
    from opensac_core import contas
    m = _movimento(con, movimento_id)
    if m["titulo_id"]:
        return contas.itens_da_origem(con, m["titulo_id"])
    compra = m["compra_id"] or con.execute("SELECT (SELECT compra_id FROM compra_transportes WHERE id = ?)", (m["transporte_id"],)).fetchone()[0]
    if not (m["venda_id"] or compra):
        raise ErroNegocio("este lançamento foi feito à mão: não veio de venda nem de compra")
    return contas.itens_de(con, "venda" if m["venda_id"] else "compra", m["venda_id"] or compra)


_GUARDA = "conta_id, data, descricao, valor, documento, vencimento, ofx_chave, usuario, criado_em, sac_id, alterado"


def cancelar(con, movimento_id: int, usuario: str | None = None) -> int:
    """Opções > Cancelar lançamento: sai do extrato e do saldo, compensado ou não, e continua guardado. Devolve quantos (transferência = 2)."""
    m = _movimento(con, movimento_id)
    if _origem(m):
        raise ErroNegocio(f"este lançamento veio {_origem(m)}: estorne lá, que ele sai daqui sozinho")
    ids = [m["id"]] + ([m["transferencia"]] if m["transferencia"] else [])
    with con:
        par = None
        for i in ids:
            novo = con.execute(f"INSERT INTO movimentos_cancelados ({_GUARDA}, par, cancelado_por) SELECT {_GUARDA}, ?, ? "
                               "FROM movimentos_bancarios WHERE id = ?", (par, usuario, i)).lastrowid
            if len(ids) > 1 and par is None:
                par = novo
                con.execute("UPDATE movimentos_cancelados SET par = id WHERE id = ?", (par,))
            con.execute("DELETE FROM movimentos_bancarios WHERE id = ?", (i,))
    return len(ids)


def desfazer_cancelamento(con, cancelado_id: int) -> int:
    """Volta para o extrato como pendente (igual ao original); a transferência volta compensada, como ela nasce."""
    c = con.execute("SELECT * FROM movimentos_cancelados WHERE id = ?", (int(cancelado_id),)).fetchone()
    if c is None:
        raise ErroNegocio("lançamento cancelado não encontrado")
    todos = con.execute("SELECT id FROM movimentos_cancelados WHERE par = ? ORDER BY id", (c["par"],)).fetchall() if c["par"] else [c]
    with con:
        novos = []
        for x in todos:
            novos.append(con.execute(f"INSERT INTO movimentos_bancarios ({_GUARDA}, compensacao) SELECT {_GUARDA.replace('criado_em', 'COALESCE(criado_em, data)')}, {'data' if c['par'] else 'NULL'} "
                                     "FROM movimentos_cancelados WHERE id = ?", (x["id"],)).lastrowid)
            con.execute("DELETE FROM movimentos_cancelados WHERE id = ?", (x["id"],))
        if len(novos) == 2:
            con.executemany("UPDATE movimentos_bancarios SET transferencia = ? WHERE id = ?", (novos, novos[::-1]))
    return len(novos)


def cancelados(con, conta_id=None) -> list[dict]:
    onde, args = ("WHERE m.conta_id = ? ", [int(conta_id)]) if conta_id not in (None, "") else ("", [])
    return [dict(l) for l in con.execute(
        "SELECT m.id, m.conta_id, c.nome conta, m.data, m.vencimento, NULL compensacao, m.documento, m.descricao, m.valor, m.cancelado_por, "
        f"m.cancelado_em FROM movimentos_cancelados m JOIN contas_bancarias c ON c.id = m.conta_id {onde}ORDER BY m.id DESC LIMIT ?",
        (*args, _limite(con)))]


def extrato(con, conta_id: int, inicio: str | None = None, fim: str | None = None) -> dict:
    """Movimentos do período em ordem de data, com o saldo depois de cada um."""
    conta = _conta(con, conta_id)
    ini, fi = _data(inicio or date.today().replace(day=1).isoformat()), _data(fim)
    if fi < ini:
        raise ErroNegocio("o fim do período é antes do início")
    anterior = conta["saldo_inicial"] + con.execute(
        "SELECT COALESCE(SUM(valor), 0) FROM movimentos_bancarios WHERE conta_id = ? AND data < ?", (conta["id"], ini)).fetchone()[0]
    linhas = [dict(l) for l in con.execute(
        "SELECT id, data, descricao, valor, documento, transferencia, usuario, vencimento, compensacao, venda_id, titulo_id, compra_id, "
        "(SELECT compra_id FROM compra_transportes x WHERE x.id = transporte_id) transporte_da FROM movimentos_bancarios "
        "WHERE conta_id = ? AND data BETWEEN ? AND ? ORDER BY data, id LIMIT ?", (conta["id"], ini, fi, _limite(con)))]
    total = con.execute("SELECT COUNT(*) FROM movimentos_bancarios WHERE conta_id = ? AND data BETWEEN ? AND ?",
                        (conta["id"], ini, fi)).fetchone()[0]
    cortado = total > len(linhas)
    saldo, entradas, saidas = round(anterior, 2), 0.0, 0.0
    for l in linhas:
        saldo = round(saldo + l["valor"], 2)
        l["saldo"] = saldo
        entradas += max(l["valor"], 0)
        saidas += -min(l["valor"], 0)
    return {"conta": conta, "inicio": ini, "fim": fi, "saldo_anterior": round(anterior, 2), "movimentos": linhas,
            "entradas": round(entradas, 2), "saidas": round(saidas, 2), "saldo_final": saldo, "cortado": cortado}


# ---------- compensação (Opções do original) e consultas ----------

def compensar(con, movimento_id: int, data: str | None = None) -> str:
    """Marca o lançamento como efetivado no banco (data do extrato; vem a de hoje)."""
    m = con.execute("SELECT compensacao FROM movimentos_bancarios WHERE id = ?", (int(movimento_id),)).fetchone()
    if m is None:
        raise ErroNegocio("lançamento não encontrado")
    if m["compensacao"]:
        raise ErroNegocio(f"esse lançamento já foi compensado em {'/'.join(reversed(m['compensacao'].split('-')))}")
    dia = _data(data)
    con.execute("UPDATE movimentos_bancarios SET compensacao = ? WHERE id = ?", (dia, int(movimento_id)))
    con.commit()
    return dia


def estornar_compensacao(con, movimento_id: int) -> None:
    m = con.execute("SELECT compensacao FROM movimentos_bancarios WHERE id = ?", (int(movimento_id),)).fetchone()
    if m is None:
        raise ErroNegocio("lançamento não encontrado")
    if not m["compensacao"]:
        raise ErroNegocio("esse lançamento não está compensado")
    con.execute("UPDATE movimentos_bancarios SET compensacao = NULL WHERE id = ?", (int(movimento_id),))
    con.commit()


def consultar(con, pendentes: bool = False, ate: str | None = None, conta_id=None, texto: str = "", de: str | None = None,
              valor_min=None, valor_max=None, venc_de=None, venc_ate=None, comp_de=None, comp_ate=None) -> list[dict]:
    """Pendências (não compensados), Pendências até (vencimento até a data) e a Consulta personalizada
    (conta, histórico/documento, períodos de emissão, vencimento e compensação, faixa de valor)."""
    filtros, args = [], []
    if pendentes:
        filtros.append("m.compensacao IS NULL")
    if ate:
        filtros.append("m.vencimento <= ?" if pendentes else "m.data <= ?"); args.append(_data(ate))
    if conta_id not in (None, ""):
        filtros.append("m.conta_id = ?"); args.append(int(conta_id))
    if (texto or "").strip():
        filtros.append("(m.descricao LIKE ? OR m.documento LIKE ?)"); args += [f"%{texto.strip()}%"] * 2
    if de:
        filtros.append("m.data >= ?"); args.append(_data(de))
    for campo, sinal, dia in (("vencimento", ">=", venc_de), ("vencimento", "<=", venc_ate), ("compensacao", ">=", comp_de), ("compensacao", "<=", comp_ate)):
        if dia:
            filtros.append(f"m.{campo} {sinal} ?"); args.append(_data(dia))
    if valor_min not in (None, ""):
        filtros.append("m.valor >= ?"); args.append(_numero(valor_min))
    if valor_max not in (None, ""):
        filtros.append("m.valor <= ?"); args.append(_numero(valor_max))
    onde = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    return [dict(l) for l in con.execute(
        "SELECT m.id, m.conta_id, c.nome conta, m.data, m.vencimento, m.compensacao, m.documento, m.descricao, m.valor "
        f"FROM movimentos_bancarios m JOIN contas_bancarias c ON c.id = m.conta_id {onde} ORDER BY m.vencimento, m.id LIMIT ?",
        (*args, _limite(con)))]


# ---------- importar extrato do banco (arquivo OFX) ----------
def _campo_ofx(bloco: str, nome: str) -> str:
    m = re.search(rf"<{nome}>([^<\r\n]*)", bloco, re.I)
    return html.unescape(m.group(1)).strip() if m else ""


def ler_ofx(conteudo: bytes) -> dict:
    """Lê o extrato OFX (versões 1 e 2): {banco, agencia, conta, lancamentos: [{chave, data, valor, documento, descricao}]}.
    Aceita vírgula ou ponto nos centavos. A `chave` identifica o lançamento, para nunca entrar duas vezes."""
    if len(conteudo) > 5_000_000:
        raise ErroNegocio("arquivo grande demais para ser um extrato")
    try:
        texto = conteudo.decode("utf-8")
    except UnicodeDecodeError:
        texto = conteudo.decode("cp1252", "replace")
    if "<OFX>" not in texto.upper():
        raise ErroNegocio("este arquivo não é um extrato OFX")
    banco, agencia, numero = (_campo_ofx(texto, c) for c in ("BANKID", "BRANCHID", "ACCTID"))
    lancamentos, repetidos = [], {}
    for bloco in re.split(r"<STMTTRN>", texto, flags=re.I)[1:]:
        bloco = re.split(r"</STMTTRN>|</BANKTRANLIST>", bloco, flags=re.I)[0]
        bruto = _campo_ofx(bloco, "TRNAMT").replace(" ", "")
        if "," in bruto:
            bruto = bruto.replace(".", "").replace(",", ".") if bruto.rfind(",") > bruto.rfind(".") else bruto.replace(",", "")
        dia = _campo_ofx(bloco, "DTPOSTED")[:8]
        try:
            valor = arredondar(float(bruto))
            data = datetime.strptime(dia, "%Y%m%d").date().isoformat()
        except ValueError:
            raise ErroNegocio("o extrato tem um lançamento sem valor ou sem data válida") from None
        if not valor:
            continue
        descricao = " ".join((_campo_ofx(bloco, "MEMO") or _campo_ofx(bloco, "NAME") or _campo_ofx(bloco, "TRNTYPE")).split())
        documento = _campo_ofx(bloco, "CHECKNUM") or _campo_ofx(bloco, "REFNUM")
        base = "|".join((banco, agencia, numero, _campo_ofx(bloco, "FITID"), data, f"{valor:.2f}", descricao))
        repetidos[base] = repetidos.get(base, 0) + 1  # dois iguais no mesmo dia são dois lançamentos de verdade
        lancamentos.append({"chave": hashlib.sha256(f"{base}|{repetidos[base]}".encode()).hexdigest()[:32], "data": data, "valor": valor,
                            "documento": documento[:15], "descricao": descricao[:50] or "Extrato"})
    if not lancamentos:
        raise ErroNegocio("o extrato não tem nenhum lançamento")
    return {"banco": banco, "agencia": agencia, "conta": numero, "lancamentos": lancamentos}


def conferir_ofx(con, conteudo: bytes) -> dict:
    """O extrato lido, dizendo o que já foi importado antes."""
    r = ler_ofx(conteudo)
    ja = {l[0] for l in con.execute("SELECT ofx_chave FROM movimentos_bancarios WHERE ofx_chave IS NOT NULL")}
    for l in r["lancamentos"]:
        l["importado"] = l["chave"] in ja
    return r


def importar_ofx(con, conta_id: int, conteudo: bytes, chaves: list[str], usuario: str | None = None) -> int:
    """Lança os escolhidos já compensados na data do banco; os já importados são pulados."""
    conta = _conta(con, conta_id)
    if not conta["ativo"]:
        raise ErroNegocio(f"a conta {conta['nome']} está desativada")
    pedidos, n = set(chaves), 0
    with con:
        for l in conferir_ofx(con, conteudo)["lancamentos"]:
            if l["chave"] in pedidos and not l["importado"]:
                con.execute("INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor, documento, usuario, vencimento, compensacao, "
                            "ofx_chave) VALUES (?,?,?,?,?,?,?,?,?)", (conta["id"], l["data"], l["descricao"], l["valor"], l["documento"] or None,
                                                                     usuario, l["data"], l["data"], l["chave"]))
                n += 1
    return n


# ---------- relatórios do menu Relatórios: Saldos e Extratos ----------

def relatorio_saldos(con, _de=None, ate=None, **_o) -> dict:
    """Saldo de cada conta até a data (padrão: hoje): total, já compensado e o que ainda está pendente."""
    from opensac_core.relatorios_gerais import _pronto
    dia = _data(ate)
    linhas = [dict(l) for l in con.execute(
        "SELECT c.nome conta, COALESCE(c.banco, '') banco, "
        "ROUND(c.saldo_inicial + COALESCE(SUM(m.valor), 0), 2) saldo, "
        "ROUND(c.saldo_inicial + COALESCE(SUM(CASE WHEN m.compensacao IS NOT NULL AND m.compensacao <= ? THEN m.valor END), 0), 2) "
        "compensado FROM contas_bancarias c LEFT JOIN movimentos_bancarios m ON m.conta_id = c.id AND m.data <= ? "
        "WHERE c.ativo = 1 GROUP BY c.id ORDER BY c.nome COLLATE NOCASE", (dia, dia))]
    for l in linhas:
        l["pendente"] = round(l["saldo"] - l["compensado"], 2)
    return _pronto("Saldos das contas", [("conta", "Conta", "texto"), ("banco", "Banco", "texto"), ("compensado", "Saldo compensado", "brl"),
                                         ("pendente", "Pendente", "brl"), ("saldo", "Saldo", "brl")],
                   linhas, ("compensado", "pendente", "saldo"), "até " + "/".join(reversed(dia.split("-"))))


def relatorio_extrato(con, de=None, ate=None, conta_id=None, **_o) -> dict:
    """Todas as movimentações de uma conta no período, com o saldo depois de cada uma."""
    from opensac_core.relatorios_gerais import _pronto
    if not str(conta_id or "").isdigit():
        raise ErroNegocio("escolha a conta do extrato")
    e = extrato(con, int(conta_id), de, ate)
    linhas = [{"data": m["data"], "documento": m["documento"] or "", "descricao": m["descricao"],
               "entrada": m["valor"] if m["valor"] > 0 else None, "saida": -m["valor"] if m["valor"] < 0 else None,
               "saldo": m["saldo"], "compensacao": m["compensacao"] or ""} for m in e["movimentos"]]
    linhas.insert(0, {"data": e["inicio"], "documento": "", "descricao": "Saldo anterior", "entrada": None, "saida": None,
                      "saldo": e["saldo_anterior"], "compensacao": ""})
    br = lambda iso: "/".join(reversed(iso.split("-")))  # noqa: E731
    rel = _pronto(f"Extrato · {e['conta']['nome']}", [
        ("data", "Data", "data"), ("documento", "Documento", "texto"), ("descricao", "Histórico", "texto"),
        ("entrada", "Entrada", "brl"), ("saida", "Saída", "brl"), ("saldo", "Saldo", "brl"), ("compensacao", "Compensado em", "data")],
        linhas, (), f"{br(e['inicio'])} a {br(e['fim'])}")
    rel["totais"] = {"entrada": e["entradas"], "saida": e["saidas"], "saldo": e["saldo_final"]}
    return rel
