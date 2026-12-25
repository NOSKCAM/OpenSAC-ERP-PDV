"""Gera opensac_server/web/icones.js, os ícones coloridos do app. Rodar só quando mudar um desenho:

    python instalador/icones_app.py

Usa os ícones do menu do computador (assets/icones/menu) e, para as telas que só o app tem, desenhos no mesmo estilo.
Precisa do Pillow só aqui.
"""
import base64
import io
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MENU = RAIZ / "opensac_terminal" / "assets" / "icones" / "menu"
DO_MENU = {"vender": "vendas", "clientes": "clientes", "contas": "contas_receber", "pagar": "contas_pagar", "produtos": "produtos", "compras": "compras",
           "fornecedores": "fornecedores", "devolucao": "devolucao", "promocoes": "promocoes", "banco": "movimento_bancario",
           "telefones": "telefones", "listas": "listas", "manual": "manual", "tabelas": "consultar_precos", "conta": "trocar_usuario"}
AZ, CZ, VD, VC, AM, LR, VM, RX, BR = "#3b8fe0", "#dce6f0", "#22a565", "#b9ecd0", "#ffc93c", "#f0913a", "#e5484d", "#8b5cf6", "#fff"


def r(x, y, w, h, cor, raio=2):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{raio}" fill="{cor}"/>'


def c(x, y, raio, cor):
    return f'<circle cx="{x}" cy="{y}" r="{raio}" fill="{cor}"/>'


def t(d, cor="none", extra=""):
    return f'<path d="{d}" fill="{cor}" {extra}/>'


def cifrao(x, y, e=1):
    return t(f"M{x + 2.6 * e} {y - 2.4 * e}c-1-1.4-5-1.4-5 .6s5 1.4 5 3.6-4 2-5.2.4M{x} {y - 5 * e}v{10 * e}", "none", 'stroke-width="1.6"')


def folha(x=9, y=4, w=26, h=36, cor=BR):
    return t(f"M{x} {y}h{w - 8}l8 8v{h - 8}h-{w}z", cor) + t(f"M{x + w - 8} {y}v8h8", CZ)


