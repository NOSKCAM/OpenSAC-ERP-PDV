"""Pessoas: uma ficha só para quem pode ser cliente, fornecedor, vendedor e/ou transportador.

A ficha guarda os dados comuns (documento, endereço, telefones, internet, contatos, referências). Ao salvar, os dados
seguem para os cadastros de cada papel marcado (clientes, fornecedores, vendedores, transportadores), que continuam
sendo o que vendas, compras e financeiro usam. Cadastros antigos sem ficha ganham uma na primeira listagem.
"""
from __future__ import annotations

from datetime import date

from opensac_core import cadastros
from opensac_core.db import numero_do_papel
from opensac_core.servicos import ErroDuplicado, ErroNegocio, normalizar_documento

PAPEIS = ("cliente", "fornecedor", "vendedor", "transportador")
TABELA_DO_PAPEL = {"cliente": "clientes", "fornecedor": "fornecedores", "vendedor": "vendedores",
                   "transportador": "transportadores"}
TIPOS = ("Física", "Jurídica", "Estrangeira")
INDICADORES_IE = ("Contribuinte ICMS", "Contribuinte isento", "Não contribuinte")
TIPOS_INTERNET = ("E-mail", "Site", "Facebook", "Instagram", "WhatsApp", "Outro")
TEXTOS = ("nome", "nome_usual", "tipo_pessoa", "id_estrangeiro", "indicador_ie", "ie", "im", "suframa", "grupo",
          "cep", "logradouro", "numero", "complemento", "bairro", "localidade", "uf", "pais", "aviso", "observacoes")
CLIENTE_TEXTOS = ("residencia", "sexo", "estado_civil", "nome_pai", "nome_mae", "nome_conjuge", "profissao", "local_trabalho")
CLIENTE_NUMEROS = ("limite_credito", "renda_mensal")
CLIENTE_VENDEDOR = "vendedor_vinculado"  # id do vendedor que atende o cliente: Vendas já o escolhe sozinha
TEXTOS = TEXTOS + CLIENTE_TEXTOS
DATAS = {"data_nascimento": "data de nascimento", "data_cadastro": "data de cadastro"}
LISTAS = {"telefones": ("pessoa_telefones", ("ordem", "numero", "observacao")),
          "internet": ("pessoa_internet", ("ordem", "tipo", "endereco", "observacao")),
          "contatos": ("pessoa_contatos", ("ordem", "nome", "observacao")),
          "referencias": ("pessoa_referencias", ("nome", "telefone", "observacao"))}
_ENDERECO = ("cep", "logradouro", "numero", "complemento", "bairro", "localidade", "uf", "pais")


def _limpa(v) -> str | None:
    return " ".join(str(v or "").split()) or None


def _tipo_do_documento(doc: str | None) -> str:
    return "Jurídica" if doc and len(doc) == 14 else "Física"


# ---------- cadastros antigos viram pessoas ----------
def importar(con) -> int:
    novos = fichas_que_faltam(con)
    con.commit()
    return novos


