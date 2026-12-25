"""Exportação para o SAC, parte 1: pessoas, produtos, tabelas de preço, promoções e configurações.

Para saber o que MUDOU, o modelo é importado de novo num banco temporário (`base`) com as mesmas regras da importação:
só volta o campo que está diferente. Assim nada do original é regravado à toa e o que o OpenSAC não guarda fica intacto."""
from __future__ import annotations

import sqlite3
from datetime import date

from opensac_core import configuracao, pessoas, promocoes
from opensac_vault import sac_comum as sc
from opensac_vault.sac_comum import (
    GRUPO_SERVICO,
    MARCA_SERVICO,
    NAO,
    SEM_DATA_INICIAL,
    SIM,
    TIPO_COMUM,
    TIPO_SERVICO,
    TIPOS_PRODUTO,
    Cursor,
)

TIPOS_PESSOA = {1: "Física", 2: "Jurídica", 3: "Estrangeira"}
_PESSOA_DIRETO = {"nome": "NOME", "nome_usual": "NOMEUSUAL", "documento": "CPF_CNPJ", "id_estrangeiro": "IDESTRANGEIRO", "im": "IM",
                  "suframa": "SUFRAMA", "logradouro": "LOGRADOURO", "numero": "NUMIMOVEL", "complemento": "COMPENDERECO",
                  "bairro": "BAIRRO", "cep": "CEP", "aviso": "AVISO", "observacoes": "OBS"}
_PAPEIS = {"cliente": "CLIENTE", "fornecedor": "FORNECEDOR", "vendedor": "VENDEDOR", "transportador": "TRANSPORTADOR"}
_FISICA = {"nome_pai": "PAI", "nome_mae": "MAE", "nome_conjuge": "CONJUGE", "local_trabalho": "TRABALHO"}
_LISTAS = {"telefones": ("PESSOATELEFONE", ("ordem", "numero", "observacao")), "internet": ("PESSOAINTERNET", ("ordem", "tipo", "endereco", "observacao")),
           "contatos": ("PESSOACONTATO", ("ordem", "nome", "observacao")), "referencias": ("PESSOAREF", ("nome", "telefone", "observacao"))}
_PRODUTO_DIRETO = {"codigo": "CODIGO", "codigo_barras": "CODIGOBARRAS", "descricao": "DESCRICAO", "unidade": "UNIDADE", "referencia": "REFERENCIA",
                   "localizacao": "LOCALIZACAO", "complemento": "COMPLEMENTO", "situacao_tributaria": "ST", "aviso": "AVISO",
                   "un_tributavel": "UNTRIB", "gtin_tributavel": "GTINTRIB"}
_PRODUTO_NUMERO = {"preco": "PRECOVENDA", "custo": "PRECOCUSTO", "estoque_minimo": "ESTOQUEMIN", "comissao": "PERCCOMISSAO",
                   "icms": "ALIQUOTAICMS", "peso_liquido": "PESOLIQUIDO", "peso_bruto": "PESOBRUTO", "qtd_tributavel": "QTDTRIB",
                   "valor_pauta": "VALORPAUTA"}


