"""Mão dupla com o Tecnobyte em uso: o que se grava no OpenSAC entra na mesma hora no banco dele, com a mesma numeração.

Nesta ligação o banco da loja é o "gêmeo" do Tecnobyte: cada venda, conta, compra... tem o mesmo número dos dois lados.
- O que muda lá chega aqui pela leitura ao vivo (espelho.py).
- O que muda aqui vai para lá no instante da gravação: a conexão `Dupla` anota os registros mexidos e, no commit, monta dois
  bancos pequenos na memória (como estavam antes e como ficaram, só com esses registros) e usa as mesmas regras da
  exportação, numa transação só do Firebird. Primeiro grava lá; se der certo, grava aqui. Se lá recusar, nada muda aqui.
- Os números novos (venda, conta...) saem do contador do próprio Tecnobyte. Se ele usou o próximo nesse instante, ou mudou
  o mesmo registro, a operação inteira é refeita com o que ele gravou.
"""
from __future__ import annotations

import contextlib
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

from opensac_core.db import conectar
from opensac_core.servicos import ErroNegocio
from opensac_vault import exportar_cadastros as cad
from opensac_vault import exportar_movimentos as mov
from opensac_vault import exportar_sac as exp
from opensac_vault import sac_comum as sc
from opensac_vault.esperando import PROVISORIO
from opensac_vault.importar_movimentos import ORCAMENTO_ESPELHO

_INSERIR = re.compile(r"\s*INSERT(?:\s+OR\s+\w+)?\s+INTO\s+(\w+)", re.IGNORECASE)


class Refazer(Exception):
    """O Tecnobyte mexeu no mesmo registro (ou usou o próximo número) neste instante: lê de novo e repete a operação."""


# ---------- o que vai e como se liga ----------
# principal -> tabelas que fazem parte dele (tabela, coluna que aponta para o principal)
PARTES = {
    "vendas": (("itens_venda", "venda_id"), ("pagamentos_venda", "venda_id"), ("dados_cartao", "venda_id"), ("recebiveis_cartao", "venda_id"),
               ("vendas_importadas", "venda_id")),
    "titulos": (),
    "compras": (("itens_compra", "compra_id"), ("pagamentos_compra", "compra_id")),
    "compra_transportes": (("pagamentos_transporte", "transporte_id"),),
    "devolucoes": (("itens_devolucao", "devolucao_id"),),
    "devolucoes_abertas": (),
    "baixas_estoque": (("itens_baixa", "baixa_id"),),
    "ajustes_estoque": (),
    "inventarios": (("itens_inventario", "inventario_id"),),
    "conferencias": (("itens_conferencia", "conferencia_id"),),
    "movimentos_bancarios": (),
    "movimentos_cancelados": (),
    "cheques": (),
    "pessoas": (("pessoa_telefones", "pessoa_id"), ("pessoa_internet", "pessoa_id"), ("pessoa_contatos", "pessoa_id"),
                ("pessoa_referencias", "pessoa_id"), ("clientes", "pessoa_id"), ("vendedores", "pessoa_id"), ("fornecedores", "pessoa_id"),
                ("transportadores", "pessoa_id")),
    "produtos": (("precos_tabela", "produto_id"), ("promocoes", "produto_id"), ("produto_vendedores", "produto_id")),
}
# principal -> outros principais que precisam ir junto (a conta decide pelo que a venda virou, etc.)
JUNTO = {"vendas": (("devolucoes", "venda_id"),), "compras": (("compra_transportes", "compra_id"),), "titulos": (("titulos", "titulo_origem_id"),)}
INTEIRAS = ("bandeiras_cartao", "administradoras_cartao", "tabelas_preco", "contas_bancarias", "grupos_clientes", "configuracoes", "classificacoes")
# coluna -> tabela a que ela se refere
REFERE = {"venda_id": "vendas", "titulo_id": "titulos", "compra_id": "compras", "transporte_id": "compra_transportes", "produto_id": "produtos",
          "titulo_origem_id": "titulos"}
PAPEIS = {"cliente_id": "clientes", "vendedor_id": "vendedores", "vendedor_vinculado": "vendedores", "fornecedor_id": "fornecedores",
          "transportador_id": "transportadores"}
