"""Papéis de impressão mais usados. Largura/altura do papel e a área onde a impressora realmente imprime (mm).

altura None = rolo contínuo: a folha cresce conforme o conteúdo. Valores comuns de mercado; confira no manual da sua impressora.
"""
PAPEIS = {
    "bobina80": {"nome": "Bobina 80 mm (cupom)", "largura": 80, "altura": None, "util": 72, "margem": 3},
    "bobina58": {"nome": "Bobina 58 mm (cupom)", "largura": 58, "altura": None, "util": 48, "margem": 3},
    "a4": {"nome": "Folha A4", "largura": 210, "altura": 297, "util": 210, "margem": 15},
    "carta": {"nome": "Carta (215,9 × 279,4 mm)", "largura": 215.9, "altura": 279.4, "util": 215.9, "margem": 15},
    "meia": {"nome": "Meia folha A4 (A5 deitada)", "largura": 210, "altura": 148.5, "util": 210, "margem": 15},
    "et_40x25": {"nome": "Etiqueta adesiva 40 × 25 mm (rolo)", "largura": 40, "altura": 25, "util": 38, "margem": 1},
    "et_60x40": {"nome": "Etiqueta adesiva 60 × 40 mm (rolo)", "largura": 60, "altura": 40, "util": 58, "margem": 1},
    "et_100x50": {"nome": "Etiqueta adesiva 100 × 50 mm (rolo)", "largura": 100, "altura": 50, "util": 98, "margem": 1},
}
PADRAO_CUPOM = "bobina80"   # o mais comum em PDV; é o que impressoras de cupom de 80 mm (como as Elgin) usam
import re

MM = 72 / 25.4


def personalizado(papel: str | None) -> tuple[float, float] | None:
    """Papel personalizado escrito como "LARGURAxALTURA" em mm (ex.: 210x140): (largura, altura) em mm, ou None."""
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)\s*", papel or "")
    if not m:
        return None
    larg, alt = (float(g.replace(",", ".")) for g in m.groups())
    return (larg, alt) if 50 <= larg <= 600 and 50 <= alt <= 1200 else None


def valido(papel: str | None) -> bool:
    return bool(papel) and (papel in PAPEIS or personalizado(papel) is not None)


def pontos(papel: str) -> tuple[float, float | None, float]:
    """(largura, altura ou None, margem) em pontos do PDF. Aceita também o personalizado "LxA" (mm, margem de 10 mm)."""
    medida = personalizado(papel)
    if medida:
        return medida[0] * MM, medida[1] * MM, 10 * MM
    p = PAPEIS.get(papel) or PAPEIS["a4"]
    return p["largura"] * MM, (p["altura"] * MM if p["altura"] else None), p["margem"] * MM
