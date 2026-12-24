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
from opensac_vault.importar_movimentos import (
    _contas_a_pagar,
    _orcamentos,
    importar_movimentos,
    importar_promocoes,
    importar_vinculos,
)
from opensac_vault.sac_comum import tem

BLOCO = 250            # registros por bloco comparado
VENDAS_RECENTES = 5000  # na volta rápida confere só as últimas; a conferência geral olha todas
_DIAS = "DATE '2000-01-01'"
# tabela -> (coluna que forma o bloco, somas que mudam quando qualquer registro do bloco muda)
_VENDAS = {
    "VENDA": ("ID", f"SUM(SITUACAO), SUM(VENDEDOR_ID), SUM(DATAEMISSAO - {_DIAS}), SUM(VALORFRETE), SUM(VALORSEGURO), SUM(VALORDESPESAS), "
                    "SUM(TABELAPRECO_ID), SUM(MOD(HASH(COALESCE(OBS, '')), 1000000))"),
    "VENDAITEM": ("VENDA_ID", "SUM(QTD), SUM(PRECOVENDA), SUM(PRECOCUSTO), SUM(PERCDESCTO), SUM(PRODUTO_ID), SUM(PERCCOMISSAO)"),
    "PAGTOVENDA": ("VENDA_ID", "SUM(VALOR), SUM(PAGTO_ID)"),
    "VENDACLIENTE": ("VENDA_ID", "SUM(CLIENTE_ID)"),
}
_CONTAS = {"CRP": ("ID", f"SUM(SENTIDO), SUM(TIPO), SUM(PESSOA_ID), SUM(VALOR), SUM(PERCJURO), SUM(VALORDESCTO), SUM(CAPITALPAGO), SUM(JUROPAGO), "
                         f"COUNT(DATABAIXA), SUM(DATABAIXA - {_DIAS}), SUM(DATAVENCTO - {_DIAS}), SUM(MOD(HASH(COALESCE(OBS, '')), 1000000)), "
                         "SUM(MOD(HASH(COALESCE(NUMDOCTO, '')), 1000000))")}
# o que muda pouco: se a conta de registros mudar, a parte inteira é refeita (são tabelas pequenas)
_PARTES = {
    "movimentos": (("COMPRA", "SUM(CONCLUIDA)"), ("COMPRAITEM", ""), ("COMPRAPAGTO", "SUM(VALOR)"), ("DEVVENDA", "SUM(SITUACAO)"),
                   ("DEVVENDAITEM", "SUM(QTD)"), ("INVENTARIO", "SUM(SITUACAO)"), ("INVENTARIOITEM", "SUM(QTD)"),
                   ("CONFMERCADORIA", "SUM(SITUACAO)"), ("CONFMERCADORIAITEM", "SUM(QTD_CONFERIDA)")),
    "orcamentos": (("PREVENDA", f"SUM(DATAEMISSAO - {_DIAS}), SUM(CLIENTE_ID)"), ("PREVENDAITEM", "SUM(QTD), SUM(PRECOVENDA)")),
    "bancario": (("CONTABANCO", "SUM(ATIVA)"), ("MOVBANCO", "SUM(SITUACAO), SUM(VALOR), COUNT(DATACOMP)")),
    "cheques": (("CHEQUERECEBIDO", "SUM(VALOR), COUNT(DATABAIXA)"),),
    "perdas": (("OUTRASAIDA", "SUM(SITUACAO)"), ("OUTRASAIDAITEM", "SUM(QTD)")),
    "bandeiras": (("BANDCARTAO", ""), ("PLANOCARTAO", "SUM(PERCTAXA), SUM(ATIVO)")),
    "precos": (("TABELAPRECO", "SUM(COEFICIENTE), SUM(ATIVA)"), ("TABELAPRECOPROD", "SUM(COEFICIENTE)"), ("PROMOCAO", f"SUM(COEFICIENTE), SUM(TABELAPRECO_ID), SUM(DATAINICIAL - {_DIAS}), SUM(DATAFINAL - {_DIAS})")),
}


