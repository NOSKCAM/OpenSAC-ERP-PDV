"""Importa um backup do Tecnobyte SAC (.bkp, .fbk ou .fdb) para um banco OpenSAC.

Só LÊ o backup; nada é gravado no original. Traz pessoas (clientes, fornecedores, vendedores, transportadores),
produtos, tabelas de preço, vendas com itens e forma de pagamento, as contas a receber (crediário) com as baixas e a forma
de cada recebimento, perdas/consumo/doações, bandeiras de cartão com a taxa, contas e movimento bancário e cheques recebidos.
O número de cada venda é mantido, para a numeração continuar de onde o original parou.

Precisa do Firebird da máquina (o PC que tem o original já tem). Uso:
    python -m opensac_vault.importar_sac <backup> <banco_opensac.db> [--sem-vendas] [--desde AAAA-MM-DD]
"""
from __future__ import annotations

import argparse
import contextlib
import os
import re
import sqlite3
import tempfile
import time
from array import array
from datetime import date
from pathlib import Path

from opensac_core import configuracao, pessoas
from opensac_core.db import conectar
from opensac_core.dinheiro import centavos
from opensac_core.servicos import ErroNegocio
from opensac_vault import fb_puro, pacote_sac
from opensac_vault import sac_comum as sc
from opensac_vault.caixa_sac import importar_caixas
from opensac_vault.firebird import ErroFirebird, localizar_no_firebird, restaurar_fbk
from opensac_vault.importar_movimentos import (
    importar_movimentos,
    importar_promocoes,
    importar_vinculos,
)
from opensac_vault.sac_comum import (
    ESTADOS_CIVIS,
    INDICADORES_IE,
    MARCA_SERVICO,
    MOTIVOS_PERDA,
    RESIDENCIAS,
    SEXOS,
    TIPO_SERVICO,
    TIPOS_PRODUTO,
    TIPOS_SAIDA,
    guardar_marca,
    tem,
    tirar_estorno,
)

TIPOS_PESSOA = {1: "Física", 2: "Jurídica", 3: "Estrangeira"}
INDICADORES = {**INDICADORES_IE, 9: "Não contribuinte"}  # 9 = como a NF-e escreve
FORMAS = {1: "dinheiro", 2: "cheque", 3: "cheque_pre", 4: "crediario", 5: "credito", 7: "deposito", 8: "transferencia", 9: "pix"}  # meio de pagamento do original -> forma do OpenSAC
LOTE = 5000
# o original só guarda a data da venda: o OpenSAC manda a hora no começo da observação e entende de volta
RE_HORA_OBS = re.compile(r"^Hora (\d{2}:\d{2}(?::\d{2})?)(?: \| |$)")


PLANO_DEBITO = 1  # PLANOCARTAO.TIPOPAGTO: 1 débito, 2 crédito à vista, 3 crédito loja, 4 crédito operadora, 5 voucher


def _forma(meio, tipo_plano=None) -> str:
    forma = FORMAS.get(meio, "dinheiro")
    return "debito" if forma == "credito" and tipo_plano == PLANO_DEBITO else forma


def separar_hora(obs: str | None) -> tuple[str | None, str | None]:
    """"Hora 14:32:05 | troca na sexta" -> ("14:32:05", "troca na sexta"). Sem a marca: (None, obs)."""
    m = RE_HORA_OBS.match(obs or "")
    if not m:
        return None, obs
    hora = m.group(1) if len(m.group(1)) == 8 else m.group(1) + ":00"
    return hora, (obs[m.end():].strip() or None)


def _conectar_firebird(caminho: Path):
    """Abre um .fdb deste computador: direto pelo serviço do Firebird (serve com o 2.5 que o original instala, sem DLL)
    ou, sem serviço ligado, pelo pacote firebird-driver (cliente 3 ou mais novo)."""
    host = os.environ.get("OPENSAC_FBHOST")  # ex.: localhost/3057 (servidor em outra porta)
    senha = os.environ.get("OPENSAC_FBSENHA", "masterkey")
    maquina, _, porta = (host or "localhost").partition("/")
    ultimo = None
    if not os.environ.get("OPENSAC_FBCLIENT") and fb_puro.ouvindo(maquina, int(porta or fb_puro.PORTA)):
        try:
            return fb_puro.conectar(str(caminho), maquina, int(porta or fb_puro.PORTA), senha=senha)
        except Exception as e:  # noqa: BLE001 - segue para a outra forma de abrir
            ultimo = e
    try:
        return _conectar_com_dll(caminho, host, senha)
    except ErroFirebird as e:
        raise ErroFirebird(f"não consegui abrir o banco do original: {ultimo or e}") from e


def _conectar_com_dll(caminho: Path, host: str | None, senha: str):
    try:
        from firebird.driver import connect, driver_config
    except ImportError as e:  # pragma: no cover - depende do ambiente
        raise ErroFirebird("o serviço do Firebird não está ligado neste computador") from e
    lib = os.environ.get("OPENSAC_FBCLIENT") or localizar_no_firebird("fbclient.dll")  # Windows: o que veio com o Firebird do SAC
    if not lib and Path("/usr/lib/x86_64-linux-gnu/libfbclient.so.2").exists():
        lib = "/usr/lib/x86_64-linux-gnu/libfbclient.so.2"
    if lib:
        driver_config.fb_client_library.value = lib
    ultimo = None
    for destino in ((f"{host}:{caminho}",) if host else (str(caminho), f"localhost:{caminho}")):
        try:
            return connect(destino, user="SYSDBA", password=senha, charset="WIN1252")
        except Exception as e:  # noqa: BLE001 - o driver tem vários tipos de erro
            ultimo = e
    raise ErroFirebird(str(ultimo))


def _data(v) -> str | None:
    return v.isoformat() if hasattr(v, "isoformat") else (str(v) if v else None)


def _num(v) -> float:
    return float(v or 0)


def _texto(v) -> str | None:
    return (str(v).strip() or None) if v is not None else None


def _blob(v) -> str | None:
    """Texto comprido do Firebird: vem pronto ou como arquivo para ler."""
    v = v.read() if hasattr(v, "read") else v
    return v.decode("cp1252", "replace") if isinstance(v, bytes) else v


def tabela_operadora(cur) -> str:
    """Quem opera a maquininha: ADMCARTAO nas versões antigas do original, INSTITUICAOPAGTO nas novas (PLANOCARTAO.<tabela>_ID)."""
    cur.execute("SELECT COUNT(*) FROM RDB$RELATIONS WHERE RDB$RELATION_NAME = 'INSTITUICAOPAGTO'")
    return "INSTITUICAOPAGTO" if cur.fetchone()[0] else "ADMCARTAO"


def _linhas(cur, sql: str, *params):
    cur.execute(sql, params)
    while True:
        bloco = cur.fetchmany(LOTE)
        if not bloco:
            return
        yield from bloco


