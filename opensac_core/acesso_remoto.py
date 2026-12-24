"""Acesso remoto pelo RustDesk (programa livre, licença AGPL-3.0; o OpenSAC só o chama, não o inclui).

O administrador pede pelo celular; o computador escolhido (servidor ou terminal) abre o RustDesk, troca a senha
por uma nova, aleatória, e devolve ID e senha. Depois de VALIDADE_S a senha é trocada de novo (a antiga deixa de valer).
Os pedidos ficam só na memória do servidor: senha nenhuma vai para o banco, o backup ou o registro de auditoria.
"""
from __future__ import annotations

import os
import secrets
import string
import subprocess
import threading
import time
from pathlib import Path

VALIDADE_S = 2 * 60 * 60   # a senha vale 2 horas
ESPERA_S = 3 * 60          # o terminal tem 3 minutos para responder ao pedido

_trava = threading.Lock()
_pedidos: dict[int, dict] = {}
_proximo = [1]
_CRIAR_SEM_JANELA = 0x08000000 if os.name == "nt" else 0


def achar_rustdesk(extra: str | None = None) -> str | None:
    """Caminho do rustdesk.exe: o das Configurações locais ou os lugares onde o instalador dele põe."""
    candidatos = [extra] if extra else []
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidatos += [str(Path(base) / "RustDesk" / "rustdesk.exe")]
    candidatos += ["/usr/bin/rustdesk", "/usr/local/bin/rustdesk"]
    return next((c for c in candidatos if c and Path(c).is_file()), None)


def senha_nova() -> str:
    letras = string.ascii_letters + string.digits
    return "".join(secrets.choice(letras) for _ in range(10))


def _rodar(args: list[str], executar=subprocess.run) -> str:
    # no Windows o rustdesk.exe só escreve a saída quando ela passa por um "pipe" (por isso capture_output)
    r = executar(args, capture_output=True, text=True, timeout=30, creationflags=_CRIAR_SEM_JANELA)
    return (r.stdout or "").strip()


def preparar(caminho: str | None = None, executar=subprocess.run, abrir=subprocess.Popen) -> dict:
    """Abre o RustDesk, troca a senha e devolve {"id", "senha"} ou {"erro"}. Roda no computador que vai ser acessado."""
    exe = achar_rustdesk(caminho)
    if exe is None:
        return {"erro": "RustDesk não está instalado neste computador (baixe em rustdesk.com e instale)."}
    try:
        abrir([exe], creationflags=_CRIAR_SEM_JANELA)  # deixa o programa aberto, pronto para receber a conexão
        time.sleep(2)
        ident = "".join(_rodar([exe, "--get-id"], executar).split())
        senha = senha_nova()
        resposta = _rodar([exe, "--password", senha], executar)
    except (OSError, subprocess.SubprocessError) as e:
        return {"erro": f"não deu para abrir o RustDesk: {e}"}
    if not ident:
        return {"erro": "o RustDesk abriu mas não informou o ID (ele está instalado como serviço?)."}
    if "done" not in resposta.lower() and resposta:
        return {"id": ident, "senha": "", "erro": "sem permissão para trocar a senha: use a senha que aparece na tela do RustDesk "
                                                     "(rode o OpenSAC como administrador para isso ser automático)."}
    return {"id": ident, "senha": senha, "valida_ate": time.time() + VALIDADE_S}


def revogar(caminho: str | None = None, executar=subprocess.run) -> bool:
    """Troca a senha por uma que ninguém conhece: a dada antes deixa de valer."""
    exe = achar_rustdesk(caminho)
    if exe is None:
        return False
    try:
        _rodar([exe, "--password", senha_nova()], executar)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


# ---------- pedidos (memória do servidor) ----------

def pedir(computador: str, quem: str) -> dict:
    computador = str(computador or "").strip()[:80]
    if not computador:
        raise ValueError("escolha o computador")
    with _trava:
        pid = _proximo[0]
        _proximo[0] += 1
        _pedidos[pid] = {"id": pid, "computador": computador, "quem": quem, "criado": time.time(), "situacao": "pendente"}
        return dict(_pedidos[pid])


def pendentes(computador: str) -> list[dict]:
    """O que o terminal precisa atender (sem dados sensíveis)."""
    agora = time.time()
    with _trava:
        for p in _pedidos.values():
            if p["situacao"] == "pendente" and agora - p["criado"] > ESPERA_S:
                p.update(situacao="erro", erro="o computador não respondeu (está ligado e com o OpenSAC aberto?)")
        return [{"id": p["id"], "quem": p["quem"]} for p in _pedidos.values()
                if p["computador"] == computador and p["situacao"] == "pendente"]


def responder(pid: int, computador: str, resultado: dict) -> bool:
    with _trava:
        p = _pedidos.get(int(pid))
        if p is None or p["computador"] != computador or p["situacao"] != "pendente":
            return False
        p.update(situacao="erro" if resultado.get("erro") and not resultado.get("id") else "pronto",
                 rustdesk_id=str(resultado.get("id") or "")[:20], senha=str(resultado.get("senha") or "")[:40],
                 erro=str(resultado.get("erro") or "")[:300], valida_ate=resultado.get("valida_ate"))
        return True


def situacao(pid: int) -> dict:
    pendentes("")  # vence os que esperaram demais
    with _trava:
        p = _pedidos.get(int(pid))
        if p is None:
            raise KeyError(pid)
        saida = {k: p.get(k) for k in ("id", "computador", "situacao", "rustdesk_id", "senha", "erro", "valida_ate")}
    if saida.get("valida_ate") and time.time() > saida["valida_ate"]:
        saida.update(senha="", situacao="vencido")
    return saida


def limpar() -> None:
    with _trava:
        _pedidos.clear()