class _Banco(sqlite3.Connection):
    """As funções da importação gravam por partes; com `junto` a volta inteira vira uma gravação só (`gravar`)."""
    junto = False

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
    con.gravar()
    return con


# ---------- comparação ----------
def _somas(cur, tabela: str, coluna: str, somas: str, desde: int) -> dict[int, str]:
    cur.execute(f"SELECT {coluna} / {BLOCO}, COUNT(*), {somas} FROM {tabela} WHERE {coluna} >= {int(desde)} GROUP BY 1")
    return {int(r[0]): "|".join(str(v) for v in r[1:]) for r in cur.fetchall()}


def _blocos_mudados(cur, con, tabelas: dict, desde: int) -> set[int]:
    """Compara com a última volta, guarda as somas novas e devolve os blocos diferentes (inclui os que sumiram)."""
    mudados: set[int] = set()
    for tabela, (coluna, somas) in tabelas.items():
        agora = _somas(cur, tabela, coluna, somas, desde)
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


def _partes_mudadas(cur, con) -> set[str]:
    mudadas = set()
    for parte, tabelas in _PARTES.items():
        marca = []
        for tabela, somas in tabelas:
            if tem(cur, tabela):
                cur.execute(f"SELECT COUNT(*), MAX(ID){', ' + somas if somas else ''} FROM {tabela}")
                marca.append([str(v) for v in cur.fetchone()])
        if _mudou(con, parte, json.dumps(marca)):
            mudadas.add(parte)
    return mudadas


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
def _pessoas(fb, con, log: list[str], so_marcar: bool = False) -> int:
    cur, n = fb.cursor(), 0
    aqui = dict(con.execute("SELECT sac_id, id FROM pessoas WHERE sac_id IS NOT NULL").fetchall())
    codigos = dict(sac._linhas(cur, "SELECT ID, CODIGO FROM PESSOA"))
    fichas = sac.ler_pessoas(cur)
    for pid, dados in fichas:
        if not _mudou(con, "pessoa", _resumo(dados), pid) or so_marcar:
            continue
        novo = pid not in aqui
        codigo = codigos.get(pid)
        livre = codigo and not con.execute("SELECT 1 FROM pessoas WHERE id = ?", (codigo,)).fetchone()
        aqui[pid] = sac.gravar_pessoa(con, pid, {**dados, "id": codigo} if novo and livre else dados, log, aqui.get(pid))
        con.execute("UPDATE pessoas SET sac_id = ? WHERE id = ?", (pid, aqui[pid]))
        for tabela in ("clientes", "vendedores", "fornecedores", "transportadores") if livre else ():  # o papel usa o mesmo código da pessoa
            con.execute(f"UPDATE OR IGNORE {tabela} SET id = ? WHERE pessoa_id = ?", (codigo, aqui[pid]))
        n += 1
    sumidas = aqui.keys() - {pid for pid, _ in fichas}
    con.executemany("UPDATE pessoas SET ativo = 0 WHERE sac_id = ? AND ativo = 1", [(p,) for p in sumidas])
    vinculos = list(sac._linhas(cur, "SELECT PESSOA_ID, VENDEDOR_ID FROM PESSOACLIENTE WHERE VENDEDOR_ID IS NOT NULL ORDER BY 1"))
    if _mudou(con, "vinculos", _resumo([list(v) for v in vinculos])) or n:
        con.execute("UPDATE clientes SET vendedor_vinculado = NULL")
        sac.vincular_vendedores(fb, con, *sac._mapas_de_papel(con))
    return n


