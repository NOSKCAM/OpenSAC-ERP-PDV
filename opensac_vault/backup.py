"""OpenSAC-Vault: backup e restauração do banco do OpenSAC-Core.

Gera um arquivo .zip com o banco (cópia consistente via API de backup do SQLite)
e um manifesto com data e checksum. A restauração confere o checksum antes de sobrescrever.
"""
import hashlib
import json
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

NOME_BANCO = "opensac.db"
NOME_MANIFESTO = "manifesto.json"


class ErroBackup(Exception):
    pass


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def fazer_backup(banco: Path, destino_zip: Path) -> Path:
    if not banco.exists():
        raise ErroBackup(f"banco não encontrado: {banco}")
    tmp = destino_zip.with_suffix(".tmp.db")
    origem = sqlite3.connect(banco)
    try:
        copia = sqlite3.connect(tmp)
        origem.backup(copia)
        copia.close()
    finally:
        origem.close()
    manifesto = {
        "criado_em": datetime.now().isoformat(timespec="seconds"),
        "sha256": _sha256(tmp),
        "banco": NOME_BANCO,
    }
    with zipfile.ZipFile(destino_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(tmp, NOME_BANCO)
        zf.writestr(NOME_MANIFESTO, json.dumps(manifesto, indent=2))
    tmp.unlink()
    return destino_zip


def conferir_banco(caminho: Path) -> None:
    """A cópia abre e está inteira? Só leitura; falha vira ErroBackup."""
    try:
        con = sqlite3.connect(caminho)
        try:
            resultado = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        raise ErroBackup(f"o arquivo não é um banco de dados válido: {e}") from e
    if resultado != "ok":
        raise ErroBackup(f"a cópia não passou na conferência: {resultado}")


def banco_em_uso(banco: Path) -> bool:
    """Alguém (o servidor, por exemplo) está com o banco aberto? Só dá para sair do modo WAL quando ninguém mais usa.
    De quebra, junta ao arquivo principal o que ainda estava no -wal."""
    if not banco.exists():
        return False
    con = sqlite3.connect(banco, timeout=1.5)
    try:
        con.execute("PRAGMA journal_mode = DELETE").fetchone()
        con.execute("BEGIN EXCLUSIVE")
        con.rollback()
    except sqlite3.OperationalError as e:
        return "locked" in str(e) or "busy" in str(e)
    except sqlite3.DatabaseError:
        return False  # banco estragado: é justamente quando se precisa restaurar
    finally:
        con.close()
    return False


def trocar_banco(novo: Path, destino: Path) -> Path | None:
    """Põe `novo` no lugar de `destino`, guardando o atual ao lado. Se der errado no meio, volta tudo como estava."""
    guardado = None
    if destino.exists():
        guardado = destino.with_name(f"{destino.stem}-antes-{datetime.now():%Y%m%d-%H%M%S}{destino.suffix}")
        destino.rename(guardado)
    sobras = []
    try:
        for ponta in ("-wal", "-shm"):  # sobras do banco antigo não podem ser aplicadas sobre o restaurado
            sobra = Path(str(destino) + ponta)
            if sobra.exists():
                sobra.rename(str(guardado or destino) + (ponta if guardado else ponta + ".velho"))
                sobras.append((Path(str(guardado or destino) + (ponta if guardado else ponta + ".velho")), sobra))
        novo.replace(destino)
    except OSError:
        if guardado:
            guardado.replace(destino)
        for agora, antes in sobras:
            agora.replace(antes)
        raise
    return guardado


def restaurar_backup(arquivo_zip: Path, banco_destino: Path) -> None:
    with zipfile.ZipFile(arquivo_zip) as zf:
        manifesto = json.loads(zf.read(NOME_MANIFESTO))
        tmp = banco_destino.with_suffix(".restaurando.db")
        with zf.open(NOME_BANCO) as origem, open(tmp, "wb") as destino:
            destino.write(origem.read())
    if _sha256(tmp) != manifesto["sha256"]:
        tmp.unlink()
        raise ErroBackup("checksum não confere: backup corrompido, banco original mantido")
    for lixo in ("-wal", "-shm"):  # sobras do banco antigo (modo WAL) não podem ser aplicadas sobre o restaurado
        Path(str(banco_destino) + lixo).unlink(missing_ok=True)
    tmp.replace(banco_destino)