# tabela daqui -> tabela de lá com o mesmo número
MESMO_NUMERO = {"vendas": "VENDA", "titulos": "CRP", "compras": "COMPRA", "compra_transportes": "COMPRATRANSP", "devolucoes": "DEVVENDA",
                "devolucoes_abertas": "DEVVENDA",
                "baixas_estoque": "OUTRASAIDA", "ajustes_estoque": "AJUSTEESTOQUE", "inventarios": "INVENTARIO", "conferencias": "CONFMERCADORIA",
                "movimentos_bancarios": "MOVBANCO", "cheques": "CHEQUERECEBIDO", "contas_bancarias": "CONTABANCO", "tabelas_preco": "TABELAPRECO"}
SEM_SAC = {"tabelas_preco"}  # não guardam o número de lá: é sempre o mesmo daqui
_AMOSTRA = {"tipo": "receber", "data": "2000-01-01", "vencimento": "2000-01-01"}  # valores que as regras da tabela aceitam


class Cursor(sc.Cursor):
    """Cursor do Firebird que só enxerga os registros mexidos e grava os novos com o número que eles já têm aqui."""
    vivo = True

    def __init__(self, cur):
        super().__init__(cur)
        self.quais: dict[str, set[int]] = {}

    def mesmo(self, numero: int) -> int:
        return numero

    def linhas(self, sql, params=()) -> list:
        # nenhum registro mexido nessa tabela: não pergunta (o Firebird 2.5 leria a tabela inteira para responder “nada”)
        return [] if " 1 = 0" in sql else super().linhas(sql, params)

    def so(self, tabela: str, coluna: str = "ID", liga: str = "WHERE") -> str:
        ids = sorted(int(i) for i in self.quais.get(tabela, ()))
        if not ids:
            return f" {liga} 1 = 0"
        partes = [f"{coluna} IN ({', '.join(map(str, ids[k:k + 1000]))})" for k in range(0, len(ids), 1000)]
        return f" {liga} ({' OR '.join(partes)})"