def ler_pessoas(cur) -> list[tuple[int, dict]]:
    """As fichas do original prontas para gravar aqui: (id no original, dados)."""
    uf = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, SIGLA FROM UF")}
    loc = {r[0]: (r[1], r[2]) for r in _linhas(cur, "SELECT ID, NOME, UF_ID FROM LOCALIDADE")}
    grupos = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, NOME FROM GRUPOPESSOA")}
    profissoes = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, NOME FROM PROFISSAO")}
    fones, nets, contatos, refs = {}, {}, {}, {}
    for r in _linhas(cur, "SELECT PESSOA_ID, ORDEM, NUMERO, OBS FROM PESSOATELEFONE ORDER BY PESSOA_ID, ORDEM"):
        fones.setdefault(r[0], []).append({"ordem": r[1], "numero": r[2], "observacao": _texto(r[3])})
    for r in _linhas(cur, "SELECT PESSOA_ID, ORDEM, TIPO, ENDERECO, OBS FROM PESSOAINTERNET ORDER BY PESSOA_ID, ORDEM"):
        tipo = "E-mail" if "@" in (r[3] or "") else "Site"
        nets.setdefault(r[0], []).append({"ordem": r[1], "tipo": tipo, "endereco": r[3], "observacao": _texto(r[4])})
    for r in _linhas(cur, "SELECT PESSOA_ID, ORDEM, NOME, OBS FROM PESSOACONTATO ORDER BY PESSOA_ID, ORDEM"):
        contatos.setdefault(r[0], []).append({"ordem": r[1], "nome": r[2], "observacao": _texto(r[3])})
    for r in _linhas(cur, "SELECT PESSOA_ID, NOME, TELEFONE, OBS FROM PESSOAREF"):
        refs.setdefault(r[0], []).append({"nome": r[1], "telefone": _texto(r[2]), "observacao": _texto(r[3])})
    fisica = {r[0]: r for r in _linhas(cur, "SELECT PESSOA_ID, RG, PAI, MAE, CONJUGE, PROFISSAO_ID, TRABALHO, SEXO, ESTCIVIL FROM PESSOAFISICA")}
    cliente = {r[0]: r for r in _linhas(cur, "SELECT PESSOA_ID, VALORRENDA, VALORLIMITE, TIPOIMOVEL FROM PESSOACLIENTE")}
    # no original 1 = sim e 2 = não (papéis, ativo); pessoa "CANCELADO" é cadastro apagado que o histórico ainda usa
    def usados(tabela: str, coluna: str, so: str = "1 = 1") -> set[int]:  # EXISTS usa o índice: não percorre todas as vendas
        return {r[0] for r in _linhas(cur, f"SELECT P.ID FROM PESSOA P WHERE EXISTS (SELECT 1 FROM {tabela} T WHERE T.{coluna} = P.ID AND {so})")}
    vendedores_usados = usados("VENDA", "VENDEDOR_ID")
    fornecedores_usados = usados("COMPRA", "FORNECEDOR_ID")  # sem isto a compra ficaria sem fornecedor aqui
    vendedores_usados |= usados("PREVENDA", "VENDEDOR_ID")
    clientes_usados = usados("PREVENDA", "CLIENTE_ID") | usados("VENDACLIENTE", "CLIENTE_ID") | usados("CRP", "PESSOA_ID", "SENTIDO = 1")
    fichas: list[tuple[int, dict]] = []
    colunas = ("ID, NOME, NOMEUSUAL, TIPOPESSOA, CPF_CNPJ, IDESTRANGEIRO, INDICADORIE, IE, IM, DATAINICIO, GRUPOPESSOA_ID, "
               "LOGRADOURO, NUMIMOVEL, COMPENDERECO, BAIRRO, CEP, LOCALIDADE_ID, VENDEDOR, CLIENTE, FORNECEDOR, TRANSPORTADOR, "
               "AVISO, DATACAD, TELEFONE, EMAIL, SUFRAMA, OBS")
    for r in list(_linhas(cur, f"SELECT {colunas} FROM PESSOA ORDER BY ID")):
        (pid, nome, usual, tipo, doc, estr, ind, ie, im, nasc, grupo, logr, num, comp, bairro, cep, loc_id,
         vend, cli, forn, transp, aviso, cadastro, tel, email, suframa, obs) = r
        cidade, uf_id = loc.get(loc_id, (None, None))
        cancelado = (_texto(nome) or "").upper() == "CANCELADO"
        if cancelado and _texto(usual):  # o nome usual diz de quem era o cadastro (aparece no crediário antigo)
            nome = f"CANCELADO - {_texto(usual)}"[:50]  # 50 = tamanho do campo no original
        dados = {"nome": _texto(nome), "nome_usual": _texto(usual), "tipo_pessoa": TIPOS_PESSOA.get(tipo, "Física"),
                 "documento": doc, "id_estrangeiro": _texto(estr), "indicador_ie": INDICADORES.get(ind), "ie": _texto(ie),
                 "im": _texto(im), "suframa": _texto(suframa), "grupo": grupos.get(grupo), "data_nascimento": _data(nasc),
                 "data_cadastro": _data(cadastro), "logradouro": _texto(logr), "numero": _texto(num), "complemento": _texto(comp),
                 "bairro": _texto(bairro), "cep": _texto(cep), "localidade": cidade, "uf": uf.get(uf_id), "pais": "Brasil",
                 "aviso": _texto(aviso), "observacoes": _texto(_blob(obs)), "cliente": int(cli == 1 or pid in clientes_usados), "fornecedor": int(forn == 1 or pid in fornecedores_usados),
                 "vendedor": int(vend == 1 or pid in vendedores_usados), "transportador": int(transp == 1),
                 "ativo": 0 if cancelado else 1, "telefones": fones.get(pid, []), "internet": nets.get(pid, []),
                 "contatos": contatos.get(pid, []), "referencias": refs.get(pid, [])}
        if not dados["telefones"] and tel:
            dados["telefones"] = [{"ordem": 1, "numero": tel, "observacao": None}]
        if email and not any(i["endereco"] == email for i in dados["internet"]):
            dados["internet"].append({"ordem": len(dados["internet"]) + 1, "tipo": "E-mail", "endereco": email, "observacao": None})
        # sem a parte de pessoa física ou de cliente lá (ou tirada lá), os campos dela ficam vazios aqui
        dados.update(dict.fromkeys((*pessoas.CLIENTE_TEXTOS, *pessoas.CLIENTE_NUMEROS)))
        if pid in fisica:
            _, rg, pai, mae, conj, prof, trab, sexo, civil = fisica[pid]
            dados.update({"nome_pai": _texto(pai), "nome_mae": _texto(mae), "nome_conjuge": _texto(conj),
                          "profissao": profissoes.get(prof), "local_trabalho": _texto(trab),
                          "sexo": SEXOS.get(sexo), "estado_civil": ESTADOS_CIVIS.get(civil)})
            dados["ie"] = dados["ie"] or _texto(rg)
        if pid in cliente:
            dados["renda_mensal"], dados["limite_credito"] = _num(cliente[pid][1]), _num(cliente[pid][2])
            dados["residencia"] = RESIDENCIAS.get(cliente[pid][3])
        if not (dados["cliente"] or dados["fornecedor"] or dados["vendedor"] or dados["transportador"]):
            dados["cliente"] = 1  # sem papel nenhum a ficha sumiria das listas
        fichas.append((pid, dados))
    return fichas


def gravar_pessoa(con, pid: int, dados: dict, log: list[str], pessoa_id: int | None = None) -> int:
    try:
        return pessoas.salvar(con, dados, pessoa_id)
    except ErroNegocio as e:  # CPF/CNPJ inválido ou repetido: importa sem o documento e avisa
        log.append(f"pessoa {pid} ({dados['nome']}): {e}; importada sem CPF/CNPJ")
        return pessoas.salvar(con, {**dados, "documento": None}, pessoa_id)


def importar_pessoas(fb, con: sqlite3.Connection, log: list[str]) -> tuple[dict[int, int], dict[int, int]]:
    """Devolve (id da pessoa no original -> id do cliente aqui, id da pessoa -> id do vendedor aqui)."""
    cur = fb.cursor()
    mapa_cli: dict[int, int] = {}
    mapa_vend: dict[int, int] = {}
    exigia = configuracao.obter(con, "pessoa_exige_documento") or "0"
    configuracao.definir(con, "pessoa_exige_documento", "0")  # o cadastro antigo entra inteiro, mesmo sem CPF
    for pid, dados in ler_pessoas(cur):
        novo = gravar_pessoa(con, pid, dados, log)
        con.execute("UPDATE pessoas SET sac_id = ? WHERE id = ?", (pid, novo))
        ficha = pessoas.obter(con, novo)
        if ficha.get("cliente_id"):
            mapa_cli[pid] = ficha["cliente_id"]
        if ficha.get("vendedor_id"):
            mapa_vend[pid] = ficha["vendedor_id"]
    configuracao.definir(con, "pessoa_exige_documento", exigia)
    importar_localidades(cur, con)
    importar_grupos(cur, con)
    return mapa_cli, mapa_vend


def importar_localidades(cur, con) -> None:
    """As localidades usadas entram no cadastro de localidades com a UF do original (o país das UFs é Brasil)."""
    uf = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, SIGLA FROM UF")}
    loc = {r[0]: (r[1], r[2]) for r in _linhas(cur, "SELECT ID, NOME, UF_ID FROM LOCALIDADE")}
    usadas = {r[0] for r in con.execute("SELECT DISTINCT localidade FROM pessoas WHERE localidade IS NOT NULL AND localidade <> ''")}
    for nome, uf_id in {n: u for n, u in loc.values() if n in usadas}.items():
        con.execute("INSERT OR IGNORE INTO classificacoes (tipo, nome) VALUES ('localidade', ?)", (nome,))
        if uf.get(uf_id):
            con.execute("UPDATE classificacoes SET uf = ?, pais = 'Brasil' WHERE tipo = 'localidade' AND nome = ? AND uf IS NULL",
                        (uf.get(uf_id), nome))


def importar_grupos(cur, con, limpar: bool = False) -> None:
    """Grupos de pessoas, mesmo os que ninguém usa ainda. `limpar`: tira os que não existem mais lá."""
    nomes = [(_texto(r[0]),) for r in _linhas(cur, "SELECT NOME FROM GRUPOPESSOA") if _texto(r[0])]
    con.executemany("INSERT OR IGNORE INTO grupos_clientes (nome) VALUES (?)", nomes)
    profissoes = [(_texto(r[0]),) for r in _linhas(cur, "SELECT NOME FROM PROFISSAO") if _texto(r[0])]
    for tipo, coluna, lista in (("grupo_pessoa", "grupo", nomes), ("profissao", "profissao", profissoes)):
        con.executemany(f"INSERT OR IGNORE INTO classificacoes (tipo, nome) VALUES ('{tipo}', ?)", lista)
        if limpar:
            con.execute(f"DELETE FROM classificacoes WHERE tipo = '{tipo}' AND nome NOT IN ({', '.join('?' * len(lista))}) "
                        f"AND nome NOT IN (SELECT {coluna} FROM pessoas WHERE {coluna} IS NOT NULL)", [n for n, in lista])
    if limpar:
        con.execute(f"DELETE FROM grupos_clientes WHERE nome NOT IN ({', '.join('?' * len(nomes))}) "
                    "AND id NOT IN (SELECT grupo_id FROM clientes WHERE grupo_id IS NOT NULL)", [n for n, in nomes])


