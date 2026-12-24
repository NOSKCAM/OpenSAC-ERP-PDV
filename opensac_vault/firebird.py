"""OpenSAC-Vault: leitura de backups Firebird (.fbk / .bkp, direto ou dentro de .zip).

A restauração usa o utilitário `gbak` do Firebird instalado na máquina. O caminho
pode ser passado explicitamente ou vir da variável de ambiente OPENSAC_GBAK.
"""
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


class ErroFirebird(Exception):
    pass


EXTENSOES_BACKUP = (".fbk", ".bkp")


def _pastas_windows() -> list[Path]:
    """Onde o Firebird costuma ficar no Windows (o do Tecnobyte SAC é o 2.5)."""
    raizes = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")]
    pastas = []
    for raiz in filter(None, raizes):
        base = Path(raiz) / "Firebird"
        pastas += sorted(base.glob("Firebird_*/bin")) + sorted(base.glob("Firebird_*"))
    return pastas


def localizar_no_firebird(nome: str) -> str | None:
    """Caminho de um arquivo do Firebird (gbak.exe, fbclient.dll) nas pastas padrão do Windows."""
    for pasta in _pastas_windows():
        if (pasta / nome).exists():
            return str(pasta / nome)
    return None


def localizar_gbak(caminho: str | None = None) -> str:
    candidato = caminho or os.environ.get("OPENSAC_GBAK") or shutil.which("gbak") or localizar_no_firebird("gbak.exe")
    if not candidato or not Path(candidato).exists():
        raise ErroFirebird("gbak não encontrado: instale o Firebird ou defina OPENSAC_GBAK")
    return candidato


def _extrair_backup(arquivo: Path, pasta: Path) -> Path:
    """Devolve o caminho do backup Firebird, extraindo do .zip se for o caso."""
    if arquivo.suffix.lower() == ".zip" or zipfile.is_zipfile(arquivo):  # o .bkp do Tecnobyte é um zip com o .fbk dentro
        with zipfile.ZipFile(arquivo) as zf:
            nomes = [n for n in zf.namelist() if n.lower().endswith(EXTENSOES_BACKUP)]
            if not nomes:
                raise ErroFirebird("o .zip não contém arquivo .fbk ou .bkp")
            zf.extract(nomes[0], pasta)
            return pasta / nomes[0]
    if arquivo.suffix.lower() in EXTENSOES_BACKUP:
        return arquivo
    raise ErroFirebird("formato não reconhecido: esperado .fbk, .bkp ou .zip")


def restaurar_fbk(arquivo: Path, destino_fdb: Path, gbak: str | None = None) -> None:
    """Restaura um backup Firebird para um novo arquivo .fdb.

    Não sobrescreve um banco que já existe: o destino tem de estar livre.
    """
    if destino_fdb.exists():
        raise ErroFirebird(f"destino já existe, não será sobrescrito: {destino_fdb}")
    ferramenta = localizar_gbak(gbak)
    with tempfile.TemporaryDirectory() as pasta:
        backup = _extrair_backup(Path(arquivo), Path(pasta))
        resultado = subprocess.run(
            [ferramenta, "-c", "-v", "-user", "SYSDBA", "-password", os.environ.get("OPENSAC_FBSENHA", "masterkey"),
             str(backup), f"{os.environ['OPENSAC_FBHOST']}:{destino_fdb}" if os.environ.get("OPENSAC_FBHOST") else str(destino_fdb)],
            capture_output=True, text=True, timeout=3600, check=False,  # o código de saída é conferido logo abaixo
        )
    if resultado.returncode != 0 or not destino_fdb.exists():
        mensagem = (resultado.stderr or resultado.stdout).strip().splitlines()
        raise ErroFirebird("gbak falhou: " + (mensagem[-1] if mensagem else "sem detalhe"))
