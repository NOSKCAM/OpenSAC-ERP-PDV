"""Modo sozinho: o mesmo servidor rodando dentro do navegador (Pyodide), sem rede e sem outro computador.

O app manda cada pedido para cá em vez de mandar pela internet; as rotas, as regras e o banco são os mesmos do servidor.
Quem chama é web/sozinho/motor.js. Nada aqui é usado pelo servidor da loja."""
import hashlib
import io
import json
import os
import secrets
import sqlite3
import threading
import zipfile
import zlib
from http import HTTPStatus
from pathlib import Path

from opensac_core.servicos import ErroNegocio


class FaltaChave(BaseException):
    """O navegador só faz esta conta (PBKDF2) de modo assíncrono: o pedido para, o motor calcula e pede de novo.
    É BaseException para nenhuma rota engolir; a gravação em andamento é desfeita quando a conexão fecha."""


_chaves: dict[tuple, bytes] = {}
_sorteio = os.urandom
_sorteados: list[bytes] = []  # o que o pedido sorteou antes de parar: a repetição recebe os mesmos números (senão o sal mudaria sempre)
_posicao = 0


def comecar(repetindo: bool = False) -> None:
    """Início de um pedido; `repetindo` = o mesmo pedido de novo, agora com a chave calculada."""
    global _posicao
    _posicao = 0
    if not repetindo:
        _sorteados.clear()


def _sortear(tamanho: int) -> bytes:
    global _posicao
    if _posicao == len(_sorteados) or len(_sorteados[_posicao]) != tamanho:
        del _sorteados[_posicao:]
        _sorteados.append(_sorteio(tamanho))
    _posicao += 1
    return _sorteados[_posicao - 1]


def _pbkdf2(nome, senha, sal, voltas, dklen=None):
    pedido = (nome, bytes(senha).hex(), bytes(sal).hex(), voltas, dklen or hashlib.new(nome).digest_size)
    if pedido not in _chaves:
        raise FaltaChave(json.dumps(pedido))
    return _chaves[pedido]


def guardar_chave(pedido: str, resultado: str) -> None:
    if len(_chaves) > 50:
        _chaves.clear()
    _chaves[tuple(json.loads(pedido))] = bytes.fromhex(resultado)


