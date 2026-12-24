"""Manual do OpenSAC: o conteúdo da Central de ajuda num documento só (HTML), por área, com índice e as figuras.

Abre no navegador pelo Solucionador de problemas e pelo Suporte técnico; dá para imprimir ou salvar em PDF por lá."""
import base64
import html
from pathlib import Path

from opensac_terminal.ajuda import TOPICOS

PASTA_FIGURAS = Path(__file__).resolve().parent / "assets" / "ajuda"

# ordem das áreas no manual (as que não estiverem aqui vão para o fim, em ordem alfabética)
ORDEM = ["Começando", "Passo a passo", "Vendas", "Cadastros", "Estoque", "Financeiro", "Impressão", "Configurações", "Aparência",
         "Backup", "Sistema"]

ESTILO = """
body{font-family:Segoe UI,Arial,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1f2328;line-height:1.55}
img{max-width:100%;height:auto} @media (max-width:600px){body{margin:16px auto;padding:0 14px;font-size:17px} ol,ul{padding-left:20px}}
h1{color:#0e151d;margin-bottom:4px}
h2{border-bottom:2px solid #1c9a6c;padding-bottom:4px;margin-top:44px;color:#15803d}
h3{margin:28px 0 6px} h4{margin:16px 0 4px;color:#475569}
.indice a{color:#2563eb;text-decoration:none} .indice li{margin:2px 0}
.dica{background:#e8f5ec;border-left:4px solid #16a34a;padding:8px 12px;margin:10px 0}
figure{margin:12px 0} figure img{max-width:100%;border:1px solid #d8dee4}
figcaption{font-size:.9em;color:#656d76} .topo{font-size:.85em}
@media print{.topo{display:none} h2{page-break-before:always}}
"""


def _areas() -> list[tuple[str, list[dict]]]:
    areas: dict[str, list[dict]] = {}
    for t in TOPICOS:
        areas.setdefault(t.get("cat") or "Outros", []).append(t)
    nomes = sorted(areas, key=lambda a: (ORDEM.index(a) if a in ORDEM else len(ORDEM), a))
    return [(a, areas[a]) for a in nomes]


def _figura(nome: str, legendas: list[str]) -> str:
    arq = PASTA_FIGURAS / f"{nome}.png"
    if not arq.exists():
        return ""
    dados = base64.b64encode(arq.read_bytes()).decode()
    itens = "".join(f"<li>{html.escape(x)}</li>" for x in legendas)
    return (f'<figure><img alt="" src="data:image/png;base64,{dados}">'
            f'{f"<figcaption><ol>{itens}</ol></figcaption>" if itens else ""}</figure>')


def _blocos(blocos) -> str:
    partes = []
    for b in blocos:
        tipo = b[0]
        if tipo == "p":
            partes.append(f"<p>{html.escape(b[1])}</p>")
        elif tipo == "h":
            partes.append(f"<h4>{html.escape(b[1])}</h4>")
        elif tipo == "l":
            partes.append("<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in b[1]) + "</ul>")
        elif tipo == "dica":
            partes.append(f'<div class="dica">{html.escape(b[1])}</div>')
        elif tipo == "link":  # endereço da internet vira link; atalho do Windows (windowsdefender:, .cpl) só o nome
            alvo = b[2]
            partes.append(f'<p><a href="{html.escape(alvo)}">{html.escape(b[1])}</a></p>' if alvo.startswith("https://")
                          else f"<p>{html.escape(b[1])} (pelo OpenSAC Fix)</p>")
        elif tipo == "img":
            partes.append(_figura(b[1], b[4] if len(b) > 4 else []))
    return "\n".join(partes)


def gerar_html() -> str:
    areas = _areas()
    indice = ["<ol class='indice'>"]
    corpo = []
    for area, topicos in areas:
        ancora = f"area-{abs(hash(area)) % 10**8}"
        indice.append(f"<li><a href='#{ancora}'>{html.escape(area)}</a><ul>"
                      + "".join(f"<li><a href='#{t['id']}'>{html.escape(t['titulo'])}</a></li>" for t in topicos) + "</ul></li>")
        corpo.append(f"<h2 id='{ancora}'>{html.escape(area)}</h2>")
        for t in topicos:
            corpo.append(f"<h3 id='{t['id']}'>{html.escape(t['titulo'])}</h3>")
            corpo.append(_blocos(t.get("blocos", [])))
            corpo.append("<p class='topo'><a href='#indice'>↑ voltar ao índice</a></p>")
    indice.append("</ol>")
    return ("<!DOCTYPE html><html lang='pt-BR'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Manual do OpenSAC</title>"
            f"<style>{ESTILO}</style></head><body><h1>Manual do OpenSAC</h1>"
            "<p>Tudo o que o programa faz, tela por tela. O mesmo texto aparece na Ajuda (F1 / ❓) de cada janela. "
            "Para guardar ou imprimir: Ctrl+P no navegador (dá para salvar em PDF).</p>"
            f"<h2 id='indice'>Índice</h2>{''.join(indice)}{''.join(corpo)}</body></html>")


def salvar_manual(destino: Path) -> Path:
    destino = Path(destino)
    destino.write_text(gerar_html(), encoding="utf-8")
    return destino


def abrir_manual() -> Path:
    """Gera o manual numa pasta temporária e abre no navegador."""
    import tempfile

    from opensac_terminal.telas.base import abrir_arquivo
    arq = salvar_manual(Path(tempfile.mkdtemp(prefix="opensac-manual-")) / "Manual do OpenSAC.html")
    abrir_arquivo(str(arq))
    return arq
