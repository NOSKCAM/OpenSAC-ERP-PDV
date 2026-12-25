"""Cartões e Pix: vendas em crédito, débito e Pix por mês, sem juros e sem contas a receber de cliente.

Venda no cartão não é crediário: o cliente já pagou, então não há conta a receber nem juros. Mesmo assim cada venda fica
numa linha de `recebiveis_cartao` (por parcela, no crédito parcelado) para o usuário conferir na maquininha e marcar como
recebido, sem ligação com operadora. Sem prazo configurado a data de vencimento é a da venda. Pix nasce recebido.
Estornar a venda apaga as linhas dela.
"""
from datetime import date, timedelta

from opensac_core import configuracao, tef
from opensac_core.dinheiro import arredondar, dividir
from opensac_core.servicos import ErroNegocio

FORMAS = {"credito": "Cartão de crédito", "debito": "Cartão de débito", "pix": "PIX"}


def _num(con, chave: str) -> float:
    try:
        return float(str(configuracao.obter(con, chave)).replace(",", "."))
    except ValueError:
        return 0.0


def por_bandeira(con) -> bool:
    """Configurações gerais > Pagamento e Pix: taxa e prazo da maquininha por bandeira (senão, os valores gerais)."""
    return configuracao.obter(con, "cartao_por_bandeira") == "1"


def _taxa_prazo(con, forma: str, bandeira_id: int | None) -> tuple[float, int, int]:
    """(taxa %, dias até o 1º repasse, dias entre parcelas) da venda."""
    if forma == "pix":
        return 0.0, 0, 30
    b = (con.execute("SELECT * FROM bandeiras_cartao WHERE id = ?", (bandeira_id,)).fetchone()
         if bandeira_id and por_bandeira(con) else None)
    if b is not None:
        return float(b[f"taxa_{forma}"]), int(b[f"dias_{forma}"]), int(b["dias_credito"]) or 30
    return (_num(con, f"cartao_taxa_op_{forma}"), int(_num(con, "cartao_dias_credito" if forma == "credito" else "cartao_dias_debito")),
            int(_num(con, "cartao_dias_credito")) or 30)


def gerar(con, venda_id: int, forma: str, total: float, data: str, parcelas: int = 1, bandeira_id: int | None = None,
          pagamento_id: int | None = None) -> int:
    """Cria os repasses esperados da venda. Devolve quantas linhas criou (não faz commit: quem chama faz)."""
    if forma not in FORMAS:
        return 0
    n = max(1, min(int(parcelas or 1), 24)) if forma == "credito" else 1
    pct, primeiro, passo = _taxa_prazo(con, forma, bandeira_id)
    brutos = dividir(total, n)
    inicio = date.fromisoformat(data)
    for i in range(n):
        bruto = brutos[i]
        taxa = arredondar(bruto * pct / 100, 2)
        previsto = (inicio + timedelta(days=primeiro + passo * i if forma == "credito" else primeiro)).isoformat()
        con.execute("INSERT INTO recebiveis_cartao (venda_id, forma, parcela, parcelas, bruto, taxa_operadora, liquido, previsto, "
                    "recebido_em, bandeira_id, pagamento_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (venda_id, forma, i + 1, n, bruto, taxa, round(bruto - taxa, 2), previsto, data if forma == "pix" else None,
                     bandeira_id if forma != "pix" else None, pagamento_id))
    return n


def conferir_dados(con, dados, forma: str, parcelas: int = 1) -> dict | None:
    """O que o caixa informou do comprovante da maquininha. Nada é obrigatório; tamanhos do original (20 e 128)."""
    if not isinstance(dados, dict) or not (forma in ("credito", "debito") or (forma == "pix" and dados.get("tef_id"))):
        return None  # o Pix só tem comprovante quando foi pago na maquininha
    comprovante = str(dados.get("comprovante") or "").strip()
    autorizacao = str(dados.get("autorizacao") or "").strip().upper()
    if len(comprovante) > 20:
        raise ErroNegocio("o nº do comprovante do cartão aceita até 20 letras ou números")
    if len(autorizacao) > 128:
        raise ErroNegocio("o nº da autorização do cartão aceita até 128 letras ou números")
    emissao = str(dados.get("data") or "").strip() or None
    if emissao:
        try:
            emissao = date.fromisoformat(emissao).isoformat()
        except ValueError:
            raise ErroNegocio("data de emissão do cartão inválida") from None
    try:
        adm = int(dados.get("administradora_id") or 0) or None
    except (TypeError, ValueError):
        raise ErroNegocio("administradora de cartões inválida") from None
    if adm and not con.execute("SELECT 1 FROM administradoras_cartao WHERE id = ?", (adm,)).fetchone():
        raise ErroNegocio(f"a administradora {adm} não existe")
    try:
        tef_id = int(dados.get("tef_id") or 0) or None
    except (TypeError, ValueError):
        raise ErroNegocio("pagamento da maquininha inválido") from None
    return {"tef_id": tef_id, "administradora_id": adm, "comprovante": comprovante or None, "autorizacao": autorizacao or None,
            "data": emissao, "parcelas": parcelas if forma == "credito" else 1}


