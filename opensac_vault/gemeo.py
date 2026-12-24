"""Ligar a mão dupla: o banco da loja passa a ser o gêmeo do Tecnobyte (mesmos números dos dois lados).

O gêmeo nasce de uma cópia completa do Tecnobyte. Para dentro dela vai tudo o que é só do OpenSAC: usuários e senhas, caixas,
configurações, listas, embalagens, boletos, campos do ramo, auditoria... Como os números internos mudam, cada ligação
(produto da embalagem, conta do boleto...) é refeita pelo número do Tecnobyte. O banco de antes fica guardado ao lado.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from opensac_vault import so_daqui

LEVAR = ("acesso_horarios", "acesso_liberacoes", "auditoria", "boletos", "caixa_movimentos", "caixa_tecnobyte", "caixas", "campos_extras",
         "cobrancas_bancarias", "codigos", "copia_completados", "copia_numeros", "copia_recebidas", "embalagens", "fila_impressao", "impressoras_remotas", "inscricoes_push", "itens_lista",
         "layouts_impressao", "listas", "pagamentos_enviados", "pagamentos_tef", "pedidos_ramo", "terminais_copia", "terminais_pos", "usuarios", "valores_extras",
         "vendas_esperando", "vendas_importadas", "vendas_rascunho", "vendedores_externos", "vendedores_externos_clientes", "vinculos_fornecedor")
# coluna -> tabela a que ela se refere (só as que mudam de número)
_LIGA = {"venda_id": "vendas", "convertido_em": "vendas", "titulo_id": "titulos", "compra_id": "compras", "produto_id": "produtos", "cliente_id": "clientes",
         "vendedor_id": "vendedores", "fornecedor_id": "fornecedores", "conta_bancaria_id": "contas_bancarias", "bandeira_id": "bandeiras_cartao",
         "administradora_id": "administradoras_cartao", "transporte_id": "compra_transportes", "movimento_id": "movimentos_bancarios",
         "transferencia": "movimentos_bancarios"}
_PAPEIS = ("clientes", "vendedores", "fornecedores", "transportadores")
# o que os registros têm a mais aqui: só os que têm mesmo alguma coisa
_COM_ALGO = {
    "vendas": "chave IS NOT NULL OR caixa_id IS NOT NULL OR convertido_em IS NOT NULL",
    "titulos": "caixa_id IS NOT NULL",
    "ajustes_estoque": "usuario IS NOT NULL AND usuario <> 'SAC'",
}
_DA_VENDA = ("itens_venda", "pagamentos_venda", "dados_cartao", "recebiveis_cartao")
# configurações que guardam o número de um registro
_CONFIG_LIGA = {"pix_conta_id": "contas_bancarias"}


def _colunas(con, tabela: str) -> dict[str, bool]:
    """{coluna: é obrigatória}"""
    return {r[1]: bool(r[3]) for r in con.execute(f"PRAGMA main.table_info({tabela})")}


class _Numeros:
    """Número antigo -> número novo do mesmo registro, pelo número que ele tem no Tecnobyte (ou pelo nome, onde não há)."""

    def __init__(self, velho, novo):
        self.velho, self.novo, self.mapas = velho, novo, {}

    def _por(self, tabela: str, *chaves: str) -> dict[int, int]:
        mapa: dict[int, int] = {}
        for chave in chaves:
            if chave.split(".")[-1] not in _colunas(self.velho, tabela):
                continue
            agora = dict(self.novo.execute(f"SELECT {chave}, id FROM main.{tabela} WHERE {chave} IS NOT NULL").fetchall())
            for valor, i in self.velho.execute(f"SELECT {chave}, id FROM {tabela} WHERE {chave} IS NOT NULL"):
                if i not in mapa and valor in agora:
                    mapa[i] = agora[valor]
        return mapa

    def _fazer(self, tabela: str) -> dict[int, int]:
        if tabela in _PAPEIS:
            pessoa = self.mapa("pessoas")
            agora = dict(self.novo.execute(f"SELECT pessoa_id, id FROM main.{tabela} WHERE pessoa_id IS NOT NULL").fetchall())
            mapa = {i: agora[pessoa[p]] for i, p in self.velho.execute(f"SELECT id, pessoa_id FROM {tabela} WHERE pessoa_id IS NOT NULL")
                    if pessoa.get(p) in agora}
            return {**self._por(tabela, "nome"), **mapa}  # a mesma pessoa cadastrada nos dois lados: pelo nome
        if tabela == "produtos":
            return self._por(tabela, "sac_id", "codigo")
        if tabela == "pessoas":
            return self._por(tabela, "sac_id")
        if tabela == "vendas":
            return self._por(tabela, "sac_id", "prevenda_sac_id")
        if tabela in ("bandeiras_cartao", "administradoras_cartao", "tabelas_preco"):
            return self._por(tabela, "nome")
        return self._por(tabela, "sac_id", "nome") if tabela == "contas_bancarias" else self._por(tabela, "sac_id")

    def mapa(self, tabela: str) -> dict[int, int]:
        if tabela not in self.mapas:
            self.mapas[tabela] = self._fazer(tabela)
        return self.mapas[tabela]

    def linha(self, dados: dict) -> dict:
        r = dict(dados)
        for coluna, tabela in _LIGA.items():
            if r.get(coluna) is not None:
                r[coluna] = self.mapa(tabela).get(r[coluna])
        return r


def _por_linhas(con, tabela: str, linhas: list[dict], temporaria: bool = False) -> int:
    obrigatorias = _colunas(con, tabela)
    alvo = f"temp.g_{tabela}" if temporaria else f"main.{tabela}"
    n = 0
    for d in linhas:
        d = {c: v for c, v in d.items() if c in obrigatorias}
        if not temporaria and any(v is None and obrigatorias[c] for c, v in d.items()):
            continue  # era de um registro que não existe no Tecnobyte (fica no banco guardado)
        n += con.execute(f"INSERT OR IGNORE INTO {alvo} ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values())).rowcount
    return n


def levar(novo, arquivo_velho: str | Path) -> dict:
    """Põe no gêmeo recém-feito (`novo`) o que é só do OpenSAC."""
    velho = sqlite3.connect(f"file:{Path(arquivo_velho).as_posix()}?mode=ro", uri=True)
    velho.row_factory = sqlite3.Row
    try:
        existem = {r[0]: r[1] for r in velho.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
        numeros, r = _Numeros(velho, novo), {}
        for tabela in LEVAR:
            if tabela not in existem:
                continue
            if not _colunas(novo, tabela):
                novo.execute(existem[tabela])
            linhas = [dict(x) for x in velho.execute(f"SELECT * FROM {tabela}")]
            if tabela == "caixas" and not linhas:
                continue  # os que o Tecnobyte guardou de um backup nosso continuam
            novo.execute(f"DELETE FROM main.{tabela}")
            r[tabela] = _por_linhas(novo, tabela, [numeros.linha(d) for d in linhas])
        _levar_configuracoes(velho, novo, numeros)
        _levar_campos(velho, novo, numeros)
        novo.execute("UPDATE main.produtos AS n SET servico = 1 WHERE id IN (SELECT value FROM json_each(?))",
                     (str([i for v, i in numeros.mapa("produtos").items() if v in {x[0] for x in velho.execute("SELECT id FROM produtos WHERE servico = 1")}]),))
        return r
    finally:
        velho.close()


def _levar_configuracoes(velho, novo, numeros: _Numeros) -> None:
    from opensac_core import configuracao
    configuracao._garantir(novo)
    de_la = dict(novo.execute("SELECT chave, valor FROM main.configuracoes").fetchall())
    for chave, valor in velho.execute("SELECT chave, valor FROM configuracoes").fetchall():
        if chave.startswith("sac_"):
            continue
        if chave in configuracao.PADROES and de_la.get(chave, configuracao.PADROES[chave]) != configuracao.PADROES[chave] and not chave.startswith("empresa_"):
            continue  # opção escolhida no Tecnobyte: vale para os dois
        if chave in _CONFIG_LIGA and str(valor).isdigit():
            valor = str(numeros.mapa(_CONFIG_LIGA[chave]).get(int(valor)) or "")
        novo.execute("INSERT OR REPLACE INTO main.configuracoes (chave, valor) VALUES (?, ?)", (chave, valor))


def _levar_campos(velho, novo, numeros: _Numeros) -> None:
    """Quem fez, em que caixa, embalagem da venda...: nos registros que existem dos dois lados."""
    tabelas = dict.fromkeys((*so_daqui.CAMPOS, *so_daqui.COMPLETOS))
    for tabela in tabelas:
        mapa = numeros.mapa(tabela)
        linhas = [dict(x) for x in velho.execute(f"SELECT * FROM {tabela} WHERE {_COM_ALGO.get(tabela, '1 = 1')}") if x["id"] in mapa]
        _guardar(novo, tabela, [{**numeros.linha(d), "id": mapa[d["id"]]} for d in linhas])
        if tabela == "vendas":
            ids = [d["id"] for d in linhas if d["chave"]]
            for parte in _DA_VENDA:
                _guardar(novo, parte, [numeros.linha(dict(x)) for i in ids for x in velho.execute(f"SELECT * FROM {parte} WHERE venda_id = ?", (i,))])
    for parte, (principal, liga, _iguais) in so_daqui.FILHAS.items():
        if parte != "itens_venda":
            mapa = numeros.mapa(principal)
            _guardar(novo, parte, [{**numeros.linha(dict(x)), liga: mapa[x[liga]]} for x in velho.execute(f"SELECT * FROM {parte}") if x[liga] in mapa])
    so_daqui.repor(novo)


def _guardar(novo, tabela: str, linhas: list[dict]) -> None:
    so_daqui.guardar(novo, tabela, "0")
    _por_linhas(novo, tabela, linhas, temporaria=True)


def so_da_loja(con) -> dict[str, int]:
    """Quantos registros o banco da loja tem que não vieram do Tecnobyte (não entram no gêmeo; ficam no banco guardado)."""
    contas = {"vendas": "sac_id IS NULL AND prevenda_sac_id IS NULL", "produtos": "sac_id IS NULL", "pessoas": "sac_id IS NULL",
              "titulos": "sac_id IS NULL AND origem_id IS NULL", "compras": "sac_id IS NULL"}
    return {t: n for t, onde in contas.items() if (n := con.execute(f"SELECT COUNT(*) FROM {t} WHERE {onde}").fetchone()[0])}


def trocar(novo: str | Path, loja: str | Path) -> None:
    """Põe o gêmeo no lugar do banco da loja, com ele em uso (os programas abertos passam a ver o novo)."""
    de, para = sqlite3.connect(str(novo)), sqlite3.connect(str(loja), timeout=60)
    try:
        de.backup(para)
        para.execute("PRAGMA journal_mode = WAL")
    finally:
        de.close()
        para.close()
