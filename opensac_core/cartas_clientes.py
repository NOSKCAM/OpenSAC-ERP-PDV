"""Clientes > Relatórios: Ficha cadastral e Cartas de inclusão / exclusão no SPC (PDF), como no manual do original.

A ficha lê a pessoa completa (telefones, internet, contatos, referências). A carta de inclusão lista as contas
vencidas em aberto; a de exclusão, as contas quitadas que tinham sido pagas com atraso (a dívida que foi paga)."""
from datetime import date

from opensac_core.pdf import Documento, _brl, _dados_empresa, cabecalho
from opensac_core.servicos import ErroNegocio

TIPOS = {"ficha": "Ficha cadastral", "spc_inclusao": "Carta de inclusão no SPC", "spc_exclusao": "Carta de exclusão do SPC"}
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro")


def _br(iso) -> str:
    iso = str(iso or "")
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) >= 10 else ""


def _cliente(con, cliente_id: int) -> dict:
    c = con.execute("SELECT * FROM clientes WHERE id = ?", (int(cliente_id),)).fetchone()
    if c is None:
        raise ErroNegocio("cliente não encontrado")
    c = dict(c)
    pessoa = {}
    if c.get("pessoa_id"):
        from opensac_core import pessoas
        try:
            pessoa = pessoas.obter(con, c["pessoa_id"])
        except ErroNegocio:
            pessoa = {}
    for k, v in pessoa.items():  # o que o cadastro do cliente não tem vem da ficha da pessoa (grupo, IE…)
        if v not in (None, "") and not isinstance(v, list) and c.get(k) in (None, ""):
            c[k] = v
    for lista in ("telefones", "internet", "contatos", "referencias"):
        c[lista] = pessoa.get(lista, [])
    return c


def _endereco(c: dict) -> str:
    rua = ", ".join(str(c[k]) for k in ("logradouro", "numero", "complemento") if c.get(k))
    cidade = " - ".join(str(c[k]) for k in ("localidade", "uf") if c.get(k))
    return " · ".join(x for x in (rua, c.get("bairro") or "", cidade, f"CEP {c['cep']}" if c.get("cep") else "") if x)


def _par(d: Documento, rotulo: str, valor) -> None:
    if valor not in (None, "", 0, 0.0):
        d.texto_longo(f"{rotulo}: {valor}", 10, mono=False)


def _secao(d: Documento, titulo: str) -> None:
    d.espaco(6)
    d.texto(titulo, 11, negrito=True, mono=False, espaco=2)
    d.linha()


def ficha_pdf(con, cliente_id: int, empresa: str) -> bytes:
    c = _cliente(con, cliente_id)
    d = Documento(f"Ficha cadastral {cliente_id}")
    cabecalho(d, con, empresa, 14, 30)
    d.texto(f"FICHA CADASTRAL DO CLIENTE Nº {cliente_id}", 13, negrito=True, mono=False, espaco=6)
    _secao(d, "Identificação")
    _par(d, "Nome", c.get("nome"))
    _par(d, "Nome usual", c.get("nome_usual"))
    _par(d, "CPF/CNPJ", c.get("documento"))
    _par(d, "RG / IE", c.get("rg_ie") or c.get("ie"))
    _par(d, "Nascimento", _br(c.get("data_nascimento")))
    _par(d, "Cadastrado em", _br(c.get("data_cadastro")))
    _par(d, "Sexo", c.get("sexo"))
    _par(d, "Estado civil", c.get("estado_civil"))
    _secao(d, "Endereço e contato")
    _par(d, "Endereço", _endereco(c))
    _par(d, "País", c.get("pais"))
    _par(d, "Residência", c.get("residencia"))
    fones = [t["numero"] + (f" ({t['observacao']})" if t.get("observacao") else "") for t in c["telefones"]]
    _par(d, "Telefones", " / ".join(fones) or " / ".join(x for x in (c.get("telefone"), c.get("celular")) if x))
    _par(d, "E-mail / internet", " / ".join(i["endereco"] for i in c["internet"]) or c.get("email"))
    _secao(d, "Dados do cliente")
    _par(d, "Grupo", c.get("grupo"))
    _par(d, "Limite de crédito", _brl(c["limite_credito"]) if c.get("limite_credito") else "")
    _par(d, "Renda mensal", _brl(c["renda_mensal"]) if c.get("renda_mensal") else "")
    _par(d, "Profissão", c.get("profissao"))
    _par(d, "Local de trabalho", c.get("local_trabalho"))
    _par(d, "Pai", c.get("nome_pai"))
    _par(d, "Mãe", c.get("nome_mae"))
    _par(d, "Cônjuge", c.get("nome_conjuge"))
    if c["contatos"]:
        _secao(d, "Contatos")
        for ct in c["contatos"]:
            d.texto_longo(" — ".join(x for x in (ct.get("nome"), ct.get("observacao")) if x), 10, mono=False)
    if c["referencias"]:
        _secao(d, "Referências")
        for r in c["referencias"]:
            d.texto_longo(" — ".join(x for x in (r.get("nome"), r.get("telefone"), r.get("observacao")) if x), 10, mono=False)
    if c.get("observacoes") or c.get("aviso"):
        _secao(d, "Observações")
        _par(d, "Aviso", c.get("aviso"))
        if c.get("observacoes"):
            d.texto_longo(str(c["observacoes"]), 10, mono=False)
    d.espaco(30)
    d.linha()
    d.texto("Assinatura do cliente", 9, mono=False)
    return d.gerar()