def gravar_dados(con, venda_id: int, dados: dict | None, pagamento_id: int | None = None) -> None:
    """Sem commit: quem chama faz."""
    if dados:
        con.execute("INSERT INTO dados_cartao (venda_id, pagamento_id, administradora_id, comprovante, autorizacao, data, parcelas) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)", (venda_id, pagamento_id, dados["administradora_id"], dados["comprovante"],
                                                     dados["autorizacao"], dados["data"], dados["parcelas"]))
        if dados.get("tef_id"):
            tef.ligar_a_venda(con, venda_id, dados["tef_id"])


def dados_da_venda(con, venda_id: int) -> dict[int | None, dict]:
    """{pagamento_id (None = venda de uma forma só): dados do comprovante}"""
    return {r["pagamento_id"]: dict(r) for r in con.execute(
        "SELECT d.pagamento_id, d.administradora_id, COALESCE(a.nome, '') administradora, COALESCE(d.comprovante, '') comprovante, "
        "COALESCE(d.autorizacao, '') autorizacao, d.data data_cartao, d.parcelas FROM dados_cartao d "
        "LEFT JOIN administradoras_cartao a ON a.id = d.administradora_id WHERE d.venda_id = ?", (venda_id,))}


def sincronizar(con, dias: int = 90) -> int:
    """Cria os repasses das vendas recentes no cartão/Pix que ainda não têm (bancos criados antes desta função).
    Só olha os últimos `dias`: vendas mais antigas já foram conferidas por quem usava o programa antes."""
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'espelho_marcas'").fetchone():
        return 0  # ligado ao Tecnobyte: quem diz o que há a receber é ele
    corte = (date.today() - timedelta(days=dias)).isoformat()
    n = 0
    for v in con.execute("SELECT v.id, v.forma_pagamento forma, v.total, v.data, v.bandeira_id FROM vendas v WHERE v.orcamento = 0 AND v.estornada = 0 "
                         "AND v.data >= ? AND v.forma_pagamento IN ('credito', 'debito', 'pix') "
                         "AND NOT EXISTS (SELECT 1 FROM recebiveis_cartao r WHERE r.venda_id = v.id)", (corte,)).fetchall():
        n += gerar(con, v["id"], v["forma"], v["total"], v["data"], bandeira_id=v["bandeira_id"])
    if n:
        con.commit()
    return n


def sem_plano(con) -> list[dict]:
    """Pagamentos no cartão ainda a receber em que ninguém escolheu a bandeira (no original: Cartões sem plano)."""
    sincronizar(con)
    return [dict(r) for r in con.execute(
        "SELECT r.venda_id, r.pagamento_id, COALESCE(d.data, v.data) data, COALESCE(c.nome, 'consumidor') cliente, r.forma, r.parcelas, "
        "ROUND(SUM(r.bruto), 2) total, COALESCE(d.comprovante, '') comprovante, d.administradora_id FROM recebiveis_cartao r "
        "JOIN vendas v ON v.id = r.venda_id LEFT JOIN clientes c ON c.id = v.cliente_id "
        "LEFT JOIN dados_cartao d ON d.venda_id = r.venda_id AND d.pagamento_id IS r.pagamento_id "
        "WHERE r.forma IN ('credito', 'debito') AND r.bandeira_id IS NULL GROUP BY r.venda_id, r.pagamento_id "
        "HAVING COUNT(r.recebido_em) = 0 ORDER BY 3 DESC, r.venda_id DESC")]


