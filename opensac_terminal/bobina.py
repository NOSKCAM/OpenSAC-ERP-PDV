"""Impressão direta na impressora de bobina (térmica) do caixa, em comandos ESC/POS, sem PDF e sem programas extras.

Onde mandar (campo "Porta" em Configurações locais > Bobina):
- COM1, COM2…  -> porta serial (a velocidade é ajustada antes com o comando "mode" do Windows);
- LPT1, /dev/usb/lp0, \\\\COMPUTADOR\\Impressora -> arquivo/porta/compartilhamento, escrito direto;
- qualquer outro nome -> impressora instalada no Windows (USB), enviada em modo RAW pelo spooler.
"""
from __future__ import annotations

import re
import subprocess
import sys
import unicodedata

ESC, GS = b"\x1b", b"\x1d"
INICIAR = ESC + b"@"
TABELA_PC850 = ESC + b"t\x02"         # página de código com acentos (a maioria das térmicas aceita)
CORTAR = GS + b"V\x42\x00"             # avança até a faca e corta (corte parcial)
GAVETA = ESC + b"p\x00\x19\xfa"        # pulso no conector da gaveta (pino 2)


def sem_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def comando(texto: str) -> bytes:
    """Comando da impressora escrito em ASCII decimal separado por vírgula (ex.: "27,64") -> bytes. Inválido = erro."""
    partes = [x.strip() for x in (texto or "").replace(";", ",").split(",") if x.strip()]
    if not all(x.isdigit() and int(x) <= 255 for x in partes):
        raise ValueError(f"comando da bobina inválido: “{texto}” (use números de 0 a 255 separados por vírgula)")
    return bytes(int(x) for x in partes)


def montar(linhas: list[str], *, acentos: bool = True, avanco: int = 5, cortar: bool = True, gaveta: bool = False,
           vias: int = 1, inicio: str = "", copias: str = "", fim: str = "") -> bytes:
    """Bytes ESC/POS do cupom. acentos=False troca á por a (para impressoras que imprimem lixo nos acentos).
    inicio/copias/fim: comandos próprios da impressora (Configurações locais > Bobina), em ASCII decimal."""
    corpo = "\n".join(linhas) + "\n"
    if acentos:
        texto = TABELA_PC850 + corpo.encode("cp850", "replace")
    else:
        texto = sem_acentos(corpo).encode("ascii", "replace")
    via = texto + b"\n" * max(0, min(int(avanco), 20))
    if cortar:
        via += CORTAR
    dados = INICIAR + comando(inicio) + (comando(copias) + INICIAR).join([via] * max(1, min(int(vias), 5)))
    if gaveta:
        dados += GAVETA
    return dados + comando(fim)


def so_gaveta() -> bytes:
    return INICIAR + GAVETA


def _porta_serial(porta: str) -> bool:
    return bool(re.fullmatch(r"COM\d{1,3}", porta.strip(), re.I))


def _caminho(porta: str) -> bool:
    p = porta.strip()
    return bool(re.fullmatch(r"LPT\d", p, re.I)) or p.startswith(("/", "\\\\"))


def enviar(dados: bytes, porta: str, velocidade: int = 115200) -> None:
    """Manda os bytes para a impressora. Levanta OSError com uma mensagem clara se não conseguir."""
    porta = (porta or "").strip()
    if not porta:
        raise OSError("informe a porta ou o nome da impressora em Configurações locais > Bobina")
    if _porta_serial(porta):
        if sys.platform.startswith("win"):
            subprocess.run(["mode", f"{porta.upper()}:", f"BAUD={int(velocidade)}", "PARITY=n", "DATA=8", "STOP=1"],
                           capture_output=True, timeout=10, check=False, shell=True)  # noqa: S602 (comando fixo do Windows)
            caminho = "\\\\.\\" + porta.upper()
        else:
            caminho = "/dev/tty" + porta.upper()
        _escrever(caminho, dados)
    elif _caminho(porta):
        _escrever(porta if porta.startswith(("/", "\\\\")) else porta.upper(), dados)
    elif sys.platform.startswith("win"):
        _spooler_windows(porta, dados)
    else:
        subprocess.run(["lp", "-d", porta, "-o", "raw"], input=dados, timeout=20, check=True)


def _escrever(caminho: str, dados: bytes) -> None:
    try:
        with open(caminho, "wb", buffering=0) as f:
            f.write(dados)
    except OSError as e:
        raise OSError(f"não consegui escrever em {caminho}: {e.strerror or e}") from e


def _spooler_windows(nome: str, dados: bytes) -> None:
    """Impressora instalada no Windows: documento RAW pelo spooler (winspool.drv), só com ctypes."""
    import ctypes
    from ctypes import wintypes

    class DocInfo1(ctypes.Structure):
        _fields_ = [("pDocName", wintypes.LPWSTR), ("pOutputFile", wintypes.LPWSTR), ("pDatatype", wintypes.LPWSTR)]

    ws = ctypes.WinDLL("winspool.drv", use_last_error=True)
    alca = wintypes.HANDLE()
    if not ws.OpenPrinterW(nome, ctypes.byref(alca), None):
        raise OSError(f"impressora “{nome}” não encontrada no Windows")
    try:
        doc = DocInfo1("Cupom OpenSAC", None, "RAW")
        if not ws.StartDocPrinterW(alca, 1, ctypes.byref(doc)):
            raise OSError(f"a impressora “{nome}” recusou o documento")
        try:
            ws.StartPagePrinter(alca)
            escrito = wintypes.DWORD()
            buf = ctypes.create_string_buffer(dados, len(dados))
            if not ws.WritePrinter(alca, buf, len(dados), ctypes.byref(escrito)) or escrito.value != len(dados):
                raise OSError(f"falha ao enviar para “{nome}”")
            ws.EndPagePrinter(alca)
        finally:
            ws.EndDocPrinter(alca)
    finally:
        ws.ClosePrinter(alca)


def teste(largura: int) -> list[str]:
    """Cupom de teste: régua de largura e acentos, para conferir a configuração."""
    regua = ("1234567890" * 7)[:largura]
    return ["TESTE DA BOBINA - OpenSAC".center(largura).rstrip(), "-" * largura, regua,
            "Acentos: ação, maçã, você, pé, avô", f"{largura} caracteres por linha", "-" * largura]