# tabelas que apontam para a pessoa ou para um papel dela; o código visível é o id dessas tabelas
_FILHAS_DA_PESSOA = ("pessoa_telefones", "pessoa_internet", "pessoa_contatos", "pessoa_referencias",
                     "clientes", "vendedores", "fornecedores", "transportadores")
_FILHAS_DO_PAPEL = {"clientes": ("contatos_cliente", "referencias_cliente")}


def _trocar_ids(con, tabela: str, novos: dict[int, int], filhas: tuple[str, ...], coluna: str) -> None:
    """Troca o id das linhas de `tabela` (velho -> novo) levando junto quem aponta para elas."""
    deslocar = max([*novos, *novos.values(), 0]) + 1
    con.execute("DELETE FROM _ids")
    con.executemany("INSERT INTO _ids VALUES (?, ?)", [(v + deslocar, n) for v, n in novos.items()])
    for t in (tabela, *filhas):  # duas fases: primeiro tira do caminho, depois põe no lugar certo
        c = "id" if t == tabela else coluna
        con.execute(f"UPDATE {t} SET {c} = {c} + ? WHERE {c} IN (SELECT velho - ? FROM _ids)", (deslocar, deslocar))
        con.execute(f"UPDATE {t} SET {c} = (SELECT novo FROM _ids WHERE velho = {t}.{c}) WHERE {c} IN (SELECT velho FROM _ids)")
    con.execute("UPDATE sqlite_sequence SET seq = (SELECT MAX(id) FROM " + tabela + ") WHERE name = ?", (tabela,))


def usar_codigos_do_original(con, codigos: dict[int, int], log: list[str]) -> bool:
    """Põe em pessoas e nos papéis (cliente, vendedor...) o mesmo código que a pessoa tinha no SAC.

    `codigos` é id da pessoa no original -> código visível (PESSOA.CODIGO). Só mexe quando todas as
    pessoas daqui vieram do original e os códigos são números distintos; senão deixa como está e avisa."""
    pessoas_aqui = {r[0]: r[1] for r in con.execute("SELECT id, sac_id FROM pessoas")}
    alvo = {pid: codigos.get(sac) for pid, sac in pessoas_aqui.items()}
    if not alvo or any(not isinstance(c, int) or c <= 0 for c in alvo.values()) or len(set(alvo.values())) < len(alvo):
        log.append("códigos das pessoas: o original tem código vazio ou repetido; ficaram os números daqui")
        return False
    con.commit()
    con.execute("BEGIN")
    try:
        con.execute("PRAGMA defer_foreign_keys = ON")
        con.execute("CREATE TEMP TABLE IF NOT EXISTS _ids (velho INTEGER PRIMARY KEY, novo INTEGER)")
        papeis = {t: dict(con.execute(f"SELECT id, pessoa_id FROM {t} WHERE pessoa_id IS NOT NULL").fetchall())
                  for t in ("clientes", "vendedores", "fornecedores", "transportadores")}
        _trocar_ids(con, "pessoas", alvo, _FILHAS_DA_PESSOA, "pessoa_id")
        for tabela, donos in papeis.items():
            _trocar_ids(con, tabela, {rid: alvo[pid] for rid, pid in donos.items()}, _FILHAS_DO_PAPEL.get(tabela, ()),
                        "cliente_id")
        con.execute("DROP TABLE _ids")
        con.commit()
    except Exception:
        con.rollback()
        raise
    return True


def _mapas_de_papel(con) -> tuple[dict[int, int], dict[int, int]]:
    """id da pessoa no original -> id do cliente / do vendedor aqui."""
    def mapa(tabela):
        return dict(con.execute(f"SELECT p.sac_id, t.id FROM {tabela} t JOIN pessoas p ON p.id = t.pessoa_id "
                                "WHERE p.sac_id IS NOT NULL").fetchall())
    return mapa("clientes"), mapa("vendedores")


def vincular_vendedores(fb, con, mapa_cli: dict[int, int], mapa_vend: dict[int, int]) -> int:
    """Traz o vendedor que atende cada cliente (depois de acertados os códigos das pessoas)."""
    n = 0
    for pid, vendedor in list(_linhas(fb.cursor(), "SELECT PESSOA_ID, VENDEDOR_ID FROM PESSOACLIENTE WHERE VENDEDOR_ID IS NOT NULL")):
        if vendedor in mapa_vend and pid in mapa_cli:
            con.execute("UPDATE clientes SET vendedor_vinculado = ? WHERE id = ?", (mapa_vend[vendedor], mapa_cli[pid]))
            n += con.execute("UPDATE pessoas SET vendedor_vinculado = ? WHERE sac_id = ?", (mapa_vend[vendedor], pid)).rowcount
    return n


_COLUNAS_PRODUTO = ("codigo", "descricao", "unidade", "ncm", "preco", "custo", "estoque", "codigo_barras", "referencia", "fabricante",
                    "grupo", "estoque_minimo", "localizacao", "ativo", "comissao", "situacao_tributaria", "icms", "complemento",
                    "peso_liquido", "peso_bruto", "aviso", "cest", "ex_tipi", "un_tributavel", "gtin_tributavel", "qtd_tributavel",
                    "valor_pauta", "origem", "servico")


def ler_produtos(cur, log: list[str], faixa: tuple[int, int] | None = None, codigos=(), barras_usadas=()) -> list[tuple[int, dict]]:
    """Os produtos do original prontos para gravar aqui: (id no original, dados). `faixa`: só esses números, sabendo os códigos e
    códigos de barras que os outros já usam."""
    fabricantes = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, NOME FROM FABRICANTE")}
    grupos = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, NOME FROM GRUPOPRODUTO")}
    ncm = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, CODIGO FROM NCM WHERE ID IN (SELECT NCM_ID FROM PRODUTO WHERE NCM_ID IS NOT NULL)")}
    cest = {r[0]: r[1] for r in _linhas(cur, "SELECT ID, CODIGO FROM CEST WHERE ID IN (SELECT CEST_ID FROM PRODUTO WHERE CEST_ID IS NOT NULL)")}
    saida: list[tuple[int, dict]] = []
    usados: set[str] = set(codigos)
    usadas: set[str] = set(barras_usadas)
    sql = ("SELECT ID, CODIGO, CODIGOBARRAS, REFERENCIA, DESCRICAO, UNIDADE, COMPLEMENTO, FABRICANTE_ID, GRUPOPRODUTO_ID, LOCALIZACAO, "
           "ST, ALIQUOTAICMS, PESOLIQUIDO, PESOBRUTO, ESTOQUE, ESTOQUEMIN, PRECOCUSTO, PRECOVENDA, PERCCOMISSAO, NCM_ID, CEST_ID, "
           "ATIVO, AVISO, EXTIPI, UNTRIB, GTINTRIB, QTDTRIB, VALORPAUTA, ORIGEMPRODUTO_ID, TIPO FROM PRODUTO"
           + _entre("ID", faixa, "WHERE") + " ORDER BY ID")
    origens = {r[0]: str(r[1]) for r in _linhas(cur, "SELECT ID, CODIGO FROM ORIGEMPRODUTO")}
    for r in _linhas(cur, sql):
        (pid, codigo, barras, ref, desc, un, comp, fab, grp, local, st, icms, pl, pb, est, estmin, custo, preco, comissao,
         ncm_id, cest_id, ativo, aviso, extipi, un_trib, gtin_trib, qtd_trib, pauta, origem_id, tipo) = r
        codigo = (codigo or "").strip()
        if not codigo or codigo in usados:
            log.append(f"produto {pid} ({desc}): código '{codigo}' repetido ou vazio; ignorado")
            continue
        usados.add(codigo)
        local = _texto(local)
        if tipo == TIPO_SERVICO and local == MARCA_SERVICO:
            local = None
        barras = _texto(barras)
        barras = None if barras in usadas else barras
        usadas.add(barras)
        saida.append((pid, dict(zip(_COLUNAS_PRODUTO, (
            codigo, _texto(desc) or codigo, _texto(un) or "UN", ncm.get(ncm_id), _num(preco), _num(custo), _num(est), barras,
            _texto(ref), fabricantes.get(fab), grupos.get(grp), _num(estmin), local, 1 if ativo == 1 else 0,
            _num(comissao), _texto(st), _num(icms), _texto(comp), _num(pl), _num(pb), _texto(aviso), cest.get(cest_id),
            _texto(extipi), _texto(un_trib), _texto(gtin_trib), _num(qtd_trib), _num(pauta), origens.get(origem_id), int(tipo == TIPO_SERVICO)), strict=True)) | (
                {"tipo": TIPOS_PRODUTO[tipo]} if tipo in TIPOS_PRODUTO else {})))  # comum: vazio aqui, a tela mostra PRODUTO COMUM
    return saida