def resolver_sem_plano(con, pagamentos, bandeira_id, administradora_id=None) -> int:
    """Dá a bandeira (e a administradora) aos pagamentos e refaz os repasses com a taxa e o prazo dela. Tudo ou nada."""
    if not isinstance(pagamentos, list) or not pagamentos or not all(isinstance(p, dict) for p in pagamentos):
        raise ErroNegocio("escolha os pagamentos")
    if not con.execute("SELECT 1 FROM bandeiras_cartao WHERE id = ? AND ativo = 1", (bandeira_id,)).fetchone():
        raise ErroNegocio("escolha a bandeira do cartão")
    if administradora_id and not con.execute("SELECT 1 FROM administradoras_cartao WHERE id = ?", (administradora_id,)).fetchone():
        raise ErroNegocio("essa administradora não existe")
    abertos = {(l["venda_id"], l["pagamento_id"]): l for l in sem_plano(con)}
    escolhidos = {(p.get("venda_id"), p.get("pagamento_id")) for p in pagamentos}
    if not escolhidos <= abertos.keys():
        raise ErroNegocio("algum pagamento já foi resolvido ou recebido: atualize a lista")
    if len({(abertos[c]["forma"], abertos[c]["parcelas"]) for c in escolhidos}) > 1:
        raise ErroNegocio("a seleção aceita somente pagamentos do mesmo tipo e com o mesmo número de parcelas")
    try:
        for venda, pagamento in escolhidos:
            l = abertos[(venda, pagamento)]
            con.execute("DELETE FROM recebiveis_cartao WHERE venda_id = ? AND pagamento_id IS ?", (venda, pagamento))
            gerar(con, venda, l["forma"], l["total"], l["data"], l["parcelas"], bandeira_id, pagamento)
            if pagamento:
                con.execute("UPDATE pagamentos_venda SET bandeira_id = ? WHERE id = ?", (bandeira_id, pagamento))
            else:
                con.execute("UPDATE vendas SET bandeira_id = ? WHERE id = ?", (bandeira_id, venda))
            if administradora_id and not con.execute(
                    "UPDATE dados_cartao SET administradora_id = ? WHERE venda_id = ? AND pagamento_id IS ?",
                    (administradora_id, venda, pagamento)).rowcount:
                gravar_dados(con, venda, {"administradora_id": administradora_id, "comprovante": None, "autorizacao": None,
                                          "data": None, "parcelas": l["parcelas"]}, pagamento)
        con.commit()
    except Exception:
        con.rollback()
        raise
    return len(escolhidos)