def _contas(con, cliente_id: int, inclusao: bool) -> list[dict]:
    hoje = date.today().isoformat()
    if inclusao:
        sql = ("SELECT id, documento, parcela, vencimento, valor - pago AS valor FROM titulos WHERE tipo = 'receber' "
               "AND parte = ? AND quitado = 0 AND vencimento < ? ORDER BY vencimento")
        return [dict(r) for r in con.execute(sql, (str(cliente_id), hoje))]
    sql = ("SELECT id, documento, parcela, vencimento, total_recebido AS valor, data_recebimento FROM titulos "
           "WHERE tipo = 'receber' AND parte = ? AND quitado = 1 AND data_recebimento > vencimento AND COALESCE(forma_recebimento, '') <> 'cancelada' "
           "ORDER BY data_recebimento DESC LIMIT 30")
    return [dict(r) for r in con.execute(sql, (str(cliente_id),))]


def carta_spc_pdf(con, cliente_id: int, empresa: str, inclusao: bool) -> bytes:
    c = _cliente(con, cliente_id)
    contas = _contas(con, cliente_id, inclusao)
    titulo = TIPOS["spc_inclusao" if inclusao else "spc_exclusao"]
    d = Documento(f"{titulo} {cliente_id}")
    cabecalho(d, con, empresa, 14, 30)
    _dados_empresa(d, con, {"empresa_doc", "empresa_end"})
    hoje = date.today()
    d.espaco(10)
    d.texto_longo(f"{hoje.day} de {MESES[hoje.month - 1]} de {hoje.year}.", 10, mono=False)
    d.espaco(8)
    d.texto("Ao Serviço de Proteção ao Crédito (SPC)", 11, negrito=True, mono=False, espaco=6)
    d.texto(titulo.upper(), 12, negrito=True, mono=False, espaco=8)
    if inclusao:
        pedido = ("Solicitamos a INCLUSÃO, no cadastro de inadimplentes, do consumidor abaixo identificado, "
                  "que deixou de pagar as contas relacionadas, para o bloqueio do seu crédito.")
    else:
        pedido = ("Solicitamos a EXCLUSÃO do registro do consumidor abaixo identificado, que quitou o débito "
                  "que deu origem à inclusão, para o desbloqueio do seu crédito.")
    d.texto_longo(pedido, 10, mono=False, espaco=6)
    _secao(d, "Consumidor")
    _par(d, "Nome", c.get("nome"))
    _par(d, "CPF/CNPJ", c.get("documento"))
    _par(d, "RG", c.get("rg_ie") or c.get("ie"))
    _par(d, "Nascimento", _br(c.get("data_nascimento")))
    _par(d, "Filiação", " e ".join(x for x in (c.get("nome_pai"), c.get("nome_mae")) if x))
    _par(d, "Endereço", _endereco(c))
    _secao(d, "Contas vencidas em aberto" if inclusao else "Contas quitadas (pagas com atraso)")
    if not contas:
        d.texto("Nenhuma conta nesta situação.", 10, mono=False)
    for t in contas:
        doc = t.get("documento") or t["id"]
        parcela = f" parcela {t['parcela']}" if t.get("parcela") else ""
        extra = f" · paga em {_br(t['data_recebimento'])}" if t.get("data_recebimento") else ""
        d.texto_longo(f"Documento {doc}{parcela} · vencimento {_br(t['vencimento'])} · {_brl(t['valor'] or 0)}{extra}", 10, mono=False)
    if contas:
        d.texto(f"Total: {_brl(round(sum(t['valor'] or 0 for t in contas), 2))}", 10, negrito=True, mono=False)
    d.espaco(36)
    d.linha()
    d.texto(f"{empresa} — responsável", 9, mono=False)
    return d.gerar()


def documento_pdf(con, tipo: str, cliente_id: int, empresa: str) -> bytes:
    if tipo not in TIPOS:
        raise ErroNegocio(f"documento desconhecido: {tipo}")
    if tipo == "ficha":
        return ficha_pdf(con, cliente_id, empresa)
    return carta_spc_pdf(con, cliente_id, empresa, inclusao=tipo == "spc_inclusao")
