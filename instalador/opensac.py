"""Ponto de entrada único do OpenSAC.exe (um programa só, vários modos):

    OpenSAC.exe                         -> terminal (tela de entrada)
    OpenSAC.exe --modo servidor|terminal -> idem, guardando o tipo da instalação
    OpenSAC.exe servidor [opções]       -> servidor (API) sem janela; o instalador põe para iniciar com o Windows
    OpenSAC.exe vendedor                -> OpenSAC Portátil (pedidos no notebook do vendedor externo, sem servidor)
    OpenSAC.exe backup                  -> programa de backup / restauração / importar e exportar do Tecnobyte

Programas separados (cópias deste .exe, o nome diz o que abre): OpenSAC Vault.exe (backup), OpenSAC PrintCraft.exe
(editor de layouts), OpenSAC Fix.exe (solucionador), OpenSAC Core.exe (servidor; sem parâmetros usa o banco padrão).
O OpenSAC Portátil tem .exe e instalador próprios (portatil.py e portatil.iss).
"""
import sys


def _sem_console() -> None:
    """No .exe sem janela de console não existe saída padrão: os avisos vão para um arquivo de log ao lado do banco."""
    if sys.stdout is None or sys.stderr is None:
        import os
        pasta = os.path.join(os.environ.get("PROGRAMDATA") or os.path.expanduser("~"), "OpenSAC")
        os.makedirs(pasta, exist_ok=True)
        log = open(os.path.join(pasta, "opensac.log"), "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - vive até o fim
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


VERSAO_BASE = "1.0.0"  # a mesma do opensac.iss (#define Versao); a publicação troca as duas pela versão que sai
PACOTES = ("opensac_core", "opensac_server", "opensac_terminal", "opensac_backup", "opensac_vendedor",
           "opensac_vault", "opensac_printcraft")


def _carregar_atualizacao() -> None:
    """Usa o código da última atualização aplicada (ProgramData/OpenSAC/codigo/<versão>) no lugar do que veio
    compilado. "--sem-atualizacao" abre com o código original do instalador (se uma atualização der problema)."""
    import os
    os.environ["OPENSAC_VERSAO_BASE"] = VERSAO_BASE
    if "--sem-atualizacao" in sys.argv:
        sys.argv.remove("--sem-atualizacao")
        return
    raiz = os.path.join(os.environ.get("PROGRAMDATA") or os.path.expanduser("~"), "OpenSAC", "codigo")
    try:
        with open(os.path.join(raiz, "atual.txt"), encoding="utf-8") as f:
            versao = f.read().strip()
    except OSError:
        return
    pasta = os.path.join(raiz, versao)
    if not versao or not os.path.isdir(os.path.join(pasta, "opensac_core")):
        return
    numeros = [tuple(int(n) for n in v.split(".") if n.isdigit()) for v in (versao, VERSAO_BASE)]
    if numeros[0] <= numeros[1]:  # instalador novo por cima: a atualização antiga não esconde o programa mais novo
        return
    import importlib.abc
    import importlib.machinery

    class _Atualizado(importlib.abc.MetaPathFinder):
        # vem antes do importador do .exe: os pacotes do OpenSAC saem da pasta da atualização
        def find_spec(self, nome, caminho=None, alvo=None):
            if nome.split(".")[0] not in PACOTES:
                return None
            return importlib.machinery.PathFinder.find_spec(nome, [pasta] if "." not in nome else caminho)

    sys.meta_path.insert(0, _Atualizado())
    os.environ["OPENSAC_VERSAO"] = versao


# Programas separados: são cópias do OpenSAC.exe com outro nome (o build copia); o nome do .exe diz o que abrir.
PROGRAMAS = {"opensac vault": "backup", "opensac backup": "backup", "opensac printcraft": "printcraft",
             "opensac core": "servidor", "opensac portatil": "vendedor", "opensac portátil": "vendedor",
             "opensac vendedor": "vendedor", "opensac fix": "fix"}


def _comando_pelo_nome() -> None:
    import os
    nome = os.path.splitext(os.path.basename(sys.executable))[0].lower()
    comando = PROGRAMAS.get(nome)
    if not comando or (len(sys.argv) > 1 and sys.argv[1] in (comando, "espelho", "unico")):
        return
    sys.argv.insert(1, comando)
    if comando == "servidor" and len(sys.argv) == 2:  # Core aberto com dois cliques: o servidor padrão da loja
        os.environ["OPENSAC_ABERTO_COM_CLIQUE"] = "1"  # mostra se ligou e o endereço (o servidor não tem janela)
        pasta = os.path.join(os.environ.get("PROGRAMDATA") or os.path.expanduser("~"), "OpenSAC")
        sys.argv += ["--banco", os.path.join(pasta, "opensac.db"), "--host", "0.0.0.0", "--porta", "8080"]


def main() -> None:
    import os
    os.environ["OPENSAC_MODOS"] = "espelho unico"  # diz ao código atualizado o que este .exe sabe abrir
    _sem_console()
    _carregar_atualizacao()
    _comando_pelo_nome()
    comando = sys.argv[1] if len(sys.argv) > 1 else ""
    if comando == "servidor":
        from opensac_server.app import main as servidor
        servidor(sys.argv[2:])
    elif comando == "espelho":  # o servidor chama: primeira cópia do Tecnobyte, fora do processo dele
        from opensac_core.tecnobyte import main as espelho
        espelho(sys.argv[2:])
    elif comando == "unico":  # o servidor chama: backup diário em arquivo único (OpenSAC e Tecnobyte), fora do processo dele
        from opensac_vault.unico import main as unico
        unico(sys.argv[2:])
    elif comando == "vendedor":
        from opensac_vendedor.app import main as vendedor
        vendedor()
    elif comando == "backup":
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        from opensac_backup.gui import main as backup
        backup()
    elif comando in ("printcraft", "fix"):
        from opensac_terminal.gui import main as terminal
        terminal(["--abrir", "layouts" if comando == "printcraft" else "solucionador", *sys.argv[2:]])
    else:
        from opensac_terminal.gui import main as terminal
        terminal(sys.argv[1:])


if __name__ == "__main__":
    main()