# ---------- a conexão ----------
class Dupla(sqlite3.Connection):
    """Conexão do banco da loja que, ao confirmar, grava antes no Tecnobyte. Uma por pedido, com a trava da ponte."""
    mesmo_numero = True
    abrir_la = None      # função que abre o Tecnobyte para gravar
    mandou = 0           # quantas gravações deste pedido já foram para lá

    def ligar(self, abrir_la) -> None:
        """`abrir_la()`: conexão do Tecnobyte para gravar. Só é usada se o pedido mexer em algo que existe lá."""
        self._numeros, self.acertadas = None, set()
        self.execute("CREATE TEMP TABLE mexidas (tabela TEXT NOT NULL, linha INTEGER NOT NULL, PRIMARY KEY (tabela, linha)) WITHOUT ROWID")
        for principal, partes in PARTES.items():
            self._vigiar(principal, principal, "id")
            for tabela, coluna in partes:
                self._vigiar(tabela, principal, coluna)
        for tabela in INTEIRAS:
            self._vigiar(tabela, tabela, "0")
        super().commit()
        self.abrir_la = abrir_la

    @property
    def numeros(self) -> dict[str, int]:
        """Tabela de lá -> último número usado."""
        if self._numeros is None:
            fb = self.abrir_la()
            try:
                self._numeros = numeros_de_la(fb.cursor())
            finally:
                fb.close()
        return self._numeros

    def _vigiar(self, tabela: str, principal: str, coluna: str) -> None:
        for quando, lados in (("INSERT", ("NEW",)), ("DELETE", ("OLD",)), ("UPDATE", ("NEW", "OLD"))):
            quais = [coluna if coluna == "0" else f"{lado}.{coluna}" for lado in lados]
            # (NOT EXISTS, e não OR IGNORE: num gatilho, vale a regra de repetição do comando de fora, e ela pode ser recusar)
            passos = "".join(f"INSERT INTO mexidas SELECT '{principal}', {q} WHERE {q} IS NOT NULL AND NOT EXISTS "
                             f"(SELECT 1 FROM mexidas WHERE tabela = '{principal}' AND linha = {q}); " for q in quais)
            self.execute(f"CREATE TEMP TRIGGER viu_{tabela}_{quando} AFTER {quando} ON main.{tabela} BEGIN {passos} END")

    def execute(self, sql, *valores):
        """O primeiro registro novo de cada tabela nasce com o número seguinte ao último de lá."""
        novo = _INSERIR.match(sql) if self.abrir_la is not None else None
        tabela = novo and novo.group(1)
        if tabela not in MESMO_NUMERO or tabela in self.acertadas:
            return super().execute(sql, *valores)
        self.acertadas.add(tabela)
        ultimo = self.numeros[MESMO_NUMERO[tabela]]
        if tabela == "vendas" or super().execute(f"SELECT COALESCE(MAX(id), 0) FROM {tabela}").fetchone()[0] >= ultimo:
            return super().execute(sql, *valores)
        # o SQLite dá o número seguinte ao maior: um registro provisório marca o lugar só durante esta gravação
        if not self.in_transaction:
            super().execute("BEGIN")
        super().execute("PRAGMA defer_foreign_keys = ON")
        colunas = [c for c in super().execute(f"PRAGMA table_info({tabela})").fetchall() if c[3] and c[4] is None and not c[5]]
        calco = [ultimo, *("perda" if (tabela, c[1]) == ("baixas_estoque", "tipo") else _AMOSTRA.get(c[1], "" if c[2] == "TEXT" else 0) for c in colunas)]
        super().execute(f"INSERT INTO {tabela} ({', '.join(['id', *(c[1] for c in colunas)])}) VALUES ({', '.join('?' * len(calco))})", calco)
        super().execute("PRAGMA defer_foreign_keys = OFF")
        try:
            return super().execute(sql, *valores)
        finally:
            super().execute(f"DELETE FROM {tabela} WHERE id = ?", (ultimo,))
            super().execute("DELETE FROM mexidas WHERE tabela = ? AND linha = ?", (tabela, ultimo))

    def proximo_numero(self, orcamento: bool) -> int:
        """Número da venda nova. O orçamento segue a numeração de orçamentos de lá, numa faixa à parte."""
        if orcamento:
            maior = self.execute("SELECT COALESCE(MAX(id), 0) FROM vendas WHERE id > ?", (ORCAMENTO_ESPELHO,)).fetchone()[0]
            return max(maior, ORCAMENTO_ESPELHO + self.numeros["PREVENDA"]) + 1
        maior = self.execute("SELECT COALESCE(MAX(id), 0) FROM vendas WHERE id < ?", (PROVISORIO,)).fetchone()[0]
        return max(maior, self.numeros["VENDA"]) + 1

    # ---------- confirmar ----------
    def commit(self) -> None:
        if self.abrir_la is None or not self.in_transaction:
            super().commit()
            return
        self._dar_pessoa()
        mexidas: dict[str, set[int]] = {}
        for tabela, linha in self.execute("SELECT tabela, linha FROM mexidas").fetchall():
            mexidas.setdefault(tabela, set()).add(linha)
        if mexidas:
            _mandar(self, mexidas)
            self.mandou += 1
        self.execute("DELETE FROM mexidas")
        super().commit()
        self.acertadas.clear()
        if mexidas:
            _arquivo_envio(self).unlink(missing_ok=True)

    def _dar_pessoa(self) -> None:
        """Lá todo cliente, fornecedor... é uma pessoa: o cadastrado por um caminho curto (pedido do vendedor, nota) ganha a dele já."""
        if any(self.execute(f"SELECT 1 FROM {t} WHERE pessoa_id IS NULL LIMIT 1").fetchone() for t in set(PAPEIS.values())):
            from opensac_core import pessoas
            pessoas.fichas_que_faltam(self)

    def rollback(self) -> None:
        super().rollback()
        if self.abrir_la is not None:
            self.acertadas.clear()

    def __enter__(self):
        return self

    def __exit__(self, tipo, *_resto):
        if tipo is None:
            self.commit()
        else:
            self.rollback()
        return False

    def fechar(self) -> None:
        self.abrir_la = None
        with contextlib.suppress(sqlite3.Error):
            super().rollback()
        self.close()


