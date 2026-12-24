"""Ferramentas de suporte (sem interface): informações do computador, ping, teste de porta e atalhos do Windows."""
from __future__ import annotations

import getpass
import os
import platform
import socket
import subprocess
import sys
import time

# (rótulo, comando no Windows). O programa abre a ferramenta do próprio Windows; fora do Windows elas não existem.
FERRAMENTAS = [
    ("Bloco de notas", "notepad"), ("Explorador de arquivos", "explorer"), ("Prompt de comando", "cmd"),
    ("Painel de controle", "control"), ("Serviços do Windows", "services.msc"), ("Gerenciador de tarefas", "taskmgr"),
    ("Firewall do Windows", "firewall.cpl"), ("Programas e recursos", "appwiz.cpl"),
    ("Gerenciador de dispositivos", "devmgmt.msc"), ("Dispositivos e impressoras", "control printers"),
    ("Restauração do sistema", "rstrui"), ("Propriedades do sistema", "sysdm.cpl"), ("Vídeo (resolução)", "desk.cpl"),
    ("Propriedades de Internet", "inetcpl.cpl"), ("Contas de usuário", "control userpasswords"),
]


def abrir_ferramenta(comando: str) -> bool:
    """Abre a ferramenta; False se não for Windows ou se não abriu."""
    if os.name != "nt":
        return False
    try:
        subprocess.Popen(f"start \"\" {comando}", shell=True)  # noqa: S602 - comando fixo da lista acima, nunca digitado pelo usuário
        return True
    except OSError:
        return False


def memoria_mb() -> tuple[int, int] | None:
    """(total, disponível) em MB, ou None se não der para saber."""
    try:
        if os.name == "nt":
            import ctypes

            class MEM(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("livre", ctypes.c_ulonglong), ("ptotal", ctypes.c_ulonglong), ("plivre", ctypes.c_ulonglong),
                            ("vtotal", ctypes.c_ulonglong), ("vlivre", ctypes.c_ulonglong), ("xlivre", ctypes.c_ulonglong)]
            m = MEM()
            m.dwLength = ctypes.sizeof(MEM)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.total // 2**20), int(m.livre // 2**20)
        dados = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo") if ":" in l}
        return dados["MemTotal"] // 1024, dados["MemAvailable"] // 1024
    except (OSError, KeyError, ValueError, AttributeError):
        return None


def ip_local() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # não envia nada: só descobre qual placa de rede seria usada
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def informacoes(resolucao: str = "") -> list[tuple[str, str]]:
    mem = memoria_mb()
    linhas = [("Sistema", f"{platform.system()} {platform.release()}"), ("Versão do sistema", platform.version()),
              ("Processador", platform.processor() or platform.machine()), ("Endereço IP", ip_local()),
              ("Nome do computador", socket.gethostname()), ("Usuário do Windows", _usuario()),
              ("Python", sys.version.split()[0]), ("Fuso horário", f"{-time.timezone // 3600:+03d}:00")]
    if resolucao:
        linhas.insert(6, ("Resolução da tela", resolucao))
    if mem:
        linhas += [("Memória total", f"{mem[0]:,} MB".replace(",", ".")), ("Memória disponível", f"{mem[1]:,} MB".replace(",", ".")),
                   ("Memória em uso", f"{mem[0] - mem[1]:,} MB".replace(",", "."))]
    return linhas


def _usuario() -> str:
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "?"


def ping(host: str, vezes: int = 4, timeout: int = 3) -> list[str]:
    """Roda o ping do sistema e devolve as linhas de resultado. O host só pode ter letras, números, ponto e hífen."""
    if not host or not all(c.isalnum() or c in ".-" for c in host):
        return ["Endereço inválido. Use um IP (192.168.0.10) ou um nome."]
    marca = "-n" if os.name == "nt" else "-c"
    try:
        r = subprocess.run(["ping", marca, str(vezes), host], capture_output=True, text=True, timeout=vezes * timeout + 5,
                           encoding="cp850" if os.name == "nt" else "utf-8", errors="replace")
        return [l for l in r.stdout.splitlines() if l.strip()] or ["Sem resposta."]
    except (OSError, subprocess.TimeoutExpired):
        return ["Não foi possível executar o ping neste computador (ou demorou demais)."]


def ping_porta(host: str, porta: int, timeout: float = 3.0) -> str:
    """Tenta abrir a porta TCP, como o OpenSAC faz (servidor padrão: 8080)."""
    inicio = time.perf_counter()
    try:
        with socket.create_connection((host, int(porta)), timeout=timeout):
            return f"Porta {porta} de {host} está ABERTA ({(time.perf_counter() - inicio) * 1000:.0f} ms)."
    except (OSError, ValueError) as e:
        return f"Porta {porta} de {host} não respondeu: {getattr(e, 'strerror', None) or e}"
