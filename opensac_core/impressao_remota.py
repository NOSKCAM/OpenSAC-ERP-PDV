"""Imprimir pelo celular nas impressoras do servidor ou de um terminal.

Cada computador com o OpenSAC aberto avisa ao servidor as impressoras que tem (a cada minuto). O celular escolhe uma
delas: se é do servidor, o servidor imprime na hora; se é de um terminal, o pedido fica numa fila e aquele terminal
busca, imprime e dá baixa. Só o PDF que o próprio servidor gera (venda, relatório…) entra na fila.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from opensac_core.servicos import ErroNegocio

ONLINE_S = 120          # computador visto há menos disso aparece como ligado
GUARDAR_DIAS = 2        # pedidos impressos/com erro somem depois disso
MAX_PDF = 20 * 1024 * 1024


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------- impressoras deste computador ----------

def listar_locais() -> list[dict]:
    """[{'nome', 'padrao'}] das impressoras instaladas aqui (Windows: PowerShell; Linux/Mac: lpstat)."""
    try:
        if sys.platform.startswith("win"):
            saida = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Printer | Select-Object Name,Default | ConvertTo-Json -Compress"],
                capture_output=True, text=True, timeout=15, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
            dados = json.loads(saida) if saida else []
            dados = [dados] if isinstance(dados, dict) else dados
            return [{"nome": d["Name"], "padrao": bool(d.get("Default"))} for d in dados]
        bruto = subprocess.run(["lpstat", "-p", "-d"], capture_output=True, text=True, timeout=10, check=False).stdout
        padrao = re.search(r"destination:\s*(\S+)", bruto)
        return [{"nome": m.group(1), "padrao": bool(padrao and padrao.group(1) == m.group(1))}
                for m in re.finditer(r"^printer\s+(\S+)", bruto, re.M)]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _sumatra() -> str | None:
    """Impressão silenciosa: a que vem com o OpenSAC (pasta "impressao", marcada no instalador) ou um SumatraPDF instalado."""
    prog = Path(sys.executable).parent
    candidatos = [prog / "impressao" / "OpenSAC Impressao.exe", prog / "SumatraPDF.exe",
                  Path(__file__).resolve().parents[1] / "SumatraPDF.exe",
                  Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "SumatraPDF" / "SumatraPDF.exe",
                  Path(os.environ.get("LOCALAPPDATA", "")) / "SumatraPDF" / "SumatraPDF.exe"]
    for arq in candidatos:
        if arq.is_file():
            return str(arq)
    return shutil.which("SumatraPDF")


def _limpar_temporarios() -> None:
    """Apaga PDFs de impressões antigas (mais de 1 hora) que ficaram na pasta temporária."""
    limite = time.time() - 3600
    for arq in Path(tempfile.gettempdir()).glob("opensac_imprimir_*.pdf"):
        with contextlib.suppress(OSError):
            if arq.stat().st_mtime < limite:
                arq.unlink()


def imprimir_pdf(dados: bytes, impressora: str | None = None) -> None:
    """Manda o PDF para a impressora (vazio = a padrão). Levanta ErroNegocio se este computador não consegue imprimir."""
    _limpar_temporarios()
    arq = Path(tempfile.gettempdir()) / f"opensac_imprimir_{os.getpid()}_{datetime.now():%H%M%S%f}.pdf"
    arq.write_bytes(dados)
    apagar = True
    try:
        if sys.platform.startswith("win"):
            sumatra = _sumatra()
            if sumatra:
                alvo = ["-print-to", impressora] if impressora else ["-print-to-default"]
                # só abre agora, imprime e fecha sozinha; se travar, é encerrada em 2 minutos (subprocess mata no tempo)
                subprocess.run([sumatra, *alvo, "-print-settings", "fit", "-silent", "-exit-when-done", str(arq)],
                               timeout=120, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                apagar = False  # o leitor de PDF do Windows ainda vai ler o arquivo: apagado depois, na próxima impressão
            if not sumatra and impressora:
                os.startfile(str(arq), "printto", f'"{impressora}"')  # leitor de PDF padrão do Windows
            elif not sumatra:
                os.startfile(str(arq), "print")
        elif shutil.which("lp"):
            subprocess.run(["lp", *(["-d", impressora] if impressora else []), str(arq)], timeout=60, check=True,
                           capture_output=True)
        else:
            raise ErroNegocio("este computador não tem como imprimir (falta o comando lp)")
    except (OSError, subprocess.SubprocessError) as e:
        raise ErroNegocio(f"não consegui imprimir em {impressora or 'impressora padrão'}: {e}. "
                          "Confira a impressora; para imprimir sem abrir janela, reinstale o OpenSAC marcando "
                          "“Impressão silenciosa do OpenSAC”.") from None
    finally:
        if apagar:
            with contextlib.suppress(OSError):
                arq.unlink()


# ---------- registro de impressoras e fila (no banco do servidor) ----------

def registrar(con, computador: str, impressoras: list[dict]) -> None:
    """O terminal avisa que está ligado e quais impressoras tem (troca a lista inteira daquele computador)."""
    computador = str(computador or "").strip()[:80]
    if not computador:
        raise ErroNegocio("nome do computador vazio")
    agora = _agora()
    with con:
        con.execute("DELETE FROM impressoras_remotas WHERE computador = ?", (computador,))
        for imp in (impressoras or [])[:50]:
            nome = str(imp.get("nome") or "").strip()[:120]
            if nome:
                con.execute("INSERT OR REPLACE INTO impressoras_remotas (computador, nome, padrao, visto_em) VALUES (?, ?, ?, ?)",
                            (computador, nome, 1 if imp.get("padrao") else 0, agora))
        if not impressoras:  # sem impressora: continua aparecendo como ligado
            con.execute("INSERT OR REPLACE INTO impressoras_remotas (computador, nome, padrao, visto_em) VALUES (?, '', 0, ?)",
                        (computador, agora))


def computadores(con, servidor: str, do_servidor: list[dict]) -> list[dict]:
    """Servidor primeiro (sempre ligado), depois os terminais vistos há pouco."""
    limite = (datetime.now() - timedelta(seconds=ONLINE_S)).isoformat(timespec="seconds")
    saida = [{"computador": servidor, "servidor": True, "impressoras": do_servidor}]
    grupos: dict[str, list] = {}
    for c, nome, padrao in con.execute("SELECT computador, nome, padrao FROM impressoras_remotas WHERE visto_em >= ? "
                                       "ORDER BY computador, padrao DESC, nome", (limite,)):
        if c == servidor:
            continue
        grupos.setdefault(c, [])
        if nome:
            grupos[c].append({"nome": nome, "padrao": bool(padrao)})
    saida += [{"computador": c, "servidor": False, "impressoras": imps} for c, imps in grupos.items()]
    return saida


def enfileirar(con, computador: str, impressora: str, titulo: str, pdf: bytes, pedido_por: str) -> int:
    if len(pdf) > MAX_PDF:
        raise ErroNegocio("PDF grande demais para imprimir pelo celular")
    with con:
        con.execute("DELETE FROM fila_impressao WHERE situacao != 'pendente' AND atualizado_em < ?",
                    ((datetime.now() - timedelta(days=GUARDAR_DIAS)).isoformat(timespec="seconds"),))
        return con.execute("INSERT INTO fila_impressao (computador, impressora, titulo, pdf, pedido_por, criado_em, situacao, "
                           "atualizado_em) VALUES (?, ?, ?, ?, ?, ?, 'pendente', ?)",
                           (computador, impressora, titulo[:120], pdf, pedido_por, _agora(), _agora())).lastrowid


def pendentes(con, computador: str) -> list[dict]:
    return [{"id": i, "impressora": imp, "titulo": t} for i, imp, t in con.execute(
        "SELECT id, impressora, titulo FROM fila_impressao WHERE computador = ? AND situacao = 'pendente' ORDER BY id LIMIT 20",
        (computador,))]


def arquivo(con, pedido_id: int, computador: str) -> bytes:
    linha = con.execute("SELECT pdf FROM fila_impressao WHERE id = ? AND computador = ?", (pedido_id, computador)).fetchone()
    if linha is None:
        raise ErroNegocio("pedido de impressão não encontrado")
    return linha[0]


def concluir(con, pedido_id: int, computador: str, erro: str = "") -> None:
    with con:
        con.execute("UPDATE fila_impressao SET situacao = ?, erro = ?, pdf = CASE WHEN ? = '' THEN x'' ELSE pdf END, "
                    "atualizado_em = ? WHERE id = ? AND computador = ?",
                    ("erro" if erro else "impresso", erro[:300] or None, erro, _agora(), pedido_id, computador))


def situacao(con, pedido_id: int) -> dict:
    linha = con.execute("SELECT situacao, erro, computador, impressora FROM fila_impressao WHERE id = ?", (pedido_id,)).fetchone()
    if linha is None:
        raise ErroNegocio("pedido de impressão não encontrado")
    return {"situacao": linha[0], "erro": linha[1], "computador": linha[2], "impressora": linha[3]}