def _produtos(fb, con, log: list[str], so_marcar: bool = False) -> int:
    cur, n = fb.cursor(), 0
    aqui = dict(con.execute("SELECT sac_id, id FROM produtos WHERE sac_id IS NOT NULL").fetchall())
    lidos = sac.ler_produtos(cur, log)
    for pid, dados in lidos:
        if not _mudou(con, "produto", _resumo(dados), pid) or so_marcar:
            continue
        if n == 0:
            sac.importar_classificacoes(cur, con)
        n += 1
        if pid in aqui:
            if not dados["servico"]:  # a tela dele não desmarca serviço: o que foi marcado aqui fica
                del dados["servico"]
            con.execute(f"UPDATE OR IGNORE produtos SET {', '.join(f'{c} = ?' for c in dados)} WHERE id = ?", [*dados.values(), aqui[pid]])
        else:
            con.execute(f"INSERT OR IGNORE INTO produtos ({', '.join(dados)}, sac_id) VALUES ({', '.join('?' * (len(dados) + 1))})",
                        [*dados.values(), pid])
    con.executemany("UPDATE produtos SET ativo = 0 WHERE sac_id = ? AND ativo = 1", [(p,) for p in aqui.keys() - {p for p, _ in lidos}])
    return n


# ---------- vendas e contas ----------
def _refazer_vendas(fb, con, faixas, mapas) -> int:
    clientes, vendedores, produtos = mapas
    n = 0
    for a, b in faixas:
        for tabela in ("itens_venda", "pagamentos_venda", "dados_cartao", "recebiveis_cartao"):
            con.execute(f"DELETE FROM {tabela} WHERE venda_id BETWEEN ? AND ?", (a, b))
        con.execute("DELETE FROM vendas WHERE id BETWEEN ? AND ?", (a, b))
        n += sac.importar_vendas(fb, con, clientes, vendedores, produtos, None, lambda *_: None, (a, b), espelho=True)
    return n


def _refazer_contas(cur, con, faixas, clientes) -> None:
    compras = dict(con.execute("SELECT sac_id, id FROM compras WHERE sac_id IS NOT NULL").fetchall())
    for a, b in faixas:
        con.execute("DELETE FROM titulos WHERE id BETWEEN ? AND ?", (a, b))
        sac.importar_contas_a_receber(cur, con, clientes, (a, b), espelho=True)
        _contas_a_pagar(cur, con, compras, (a, b), espelho=True)
        sac._formas_de_recebimento(cur, con, (a, b))