def importar_classificacoes(cur, con) -> None:
    for tabela, tipo in (("FABRICANTE", "fabricante"), ("GRUPOPRODUTO", "grupo")):
        con.executemany(f"INSERT OR IGNORE INTO classificacoes (tipo, nome) VALUES ('{tipo}', ?)", list(_linhas(cur, f"SELECT NOME FROM {tabela}")))


def importar_produtos(fb, con: sqlite3.Connection, log: list[str]) -> dict[int, int]:
    cur = fb.cursor()
    importar_classificacoes(cur, con)
    mapa: dict[int, int] = {}
    for pid, dados in ler_produtos(cur, log):
        if dados["codigo_barras"] and con.execute("SELECT 1 FROM produtos WHERE codigo_barras = ?", (dados["codigo_barras"],)).fetchone():
            dados["codigo_barras"] = None
        mapa[pid] = con.execute(f"INSERT INTO produtos ({', '.join(dados)}, sac_id) VALUES ({', '.join('?' * (len(dados) + 1))})",
                                [*dados.values(), pid]).lastrowid
    con.commit()
    return mapa


def importar_tabelas_preco(fb, con: sqlite3.Connection, produtos: dict[int, int]) -> None:
    cur = fb.cursor()
    for tid, nome, coef, ativa in list(_linhas(cur, "SELECT ID, NOME, COEFICIENTE, ATIVA FROM TABELAPRECO")):
        con.execute("INSERT OR REPLACE INTO tabelas_preco (id, nome, ajuste_pct, ativo) VALUES (?,?,?,?)",
                    (tid, _texto(nome), round((_num(coef) - 1) * 100, 4), 1 if ativa == 1 else 0))
    for tid, pid, coef in list(_linhas(cur, "SELECT TABELAPRECO_ID, PRODUTO_ID, COEFICIENTE FROM TABELAPRECOPROD")):
        if pid in produtos:
            base = con.execute("SELECT preco FROM produtos WHERE id = ?", (produtos[pid],)).fetchone()[0]
            con.execute("INSERT OR REPLACE INTO precos_tabela (tabela_id, produto_id, preco) VALUES (?,?,?)",
                        (tid, produtos[pid], round(base * _num(coef), 2)))
    con.commit()


_ITEM = "INSERT INTO itens_venda (venda_id, produto_id, quantidade, preco_unitario, desconto, custo, comissao) VALUES (?,?,?,?,?,?,?)"


def _entre(coluna: str, faixa: tuple[int, int] | None, ligar: str = "AND") -> str:
    """Pedaço de SQL que limita a uma faixa de números (sem faixa: tudo)."""
    return f" {ligar} {coluna} BETWEEN {int(faixa[0])} AND {int(faixa[1])}" if faixa else ""


def _totais_dos_itens(cur, faixa) -> tuple[int, array, array]:
    """(primeiro número, total dos itens, descontos) em centavos, por número de venda.
    São os mesmos valores de VENDA.TOTALITENS e TOTALDESCTO, mas lá o banco refaz a soma a cada venda lida e isso levava mais da
    metade do tempo da importação."""
    primeiro = faixa[0] if faixa else 0
    cur.execute("SELECT MAX(ID) FROM VENDA" + _entre("ID", faixa, "WHERE"))
    zeros = bytes(8 * max(0, (cur.fetchone()[0] or 0) - primeiro + 1))
    itens, descontos = array("q", zeros), array("q", zeros)
    for vid, qtd, preco, perc in _linhas(cur, "SELECT VENDA_ID, QTD, PRECOVENDA, PERCDESCTO FROM VENDAITEM" + _entre("VENDA_ID", faixa, "WHERE")):
        bruto = centavos(float(qtd) * float(preco))
        desconto = centavos(bruto / 100 * float(perc) / 100) if perc else 0
        itens[vid - primeiro] += bruto - desconto
        descontos[vid - primeiro] += desconto
    return primeiro, itens, descontos


def importar_vendas(fb, con: sqlite3.Connection, clientes: dict[int, int], vendedores: dict[int, int],
                    produtos: dict[int, int], desde: str | None, progresso=print, faixa: tuple[int, int] | None = None,
                    espelho: bool = False) -> int:
    """`faixa`: só as vendas com número entre os dois (a ponte ao vivo traz só o que mudou; as contas ela traz à parte).
    `espelho`: a conta fica com o mesmo número do original."""
    cur = fb.cursor()
    cliente_da_venda = {r[0]: r[1] for r in _linhas(cur, "SELECT VENDA_ID, CLIENTE_ID FROM VENDACLIENTE WHERE CLIENTE_ID IS NOT NULL" + _entre("VENDA_ID", faixa))}
    melhor: dict[int, tuple[float, str]] = {}
    pagos: dict[int, float] = {}
    divididas: dict[int, list] = {r[0]: [] for r in _linhas(cur, "SELECT VENDA_ID FROM PAGTOVENDA" + _entre("VENDA_ID", faixa, "WHERE") + " GROUP BY VENDA_ID HAVING COUNT(*) > 1")}
    for pagto_id, venda_id, meio, valor, tipo, parcelas in _linhas(
            cur, "SELECT P.ID, PV.VENDA_ID, P.MEIOPAGTO, PV.VALOR, C.TIPOPAGTO, P.QTDPARCELAS FROM PAGTOVENDA PV JOIN PAGTO P ON P.ID = PV.PAGTO_ID "
                 "LEFT JOIN PLANOCARTAO C ON C.ID = P.PLANOCARTAO_ID" + _entre("PV.VENDA_ID", faixa, "WHERE")):
        v = _num(valor)
        pagos[venda_id] = pagos.get(venda_id, 0) + v
        if venda_id in divididas:
            divididas[venda_id].append((pagto_id, _forma(meio, tipo), v, parcelas or 1))
        if venda_id not in melhor or v > melhor[venda_id][0]:
            melhor[venda_id] = (v, _forma(meio, tipo))
    filtro, params = ("WHERE DATAEMISSAO >= ?", (date.fromisoformat(desde),)) if desde else (_entre("ID", faixa, "WHERE"), ())
    primeiro, total_itens_venda, descontos = _totais_dos_itens(cur, faixa)
    sql = ("SELECT ID, VENDEDOR_ID, TABELAPRECO_ID, DATAEMISSAO, OBS, SITUACAO, "
           f"VALORFRETE, VALORSEGURO, VALORDESPESAS FROM VENDA {filtro} ORDER BY ID")
    n, lote = 0, []
    inicio = time.time()
    ids_importados: set[int] = set()
    for (vid, vend, tab, data, obs, sit, frete, seguro, despesas) in _linhas(cur, sql, *params):
        forma = melhor.get(vid, (0, "dinheiro"))[1] if vid not in divididas else "varias"
        hora, obs = separar_hora(tirar_estorno(_texto(obs))[1])
        pagto = round(pagos.get(vid, 0), 2)
        total = round(total_itens_venda[vid - primeiro] / 100 + _num(frete) + _num(seguro) + _num(despesas), 2)
        lote.append((vid, clientes.get(cliente_da_venda.get(vid)), _data(data), total, 1 if sit == 1 else 0,
                     1 if sit == 6 else 0, vendedores.get(vend), obs, forma,
                     pagto if forma == "dinheiro" else total, round(max(0, pagto - total), 2), descontos[vid - primeiro] / 100, 1 if sit == 1 else 0, tab,
                     _num(frete), _num(seguro), _num(despesas), hora))
        ids_importados.add(vid)
        if len(lote) >= LOTE:
            _gravar_vendas(con, lote)
            n += len(lote)
            lote = []
            progresso(f"  vendas: {n} ({time.time() - inicio:.0f}s)")
    if lote:
        _gravar_vendas(con, lote)
        n += len(lote)
    con.execute("UPDATE vendas SET sac_id = id" + _entre("id", faixa, "WHERE"))  # o número da venda é o mesmo do original
    if tem(cur, "IMPORTACAOVENDA", "UUID"):
        con.executemany("INSERT OR IGNORE INTO vendas_importadas (venda_id, vendedor_id, pedido, uuid, importado_em) "
                        "SELECT id, vendedor_id, ?, ?, ? FROM vendas WHERE id = ?",
                        [(str(cod), u or f"sac-{v}", _data(d), v) for v, cod, u, d in _linhas(
                            cur, "SELECT V.VENDA_ID, V.CODIGO, V.UUID, I.DATAIMP FROM IMPORTACAOVENDA V JOIN IMPORTACAO I ON I.ID = V.IMPORTACAO_ID" + _entre("V.VENDA_ID", faixa, "WHERE"))])
    partes = _importar_divididas(con, {v: p for v, p in divididas.items() if v in ids_importados})
    con.commit()
    progresso("  itens das vendas...")
    itens, total_itens = [], 0
    for (vid, pid, qtd, preco, desc, custo, comissao) in _linhas(
            cur, f"SELECT I.VENDA_ID, I.PRODUTO_ID, I.QTD, I.PRECOVENDA, I.PERCDESCTO, I.PRECOCUSTO, I.PERCCOMISSAO FROM VENDAITEM I "
                 f"{'JOIN VENDA V ON V.ID = I.VENDA_ID WHERE V.DATAEMISSAO >= ?' if desde else _entre('I.VENDA_ID', faixa, 'WHERE')} ORDER BY I.ID", *params):
        if pid not in produtos or vid not in ids_importados:
            continue
        desc = centavos(centavos(float(qtd) * float(preco)) / 100 * float(desc) / 100) / 100 if desc else 0.0
        itens.append((vid, produtos[pid], _num(qtd), _num(preco), desc, _num(custo), _num(comissao)))
        if len(itens) >= LOTE * 2:
            con.executemany(_ITEM, itens)
            total_itens += len(itens)
            itens = []
            progresso(f"  itens: {total_itens}")
    if itens:
        con.executemany(_ITEM, itens)
    con.commit()
    if faixa is None:
        progresso("  contas a receber (crediário)...")
        progresso(f"  títulos: {importar_contas_a_receber(cur, con, clientes, espelho=espelho)}")
    _importar_cartoes(cur, con, ids_importados, partes, faixa)
    return n