def _mes(mes: str | None) -> tuple[str, str, str]:
    """(mes AAAA-MM, primeiro dia, último dia)"""
    mes = mes or date.today().isoformat()[:7]
    try:
        ini = date.fromisoformat(mes[:7] + "-01")
    except ValueError:
        raise ErroNegocio("mês no formato AAAA-MM") from None
    fim = (ini.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return ini.isoformat()[:7], ini.isoformat(), fim.isoformat()


def _filtro(forma, situacao):
    onde, args = [], []
    if forma:
        if forma not in FORMAS:
            raise ErroNegocio(f"forma desconhecida: {forma}")
        onde.append("r.forma = ?")
        args.append(forma)
    if situacao == "pendente":
        onde.append("r.recebido_em IS NULL")
    elif situacao == "recebido":
        onde.append("r.recebido_em IS NOT NULL")
    return onde, args


def listar(con, mes: str | None = None, forma: str = "", situacao: str = "todos", limite: int = -1) -> dict:
    """Repasses previstos no mês, com resumo e quebra por semana. O resumo é do mês todo, a lista respeita o filtro."""
    sincronizar(con)
    mes, ini, fim = _mes(mes)
    hoje = date.today().isoformat()
    onde, args = _filtro(forma, situacao)
    onde = ["r.previsto BETWEEN ? AND ?", *onde]
    linhas = [dict(r) for r in con.execute(
        "SELECT r.id, r.venda_id, v.data venda_data, COALESCE(c.nome, 'consumidor') cliente, r.forma, r.parcela, r.parcelas, "
        "r.bruto, r.taxa_operadora, r.liquido, r.previsto, r.recebido_em, COALESCE(b.nome, '') bandeira, "
        "COALESCE(a.nome, '') administradora, COALESCE(d.comprovante, '') comprovante, COALESCE(d.autorizacao, '') autorizacao "
        "FROM recebiveis_cartao r "
        "JOIN vendas v ON v.id = r.venda_id LEFT JOIN clientes c ON c.id = v.cliente_id "
        "LEFT JOIN bandeiras_cartao b ON b.id = r.bandeira_id "
        "LEFT JOIN dados_cartao d ON d.venda_id = r.venda_id AND d.pagamento_id IS r.pagamento_id AND r.forma <> 'pix' "
        "LEFT JOIN administradoras_cartao a ON a.id = d.administradora_id "
        f"WHERE {' AND '.join(onde)} ORDER BY r.previsto, r.id LIMIT ?", (ini, fim, *args, limite))]
    for l in linhas:
        l["atrasado"] = l["recebido_em"] is None and l["previsto"] < hoje
    resumo = dict(con.execute(
        "SELECT COUNT(*) qtd, COALESCE(SUM(bruto), 0) bruto, COALESCE(SUM(taxa_operadora), 0) taxa, COALESCE(SUM(liquido), 0) liquido, "
        "COALESCE(SUM(CASE WHEN recebido_em IS NOT NULL THEN liquido END), 0) recebido, "
        "COALESCE(SUM(CASE WHEN recebido_em IS NULL THEN liquido END), 0) pendente, "
        "COALESCE(SUM(CASE WHEN recebido_em IS NULL AND previsto < ? THEN liquido END), 0) atrasado "
        "FROM recebiveis_cartao WHERE previsto BETWEEN ? AND ?" + (" AND forma = ?" if forma else ""),
        (hoje, ini, fim, *([forma] if forma else []))).fetchone())
    resumo = {k: round(v, 2) if isinstance(v, float) else v for k, v in resumo.items()}
    semanas: dict[str, dict] = {}
    for r in con.execute("SELECT previsto, liquido, recebido_em FROM recebiveis_cartao WHERE previsto BETWEEN ? AND ?"
                         + (" AND forma = ?" if forma else ""), (ini, fim, *([forma] if forma else []))):
        d = date.fromisoformat(r["previsto"])
        seg = d - timedelta(days=d.weekday())
        s = semanas.setdefault(seg.isoformat(), {"semana": f"{seg:%d/%m} a {seg + timedelta(days=6):%d/%m}", "liquido": 0.0, "pendente": 0.0})
        s["liquido"] = round(s["liquido"] + r["liquido"], 2)
        if r["recebido_em"] is None:
            s["pendente"] = round(s["pendente"] + r["liquido"], 2)
    return {"mes": mes, "resumo": resumo, "semanas": [semanas[k] for k in sorted(semanas)], "linhas": linhas}


def mes_a_mes(con, meses: int = 12) -> list[dict]:
    """Por mês: vendido (pela data da venda) em cada forma, e o que cai (por data prevista): líquido, recebido, pendente."""
    sincronizar(con)
    hoje = date.today()
    ano, mes0 = divmod(hoje.year * 12 + hoje.month - 1 - (meses - 1), 12)  # contar 31 dias por mês trazia um mês a mais
    inicio = date(ano, mes0 + 1, 1).isoformat()
    por_mes: dict[str, dict] = {}

    def linha(m):
        return por_mes.setdefault(m, {"mes": m, "credito": 0.0, "debito": 0.0, "pix": 0.0, "taxa": 0.0, "liquido": 0.0,
                                      "recebido": 0.0, "pendente": 0.0})
    for r in con.execute("SELECT substr(data, 1, 7) mes, forma, ROUND(SUM(total), 2) total FROM v_pagamentos "
                         "WHERE orcamento = 0 AND estornada = 0 AND data >= ? AND forma IN ('credito', 'debito', 'pix') "
                         "GROUP BY 1, 2", (inicio,)):
        linha(r["mes"])[r["forma"]] = r["total"]
    for r in con.execute("SELECT substr(previsto, 1, 7) mes, ROUND(SUM(taxa_operadora), 2) taxa, ROUND(SUM(liquido), 2) liquido, "
                         "ROUND(SUM(CASE WHEN recebido_em IS NOT NULL THEN liquido ELSE 0 END), 2) recebido, "
                         "ROUND(SUM(CASE WHEN recebido_em IS NULL THEN liquido ELSE 0 END), 2) pendente "
                         "FROM recebiveis_cartao WHERE previsto >= ? GROUP BY 1", (inicio,)):
        d = linha(r["mes"])
        d.update(taxa=r["taxa"], liquido=r["liquido"], recebido=r["recebido"], pendente=r["pendente"])
    saida = [por_mes[m] for m in sorted(por_mes)]
    for l in saida:
        l["vendido"] = round(l["credito"] + l["debito"] + l["pix"], 2)
    return saida


def marcar(con, ids=None, mes: str | None = None, forma: str = "", ate: str | None = None, data: str | None = None) -> int:
    """Marca como recebido: os ids dados; ou tudo do mês (mes=) / tudo que venceu até a data (ate=). Devolve quantos."""
    data = data or date.today().isoformat()
    if ids:
        n = con.execute(f"UPDATE recebiveis_cartao SET recebido_em = ? WHERE recebido_em IS NULL AND id IN ({','.join('?' * len(ids))})",
                        (data, *[int(i) for i in ids])).rowcount
    elif mes or ate:
        onde, args = _filtro(forma, "pendente")
        if mes:
            _m, ini, fim = _mes(mes)
            onde += ["r.previsto BETWEEN ? AND ?"]
            args += [ini, fim]
        if ate:
            onde += ["r.previsto <= ?"]
            args += [ate]
        n = con.execute(f"UPDATE recebiveis_cartao AS r SET recebido_em = ? WHERE {' AND '.join(onde)}", (data, *args)).rowcount
    else:
        raise ErroNegocio("diga quais repasses marcar: os escolhidos, o mês ou até uma data")
    con.commit()
    return n


def desfazer(con, ids) -> int:
    if not ids:
        raise ErroNegocio("escolha os repasses")
    n = con.execute(f"UPDATE recebiveis_cartao SET recebido_em = NULL WHERE id IN ({','.join('?' * len(ids))}) AND forma <> 'pix'",
                    [int(i) for i in ids]).rowcount
    con.commit()
    return n


def relatorio(con, de=None, ate=None, formas=None):
    """Relatório imprimível dos repasses previstos no período (usa o mesmo formato dos demais relatórios)."""
    from opensac_core.relatorios_gerais import _periodo, _pronto
    de, ate = _periodo(de, ate)
    sincronizar(con)
    escolhidas = [f for f in (formas.split(",") if isinstance(formas, str) else formas or []) if f in FORMAS] or list(FORMAS)
    marcas = ",".join("?" * len(escolhidas))
    linhas = [dict(r) for r in con.execute(
        "SELECT r.venda_id id, r.previsto, COALESCE(c.nome, 'consumidor') cliente, r.forma, r.parcela || '/' || r.parcelas parcela, "
        "r.bruto, r.taxa_operadora taxa, r.liquido, r.recebido_em, CASE WHEN r.recebido_em IS NULL THEN 'A receber' ELSE 'Recebido' END situacao "
        f"FROM recebiveis_cartao r JOIN vendas v ON v.id = r.venda_id LEFT JOIN clientes c ON c.id = v.cliente_id "
        f"WHERE r.previsto BETWEEN ? AND ? AND r.forma IN ({marcas}) ORDER BY r.forma, r.previsto, r.id", (de, ate, *escolhidas))]
    for l in linhas:
        l["forma"] = FORMAS[l["forma"]]
    return _pronto("Cartões e Pix: crédito, débito e Pix por vencimento",
                   [("id", "Venda", "num"), ("previsto", "Previsto", "data"), ("cliente", "Cliente", "texto"), ("forma", "Forma", "texto"),
                    ("parcela", "Parc.", "texto"), ("bruto", "Bruto", "brl"), ("taxa", "Taxa op.", "brl"), ("liquido", "Líquido", "brl"),
                    ("situacao", "Situação", "texto")], linhas, ("bruto", "taxa", "liquido"),
                   f"{de} a {ate} · pela data de vencimento (igual à da venda se não houver prazo configurado)")


# ---------- cadastro de cartões e bandeiras ----------
_CAMPOS_BANDEIRA = ("taxa_debito", "taxa_credito", "dias_debito", "dias_credito")


def listar_bandeiras(con, so_ativas: bool = False) -> list[dict]:
    sql = ("SELECT b.*, (SELECT COUNT(*) FROM vendas v WHERE v.bandeira_id = b.id) + "
           "(SELECT COUNT(DISTINCT g.venda_id) FROM pagamentos_venda g WHERE g.bandeira_id = b.id) vendas FROM bandeiras_cartao b")
    return [dict(r) for r in con.execute(sql + (" WHERE b.ativo = 1" if so_ativas else "") + " ORDER BY b.nome")]


def _valor(dados: dict, chave: str, inteiro: bool) -> float:
    bruto = str(dados.get(chave, 0) or 0).strip().replace("%", "").replace(",", ".")
    try:
        valor = int(float(bruto)) if inteiro else round(float(bruto), 4)
    except ValueError:
        raise ErroNegocio(f"valor inválido em {chave.replace('_', ' ')}: {dados.get(chave)}") from None
    if valor < 0 or (not inteiro and valor >= 100) or (inteiro and valor > 365):
        raise ErroNegocio(f"valor fora do normal em {chave.replace('_', ' ')}: {dados.get(chave)}")
    return valor


def salvar_bandeira(con, dados: dict, bandeira_id: int | None = None) -> int:
    nome = str(dados.get("nome") or "").strip()
    if not nome:
        raise ErroNegocio("informe o nome da bandeira (ex.: Visa)")
    valores = [_valor(dados, c, c.startswith("dias")) for c in _CAMPOS_BANDEIRA]
    ativo = 0 if str(dados.get("ativo", "1")) in ("0", "False", "false") else 1
    repetida = con.execute("SELECT id FROM bandeiras_cartao WHERE nome = ? COLLATE NOCASE AND id IS NOT ?", (nome, bandeira_id)).fetchone()
    if repetida:
        raise ErroNegocio(f"já existe a bandeira {nome}")
    with con:
        if bandeira_id is None:
            return con.execute("INSERT INTO bandeiras_cartao (nome, taxa_debito, taxa_credito, dias_debito, dias_credito, ativo) "
                               "VALUES (?, ?, ?, ?, ?, ?)", (nome, *valores, ativo)).lastrowid
        if con.execute("UPDATE bandeiras_cartao SET nome = ?, taxa_debito = ?, taxa_credito = ?, dias_debito = ?, dias_credito = ?, "
                       "ativo = ? WHERE id = ?", (nome, *valores, ativo, bandeira_id)).rowcount == 0:
            raise ErroNegocio(f"a bandeira {bandeira_id} não existe")
    return bandeira_id


def excluir_bandeira(con, bandeira_id: int) -> None:
    """Só exclui bandeira sem vendas; com vendas, desative (as vendas antigas guardam a bandeira)."""
    # na venda dividida a bandeira fica em cada parte, não na venda
    if any(con.execute(f"SELECT 1 FROM {tabela} WHERE bandeira_id = ? LIMIT 1", (bandeira_id,)).fetchone()
           for tabela in ("vendas", "pagamentos_venda", "recebiveis_cartao")):
        raise ErroNegocio("esta bandeira já tem vendas: desmarque “Ativa” em vez de excluir")
    with con:
        con.execute("DELETE FROM bandeiras_cartao WHERE id = ?", (bandeira_id,))


# ---------- administradoras (quem opera a maquininha) ----------
def listar_administradoras(con, so_ativas: bool = False) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT a.*, (SELECT COUNT(DISTINCT venda_id) FROM dados_cartao d WHERE d.administradora_id = a.id) vendas "
        "FROM administradoras_cartao a" + (" WHERE a.ativo = 1" if so_ativas else "") + " ORDER BY a.nome COLLATE NOCASE")]