def fichas_que_faltam(con) -> int:
    """(sem commit) Cria a ficha de cada cliente/fornecedor/vendedor/transportador que ainda não tem. Mesmo CPF/CNPJ = mesma pessoa."""
    novos = 0
    for papel, tabela in TABELA_DO_PAPEL.items():
        linhas = con.execute(f"SELECT * FROM {tabela} WHERE pessoa_id IS NULL").fetchall()
        for r in linhas:
            r = dict(r)
            doc = r.get("documento")
            pessoa = con.execute("SELECT id FROM pessoas WHERE documento = ?", (doc,)).fetchone() if doc else None
            if pessoa is None:
                grupo = None
                if papel == "cliente" and r.get("grupo_id"):
                    g = con.execute("SELECT nome FROM grupos_clientes WHERE id = ?", (r["grupo_id"],)).fetchone()
                    grupo = g["nome"] if g else None
                pid = con.execute(
                    "INSERT INTO pessoas (id, nome, nome_usual, tipo_pessoa, documento, ie, grupo, data_nascimento, data_cadastro, "
                    "cep, logradouro, numero, complemento, bairro, localidade, uf, pais, aviso, observacoes, ativo"
                    + (", " + ", ".join(CLIENTE_TEXTOS + CLIENTE_NUMEROS) if papel == "cliente" else "") + ") "
                    "VALUES (" + ",".join("?" * (20 + (10 if papel == "cliente" else 0))) + ")",
                    (numero_do_papel(con, "pessoas", r["id"]), r["nome"], r.get("nome_usual"), _tipo_do_documento(doc), doc, r.get("rg_ie"), grupo, r.get("data_nascimento"),
                     r.get("data_cadastro"), *(r.get(c) for c in _ENDERECO), r.get("aviso"), r.get("observacoes"),
                     r.get("ativo", 1), *((r.get(c) for c in CLIENTE_TEXTOS + CLIENTE_NUMEROS) if papel == "cliente" else ()))
                ).lastrowid
                n = 1
                for campo in ("telefone", "celular"):
                    if r.get(campo):
                        con.execute("INSERT INTO pessoa_telefones (pessoa_id, ordem, numero, observacao) VALUES (?,?,?,?)",
                                    (pid, n, r[campo], "Celular" if campo == "celular" else None))
                        n += 1
                if r.get("email"):
                    con.execute("INSERT INTO pessoa_internet (pessoa_id, ordem, tipo, endereco) VALUES (?,1,'E-mail',?)",
                                (pid, r["email"]))
                if papel == "cliente":
                    for c in con.execute("SELECT ordem, nome, observacao FROM contatos_cliente WHERE cliente_id = ?", (r["id"],)):
                        con.execute("INSERT INTO pessoa_contatos (pessoa_id, ordem, nome, observacao) VALUES (?,?,?,?)",
                                    (pid, c["ordem"], c["nome"], c["observacao"]))
                    for c in con.execute("SELECT nome, telefone, observacao FROM referencias_cliente WHERE cliente_id = ?", (r["id"],)):
                        con.execute("INSERT INTO pessoa_referencias (pessoa_id, nome, telefone, observacao) VALUES (?,?,?,?)",
                                    (pid, c["nome"], c["telefone"], c["observacao"]))
                novos += 1
            else:
                pid = pessoa["id"]
            con.execute(f"UPDATE pessoas SET {papel} = 1 WHERE id = ?", (pid,))
            con.execute(f"UPDATE {tabela} SET pessoa_id = ? WHERE id = ?", (pid, r["id"]))
    return novos


# ---------- leitura ----------
def _sincronizar(con) -> None:
    """Cadastros antigos (clientes/vendedores… sem pessoa) viram pessoas antes de listar."""
    _limpar_orfas(con)
    pendente = any(con.execute(f"SELECT 1 FROM {t} WHERE pessoa_id IS NULL LIMIT 1").fetchone()
                   for t in TABELA_DO_PAPEL.values())
    if pendente:
        importar(con)


def listar(con) -> list[dict]:
    _sincronizar(con)
    return [dict(l) for l in con.execute(
        "SELECT p.*, (SELECT numero FROM pessoa_telefones t WHERE t.pessoa_id = p.id ORDER BY ordem, id LIMIT 1) AS telefone "
        "FROM pessoas p ORDER BY p.nome COLLATE NOCASE")]


def localizar(con, papel: str) -> list[dict]:
    """Lista leve para o Localizar (…) da venda: só quem tem o papel, com o número do cadastro do papel,
    todos os telefones e e-mails juntos (para pesquisar por qualquer um)."""
    if papel not in TABELA_DO_PAPEL:
        raise ErroNegocio(f"papel inválido: {papel}")
    tabela = TABELA_DO_PAPEL[papel]
    _sincronizar(con)
    return [dict(l) for l in con.execute(
        f"SELECT r.id AS id, p.id AS pessoa_id, p.nome, p.nome_usual, p.documento, p.ie, p.im, p.tipo_pessoa, "
        "TRIM(COALESCE(p.logradouro, '') || CASE WHEN COALESCE(p.numero, '') <> '' THEN ', ' || p.numero ELSE '' END) AS endereco, "
        "p.complemento, p.bairro, p.cep, p.uf, p.pais, "
        "TRIM(COALESCE(p.localidade, '') || CASE WHEN COALESCE(p.uf, '') <> '' THEN ' - ' || p.uf ELSE '' END) AS localidade, "
        "(SELECT GROUP_CONCAT(numero, ' / ') FROM pessoa_telefones t WHERE t.pessoa_id = p.id) AS telefones, "
        "(SELECT GROUP_CONCAT(endereco, ' / ') FROM pessoa_internet i WHERE i.pessoa_id = p.id) AS emails, "
        "(SELECT vd.nome FROM vendedores vd WHERE vd.id = p.vendedor_vinculado) AS vinculado, "
        "TRIM(CASE WHEN p.vendedor = 1 THEN 'VENDEDOR ' ELSE '' END || CASE WHEN p.cliente = 1 THEN 'CLIENTE ' ELSE '' END || "
        "CASE WHEN p.fornecedor = 1 THEN 'FORNECEDOR ' ELSE '' END || CASE WHEN p.transportador = 1 THEN 'TRANSPORTADOR' ELSE '' END) AS funcao "
        f"FROM {tabela} r JOIN pessoas p ON p.id = r.pessoa_id WHERE p.{papel} = 1 AND COALESCE(p.ativo, 1) = 1 ORDER BY p.nome COLLATE NOCASE")]


