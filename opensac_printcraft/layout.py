"""OpenSAC-PrintCraft: editor de layouts de impressão.

Um layout é um JSON com uma lista de campos posicionados (texto fixo ou campo de
dados) e uma lista de linhas de tabela. Renderiza para texto simples (pré-visualização)
ou HTML imprimível.
"""
import html
import json
from pathlib import Path


class ErroLayout(Exception):
    pass


def carregar_layout(caminho: Path) -> dict:
    layout = json.loads(Path(caminho).read_text(encoding="utf-8"))
    if "campos" not in layout:
        raise ErroLayout("layout precisa ter a lista 'campos'")
    for campo in layout["campos"]:
        if "x" not in campo or "y" not in campo:
            raise ErroLayout("cada campo precisa de 'x' e 'y'")
        if "texto" not in campo and "campo" not in campo:
            raise ErroLayout("cada campo precisa de 'texto' ou 'campo'")
    return layout


def _valor(campo: dict, dados: dict) -> str:
    if "texto" in campo:
        return str(campo["texto"])
    return str(dados.get(campo["campo"], ""))


def renderizar_texto(layout: dict, dados: dict, largura: int = 80, altura: int = 40) -> str:
    """Pré-visualização em texto. Posições x/y são colunas e linhas."""
    grade = [[" "] * largura for _ in range(altura)]
    for campo in layout["campos"]:
        texto = _valor(campo, dados)
        linha = campo["y"]
        if not 0 <= linha < altura:
            continue
        for i, ch in enumerate(texto):
            col = campo["x"] + i
            if 0 <= col < largura:
                grade[linha][col] = ch
    return "\n".join("".join(l).rstrip() for l in grade).rstrip() + "\n"


def renderizar_html(layout: dict, dados: dict) -> str:
    """HTML imprimível com cada campo posicionado em absoluto (unidades em px)."""
    partes = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'><style>",
        "@page{size:A4;margin:0} body{margin:0;position:relative;font-family:monospace}",
        ".c{position:absolute;white-space:pre}",
        "</style></head><body>",
    ]
    for campo in layout["campos"]:
        estilo = f"left:{campo['x']}px;top:{campo['y']}px"
        partes.append(f"<div class='c' style='{estilo}'>{html.escape(_valor(campo, dados))}</div>")
    partes.append("</body></html>")
    return "".join(partes)