# ---------- os dois bancos pequenos ----------
_MODELO: list[bytes] = []


def _vazio() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    if not _MODELO:
        novo = conectar(":memory:")
        from opensac_core import configuracao, etiquetas, pessoas
        configuracao._garantir(novo)
        etiquetas._garantir(novo)
        pessoas._sincronizar(novo)
        for (t,) in novo.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
            novo.execute(f"DELETE FROM {t}")
        novo.commit()
        _MODELO.append(novo.serialize())
    con.deserialize(_MODELO[0])
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = OFF")
    return con


class _Recorte:
    """Copia de um banco para um pequeno na memória os registros pedidos e tudo a que eles se referem."""

    def __init__(self, de):
        self.de, self.para = de, _vazio()
        self.tem: dict[str, set[int]] = {}

    def _copiar(self, tabela: str, condicao: str, valores=()) -> list[sqlite3.Row]:
        linhas = self.de.execute(f"SELECT * FROM main.{tabela} WHERE {condicao}", valores).fetchall()
        if linhas:
            colunas = linhas[0].keys()
            faltam = set(colunas) - {r[1] for r in self.para.execute(f"PRAGMA table_info({tabela})")}
            for c in faltam:  # campo criado por uma versão nova
                self.para.execute(f"ALTER TABLE {tabela} ADD COLUMN {c}")
            self.para.executemany(f"INSERT OR IGNORE INTO {tabela} ({', '.join(colunas)}) VALUES ({', '.join('?' * len(colunas))})",
                                  [tuple(x) for x in linhas])
        return linhas

    def por(self, tabela: str, ids) -> None:
        novos = {int(i) for i in ids if i is not None} - self.tem.setdefault(tabela, set())
        if not novos:
            return
        self.tem[tabela] |= novos
        for i in sorted(novos):
            linhas = self._copiar(tabela, "id = ?", (i,))
            for parte, coluna in PARTES[tabela]:
                linhas += self._copiar(parte, f"{coluna} = ?", (i,))
            for linha in linhas:
                self._referidos(linha)
            for outra, coluna in JUNTO.get(tabela, ()):
                self.por(outra, [r[0] for r in self.de.execute(f"SELECT id FROM {outra} WHERE {coluna} = ?", (i,)).fetchall()])

    def papel(self, tabela: str, ids) -> None:
        for i in ids:
            r = self.de.execute(f"SELECT pessoa_id FROM {tabela} WHERE id = ?", (i,)).fetchone()
            if r and r[0]:
                self.por("pessoas", [r[0]])

    def _referidos(self, linha: sqlite3.Row) -> None:
        nomes = linha.keys()
        for coluna, tabela in REFERE.items():
            if coluna in nomes and linha[coluna]:
                self.por(tabela, [linha[coluna]])
        for coluna, tabela in PAPEIS.items():
            if coluna in nomes and linha[coluna]:
                self.papel(tabela, [linha[coluna]])
        if "parte" in nomes and "titulo_origem_id" in nomes:  # uma conta: a venda ou a compra dela e a pessoa
            receber = linha["tipo"] == "receber"
            if linha["origem_id"]:
                self.por("vendas" if receber else "compras", [linha["origem_id"]])
            if str(linha["parte"]).isdigit():
                self.papel("clientes" if receber else "fornecedores", [int(linha["parte"])])
        if "itens" in nomes and "concluida" in nomes:  # devolução em aberto: os itens vão num texto
            self.por("produtos", [p for p, _q in json.loads(linha["itens"] or "[]")])

    def fechar(self) -> sqlite3.Connection:
        for tabela in INTEIRAS:
            self._copiar(tabela, "1 = 1")
        self.para.commit()
        return self.para


# ---------- gravar lá ----------
def numeros_de_la(cur) -> dict[str, int]:
    """Último número usado em cada tabela de lá."""
    tabelas = [*MESMO_NUMERO.values(), "PREVENDA"]
    cur.execute("SELECT TRIM(RDB$GENERATOR_NAME) FROM RDB$GENERATORS")
    existem = {r[0] for r in cur.fetchall()}
    cur.execute(f"SELECT {', '.join(f'GEN_ID(SQ_{t}_ID, 0)' if f'SQ_{t}_ID' in existem else '0' for t in tabelas)} FROM RDB$DATABASE")
    return {t: int(n or 0) for t, n in zip(tabelas, cur.fetchone(), strict=True)}


