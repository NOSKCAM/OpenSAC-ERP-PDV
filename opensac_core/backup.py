"""Backup automático diário do banco (liga/desliga em Configurações)."""
import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from opensac_core import configuracao
from opensac_core.servicos import ErroNegocio

PREFIXO = "opensac-"
MAGICA = b"OSACBK1"          # cabeçalho do backup criptografado
SO_OPENSAC, NOS_DOIS = " (so OpenSAC)", " (OpenSAC e Tecnobyte)"  # no nome, para saber em qual programa cada cópia restaura
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}


def _derivar(senha: str, sal: bytes) -> bytes:
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, **SCRYPT)


def _aesgcm(chave: bytes):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise ErroNegocio("backup criptografado precisa do pacote 'cryptography' (pip install cryptography)") from None
    return AESGCM(chave)


def definir_senha(con, senha: str) -> None:
    """Guarda só a chave derivada (scrypt), nunca a senha. Quem tem a senha abre qualquer backup."""
    if len(senha) < 10:
        raise ErroNegocio("a senha do backup precisa de pelo menos 10 caracteres")
    _aesgcm(b"\0" * 32)  # confere já se a biblioteca existe
    sal = os.urandom(16)
    configuracao.definir_interna(con, "backup_sal", sal.hex())
    configuracao.definir_interna(con, "backup_chave", _derivar(senha, sal).hex())


def criptografar(origem: Path, destino: Path, chave: bytes, sal: bytes) -> None:
    nonce = os.urandom(12)
    dados = _aesgcm(chave).encrypt(nonce, origem.read_bytes(), MAGICA)
    destino.write_bytes(MAGICA + sal + nonce + dados)


def descriptografar(arquivo, senha: str, destino) -> str:
    """Abre um backup .osb com a senha e grava o banco em `destino` (que não pode existir)."""
    bruto = Path(arquivo).read_bytes()
    if not bruto.startswith(MAGICA):
        raise ErroNegocio("este arquivo não é um backup criptografado do OpenSAC")
    sal, nonce, dados = bruto[7:23], bruto[23:35], bruto[35:]
    destino = Path(destino)
    if destino.exists():
        raise ErroNegocio(f"destino já existe, não será sobrescrito: {destino}")
    try:
        from cryptography.exceptions import InvalidTag
    except ImportError:
        raise ErroNegocio("backup criptografado precisa do pacote 'cryptography'") from None
    try:
        claro = _aesgcm(_derivar(senha, sal)).decrypt(nonce, dados, MAGICA)
    except InvalidTag:
        raise ErroNegocio("senha errada ou arquivo danificado") from None
    destino.write_bytes(claro)
    return str(destino)


LEMBRAR_APOS_HORAS = 24


def pasta_backup(con, caminho_banco: str) -> Path:
    """Caminho completo da pasta de backup (padrão: 'backups' ao lado do banco)."""
    pasta = Path(configuracao.obter(con, "backup_pasta") or "backups")
    if not pasta.is_absolute():
        pasta = Path(caminho_banco).resolve().parent / pasta
    return pasta


def _cifra(con) -> tuple[bytes, bytes] | None:
    if configuracao.obter(con, "backup_criptografado") != "1":
        return None
    return bytes.fromhex(configuracao.interna(con, "backup_chave")), bytes.fromhex(configuracao.interna(con, "backup_sal"))


def cifra_do_banco(caminho_banco: str) -> tuple[bytes, bytes] | None:
    from opensac_core.db import conectar
    con = conectar(caminho_banco)
    try:
        return _cifra(con)
    finally:
        con.close()


def _apagar_antigos(pasta: Path, extensoes: tuple[str, ...], manter: str) -> None:
    copias = sorted((a for a in pasta.glob(f"{PREFIXO}*") if a.suffix in extensoes), key=lambda a: a.stem)
    for a in copias[:-int(manter)]:
        a.unlink()


def fazer_backup(con, caminho_banco: str, agora: datetime | None = None) -> str:
    """A cópia rápida, só do OpenSAC."""
    cfg = configuracao.todas(con)
    pasta = pasta_backup(con, caminho_banco)
    pasta.mkdir(parents=True, exist_ok=True)
    nome = f"{PREFIXO}{(agora or datetime.now()):%Y%m%d-%H%M%S}" + (SO_OPENSAC if cfg["backup_tecnobyte"] == "1" else "")
    cifrar = cfg["backup_criptografado"] == "1"
    destino = pasta / (nome + (".osb" if cifrar else ".db"))
    with tempfile.TemporaryDirectory() as tmp:
        bruto = Path(tmp) / "copia.db" if cifrar else destino
        copia = sqlite3.connect(bruto)
        try:
            con.backup(copia)
        finally:
            copia.close()
        if cifrar:
            criptografar(bruto, destino, *_cifra(con))
    _apagar_antigos(pasta, (".db", ".osb"), cfg["backup_manter"])
    configuracao.definir_interna(con, "backup_ultimo", (agora or datetime.now()).isoformat(timespec="seconds"))
    return str(destino)


