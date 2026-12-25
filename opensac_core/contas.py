"""Contas a receber e a pagar: lista com nome, conta manual, itens da venda/compra e relatórios do manual.

O recebimento (juro, parcial com restante ou desconto, estorno, parcelamento, juro em lote) fica em financeiro.py.
"parte" do título é o código do cliente (receber) ou do fornecedor (pagar).
"""
from __future__ import annotations

from datetime import date

from opensac_core import financeiro
from opensac_core.dinheiro import BRUTO_ITEM_VENDA, TOTAL_ITEM_COMPRA
from opensac_core.relatorios_gerais import _periodo, _pronto, limite_linhas
from opensac_core.servicos import ErroNegocio

SITUACOES = ("abertas", "recebidas", "todas")


def _tabela(tipo: str) -> str:
    if tipo not in ("receber", "pagar"):
        raise ErroNegocio("tipo deve ser receber ou pagar")
    return "clientes" if tipo == "receber" else "fornecedores"


def _data(valor, nome: str) -> str | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)).isoformat()
    except ValueError:
        raise ErroNegocio(f"{nome}: use o formato AAAA-MM-DD") from None


def listar(con, tipo: str, parte_id=None, situacao: str = "abertas", venc_de=None, venc_ate=None,
           rec_de=None, rec_ate=None, emis_de=None, emis_ate=None, documento=None, origem_id=None, obs_venda: bool = False,
           limite: int | None = None, hoje=None) -> list[dict]:
    """Títulos com nome e nome usual da pessoa, juro do dia e dias de atraso (só os em aberto)."""
    if limite is None:  # todas, como no original (ou o limite ligado em Configurações > Relatórios)
        from opensac_core.relatorios_gerais import limite_linhas
        limite = limite_linhas(con)
    tabela = _tabela(tipo)
    if situacao not in SITUACOES:
        raise ErroNegocio("situação deve ser abertas, recebidas ou todas")
    sql = (f"SELECT t.*, COALESCE(p.nome, '') nome, COALESCE(p.nome_usual, '') nome_usual, "
           f"COALESCE(p.bairro, '') bairro FROM titulos t LEFT JOIN {tabela} p ON CAST(p.id AS TEXT) = t.parte "
           "WHERE t.tipo = ?")
    args: list = [tipo]
    if situacao == "abertas":
        sql += " AND t.quitado = 0"
    elif situacao == "recebidas":
        sql += " AND (t.quitado = 1 OR t.pago > 0)"
    if parte_id not in (None, ""):
        sql += " AND t.parte = ?"; args.append(str(parte_id))
    for campo, valor, op in (("t.vencimento", venc_de, ">="), ("t.vencimento", venc_ate, "<="),
                             ("t.data_recebimento", rec_de, ">="), ("t.data_recebimento", rec_ate, "<="),
                             ("t.emissao", emis_de, ">="), ("t.emissao", emis_ate, "<=")):
        if valor:
            sql += f" AND {campo} {op} ?"; args.append(_data(valor, "data"))
    if documento:
        sql += " AND t.documento LIKE ?"; args.append(f"{documento}%")
    if origem_id not in (None, ""):
        sql += " AND t.origem_id = ?"; args.append(int(origem_id))
    ordem = "t.data_recebimento DESC, t.id DESC" if situacao == "recebidas" else "t.vencimento, t.id"
    sql += f" ORDER BY {ordem} LIMIT ?"; args.append(int(limite))
    linhas = [dict(l) for l in con.execute(sql, args)]
    dia = date.fromisoformat(hoje) if hoje else date.today()
    obs = {}
    if obs_venda and tipo == "receber":
        ids = {l["origem_id"] for l in linhas if l["origem_id"]}
        for i in range(0, len(ids), 500):
            parte = list(ids)[i:i + 500]
            obs.update({r[0]: r[1] for r in con.execute(
                f"SELECT id, COALESCE(observacoes, '') FROM vendas WHERE id IN ({','.join('?' * len(parte))})", parte)})
    for l in linhas:
        saldo = round(l["valor"] - l["pago"], 2)
        l["saldo"] = saldo if not l["quitado"] else 0.0
        if not l["quitado"]:
            l["juro"] = financeiro.juros_atraso(saldo, l["juro_mensal"] or 0, l["vencimento"], dia.isoformat())
            l["total"] = round(saldo + l["juro"], 2)
            l["dias_atraso"] = max(0, (dia - date.fromisoformat(l["vencimento"])).days)
        else:
            l["juro"], l["total"], l["dias_atraso"] = 0.0, 0.0, 0
        l["capital_recebido"] = round((l["total_recebido"] or 0) - (l["juro_recebido"] or 0), 2)
        l["situacao"] = "cancelada" if l["quitado"] and l.get("forma_recebimento") == "cancelada" else ("recebida" if tipo == "receber" else "paga") if l["quitado"] else (
            "atrasada" if l["dias_atraso"] > 0 else "a vencer")
        if obs:
            l["obs_venda"] = obs.get(l["origem_id"], "")
    return linhas