def _gerador(cur, tabela: str, quanto: int) -> int:
    return int(cur.um(f"SELECT GEN_ID(SQ_{tabela}_ID, {int(quanto)}) FROM RDB$DATABASE"))


class _Reserva:
    """Tira do contador de lá os números que os registros novos já usam aqui. Se alguém pegou um deles antes, manda refazer."""

    def __init__(self, cur):
        self.cur, self.tirados = cur, []

    def tirar(self, tabela: str, ultimo_visto: int, precisa_ate: int) -> None:
        quanto = precisa_ate - ultimo_visto
        if quanto <= 0:
            return
        ficou = _gerador(self.cur, tabela, quanto)
        self.tirados.append((tabela, ficou, quanto))
        if ficou != precisa_ate:
            raise Refazer(tabela)

    def devolver(self) -> None:
        """Não gravou: devolve os números, se ninguém pegou outro depois (senão ficaria um buraco na numeração)."""
        for tabela, ficou, quanto in reversed(self.tirados):
            if _gerador(self.cur, tabela, 0) == ficou:
                _gerador(self.cur, tabela, -quanto)


def _mesmas_linhas(agora, base) -> bool:
    for (t,) in agora.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
        a, b = ([tuple(x) for x in c.execute(f"SELECT * FROM {t} ORDER BY rowid")] for c in (agora, base))
        if a != b:
            return False
    return True


def _conferir_la(cur, base) -> None:
    """O que vai ser mudado ainda está lá do jeito que o OpenSAC conhecia?"""
    situacoes = {s: (o, e) for s, o, e in base.execute("SELECT sac_id, orcamento, estornada FROM vendas WHERE sac_id IS NOT NULL")}
    for vid, situacao in cur.linhas(f"SELECT ID, SITUACAO FROM VENDA{cur.so('VENDA')}"):
        if vid in situacoes and situacao != (1 if situacoes[vid][0] else 6 if situacoes[vid][1] else situacao if situacao in (4, 5) else 4):
            raise Refazer("VENDA")
    contas = {s: (q, round(v or 0, 2)) for s, q, v in base.execute("SELECT sac_id, quitado, valor FROM titulos WHERE sac_id IS NOT NULL")}
    for cid, baixa, valor in cur.linhas(f"SELECT ID, DATABAIXA, VALOR FROM CRP{cur.so('CRP')}"):
        if cid in contas and (bool(contas[cid][0]) != (baixa is not None) or abs(contas[cid][1] - float(valor or 0)) > 0.005):
            raise Refazer("CRP")


def _saldos_iniciais(con: Dupla) -> None:
    """O Tecnobyte não tem saldo inicial da conta: vira o primeiro lançamento dela, dos dois lados."""
    for conta, saldo in con.execute("SELECT id, saldo_inicial FROM contas_bancarias WHERE ABS(COALESCE(saldo_inicial, 0)) > 0.004").fetchall():
        dia = con.execute("SELECT COALESCE(MIN(data), ?) FROM movimentos_bancarios WHERE conta_id = ?", (date.today().isoformat(), conta)).fetchone()[0][:10]
        con.execute("INSERT INTO movimentos_bancarios (conta_id, data, descricao, valor, usuario, vencimento, compensacao) VALUES (?, ?, 'SALDO INICIAL', ?, '', ?, ?)",
                    (conta, dia, saldo, dia, dia))
        con.execute("UPDATE contas_bancarias SET saldo_inicial = 0 WHERE id = ?", (conta,))