BARRAS = "M{0} 14v20M{1} 14v20M{2} 14v20"
DESENHOS = {
    "inicio": t("M9 22v19a2 2 0 0 0 2 2h26a2 2 0 0 0 2-2V22", BR) + t("M4 25L24 6l20 19-3.5 3.5L24 13 7.500 28.500z", VD) + r(19, 28, 10, 15, LR) + c(26, 36, .8, BR) + r(33, 7, 5, 8, AM, 1),
    "vendas": t("M8 4l3.500 3L15 4l3.500 3L22 4l3.500 3L29 4l3 3v32l-3 3-3.500-3-3.500 3-3.500-3-3.500 3-3.500-3L8 42z", BR) + r(13, 12, 14, 5, VC, 1) + t("M13 22h8M13 27h11M13 32h6")
              + c(35, 33, 10, VD) + t("M30 33l3.500 3.500 6.500-7", "none", 'stroke="#fff" stroke-width="3"'),
    "mais": "".join(r(x, y, 16, 16, cor, 5) for x, y, cor in ((5, 5, AZ), (27, 5, VD), (5, 27, AM), (27, 27, RX))),
    "caixa": r(5, 24, 38, 18, "#5b6b80", 3) + r(9, 28, 30, 9, BR) + t("M10 24l4-10h20l4 10z", CZ) + r(12, 6, 20, 14, VC, 2) + c(22, 13, 4, VD) + c(36, 13, 7, AM) + cifrao(36, 13, .8) + r(20, 31, 8, 3, AM, 1),
    "relatorios": folha() + r(14, 26, 4, 9, AZ, 1) + r(20, 20, 4, 15, VD, 1) + r(26, 23, 4, 12, LR, 1) + t("M14 12h10M14 16h6") + c(37, 36, 8, AM) + t("M37 36v-8a8 8 0 0 1 8 8z", RX),
    "inventario": r(8, 7, 26, 36, AM, 3) + r(12, 12, 18, 27, BR, 1) + r(15, 4, 12, 7, CZ, 2) + t("M15 18l2 2 3-4M15 26l2 2 3-4M23 19h4M23 27h4M15 34h12") + t("M29 31l8-4 8 4v9l-8 4-8-4z", LR) + t("M29 31l8 4 8-4M37 35v9"),
    "conferencia": t("M6 17l15-7 15 7v18l-15 7-15-7z", LR) + t("M6 17l15 7 15-7M21 24v18") + t("M13.500 13.500l15 7v6l4-2v-6l-15-7z", AM) + c(36, 34, 10, VD) + t("M31 34l3.500 3.500 6.500-7", "none", 'stroke="#fff" stroke-width="3"'),
    "saidas": t("M5 18l14-7 14 7v17l-14 7-14-7z", LR) + t("M5 18l14 7 14-7M19 25v17") + t("M12 14.500l14 7", "none") + c(36, 15, 9.500, VM) + t("M31.500 15h9", "none", 'stroke="#fff" stroke-width="3.200"') + t("M36 28v12M31.500 36l4.500 5 4.500-5", "none", f'stroke="{VM}" stroke-width="3"'),
    "etiquetas": r(4, 10, 40, 28, BR, 3) + r(4, 10, 40, 8, AM, 3) + t("M10 23v10M14 23v10M17 23v7M20 23v10M24 23v7M27 23v10") + t("M31 24h9M31 28h6") + t("M10 14h12") + r(30, 31, 10, 4, VC, 1),
    "boletos": folha(6, 4, 30, 38) + r(10, 9, 9, 5, AZ, 1) + t("M10 19h20M10 23h14") + t("M11 28v9M14 28v9M18 28v9M20.500 28v9M24 28v9M28 28v9M31 28v9") + c(37, 35, 8, AM) + cifrao(37, 35, .9),
    "cheques": r(3, 11, 42, 25, VC, 3) + r(7, 15, 13, 5, BR, 1) + r(30, 15, 11, 6, AM, 1) + t("M7 25h22M7 30h10") + t("M29 31c2-4 3 3 5 0s3 1 6-1", "none", f'stroke="{AZ}"') + t("M40 22l5 5-11 13-6 2 1-6z", LR) + t("M29 36l5 4"),
    "cartoes": '<g transform="rotate(-9 24 24)">' + r(9, 6, 34, 23, RX, 3) + r(9, 11, 34, 5, "#4c2d9e", 0) + "</g>" + r(4, 18, 36, 24, AZ, 3) + r(9, 24, 8, 6, AM, 1) + t("M9 35h12", "none", 'stroke="#fff"') + c(31, 35, 4, VM) + c(35, 35, 4, AM),
    "lembretes": r(5, 9, 32, 32, BR, 3) + t("M5 17v-5a3 3 0 0 1 3-3h26a3 3 0 0 1 3 3v5z", VM) + t("M13 5v7M29 5v7") + "".join(r(x, y, 4, 4, cor, 1) for x, y, cor in ((10, 21, CZ), (17, 21, CZ), (24, 21, VC), (10, 28, CZ), (17, 28, AM), (10, 35, CZ))) + c(35, 34, 10, AM) + t("M35 28v6l4 3"),
    "usuarios": c(17, 14, 7, "#f7c59f") + t("M10 13c0-9 14-9 14 0-4 0-6-2-7-4-1 2-4 4-7 4z", "#5b4636") + t("M4 39c0-19 26-19 26 0z", AZ) + c(35, 33, 10, BR) + t("M35 27v6l4 3") + c(35, 33, .8, VM),
    "auditoria": folha(6, 4, 28, 38) + t("M11 15h14M11 20h16M11 25h9M11 30h7") + r(11, 8, 9, 3.500, AZ, 1) + c(31, 29, 8.500, "#cfe8fb") + t("M37.500 35.500l7 7", "none", 'stroke-width="4.500"') + t("M27.500 29l2.500 2.500 5-5", "none", f'stroke="{VD}" stroke-width="2.800"'),
    "diagnostico": r(4, 6, 40, 28, "#24405f", 3) + r(8, 10, 32, 20, "#dff5e9", 1) + t("M8 21h8l3-7 5 12 3-8 2 3h11", "none", f'stroke="{VD}" stroke-width="2.500"') + t("M18 42h12l-2-8h-8z", CZ) + c(39, 35, 7.500, VM) + t("M39 31v8M35 35h8", "none", 'stroke="#fff" stroke-width="2.600"'),
    "ramo": r(7, 20, 34, 23, BR) + r(12, 28, 9, 15, AZ, 1) + r(26, 28, 10, 8, VC, 1) + t("M9 6h30l5 12H4z", VM) + t("M4 18a5 5 0 0 0 10 0 5 5 0 0 0 10 0 5 5 0 0 0 10 0 5 5 0 0 0 10 0z", AM) + t("M16 6l-2 12M32 6l2 12M24 6v12", "none") + c(18.500, 36, .8, AM),
    "aparelhos": r(3, 8, 28, 20, AZ, 3) + r(7, 12, 20, 12, "#d8ecff", 1) + t("M10 38h14l-3-10h-8z", CZ) + r(30, 18, 14, 25, "#24405f", 3) + r(32.500, 22, 9, 15, VC, 1) + c(34, 9, 5, AM) + t("M27 9h2M39 12l2 3", "none", 'stroke-width="2.500"'),
    "copias": t("M22 3l17 6v12c0 11-7 18-17 22C12 39 5 32 5 21V9z", VD) + t("M22 8l12 4v9c0 8-5 13-12 16-7-3-12-8-12-16v-9z", VC) + r(15, 15, 14, 14, BR, 1) + r(18, 15, 8, 5, AZ, 1) + r(18, 23, 8, 6, CZ, 1) + c(37, 36, 9, AM) + t("M37 31v9M33 37l4 4 4-4", "none", 'stroke-width="2.500"'),
    "remoto": r(3, 5, 34, 24, AZ, 3) + r(7, 9, 26, 16, "#d8ecff", 1) + t("M13 38h14l-3-9h-8z", CZ) + r(30, 17, 14, 26, "#24405f", 3) + r(32.500, 21, 9, 16, VC, 1) + t("M13 17a7 7 0 0 1 11-3M27 17a7 7 0 0 1-11 3M24 10v4h-4M16 24v-4h4"),
    "ferramentas": r(4, 20, 40, 22, VM, 4) + r(4, 27, 40, 4, "#8f1d1d", 0) + t("M16 20v-5a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v5", "none", 'stroke-width="3.500"') + r(20, 25, 8, 8, AM, 2) + t("M33 4l4 4-8 8-3-1-1-3z", CZ) + t("M9 5a6 6 0 0 0 5 9l3 3 3-3-3-3a6 6 0 0 0-5-7v5l-3 1-2-2z", CZ),
    "config": t("M21 4h6l1 5 4 2 5-3 4 5-3 4 1 4 5 2v5l-5 1-2 4 3 4-4 5-5-3-4 2-1 4h-6l-1-4-4-2-5 3-4-5 3-4-2-4-4-1v-5l5-2 1-4-3-4 4-5 5 3 4-2z", "#9fb2c8") + c(24, 24, 9.500, AZ) + c(24, 24, 4, BR),
    "notificacoes": t("M24 5c-9 0-12 7-12 14 0 9-3 12-5 15h34c-2-3-5-6-5-15 0-7-3-14-12-14z", AM) + t("M18 34a6 6 0 0 0 12 0z", LR) + t("M24 5V2.500") + t("M17 19c0-5 2-8 5-9", "none", 'stroke="#fff"') + c(36, 12, 7, VM) + t("M36 9v6M34 10.500L36 9", "none", 'stroke="#fff"'),
    "aparencia": t("M24 5C12 5 4 14 4 24s8 19 19 19c4 0 4-3 3-5-2-4 1-7 5-7h6c5 0 7-4 7-8C44 12 35 5 24 5z", "#fbe3c4") + c(13, 21, 3.500, VM) + c(20, 13, 3.500, AM) + c(30, 13, 3.500, VD) + c(37, 21, 3.500, AZ) + c(14, 31, 3.500, RX),
}
CARIMBO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" stroke="#1f3350" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'


def do_menu(nome: str) -> str:
    from PIL import Image
    img = Image.open(MENU / f"{nome}.png").convert("RGBA")
    img = img.crop(img.getbbox())
    img.thumbnail((112, 112), Image.LANCZOS)
    quadro = Image.new("RGBA", (112, 112), (0, 0, 0, 0))
    quadro.paste(img, ((112 - img.width) // 2, (112 - img.height) // 2))
    saida = io.BytesIO()
    quadro.save(saida, "WEBP", quality=82, method=6)
    return "data:image/webp;base64," + base64.b64encode(saida.getvalue()).decode()


def main() -> None:
    icones = {tela: do_menu(nome) for tela, nome in DO_MENU.items()}
    icones |= {tela: "data:image/svg+xml;base64," + base64.b64encode((CARIMBO + d + "</svg>").encode()).decode() for tela, d in DESENHOS.items()}
    corpo = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(icones.items()))
    (RAIZ / "opensac_server" / "web" / "icones.js").write_text(
        '// Gerado por instalador/icones_app.py: não editar à mão.\n"use strict";\nconst ICONES_COR = {\n' + corpo + "\n};\n", encoding="utf-8")


if __name__ == "__main__":
    main()