def _gerar_unico(banco: str, destino: Path) -> None:
    """Em outro processo, com prioridade baixa: demora alguns minutos e não pode deixar os caixas lentos."""
    congelado = getattr(sys, "frozen", False)
    if congelado and "unico" not in os.environ.get("OPENSAC_MODOS", ""):  # programa instalado antes desta versão: faz aqui mesmo
        from opensac_vault.unico import gerar
        gerar(banco, destino, cifra_do_banco(banco), progresso=lambda _t: None)
        return
    comando = [sys.executable, "unico"] if congelado else [sys.executable, "-m", "opensac_vault.unico"]
    extra = {"creationflags": 0x00004000 | 0x08000000} if os.name == "nt" else {}  # prioridade baixa, sem janela
    with tempfile.TemporaryDirectory() as tmp:
        erro = Path(tmp) / "erro.txt"
        r = subprocess.run([*comando, "--banco", banco, "--destino", str(destino), "--erro", str(erro)],
                           stdin=subprocess.DEVNULL, capture_output=True, check=False, **extra)
        if r.returncode != 0 or not destino.exists():
            raise ErroNegocio(erro.read_text(encoding="utf-8") if erro.exists() else "o programa parou no meio")


def fazer_backup_unico(con, caminho_banco: str, agora: datetime | None = None) -> str:
    """Um arquivo só, que restaura no OpenSAC e no Tecnobyte. Se não der, a loja não fica sem backup: sai a cópia do OpenSAC,
    e o erro sobe para avisar."""
    agora = agora or datetime.now()
    pasta = pasta_backup(con, caminho_banco)
    destino = pasta / f"{PREFIXO}{agora:%Y%m%d-%H%M%S}{NOS_DOIS}.bkp"
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        _gerar_unico(caminho_banco, destino)
    except Exception as e:  # noqa: BLE001 - qualquer falha (sem Firebird, sem espaço...) cai na cópia simples
        feito = fazer_backup(con, caminho_banco, agora)
        raise ErroNegocio(f"Fiz só a cópia do OpenSAC ({Path(feito).name}). A do Tecnobyte não saiu: {e}") from e
    _apagar_antigos(pasta, (".bkp",), configuracao.obter(con, "backup_manter"))
    configuracao.definir_interna(con, "backup_ultimo", datetime.now().isoformat(timespec="seconds"))
    return str(destino)


# ---------- backup completo pedido na hora: demora minutos, então quem pede não fica esperando ----------
_trava_unico = threading.Lock()  # um de cada vez (o diário também)
_pedido: dict = {"andamento": False, "arquivo": None, "erro": None}


def andamento() -> dict:
    return dict(_pedido)


def pedir_unico(caminho_banco: str, avisar=None) -> bool:
    """Começa o arquivo único em segundo plano. Devolve False se já há um sendo feito. `avisar(con, arquivo, erro)` no fim."""
    from opensac_core.db import conectar
    from opensac_vault.unico import caminho_modelo
    if not caminho_modelo(caminho_banco).is_file():
        raise ErroNegocio("falta o backup do Tecnobyte que foi importado: escolha-o no OpenSAC Vault, no computador servidor")
    if not _trava_unico.acquire(blocking=False):
        return False
    _pedido.update(andamento=True, arquivo=None, erro=None)

    def fazer():
        arquivo, erro, con = None, "", None
        try:
            con = conectar(caminho_banco)
            arquivo = fazer_backup_unico(con, caminho_banco)
        except Exception as e:  # noqa: BLE001 - o erro vai para quem pediu
            erro = str(e)
        finally:
            _pedido.update(andamento=False, arquivo=Path(arquivo).name if arquivo else None, erro=erro or None)
            _trava_unico.release()
            if con:
                if avisar:
                    avisar(con, arquivo, erro)
                con.close()
    threading.Thread(target=fazer, daemon=True, name="backup-completo").start()
    return True


def situacao(con, caminho_banco: str, agora: datetime | None = None) -> dict:
    """Quando foi o último backup e se já passou da hora de pedir um (24 h sem backup)."""
    agora = agora or datetime.now()
    ultimo = configuracao.interna(con, "backup_ultimo")
    horas = (agora - datetime.fromisoformat(ultimo)).total_seconds() / 3600 if ultimo else None
    return {"ultimo": ultimo, "horas": round(horas, 1) if horas is not None else None,
            "pasta": str(pasta_backup(con, caminho_banco)),
            "pedir": horas is None or horas >= LEMBRAR_APOS_HORAS}


def backup_se_precisar(con, caminho_banco: str, agora: datetime | None = None) -> str | None:
    """Um backup por dia, a partir da hora escolhida, e só se estiver ligado. Devolve o caminho ou None.

    Se o computador estava desligado na hora marcada, faz assim que voltar (no mesmo dia).
    """
    if not caminho_banco or caminho_banco == ":memory:" or configuracao.obter(con, "backup_automatico") != "1":
        return None
    agora = agora or datetime.now()
    if f"{agora:%H:%M}" < configuracao.obter(con, "backup_hora"):
        return None
    pasta = pasta_backup(con, caminho_banco)
    if configuracao.obter(con, "backup_tecnobyte") == "1":  # uma tentativa por dia: a cópia pedida à mão não conta, é só do OpenSAC
        if configuracao.interna(con, "backup_unico_tentado") == f"{agora:%Y%m%d}":
            return None
        configuracao.definir_interna(con, "backup_unico_tentado", f"{agora:%Y%m%d}")
        with _trava_unico:
            return fazer_backup_unico(con, caminho_banco, agora)
    if list(pasta.glob(f"{PREFIXO}{agora:%Y%m%d}-*.*")):
        return None
    return fazer_backup(con, caminho_banco, agora)