def _igual(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return abs(float(a or 0) - float(b or 0)) < 0.00005
    return (a or None) == (b or None)


def _na_lista(cur: Cursor, tabela: str, nome, padrao: str | None = None) -> int | None:
    """Número do item numa lista do original (fabricante, grupo, profissão...), criando se ainda não existir lá."""
    nome = (str(nome or "").strip() or padrao or "")[:cur.tamanhos(tabela)["NOME"]].strip()
    if not nome:
        return None
    achado = cur.um(f"SELECT FIRST 1 ID FROM {tabela} WHERE UPPER(NOME) = UPPER(CAST(? AS VARCHAR(60)))", (nome,))
    if achado:
        return achado
    codigo = cur.um(f"SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM {tabela}")
    if codigo > 32767:  # SMALLINT no original: procura um número livre
        usados = {r[0] for r in cur.linhas(f"SELECT CODIGO FROM {tabela}")}
        codigo = next(n for n in range(1, 32768) if n not in usados)
    return cur.inserir(tabela, codigo=codigo, nome=nome, uuid=sc.uuid_longo())


LISTAS = {"fabricante": "FABRICANTE", "grupo": "GRUPOPRODUTO", "grupo_pessoa": "GRUPOPESSOA", "profissao": "PROFISSAO", "localidade": "LOCALIDADE"}


def exportar_listas(cur: Cursor, con, base) -> list[tuple[str, str]]:
    """Mão dupla: fabricante, grupo, profissão... criado ou renomeado aqui. Devolve os excluídos, para sair depois que ninguém usar."""
    antes, agora = ({r[0]: tuple(r) for r in c.execute("SELECT id, tipo, nome, uf FROM classificacoes")} for c in (base, con))
    nomes = {x[1:3] for x in agora.values()}
    sairam = [x[1:3] for i, x in antes.items() if x[1:3] not in nomes and x[1] in LISTAS]
    for i, tipo, nome, uf in agora.values():
        velho = antes.get(i)
        if tipo not in LISTAS or (velho and velho[1:] == (tipo, nome, uf)):
            continue
        tabela = LISTAS[tipo]
        if velho and velho[2] != nome and not cur.um(f"SELECT FIRST 1 ID FROM {tabela} WHERE UPPER(NOME) = UPPER(CAST(? AS VARCHAR(60)))", (nome,)):
            cur.execute(f"UPDATE {tabela} SET NOME = ? WHERE NOME = ?", (nome[:cur.tamanhos(tabela)["NOME"]], velho[2]))
        elif tipo == "localidade":
            _localidade(cur, nome, uf)
        else:
            _na_lista(cur, tabela, nome)
    return sairam


def excluir_das_listas(fb, cur: Cursor, sairam: list[tuple[str, str]]) -> None:
    for tipo, nome in sairam:  # se algo de lá ainda usa, o Tecnobyte não deixa e o nome volta na próxima leitura
        sc.tentar(fb, cur, f"DELETE FROM {LISTAS[tipo]} WHERE NOME = ?", (nome,))


def _localidade(cur: Cursor, nome, uf) -> int | None:
    if not nome:
        return None
    nome = nome[:cur.tamanhos("LOCALIDADE")["NOME"]]
    achadas = cur.linhas("SELECT L.ID, U.SIGLA FROM LOCALIDADE L JOIN UF U ON U.ID = L.UF_ID WHERE UPPER(L.NOME) = UPPER(CAST(? AS VARCHAR(60)))", (nome,))
    certa = [i for i, sigla in achadas if not uf or sigla == uf]
    if certa:
        return certa[0]
    uf_id = cur.um("SELECT ID FROM UF WHERE SIGLA = ?", (uf,)) if uf else None
    if uf_id is None:
        return None  # sem o estado o original não aceita a localidade
    return cur.inserir("LOCALIDADE", uf_id=uf_id, nome=nome, uuid=sc.uuid_longo(), codigo=cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM LOCALIDADE"))


def _campos_pessoa(cur: Cursor, p: dict, antes: dict | None, sac_id: int | None, log: list[str]) -> dict:
    """Colunas de PESSOA que mudaram (ou todas, quando `antes` é None: cadastro novo)."""
    def mudou(*campos) -> bool:
        return antes is None or any(not _igual(p.get(c), antes.get(c)) for c in campos)
    saida = {col: p[c] or None for c, col in _PESSOA_DIRETO.items() if mudou(c)}
    if mudou("tipo_pessoa"):
        saida["TIPOPESSOA"] = sc.codigo(TIPOS_PESSOA, p["tipo_pessoa"]) or 1
    if mudou("indicador_ie"):
        saida["INDICADORIE"] = sc.codigo(sc.INDICADORES_IE, p["indicador_ie"]) or 3
    if mudou("data_nascimento"):
        saida["DATAINICIO"] = sc.dia(p["data_nascimento"])
    if mudou("data_cadastro") and (p["data_cadastro"] or antes is None):
        saida["DATACAD"] = sc.dia(p["data_cadastro"]) or date.today()
    if mudou("grupo"):
        saida["GRUPOPESSOA_ID"] = _na_lista(cur, "GRUPOPESSOA", p["grupo"])
    if mudou("localidade", "uf"):
        saida["LOCALIDADE_ID"] = _localidade(cur, p["localidade"], p["uf"])
        if p["localidade"] and saida["LOCALIDADE_ID"] is None:
            log.append(f"pessoa {p['nome']}: a localidade {p['localidade']} não existe no original e está sem UF; foi sem ela")
    for papel, col in _PAPEIS.items():
        if mudou(papel):
            saida[col] = SIM if p[papel] else NAO
    # o OpenSAC tem um campo só para IE e RG: no original o RG da pessoa física fica em outra tabela
    if mudou("ie") and p["tipo_pessoa"] != "Física":
        saida["IE"] = p["ie"] or None
    elif mudou("ie") and sac_id and cur.um("SELECT IE FROM PESSOA WHERE ID = ?", (sac_id,)):
        saida["IE"] = p["ie"] or None
    if "NOME" in saida:
        saida["NOME"] = saida["NOME"] or "SEM NOME"
    return saida


def _filha_unica(cur: Cursor, tabela: str, pid: int, dados: dict) -> None:
    if not dados:
        return
    if cur.um(f"SELECT ID FROM {tabela} WHERE PESSOA_ID = ?", (pid,)):
        cur.atualizar(tabela, pid, "PESSOA_ID", **dados)
    elif any(v not in (None, "", 0, 0.0) for v in dados.values()):
        cur.inserir(tabela, pessoa_id=pid, **dados)


def _detalhes_pessoa(cur: Cursor, pid: int, p: dict, antes: dict | None, vendedor_la: int | None, vendedor_antes: int | None,
                     ie_na_pessoa: bool) -> bool:
    """Tabelas filhas da pessoa. Devolve se mexeu em alguma."""
    def mudou(c) -> bool:
        return antes is None or not _igual(p.get(c), antes.get(c))
    fisica = {col: p[c] or None for c, col in _FISICA.items() if mudou(c)}
    if mudou("sexo"):
        fisica["SEXO"] = sc.codigo(sc.SEXOS, p["sexo"])
    if mudou("estado_civil"):
        fisica["ESTCIVIL"] = sc.codigo(sc.ESTADOS_CIVIS, p["estado_civil"])
    if mudou("profissao"):
        fisica["PROFISSAO_ID"] = _na_lista(cur, "PROFISSAO", p["profissao"])
    if mudou("ie") and p["tipo_pessoa"] == "Física" and not ie_na_pessoa:
        fisica["RG"] = p["ie"] or None
    cliente = {}
    if mudou("renda_mensal"):
        cliente["VALORRENDA"] = float(p["renda_mensal"] or 0)
    if mudou("limite_credito"):
        cliente["VALORLIMITE"] = float(p["limite_credito"] or 0)
    if mudou("residencia"):
        cliente["TIPOIMOVEL"] = sc.codigo(sc.RESIDENCIAS, p["residencia"])
    if antes is None or vendedor_la != vendedor_antes:
        cliente["VENDEDOR_ID"] = vendedor_la
    _filha_unica(cur, "PESSOAFISICA", pid, fisica)
    _filha_unica(cur, "PESSOACLIENTE", pid, cliente)
    listas = 0
    for campo, (tabela, colunas) in _LISTAS.items():
        def chave(lista, colunas=colunas):
            return [tuple(str(x.get(c) or "") for c in colunas) for x in lista or []]
        if antes is not None and chave(p[campo]) == chave(antes[campo]):
            continue
        cur.execute(f"DELETE FROM {tabela} WHERE PESSOA_ID = ?", (pid,))
        vistos, ordem = set(), 0
        for x in p[campo]:
            principal = x.get("numero") or x.get("endereco") or x.get("nome")
            if not principal or principal in vistos:  # o original não aceita o mesmo número duas vezes na pessoa
                continue
            vistos.add(principal)
            ordem += 1
            linha = {"PESSOA_ID": pid, "OBS": x.get("observacao") or None}
            if campo != "referencias":
                linha["ORDEM"] = ordem
            if campo == "telefones":
                linha["NUMERO"] = principal
            elif campo == "internet":
                linha |= {"ENDERECO": principal, "TIPO": 1 if "@" in principal else 2}
            else:
                linha["NOME"] = principal
            if campo == "referencias":
                linha["TELEFONE"] = x.get("telefone") or None
            cur.inserir(tabela, **linha)
        listas += 1
    return bool(fisica or cliente or listas)


def _vendedor_da_pessoa(con) -> dict[int, int]:
    """id do vendedor -> sac_id da pessoa dele."""
    return dict(con.execute("SELECT v.id, p.sac_id FROM vendedores v JOIN pessoas p ON p.id = v.pessoa_id WHERE p.sac_id IS NOT NULL").fetchall())


def exportar_pessoas(cur: Cursor, con: sqlite3.Connection, base: sqlite3.Connection, log: list[str]) -> tuple[dict[int, int], dict]:
    """id da pessoa no OpenSAC -> id no original; cria as novas e atualiza só o que mudou."""
    antigas = {r[0]: r[1] for r in base.execute("SELECT sac_id, id FROM pessoas")}
    por_documento = dict(cur.linhas("SELECT CPF_CNPJ, ID FROM PESSOA WHERE CPF_CNPJ IS NOT NULL"))
    codigos = {r[0] for r in cur.linhas("SELECT CODIGO FROM PESSOA")}
    mapa: dict[int, int] = {}
    novas, ligadas, alteradas, pendentes, inativas = 0, 0, 0, [], 0
    # quem ficou sem o documento primeiro: o CPF pode ter passado de uma ficha para outra
    for (pid, sac) in con.execute("SELECT id, sac_id FROM pessoas ORDER BY documento IS NOT NULL, id").fetchall():
        p = pessoas.obter(con, pid)
        inativas += not p["ativo"]
        antes = pessoas.obter(base, antigas[sac]) if sac in antigas else None
        inativas -= bool(antes and not antes["ativo"])
        if sac is None and p["documento"] and p["documento"] in por_documento:
            sac = por_documento[p["documento"]]  # já cadastrada no original (mesmo CPF/CNPJ): reaproveita em vez de duplicar
            antes = pessoas.obter(base, antigas[sac]) if sac in antigas else None
            ligadas += 1
        elif sac is not None and antes is None:
            mapa[pid] = sac
            continue
        dados = _campos_pessoa(cur, p, antes, sac, log)
        if sac is None:
            numero = pid if pid not in codigos else max(codigos) + 1
            codigos.add(numero)
            sac = cur.inserir("PESSOA", codigo=numero, uuid=sc.uuid_longo(), **dados)
            novas += 1
        elif dados:
            cur.atualizar("PESSOA", sac, **dados)
        mapa[pid] = sac
        pendentes.append((pid, sac, p, antes, bool(dados) and antes is not None, "IE" in dados))
    con.executemany("UPDATE pessoas SET sac_id = ? WHERE id = ?", [(s, p) for p, s in mapa.items()])
    vend, vend_base = _vendedor_da_pessoa(con), _vendedor_da_pessoa(base)
    for _pid, sac, p, antes, mexeu, ie_na_pessoa in pendentes:  # depois de todas criadas: o vendedor do cliente pode ser novo
        v = vend.get(p["vendedor_vinculado"])
        va = vend_base.get(antes["vendedor_vinculado"]) if antes else None
        mexeu |= _detalhes_pessoa(cur, sac, p, antes, v, va, ie_na_pessoa) and antes is not None
        alteradas += mexeu
    if ligadas:
        log.append(f"{ligadas} pessoa(s) ligada(s) ao cadastro que já existia no original (mesmo CPF/CNPJ)")
    if inativas > 0:
        log.append(f"{inativas} pessoa(s) desativada(s) aqui continuam ativas lá: o original não tem essa opção para pessoa")
    return mapa, {"pessoas_novas": novas, "pessoas_alteradas": alteradas}


def excluir_pessoas_removidas(fb, cur: Cursor, con, base, log: list[str]) -> int:
    """Ficha apagada (ou unificada em outra) aqui: apaga lá também, se nada mais apontar para ela."""
    ficam = {r[0] for r in con.execute("SELECT sac_id FROM pessoas WHERE sac_id IS NOT NULL")}
    sumiram = [r[0] for r in base.execute("SELECT sac_id FROM pessoas") if r[0] not in ficam]
    apagadas = sum(sc.tentar(fb, cur, "DELETE FROM PESSOA WHERE ID = ?", (s,)) for s in sumiram)
    if len(sumiram) > apagadas:
        log.append(f"{len(sumiram) - apagadas} pessoa(s) apagada(s) aqui ficaram no original, porque ele ainda usa a ficha")
    return apagadas


def _tipo_produto(p: dict) -> int:
    """O tipo que o original conhece; os nossos a mais (matéria-prima, embalagem...) são produto comum lá."""
    return TIPO_SERVICO if p["servico"] else next((n for n, nome in TIPOS_PRODUTO.items() if nome == (p.get("tipo") or "").upper()), TIPO_COMUM)


def _campos_produto(cur: Cursor, p: dict, antes: dict | None) -> dict:
    def mudou(c) -> bool:
        return antes is None or not _igual(p.get(c), antes.get(c))
    saida = {col: p[c] or None for c, col in _PRODUTO_DIRETO.items() if mudou(c)}
    saida |= {col: float(p[c] or 0) for c, col in _PRODUTO_NUMERO.items() if mudou(c)}
    if antes is None:  # campo de nota fiscal zerado no cadastro novo fica vazio, como no original
        saida = {c: v for c, v in saida.items() if v or c not in ("ALIQUOTAICMS", "QTDTRIB", "VALORPAUTA")}
    tipo = _tipo_produto(p)
    if antes is None or tipo != _tipo_produto(antes):
        saida["TIPO"] = tipo
    if mudou("servico") or mudou("localizacao"):
        saida["LOCALIZACAO"] = p["localizacao"] or (MARCA_SERVICO if p["servico"] else None)
    if mudou("ativo"):
        saida["ATIVO"] = SIM if p["ativo"] else NAO
    if mudou("fabricante"):
        saida["FABRICANTE_ID"] = _na_lista(cur, "FABRICANTE", p["fabricante"], "DIVERSOS")
    if mudou("grupo") or mudou("servico"):
        sem_grupo = (p["grupo"] or "GERAL").upper() == "GERAL"
        saida["GRUPOPRODUTO_ID"] = _na_lista(cur, "GRUPOPRODUTO", GRUPO_SERVICO if p["servico"] and sem_grupo else p["grupo"], "GERAL")
    if mudou("ncm"):
        saida["NCM_ID"] = cur.um("SELECT FIRST 1 ID FROM NCM WHERE CODIGO = ?", (p["ncm"],)) if p["ncm"] else None
    if mudou("cest"):
        saida["CEST_ID"] = cur.um("SELECT FIRST 1 ID FROM CEST WHERE CODIGO = ?", (p["cest"],)) if p["cest"] else None
    if mudou("origem"):
        origem = str(p["origem"] or "").strip()[:1]
        saida["ORIGEMPRODUTO_ID"] = cur.um("SELECT ID FROM ORIGEMPRODUTO WHERE CODIGO = ?", (int(origem),)) if origem.isdigit() else None
    if mudou("ex_tipi"):
        saida["EXTIPI"] = int(p["ex_tipi"]) if str(p["ex_tipi"] or "").isdigit() else None
    if "UNIDADE" in saida:
        saida["UNIDADE"] = saida["UNIDADE"] or "UN"
    return saida


def exportar_produtos(fb, cur: Cursor, con, base, log: list[str]) -> tuple[dict[int, int], dict]:
    """O estoque vai por último (gravar_estoque): os ajustes mexem nele sozinhos por um gatilho do original."""
    antigos = {r["sac_id"]: dict(r) for r in base.execute("SELECT * FROM produtos")}
    mapa: dict[int, int] = {}
    novos = alterados = 0
    codigos = {str(r[0]).strip(): r[1] for r in cur.linhas("SELECT CODIGO, ID FROM PRODUTO")}
    troca_codigo = []
    for r in con.execute("SELECT * FROM produtos ORDER BY id").fetchall():
        p = dict(r)
        antes = antigos.get(p["sac_id"])
        if p["sac_id"] and antes is None:
            mapa[p["id"]] = p["sac_id"]
            continue
        dados = _campos_produto(cur, p, antes)
        if antes is None:
            if dados["CODIGO"][:10] in codigos:
                livre = max((int(c) for c in codigos if c.isdigit() and len(c) < 10), default=0) + 1
                log.append(f"produto {p['descricao']}: o código {dados['CODIGO']} já existe no original; foi com o código {livre}")
                dados["CODIGO"] = str(livre)
            novo = cur.inserir("PRODUTO", uuid=sc.uuid_longo(), estoque=0.0, **{"PESOLIQUIDO": 0.0, "PESOBRUTO": 0.0, **dados})
            codigos[dados["CODIGO"][:10]] = novo
            mapa[p["id"]] = novo
            novos += 1
            continue
        mapa[p["id"]] = p["sac_id"]
        if "CODIGO" in dados:  # dois produtos podem ter trocado de código entre si: passa por um código provisório
            troca_codigo.append((p["sac_id"], dados.pop("CODIGO")))
            cur.atualizar("PRODUTO", p["sac_id"], codigo=f"#{p['sac_id']}")
            alterados += not dados
        if dados:
            cur.atualizar("PRODUTO", p["sac_id"], **dados)
            alterados += 1
    for sac, codigo in troca_codigo:
        cur.atualizar("PRODUTO", sac, codigo=codigo)
    con.executemany("UPDATE produtos SET sac_id = ? WHERE id = ?", [(s, p) for p, s in mapa.items()])
    ficam = set(mapa.values())
    presos = [s for s in antigos if s not in ficam and not sc.tentar(fb, cur, "DELETE FROM PRODUTO WHERE ID = ?", (s,))]
    for s in presos:
        cur.atualizar("PRODUTO", s, ativo=NAO)
    if presos:
        log.append(f"{len(presos)} produto(s) apagado(s) aqui foram desativados no original, porque ele ainda usa o cadastro")
    return mapa, {"produtos_novos": novos, "produtos_alterados": alterados}


def exportar_tabelas(cur: Cursor, con, base, produtos: dict[int, int]) -> dict[int, int]:
    """Tabelas de preço e preços por produto (lá é um coeficiente sobre o preço). Devolve id daqui -> id de lá."""
    antigas = {r["id"]: dict(r) for r in base.execute("SELECT * FROM tabelas_preco")}
    mapa = {}
    for t in con.execute("SELECT * FROM tabelas_preco ORDER BY id").fetchall():
        coef, ativa = round(1 + (t["ajuste_pct"] or 0) / 100, 8), SIM if t["ativo"] else NAO
        antes = antigas.get(t["id"])
        if antes is None:
            nome = t["nome"][:10].strip()
            if cur.um("SELECT ID FROM TABELAPRECO WHERE NOME = ?", (nome,)):
                nome = f"{nome[:7]}{t['id']}"[:10]
            mapa[t["id"]] = cur.inserir("TABELAPRECO", cur.mesmo(t["id"]), nome=nome, coeficiente=coef, ativa=ativa, uuid=sc.uuid_longo(),
                                        codigo=cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM TABELAPRECO"))
            continue
        mapa[t["id"]] = t["id"]
        if any(not _igual(t[c], antes[c]) for c in ("nome", "ajuste_pct", "ativo")):
            cur.atualizar("TABELAPRECO", t["id"], nome=t["nome"], coeficiente=coef, ativa=ativa)
    for tid in antigas.keys() - mapa.keys():  # excluída aqui
        cur.execute("DELETE FROM TABELAPRECOPROD WHERE TABELAPRECO_ID = ?", (tid,))
        cur.execute("DELETE FROM TABELAPRECO WHERE ID = ?", (tid,))
    consulta = "SELECT x.tabela_id, p.sac_id, x.preco, p.preco, x.produto_id FROM precos_tabela x JOIN produtos p ON p.id = x.produto_id"
    antes = {(t, s): (preco, normal) for t, s, preco, normal, _ in base.execute(consulta)}
    agora = {}
    for t, s, preco, normal, pid in con.execute(consulta).fetchall():
        agora[(t, s or produtos[pid])] = (preco, normal)
    for (t, s), par in agora.items():
        if antes.get((t, s)) == par or not par[1]:
            continue
        cur.execute("DELETE FROM TABELAPRECOPROD WHERE TABELAPRECO_ID = ? AND PRODUTO_ID = ?", (mapa.get(t, t), s))
        cur.inserir("TABELAPRECOPROD", tabelapreco_id=mapa.get(t, t), produto_id=s, coeficiente=round(par[0] / par[1], 8))
    for (t, s) in antes.keys() - agora.keys():
        cur.execute("DELETE FROM TABELAPRECOPROD WHERE TABELAPRECO_ID = ? AND PRODUTO_ID = ?", (t, s))
    return mapa


def exportar_cartoes(fb, cur: Cursor, con, base, log: list[str]) -> None:
    """Bandeiras (com a taxa e o prazo, que lá ficam no plano de cartão) e operadoras criadas ou mudadas aqui."""
    from opensac_vault.importar_sac import tabela_operadora
    op = tabela_operadora(cur._cur)
    antes, agora = ({r["id"]: dict(r) for r in c.execute("SELECT * FROM administradoras_cartao")} for c in (base, con))
    for i, a in agora.items():
        velho = antes.get(i)
        if velho and velho["nome"] == a["nome"]:
            continue
        if velho:
            nome = a["nome"][:cur.tamanhos(op)["NOMEUSUAL"]]
            cur.execute(f"UPDATE {op} SET NOMEUSUAL = ? WHERE UPPER(COALESCE(NULLIF(TRIM(NOMEUSUAL), ''), NOME)) = UPPER(CAST(? AS VARCHAR(60)))", (nome, velho["nome"]))
        else:
            _operadora(cur, op, a["nome"])
    for velho in (antes[i] for i in antes.keys() - agora.keys()):  # a de fábrica ou em uso fica lá; aqui ela só não aparece
        sc.tentar(fb, cur, f"DELETE FROM {op} WHERE NOMEUSUAL = ? AND CNPJ LIKE 'SEM CNPJ%' AND ID NOT IN (SELECT {op}_ID FROM PLANOCARTAO)", (velho["nome"],))
    antes, agora = ({r["id"]: dict(r) for r in c.execute("SELECT * FROM bandeiras_cartao")} for c in (base, con))
    for velho in (antes[i] for i in antes.keys() - agora.keys()):
        bid = cur.um("SELECT ID FROM BANDCARTAO WHERE NOME = ?", (velho["nome"],))
        if bid and not sc.tentar(fb, cur, "DELETE FROM PLANOCARTAO WHERE BANDCARTAO_ID = ?", (bid,)):
            continue
        if bid:
            sc.tentar(fb, cur, "DELETE FROM BANDCARTAO WHERE ID = ?", (bid,))
    for i, b in agora.items():
        velho = antes.get(i) or {"nome": b["nome"], "taxa_debito": 0, "taxa_credito": 0, "dias_debito": 0, "dias_credito": 0}
        if i in antes and all(b[c] == velho[c] for c in velho if c in ("nome", "taxa_debito", "taxa_credito", "dias_debito", "dias_credito")):
            continue
        bid = cur.um("SELECT FIRST 1 ID FROM BANDCARTAO WHERE UPPER(NOME) = UPPER(CAST(? AS VARCHAR(60)))", (velho["nome"],))
        if bid is None:
            bid = cur.inserir("BANDCARTAO", codigo=cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM BANDCARTAO"), nome=b["nome"])
        elif b["nome"] != velho["nome"]:
            cur.atualizar("BANDCARTAO", bid, nome=b["nome"])
        for qual, tipo, condicao in (("debito", 1, "= 1"), ("credito", 2, "<> 1")):
            taxa, dias = round(float(b[f"taxa_{qual}"] or 0), 2), int(b[f"dias_{qual}"] or 0)
            if (b[f"taxa_{qual}"], b[f"dias_{qual}"]) == (velho[f"taxa_{qual}"], velho[f"dias_{qual}"]):
                continue
            plano = cur.um(f"SELECT FIRST 1 ID FROM PLANOCARTAO WHERE ATIVO = 1 AND BANDCARTAO_ID = ? AND TIPOPAGTO {condicao} ORDER BY TIPOPAGTO, ID", (bid,))
            if plano:
                cur.atualizar("PLANOCARTAO", plano, perctaxa=taxa, prazoinicial=dias)
            elif taxa or dias:
                quem = con.execute("SELECT nome FROM administradoras_cartao WHERE ativo = 1 ORDER BY id LIMIT 1").fetchone()
                if quem is None:
                    log.append(f"bandeira {b['nome']}: sem administradora cadastrada, a taxa fica só no OpenSAC (lá ela pertence a uma administradora)")
                    break
                cur.inserir("PLANOCARTAO", bandcartao_id=bid, tipopagto=tipo, qtdparcelas=1, prazoinicial=dias, intervalo=0, perctaxa=taxa, ativo=1,
                            **{f"{op}_id": _operadora(cur, op, quem[0])})


def _operadora(cur: Cursor, op: str, nome: str) -> int:
    achada = cur.um(f"SELECT FIRST 1 ID FROM {op} WHERE UPPER(NOMEUSUAL) = UPPER(CAST(? AS VARCHAR(60))) OR UPPER(NOME) = UPPER(CAST(? AS VARCHAR(60)))", (nome, nome))
    if achada:
        return achada
    codigo = cur.um(f"SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM {op}")
    return cur.inserir(op, codigo=codigo, nome=nome, nomeusual=nome, cnpj=f"SEM CNPJ {codigo}")


def exportar_promocoes(cur: Cursor, con, produtos: dict[int, int], tabelas: dict[int, int]) -> int:
    """Deixa lá as mesmas promoções daqui (produto, tabela de preço, desconto e período). Devolve quantas mudaram."""
    promocoes.espelhar(con)
    padrao = tabelas.get(promocoes.principal(con)) or cur.um("SELECT MIN(ID) FROM TABELAPRECO WHERE ATIVA = 1") or 1
    aqui = {(produtos[p], tabelas.get(t, t) if t else padrao, round(c, 6), sc.dia(i) or SEM_DATA_INICIAL, sc.dia(f) or sc.SEM_DATA_FINAL): c
            for p, t, c, i, f in con.execute("SELECT produto_id, tabela_id, coeficiente, inicio, fim FROM promocoes").fetchall() if p in produtos}
    conhecidos, la = set(produtos.values()), {}
    for i, p, t, c, ini, fim in cur.linhas("SELECT ID, PRODUTO_ID, TABELAPRECO_ID, COEFICIENTE, DATAINICIAL, DATAFINAL FROM PROMOCAO"):
        if p in conhecidos:
            la.setdefault((p, t, round(float(c), 6), ini, fim), i)
    saem, novas = la.keys() - aqui.keys(), aqui.keys() - la.keys()
    for chave in saem:
        cur.execute("DELETE FROM PROMOCAO WHERE ID = ?", (la[chave],))
    for chave in sorted(novas):
        produto, tabela, _c, inicio, fim = chave
        cur.inserir("PROMOCAO", tabelapreco_id=tabela, produto_id=produto, coeficiente=round(aqui[chave], 8), datainicial=inicio, datafinal=fim)
    return max(len(saem), len(novas))


def exportar_vinculos(cur: Cursor, con, pessoas: dict[int, int], produtos: dict[int, int], log: list[str]) -> int:
    """Produtos vinculados ao vendedor: deixa lá os mesmos vínculos daqui (de produtos e vendedores que existem aqui)."""
    vendedores = {v: pessoas.get(p) for v, p in con.execute("SELECT id, pessoa_id FROM vendedores")}
    aqui = {(produtos.get(p), vendedores.get(v)) for p, v in con.execute("SELECT produto_id, vendedor_id FROM produto_vendedores")}
    aqui = {par for par in aqui if None not in par}
    if not sc.tem(cur._cur, "PRODUTOVENDEDOR"):
        if aqui:
            log.append("este banco do original é de uma versão sem produtos vinculados ao vendedor: esses vínculos não foram")
        return 0
    la = {(p, v): i for i, p, v in cur.linhas("SELECT ID, PRODUTO_ID, VENDEDOR_ID FROM PRODUTOVENDEDOR")}
    conhecidos, donos = set(produtos.values()), set(vendedores.values())
    novos, saem = sorted(aqui - la.keys()), [i for (p, v), i in la.items() if (p, v) not in aqui and p in conhecidos and v in donos]
    for produto, vendedor in novos:
        cur.inserir("PRODUTOVENDEDOR", produto_id=produto, vendedor_id=vendedor)
    for i in saem:
        cur.execute("DELETE FROM PRODUTOVENDEDOR WHERE ID = ?", (i,))
    return len(novos) + len(saem)


def gravar_estoque(cur: Cursor, con, produtos: dict[int, int]) -> int:
    """Por último de tudo: o estoque lá fica exatamente o daqui."""
    la = {r[0]: float(r[1]) for r in cur.linhas("SELECT ID, ESTOQUE FROM PRODUTO")}
    n = 0
    for pid, estoque in con.execute("SELECT id, estoque FROM produtos"):
        sac = produtos[pid]
        if abs(la[sac] - round(estoque, 3)) > 0.0005:
            cur.execute("UPDATE PRODUTO SET ESTOQUE = ? WHERE ID = ?", (round(float(estoque), 3), sac))
            n += 1
    return n


def exportar_configuracoes(cur: Cursor, con, base) -> int:
    from opensac_vault.importar_sac import (
        _CONFIGS_ESCOLHA,
        _CONFIGS_MARCA,
        _CONFIGS_NUMERO,
        _CONFIGS_TEXTO,
    )
    aqui, antes = configuracao.todas(con), configuracao.todas(base)
    n = 0
    for nome, chave in {**_CONFIGS_MARCA, **_CONFIGS_NUMERO, **_CONFIGS_TEXTO}.items():
        if aqui[chave] == antes[chave]:
            continue
        valor = ("-1" if aqui[chave] == "1" else "0") if nome in _CONFIGS_MARCA else aqui[chave].replace(".", ",") if nome in _CONFIGS_NUMERO else aqui[chave]
        cur.execute("UPDATE OR INSERT INTO CONFIG (NOME, VALOR) VALUES (?, ?) MATCHING (NOME)", (nome, valor[:250]))
        n += 1
    for nome, (chave, valores) in _CONFIGS_ESCOLHA.items():
        if aqui[chave] != antes[chave]:
            valor = next(k for k, v in valores.items() if v == aqui[chave])
            cur.execute("UPDATE OR INSERT INTO CONFIG (NOME, VALOR) VALUES (?, ?) MATCHING (NOME)", (nome, valor))
            n += 1
    return n