def importar_contas_a_receber(cur, con, clientes: dict[int, int], faixa: tuple[int, int] | None = None, espelho: bool = False) -> int:
    vendas = {r[0] for r in con.execute("SELECT id FROM vendas WHERE sac_id IS NOT NULL")} if faixa is None else None
    titulos, origens = [], []
    for (cid, vid, pessoa, parcela, emissao, venc, valor, juro, baixa, obs, doc, desc, cap, jp, origem) in _linhas(
            cur, "SELECT ID, VENDA_ID, PESSOA_ID, NUMPARCELA, DATAEMISSAO, DATAVENCTO, VALOR, PERCJURO, DATABAIXA, OBS, NUMDOCTO, "
                 f"VALORDESCTO, CAPITALPAGO, JUROPAGO, ORIGEM_ID FROM CRP WHERE SENTIDO + 0 = 1 AND TIPO <> 3{_entre('ID', faixa)} ORDER BY ID"):
        if origem:
            origens.append((origem, cid))
        cliente = clientes.get(pessoa)
        if cliente is None or (vid is not None and not (vid in vendas if vendas is not None else con.execute(
                "SELECT 1 FROM vendas WHERE id = ?", (vid,)).fetchone())):
            continue
        titulos.append((cid if espelho else None, "receber", vid, str(cliente), parcela or 1, _num(valor), _data(venc), _num(cap), 1 if baixa else 0,
                        _texto(doc), _data(emissao), _num(juro), _texto(obs), _data(baixa), _num(desc), _num(jp), _num(cap) + _num(jp), cid))
    con.executemany(
        "INSERT INTO titulos (id, tipo, origem_id, parte, parcela, valor, vencimento, pago, quitado, documento, emissao, juro_mensal, "
        "observacao, data_recebimento, desconto, juro_recebido, total_recebido, sac_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", titulos)
    con.execute("CREATE INDEX IF NOT EXISTS idx_titulos_sac ON titulos(sac_id)")
    # conta que é o resto de outra (pagamento parcial): sem a ligação, estornar o recebimento deixaria as duas abertas
    con.executemany("UPDATE titulos SET titulo_origem_id = (SELECT id FROM titulos o WHERE o.sac_id = ?) WHERE sac_id = ?", origens)
    con.commit()
    return len(titulos)


def _importar_divididas(con, divididas: dict[int, list]) -> dict[int, int]:
    """Venda paga em mais de uma forma: uma linha por pagamento. Devolve {pagamento no original: linha criada aqui}.
    O original grava no dinheiro o valor entregue; aqui a parte é o entregue menos o troco."""
    partes: dict[int, int] = {}
    for vid, pagtos in divididas.items():
        troco, cliente = con.execute("SELECT troco, cliente_id FROM vendas WHERE id = ?", (vid,)).fetchone()
        for pagto, forma, valor, parcelas in pagtos:
            t = min(troco or 0, valor) if forma == "dinheiro" else 0
            troco = round((troco or 0) - t, 2)
            partes[pagto] = con.execute(
                "INSERT INTO pagamentos_venda (venda_id, forma, valor, parcelas, cliente_id, recebido, troco) VALUES (?,?,?,?,?,?,?)",
                (vid, forma, round(valor - t, 2), parcelas, cliente if forma in ("crediario", "cheque", "cheque_pre") else None,
                 valor if forma == "dinheiro" else 0, t)).lastrowid
    return partes


