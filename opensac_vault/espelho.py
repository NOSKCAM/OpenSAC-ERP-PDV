"""Ponte de leitura com o Tecnobyte em uso: mantém uma cópia do banco dele, atualizada aos poucos, para o app consultar.

- No Tecnobyte só se LÊ: a transação é aberta como "somente leitura" e o próprio Firebird recusa qualquer gravação.
- A cópia é um arquivo à parte (nunca o banco do OpenSAC). Se ela se perder, é só fazer outra.
- A primeira cópia traz tudo. Depois, a cada volta, compara somas por bloco de registros e traz só o bloco que mudou
  (venda nova, alterada, cancelada, conta recebida, estoque, preço, cadastro).
- Cada volta é gravada de uma vez: quem consulta vê a cópia de antes ou a de depois, nunca pela metade.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

from opensac_core.db import _indices, conectar
from opensac_vault import importar_sac as sac
from opensac_vault import so_daqui
from opensac_vault.importar_movimentos import (
    _contas_a_pagar,
    _orcamentos,
    importar_movimentos,
    importar_promocoes,
    importar_vinculos,
)
from opensac_vault.sac_comum import TIPOS_PRODUTO

BLOCO = 250            # registros por bloco comparado
VENDAS_RECENTES = 5000  # na volta rápida confere só as últimas; a conferência geral olha todas
_DIAS = "DATE '2000-01-01'"
# tabela -> (coluna que forma o bloco, colunas trazidas para cá)
_VENDAS = {
    "VENDA": ("ID", ("SITUACAO", "VENDEDOR_ID", "DATAEMISSAO", "VALORFRETE", "VALORSEGURO", "VALORDESPESAS", "TABELAPRECO_ID", "OBS")),
    "VENDAITEM": ("VENDA_ID", ("VENDA_ID", "QTD", "PRECOVENDA", "PRECOCUSTO", "PERCDESCTO", "PRODUTO_ID", "PERCCOMISSAO")),
    "PAGTOVENDA": ("VENDA_ID", ("VENDA_ID", "VALOR", "PAGTO_ID")),
    "VENDACLIENTE": ("VENDA_ID", ("VENDA_ID", "CLIENTE_ID")),
}
_CONTAS = {"CRP": ("ID", ("SENTIDO", "TIPO", "PESSOA_ID", "VALOR", "PERCJURO", "VALORDESCTO", "CAPITALPAGO", "JUROPAGO", "DATABAIXA", "DATAVENCTO",
                          "DATAEMISSAO", "OBS", "NUMDOCTO", "NUMPARCELA", "VENDA_ID", "COMPRA_ID", "ORIGEM_ID", "PAGTO_ID"))}
_AJUSTES = {"AJUSTEESTOQUE": ("ID", ("PRODUTO_ID", "DATAEMISSAO", "QTD", "OBS"))}
# o que muda pouco: a impressão digital olha todas as colunas; se mudar, a parte inteira é refeita (são tabelas pequenas)
_PARTES = {
    "movimentos": ("COMPRA", "COMPRAITEM", "COMPRAPAGTO", "COMPRATRANSP", "COMPRATRANSPPAGTO", "DEVVENDA", "DEVVENDAITEM", "INVENTARIO",
                   "INVENTARIOITEM", "CONFMERCADORIA", "CONFMERCADORIAITEM"),
    "orcamentos": ("PREVENDA", "PREVENDAITEM"),
    "bancario": ("CONTABANCO", "MOVBANCO", "BANCO", "AGENCIABANCO", "CHAVEPIX"),
    "cheques": ("CHEQUERECEBIDO",),
    "perdas": ("OUTRASAIDA", "OUTRASAIDAITEM", "PERDA"),
    "bandeiras": ("BANDCARTAO", "PLANOCARTAO", "INSTITUICAOPAGTO", "OPERCARTAO"),
    "precos": ("TABELAPRECO", "TABELAPRECOPROD", "PROMOCAO"),
    "vinculos_produto": ("PRODUTOVENDEDOR",),
    "usuarios": ("USUARIO",),
    "configuracoes": ("CONFIG",),
}
# mudança que está em outra tabela e só se vê perguntando à parte
_TAMBEM = {"bancario": ("SELECT COUNT(*), SUM(CAST(MOVBANCO_ID AS DOUBLE PRECISION) * (1 + MOD(ID, 97))) FROM PAGTO WHERE MOVBANCO_ID > 0",)}
_LOCALIDADES = ("SELECT SUM(MOD(HASH(L.NOME), 1000003)), SUM(L.UF_ID), SUM(MOD(HASH(U.SIGLA), 1000003)) "
                "FROM PESSOA P JOIN LOCALIDADE L ON L.ID = P.LOCALIDADE_ID JOIN UF U ON U.ID = L.UF_ID")
_QUEM_USA = {
    "vendedores": ("SELECT DISTINCT VENDEDOR_ID FROM VENDA WHERE ID >= {desde}", "SELECT DISTINCT VENDEDOR_ID FROM PREVENDA"),
    "clientes": ("SELECT DISTINCT CLIENTE_ID FROM VENDACLIENTE WHERE VENDA_ID >= {desde}", "SELECT DISTINCT CLIENTE_ID FROM PREVENDA",
                 "SELECT DISTINCT PESSOA_ID FROM CRP WHERE DATABAIXA IS NULL AND SENTIDO = 1 AND TIPO <> 3"),
    "fornecedores": ("SELECT DISTINCT FORNECEDOR_ID FROM COMPRA",),
}
_FICHA_PESSOA = ("PESSOA", "PESSOATELEFONE", "PESSOAINTERNET", "PESSOACONTATO", "PESSOAREF", "PESSOAFISICA", "PESSOACLIENTE", "GRUPOPESSOA", "PROFISSAO")
_PAPEIS = ("clientes", "vendedores", "fornecedores", "transportadores")
_FICHA_PRODUTO = ("FABRICANTE", "GRUPOPRODUTO", "ORIGEMPRODUTO")  # nomes que aparecem em qualquer produto


class CodigoTrocado(Exception):
    """Mudaram o código de uma pessoa lá: é preciso fazer outra cópia."""


class _Banco(sqlite3.Connection):
    """As funções da importação gravam por partes; com `junto` a volta inteira vira uma gravação só (`gravar`)."""
    junto = False
    dona = False  # mão dupla: é o próprio banco da loja, que tem informações que o Tecnobyte não guarda
    mesmo_numero = True  # vendas, contas, compras, banco...: o mesmo número de lá

    def commit(self) -> None:
        if not self.junto:
            super().commit()

    def __enter__(self):
        return self if self.junto else super().__enter__()

    def __exit__(self, *erro):
        return False if self.junto else super().__exit__(*erro)

    def gravar(self) -> None:
        super().commit()


def abrir_copia(arquivo: str | Path) -> _Banco:
    con = conectar(str(arquivo), _Banco)
    con.gravar()
    con.execute("PRAGMA foreign_keys = OFF")  # é cópia: a ligação entre os registros já vem certa do original
    con.execute("CREATE TABLE IF NOT EXISTS espelho_marcas (tabela TEXT NOT NULL, bloco INTEGER NOT NULL, marca TEXT NOT NULL, "
                "PRIMARY KEY (tabela, bloco)) WITHOUT ROWID")
    con.execute("CREATE TABLE IF NOT EXISTS espelho_usuarios (nome TEXT NOT NULL, ativo INTEGER NOT NULL)")
    con.gravar()
    return con


# ---------- comparação ----------
def _somas(cur, tabela: str, coluna: str, colunas, desde: int) -> dict[int, str]:
    cur.execute(f"SELECT {coluna} / {BLOCO}, {_somas_de_tudo(cur, tabela, colunas)} FROM {tabela} WHERE {coluna} >= {int(desde)} GROUP BY 1")
    return {int(r[0]): _marca(r[1:]) for r in cur.fetchall()}


def _blocos_mudados(cur, con, tabelas: dict, desde: int) -> set[int]:
    """Compara com a última volta, guarda as somas novas e devolve os blocos diferentes (inclui os que sumiram)."""
    mudados: set[int] = set()
    for tabela, (coluna, colunas) in tabelas.items():
        agora = _somas(cur, tabela, coluna, colunas, desde)
        antes = dict(con.execute("SELECT bloco, marca FROM espelho_marcas WHERE tabela = ? AND bloco >= ?", (tabela, desde // BLOCO)).fetchall())
        diferentes = {b for b in agora.keys() | antes.keys() if agora.get(b) != antes.get(b)}
        con.executemany("DELETE FROM espelho_marcas WHERE tabela = ? AND bloco = ?", [(tabela, b) for b in diferentes])
        con.executemany("INSERT INTO espelho_marcas VALUES (?,?,?)", [(tabela, b, agora[b]) for b in diferentes if b in agora])
        mudados |= diferentes
    return mudados


def _mudou(con, tabela: str, marca: str, bloco: int = 0) -> bool:
    r = con.execute("SELECT marca FROM espelho_marcas WHERE tabela = ? AND bloco = ?", (tabela, bloco)).fetchone()
    if r and r[0] == marca:
        return False
    con.execute("INSERT OR REPLACE INTO espelho_marcas VALUES (?,?,?)", (tabela, bloco, marca))
    return True


_COLUNAS: dict[str, list[tuple[str, int]]] = {}  # tabela -> [(coluna gravada, tipo)]: o desenho do banco, lido uma vez por programa aberto


def _somas_de_tudo(cur, tabela: str, so: tuple | None = None) -> str:
    """Somas que mudam quando qualquer coluna gravada (ou só as de `so`) muda. Cada linha pesa diferente: trocar um valor entre duas também aparece."""
    if not _COLUNAS:
        cur.execute("SELECT TRIM(R.RDB$RELATION_NAME), TRIM(R.RDB$FIELD_NAME), F.RDB$FIELD_TYPE FROM RDB$RELATION_FIELDS R JOIN RDB$FIELDS F "
                    "ON F.RDB$FIELD_NAME = R.RDB$FIELD_SOURCE WHERE R.RDB$SYSTEM_FLAG = 0 AND F.RDB$COMPUTED_BLR IS NULL "
                    "ORDER BY 1, R.RDB$FIELD_POSITION")
        for t, coluna, tipo in cur.fetchall():
            _COLUNAS.setdefault(t, []).append((coluna, tipo))
    colunas = _COLUNAS.get(tabela, ())
    chave = "ID" if any(c == "ID" for c, _t in colunas) else next((c for c, t in colunas if t in (7, 8, 16)), "0")  # as de detalhe não têm ID
    peso = f"(1 + MOD({chave}, 97))"
    somas = ["COUNT(*)", f"MAX({chave})"]
    for c, tipo in colunas:
        if so and c not in so:
            continue
        if tipo in (12, 35):    # data; data e hora
            somas.append(f"COUNT({c}), SUM(CAST({c} - {_DIAS if tipo == 12 else "TIMESTAMP '2000-01-01'"} AS DOUBLE PRECISION) * {peso})")
        elif tipo == 13:        # hora
            somas.append(f"SUM(CAST({c} - TIME '00:00' AS DOUBLE PRECISION) * {peso})")
        elif tipo in (14, 37, 261):  # texto, curto ou longo
            somas.append(f"SUM(CAST(MOD(HASH({c}), 1000003) AS DOUBLE PRECISION) * {peso})")
        else:
            somas.append(f"COUNT({c}), SUM(CAST({c} AS DOUBLE PRECISION) * {peso})")
    return ", ".join(somas)


def _marca(linha) -> str:
    return "|".join(f"{v:.12g}" if isinstance(v, float) else str(v) for v in linha)


def _digital(cur, tabelas, tambem=()) -> str:
    marcas = []
    for t in tabelas:
        somas = _somas_de_tudo(cur, t)
        if t in _COLUNAS:  # bancos de versões antigas do original não têm todas
            cur.execute(f"SELECT {somas} FROM {t}")
            marcas.append(_marca(cur.fetchone()))
    for sql in tambem:
        cur.execute(sql)
        marcas.append(_marca(cur.fetchone()))
    return hashlib.md5("\n".join(marcas).encode(), usedforsecurity=False).hexdigest()


def _partes_mudadas(cur, con) -> set[str]:
    return {parte for parte, tabelas in _PARTES.items() if _mudou(con, parte, _digital(cur, tabelas, _TAMBEM.get(parte, ())))}


def _linhas_mexidas(cur, con, nome: str, tabela: str, *onde: str) -> dict[int, tuple]:
    """Compara linha por linha as que obedecem a uma das condições. Devolve {número: linha de agora (None = sumiu)}."""
    _somas_de_tudo(cur, tabela)
    colunas = ", ".join(c for c, _t in _COLUNAS[tabela])
    agora: dict[int, tuple] = {}
    for condicao in onde:
        cur.execute(f"SELECT ID, {colunas} FROM {tabela} WHERE {condicao}")
        agora.update((r[0], tuple(r)) for r in cur.fetchall())
    marcas = {i: _marca(r) for i, r in agora.items()}
    antes = dict(con.execute("SELECT bloco, marca FROM espelho_marcas WHERE tabela = ?", (nome,)).fetchall())
    mudadas = {i for i in marcas.keys() | antes.keys() if marcas.get(i) != antes.get(i)}
    con.executemany("DELETE FROM espelho_marcas WHERE tabela = ? AND bloco = ?", [(nome, i) for i in mudadas])
    con.executemany("INSERT INTO espelho_marcas VALUES (?,?,?)", [(nome, i, marcas[i]) for i in mudadas if i in marcas])
    return {i: agora.get(i) for i in mudadas}


def _ultimas(cur, tabela: str, quantas: int) -> str:
    cur.execute(f"SELECT GEN_ID(SQ_{tabela}_ID, 0) FROM RDB$DATABASE")
    return f"ID > {int(cur.fetchone()[0] or 0) - quantas}"


def _contas_mexidas(cur, con) -> set[int]:
    """Sem somar todas: olha as em aberto, as novas e as pagas nos últimos dias. Recebida, estornada, alterada ou apagada, aparece aqui."""
    return {i // BLOCO for i in _linhas_mexidas(cur, con, "conta", "CRP", "DATABAIXA IS NULL", _ultimas(cur, "CRP", 500), "DATABAIXA >= CURRENT_DATE - 3")}


def _pagamentos_mexidos(cur, con) -> tuple[set[int], set[int]]:
    """Forma, comprovante ou plano trocado num pagamento recente: (blocos de vendas, blocos de contas) que ele paga."""
    vendas: set[int] = set()
    contas: set[int] = set()
    ids = sorted(_linhas_mexidas(cur, con, "pagto", "PAGTO", _ultimas(cur, "PAGTO", 500)))
    for k in range(0, len(ids), 200):
        lista = ", ".join(str(int(i)) for i in ids[k:k + 200])
        cur.execute(f"SELECT DISTINCT VENDA_ID FROM PAGTOVENDA WHERE PAGTO_ID IN ({lista})")
        vendas |= {r[0] // BLOCO for r in cur.fetchall()}
        cur.execute(f"SELECT DISTINCT CRP_ID FROM PAGTOCRP WHERE PAGTO_ID IN ({lista})")
        contas |= {r[0] // BLOCO for r in cur.fetchall()}
    posicao = 1 + [c for c, _t in _COLUNAS["PAGTOCRP"]].index("CRP_ID") if "PAGTOCRP" in _COLUNAS else 0
    velhas = dict(con.execute("SELECT bloco, marca FROM espelho_marcas WHERE tabela = 'pagtocrp'").fetchall())
    for i, linha in _linhas_mexidas(cur, con, "pagtocrp", "PAGTOCRP", _ultimas(cur, "PAGTOCRP", 500)).items():
        contas |= {int(crp) // BLOCO for crp in (linha and linha[posicao], i in velhas and velhas[i].split("|")[posicao]) if crp}
    return vendas, contas


def _papel_faltando(cur, con, desde: int) -> bool:
    """Alguém que não era vendedor, cliente ou fornecedor passou a ser usado como tal: a ficha precisa ser relida."""
    def mapa(tabela):
        return {r[0] for r in con.execute(f"SELECT p.sac_id FROM {tabela} t JOIN pessoas p ON p.id = t.pessoa_id WHERE p.sac_id IS NOT NULL")}
    for tabela, consultas in _QUEM_USA.items():
        tem = mapa(tabela)
        for sql in consultas:
            cur.execute(sql.format(desde=int(desde)))
            if any(r[0] is not None and r[0] not in tem for r in cur.fetchall()):
                return True
    return False


def _faixas(blocos: set[int]) -> list[tuple[int, int]]:
    """Blocos vizinhos viram uma faixa só: {4, 5, 9} -> [(1000, 1499), (2250, 2499)]."""
    faixas: list[tuple[int, int]] = []
    for b in sorted(blocos):
        if faixas and faixas[-1][1] == b * BLOCO - 1:
            faixas[-1] = (faixas[-1][0], (b + 1) * BLOCO - 1)
        else:
            faixas.append((b * BLOCO, (b + 1) * BLOCO - 1))
    return faixas


def _resumo(dados) -> str:
    return hashlib.md5(json.dumps(dados, sort_keys=True, default=str).encode(), usedforsecurity=False).hexdigest()


# ---------- cadastros ----------
def _pessoas(fb, con, log: list[str], so_marcar: bool = False, tudo: bool = True) -> int:
    cur, n = fb.cursor(), 0
    if not _mudou(con, "fichas de pessoa", _digital(cur, _FICHA_PESSOA, (_LOCALIDADES,))) and not tudo and not so_marcar:
        return 0
    aqui = dict(con.execute("SELECT sac_id, id FROM pessoas WHERE sac_id IS NOT NULL").fetchall())
    codigos = dict(sac._linhas(cur, "SELECT ID, CODIGO FROM PESSOA"))
    fichas = sac.ler_pessoas(cur)
    antes = dict(con.execute("SELECT bloco, marca FROM espelho_marcas WHERE tabela = 'codigo'").fetchall())
    if con.dona:  # cadastrada aqui (mão dupla) e ainda sem marca: o código dela é o número que já tem nas telas
        for papel in _PAPEIS:
            for sid, numero in con.execute(f"SELECT p.sac_id, x.id FROM {papel} x JOIN pessoas p ON p.id = x.pessoa_id WHERE p.sac_id IS NOT NULL"):
                antes.setdefault(sid, str(numero))
    trocados = [p for p, c in codigos.items() if _mudou(con, "codigo", str(c), p) and p in aqui and antes.get(p, str(c)) != str(c) and not so_marcar]
    if trocados:  # o código é o número da pessoa em todas as telas daqui: refaz a cópia inteira
        raise CodigoTrocado
    for pid, dados in fichas:
        if not _mudou(con, "pessoa", _resumo(dados), pid) or so_marcar:
            continue
        novo = pid not in aqui
        codigo = codigos.get(pid)
        livre = codigo and not con.execute("SELECT 1 FROM pessoas WHERE id = ?", (codigo,)).fetchone()
        aqui[pid] = sac.gravar_pessoa(con, pid, {**dados, "id": codigo} if novo and livre else dados, log, aqui.get(pid))
        con.execute("UPDATE pessoas SET sac_id = ? WHERE id = ?", (pid, aqui[pid]))
        n += 1
    sumidas = aqui.keys() - {pid for pid, _ in fichas}
    for p in sumidas:  # lá só deixa apagar quem não tem venda nem conta
        for tabela in (*_PAPEIS, "pessoa_telefones", "pessoa_internet", "pessoa_contatos", "pessoa_referencias"):
            con.execute(f"DELETE FROM {tabela} WHERE pessoa_id = ?", (aqui[p],))
        con.execute("DELETE FROM pessoas WHERE id = ?", (aqui[p],))
        con.execute("DELETE FROM espelho_marcas WHERE tabela IN ('pessoa', 'codigo') AND bloco = ?", (p,))
        n += 1
    sac.importar_localidades(cur, con)
    sac.importar_grupos(cur, con, limpar=True)
    vinculos = list(sac._linhas(cur, "SELECT PESSOA_ID, VENDEDOR_ID FROM PESSOACLIENTE WHERE VENDEDOR_ID IS NOT NULL ORDER BY 1"))
    if _mudou(con, "vinculos", _resumo([list(v) for v in vinculos])) or n:
        con.execute("UPDATE clientes SET vendedor_vinculado = NULL")
        con.execute("UPDATE pessoas SET vendedor_vinculado = NULL")
        sac.vincular_vendedores(fb, con, *sac._mapas_de_papel(con))
    return n


def _ler_produtos_mudados(cur, con, log: list[str]) -> tuple[list, list[tuple[int, int]]]:
    """Só os blocos em que algum produto mudou (uma venda mexe no estoque de poucos)."""
    faixas = _faixas(_blocos_mudados(cur, con, {"PRODUTO": ("ID", None)}, 0))
    lidos: list = []
    for a, b in faixas:
        outros = con.execute("SELECT sac_id, codigo, codigo_barras FROM produtos WHERE sac_id NOT BETWEEN ? AND ?", (a, b)).fetchall()
        lidos += sac.ler_produtos(cur, log, (a, b), {r[1] for r in outros if r[0] < a}, {r[2] for r in outros if r[0] < a and r[2]})
    return lidos, faixas


def _produtos(fb, con, log: list[str], so_marcar: bool = False, tudo: bool = True) -> int:
    cur, n = fb.cursor(), 0
    aqui = dict(con.execute("SELECT sac_id, id FROM produtos WHERE sac_id IS NOT NULL").fetchall())
    nomes = _mudou(con, "nomes de produto", _digital(cur, _FICHA_PRODUTO))
    if tudo or nomes or so_marcar:
        _blocos_mudados(cur, con, {"PRODUTO": ("ID", None)}, 0)
        lidos = sac.ler_produtos(cur, log)
    else:
        lidos, faixas = _ler_produtos_mudados(cur, con, log)
        aqui = {p: i for p, i in aqui.items() if any(a <= p <= b for a, b in faixas)}
    if nomes and not so_marcar:
        con.execute("DELETE FROM classificacoes WHERE tipo IN ('fabricante', 'grupo')")
        sac.importar_classificacoes(cur, con)
    for pid, dados in lidos:
        if not _mudou(con, "produto", _resumo(dados), pid) or so_marcar:
            continue
        n += 1
        if pid in aqui:
            if not dados["servico"]:  # a tela dele não desmarca serviço: o que foi marcado aqui fica
                del dados["servico"]
            if "tipo" not in dados:  # voltou a comum lá: só apaga o tipo que é dele, não o que foi escolhido entre os nossos
                con.execute(f"UPDATE produtos SET tipo = NULL WHERE id = ? AND tipo IN ({', '.join('?' * len(TIPOS_PRODUTO))})",
                            (aqui[pid], *TIPOS_PRODUTO.values()))
            con.execute(f"UPDATE OR IGNORE produtos SET {', '.join(f'{c} = ?' for c in dados)} WHERE id = ?", [*dados.values(), aqui[pid]])
        else:
            con.execute(f"INSERT OR IGNORE INTO produtos ({', '.join(dados)}, sac_id) VALUES ({', '.join('?' * (len(dados) + 1))})",
                        [*dados.values(), pid])
    # o que é parte do produto sai junto (embalagens, vínculos...)
    soltas = [(t, r[3]) for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
              for r in con.execute(f"PRAGMA foreign_key_list({t})").fetchall() if r[2] == "produtos" and r[6] == "CASCADE"]
    for p in aqui.keys() - {p for p, _ in lidos}:  # apagado lá (só deixa quando nada usa) ou com o código repetido
        for tabela, coluna in soltas:
            con.execute(f"DELETE FROM {tabela} WHERE {coluna} = ?", (aqui[p],))
        con.execute("UPDATE itens_lista SET produto_id = NULL WHERE produto_id = ?", (aqui[p],))
        con.execute("DELETE FROM produtos WHERE id = ?", (aqui[p],))
        con.execute("DELETE FROM espelho_marcas WHERE tabela = 'produto' AND bloco = ?", (p,))
        n += 1
    return n


# ---------- vendas e contas ----------
def _itens_devolvidos(con, faixas) -> list[tuple]:
    """O que as vendas com devolução têm agora (e as que têm devolução ou conferência, mas sumiram)."""
    return [tuple(r) for f in faixas for r in con.execute(
        "SELECT d.v, v.id, i.produto_id, i.quantidade, i.preco_unitario, i.desconto FROM (SELECT venda_id v FROM devolucoes WHERE venda_id BETWEEN ?1 AND ?2 "
        "UNION SELECT venda_id FROM devolucoes_abertas WHERE venda_id BETWEEN ?1 AND ?2 UNION SELECT venda_id FROM conferencias WHERE venda_id BETWEEN ?1 AND ?2) d "
        "LEFT JOIN vendas v ON v.id = d.v LEFT JOIN itens_venda i ON i.venda_id = d.v ORDER BY 1, 3, 4, 5, 6", f)]


def _refazer_vendas(fb, con, faixas, mapas) -> int:
    clientes, vendedores, produtos = mapas
    n = 0
    for a, b in faixas:
        if con.dona:
            so_daqui.guardar_vendas(con, a, b)
        for tabela in ("itens_venda", "pagamentos_venda", "dados_cartao", "recebiveis_cartao"):
            con.execute(f"DELETE FROM {tabela} WHERE venda_id BETWEEN ? AND ?", (a, b))
        con.execute("DELETE FROM vendas WHERE id BETWEEN ? AND ?", (a, b))
        n += sac.importar_vendas(fb, con, clientes, vendedores, produtos, None, lambda *_: None, (a, b), espelho=True)
    return n


def _refazer_contas(cur, con, faixas, clientes) -> None:
    compras = dict(con.execute("SELECT sac_id, id FROM compras WHERE sac_id IS NOT NULL").fetchall())
    for a, b in faixas:
        if con.dona:
            so_daqui.guardar(con, "titulos", "id BETWEEN ? AND ?", (a, b))
        con.execute("DELETE FROM titulos WHERE id BETWEEN ? AND ?", (a, b))
        sac.importar_contas_a_receber(cur, con, clientes, (a, b), espelho=True)
        _contas_a_pagar(cur, con, compras, (a, b), espelho=True)
        sac._formas_de_recebimento(cur, con, (a, b))


def _vendas_dos_cartoes(cur, con, faixas) -> set[int]:
    """Repasse da maquininha recebido: a venda dele também precisa ser relida."""
    vendas: set[int] = set()
    for a, b in faixas:
        cur.execute("SELECT PV.VENDA_ID, MAX(IIF(C.TIPO = 3, 1, 0)) FROM CRP C JOIN PAGTOVENDA PV ON PV.PAGTO_ID = C.PAGTO_ID "
                    f"WHERE C.ID BETWEEN {a} AND {b} GROUP BY 1")
        vendas |= {v // BLOCO for v, cartao in cur.fetchall() if cartao or
                   con.execute("SELECT 1 FROM recebiveis_cartao WHERE venda_id = ? LIMIT 1", (v,)).fetchone()}
    return vendas


# ---------- o que muda pouco ----------
_LIMPAR = {
    "movimentos": ("compras", "itens_compra", "pagamentos_compra", "compra_transportes", "pagamentos_transporte", "devolucoes",
                   "itens_devolucao", "devolucoes_abertas", "itens_conferencia", "conferencias", "inventarios", "itens_inventario"),
    "bancario": ("movimentos_cancelados", "contas_bancarias", "movimentos_bancarios", "caixas", "caixa_movimentos"),
    "cheques": ("cheques",),
    "perdas": ("itens_baixa", "baixas_estoque"),
    "precos": ("promocoes", "precos_tabela"),
}


def _usuarios(cur, con) -> None:
    """Os usuários de lá, só para mostrar (sem a senha): quem ainda não tem acesso aqui aparece na tela Usuários."""
    con.execute("DELETE FROM espelho_usuarios")
    cur.execute("SELECT NOME, ATIVO FROM USUARIO ORDER BY NOME")
    con.executemany("INSERT INTO espelho_usuarios VALUES (?,?)", [(str(n).strip(), int(a == 1)) for n, a in cur.fetchall() if n and str(n).strip()])


_USAM_NOME = {"bandeiras_cartao": ("bandeira_id", ("vendas", "pagamentos_venda", "recebiveis_cartao")),
              "administradoras_cartao": ("administradora_id", ("dados_cartao",))}


def _nomes_trocados(cur, con, tabela: str, sql: str) -> None:
    """Bandeira ou operadora que mudou de nome lá: muda aqui também (as vendas apontam para ela). A que sumiu sai, se ninguém usa."""
    la = [n for n, in dict.fromkeys((sac._texto(r[0]),) for r in sac._linhas(cur, sql)) if n]
    aqui = dict(con.execute(f"SELECT nome, id FROM {tabela}").fetchall())
    sairam, entraram = [n for n in aqui if n not in la], [n for n in la if n not in aqui]
    if len(sairam) == len(entraram) == 1:
        con.execute(f"UPDATE {tabela} SET nome = ? WHERE id = ?", (entraram[0], aqui[sairam[0]]))
        return
    coluna, usam = _USAM_NOME[tabela]
    livre = " AND ".join(f"id NOT IN (SELECT {coluna} FROM {t} WHERE {coluna} IS NOT NULL)" for t in usam)
    if not (con.dona and tabela == "administradoras_cartao"):  # na mão dupla, a criada aqui que ainda não tem plano lá continua
        con.executemany(f"DELETE FROM {tabela} WHERE nome = ? AND {livre}", [(n,) for n in sairam])


def _refazer_partes(fb, con, partes: set[str], mapas, log: list[str]) -> None:
    cur = fb.cursor()
    clientes, vendedores, produtos = mapas
    for parte in partes:
        for tabela in _LIMPAR.get(parte, ()):
            if con.dona:
                if tabela in ("caixas", "caixa_movimentos"):
                    continue
                if tabela in so_daqui.TABELAS:
                    so_daqui.guardar(con, tabela)
            con.execute(f"DELETE FROM {tabela}")
    if "precos" in partes:
        con.execute("UPDATE produtos SET preco_promocao = 0, promocao_inicio = NULL, promocao_fim = NULL WHERE preco_promocao <> 0")
        con.execute("DELETE FROM tabelas_preco")
        sac.importar_tabelas_preco(fb, con, produtos)
        importar_promocoes(cur, con, produtos)
    if "bandeiras" in partes:
        daqui = []
        if con.dona:  # bandeira sem plano lá: a taxa cadastrada aqui continua valendo
            com_plano = {sac._texto(r[0]) for r in sac._linhas(cur, "SELECT DISTINCT B.NOME FROM PLANOCARTAO P JOIN BANDCARTAO B ON B.ID = P.BANDCARTAO_ID WHERE P.ATIVO = 1")}
            daqui = [tuple(r) for r in con.execute("SELECT taxa_debito, taxa_credito, dias_debito, dias_credito, nome FROM bandeiras_cartao") if r[4] not in com_plano]
        con.execute("UPDATE bandeiras_cartao SET taxa_debito = 0, taxa_credito = 0")
        op = sac.tabela_operadora(cur)
        _nomes_trocados(cur, con, "bandeiras_cartao", "SELECT NOME FROM BANDCARTAO")
        _nomes_trocados(cur, con, "administradoras_cartao",
                        f"SELECT COALESCE(NULLIF(TRIM(NOMEUSUAL), ''), NOME) FROM {op} WHERE ID IN (SELECT {op}_ID FROM PLANOCARTAO)")
        sac._bandeiras(cur, con)
        con.executemany("UPDATE bandeiras_cartao SET taxa_debito = ?, taxa_credito = ?, dias_debito = ?, dias_credito = ? WHERE nome = ?", daqui)
    if "perdas" in partes:
        sac._perdas(cur, con, produtos)
    if "movimentos" in partes:
        importar_movimentos(fb, con, clientes, produtos, log, espelho=True)
    if "orcamentos" in partes:
        velhos = "(SELECT id FROM vendas WHERE prevenda_sac_id IS NOT NULL)"
        if con.dona:
            so_daqui.guardar(con, "vendas", "prevenda_sac_id IS NOT NULL")
            so_daqui.guardar(con, "itens_venda", f"venda_id IN {velhos}")
        con.execute(f"DELETE FROM itens_venda WHERE venda_id IN {velhos}")
        con.execute("DELETE FROM vendas WHERE prevenda_sac_id IS NOT NULL")
        _orcamentos(cur, con, clientes, produtos, espelho=True)
    if "bancario" in partes:
        sac._bancario(cur, con)
        sac._ligar_banco_as_contas(cur, con)
    if "cheques" in partes:
        sac._cheques(cur, con)
    if "vinculos_produto" in partes and "PRODUTOVENDEDOR" in _COLUNAS:
        con.execute("DELETE FROM produto_vendedores")
        importar_vinculos(cur, con, produtos, vendedores)
    if "usuarios" in partes:
        _usuarios(cur, con)


def _ajustes(cur, con, produtos, tudo: bool) -> int:
    """Alteração manual de estoque: relê os blocos em que entrou, mudou ou saiu alguma."""
    cur.execute("SELECT GEN_ID(SQ_AJUSTEESTOQUE_ID, 0) FROM RDB$DATABASE")
    desde = 0 if tudo else max(0, (cur.fetchone()[0] or 0) - 1000) // BLOCO * BLOCO
    faixas = _faixas(_blocos_mudados(cur, con, _AJUSTES, desde))
    for a, b in faixas:
        if con.dona:
            so_daqui.guardar(con, "ajustes_estoque", "sac_id BETWEEN ? AND ?", (a, b))
        con.execute("DELETE FROM ajustes_estoque WHERE sac_id BETWEEN ? AND ?", (a, b))
        sac._ajustes(cur, con, produtos, faixa=(a, b))
    return len(faixas)


# ---------- as duas voltas ----------
def primeira_copia(fb, destino: str | Path, progresso=print, ao_fim=None) -> dict:
    """Traz tudo para um arquivo novo. Demora (é o banco inteiro), mas é uma vez só. `ao_fim(con)`: último passo antes de gravar."""
    con = abrir_copia(destino)
    # arquivo novo e descartável (se parar no meio, é apagado): grava direto, sem o diário, que dobraria o trabalho do disco
    con.execute("PRAGMA journal_mode = OFF")
    con.execute("PRAGMA synchronous = OFF")
    for (indice,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'itens_venda' AND sql IS NOT NULL").fetchall():
        con.execute(f"DROP INDEX {indice}")  # um milhão de itens: criar o índice de uma vez, no fim, é bem mais rápido
    try:
        r = sac.importar_aberto(fb, con, progresso=progresso, espelho=True)
        progresso("conferindo...")
        _indices(con)
        cur, log = fb.cursor(), []
        _pessoas(fb, con, log, so_marcar=True)
        _produtos(fb, con, log, so_marcar=True)
        _blocos_mudados(cur, con, _VENDAS, 0)
        _blocos_mudados(cur, con, _CONTAS, 0)
        _contas_mexidas(cur, con)
        _pagamentos_mexidos(cur, con)
        _blocos_mudados(cur, con, _AJUSTES, 0)
        _partes_mudadas(cur, con)
        _usuarios(cur, con)
        if ao_fim:
            ao_fim(con)
        con.gravar()
        con.execute("PRAGMA journal_mode = WAL")
    finally:
        con.close()
    with open(destino, "rb+") as f:
        os.fsync(f.fileno())  # só vale como pronta depois de estar mesmo no disco
    return r


def atualizar(fb, arquivo: str | Path, geral: bool = False, ao_fim=None, completa: bool = True, dona: bool = False) -> dict:
    """Uma volta: traz o que mudou desde a anterior. Leve (`completa=False`): só as somas baratas, para rodar a cada poucos segundos
    sem pesar no computador. `completa` soma também todas as contas. `geral` relê os cadastros e compara as vendas antigas."""
    con = abrir_copia(arquivo)
    con.dona = dona  # o arquivo é o próprio banco da loja (mão dupla)
    log: list[str] = []
    con.junto = True
    try:
        cur = fb.cursor()
        de_la = con.execute("SELECT chave, valor FROM configuracoes WHERE chave <> 'sac_origem'").fetchall()
        con.execute("DELETE FROM configuracoes WHERE chave <> 'sac_origem'")  # as da loja (ex.: exigir CPF) não podem barrar o que já existe lá
        r = {"pessoas": _pessoas(fb, con, log, tudo=geral), "produtos": _produtos(fb, con, log, tudo=geral)}
        cur.execute("SELECT GEN_ID(SQ_VENDA_ID, 0) FROM RDB$DATABASE")
        maior = max(cur.fetchone()[0] or 0, con.execute("SELECT COALESCE(MAX(sac_id), 0) FROM vendas WHERE prevenda_sac_id IS NULL").fetchone()[0])
        desde = 0 if geral else max(0, maior - VENDAS_RECENTES) // BLOCO * BLOCO
        if not geral and _papel_faltando(cur, con, desde):
            r["pessoas"] += _pessoas(fb, con, log)
        clientes, vendedores = sac._mapas_de_papel(con)
        produtos = dict(con.execute("SELECT sac_id, id FROM produtos WHERE sac_id IS NOT NULL").fetchall())
        mapas = (clientes, vendedores, produtos)
        partes = _partes_mudadas(cur, con)
        r["partes"] = sorted(partes)
        if r["produtos"]:  # preço da tabela e da promoção é calculado sobre o preço do produto
            partes.add("precos")
        vendas = _blocos_mudados(cur, con, _VENDAS, desde)
        blocos = _contas_mexidas(cur, con)
        if completa or geral:
            blocos |= _blocos_mudados(cur, con, _CONTAS, 0)
        pagas, recebidas = _pagamentos_mexidos(cur, con)
        vendas |= pagas
        blocos |= recebidas
        contas = _faixas(blocos)
        vendas |= _vendas_dos_cartoes(cur, con, contas)
        devolvidos = _itens_devolvidos(con, _faixas(vendas))
        r["vendas"] = _refazer_vendas(fb, con, _faixas(vendas), mapas)
        if devolvidos != _itens_devolvidos(con, _faixas(vendas)):
            partes.add("movimentos")  # o valor devolvido é calculado sobre o item da venda
        if "movimentos" in partes:
            _refazer_partes(fb, con, {"movimentos"}, mapas, log)
        _refazer_contas(cur, con, contas, clientes)
        r["contas"] = len(contas)
        _refazer_partes(fb, con, partes - {"movimentos"}, mapas, log)
        r["ajustes"] = _ajustes(cur, con, produtos, geral)
        if dona:
            so_daqui.repor(con)
        r["mudou"] = any(r.values())
        con.executemany("INSERT OR REPLACE INTO configuracoes (chave, valor) VALUES (?, ?)", [tuple(x) for x in de_la])
        if "configuracoes" in partes:  # opções mudadas lá (ex.: rodapé do orçamento); as daqui entram por cima
            sac.importar_configuracoes(fb, con, log)
        if ao_fim:
            ao_fim(con)
        con.gravar()
        r["avisos"] = log
        return r
    except BaseException:
        _COLUNAS.clear()  # o Tecnobyte pode ter sido atualizado: relê o desenho das tabelas
        con.rollback()
        raise
    finally:
        con.close()
