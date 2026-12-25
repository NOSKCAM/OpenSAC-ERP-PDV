"""Preparo de imagens enviadas pelo usuário (logo da empresa, fundo do menu). Precisa do Pillow só nesta hora."""
from __future__ import annotations

import io
from pathlib import Path


class ErroImagem(Exception):
    pass


def _pillow():
    try:
        from PIL import Image
    except ImportError:
        raise ErroImagem("Para enviar imagens, instale o Pillow: pip install pillow") from None
    return Image


def abrir(caminho: str):
    Image = _pillow()
    try:
        return Image.open(caminho)
    except (OSError, ValueError) as e:
        motivo = "o arquivo não é uma imagem ou está estragado" if type(e).__name__ == "UnidentifiedImageError" else e
        raise ErroImagem(f"não consegui abrir a imagem: {motivo}") from None


def preparar_logo(caminho: str, lado: int = 480) -> tuple[bytes, bytes]:
    """Devolve (versão de tela com transparência, versão de impressão em RGB sobre branco), ambas PNG reduzidas."""
    Image = _pillow()
    im = abrir(caminho).convert("RGBA")
    im.thumbnail((lado, lado // 2 + 40), Image.LANCZOS)
    tela = io.BytesIO()
    im.save(tela, "PNG", optimize=True)
    base = Image.new("RGB", im.size, "white")
    base.paste(im, mask=im.split()[3])
    imp = io.BytesIO()
    base.save(imp, "PNG")  # sem optimize/entrelaçamento: entra direto no PDF
    return tela.getvalue(), imp.getvalue()


def salvar_fundo(caminho: str, destino: Path, largura: int = 1600, altura: int = 1000) -> None:
    """Guarda uma cópia reduzida da imagem de fundo do menu inicial."""
    Image = _pillow()
    im = abrir(caminho).convert("RGB")
    im.thumbnail((largura, altura), Image.LANCZOS)
    im.save(destino, "PNG")


def fundo_ajustado(arquivo: Path, largura: int, altura: int):
    """A imagem cobrindo a área (corta o excesso, sem esticar), como PhotoImage."""
    import base64
    import tkinter as tk
    Image = _pillow()
    im = Image.open(arquivo).convert("RGB")
    escala = max(largura / im.width, altura / im.height)
    im = im.resize((max(1, int(im.width * escala)), max(1, int(im.height * escala))), Image.LANCZOS)
    esq, topo = (im.width - largura) // 2, (im.height - altura) // 2
    im = im.crop((esq, topo, esq + largura, topo + altura))
    b = io.BytesIO()
    im.save(b, "PNG")
    return tk.PhotoImage(data=base64.b64encode(b.getvalue()))