def _vendas_dos_cartoes(cur, faixas) -> set[int]:
    """Repasse da maquininha recebido: a venda dele também precisa ser relida."""
    vendas: set[int] = set()
    for a, b in faixas:
        cur.execute("SELECT DISTINCT PV.VENDA_ID FROM CRP C JOIN PAGTOVENDA PV ON PV.PAGTO_ID = C.PAGTO_ID "
                    f"WHERE C.TIPO = 3 AND C.ID BETWEEN {a} AND {b}")
        vendas |= {r[0] // BLOCO for r in cur.fetchall()}
    return vendas


# ---------- o que muda pouco ----------
_LIMPAR = {
    "movimentos": ("compras", "itens_compra", "pagamentos_compra", "compra_transportes", "pagamentos_transporte", "devolucoes",
                   "itens_devolucao", "devolucoes_abertas", "itens_conferencia", "conferencias", "inventarios", "itens_inventario"),
    "bancario": ("movimentos_cancelados", "contas_bancarias", "movimentos_bancarios", "caixas", "caixa_movimentos"),
    "cheques": ("cheques",),
    "perdas": ("baixas_estoque", "itens_baixa"),
    "precos": ("promocoes", "precos_tabela"),
}


def _refazer_partes(fb, con, partes: set[str], mapas, log: list[str]) -> None:
    cur = fb.cursor()
    clientes, _vendedores, produtos = mapas
    for parte in partes:
        for tabela in _LIMPAR.get(parte, ()):
            con.execute(f"DELETE FROM {tabela}")
    if "precos" in partes:
        con.execute("UPDATE produtos SET preco_promocao = 0, promocao_inicio = NULL, promocao_fim = NULL WHERE preco_promocao <> 0")
        sac.importar_tabelas_preco(fb, con, produtos)
        importar_promocoes(cur, con, produtos)
    if "bandeiras" in partes:
        con.execute("UPDATE bandeiras_cartao SET taxa_debito = 0, taxa_credito = 0")
        sac._bandeiras(cur, con)
    if "perdas" in partes:
        sac._perdas(cur, con, produtos)
    if "movimentos" in partes:
        importar_movimentos(fb, con, clientes, produtos, log, espelho=True)
    if "orcamentos" in partes:
        velhos = "(SELECT id FROM vendas WHERE prevenda_sac_id IS NOT NULL)"
        con.execute(f"DELETE FROM itens_venda WHERE venda_id IN {velhos}")
        con.execute("DELETE FROM vendas WHERE prevenda_sac_id IS NOT NULL")
        _orcamentos(cur, con, clientes, produtos, espelho=True)
    if "bancario" in partes:
        sac._bancario(cur, con)
        sac._ligar_banco_as_contas(cur, con)
    if "cheques" in partes:
        sac._cheques(cur, con)


def _ajustes(cur, con, produtos) -> None:
    """Alteração manual de estoque: no original só entra linha nova."""
    sac._ajustes(cur, con, produtos, con.execute("SELECT COALESCE(MAX(sac_id), 0) FROM ajustes_estoque").fetchone()[0])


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
        _partes_mudadas(cur, con)
        if ao_fim:
            ao_fim(con)
        con.gravar()
        con.execute("PRAGMA journal_mode = WAL")
    finally:
        con.close()
    with open(destino, "rb+") as f:
        os.fsync(f.fileno())  # só vale como pronta depois de estar mesmo no disco
    return r


def atualizar(fb, arquivo: str | Path, geral: bool = False, ao_fim=None) -> dict:
    """Uma volta: traz o que mudou desde a anterior. `geral` compara também as vendas antigas."""
    con = abrir_copia(arquivo)
    log: list[str] = []
    con.junto = True
    try:
        cur = fb.cursor()
        con.execute("DELETE FROM configuracoes WHERE chave <> 'sac_origem'")  # as da loja (ex.: exigir CPF) não podem barrar o que já existe lá
        r = {"pessoas": _pessoas(fb, con, log), "produtos": _produtos(fb, con, log)}
        clientes, vendedores = sac._mapas_de_papel(con)
        produtos = dict(con.execute("SELECT sac_id, id FROM produtos WHERE sac_id IS NOT NULL").fetchall())
        mapas = (clientes, vendedores, produtos)
        cur.execute("SELECT MAX(ID) FROM VENDA")
        maior = cur.fetchone()[0] or 0
        desde = 0 if geral else max(0, maior - VENDAS_RECENTES) // BLOCO * BLOCO
        partes = _partes_mudadas(cur, con)
        if r["produtos"]:  # preço da tabela e da promoção é calculado sobre o preço do produto
            partes.add("precos")
        vendas = _blocos_mudados(cur, con, _VENDAS, desde)
        contas = _faixas(_blocos_mudados(cur, con, _CONTAS, 0))
        vendas |= _vendas_dos_cartoes(cur, contas)
        r["vendas"] = _refazer_vendas(fb, con, _faixas(vendas), mapas)
        if "movimentos" in partes:
            _refazer_partes(fb, con, {"movimentos"}, mapas, log)
        _refazer_contas(cur, con, contas, clientes)
        r["contas"] = len(contas)
        _refazer_partes(fb, con, partes - {"movimentos"}, mapas, log)
        _ajustes(cur, con, produtos)
        if tem(cur, "PRODUTOVENDEDOR"):
            con.execute("DELETE FROM produto_vendedores")
            importar_vinculos(cur, con, produtos, vendedores)
        if ao_fim:
            ao_fim(con)
        con.gravar()
        r["partes"], r["avisos"] = sorted(partes), log
        return r
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
