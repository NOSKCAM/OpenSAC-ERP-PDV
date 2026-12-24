"""Pede permissão de administrador no Windows (a janela "Deseja permitir que este aplicativo faça alterações?")."""
from __future__ import annotations

import os
import sys


def e_administrador() -> bool:
    if os.name != "nt":
        return True  # fora do Windows não existe esse aviso
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def pedir_administrador(argumentos: list[str]) -> bool:
    """Reabre o programa pedindo administrador. Devolve True se o novo processo foi aberto (o atual deve sair)."""
    if os.name != "nt" or e_administrador():
        return False
    try:
        import ctypes
        if getattr(sys, "frozen", False):
            programa, parametros = sys.executable, " ".join(f'"{a}"' for a in argumentos)
        else:
            programa, parametros = sys.executable, " ".join(f'"{a}"' for a in ["-m", "opensac_backup", *argumentos])
        return ctypes.windll.shell32.ShellExecuteW(None, "runas", programa, parametros, None, 1) > 32
    except (AttributeError, OSError):
        return False  # recusou ou não deu: segue sem administrador