def _importar_cartoes(cur, con, vendas: set[int], partes: dict[int, int], faixa: tuple[int, int] | None = None) -> None:
    """Comprovante e repasses da operadora (CRP tipo 3): não são dívida do cliente, vão para Cartões a receber."""
    admins = {n.upper(): i for i, n in con.execute("SELECT id, nome FROM administradoras_cartao")}
    bandeiras = {n.upper(): i for i, n in con.execute("SELECT id, nome FROM bandeiras_cartao")}
    operadora = tabela_operadora(cur)
    repasses: dict[int, list] = {}
    for pagto, n, vence, valor, baixa, _id in _linhas(
            cur, f"SELECT DISTINCT C.PAGTO_ID, C.NUMPARCELA, C.DATAVENCTO, C.VALOR, C.DATABAIXA, C.ID FROM PAGTOVENDA PV JOIN CRP C ON C.PAGTO_ID = PV.PAGTO_ID "
                 f"WHERE C.SENTIDO + 0 = 1 AND C.TIPO + 0 = 3{_entre('PV.VENDA_ID', faixa)} ORDER BY C.ID" if faixa else
                 "SELECT PAGTO_ID, NUMPARCELA, DATAVENCTO, VALOR, DATABAIXA, ID FROM CRP WHERE SENTIDO = 1 AND TIPO = 3 ORDER BY ID"):
        repasses.setdefault(pagto, []).append((n or 1, _data(vence), _num(valor), _data(baixa) if baixa else None))
    for pagto, venda, valor, dia, doc, aut, parcelas, tipo, inst, usual, band in _linhas(
            cur, "SELECT P.ID, PV.VENDA_ID, PV.VALOR, P.DATAPAGTO, P.NUMDOCTO, P.NUMAUT, P.QTDPARCELAS, C.TIPOPAGTO, I.NOME, I.NOMEUSUAL, "
                 "B.NOME FROM PAGTO P JOIN PAGTOVENDA PV ON PV.PAGTO_ID = P.ID LEFT JOIN PLANOCARTAO C ON C.ID = P.PLANOCARTAO_ID "
                 f"LEFT JOIN {operadora} I ON I.ID = C.{operadora}_ID LEFT JOIN BANDCARTAO B ON B.ID = C.BANDCARTAO_ID "
                 f"WHERE P.MEIOPAGTO = 5{_entre('PV.VENDA_ID', faixa)} ORDER BY P.ID"):
        if venda not in vendas:
            continue
        adm, band, forma = _texto(usual) or _texto(inst), _texto(band), _forma(5, tipo)
        for nome, mapa, tabela in ((adm, admins, "administradoras_cartao"), (band, bandeiras, "bandeiras_cartao")):
            if nome and nome.upper() not in mapa:
                mapa[nome.upper()] = con.execute(f"INSERT INTO {tabela} (nome) VALUES (?)", (nome,)).lastrowid
        band_id = bandeiras.get((band or "").upper())
        con.execute("INSERT INTO dados_cartao (venda_id, pagamento_id, administradora_id, comprovante, autorizacao, data, parcelas) VALUES (?,?,?,?,?,?,?)",
                    (venda, partes.get(pagto), admins.get((adm or "").upper()), _texto(doc), _texto(aut), _data(dia), parcelas or 1))
        con.execute("UPDATE vendas SET bandeira_id = ? WHERE id = ? AND forma_pagamento = ?", (band_id, venda, forma))
        con.execute("UPDATE pagamentos_venda SET bandeira_id = ? WHERE id = ?", (band_id, partes.get(pagto)))
        if con.execute("SELECT estornada FROM vendas WHERE id = ?", (venda,)).fetchone()[0]:
            continue  # venda cancelada não tem repasse para receber
        linhas = repasses.get(pagto, [])
        taxa = round(_num(valor) - sum(x[2] for x in linhas), 2)
        for k, (n, vence, liquido, baixa) in enumerate(linhas):
            t = round(taxa - round(taxa / len(linhas), 2) * (len(linhas) - 1), 2) if k == 0 else round(taxa / len(linhas), 2)
            con.execute("INSERT INTO recebiveis_cartao (venda_id, forma, parcela, parcelas, bruto, taxa_operadora, liquido, previsto, "
                        "recebido_em, bandeira_id, pagamento_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (venda, forma, n, len(linhas), round(liquido + t, 2), t, liquido, vence, baixa, band_id, partes.get(pagto)))
    con.commit()


def _formas_de_recebimento(cur, con, faixa: tuple[int, int] | None = None) -> dict:
    """Como cada parcela foi recebida."""
    resumo = {}
    # 1) forma de recebimento das parcelas do crediário (PAGTOCRP -> PAGTO.MEIOPAGTO)
    formas = [(_forma(meio, tipo), crp) for crp, meio, tipo in _linhas(
        cur, "SELECT X.CRP_ID, P.MEIOPAGTO, C.TIPOPAGTO FROM PAGTOCRP X JOIN PAGTO P ON P.ID = X.PAGTO_ID "
             "LEFT JOIN PLANOCARTAO C ON C.ID = P.PLANOCARTAO_ID" + _entre("X.CRP_ID", faixa, "WHERE"))]
    con.execute("CREATE INDEX IF NOT EXISTS idx_titulos_sac ON titulos(sac_id)")
    con.executemany("UPDATE titulos SET forma_recebimento = ? WHERE sac_id = ? AND quitado = 1", formas)
    resumo["recebimentos_com_forma"] = len(formas)
    return resumo


def _perdas(cur, con, produtos) -> dict:
    """Perdas, consumo interno e doações."""
    resumo = {}
    # 2) perdas, consumo interno e doações
    if not con.execute("SELECT 1 FROM baixas_estoque LIMIT 1").fetchone():
        motivos = {sid: m for sid, m in _linhas(cur, "SELECT OUTRASAIDA_ID, XMOTIVO FROM PERDA")}
        itens: dict[int, list] = {}
        for sid, prod, qtd, custo, venda in _linhas(cur, "SELECT OUTRASAIDA_ID, PRODUTO_ID, QTD, PRECOCUSTO, PRECOVENDA FROM OUTRASAIDAITEM"):
            if prod in produtos:
                itens.setdefault(sid, []).append((produtos[prod], _num(qtd), _num(custo), _num(venda)))
        n = 0
        for sid, tipo, data, motivo, donatario, obs in _linhas(
                cur, "SELECT ID, TIPO, DATAEMISSAO, MOTIVO, DONATARIO, OBS FROM OUTRASAIDA WHERE SITUACAO = 2 ORDER BY ID"):
            if tipo not in TIPOS_SAIDA or not itens.get(sid):
                continue
            bid = con.execute("INSERT INTO baixas_estoque (id, tipo, data, motivo, destinatario, observacoes, sac_id) VALUES (?,?,?,?,?,?,?)",
                              (sc.numero(con, sid), TIPOS_SAIDA[tipo], _data(data), MOTIVOS_PERDA.get(_texto(motivos.get(sid) or motivo) or "", None)
                               if tipo == 2 else None, _texto(donatario), _texto(obs), sid)).lastrowid
            con.executemany("INSERT INTO itens_baixa (baixa_id, produto_id, quantidade, custo_unitario, preco_unitario) VALUES (?,?,?,?,?)",
                            [(bid, *i) for i in itens[sid]])
            n += 1
        resumo["perdas_consumo_doacoes"] = n
    return resumo


def _bandeiras(cur, con) -> dict:
    """Bandeiras (com a taxa do plano da maquininha) e administradoras."""
    resumo = {}
    # 3) bandeiras de cartão (com a taxa do plano da maquininha)
    taxas: dict[int, dict] = {}
    for band, tipo, taxa, prazo in _linhas(cur, "SELECT BANDCARTAO_ID, TIPOPAGTO, PERCTAXA, PRAZOINICIAL FROM PLANOCARTAO WHERE ATIVO = 1 ORDER BY TIPOPAGTO, ID"):
        chave = "debito" if tipo == PLANO_DEBITO else "credito"
        if chave in taxas.get(band, {}):  # vários planos de crédito (à vista, loja, operadora): fica o primeiro, à vista
            continue
        taxas.setdefault(band, {})[chave] = (_num(taxa), int(prazo or 0))
    n = 0
    for bid, nome in _linhas(cur, "SELECT ID, NOME FROM BANDCARTAO"):
        nome = _texto(nome)
        if not nome:
            continue
        t = taxas.get(bid, {})
        ja = con.execute("SELECT id FROM bandeiras_cartao WHERE nome = ?", (nome,)).fetchone()
        if ja:  # criada junto com as vendas em cartão: só completa taxa e prazo
            con.execute("UPDATE bandeiras_cartao SET taxa_debito = ?, taxa_credito = ?, dias_debito = ?, dias_credito = ? WHERE id = ? "
                        "AND COALESCE(taxa_debito, 0) = 0 AND COALESCE(taxa_credito, 0) = 0",
                        (t.get("debito", (0, 0))[0], t.get("credito", (0, 0))[0], t.get("debito", (0, 0))[1], t.get("credito", (0, 0))[1], ja[0]))
            continue
        con.execute("INSERT INTO bandeiras_cartao (nome, taxa_debito, taxa_credito, dias_debito, dias_credito) VALUES (?,?,?,?,?)",
                    (nome, t.get("debito", (0, 0))[0], t.get("credito", (0, 0))[0], t.get("debito", (0, 0))[1], t.get("credito", (0, 0))[1]))
        n += 1
    resumo["bandeiras"] = n
    # administradoras (instituições de pagamento) dos planos de cartão
    op = tabela_operadora(cur)
    for nome, usual in _linhas(cur, f"SELECT NOME, NOMEUSUAL FROM {op} WHERE ID IN (SELECT {op}_ID FROM PLANOCARTAO)"):
        nome = _texto(usual) or _texto(nome)
        if nome:
            con.execute("INSERT OR IGNORE INTO administradoras_cartao (nome) VALUES (?)", (nome,))
    return resumo


def _bancario(cur, con) -> dict:
    """Contas e movimento bancário."""
    resumo = {}
    # 4) contas bancárias e movimento bancário
    if not con.execute("SELECT 1 FROM contas_bancarias LIMIT 1").fetchone():
        contas_map = _contas_bancarias(cur, con)
        titulo_do_pagto = dict(_linhas(cur, "SELECT X.PAGTO_ID, X.CRP_ID FROM PAGTOCRP X JOIN PAGTO P ON P.ID = X.PAGTO_ID WHERE P.MOVBANCO_ID IS NOT NULL"))
        aqui = {t: dict(con.execute(f"SELECT sac_id, id FROM {t} WHERE sac_id IS NOT NULL").fetchall()) for t in ("vendas", "titulos")}
        movs = [(contas_map[c], _data(d), _texto(h) or "Movimento importado", _num(v), _texto(doc), "importado do SAC",
                 _data(venc) or _data(d), _data(comp) if comp else None, mid, aqui["vendas"].get(venda),
                 aqui["titulos"].get(titulo_do_pagto.get(pagto)), sc.numero(con, mid))
                for c, d, h, v, doc, venc, comp, mid, venda, pagto in _linhas(
                    cur, "SELECT CONTA_ID, DATAEMISSAO, HISTORICO, VALOR, NUMDOCTO, DATAVENCTO, DATACOMP, ID, VENDA_ID, PAGTO_ID FROM MOVBANCO "
                         "WHERE SITUACAO <> 3 ORDER BY ID")  # 3 = cancelado
                if c in contas_map]
        con.executemany("INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor, documento, usuario, vencimento, compensacao, "
                        "sac_id, venda_id, titulo_id, id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", movs)
        # 3 = cancelado à mão (o de venda estornada fica só no histórico de lá)
        con.executemany("INSERT INTO movimentos_cancelados (conta_id, data, descricao, valor, documento, usuario, vencimento, sac_id, cancelado_em) "
                        "VALUES (?,?,?,?,?,'importado do SAC',?,?,?)",
                        [(contas_map[c], _data(d), _texto(h) or "Movimento importado", _num(v), _texto(doc), _data(venc) or _data(d), mid, _data(d))
                         for c, d, h, v, doc, venc, mid in _linhas(
                             cur, "SELECT CONTA_ID, DATAEMISSAO, HISTORICO, VALOR, NUMDOCTO, DATAVENCTO, ID FROM MOVBANCO "
                                  "WHERE SITUACAO = 3 AND VENDA_ID IS NULL AND PAGTO_ID IS NULL AND COMPRA_ID IS NULL ORDER BY ID") if c in contas_map])
        _chave_pix(cur, con, contas_map)
        resumo["caixas"] = 0 if getattr(con, "dona", False) else importar_caixas(cur, con)  # na mão dupla os caixas são os daqui
        resumo["contas_bancarias"], resumo["movimentos_bancarios"] = len(contas_map), len(movs)
    return resumo


def _cheques(cur, con) -> dict:
    """Cheques recebidos."""
    resumo = {}
    # 5) cheques recebidos
    if not con.execute("SELECT 1 FROM cheques LIMIT 1").fetchone():
        vendas_map = dict(con.execute("SELECT sac_id, id FROM vendas WHERE sac_id IS NOT NULL").fetchall())
        ch = [(_texto(nome) or "", _texto(b) or "", _texto(ag) or "", _texto(ct) or "", _texto(num) or "?", _num(v), _data(em),
               _data(venc) or _data(em), "compensado" if baixa else "carteira", _texto(obs) or "", _texto(doc) or "",
               _data(baixa) if baixa else None, vendas_map.get(venda), cid, sc.numero(con, cid))
              for b, ag, ct, num, em, venc, v, nome, obs, baixa, doc, venda, cid in _linhas(
                  cur, "SELECT BANCO, AGENCIA, CONTA, NUMERO, DATAEMISSAO, DATAVENCTO, VALOR, NOME, OBS, DATABAIXA, CPF_CNPJ, VENDA_ID, ID "
                       "FROM CHEQUERECEBIDO")]
        con.executemany("INSERT INTO cheques (emitente, banco, agencia, conta, numero, valor, emissao, bom_para, situacao, observacoes, "
                        "documento, data_baixa, venda_id, sac_id, id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ch)
        resumo["cheques"] = len(ch)
    return resumo


def _ajustes(cur, con, produtos, faixa: tuple[int, int] | None = None) -> dict:
    """Alterações manuais de estoque (AJUSTEESTOQUE guarda só a diferença: entra como antes 0, depois = diferença)."""
    if not faixa and con.execute("SELECT 1 FROM ajustes_estoque LIMIT 1").fetchone():
        return {}
    aj = [(produtos[pid], _data(dia), _num(qtd), (_texto(obs) or "")[:120] or "importado do SAC (só a diferença)", aid, sc.numero(con, aid))
          for pid, dia, qtd, obs, aid in _linhas(
              cur, f"SELECT PRODUTO_ID, DATAEMISSAO, QTD, OBS, ID FROM AJUSTEESTOQUE{_entre('ID', faixa, 'WHERE')} ORDER BY ID") if pid in produtos]
    con.executemany("INSERT INTO ajustes_estoque (produto_id, quando, antes, depois, usuario, motivo, sac_id, id) VALUES (?,?,0,?,'SAC',?,?,?)", aj)
    return {"ajustes_estoque": len(aj)}


def _ligar_banco_as_contas(cur, con) -> None:
    # as contas a pagar só existem depois das compras: liga a elas o que saiu do banco
    con.executemany("UPDATE movimentos_bancarios SET titulo_id = (SELECT id FROM titulos WHERE sac_id = ?) WHERE sac_id = ? AND titulo_id IS NULL",
                    _linhas(cur, "SELECT X.CRP_ID, P.MOVBANCO_ID FROM PAGTOCRP X JOIN PAGTO P ON P.ID = X.PAGTO_ID "
                                 "JOIN CRP C ON C.ID = X.CRP_ID WHERE P.MOVBANCO_ID IS NOT NULL AND C.SENTIDO = 2"))
    if tem(cur, "MOVBANCO", "TRANSPORTE_ID"):
        con.executemany("UPDATE movimentos_bancarios SET transporte_id = (SELECT id FROM compra_transportes WHERE sac_id = ?) WHERE sac_id = ?",
                        _linhas(cur, "SELECT TRANSPORTE_ID, ID FROM MOVBANCO WHERE TRANSPORTE_ID IS NOT NULL"))


def importar_extras(fb, con: sqlite3.Connection, clientes: dict[int, int], produtos: dict[int, int], log: list[str],
                    so_cadastros: bool = False, espelho: bool = False) -> dict:
    """O que o original guarda além de cadastros e vendas: como cada parcela foi recebida, perdas/consumo/doações,
    bandeiras com a taxa da maquininha, contas e movimento bancário, cheques recebidos. Só entra se o destino estiver vazio."""
    cur = fb.cursor()
    resumo = {}
    if so_cadastros:
        _contas_bancarias(cur, con)
        return {"promocoes": importar_promocoes(cur, con, produtos)}
    for parte in (_perdas(cur, con, produtos), _bandeiras(cur, con), _bancario(cur, con), _cheques(cur, con),
                  _ajustes(cur, con, produtos)):
        resumo.update(parte)
    con.commit()
    resumo.update(importar_movimentos(fb, con, clientes, produtos, log, espelho))
    resumo.update(_formas_de_recebimento(cur, con))  # depois das contas a pagar: vale para as duas
    _ligar_banco_as_contas(cur, con)
    con.commit()
    return resumo


def _contas_bancarias(cur, con) -> dict[int, int]:
    """Número da conta bancária no original -> número aqui."""
    bancos = {i: _texto(nm) for i, nm in _linhas(cur, "SELECT ID, NOME FROM BANCO")}
    agencias = {i: (b, _texto(num), _texto(dig)) for i, b, num, dig in _linhas(cur, "SELECT ID, BANCO_ID, NUMERO, DIGITO FROM AGENCIABANCO")}
    contas_map, nossas = {}, pacote_sac.contas_nossas(cur)
    for cid, nome, ag, conta, dig, ativa in _linhas(cur, "SELECT ID, NOME, AGENCIA_ID, CONTA, DIGITO, ATIVA FROM CONTABANCO"):
        if cid in nossas:
            continue  # “CAIXA OPENSAC” volta como caixa e “HISTORICO OPENSAC”, como histórico
        b, agn, agd = agencias.get(ag, (None, None, None))
        nome = _texto(nome) or f"Conta {cid}"
        while con.execute("SELECT 1 FROM contas_bancarias WHERE nome = ?", (nome,)).fetchone():
            nome += f" ({cid})"
        contas_map[cid] = con.execute(
            "INSERT INTO contas_bancarias (id, nome, banco, agencia, numero, ativo, sac_id) VALUES (?,?,?,?,?,?,?)",
            (sc.numero(con, cid), nome, bancos.get(b), "-".join(x for x in (agn, agd) if x) or None,
             "-".join(x for x in (_texto(conta), _texto(dig)) if x) or None, 1 if ativa == 1 else 0, cid)).lastrowid
    return contas_map


def _chave_pix(cur, con, contas: dict[int, int]) -> None:
    """Chave Pix mais usada do original: vira a daqui, com a conta bancária em que o dinheiro cai (só se ainda não houver)."""
    cur.execute("SELECT K.CHAVE, K.NOMERECEBEDOR, K.CONTABANCO_ID FROM CHAVEPIX K LEFT JOIN MOVBANCO M ON M.CHAVEPIX_ID = K.ID "
                "WHERE K.ATIVA = 1 GROUP BY 1, 2, 3 ORDER BY COUNT(M.ID) DESC")
    r = cur.fetchone()
    if r is None or r[2] not in contas:
        return
    configuracao.definir(con, "pix_conta_id", contas[r[2]])
    if not configuracao.obter(con, "pix_chave"):
        configuracao.definir(con, "pix_chave", _texto(r[0]) or "")
        configuracao.definir(con, "pix_nome", _texto(r[1]) or "")


def _gravar_vendas(con, lote) -> None:
    con.executemany(
        "INSERT INTO vendas (id, cliente_id, data, total, orcamento, estornada, vendedor_id, observacoes, forma_pagamento, "
        "recebido, troco, desconto, pendente, tabela_preco_id, frete, seguro, despesas, hora) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", lote)


def _abrir_backup(origem: Path, pasta: Path) -> Path:
    """Devolve um .fdb legível: restaura .bkp/.fbk com o gbak; .fdb já restaurado é usado como está."""
    if origem.suffix.lower() == ".fdb":
        return origem
    destino = pasta / "original.fdb"
    restaurar_fbk(origem, destino)
    return destino


# CONFIG do original (NOME) -> configuração do OpenSAC; marcas do original: -1 = ligado, 0 = desligado
_CONFIGS_MARCA = {"VendaAlterarData": "venda_alterar_data", "VendaAtualizarData": "venda_atualizar_data",
                  "VendaAlterarPreco": "venda_alterar_preco", "VendaDadosCheque": "venda_dados_cheque",
                  "CrediarioExibirSituacao": "crediario_mostrar_situacao",
                  "CrediarioVerificarImpOrc": "crediario_verificar_orcamento", "CrediarioVerificarImpPed": "crediario_verificar_pedido",
                  "CompraAtualizarPrecoVenda": "compra_atualizar_preco_venda", "CompraPrecoZero": "compra_preco_zerado",
                  "VendaBloquearDescProdPromo": "venda_bloquear_desc_promo", "PessoaCPF_CNPJRequirido": "pessoa_exige_documento",
                  "VendaPrecoZero": "venda_preco_zerado", "VendaAlterarComissao": "venda_alterar_comissao",
                  "VendaAgrupaItensDuplicImp": "venda_agrupar_itens", "PreVendaAgrupaItensDuplicImp": "orcamento_agrupar_itens",
                  "PreVendaPrecoZero": "orcamento_preco_zerado", "EstoqueNegativo": "venda_sem_estoque",
                  "CrediarioAlterarParcelas": "crediario_alterar", "CrediarioBloquearLimite": "crediario_bloquear_limite",
                  "CrediarioBloquearAtraso": "crediario_bloquear_atraso", "CPPagtoDataFutura": "pagar_data_futura",
                  "DevVendaAlterarData": "devolucao_alterar_data", "DevVendaAtualizarData": "devolucao_atualizar_data",
                  "VendaExibeAvisoCliCon": "venda_aviso_cliente_concluir", "VendaExibeAvisoCliImp": "venda_aviso_cliente_imprimir",
                  "PreVendaExibeAvisoCliImp": "orcamento_aviso_cliente_imprimir"}
_CONFIGS_NUMERO = {"CrediarioJuro": "juros_padrao", "CrediarioAtrasoMax": "crediario_atraso_max", "CrediarioParcelas": "crediario_parcelas",
                   "CrediarioPrazoInicial": "crediario_prazo_inicial", "CrediarioIntervalo": "crediario_intervalo", "DecDescto": "casas_desconto",
                   "DecPrecoVenda": "casas_preco", "DecPrecoCusto": "casas_custo", "DesctoMax": "venda_desconto_maximo"}
_CONFIGS_TEXTO = {"VendaTitulo": "venda_titulo", "PreVendaTitulo": "orcamento_titulo", "VendaRodape": "venda_rodape", "VendaRodapeBobina": "venda_rodape_bobina",
                  "PreVendaRodape": "orcamento_rodape", "PreVendaRodapeBobina": "orcamento_rodape_bobina"}

# escolha gravada por número no original -> valor daqui
_CONFIGS_ESCOLHA = {"TipoMarkup": ("markup_tipo", {"1": "percentual", "2": "multiplicador"}),
                    "TipoCalcAlteracaoPrecoCusto": ("markup_ao_mudar_custo", {"0": "perguntar", "1": "preco", "2": "markup"})}


_DO_REGISTRO = {"RegNome", "RegNomeUsual", "RegCPF_CNPJ", "RegIE", "RegTelefone", "RegEmail", "RegLogradouro", "RegNumImovel", "RegCompEndereco",
                "RegBairro", "RegCEP", "RegLocalidade", "RegUF"}


def _empresa_do_registro(con, r: dict) -> bool:
    """Dados que a loja preencheu ao registrar o original. Só entram no que ainda está em branco aqui."""
    from opensac_core import primeiros_passos
    from opensac_core.codigos import UFS
    uf = next((s for s, nome, _i in UFS if r.get("RegUF", "").casefold() in (s.casefold(), nome.casefold())), r.get("RegUF", ""))
    rua = ", ".join(x for x in (r.get("RegLogradouro"), r.get("RegNumImovel"), r.get("RegCompEndereco"), r.get("RegBairro"),
                                r.get("RegCEP") and "CEP " + r["RegCEP"]) if x)
    novos = {"empresa_nome": r.get("RegNomeUsual") or r.get("RegNome"), "empresa_documento": r.get("RegCPF_CNPJ"), "empresa_ie": r.get("RegIE"),
             "empresa_telefone": r.get("RegTelefone"), "empresa_email": r.get("RegEmail"),
             "empresa_endereco": primeiros_passos.juntar_endereco(rua, " - ".join(x for x in (r.get("RegLocalidade"), uf) if x))}
    entram = {k: v for k, v in novos.items() if v and configuracao.obter(con, k) == configuracao.PADROES[k]}
    if entram and configuracao.interna(con, "primeiros_passos") is None:  # já preenchido, mas a pessoa ainda confere e escolhe o ramo
        configuracao.definir_interna(con, "primeiros_passos", "andando")
    for k, v in entram.items():
        configuracao.definir(con, k, v[:200])
    return bool(entram)


def importar_configuracoes(fb, con: sqlite3.Connection, log: list[str]) -> None:
    """Traz as opções de venda/crediário que o original guarda em CONFIG. Rodapé com propaganda do fabricante fica de fora.
    Opção que não está gravada lá vale o padrão de fábrica do original, que é também o daqui."""
    cur = fb.cursor()
    try:
        cur.execute("SELECT TRIM(NOME), VALOR FROM CONFIG")
        linhas = cur.fetchall()
    except Exception:  # noqa: BLE001  (banco antigo sem CONFIG: segue sem)
        return
    trazidas, registro = 0, {}
    for nome, valor in linhas:
        if nome not in _DO_REGISTRO and nome.startswith("Reg"):
            continue  # licença e chaves do original: nem lê
        valor = valor.read() if hasattr(valor, "read") else valor
        valor = (valor.decode("latin-1") if isinstance(valor, bytes) else str(valor or "")).strip()
        if nome in _DO_REGISTRO:
            registro[nome] = " ".join(valor.split())
            continue
        try:
            if nome in _CONFIGS_MARCA and valor in ("-1", "0", "1"):
                configuracao.definir(con, _CONFIGS_MARCA[nome], "0" if valor == "0" else "1")
            elif nome in _CONFIGS_ESCOLHA and valor in _CONFIGS_ESCOLHA[nome][1]:
                configuracao.definir(con, _CONFIGS_ESCOLHA[nome][0], _CONFIGS_ESCOLHA[nome][1][valor])
            elif nome in _CONFIGS_NUMERO and valor:
                configuracao.definir(con, _CONFIGS_NUMERO[nome], valor.replace(",", "."))
            elif nome in _CONFIGS_TEXTO and valor and "tecnobyte" not in valor.lower():
                configuracao.definir(con, _CONFIGS_TEXTO[nome], valor[:200])
            else:
                continue
            trazidas += 1
        except ErroNegocio:
            continue
    if _empresa_do_registro(con, registro):
        log.append("dados da empresa trazidos do cadastro do original")
    if trazidas:
        log.append(f"{trazidas} configuração(ões) de vendas/crediário trazidas do original")


def importar(origem: Path, destino: Path, vendas: bool = True, desde: str | None = None, progresso=print,
             so_cadastros: bool = False) -> dict:
    """Importa o backup do SAC para o banco OpenSAC `destino` (criado se não existir). Devolve o resumo.
    `so_cadastros`: pessoas, produtos, tabelas, promoções, contas bancárias e configurações (a exportação compara com isto)."""
    with tempfile.TemporaryDirectory() as pasta:
        fdb = _abrir_backup(Path(origem), Path(pasta))
        fb = _conectar_firebird(fdb)
        con = conectar(str(destino))
        try:
            return importar_aberto(fb, con, vendas, desde, progresso, so_cadastros)
        finally:
            with contextlib.suppress(Exception):
                fb.close()
            con.close()


def importar_aberto(fb, con, *args, **opcoes) -> dict:
    """O mesmo, com os dois bancos já abertos (as opções são as de `_importar_aberto`)."""
    from opensac_vault import fbk_puro
    try:
        return _importar_aberto(fb, con, *args, **opcoes)
    except (sqlite3.Error, LookupError, ValueError, TypeError, ArithmeticError) as e:
        if not isinstance(fb, fbk_puro.Banco) or isinstance(e, (ErroFirebird, ErroNegocio)):
            raise
        raise ErroFirebird(f"o backup abriu, mas falta parte dos dados nele: está estragado, use outra cópia ({type(e).__name__}: {str(e)[:120]})") from e


def _importar_aberto(fb, con, vendas: bool = True, desde: str | None = None, progresso=print, so_cadastros: bool = False,
                     espelho: bool = False) -> dict:
    """`espelho`: contas e orçamentos com número fixo (a ponte ao vivo atualiza por ele)."""
    log: list[str] = []
    progresso("pessoas...")
    vazio = con.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0] == 0
    clientes, vendedores = importar_pessoas(fb, con, log)
    if vazio:  # banco novo: os códigos ficam iguais aos do original
        codigos = dict(_linhas(fb.cursor(), "SELECT ID, CODIGO FROM PESSOA"))
        if usar_codigos_do_original(con, codigos, log):
            clientes, vendedores = _mapas_de_papel(con)
    vincular_vendedores(fb, con, clientes, vendedores)
    progresso("produtos...")
    produtos = importar_produtos(fb, con, log)
    importar_vinculos(fb.cursor(), con, produtos, vendedores)
    importar_tabelas_preco(fb, con, produtos)
    n = 0
    if vendas:
        progresso("vendas...")
        n = importar_vendas(fb, con, clientes, vendedores, produtos, desde, progresso, espelho=espelho)
    progresso("bancário, cartões, cheques, perdas/consumo/doações...")
    extras = importar_extras(fb, con, clientes, produtos, log, so_cadastros, espelho)
    importar_configuracoes(fb, con, log)
    if vendas and not espelho:
        pacote_sac.importar(fb.cursor(), con, log)  # o que só existe aqui (listas, embalagens, histórico, de que caixa é cada venda)
    guardar_marca(con, fb, vendas, desde)  # a exportação confere se o backup de lá é este mesmo
    con.execute("ANALYZE")
    return {"clientes": len(clientes), "vendedores": len(vendedores), "produtos": len(produtos), "vendas": n, **extras, "avisos": log}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("backup")
    ap.add_argument("destino")
    ap.add_argument("--sem-vendas", action="store_true")
    ap.add_argument("--desde", help="só vendas a partir desta data (AAAA-MM-DD)")
    a = ap.parse_args()
    if Path(a.destino).exists():
        raise SystemExit(f"o destino já existe, não será sobrescrito: {a.destino}")
    r = importar(Path(a.backup), Path(a.destino), vendas=not a.sem_vendas, desde=a.desde)
    print({k: v for k, v in r.items() if k != "avisos"})
    for aviso in r["avisos"][:30]:
        print(" aviso:", aviso)


if __name__ == "__main__":
    main()