def _mandar(con: Dupla, mexidas: dict[str, set[int]]) -> None:
    if "contas_bancarias" in mexidas:
        _saldos_iniciais(con)
        mexidas = {t: {r[0] for r in con.execute("SELECT linha FROM mexidas WHERE tabela = ?", (t,))} for t in {*mexidas, "movimentos_bancarios"}}
    arquivo = con.execute("PRAGMA database_list").fetchone()[2]
    antes = sqlite3.connect(f"file:{arquivo}?mode=ro", uri=True)  # quem lê de fora ainda vê como estava antes desta gravação
    antes.row_factory = sqlite3.Row
    recortes = [_Recorte(con), _Recorte(antes)]
    try:
        while True:  # o que um lado puxou, o outro também mostra: o que faltar de um deles é porque foi criado ou apagado agora
            for r in recortes:
                for tabela in PARTES:
                    r.por(tabela, mexidas.get(tabela, set()) | recortes[0].tem.get(tabela, set()) | recortes[1].tem.get(tabela, set()))
            if recortes[0].tem == recortes[1].tem:
                break
        agora, base = (r.fechar() for r in recortes)
    finally:
        antes.close()
    try:
        if not _mesmas_linhas(agora, base):
            _gravar_la(con, agora, base)
    finally:
        agora.close()
        base.close()


def _contas_que_voltaram(agora, base) -> None:
    """A parcela que a devolução apagou (lá também) e o estorno trouxe de volta ainda traz o número de lá: sem ele, é gravada de novo."""
    conhecidas = {r[0] for r in base.execute("SELECT sac_id FROM titulos WHERE sac_id IS NOT NULL")}
    voltaram = [r for r in agora.execute("SELECT id, sac_id FROM titulos WHERE sac_id IS NOT NULL").fetchall() if r[1] not in conhecidas]
    agora.executemany("UPDATE titulos SET sac_id = NULL WHERE id = ?", [(r[0],) for r in voltaram])


def _gravar_la(con: Dupla, agora, base) -> None:
    _contas_que_voltaram(agora, base)
    fb = con.abrir_la()
    reserva = None
    try:
        cur = Cursor(fb.cursor())
        for tabela, la in {**MESMO_NUMERO, "movimentos_cancelados": "MOVBANCO", "produtos": "PRODUTO",
                           "pessoas": "PESSOA"}.items():
            if tabela in SEM_SAC:
                continue
            cur.quais.setdefault(la, set()).update(r[0] for c in (agora, base) for r in c.execute(f"SELECT sac_id FROM {tabela} WHERE sac_id IS NOT NULL"))
        cur.quais["PREVENDA"] = {r[0] for c in (agora, base) for r in c.execute("SELECT prevenda_sac_id FROM vendas WHERE prevenda_sac_id IS NOT NULL")}
        _conferir_la(cur, base)
        reserva = _Reserva(cur)
        ate: dict[str, int] = {}
        for tabela, la in MESMO_NUMERO.items():
            faixa = f" AND id < {PROVISORIO}" if tabela == "vendas" else ""
            if tabela in SEM_SAC:
                velhos = {r[0] for r in base.execute(f"SELECT id FROM {tabela}")}
                maior = max((r[0] for r in agora.execute(f"SELECT id FROM {tabela}") if r[0] not in velhos), default=0)
            else:
                maior = agora.execute(f"SELECT MAX(id) FROM {tabela} WHERE sac_id IS NULL{faixa}").fetchone()[0]
            ate[la] = max(ate.get(la, 0), maior or 0)
        for la, maior in ate.items():
            reserva.tirar(la, con.numeros[la], maior)
        maior = agora.execute("SELECT MAX(id) FROM vendas WHERE orcamento = 1 AND pendente = 0 AND prevenda_sac_id IS NULL AND id > ?", (ORCAMENTO_ESPELHO,)).fetchone()[0]
        if maior:
            reserva.tirar("PREVENDA", con.numeros["PREVENDA"], maior - ORCAMENTO_ESPELHO)
        log: list[str] = []
        pagamentos = _gerador(cur, "PAGTO", 0)
        _mesclar_vivo(fb, cur, agora, base, log)
        cur.execute("SELECT ID FROM PAGTO WHERE ID > ?", (pagamentos,))  # a "foto" só mostra os desta gravação
        daqui = cur.fetchall()
        numeros = numeros_de_la(cur)
        _anotar_envio(con, agora)
        fb.commit()
    except BaseException as e:
        with contextlib.suppress(Exception):
            fb.rollback()
        if reserva:
            with contextlib.suppress(Exception):
                reserva.devolver()
        raise _explicar(e) from e
    finally:
        with contextlib.suppress(Exception):
            fb.close()
    con._numeros = numeros
    con.executemany("INSERT OR IGNORE INTO pagamentos_enviados VALUES (?)", [(int(r[0]),) for r in daqui])
    for tabela in (*MESMO_NUMERO, "movimentos_cancelados", "produtos", "pessoas"):
        if tabela in SEM_SAC:
            continue
        con.executemany(f"UPDATE {tabela} SET sac_id = ? WHERE id = ? AND sac_id IS NOT ?",
                        [(s, i, s) for i, s in agora.execute(f"SELECT id, sac_id FROM {tabela}").fetchall()])
    for tabela in ("movimentos_bancarios", "movimentos_cancelados"):
        con.execute(f"UPDATE {tabela} SET alterado = 0 WHERE alterado = 1")
    con.executemany("UPDATE vendas SET prevenda_sac_id = ? WHERE id = ?",
                    agora.execute("SELECT prevenda_sac_id, id FROM vendas WHERE prevenda_sac_id IS NOT NULL").fetchall())