def salvar_administradora(con, dados: dict, adm_id: int | None = None) -> int:
    nome = str(dados.get("nome") or "").strip()
    if not nome or len(nome) > 60:
        raise ErroNegocio("informe o nome da administradora, até 60 letras (ex.: Cielo, Stone, PagSeguro)")
    ativo = 0 if str(dados.get("ativo", "1")) in ("0", "False", "false") else 1
    if con.execute("SELECT 1 FROM administradoras_cartao WHERE nome = ? COLLATE NOCASE AND id IS NOT ?", (nome, adm_id)).fetchone():
        raise ErroNegocio(f"já existe a administradora {nome}")
    with con:
        if adm_id is None:
            return con.execute("INSERT INTO administradoras_cartao (nome, ativo) VALUES (?, ?)", (nome, ativo)).lastrowid
        if con.execute("UPDATE administradoras_cartao SET nome = ?, ativo = ? WHERE id = ?", (nome, ativo, adm_id)).rowcount == 0:
            raise ErroNegocio(f"a administradora {adm_id} não existe")
    return adm_id


def excluir_administradora(con, adm_id: int) -> None:
    if con.execute("SELECT 1 FROM dados_cartao WHERE administradora_id = ? LIMIT 1", (adm_id,)).fetchone():
        raise ErroNegocio("esta administradora já tem vendas: marque “Ativa: Não” em vez de excluir")
    with con:
        con.execute("DELETE FROM administradoras_cartao WHERE id = ?", (adm_id,))