def obter(con, titulo_id: int) -> dict:
    t = con.execute("SELECT tipo FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if t is None:
        raise ErroNegocio(f"a conta {titulo_id} não existe")
    tabela = _tabela(t["tipo"])
    l = con.execute(f"SELECT t.*, COALESCE(p.nome, '') nome, COALESCE(p.nome_usual, '') nome_usual FROM titulos t "
                    f"LEFT JOIN {tabela} p ON CAST(p.id AS TEXT) = t.parte WHERE t.id = ?", (titulo_id,)).fetchone()
    d = dict(l)
    if not d["quitado"]:
        c = financeiro.calcular(con, titulo_id)
        d.update(saldo=c["valor"], juro=c["juro"], total=c["total"], dias_atraso=c["dias_atraso"])
    return d


def salvar(con, tipo: str, dados: dict, titulo_id: int | None = None) -> int:
    """Conta lançada à mão (ou corrigida). Conta já recebida/paga só muda observação e juro."""
    tabela = _tabela(tipo)
    parte = str(dados.get("parte_id") or "").strip()
    if not parte.isdigit() or con.execute(f"SELECT 1 FROM {tabela} WHERE id = ?", (int(parte),)).fetchone() is None:
        raise ErroNegocio(("o cliente" if tipo == "receber" else "o fornecedor") + " precisa estar cadastrado")
    try:
        valor = round(float(dados.get("valor") or 0), 2)
        juro = float(dados.get("juro_mensal") or 0)
    except (TypeError, ValueError):
        raise ErroNegocio("valor e juro precisam ser números") from None
    if valor <= 0:
        raise ErroNegocio("o valor precisa ser maior que zero")
    if not 0 <= juro <= 100:
        raise ErroNegocio("juro mensal deve ficar entre 0 e 100")
    venc = _data(dados.get("vencimento"), "vencimento")
    if not venc:
        raise ErroNegocio("informe o vencimento")
    emissao = _data(dados.get("emissao"), "emissão")
    if emissao and venc < emissao:
        raise ErroNegocio("vencimento incompatível com a emissão: a conta não pode vencer antes de ser emitida")
    emissao = emissao or min(venc, date.today().isoformat())
    documento = (str(dados.get("documento") or "").strip() or None)
    from opensac_core import configuracao
    obs = configuracao.conferir_texto(con, "conta_obs", dados.get("observacao")) or None
    if titulo_id is None:
        novo = con.execute("INSERT INTO titulos (tipo, parte, parcela, valor, vencimento, documento, emissao, juro_mensal, "
                           "observacao) VALUES (?,?,?,?,?,?,?,?,?)",
                           (tipo, parte, int(dados.get("parcela") or 1), valor, venc, documento, emissao, juro, obs)).lastrowid
        con.commit()
        return novo
    atual = con.execute("SELECT * FROM titulos WHERE id = ? AND tipo = ?", (titulo_id, tipo)).fetchone()
    if atual is None:
        raise ErroNegocio(f"a conta {titulo_id} não existe")
    if atual["quitado"] or atual["pago"] > 0:
        con.execute("UPDATE titulos SET observacao = ?, juro_mensal = ? WHERE id = ?", (obs, juro, titulo_id))
    else:
        con.execute("UPDATE titulos SET parte = ?, valor = ?, vencimento = ?, documento = ?, emissao = ?, juro_mensal = ?, "
                    "observacao = ? WHERE id = ?", (parte, valor, venc, documento, emissao, juro, obs, titulo_id))
    con.commit()
    return titulo_id


def excluir(con, titulo_id: int) -> None:
    t = con.execute("SELECT * FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if t is None:
        raise ErroNegocio(f"a conta {titulo_id} não existe")
    if t["quitado"] or t["pago"] > 0:
        raise ErroNegocio("esta conta já tem recebimento/pagamento: estorne antes de excluir")
    if con.execute("SELECT 1 FROM cheques WHERE titulo_id = ?", (titulo_id,)).fetchone():
        raise ErroNegocio("há cheque ligado a esta conta: exclua o cheque antes")
    if con.execute("SELECT 1 FROM boletos WHERE titulo_id = ? AND recebido_em IS NOT NULL", (titulo_id,)).fetchone():
        raise ErroNegocio("esta conta tem boleto já recebido: não pode ser excluída")
    if con.execute("SELECT 1 FROM boletos WHERE titulo_id = ? AND cancelado = 0", (titulo_id,)).fetchone():
        raise ErroNegocio("esta conta tem boleto em aberto: cancele o boleto antes")
    if t["titulo_origem_id"]:  # como no original: some só desfazendo o que gerou a conta
        raise ErroNegocio(f"esta é a conta restante do recebimento da conta {t['titulo_origem_id']}: estorne aquele recebimento")
    if t["origem_id"]:
        tabela, nome = ("vendas", "venda") if t["tipo"] == "receber" else ("compras", "compra")
        if con.execute(f"SELECT 1 FROM {tabela} WHERE id = ? AND estornada = 0", (t["origem_id"],)).fetchone():
            raise ErroNegocio(f"esta conta foi gerada pela {nome} {t['origem_id']}: para ela sumir, estorne a {nome}")
    if t["transporte_id"]:
        compra = con.execute("SELECT compra_id FROM compra_transportes WHERE id = ?", (t["transporte_id"],)).fetchone()[0]
        raise ErroNegocio(f"esta conta foi gerada pelo transporte da compra {compra}: para ela sumir, estorne o transporte (tela da compra)")
    con.execute("DELETE FROM boletos WHERE titulo_id = ? AND cancelado = 1", (titulo_id,))
    con.execute("DELETE FROM titulos WHERE id = ?", (titulo_id,))
    con.commit()


def itens_da_origem(con, titulo_id: int) -> dict:
    """Itens da venda (receber) ou da compra (pagar) que gerou a conta."""
    t = con.execute("SELECT tipo, COALESCE(origem_id, (SELECT compra_id FROM compra_transportes x WHERE x.id = titulos.transporte_id)) origem_id "
                    "FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if t is None:
        raise ErroNegocio(f"a conta {titulo_id} não existe")
    if not t["origem_id"]:
        raise ErroNegocio("esta conta foi lançada à mão: não veio de uma " + ("venda" if t["tipo"] == "receber" else "compra"))
    return itens_de(con, "venda" if t["tipo"] == "receber" else "compra", t["origem_id"])


def itens_de(con, origem: str, numero: int) -> dict:
    """Cabeçalho e itens de uma venda ou compra."""
    if origem == "venda":
        cab = con.execute("SELECT v.id, v.data, v.total, COALESCE(v.observacoes, '') observacoes, COALESCE(vd.nome, '') vendedor "
                          "FROM vendas v LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE v.id = ?",
                          (numero,)).fetchone()
        itens = con.execute("SELECT p.codigo, p.descricao, p.unidade, i.quantidade, i.preco_unitario preco, "
                            f"ROUND({BRUTO_ITEM_VENDA} - i.desconto, 2) total FROM itens_venda i "
                            "JOIN produtos p ON p.id = i.produto_id WHERE i.venda_id = ? ORDER BY i.id", (numero,))
    else:
        cab = con.execute("SELECT c.id, c.data, c.total, COALESCE(c.observacoes, '') observacoes, '' vendedor "
                          "FROM compras c WHERE c.id = ?", (numero,)).fetchone()
        itens = con.execute("SELECT p.codigo, p.descricao, p.unidade, i.quantidade, i.custo_unitario preco, "
                            f"ROUND({TOTAL_ITEM_COMPRA}, 2) total FROM itens_compra i "
                            "JOIN produtos p ON p.id = i.produto_id WHERE i.compra_id = ? ORDER BY i.id", (numero,))
    if cab is None:
        raise ErroNegocio(f"a {origem} {numero} não existe mais")
    return {"origem": origem, **dict(cab), "itens": [dict(i) for i in itens]}


def resumo_da_parte(con, tipo: str, parte_id) -> dict:
    r = con.execute("SELECT COUNT(*) n, COALESCE(SUM(valor - pago), 0) aberto, "
                    "COALESCE(SUM(CASE WHEN vencimento < ? THEN valor - pago END), 0) atrasado "
                    "FROM titulos WHERE tipo = ? AND parte = ? AND quitado = 0",
                    (date.today().isoformat(), tipo, str(parte_id))).fetchone()
    return {"contas": r["n"], "em_aberto": round(r["aberto"], 2), "atrasado": round(r["atrasado"], 2)}


# ---------------- relatórios (menu Relatórios de Contas a receber / a pagar) ----------------

def _nome(tipo):
    return "Cliente" if tipo == "receber" else "Fornecedor"


def _verbo(tipo):
    return ("recebid", "Recebimento") if tipo == "receber" else ("pag", "Pagamento")


def emitidas(con, tipo, de=None, ate=None, **_o):
    de, ate = _periodo(de, ate)
    linhas = listar(con, tipo, situacao="todas", emis_de=de, emis_ate=ate, limite=limite_linhas(con))
    return _pronto(f"Contas {'a receber' if tipo == 'receber' else 'a pagar'} emitidas",
                   [("id", "Código", "num"), ("documento", "Documento", "texto"), ("nome", _nome(tipo), "texto"),
                    ("emissao", "Emissão", "data"), ("vencimento", "Vencimento", "data"), ("valor", "Valor", "brl"),
                    ("situacao", "Situação", "texto")], linhas, ("valor",), f"emissão de {de} a {ate}")


def emissao_x_baixa(con, tipo, de=None, ate=None, **_o):
    de, ate = _periodo(de, ate)
    dias: dict = {}
    for d, v in con.execute("SELECT emissao, SUM(valor) FROM titulos WHERE tipo = ? AND emissao BETWEEN ? AND ? "
                            "AND titulo_origem_id IS NULL GROUP BY emissao", (tipo, de, ate)):
        dias.setdefault(d, {"dia": d, "emitido": 0.0, "baixado": 0.0})["emitido"] = round(v, 2)
    for d, v in con.execute("SELECT data_recebimento, SUM(total_recebido) FROM titulos WHERE tipo = ? AND quitado = 1 "
                            "AND data_recebimento BETWEEN ? AND ? GROUP BY data_recebimento", (tipo, de, ate)):
        dias.setdefault(d, {"dia": d, "emitido": 0.0, "baixado": 0.0})["baixado"] = round(v, 2)
    linhas = [dias[k] for k in sorted(dias)]
    verbo = _verbo(tipo)[1]
    return _pronto(f"Emissão / {verbo}", [("dia", "Dia", "data"), ("emitido", "Emitido", "brl"), ("baixado", f"{verbo}s", "brl")],
                   linhas, ("emitido", "baixado"), f"{de} a {ate}")


FAIXAS = ((0, 0, "vencidas"), (1, 30, "1 a 30 dias"), (31, 60, "31 a 60 dias"), (61, 90, "61 a 90 dias"),
          (91, 180, "91 a 180 dias"), (181, 10 ** 6, "mais de 180 dias"))


def prazos(con, tipo, de=None, ate=None, **_o):
    hoje = date.today()
    soma = {r: [0, 0.0] for *_x, r in FAIXAS}
    for venc, saldo in con.execute("SELECT vencimento, valor - pago FROM titulos WHERE tipo = ? AND quitado = 0", (tipo,)):
        dias = (date.fromisoformat(venc) - hoje).days
        rot = next(r for a, b, r in FAIXAS if (dias <= 0 if a == 0 else a <= dias <= b))
        soma[rot][0] += 1; soma[rot][1] += saldo
    linhas = [{"prazo": r, "contas": n, "valor": round(v, 2)} for r, (n, v) in soma.items()]
    return _pronto("Prazos praticados (em aberto)", [("prazo", "Prazo", "texto"), ("contas", "Contas", "num"),
                                                     ("valor", "Valor", "brl")], linhas, ("contas", "valor"),
                   f"contados a partir de {hoje.isoformat()}")


def em_aberto(con, tipo, de=None, ate=None, ordem="vencimento", parte_id=None, **_o):
    linhas = listar(con, tipo, parte_id=parte_id, venc_de=de, venc_ate=ate, limite=limite_linhas(con))
    chave = {"cliente": lambda l: (l["nome"], l["vencimento"]), "bairro": lambda l: (l["bairro"], l["nome"], l["vencimento"]),
             "vencimento": lambda l: (l["vencimento"], l["nome"])}[ordem]
    linhas.sort(key=chave)
    cols = [("documento", "Documento", "texto"), ("nome", _nome(tipo), "texto"), ("vencimento", "Vencimento", "data"),
            ("dias_atraso", "Atraso", "num"), ("saldo", "Valor", "brl"), ("juro", "Juro", "brl"), ("total", "Total", "brl")]
    if ordem == "bairro":
        cols.insert(1, ("bairro", "Bairro", "texto"))
    titulo = {"cliente": f"Contas a {'receber' if tipo == 'receber' else 'pagar'} por {_nome(tipo).lower()}",
              "bairro": "Contas a receber por bairro", "vencimento": f"Contas a {'receber' if tipo == 'receber' else 'pagar'} por vencimento"}[ordem]
    if parte_id:
        titulo = f"Contas a {'receber' if tipo == 'receber' else 'pagar'} de {linhas[0]['nome'] if linhas else _nome(tipo).lower()}"
    sub = f"vencimentos de {de} a {ate}" if de or ate else "todas em aberto"
    return _pronto(titulo, cols, linhas, ("saldo", "juro", "total"), sub)


def total_por_parte(con, tipo, de=None, ate=None, baixadas=False, **_o):
    tabela = _tabela(tipo)
    if baixadas:
        de, ate = _periodo(de, ate)
        sql = (f"SELECT COALESCE(p.nome, t.parte) nome, COUNT(*) contas, SUM(t.total_recebido) valor FROM titulos t "
               f"LEFT JOIN {tabela} p ON CAST(p.id AS TEXT) = t.parte WHERE t.tipo = ? AND t.quitado = 1 "
               "AND t.data_recebimento BETWEEN ? AND ? GROUP BY t.parte ORDER BY valor DESC")
        args = (tipo, de, ate)
        sub = f"{de} a {ate}"
        linhas = [dict(l) | {"valor": round(l["valor"] or 0, 2)} for l in con.execute(sql, args)]
    else:  # como no original: código, nome, sem juros e com juros, em ordem de nome
        sub, hoje, somas = "todas em aberto", date.today().isoformat(), {}
        for t in con.execute(f"SELECT t.parte, COALESCE(p.nome, t.parte) nome, t.valor - t.pago saldo, t.juro_mensal, t.vencimento "
                             f"FROM titulos t LEFT JOIN {tabela} p ON CAST(p.id AS TEXT) = t.parte "
                             "WHERE t.tipo = ? AND t.quitado = 0", (tipo,)):
            s = somas.setdefault(t["parte"], {"codigo": t["parte"], "nome": t["nome"], "contas": 0, "valor": 0.0, "total": 0.0})
            saldo = round(t["saldo"], 2)
            juro = financeiro.juros_atraso(saldo, t["juro_mensal"] or 0, t["vencimento"], hoje)
            s["contas"], s["valor"], s["total"] = s["contas"] + 1, round(s["valor"] + saldo, 2), round(s["total"] + saldo + juro, 2)
        linhas = sorted(somas.values(), key=lambda s: s["nome"].casefold())
    rec, _v = _verbo(tipo)
    titulo = (f"Total {rec}o por {_nome(tipo).lower()}" if baixadas else
              f"Total a {'receber' if tipo == 'receber' else 'pagar'} por {_nome(tipo).lower()}")
    if baixadas:
        return _pronto(titulo, [("nome", _nome(tipo), "texto"), ("contas", "Contas", "num"), ("valor", "Valor", "brl")],
                       linhas, ("contas", "valor"), sub)
    return _pronto(titulo, [("codigo", "Código", "texto"), ("nome", _nome(tipo), "texto"), ("contas", "Contas", "num"),
                            ("valor", "Sem juros", "brl"), ("total", "Com juros", "brl")], linhas, ("contas", "valor", "total"), sub)


def baixadas(con, tipo, de=None, ate=None, parte_id=None, obs_venda=False, **_o):
    de, ate = _periodo(de, ate)
    linhas = listar(con, tipo, parte_id=parte_id, situacao="recebidas", rec_de=de, rec_ate=ate,
                    obs_venda=obs_venda, limite=limite_linhas(con))
    linhas = [l for l in linhas if l["quitado"]]
    rec, verbo = _verbo(tipo)
    cols = [("documento", "Documento", "texto"), ("nome", _nome(tipo), "texto"), ("vencimento", "Vencimento", "data"),
            ("data_recebimento", verbo, "data"), ("desconto", "Desconto", "brl"), ("capital_recebido", "Capital", "brl"),
            ("juro_recebido", "Juro", "brl"), ("total_recebido", "Total", "brl")]
    if obs_venda:
        cols.append(("obs_venda", "Obs. da venda", "texto"))
    titulo = f"Contas {rec}as" + (f" de {linhas[0]['nome']}" if parte_id and linhas else "")
    return _pronto(titulo, cols, linhas, ("desconto", "capital_recebido", "juro_recebido", "total_recebido"), f"{de} a {ate}")


MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")


def _nome_mes(aaaa_mm: str) -> str:
    return f"{MESES[int(aaaa_mm[5:7]) - 1]} de {aaaa_mm[:4]}"


def aberto_por_mes(con, tipo, de=None, ate=None, **_o):
    """Total a receber/pagar por mês de vencimento, sem e com o juro de atraso."""
    meses: dict = {}
    for venc, saldo, taxa in con.execute("SELECT vencimento, valor - pago, juro_mensal FROM titulos WHERE tipo = ? AND quitado = 0 "
                                         "AND (? IS NULL OR vencimento >= ?) AND (? IS NULL OR vencimento <= ?)",
                                         (tipo, de, de, ate, ate)):
        m = meses.setdefault(venc[:7], {"contas": 0, "sem_juro": 0.0, "com_juro": 0.0})
        m["contas"] += 1
        m["sem_juro"] += saldo
        m["com_juro"] += saldo + financeiro.juros_atraso(round(saldo, 2), taxa or 0, venc)
    linhas = [{"mes": _nome_mes(k), "contas": m["contas"], "sem_juro": round(m["sem_juro"], 2), "com_juro": round(m["com_juro"], 2)}
              for k, m in sorted(meses.items())]
    return _pronto(f"Total a {'receber' if tipo == 'receber' else 'pagar'} por mês",
                   [("mes", "Mês de vencimento", "texto"), ("contas", "Contas", "num"), ("sem_juro", "Sem juro", "brl"),
                    ("com_juro", "Com juro", "brl")], linhas, ("contas", "sem_juro", "com_juro"),
                   f"vencimentos de {de} a {ate}" if de or ate else "todas em aberto")


def baixado_por_mes(con, tipo, de=None, ate=None, **_o):
    """Total recebido/pago por mês: capital, juro e total."""
    de, ate = _periodo(de, ate)
    linhas = [{"mes": _nome_mes(m), "contas": n, "capital": round(t - j, 2), "juro": round(j, 2), "total": round(t, 2)}
              for m, n, j, t in con.execute(
                  "SELECT substr(data_recebimento, 1, 7) m, COUNT(*), COALESCE(SUM(juro_recebido), 0), COALESCE(SUM(total_recebido), 0) "
                  "FROM titulos WHERE tipo = ? AND quitado = 1 AND data_recebimento BETWEEN ? AND ? GROUP BY m ORDER BY m", (tipo, de, ate))]
    rec, verbo = _verbo(tipo)
    return _pronto(f"Total {rec}o por mês", [("mes", f"Mês do {verbo.lower()}", "texto"), ("contas", "Contas", "num"),
                                            ("capital", "Capital", "brl"), ("juro", "Juro", "brl"), ("total", "Total", "brl")],
                   linhas, ("contas", "capital", "juro", "total"), f"{de} a {ate}")


def recebido_por_meio(con, tipo, de=None, ate=None, **_o):
    """Total recebido por cliente e meio de pagamento."""
    de, ate = _periodo(de, ate)
    meios = (("dinheiro", "Dinheiro", "'dinheiro', ''"), ("cheque", "Cheque", "'cheque', 'cheque_pre'"),
             ("cartao", "Cartão", "'debito', 'credito'"), ("deposito", "Depósito", "'deposito'"),
             ("transferencia", "Transferência", "'transferencia'"), ("pix", "Pix", "'pix'"))
    somas = ", ".join(f"ROUND(SUM(CASE WHEN COALESCE(t.forma_recebimento, '') IN ({f}) THEN t.total_recebido ELSE 0 END), 2) {c}"
                      for c, _n, f in meios)
    linhas = [dict(l) for l in con.execute(
        f"SELECT t.parte codigo, COALESCE(p.nome, t.parte) nome, {somas}, ROUND(SUM(t.total_recebido), 2) total FROM titulos t "
        f"LEFT JOIN {_tabela(tipo)} p ON CAST(p.id AS TEXT) = t.parte WHERE t.tipo = ? AND t.quitado = 1 "
        "AND t.data_recebimento BETWEEN ? AND ? GROUP BY t.parte ORDER BY nome", (tipo, de, ate))]
    rec, _v = _verbo(tipo)
    return _pronto(f"Total {rec}o por {_nome(tipo).lower()} e meio de pagamento",
                   [("codigo", "Código", "texto"), ("nome", _nome(tipo), "texto"), *((c, n, "brl") for c, n, _f in meios),
                    ("total", "Total", "brl")], linhas, (*(c for c, _n, _f in meios), "total"), f"{de} a {ate}")


def baixadas_detalhadas(con, tipo, de=None, ate=None, parte_id=None, **_o):
    """Contas pagas/recebidas detalhadas: com o código da conta e o meio de pagamento."""
    from opensac_core.servicos import FORMAS_PAGAMENTO
    de, ate = _periodo(de, ate)
    linhas = [l for l in listar(con, tipo, parte_id=parte_id, situacao="recebidas", rec_de=de, rec_ate=ate, limite=limite_linhas(con))
              if l["quitado"]]
    for l in linhas:
        l["meio"] = "Cancelada" if l["situacao"] == "cancelada" else FORMAS_PAGAMENTO.get(l.get("forma_recebimento") or "dinheiro", "")
    linhas.sort(key=lambda l: (l["data_recebimento"], l["nome"]))
    rec, _v = _verbo(tipo)
    return _pronto(f"Contas {rec}as detalhadas",
                   [("id", "Código", "num"), ("data_recebimento", "Data", "data"), ("nome", _nome(tipo), "texto"),
                    ("documento", "Documento", "texto"), ("meio", "Meio de pagamento", "texto"), ("desconto", "Desconto", "brl"),
                    ("capital_recebido", "Capital", "brl"), ("juro_recebido", "Juro", "brl"), ("total_recebido", "Total", "brl")],
                   linhas, ("desconto", "capital_recebido", "juro_recebido", "total_recebido"), f"{de} a {ate}")


def _rel(tipo, func, **fixo):
    return lambda con, de=None, ate=None, **o: func(con, tipo, de, ate, **(fixo | o))


RELATORIOS = {
    "receber_emitidas": ("A receber: contas emitidas", _rel("receber", emitidas), True),
    "receber_emissao_baixa": ("A receber: emissão / recebimento por dia", _rel("receber", emissao_x_baixa), True),
    "receber_prazos": ("A receber: prazos praticados", _rel("receber", prazos), False),
    "receber_por_cliente": ("A receber: por cliente", _rel("receber", em_aberto, ordem="cliente"), False),
    "receber_por_bairro": ("A receber: por bairro", _rel("receber", em_aberto, ordem="bairro"), False),
    "receber_por_vencimento": ("A receber: por vencimento", _rel("receber", em_aberto, ordem="vencimento"), True),
    "receber_total_cliente": ("A receber: total por cliente", _rel("receber", total_por_parte), False),
    "recebidas": ("Contas recebidas", _rel("receber", baixadas), True),
    "recebido_por_cliente": ("Total recebido por cliente", _rel("receber", total_por_parte, baixadas=True), True),
    "receber_por_mes": ("A receber: total por mês de vencimento", _rel("receber", aberto_por_mes), False),
    "recebidas_detalhadas": ("Contas recebidas detalhadas (com o meio de pagamento)", _rel("receber", baixadas_detalhadas), True),
    "recebido_por_mes": ("Total recebido por mês", _rel("receber", baixado_por_mes), True),
    "recebido_por_meio": ("Total recebido por cliente e meio de pagamento", _rel("receber", recebido_por_meio), True),
    "pagar_por_mes": ("A pagar: total por mês de vencimento", _rel("pagar", aberto_por_mes), False),
    "pagas_detalhadas": ("Contas pagas detalhadas (com o meio de pagamento)", _rel("pagar", baixadas_detalhadas), True),
    "pago_por_mes": ("Total pago por mês", _rel("pagar", baixado_por_mes), True),
    "pagar_emitidas": ("A pagar: contas emitidas", _rel("pagar", emitidas), True),
    "pagar_emissao_baixa": ("A pagar: emissão / pagamento por dia", _rel("pagar", emissao_x_baixa), True),
    "pagar_prazos": ("A pagar: prazos praticados", _rel("pagar", prazos), False),
    "pagar_por_fornecedor": ("A pagar: por fornecedor", _rel("pagar", em_aberto, ordem="cliente"), False),
    "pagar_por_vencimento": ("A pagar: por vencimento", _rel("pagar", em_aberto, ordem="vencimento"), True),
    "pagar_total_fornecedor": ("A pagar: total por fornecedor", _rel("pagar", total_por_parte), False),
    "pagas": ("Contas pagas", _rel("pagar", baixadas), True),
    "pago_por_fornecedor": ("Total pago por fornecedor", _rel("pagar", total_por_parte, baixadas=True), True),
}