# se faltar luz (ou a rede cair) bem entre as duas gravações, a venda pode ter entrado lá sem o OpenSAC saber: esta anotação diz qual era
def _arquivo_envio(con) -> Path:
    return Path(con.execute("PRAGMA database_list").fetchone()[2]).with_suffix(".envio.json")


def _anotar_envio(con: Dupla, agora) -> None:
    novas = [[i, chave, round(total or 0, 2)] for i, chave, total in
             agora.execute("SELECT id, chave, total FROM vendas WHERE chave IS NOT NULL AND orcamento = 0").fetchall()]
    if novas:
        _arquivo_envio(con).write_text(json.dumps(novas), encoding="utf-8")


def conferir_envio(banco: str) -> None:
    """Depois de ler o Tecnobyte: a venda anotada que entrou lá ganha aqui a marca do envio, e repetir o envio não faz outra."""
    arquivo = Path(banco).with_suffix(".envio.json")
    if not arquivo.exists():
        return
    con = conectar(banco)
    try:
        for i, chave, total in json.loads(arquivo.read_text(encoding="utf-8") or "[]"):
            con.execute("UPDATE vendas SET chave = ? WHERE id = ? AND chave IS NULL AND ABS(total - ?) < 0.005 AND NOT EXISTS (SELECT 1 FROM vendas WHERE chave = ?)",
                        (chave, i, total, chave))
        con.commit()
    finally:
        con.close()
    arquivo.unlink(missing_ok=True)


def _explicar(e: BaseException) -> BaseException:
    texto = str(e).lower()
    if isinstance(e, (Refazer, ErroNegocio)):
        return e
    if isinstance(e, UnicodeEncodeError):  # emoji e letras de outros alfabetos não cabem no banco de lá
        return ErroNegocio(f"o Tecnobyte não aceita “{e.object[e.start:e.end]}” em nenhum texto: tire e tente de novo")
    if "lock" in texto or "deadlock" in texto or "concurrent update" in texto:
        return Refazer("preso")
    from opensac_core.tecnobyte import SemLigacao, caiu
    if caiu(e):
        return SemLigacao("a ligação com o Tecnobyte caiu no meio da gravação")
    if "primary or unique" in texto or "duplicate value" in texto:
        return ErroNegocio("o Tecnobyte recusou: já existe lá um registro com esse código, nome ou documento")
    if not isinstance(e, Exception):
        return e
    return ErroNegocio(f"o Tecnobyte recusou a gravação e nada foi mudado: {str(e).strip().splitlines()[-1][:200] if str(e).strip() else type(e).__name__}")