def lista_telefonica(con) -> list[dict]:
    """Lista telefônica do manual: todas as pessoas ativas com telefone (clientes, fornecedores, vendedores,
    transportadores e os telefones avulsos, que são pessoas sem nenhum desses papéis, como no original)."""
    _sincronizar(con)
    linhas = []
    for l in con.execute(
            "SELECT p.id, p.nome, p.nome_usual, p.cliente, p.fornecedor, p.vendedor, p.transportador, "
            "(SELECT GROUP_CONCAT(numero || CASE WHEN COALESCE(observacao, '') <> '' THEN ' (' || observacao || ')' ELSE '' END, ' / ') "
            " FROM (SELECT numero, observacao FROM pessoa_telefones t WHERE t.pessoa_id = p.id ORDER BY ordem, id)) AS telefones "
            "FROM pessoas p WHERE COALESCE(p.ativo, 1) = 1 ORDER BY p.nome COLLATE NOCASE"):
        if not l["telefones"]:
            continue
        papeis = [r for c, r in (("cliente", "Cliente"), ("fornecedor", "Fornecedor"), ("vendedor", "Vendedor"),
                                 ("transportador", "Transportador")) if l[c]]
        linhas.append({"pessoa_id": l["id"], "nome": l["nome"], "nome_usual": l["nome_usual"] or "",
                       "tipo": ", ".join(papeis) or "Avulso", "telefones": l["telefones"]})
    return linhas


