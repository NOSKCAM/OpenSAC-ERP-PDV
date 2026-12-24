"""Terminal com a última cópia do banco: trabalha com o servidor desligado e, quando ele volta, o que foi feito entra lá.

- Servidor: entrega ao terminal só os pedaços do arquivo que mudaram (`transmitir`) e recebe o que foi feito na cópia (`aplicar`).
- Cópia: gatilhos anotam cada linha gravada, como era e como ficou (`preparar`). Os registros novos nascem numa faixa de números só
  da cópia; ao entrar no servidor cada um ganha o número definitivo, e tudo que aponta para ele é acertado junto.

Cada operação entra inteira ou não entra, e uma vez só. O estoque soma a diferença. Se o servidor mudou o mesmo campo nesse meio
tempo, nada é gravado por cima: a operação fica para a pessoa conferir. Desligado por padrão.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import struct
import threading
import time
import uuid
import zlib
from datetime import datetime
from pathlib import Path

from opensac_core.servicos import ESPERANDO, ErroNegocio

BLOCO = 64 * 1024
MARCA_INICIO, FIM = b"OSC1", 0xFFFFFFFF
VENDAS_DE, FAIXA_DE, FAIXA = ESPERANDO + 500_000, 600_000_000, 1_000_000  # números provisórios: vendas e, por tabela, o resto
# não vão para o servidor: só valem no computador onde nascem, ou o servidor cuida deles
_FICAM = {"auditoria", "fila_impressao", "impressoras_remotas", "inscricoes_push", "vendas_rascunho", "vendas_esperando", "pagamentos_tef",
          "terminais_copia", "copia_completados", "copia_recebidas", "copia_numeros", "copia_mudancas", "copia_fila", "copia_info",
          "usuarios", "acesso_horarios", "acesso_liberacoes", "caixa_tecnobyte"}
_SOMAM = {("produtos", "estoque")}
# o mesmo registro cadastrado dos dois lados (mesmo CPF, mesmo nome de grupo): vale o do servidor
_MESMO = {"pessoas": "documento", "clientes": "documento", "fornecedores": "documento", "vendedores": "documento", "transportadores": "documento",
          "grupos_clientes": "nome", "classificacoes": "nome", "bandeiras_cartao": "nome", "administradoras_cartao": "nome"}
_NA_COPIA_NAO = ("/api/tecnobyte", "/api/backup", "/api/tef", "/api/boletos/registrar", "/api/boletos/conciliar", "/api/ajustar-geradores",
                 "/api/remoto", "/api/notificacoes", "/api/copia", "/api/imprimir", "/api/impressoras",
                 "/api/usuarios", "/api/acesso", "/api/trocar-senha")  # (usuários: só no servidor, para a fila não servir de porta de entrada)
AVISO_NAO = "Isto só dá para fazer com o servidor ligado (agora você está na última cópia do banco)."


class Aguarde(ErroNegocio):
    """O servidor ainda não pode receber (está ligando): o terminal tenta de novo daqui a pouco."""


def _da_copia(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and (FAIXA_DE < n < FAIXA_DE + 200 * FAIXA or VENDAS_DE < n < VENDAS_DE + 500_000)


# ---------- terminais autorizados (no servidor) ----------
def autorizar(con, nome: str, por: str) -> dict:
    chave = secrets.token_urlsafe(32)
    i = con.execute("INSERT INTO terminais_copia (nome, chave_hash, criado_em, criado_por) VALUES (?, ?, ?, ?)",
                    ((nome or "").strip()[:60] or "Terminal", hashlib.sha256(chave.encode()).hexdigest(),
                     datetime.now().isoformat(timespec="seconds"), por)).lastrowid
    con.commit()
    return {"id": i, "chave": chave}


def listar(con) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT id, nome, criado_em, criado_por, copia_em, recebido_em FROM terminais_copia ORDER BY nome")]


def cancelar(con, terminal_id: int) -> None:
    con.execute("DELETE FROM terminais_copia WHERE id = ?", (terminal_id,))
    con.commit()


def conferir(con, credencial: str) -> dict | None:
    """“id:chave” que o terminal guarda. None: não autorizado (ou cancelado)."""
    numero, _, chave = (credencial or "").partition(":")
    r = con.execute("SELECT * FROM terminais_copia WHERE id = ?", (int(numero),)).fetchone() if numero.isdigit() and len(numero) < 12 else None
    return dict(r) if r and chave and secrets.compare_digest(r["chave_hash"], hashlib.sha256(chave.encode()).hexdigest()) else None


# ---------- mandar a cópia ----------
def resumo(pedaco: bytes) -> bytes:
    return hashlib.blake2b(pedaco, digest_size=16).digest()


def marca(banco: str) -> str:
    """Muda quando o arquivo muda: sem mudança, o terminal nem recebe a cópia."""
    partes = []
    for fim in ("", "-wal"):
        try:
            st = os.stat(banco + fim)
            partes.append(f"{st.st_mtime_ns}.{st.st_size}")
        except OSError:
            partes.append("0.0")
    return "/".join(partes if not partes[1].endswith(".0") else partes[:1])


_ABERTOS: dict[str, object] = {}
_TRAVA_ENVIO = threading.Lock()  # uma cópia por vez: dois terminais juntos não disputam o disco do servidor


def _arquivo_para_ler(banco: str):
    """No Linux, fechar o arquivo soltaria as travas do SQLite deste processo: fica aberto. No Windows fecha (senão não dá para trocá-lo)."""
    if os.name == "nt":
        return open(banco, "rb", buffering=0)  # noqa: SIM115
    f = _ABERTOS.get(banco)
    if f is None or os.fstat(f.fileno()).st_ino != os.stat(banco).st_ino:
        f = _ABERTOS[banco] = open(banco, "rb", buffering=0)  # noqa: SIM115
    return f


def _parar(con, banco: str) -> bool:
    """Junta o que está no diário (WAL) ao arquivo e segura uma leitura: enquanto ela dura o arquivo não muda, e quem vende
    continua gravando (no diário)."""
    for _ in range(40):
        ocupado = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        if not ocupado:
            con.execute("BEGIN")
            con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
            if not Path(banco + "-wal").exists() or os.path.getsize(banco + "-wal") == 0:
                return True
            con.rollback()  # alguém gravou bem no meio
        time.sleep(0.05)
    return False


def transmitir(banco: str, resumos: bytes, escrever) -> None:
    """Manda os pedaços diferentes dos que o terminal tem (`resumos`: 16 bytes por pedaço)."""
    with _TRAVA_ENVIO:
        con = sqlite3.connect(banco, timeout=2, isolation_level=None)
        ao_lado = None
        try:
            if _parar(con, banco):
                origem, fechar, de_agora = _arquivo_para_ler(banco), os.name == "nt", marca(banco)
            else:  # movimento sem folga: uma cópia ao lado, que não depende de parar ninguém
                ao_lado = f"{banco}.envio"
                para = sqlite3.connect(ao_lado)
                try:
                    con.backup(para, pages=2000)
                finally:
                    para.close()
                origem, fechar, de_agora = open(ao_lado, "rb", buffering=0), True, ""  # noqa: SIM115
            try:
                escrever(MARCA_INICIO + struct.pack(">B", len(de_agora)) + de_agora.encode())
                _mandar(origem, os.fstat(origem.fileno()).st_size, resumos, escrever)
            finally:
                if fechar:
                    origem.close()
        finally:
            con.close()
            if ao_lado:
                Path(ao_lado).unlink(missing_ok=True)


def _mandar(origem, tamanho: int, resumos: bytes, escrever) -> None:
    escrever(struct.pack(">Q", tamanho))
    total, origem_pos = hashlib.blake2b(digest_size=16), 0
    origem.seek(0)
    for i in range((tamanho + BLOCO - 1) // BLOCO):
        falta = min(BLOCO, tamanho - origem_pos)
        pedaco = b""
        while len(pedaco) < falta:
            lido = origem.read(falta - len(pedaco))
            if not lido:
                raise OSError("o arquivo do banco encolheu durante a leitura")
            pedaco += lido
        origem_pos += falta
        r = resumo(pedaco)
        total.update(r)
        if resumos[i * 16:i * 16 + 16] != r:
            dados = zlib.compress(pedaco, 1)
            escrever(struct.pack(">II", i, len(dados)) + dados)
        if i % 64 == 63:
            time.sleep(0.002)  # computador fraco: deixa a venda passar na frente
    escrever(struct.pack(">I", FIM) + total.digest())


# ---------- a cópia, no terminal ----------
def _colunas(con, tabela: str) -> list[sqlite3.Row]:
    return con.execute(f"PRAGMA main.table_info({tabela})").fetchall()


def _tabelas(con) -> list[str]:
    return [r[0] for r in con.execute("SELECT name FROM main.sqlite_master WHERE type = 'table' ORDER BY name")
            if r[0] not in _FICAM and not r[0].startswith(("sqlite_", "espelho_"))]


def preparada(arquivo: str) -> bool:
    con = sqlite3.connect(arquivo)
    try:
        return con.execute("SELECT 1 FROM sqlite_master WHERE name = 'copia_info'").fetchone() is not None
    finally:
        con.close()


def preparar(arquivo: str) -> None:
    """Deixa a cópia pronta para trabalhar: ligações externas desligadas, faixa de números própria e tudo o que mudar anotado."""
    from opensac_core.db import conectar
    if preparada(arquivo):
        con = conectar(arquivo)
        try:  # o programa fechou no meio de uma gravação: o que já estava gravado vira uma operação
            fechar_operacao(con, "", "")
        finally:
            con.close()
        return
    con = conectar(arquivo)  # traz a cópia para o esquema deste programa, se o servidor for de outra versão
    try:
        config = dict(con.execute("SELECT chave, valor FROM configuracoes WHERE chave LIKE 'tecnobyte_%'").fetchall())
        mesmo = config.get("tecnobyte_ativo") == "1" and config.get("tecnobyte_mao_dupla") == "1"
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE configuracoes SET valor = '0' WHERE chave IN ('tecnobyte_ativo', 'tecnobyte_mao_dupla')")
        tabelas = _tabelas(con)
        versao = con.execute("PRAGMA schema_version").fetchone()[0]
        con.execute("PRAGMA writable_schema = ON")
        # (o arquivo de uma tabela com e sem AUTOINCREMENT é o mesmo; com ele, o próximo número sai da faixa escolhida abaixo)
        con.execute("UPDATE sqlite_master SET sql = replace(sql, 'id INTEGER PRIMARY KEY,', 'id INTEGER PRIMARY KEY AUTOINCREMENT,') "
                    f"WHERE type = 'table' AND name IN ({', '.join('?' * len(tabelas))})", tabelas)
        con.execute(f"PRAGMA schema_version = {versao + 1}")
        con.execute("PRAGMA writable_schema = OFF")
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
    con = conectar(arquivo)  # aberta de novo: enxerga as tabelas já trocadas
    try:
        con.execute("BEGIN IMMEDIATE")
        for n, tabela in enumerate(tabelas):
            inicio = VENDAS_DE if tabela == "vendas" else FAIXA_DE + n * FAIXA
            con.execute("DELETE FROM sqlite_sequence WHERE name = ?", (tabela,))
            con.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (tabela, inicio))
            _anotar_tudo(con, tabela)
        con.execute("CREATE TABLE copia_mudancas (n INTEGER PRIMARY KEY, tabela TEXT, op TEXT, antes TEXT, depois TEXT)")
        con.execute("CREATE TABLE copia_fila (n INTEGER PRIMARY KEY, id TEXT, dados TEXT)")
        con.execute("CREATE TABLE copia_info (chave TEXT PRIMARY KEY, valor TEXT)")
        con.executemany("INSERT INTO copia_info VALUES (?, ?)", (("rodada", uuid.uuid4().hex), ("mesmo_numero", "1" if mesmo else "0")))
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def _anotar_tudo(con, tabela: str) -> None:
    def linha(lado: str) -> str:
        campos = [f"CASE typeof({lado}.{c[1]}) WHEN 'blob' THEN json_quote('\x01' || hex({lado}.{c[1]})) ELSE json_quote({lado}.{c[1]}) END" for c in _colunas(con, tabela)]
        return "'[' || " + " || ',' || ".join(campos) + " || ']'"
    igual = " AND ".join(f"NEW.{c[1]} IS OLD.{c[1]}" for c in _colunas(con, tabela))
    for op, quando, antes, depois in (("I", "INSERT", "NULL", linha("NEW")), ("D", "DELETE", linha("OLD"), "NULL"),
                                      ("U", "UPDATE", linha("OLD"), linha("NEW"))):
        con.execute(f"CREATE TRIGGER copia_{tabela}_{op} AFTER {quando} ON {tabela} {f'WHEN NOT ({igual})' if op == 'U' else ''} BEGIN "
                    f"INSERT INTO copia_mudancas (tabela, op, antes, depois) VALUES ('{tabela}', '{op}', {antes}, {depois}); END")


def fabrica(arquivo: str) -> type[sqlite3.Connection]:
    """Conexão da cópia. Na loja com mão dupla, vale o jeito do Tecnobyte (cliente com o número da pessoa etc.)."""
    con = sqlite3.connect(arquivo)
    try:
        mesmo = con.execute("SELECT valor FROM copia_info WHERE chave = 'mesmo_numero'").fetchone()[0] == "1"
    finally:
        con.close()

    class Copia(sqlite3.Connection):
        mesmo_numero = mesmo

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.execute("PRAGMA recursive_triggers = ON")  # o que um INSERT OR REPLACE tira também é anotado

        def proximo_numero(self, _orcamento: bool) -> int:
            return self.execute("SELECT MAX(?, COALESCE((SELECT MAX(id) FROM vendas WHERE id > ?1 AND id < ?2), 0)) + 1",
                                (VENDAS_DE, VENDAS_DE + 500_000)).fetchone()[0]

        def proxima_pessoa(self) -> int:
            return self.execute("SELECT seq FROM sqlite_sequence WHERE name = 'pessoas'").fetchone()[0] + 1
    return Copia


def pode_na_copia(metodo: str, caminho: str) -> bool:
    return metodo != "POST" or not caminho.startswith(_NA_COPIA_NAO)


def esquecer_soltas(con) -> None:
    """Antes de cada operação: o que as consultas gravaram sozinhas (preço da promoção do dia...) o servidor faz por conta dele."""
    con.execute("DELETE FROM copia_mudancas")
    con.commit()


_NOMES = (("/api/vendas/estornar", "Cancelamento de venda"), ("/api/vendas/observacoes", "Observação de venda"), ("/api/vendas", "Venda"),
          ("/api/devolucoes", "Devolução"), ("/api/produtos/estoque", "Correção de estoque"), ("/api/produtos", "Produto"), ("/api/pessoas", "Pessoa"),
          ("/api/clientes", "Cliente"), ("/api/fornecedores", "Fornecedor"), ("/api/vendedores", "Vendedor"), ("/api/compras", "Compra"),
          ("/api/contas", "Conta"), ("/api/pagar", "Pagamento de conta"), ("/api/caixa", "Caixa"), ("/api/promocoes", "Promoção"),
          ("/api/configuracoes", "Configuração"), ("/api/inventarios", "Inventário"), ("/api/listas", "Lista"), ("/api/bancario", "Movimento bancário"),
          ("/api/cheques", "Cheque"), ("/api/baixas", "Baixa de estoque"), ("/api/boletos", "Boleto"),
          ("/api/tabelas-preco", "Tabela de preço"))


def _resumo(caminho: str, mudancas: list[dict]) -> str:
    nome = next((n for c, n in _NOMES if caminho.startswith(c)), "Alteração")
    for tabela, campos in (("vendas", ("total",)), ("produtos", ("descricao",)), ("pessoas", ("nome",)), ("clientes", ("nome",)), ("titulos", ("documento", "valor"))):
        for m in mudancas:
            if m["t"] == tabela:
                d = m["depois"] or m["antes"]
                partes = [f"R$ {d[c]:.2f}".replace(".", ",") if isinstance(d.get(c), float) else str(d[c]) for c in campos if d.get(c) not in (None, "")]
                if partes and not (tabela == "produtos" and nome == "Venda"):
                    return f"{nome}: {', '.join(partes)}"
    return nome


def fechar_operacao(con, login: str, caminho: str) -> None:
    """Depois de cada gravação: tudo o que ela mudou vira uma operação da fila."""
    linhas = con.execute("SELECT * FROM copia_mudancas ORDER BY n").fetchall()
    if not linhas:
        return
    colunas: dict[str, list[str]] = {}
    mudancas = []
    for r in linhas:
        t = r["tabela"]
        colunas.setdefault(t, [c[1] for c in _colunas(con, t)])
        mudancas.append({"t": t, "op": r["op"], **{lado: dict(zip(colunas[t], json.loads(r[lado]), strict=True)) if r[lado] else None for lado in ("antes", "depois")}})
    info = dict(con.execute("SELECT chave, valor FROM copia_info").fetchall())
    grupo = {"id": uuid.uuid4().hex, "rodada": info["rodada"], "quando": datetime.now().isoformat(timespec="seconds"), "login": login,
             "resumo": _resumo(caminho, mudancas), "mudancas": mudancas}
    con.execute("INSERT INTO copia_fila (id, dados) VALUES (?, ?)", (grupo["id"], json.dumps(grupo, ensure_ascii=False)))
    con.execute("DELETE FROM copia_mudancas")
    con.commit()


def quantas(con) -> int:
    return con.execute("SELECT COUNT(*) FROM copia_fila").fetchone()[0]


def ver_fila(con) -> list[dict]:
    return [json.loads(d) for d, in con.execute("SELECT dados FROM copia_fila ORDER BY n")]


def retirar(arquivo: str, guardar) -> None:
    """Passa a fila da cópia para `guardar(operações)`; só depois de guardadas elas saem daqui."""
    con = sqlite3.connect(arquivo)
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'copia_fila'").fetchone() is None:
            return
        linhas = con.execute("SELECT n, dados FROM copia_fila ORDER BY n").fetchall()
        if linhas:
            guardar([json.loads(d) for _n, d in linhas])
            con.execute("DELETE FROM copia_fila WHERE n <= ?", (linhas[-1][0],))
            con.commit()
    finally:
        con.close()


# ---------- receber o que foi feito na cópia (no servidor) ----------
class Conflito(ErroNegocio):
    pass


_PROVISORIO = re.compile(r"(?<!\d)(?:6\d{8}|800[5-9]\d{5})(?!\d)|(?<!\d)[5-9]\d{5} \(provisório\)")


class _Entrada:
    def __init__(self, con, grupo: dict, forcar: bool):
        self.con, self.grupo, self.forcar = con, grupo, forcar
        self.numeros = dict(con.execute("SELECT local, numero FROM copia_numeros WHERE rodada = ?", (grupo["rodada"],)).fetchall())
        self.novos: dict[int, int] = {}
        self.avisos: list[str] = []
        self.chaves: dict[str, tuple[list[str], list[str]]] = {}
        self.entraram: set[tuple] = set()  # as linhas criadas nesta operação
        self.do_servidor: dict[tuple, set] = {}  # campos que alguém mudou no servidor: não podem passar por “o servidor completou”

    def _da_tabela(self, tabela: str) -> tuple[list[str], list[str]]:
        """(colunas, colunas que identificam a linha)"""
        if tabela not in self.chaves:
            if not re.fullmatch(r"[a-z_0-9]+", tabela) or tabela in _FICAM or tabela.startswith(("sqlite_", "espelho_")):
                raise Conflito(f"tabela não aceita: {tabela[:40]}")
            info = _colunas(self.con, tabela)
            if not info:
                raise Conflito("o terminal está com uma versão mais nova do OpenSAC: atualize o servidor e tente de novo")
            self.chaves[tabela] = ([c[1] for c in info], [c[1] for c in sorted(info, key=lambda c: c[5]) if c[5]])
        return self.chaves[tabela]

    def _numero(self, local: int, exige: bool = True) -> int:
        n = self.novos.get(local) or self.numeros.get(local)
        if n is None and exige:
            raise Conflito("depende de outra operação que ainda não entrou (veja as anteriores)")
        return n or local

    def _texto(self, texto: str) -> str:
        if texto.startswith("\x01"):
            return texto

        def troca(m) -> str:
            t = m.group()
            local = ESPERANDO + int(t.split()[0]) if "prov" in t else int(t)
            n = self.novos.get(local) or self.numeros.get(local)
            return t if n is None else str(n)
        return _PROVISORIO.sub(troca, texto)

    def linha(self, tabela: str, dados: dict, sem: tuple = ()) -> dict:
        colunas, _ = self._da_tabela(tabela)
        if falta := [c for c in dados if c not in colunas]:
            raise Conflito(f"o terminal está com uma versão mais nova do OpenSAC (campo {falta[0][:40]}): atualize o servidor e tente de novo")
        saida = {}
        for c, v in dados.items():
            if c in sem:
                continue
            if _da_copia(v):
                v = self._numero(v)
            elif isinstance(v, str):
                v = bytes.fromhex(v[1:]) if v.startswith("\x01") else self._texto(v)
            saida[c] = v
        return saida

    def _achar(self, tabela: str, dados: dict):
        _, chave = self._da_tabela(tabela)
        if not chave:
            raise Conflito(f"não dá para identificar o registro em {tabela}")
        onde = " AND ".join(f"{c} IS ?" for c in chave)
        r = self.con.execute(f"SELECT * FROM {tabela} WHERE {onde}", [dados[c] for c in chave]).fetchone()
        return onde, [dados[c] for c in chave], dict(r) if r else None

    def _completados(self, tabela: str, chave: list) -> dict:
        """O que o próprio servidor preencheu quando este registro entrou (o número no Tecnobyte...): não é mudança de ninguém."""
        r = self.con.execute("SELECT campos FROM copia_completados WHERE rodada = ? AND tabela = ? AND chave = ?",
                             (self.grupo["rodada"], tabela, json.dumps(chave))).fetchone()
        return json.loads(r[0]) if r else {}

    def inserir(self, tabela: str, dados: dict) -> None:
        local = dados.get("id")
        novo = _da_copia(local)
        conhecido = self._numero(local, exige=False) if novo else local  # cliente com o número da pessoa: a pessoa já entrou
        d = self.linha(tabela, dados, sem=("id",) if novo else ())
        if tabela == "vendas" and d.get("chave") and (ja := self.con.execute("SELECT id FROM vendas WHERE chave = ?", (d["chave"],)).fetchone()):
            raise _JaEntrou(ja[0])
        campo = _MESMO.get(tabela)
        if novo and conhecido == local and campo and d.get(campo):
            ja = self.con.execute(f"SELECT id FROM {tabela} WHERE {campo} = ? COLLATE NOCASE ORDER BY id LIMIT 1", (d[campo],)).fetchone()
            if ja:  # o mesmo cadastro foi feito nos dois lados
                self._anotar(local, ja[0])
                self.avisos.append(f"{d.get('nome') or d[campo]} já existia no servidor: ficou o cadastro de lá")
                return
        if novo and conhecido != local:
            d = {"id": conhecido, **d}
            if self.con.execute(f"SELECT 1 FROM {tabela} WHERE id = ?", (conhecido,)).fetchone():
                return  # a ficha dessa pessoa já existia lá
        if tabela == "produtos" and self.con.execute("SELECT 1 FROM produtos WHERE codigo = ?", (d["codigo"],)).fetchone():
            from opensac_core.cadastros import proximo_codigo_produto
            codigo = proximo_codigo_produto(self.con)
            self.avisos.append(f"{d['descricao']}: o código {d['codigo']} já era de outro produto no servidor e virou {codigo}")
            d["codigo"] = codigo
        if tabela == "vendas" and novo and "id" not in d:
            from opensac_core.servicos import _numero_novo
            # (a venda em aberto já tem número de venda; só o orçamento segue a numeração de orçamentos)
            if n := _numero_novo(self.con, bool(d.get("orcamento") and not d.get("pendente"))):
                d = {"id": n, **d}
        if "id" in d:  # a venda em aberto concluída sai e entra de novo com o mesmo número: continua a mesma no Tecnobyte
            d.update({c: v for c, v in self._completados(tabela, [d["id"]]).items() if d.get(c) is None})
        if novo and "id" not in d and tabela in ("clientes", "fornecedores", "vendedores", "transportadores"):
            from opensac_core.cadastros import (
                _proxima_pessoa,
                numero_do_papel,
                proximo_codigo_cliente,
            )
            codigo = proximo_codigo_cliente(self.con) if tabela == "clientes" else None
            if codigo or (codigo := numero_do_papel(self.con, tabela, _proxima_pessoa(self.con))):
                d = {"id": codigo, **d}
        if not novo and self._da_tabela(tabela)[1]:
            onde, valores, atual = self._achar(tabela, d)
            if atual is not None:
                if self.forcar or _iguais(atual, d):
                    self.con.execute(f"UPDATE {tabela} SET {', '.join(f'{c} = ?' for c in d)} WHERE {onde}", [*d.values(), *valores])
                    return
                raise Conflito(f"este registro já foi criado no servidor ({_nome(tabela)})")
        cur = self.con.execute(f"INSERT INTO {tabela} ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))
        if novo:
            self._anotar(local, d.get("id") or cur.lastrowid)
        if "id" in dados:
            self.entraram.add((tabela, json.dumps([d.get("id") or cur.lastrowid])))

    def _anotar(self, local: int, numero: int) -> None:
        self.novos[local] = numero

    def alterar(self, tabela: str, antes: dict, depois: dict) -> None:
        mudou = {c: v for c, v in depois.items() if not _igual(v, antes.get(c))}
        chave = self.linha(tabela, {c: antes[c] for c in self._da_tabela(tabela)[1]})
        era, fica = self.linha(tabela, {c: antes[c] for c in mudou}), self.linha(tabela, mudou)
        onde, valores, atual = self._achar(tabela, chave)
        if atual is None:
            raise Conflito(f"este registro foi excluído no servidor ({_nome(tabela)})")
        nossos = self._completados(tabela, valores)
        for c, v in self.linha(tabela, {c: v for c, v in antes.items() if not _da_copia(v)}).items():
            if (tabela, json.dumps(valores)) not in self.entraram and not _igual(atual[c], v) and not (c in nossos and _igual(atual[c], nossos[c])):
                self.do_servidor.setdefault((tabela, json.dumps(valores)), set()).add(c)
        for c in list(fica):
            if (tabela, c) in _SOMAM:
                fica[c] = round((atual[c] or 0) + (fica[c] or 0) - (era[c] or 0), 3)
            elif not self.forcar and not _igual(atual[c], era[c]) and not _igual(atual[c], fica[c]) and not (c in nossos and _igual(atual[c], nossos[c])):
                raise Conflito(f"o servidor também mudou {_nome(tabela)}, campo {c.replace('_', ' ')}: lá está “{_curto(atual[c])}”, aqui ficou “{_curto(fica[c])}”")
        self.con.execute(f"UPDATE {tabela} SET {', '.join(f'{c} = ?' for c in fica)} WHERE {onde}", [*fica.values(), *valores])

    def excluir(self, tabela: str, antes: dict) -> None:
        d = self.linha(tabela, antes)
        onde, valores, atual = self._achar(tabela, d)
        if atual is None:
            return
        nossos = self._completados(tabela, valores)
        diferentes = [c for c in d if (tabela, c) not in _SOMAM and not _igual(atual[c], d[c]) and not (c in nossos and _igual(atual[c], nossos[c]))]
        if diferentes and not self.forcar:
            raise Conflito(f"o servidor mudou {_nome(tabela)} que foi excluído aqui (campo {diferentes[0].replace('_', ' ')})")
        self.con.execute(f"DELETE FROM {tabela} WHERE {onde}", valores)


class _JaEntrou(Exception):
    def __init__(self, numero: int):
        self.numero = numero


def _igual(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6
    return a == b


def _iguais(atual: dict, d: dict) -> bool:
    return all(_igual(atual.get(c), v) for c, v in d.items())


def _curto(v) -> str:
    return "vazio" if v in (None, "") else str(v)[:40]


def _nome(tabela: str) -> str:
    return {"produtos": "o produto", "pessoas": "a pessoa", "clientes": "o cliente", "fornecedores": "o fornecedor", "vendas": "a venda",
            "itens_venda": "os itens da venda", "titulos": "a conta", "compras": "a compra", "caixas": "o caixa", "configuracoes": "a configuração",
            "usuarios": "o usuário", "promocoes": "a promoção"}.get(tabela, tabela.replace("_", " "))


def _ordem(mudancas: list[dict]) -> list[dict]:
    """A pessoa nova entra antes do cliente dela (que usa o mesmo número); o resto, na ordem em que foi feito."""
    pessoas = [m for m in mudancas if m["t"] == "pessoas" and m["op"] == "I"]
    return pessoas + [m for m in mudancas if m not in pessoas] if pessoas else mudancas


def aplicar(con, grupo: dict, terminal: dict, forcar: bool = False, do_servidor: dict | None = None) -> dict:
    """Grava uma operação inteira, numa transação. `con` pode ser a conexão da mão dupla: vai junto para o Tecnobyte."""
    ja = con.execute("SELECT resposta FROM copia_recebidas WHERE grupo = ?", (grupo["id"],)).fetchone()
    if ja:
        return json.loads(ja[0])
    if not con.in_transaction:
        con.execute("BEGIN IMMEDIATE")
    con.execute("PRAGMA defer_foreign_keys = ON")
    e = _Entrada(con, grupo, forcar)
    try:
        for m in _ordem(grupo["mudancas"]):
            if m["op"] == "I":
                e.inserir(m["t"], m["depois"])
            elif m["op"] == "U":
                e.alterar(m["t"], m["antes"], m["depois"])
            else:
                e.excluir(m["t"], m["antes"])
    except _JaEntrou as repetida:  # o servidor já tinha gravado esta venda antes de desligar
        con.rollback()
        con.execute("BEGIN IMMEDIATE")
        e.novos = {m["depois"]["id"]: repetida.numero for m in grupo["mudancas"] if m["t"] == "vendas" and m["op"] == "I" and _da_copia(m["depois"]["id"])}
        e.avisos = [f"a venda {repetida.numero} já estava no servidor"]
    except sqlite3.IntegrityError as erro:
        raise Conflito(f"o servidor já tem um registro igual ou ligado a este ({erro})") from None
    if do_servidor is not None:
        do_servidor.update(e.do_servidor)
    vendas = [n for m in grupo["mudancas"] if m["t"] == "vendas" and m["op"] == "I" and (n := e.novos.get(m["depois"]["id"]))]
    resposta = {"ok": True, "vendas": vendas, "avisos": e.avisos}
    agora = datetime.now().isoformat(timespec="seconds")
    con.executemany("INSERT OR REPLACE INTO copia_numeros (rodada, local, numero) VALUES (?, ?, ?)", [(grupo["rodada"], a, b) for a, b in e.novos.items()])
    con.execute("INSERT INTO copia_recebidas (grupo, terminal_id, quando, resposta) VALUES (?, ?, ?, ?)",
                (grupo["id"], terminal["id"], agora, json.dumps(resposta, ensure_ascii=False)))
    con.execute("UPDATE terminais_copia SET recebido_em = ? WHERE id = ?", (agora, terminal["id"]))
    try:
        con.commit()
    except sqlite3.IntegrityError as erro:
        raise Conflito(f"falta no servidor um registro ligado a este ({erro})") from None
    return resposta


def lembrar(con, grupo: dict, do_servidor: dict) -> None:
    """Depois de a operação entrar: anota os campos que o servidor completou sozinho, para a próxima não achar que alguém mexeu."""
    e = _Entrada(con, grupo, False)
    ultimas: dict[tuple, dict] = {}
    for m in grupo["mudancas"]:
        if m["op"] != "D":
            d = e.linha(m["t"], m["depois"])
            ultimas[m["t"], json.dumps([d[c] for c in e._da_tabela(m["t"])[1]])] = d
    for (tabela, chave), d in ultimas.items():
        _onde, _valores, atual = e._achar(tabela, d)
        campos = {c: atual[c] for c in d if not _igual(atual[c], d[c]) and not isinstance(atual[c], bytes)
                  and c not in do_servidor.get((tabela, chave), ())} if atual else {}
        con.execute("INSERT OR REPLACE INTO copia_completados (rodada, tabela, chave, campos) VALUES (?, ?, ?, ?)",
                    (grupo["rodada"], tabela, chave, json.dumps(campos, ensure_ascii=False)))
    con.commit()