def _mesclar_vivo(fb, cur: Cursor, con, base, log: list[str]) -> None:
    """A mesma ordem e as mesmas regras da exportação (exportar_sac._mesclar), só com o que foi mexido."""
    origem = {"vendas": True, "desde": None}
    estoque_antes = _travar_estoque(cur, con, base)
    exp.abastecer_servicos(con)
    sairam = cad.exportar_listas(cur, con, base)
    por_pessoa, _r = cad.exportar_pessoas(cur, con, base, log)
    pessoa = {x["id"]: por_pessoa.get(x["pessoa_id"]) for x in con.execute("SELECT id, pessoa_id FROM clientes")}
    produto, _r = cad.exportar_produtos(fb, cur, con, base, log)
    cad.exportar_vinculos(cur, con, por_pessoa, produto, log)
    tabelas = cad.exportar_tabelas(cur, con, base, produto)
    cad.exportar_promocoes(cur, con, produto, tabelas)
    cad.exportar_cartoes(fb, cur, con, base, log)
    vendedor = exp._Vendedores(cur, con, por_pessoa)
    numeros = exp._abertas_concluidas(fb, cur, con)
    exp._vendas_novas(cur, con, pessoa, produto, vendedor, tabelas, log, numeros)
    exp._vendas_do_original(fb, cur, con, pessoa, produto, vendedor, origem)
    mov.exportar_orcamentos(cur, con, pessoa, vendedor, produto, tabelas)
    compras, _n = mov.exportar_compras(fb, cur, con, por_pessoa, produto, exp.MEIO, log)
    mov.exportar_contas(fb, cur, con, por_pessoa, compras, origem, exp.MEIO, log)
    exp._cartoes_recebidos(cur, con)
    exp._cheques(fb, con, log, cur)
    mov.exportar_devolucoes(cur, con, produto, log)
    mov.exportar_saidas(cur, con, produto)
    mov.exportar_ajustes(cur, con, produto)
    mov.exportar_inventarios(cur, con, produto, log)
    mov.exportar_conferencias(cur, con, produto, compras)
    mov.exportar_banco(cur, con, base, compras, log)
    cad.exportar_configuracoes(cur, con, base)
    cad.excluir_pessoas_removidas(fb, cur, con, base, log)
    cad.excluir_das_listas(fb, cur, sairam)
    _acertar_estoque(cur, con, base, produto, estoque_antes)


# ---------- estoque ----------
def _travar_estoque(cur: Cursor, con, base) -> dict[int, float]:
    """Segura os produtos em que o estoque vai mudar (ninguém vende o mesmo nesse instante) e anota quanto há lá."""
    antes = dict(base.execute("SELECT sac_id, estoque FROM produtos WHERE sac_id IS NOT NULL").fetchall())
    mudam = sorted(s for s, e in con.execute("SELECT sac_id, estoque FROM produtos WHERE sac_id IS NOT NULL") if s in antes and abs(antes[s] - e) > 0.0005)
    r = {}
    for s in mudam:
        cur.execute("UPDATE PRODUTO SET ESTOQUE = ESTOQUE WHERE ID = ?", (s,))
        r[s] = float(cur.um("SELECT ESTOQUE FROM PRODUTO WHERE ID = ?", (s,)) or 0)
    return r


def _acertar_estoque(cur: Cursor, con, base, produto: dict[int, int], havia: dict[int, float]) -> None:
    """Soma lá só a diferença feita aqui (o estoque de lá pode ter mudado). Vai por último: os ajustes mexem nele por gatilho."""
    antes = dict(base.execute("SELECT sac_id, estoque FROM produtos WHERE sac_id IS NOT NULL").fetchall())
    usuario = None
    for pid, estoque in con.execute("SELECT id, estoque FROM produtos").fetchall():
        sac = produto[pid]
        if sac in antes and sac not in havia:
            continue
        if sac not in antes and abs(estoque or 0) > 0.0005 and cur.um("SELECT ESTOQUE FROM PRODUTO WHERE ID = ?", (sac,)) == 0:
            usuario = usuario or cur.um("SELECT MIN(ID) FROM USUARIO WHERE ATIVO = 1")
            cur.inserir("AJUSTEESTOQUE", dataemissao=date.today(), produto_id=sac, qtd=round(estoque, 3), obs="ESTOQUE INICIAL", usuario_id=usuario)
        certo = round(havia.get(sac, 0.0) + (estoque or 0) - antes.get(sac, 0), 3)
        cur.execute("UPDATE PRODUTO SET ESTOQUE = ? WHERE ID = ? AND ESTOQUE <> ?", (certo, sac, certo))
