"""Ponto de entrada do OpenSAC Portatil.exe: só o programa de vender no notebook (sem servidor), com instalador próprio e pequeno."""
import os
import sys

if sys.stdout is None or sys.stderr is None:  # .exe sem janela de console: não existe saída padrão
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - vive até o fim

from opensac_vendedor.app import main  # noqa: E402

if __name__ == "__main__":
    main()
