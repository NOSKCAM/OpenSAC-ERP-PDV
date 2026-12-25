"""Relatório de erro inesperado: o que aconteceu, onde, um código curto e o rastro completo.

O código (ex.: OSE-3F9A21) é o mesmo sempre que o mesmo erro acontece no mesmo lugar,
para facilitar procurar a solução. Cada erro também vai para um arquivo de registro local.
Sem tkinter aqui: a janela fica em telas/erro.py.
"""
import errno
import hashlib
import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path

ARQ_REGISTRO = Path.home() / ".opensac_erros.log"
VERSAO = "OpenSAC Terminal 0.1"


def do_arquivo(e: OSError) -> str:
    """Erro de arquivo ou pasta em português."""
    if isinstance(e, FileNotFoundError):
        motivo = "o arquivo ou a pasta não existe"
    elif isinstance(e, PermissionError):
        motivo = "ele está aberto em outro programa ou você não tem permissão nesta pasta"
    elif isinstance(e, IsADirectoryError):
        motivo = "isto é uma pasta, não um arquivo"
    elif e.errno == errno.ENOSPC:
        motivo = "o disco está cheio"
    else:
        motivo = "o Windows não deixou abrir ou gravar"
    return f"Não deu para usar o arquivo {e.filename}: {motivo}."


def _ponto_do_erro(tb) -> traceback.FrameSummary | None:
    """Último quadro que é código do OpenSAC (senão, o último de todos)."""
    quadros = traceback.extract_tb(tb)
    nossos = [q for q in quadros if "opensac" in q.filename.replace("\\", "/")]
    return (nossos or quadros or [None])[-1]


def montar_relatorio(tipo, erro, tb) -> dict:
    ponto = _ponto_do_erro(tb)
    onde = f"{Path(ponto.filename).name}, linha {ponto.lineno}, em {ponto.name}()" if ponto else "desconhecido"
    assinatura = f"{tipo.__name__}|{ponto.filename if ponto else ''}|{ponto.name if ponto else ''}"
    codigo = "OSE-" + hashlib.sha1(assinatura.encode()).hexdigest()[:6].upper()
    rastro = "".join(traceback.format_exception(tipo, erro, tb))
    return {
        "codigo": codigo,
        "tipo": tipo.__name__,
        "mensagem": str(erro) or "(sem mensagem)",
        "onde": onde,
        "quando": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "sistema": f"{platform.system()} {platform.release()} · Python {platform.python_version()}",
        "rastro": rastro,
    }


def texto_relatorio(r: dict) -> str:
    return (f"RELATÓRIO DE ERRO — {VERSAO}\n"
            f"Código: {r['codigo']}\n"
            f"Quando: {r['quando']}\n"
            f"Erro: {r['tipo']}: {r['mensagem']}\n"
            f"Onde: {r['onde']}\n"
            f"Sistema: {r['sistema']}\n"
            f"\n--- Rastro completo ---\n{r['rastro']}")


def registrar(r: dict, arquivo: Path | None = None) -> None:
    """Acrescenta no arquivo de registro. Falha ao gravar nunca gera outro erro."""
    try:
        with open(arquivo or ARQ_REGISTRO, "a", encoding="utf-8") as f:
            f.write(texto_relatorio(r) + "\n" + "=" * 60 + "\n")
    except OSError:
        pass


def instalar(mostrar) -> None:
    """Liga o tratamento global: erro fora da tela (thread ou inicialização) também é mostrado."""
    import threading

    def _hook(tipo, erro, tb):
        sys.__excepthook__(tipo, erro, tb)  # sempre deixa o rastro no terminal também
        if not issubclass(tipo, KeyboardInterrupt):
            mostrar(tipo, erro, tb)

    sys.excepthook = _hook
    threading.excepthook = lambda a: _hook(a.exc_type, a.exc_value, a.exc_traceback)