def obter(con, pessoa_id: int) -> dict:
    p = con.execute("SELECT * FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    if p is None:
        raise ErroNegocio(f"pessoa {pessoa_id} não existe")
    p = dict(p)
    for nome, (tabela, colunas) in LISTAS.items():
        p[nome] = [dict(l) for l in con.execute(
            f"SELECT {', '.join(colunas)} FROM {tabela} WHERE pessoa_id = ? ORDER BY id", (pessoa_id,))]
    for papel, tabela in TABELA_DO_PAPEL.items():
        r = con.execute(f"SELECT id FROM {tabela} WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
        p[f"{papel}_id"] = r["id"] if r else None  # número do cadastro daquele papel (usado por vendas, compras, contas)
    return p


# ---------- gravação ----------
def _exigir_documento(con, saida: dict, pessoa_id: int | None) -> None:
    from opensac_core import configuracao
    if configuracao.obter(con, "pessoa_exige_documento") != "1":
        return
    atual = dict(con.execute("SELECT tipo_pessoa, documento, id_estrangeiro FROM pessoas WHERE id = ?", (pessoa_id or 0,)).fetchone() or {})
    novo = {**atual, **saida}
    campo = "id_estrangeiro" if novo.get("tipo_pessoa") == "Estrangeira" else "documento"
    if not novo.get(campo):
        raise ErroNegocio("informe o CPF/CNPJ (obrigatório em Configurações gerais > Geral)" if campo == "documento"
                          else "informe o documento de estrangeiro (Id estrangeiro)")


def _validar(con, dados: dict, pessoa_id: int | None) -> dict:
    saida: dict = {}
    for campo in TEXTOS:
        if campo in dados:
            saida[campo] = cadastros.texto_do_campo(campo, dados[campo])
    from opensac_core import configuracao
    configuracao.conferir_cadastro(con, "pessoa", saida)
    if "nome" in saida and not saida["nome"]:
        raise ErroNegocio("o nome é obrigatório")
    if pessoa_id is None and not saida.get("nome"):
        raise ErroNegocio("o nome é obrigatório")
    for campo in CLIENTE_NUMEROS:
        if campo in dados:
            try:
                valor = float(str(dados[campo] or 0).replace(",", "."))
            except ValueError:
                raise ErroNegocio(f"{campo.replace('_', ' ')} deve ser um número") from None
            if valor < 0:
                raise ErroNegocio(f"{campo.replace('_', ' ')} não pode ser negativo")
            saida[campo] = valor
    if "documento" in dados:
        saida["documento"] = normalizar_documento(dados["documento"])
        if saida["documento"] and not dados.get("tipo_pessoa"):
            saida.setdefault("tipo_pessoa", _tipo_do_documento(saida["documento"]))
        if saida["documento"]:
            dono = con.execute("SELECT id, nome FROM pessoas WHERE documento = ? AND id <> ?",
                               (saida["documento"], pessoa_id or 0)).fetchone()
            if dono:
                raise ErroDuplicado(f"CPF/CNPJ já cadastrado na pessoa {dono['id']} ({dono['nome']})")
    if CLIENTE_VENDEDOR in dados:
        texto = str(dados[CLIENTE_VENDEDOR] or "").partition(" · ")[0].strip()
        if texto and (not texto.isdigit() or con.execute("SELECT 1 FROM vendedores WHERE id = ?", (int(texto),)).fetchone() is None):
            raise ErroNegocio(f"o vendedor {texto} não está cadastrado")
        saida[CLIENTE_VENDEDOR] = int(texto) if texto else None
    _exigir_documento(con, saida, pessoa_id)
    if saida.get("tipo_pessoa") and saida["tipo_pessoa"] not in TIPOS:
        raise ErroNegocio("tipo de pessoa: " + ", ".join(TIPOS))
    for campo, nome in DATAS.items():
        if campo in dados:
            valor = _limpa(dados[campo])
            if valor:
                try:
                    date.fromisoformat(valor)
                except ValueError:
                    raise ErroNegocio(f"{nome} deve ser AAAA-MM-DD") from None
            saida[campo] = valor
    for papel in PAPEIS:
        if papel in dados:
            saida[papel] = 0 if str(dados[papel]).strip().lower() in ("0", "false", "não", "nao", "n", "") else 1
    if "ativo" in dados:
        saida["ativo"] = 0 if str(dados["ativo"]).strip().lower() in ("0", "false", "não", "nao", "n", "") else 1
    return saida


def _gravar_listas(con, pessoa_id: int, dados: dict) -> None:
    from opensac_core import configuracao
    for nome, (tabela, colunas) in LISTAS.items():
        if nome not in dados:
            continue
        itens = dados[nome] or []
        if len(itens) > 100:
            raise ErroNegocio(f"no máximo 100 itens em {nome}")
        con.execute(f"DELETE FROM {tabela} WHERE pessoa_id = ?", (pessoa_id,))
        principal = {"telefones": "numero", "internet": "endereco"}.get(nome, "nome")
        for n, item in enumerate(itens, start=1):
            valores = {c: _limpa(item.get(c)) for c in colunas if c != "ordem"}
            if nome != "internet":
                valores = {c: configuracao.maiusculo(con, v) for c, v in valores.items()}
            if not valores.get(principal):
                raise ErroNegocio(f"preencha o campo principal de cada linha em {nome}")
            if "ordem" in colunas:
                valores = {"ordem": int(item.get("ordem") or n), **valores}
            con.execute(f"INSERT INTO {tabela} (pessoa_id, {', '.join(valores)}) VALUES (?, {', '.join('?' * len(valores))})",
                        [pessoa_id, *valores.values()])


def _sincronizar_papeis(con, pessoa_id: int) -> None:
    """Leva os dados da ficha para o cadastro de cada papel (cria, atualiza ou deixa inativo)."""
    p = obter(con, pessoa_id)
    fones = [t["numero"] for t in p["telefones"]]
    email = next((i["endereco"] for i in p["internet"] if i.get("tipo") == "E-mail" or "@" in (i["endereco"] or "")), None)
    base = {"nome": p["nome"], "nome_usual": p["nome_usual"], "documento": p["documento"], "rg_ie": p["ie"],
            "telefone": fones[0] if fones else None, "celular": fones[1] if len(fones) > 1 else None,
            "data_cadastro": p["data_cadastro"], "observacoes": p["observacoes"], "email": email,
            **{c: p[c] for c in _ENDERECO}}
    for papel, tabela in TABELA_DO_PAPEL.items():
        existente = con.execute(f"SELECT id FROM {tabela} WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
        if existente is None and p["documento"]:
            por_doc = con.execute(f"SELECT id, pessoa_id, nome FROM {tabela} WHERE documento = ?", (p["documento"],)).fetchone()
            if por_doc and por_doc["pessoa_id"] not in (None, pessoa_id):
                raise ErroDuplicado(f"esse CPF/CNPJ já é {papel} de outra pessoa ({por_doc['nome']})")
            existente = por_doc
        dados = dict(base)
        dados["ativo"] = 1 if (p[papel] and p["ativo"]) else 0
        if papel == "cliente":
            dados["aviso"], dados["data_nascimento"] = p["aviso"], p["data_nascimento"]
            dados["grupo_id"] = cadastros._grupo_id(con, p["grupo"])
            dados.update({c: p[c] for c in (*CLIENTE_TEXTOS, *CLIENTE_NUMEROS, CLIENTE_VENDEDOR)})
        colunas_tabela = {l["name"] for l in con.execute(f"PRAGMA table_info({tabela})")}
        dados = {k: v for k, v in dados.items() if k in colunas_tabela}
        if existente is not None:
            con.execute(f"UPDATE {tabela} SET pessoa_id = ?, {', '.join(f'{c} = ?' for c in dados)} WHERE id = ?",
                        [pessoa_id, *dados.values(), existente["id"]])
            papel_id = existente["id"]
        elif p[papel]:
            dados["pessoa_id"] = pessoa_id
            if papel == "cliente" and (codigo := cadastros.proximo_codigo_cliente(con)) is not None:
                dados["id"] = codigo
            dados["id"] = numero_do_papel(con, tabela, pessoa_id) or dados.get("id")
            papel_id = con.execute(f"INSERT INTO {tabela} ({', '.join(dados)}) VALUES ({', '.join('?' * len(dados))})",
                                   list(dados.values())).lastrowid
        else:
            continue
        if papel == "cliente":
            con.execute("DELETE FROM contatos_cliente WHERE cliente_id = ?", (papel_id,))
            con.execute("DELETE FROM referencias_cliente WHERE cliente_id = ?", (papel_id,))
            for n, c in enumerate(p["contatos"], start=1):
                con.execute("INSERT INTO contatos_cliente (cliente_id, ordem, nome, observacao) VALUES (?,?,?,?)",
                            (papel_id, c["ordem"] or n, c["nome"], c["observacao"]))
            for r in p["referencias"]:
                con.execute("INSERT INTO referencias_cliente (cliente_id, nome, telefone, observacao) VALUES (?,?,?,?)",
                            (papel_id, r["nome"], r["telefone"], r["observacao"]))


def salvar(con, dados: dict, pessoa_id: int | None = None) -> int:
    """Cria (pessoa_id None) ou altera a pessoa; listas ausentes em `dados` ficam como estão."""
    if pessoa_id is not None and con.execute("SELECT 1 FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone() is None:
        raise ErroNegocio(f"pessoa {pessoa_id} não existe")
    campos = _validar(con, dados, pessoa_id)
    try:
        with con:
            if pessoa_id is None:
                codigo = str(dados.get("id") or "").strip()  # manual: o código pode ser digitado; vazio = automático
                if codigo:
                    if not codigo.isdigit() or int(codigo) <= 0:
                        raise ErroNegocio("o código deve ser um número maior que zero")
                    if con.execute("SELECT 1 FROM pessoas WHERE id = ?", (int(codigo),)).fetchone():
                        raise ErroNegocio(f"o código {codigo} já é de outra pessoa")
                    campos["id"] = int(codigo)
                campos.setdefault("data_cadastro", date.today().isoformat())
                campos.setdefault("ativo", 1)
                pessoa_id = con.execute(f"INSERT INTO pessoas ({', '.join(campos)}) VALUES ({', '.join('?' * len(campos))})",
                                        list(campos.values())).lastrowid
            elif campos:
                con.execute(f"UPDATE pessoas SET {', '.join(f'{c} = ?' for c in campos)} WHERE id = ?",
                            [*campos.values(), pessoa_id])
            _gravar_listas(con, pessoa_id, dados)
            _sincronizar_papeis(con, pessoa_id)
    except ErroNegocio:
        raise
    return pessoa_id


def refletir_do_papel(con, tabela: str, id_: int, acao: str) -> None:
    """Quem mexe direto em clientes/fornecedores/vendedores/transportadores (API antiga, importação) mantém a ficha de
    Pessoas em dia: criar = ganha ficha, alterar = ficha acompanha, excluir = sai a ficha (ou só o papel)."""
    papel = next((k for k, v in TABELA_DO_PAPEL.items() if v == tabela), None)
    if papel is None:
        return
    if acao == "criar":
        importar(con)
        return
    r = con.execute(f"SELECT * FROM {tabela} WHERE id = ?", (id_,)).fetchone()
    if acao == "excluir" or r is None:
        return  # a ficha órfã some na próxima listagem (ver `_limpar_orfas`)
    r = dict(r)
    if not r.get("pessoa_id"):
        importar(con)
        return
    pid = r["pessoa_id"]
    doc = r.get("documento")
    if doc and con.execute("SELECT 1 FROM pessoas WHERE documento = ? AND id <> ?", (doc, pid)).fetchone():
        raise ErroDuplicado("esse CPF/CNPJ já pertence a outra pessoa")
    campos = {"nome": r["nome"], "nome_usual": r.get("nome_usual"), "documento": doc, "ie": r.get("rg_ie"),
              **{c: r.get(c) for c in _ENDERECO}, "observacoes": r.get("observacoes")}
    if papel == "cliente":
        campos.update({"aviso": r.get("aviso"), "data_nascimento": r.get("data_nascimento"),
                       **{c: r.get(c) for c in CLIENTE_TEXTOS + CLIENTE_NUMEROS}})
    with con:
        con.execute(f"UPDATE pessoas SET {', '.join(f'{c} = ?' for c in campos)} WHERE id = ?", [*campos.values(), pid])
        outros = [t for k, t in TABELA_DO_PAPEL.items() if k != papel and con.execute(
            f"SELECT 1 FROM {t} WHERE pessoa_id = ?", (pid,)).fetchone()]
        if not outros:  # só este papel: o "ativo" da ficha é o dele
            con.execute("UPDATE pessoas SET ativo = ? WHERE id = ?", (r.get("ativo", 1), pid))
        for ordem, campo in ((1, "telefone"), (2, "celular")):
            if not r.get(campo):
                continue
            achou = con.execute("SELECT id FROM pessoa_telefones WHERE pessoa_id = ? AND ordem = ?", (pid, ordem)).fetchone()
            if achou:
                con.execute("UPDATE pessoa_telefones SET numero = ? WHERE id = ?", (r[campo], achou["id"]))
            else:
                con.execute("INSERT INTO pessoa_telefones (pessoa_id, ordem, numero) VALUES (?,?,?)", (pid, ordem, r[campo]))
        if r.get("email"):
            achou = con.execute("SELECT id FROM pessoa_internet WHERE pessoa_id = ? AND tipo = 'E-mail' ORDER BY ordem LIMIT 1",
                                (pid,)).fetchone()
            if achou:
                con.execute("UPDATE pessoa_internet SET endereco = ? WHERE id = ?", (r["email"], achou["id"]))
            else:
                con.execute("INSERT INTO pessoa_internet (pessoa_id, ordem, tipo, endereco) VALUES (?,1,'E-mail',?)", (pid, r["email"]))


def perdeu_papel(con, tabela: str, pessoa_id: int | None) -> None:
    """O cadastro saiu de clientes/fornecedores/...: a ficha perde só esse papel, ou sai junto se era o único.
    Sem isto a ficha ficava para trás e, com o Tecnobyte ligado, o excluído voltava na leitura seguinte."""
    papel = next((k for k, v in TABELA_DO_PAPEL.items() if v == tabela), None)
    if papel is None or not pessoa_id:
        return
    with con:
        if any(con.execute(f"SELECT 1 FROM {t} WHERE pessoa_id = ?", (pessoa_id,)).fetchone() for t in TABELA_DO_PAPEL.values()):
            con.execute(f"UPDATE pessoas SET {papel} = 0 WHERE id = ?", (pessoa_id,))
            return
        for _nome, (lista, _c) in LISTAS.items():
            con.execute(f"DELETE FROM {lista} WHERE pessoa_id = ?", (pessoa_id,))
        con.execute("DELETE FROM pessoas WHERE id = ?", (pessoa_id,))


def _limpar_orfas(con) -> None:
    """Ficha sem nenhum papel ligado (o cadastro foi excluído pela API antiga) sai da lista. Uma consulta só."""
    ligadas = " UNION ".join(f"SELECT pessoa_id FROM {t} WHERE pessoa_id IS NOT NULL" for t in TABELA_DO_PAPEL.values())
    orfas = f"FROM pessoas WHERE (cliente OR fornecedor OR vendedor OR transportador) AND id NOT IN ({ligadas})"
    if con.execute(f"SELECT 1 {orfas} LIMIT 1").fetchone():
        with con:
            con.execute(f"DELETE {orfas}")


def papeis_da_pessoa(con, pessoa_id: int) -> list[str]:
    p = con.execute("SELECT cliente, fornecedor, vendedor, transportador FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    return [papel for papel in PAPEIS if p and p[papel]]


def excluir(con, pessoa_id: int) -> None:
    """Exclui a pessoa e seus papéis, se nenhum tiver movimentação (senão: marcar como inativa)."""
    if con.execute("SELECT 1 FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone() is None:
        raise ErroNegocio(f"pessoa {pessoa_id} não existe")
    papeis = []
    for papel, tabela in TABELA_DO_PAPEL.items():
        r = con.execute(f"SELECT id FROM {tabela} WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
        if r is None:
            continue
        if tabela in cadastros.USOS:
            em_uso = cadastros.usos(con, tabela, r["id"])
            if em_uso:
                raise ErroNegocio(f"não dá para excluir: como {papel} tem " + ", ".join(em_uso)
                                  + ". Marque a pessoa como inativa (Ativo = Não).")
        papeis.append((tabela, r["id"]))
    with con:
        for tabela, rid in papeis:
            if tabela == "clientes":
                con.execute("DELETE FROM contatos_cliente WHERE cliente_id = ?", (rid,))
                con.execute("DELETE FROM referencias_cliente WHERE cliente_id = ?", (rid,))
            con.execute(f"DELETE FROM {tabela} WHERE id = ?", (rid,))
        for _nome, (tabela, _c) in LISTAS.items():
            con.execute(f"DELETE FROM {tabela} WHERE pessoa_id = ?", (pessoa_id,))
        con.execute("DELETE FROM pessoas WHERE id = ?", (pessoa_id,))


def vincular_vendedor(con, vendedor_id: int | None, clientes: list[int]) -> int:
    """Liga (ou, com None, desliga) vários clientes a um vendedor, como em Pessoas > Ferramentas do original."""
    if vendedor_id is not None and con.execute("SELECT 1 FROM vendedores WHERE id = ?", (vendedor_id,)).fetchone() is None:
        raise ErroNegocio(f"o vendedor {vendedor_id} não está cadastrado")
    _sincronizar(con)
    n = 0
    with con:
        for cid in clientes:
            n += con.execute("UPDATE clientes SET vendedor_vinculado = ? WHERE id = ?", (vendedor_id, int(cid))).rowcount
            con.execute("UPDATE pessoas SET vendedor_vinculado = ? WHERE id = (SELECT pessoa_id FROM clientes WHERE id = ?)",
                        (vendedor_id, int(cid)))
    return n


def _colunas_que_apontam(con, papel: str) -> list[tuple[str, str]]:
    """Todas as (tabela, coluna) do banco que guardam o número do cadastro deste papel."""
    nomes = {f"{papel}_id"} | ({"vendedor_vinculado"} if papel == "vendedor" else set())
    return [(t[0], c["name"]) for t in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            for c in con.execute(f"PRAGMA table_info({t[0]})").fetchall() if c["name"] in nomes]


def _igual(a, b) -> bool:
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


def _conferir_mesma_pessoa(con, fica: dict, sai: dict) -> None:
    """Como no original, só unifica com nome e endereço iguais. O nome usual também conta: é nele que a loja separa
    cadastros com o mesmo nome (nome usual vazio vale como o próprio nome)."""
    from opensac_core import configuracao
    if configuracao.obter(con, "pessoa_unificar_diferentes") == "1":
        return
    diferentes = [] if _igual(fica["nome"], sai["nome"]) else ["nome"]
    if not _igual(fica["nome_usual"] or fica["nome"], sai["nome_usual"] or sai["nome"]):
        diferentes.append("nome usual")
    if any(fica[c] and sai[c] and not _igual(fica[c], sai[c]) for c in ("logradouro", "numero", "bairro", "localidade", "uf")):
        diferentes.append("endereço")
    if diferentes:
        raise ErroNegocio(f"esses dois cadastros têm {', '.join(diferentes)} diferente(s): podem ser pessoas diferentes, e por isso "
                          "não são unificados. Se for mesmo a mesma pessoa, deixe os dados iguais nos dois cadastros antes")


def unificar(con, manter: int, excluir_id: int) -> dict:
    """Mesma pessoa cadastrada duas vezes: passa vendas, compras, contas, cheques e o resto da ficha `excluir_id` para a
    `manter` e apaga a repetida. A ficha mantida só ganha o que ela não tinha (telefones, e-mails, campos vazios)."""
    if int(manter) == int(excluir_id):
        raise ErroNegocio("escolha duas pessoas diferentes")
    fica, sai = obter(con, int(manter)), obter(con, int(excluir_id))
    if fica["documento"] and sai["documento"] and fica["documento"] != sai["documento"]:
        raise ErroNegocio("as duas pessoas têm CPF/CNPJ diferentes: não parecem ser a mesma")
    _conferir_mesma_pessoa(con, fica, sai)
    movidos = 0
    with con:
        for papel, tabela in TABELA_DO_PAPEL.items():
            velho, novo = sai[f"{papel}_id"], fica[f"{papel}_id"]
            if velho is None:
                continue
            if novo is None:  # a pessoa mantida ainda não tinha este papel: herda o cadastro inteiro
                con.execute(f"UPDATE {tabela} SET pessoa_id = ? WHERE id = ?", (fica["id"], velho))
                con.execute(f"UPDATE pessoas SET {papel} = MAX({papel}, ?) WHERE id = ?", (sai[papel] or 0, fica["id"]))
                continue
            for t, coluna in _colunas_que_apontam(con, papel):
                if t in ("contatos_cliente", "referencias_cliente"):
                    con.execute(f"DELETE FROM {t} WHERE {coluna} = ?", (velho,))
                elif t in ("vinculos_fornecedor", "produto_vendedores", "valores_extras"):  # vínculo (ou campo do ramo) que a ficha mantida já tem não se repete
                    con.execute(f"UPDATE OR IGNORE {t} SET {coluna} = ? WHERE {coluna} = ?", (novo, velho))
                    con.execute(f"DELETE FROM {t} WHERE {coluna} = ?", (velho,))
                else:
                    movidos += con.execute(f"UPDATE {t} SET {coluna} = ? WHERE {coluna} = ?", (novo, velho)).rowcount
            tipo = {"cliente": "receber", "fornecedor": "pagar"}.get(papel)
            if tipo:
                movidos += con.execute("UPDATE titulos SET parte = ? WHERE tipo = ? AND parte = ?", (str(novo), tipo, str(velho))).rowcount
            con.execute(f"UPDATE pessoas SET {papel} = MAX({papel}, ?) WHERE id = ?", (sai[papel] or 0, fica["id"]))
            con.execute(f"DELETE FROM {tabela} WHERE id = ?", (velho,))
        con.execute("UPDATE pessoas SET documento = NULL WHERE id = ?", (sai["id"],))
        vazios = {c: sai[c] for c in ("documento", *TEXTOS, *DATAS, *CLIENTE_NUMEROS, CLIENTE_VENDEDOR) if not fica.get(c) and sai.get(c)}
        if vazios:
            con.execute(f"UPDATE pessoas SET {', '.join(f'{c} = ?' for c in vazios)} WHERE id = ?", (*vazios.values(), fica["id"]))
        for nome, (tabela, _colunas) in LISTAS.items():
            campo = {"telefones": "numero", "internet": "endereco"}.get(nome, "nome")
            tem = {i[campo] for i in fica[nome]}
            for item in con.execute(f"SELECT id, {campo} valor FROM {tabela} WHERE pessoa_id = ?", (sai["id"],)).fetchall():
                if item["valor"] in tem:
                    con.execute(f"DELETE FROM {tabela} WHERE id = ?", (item["id"],))
                else:
                    con.execute(f"UPDATE {tabela} SET pessoa_id = ? WHERE id = ?", (fica["id"], item["id"]))
        con.execute("DELETE FROM pessoas WHERE id = ?", (sai["id"],))
        _sincronizar_papeis(con, fica["id"])
    return {"id": fica["id"], "nome": fica["nome"], "excluida": sai["nome"], "movidos": movidos}
