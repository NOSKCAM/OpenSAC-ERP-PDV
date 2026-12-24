"""Filtro SQL (manual: Menu Ferramentas > Filtro SQL): o administrador escreve a condição em SQL
(ex.: `estoque < estoque_minimo`) e a tela fica só com os registros que a satisfazem.

Segurança: roda numa conexão só de leitura (arquivo aberto em modo ro + query_only), com um "porteiro"
(authorizer) do SQLite que só deixa ler; tabelas de usuários, auditoria e configurações ficam de fora,
e a consulta é interrompida se passar do tempo. Nada pode ser alterado por aqui."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from urllib.parse import quote

TABELAS = {"produtos": "produtos", "pessoas": "pessoas"}  # tela -> tabela filtrada
_PROIBIDAS = {"usuarios", "auditoria", "configuracoes", "configuracao", "sessoes"}
_FUNCOES_PROIBIDAS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"}
LIMITE = 50000
TEMPO_MAXIMO = 3.0  # segundos


class FiltroInvalido(ValueError):
    pass


def _porteiro(acao, arg1, arg2, _banco, _gatilho):
    """Só leitura. arg1/arg2 variam com a ação (tabela/coluna na leitura, nome na função)."""
    if acao == sqlite3.SQLITE_SELECT or acao == getattr(sqlite3, "SQLITE_RECURSIVE", -1):
        return sqlite3.SQLITE_OK
    if acao == sqlite3.SQLITE_READ:
        tabela, coluna = (arg1 or "").lower(), (arg2 or "").lower()
        if tabela in _PROIBIDAS or tabela.startswith("sqlite_") or "senha" in coluna or "token" in coluna:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    if acao == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_DENY if (arg2 or "").lower() in _FUNCOES_PROIBIDAS else sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def abrir_leitura(caminho_banco: str, segundos: float) -> sqlite3.Connection:
    """Conexão só de leitura com o porteiro; o comando é interrompido depois de `segundos` (não trava o servidor)."""
    uri = f"file:{quote(str(Path(caminho_banco).resolve()))}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5, check_same_thread=False)
    con.execute("PRAGMA query_only = ON")
    con.set_authorizer(_porteiro)
    fim = time.monotonic() + segundos
    con.set_progress_handler(lambda: 1 if time.monotonic() > fim else 0, 10000)
    return con


def filtrar(caminho_banco: str, tela: str, expressao: str) -> list[int]:
    """Ids dos registros da tela cuja condição SQL é verdadeira (no máximo LIMITE)."""
    tabela = TABELAS.get(tela)
    if tabela is None:
        raise FiltroInvalido(f"o Filtro SQL não está disponível em “{tela}”")
    expressao = (expressao or "").strip()
    if not expressao:
        raise FiltroInvalido("escreva a condição, por exemplo: estoque < estoque_minimo")
    if len(expressao) > 2000:
        raise FiltroInvalido("condição muito longa (máximo 2000 letras)")
    con = abrir_leitura(caminho_banco, TEMPO_MAXIMO)
    try:
        cur = con.execute(f"SELECT id FROM {tabela} WHERE ({expressao})")
        return [r[0] for r in cur.fetchmany(LIMITE)]
    except sqlite3.OperationalError as e:
        texto = str(e)
        if "interrupted" in texto:
            raise FiltroInvalido(f"a consulta passou de {TEMPO_MAXIMO:.0f} segundos e foi interrompida") from e
        if "not authorized" in texto or "prohibited" in texto:
            raise FiltroInvalido("o Filtro SQL só pode ler dados de cadastro e movimento") from e
        raise FiltroInvalido(f"condição inválida: {texto}") from e
    except (sqlite3.Error, sqlite3.Warning) as e:  # Warning: mais de um comando de uma vez
        raise FiltroInvalido(f"condição inválida: {e}") from e
    finally:
        con.close()
