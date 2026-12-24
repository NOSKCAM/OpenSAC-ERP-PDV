"""Grava o ícone de cada programa separado dentro do seu .exe (no Windows, depois do PyInstaller).

Cuidado (bug de 22/12/2026): trocar o ícone reescreve o .exe pelo Windows e JOGA FORA o pacote do PyInstaller que fica
no fim do arquivo ("Could not load PyInstaller's embedded PKG archive"). Por isso o fim do arquivo é guardado antes e
devolvido depois, e no final cada .exe é aberto do mesmo jeito que o programa abre: se algum falhar, a versão não sai.

Uso: python instalador/icones_exe.py dist/OpenSAC
"""
import sys
import tempfile
from pathlib import Path

import pefile
from PyInstaller import config
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.utils.win32.icon import CopyIcons

ICONES = {"OpenSAC Vault.exe": "vault.ico", "OpenSAC PrintCraft.exe": "printcraft.ico", "OpenSAC Core.exe": "core.ico",
          "OpenSAC Fix.exe": "fix.ico", "OpenSAC.exe": "opensac.ico"}


def _fim_do_pe(dados: bytes) -> int:
    """Onde termina o .exe de verdade; o que vem depois é o pacote do PyInstaller."""
    pe = pefile.PE(data=dados, fast_load=True)
    try:
        return pe.get_overlay_data_start_offset() or len(dados)
    finally:
        pe.close()


def trocar_icone(alvo: Path, icone: Path) -> None:
    original = alvo.read_bytes()
    pacote = original[_fim_do_pe(original):]
    CopyIcons(str(alvo), str(icone))
    novo = alvo.read_bytes()
    alvo.write_bytes(novo[:_fim_do_pe(novo)] + pacote)  # devolve o pacote que o Windows tirou


def conferir(alvo: Path) -> None:
    """Abre o pacote embutido como o programa faz ao iniciar; erro aqui = o .exe não abriria no computador da loja."""
    arquivo = CArchiveReader(str(alvo))
    if not arquivo.toc:
        raise SystemExit(f"{alvo.name}: pacote do PyInstaller vazio")


def main(pasta: str) -> None:
    aqui = Path(__file__).parent
    config.CONF.setdefault("workpath", tempfile.mkdtemp())  # o PyInstaller usa esta pasta ao converter o ícone
    for exe, ico in ICONES.items():
        alvo = Path(pasta) / exe
        if alvo.exists():
            trocar_icone(alvo, aqui / ico)
            print(f"ícone {ico} -> {exe}")
    for exe in ICONES:
        alvo = Path(pasta) / exe
        if alvo.exists():
            conferir(alvo)
            print(f"conferido: {exe} abre o pacote")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dist/OpenSAC")