class ConexaoNavegador(sqlite3.Connection):
    """O navegador não tem memória dividida entre programas (WAL, mmap): usa o diário comum, que também é seguro."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        super().execute("PRAGMA journal_mode = TRUNCATE")
        super().execute("PRAGMA temp_store = MEMORY")

    def execute(self, sql, *a):
        if sql.lstrip()[:20].upper().startswith("PRAGMA"):
            nome = sql.split("PRAGMA", 1)[-1].strip().lower()
            if nome.startswith(("journal_mode", "mmap_size")) and "=" in nome:
                sql = "PRAGMA journal_mode"
            elif nome.startswith("synchronous"):
                sql = "PRAGMA synchronous = FULL"  # sem WAL, FULL é o que garante a venda se fecharem o navegador
        return super().execute(sql, *a)


class _SemRede:
    """No lugar do servidor de rede: guarda o tratador de pedidos e não abre porta nenhuma."""

    def __init__(self, endereco, tratador, *_a, **_k):
        self.server_address, self.tratador = endereco, tratador

    def __getattr__(self, _nome):
        return lambda *a, **k: None


class Programa:
    def __init__(self, banco: str):
        from opensac_core import servicos
        from opensac_core.db import conectar
        from opensac_server import app
        self.banco, self.conectar = banco, conectar
        con = conectar(banco)
        try:
            self.novo = con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 0
            servicos.garantir_usuario_padrao(con)
        finally:
            con.close()
        original, app.ThreadingHTTPServer = app.ThreadingHTTPServer, _SemRede
        try:
            self.srv = app.criar_servidor(banco)
        finally:
            app.ThreadingHTTPServer = original
        self.estado = self.srv.estado
        self._sessoes = Path(banco).with_name("sessoes.json")
        self._voltar_sessoes()

    # ---------- a sessão continua depois de fechar e abrir o app ----------
    def _voltar_sessoes(self) -> None:
        from opensac_core import usuarios
        from opensac_server.app import Sessao
        try:
            guardadas = json.loads(self._sessoes.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        con = self.conectar(self.banco)
        try:
            for token, login in guardadas.items():
                try:
                    papel, permissoes, desconto, ativo = usuarios.dados_do_login(con, login)
                except Exception:  # usuário excluído ou banco trocado: entra de novo
                    continue
                if ativo:
                    self.estado.sessoes[token] = Sessao(login, papel, permissoes, desconto, "app")
        finally:
            con.close()

    def _guardar_sessoes(self) -> None:
        texto = json.dumps({t: s.login for t, s in self.estado.sessoes.items()})
        if not self._sessoes.exists() or self._sessoes.read_text(encoding="utf-8") != texto:
            self._sessoes.write_text(texto, encoding="utf-8")

    def pedir(self, metodo: str, caminho: str, corpo: bytes = b"", token: str = ""):
        """Um pedido do app. Devolve (código, tipo do conteúdo, bytes)."""
        cab = [f"{metodo} {caminho} HTTP/1.1", "Host: localhost", "Content-Type: application/json", f"Content-Length: {len(corpo)}", "Connection: close"]
        if token:
            cab.append(f"Authorization: Bearer {token}")
        t = self.srv.tratador.__new__(self.srv.tratador)
        t.client_address, t.server, t.request = ("127.0.0.1", 0), self.srv, None
        t.rfile, t.wfile = io.BytesIO("\r\n".join([*cab, "", ""]).encode("utf-8") + bytes(corpo)), io.BytesIO()
        t.handle()
        if metodo != "GET":
            self._guardar_sessoes()
        topo, _, dados = t.wfile.getvalue().partition(b"\r\n\r\n")
        linhas = topo.decode("latin-1").split("\r\n")
        codigo = int(linhas[0].split(" ")[1]) if linhas[0] else int(HTTPStatus.INTERNAL_SERVER_ERROR)
        tipo = next((x.split(":", 1)[1].strip() for x in linhas[1:] if x.lower().startswith("content-type:")), "application/json")
        return codigo, tipo, dados


def preparar_navegador() -> None:
    """Ajustes que só valem dentro do navegador. Chamar antes de importar o resto do programa."""
    from opensac_core import db
    hashlib.pbkdf2_hmac, os.urandom = _pbkdf2, _sortear
    secrets.token_hex = lambda n=32: _sortear(n).hex()
    db.conectar.__defaults__ = (*db.conectar.__defaults__[:-1], ConexaoNavegador)
    threading.Thread.start = lambda self: None  # o navegador não cria tarefas paralelas: o que é de fundo o motor chama na hora certa


def ligar(banco: str) -> Programa:
    return Programa(banco)


# ---------- trazer os dados de outro programa ----------
TROCAR = 1 << 20


def _copiar(de, para, conferir: str | None = None) -> None:
    h = hashlib.sha256()
    while bloco := de.read(TROCAR):
        para.write(bloco)
        h.update(bloco)
    if conferir and h.hexdigest() != conferir:
        raise ErroNegocio("O arquivo está estragado (a conferência não bateu). Use outra cópia.")


def _banco_do_backup(arquivo: str, novo: str, modelo_ao_lado: str = "/loja.db") -> None:
    """Põe em `novo` o banco que está dentro do backup do OpenSAC: .zip, .db ou .bkp (o arquivo único).
    O backup do Tecnobyte que vem no arquivo único fica ao lado de `modelo_ao_lado`; o motor guarda para a volta."""
    from opensac_vault import unico
    from opensac_vault.backup import NOME_BANCO, NOME_MANIFESTO
    inicio = open(arquivo, "rb")  # noqa: SIM115 - fechado abaixo, em qualquer caminho
    with inicio:
        cabeca = inicio.read(16)
        if indice := unico._indice(arquivo):
            if indice["copia"][2] != ".zip":
                raise ErroNegocio("Este backup tem senha. No computador, tire a senha do backup, faça outro e traga o novo.")
            import tempfile
            unico.tirar_modelo(arquivo, modelo_ao_lado)
            with tempfile.TemporaryDirectory() as pasta:
                _banco_do_backup(str(unico.tirar_copia(arquivo, Path(pasta))), novo)
            return
        if cabeca.startswith(b"OSACBK1"):
            raise ErroNegocio("Este backup tem senha. No computador, tire a senha do backup, faça outro e traga o novo.")
        with open(novo, "wb") as para:
            if cabeca.startswith(b"SQLite format 3"):
                inicio.seek(0)
                _copiar(inicio, para)
                return
            try:
                with zipfile.ZipFile(inicio) as z:
                    soma = json.loads(z.read(NOME_MANIFESTO))["sha256"]
                    with z.open(NOME_BANCO) as de:
                        _copiar(de, para, soma)
            except (zipfile.BadZipFile, zlib.error, EOFError, KeyError, TypeError, ValueError):
                raise ErroNegocio("Este arquivo não é um backup do OpenSAC. Se ele veio do Tecnobyte, escolha Tecnobyte.") from None


def qr(texto: str) -> str:
    from opensac_core import pix
    return json.dumps(pix.matriz_qr(texto))


def fotografar(banco: str, destino: str) -> str:
    """Cópia exata do banco parado (nenhum pedido em andamento) para o motor compactar com calma. Devolve a soma de conferência."""
    h = hashlib.sha256()
    with open(banco, "rb") as de, open(destino, "wb") as para:
        for bloco in iter(lambda: de.read(1 << 20), b""):
            para.write(bloco)
            h.update(bloco)
    return h.hexdigest()


def voltar(copia: str, modelo: str, pasta: str, progresso) -> str:
    """Gera em pasta/saida.bkp o arquivo único: abre no Tecnobyte e no OpenSAC do computador (sozinho/volta.js)."""
    from opensac_vault import fbk_volta, unico
    from opensac_vault.firebird import ErroFirebird
    progresso("Abrindo a cópia…")
    _banco_do_backup(copia, f"{pasta}/loja.db")
    try:
        r = fbk_volta.exportar(modelo, f"{pasta}/loja.db", f"{pasta}/saida.bkp", pasta, progresso)
    except ErroFirebird as e:
        raise ErroNegocio(str(e)[:1].upper() + str(e)[1:]) from None
    if r["diferencas"]:
        raise ErroNegocio("A conferência com o Tecnobyte achou diferença: " + "; ".join(r["diferencas"][:3]))
    progresso("Juntando a cópia do OpenSAC…")
    unico._juntar(Path(f"{pasta}/saida.bkp"), Path(copia), Path(modelo))
    return json.dumps({"vendas": r["vendas_novas"], "linhas": r["linhas"], "avisos": r["avisos"][:30]}, ensure_ascii=False)


def trazer(origem: str, arquivo: str, novo: str, temporario: str, progresso) -> str:
    """Monta em `novo` o banco com os dados do backup escolhido. O banco em uso não é tocado: quem troca é o motor, no fim."""
    from opensac_core.db import conectar
    if origem == "tecnobyte":
        from opensac_core import servicos
        from opensac_vault import fbk_puro, importar_sac
        from opensac_vault.firebird import ErroFirebird
        open(novo, "wb").close()
        open(temporario, "wb").close()
        try:
            fb = fbk_puro.abrir(arquivo, temporario, progresso)
        except ErroFirebird as e:
            raise ErroNegocio(f"Não consegui ler o backup do Tecnobyte: {e}") from None
        try:
            con = conectar(novo)
            try:
                servicos.garantir_usuario_padrao(con)
                r = importar_sac.importar_aberto(fb, con, progresso=lambda t: progresso("Trazendo " + str(t).strip()))
                con.commit()
            finally:
                con.close()
        finally:
            fb.close()
            open(temporario, "wb").close()
        return json.dumps({"produtos": r["produtos"], "clientes": r["clientes"], "vendas": r["vendas"], "avisos": r["avisos"][:30]}, ensure_ascii=False)
    progresso("Copiando os dados…")
    _banco_do_backup(arquivo, novo)
    with open(novo, "r+b") as f:  # o banco do computador usa WAL, que o navegador não tem; a cópia já vem completa, só muda a marca
        if not f.read(16).startswith(b"SQLite format 3"):
            raise ErroNegocio("Este arquivo não é um backup do OpenSAC.")
        f.seek(18)
        f.write(b"\x01\x01")
    progresso("Conferindo…")
    try:
        con = ConexaoNavegador(novo)
        try:
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ErroNegocio("O arquivo está estragado. Use outra cópia.")
            if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name IN ('produtos', 'vendas', 'usuarios')").fetchone()[0] != 3:
                raise ErroNegocio("Este arquivo não é um banco do OpenSAC.")
        finally:
            con.close()
        con = conectar(novo)
    except (sqlite3.DatabaseError, UnicodeDecodeError):
        raise ErroNegocio("O arquivo está estragado. Use outra cópia.") from None
    try:
        r = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("produtos", "clientes", "vendas")}
    finally:
        con.close()
    return json.dumps({**r, "avisos": []})
