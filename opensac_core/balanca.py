"""Etiqueta de balança (código de barras que começa com 2): produto + peso ou valor.

Formato de 13 dígitos: 2 CCCCC XXXXX D  (C = código do produto, X = peso em gramas ou valor em centavos, D = dígito),
ou uma máscara como a do original (C = código, T = total, P = peso), ex.: 2CCCCCTTTTTTD.
"""


def ler_etiqueta(texto: str, formato: str):
    """Devolve (código do produto, tipo, número) ou None se não for etiqueta de balança.

    tipo "peso": número em kg (gramas/1000); tipo "valor": número em reais (centavos/100).
    """
    t = (texto or "").strip()
    if len(t) != 13 or not t.isdigit() or t[0] != "2":
        return None
    if mascara_valida(formato):  # máscara do original: C = código, T = total (centavos), P = peso (gramas)
        codigo = "".join(d for d, m in zip(t, formato.upper()) if m == "C")
        tipo, letra = ("valor", "T") if "T" in formato.upper() else ("peso", "P")
        bruto = int("".join(d for d, m in zip(t, formato.upper()) if m == letra))
        return (str(int(codigo)), tipo, bruto / 100 if tipo == "valor" else bruto / 1000)
    if formato not in ("peso", "valor"):
        return None
    codigo = str(int(t[1:6]))  # sem zeros à esquerda: "00012" → "12"
    bruto = int(t[6:12])
    return (codigo, formato, bruto / 1000 if formato == "peso" else bruto / 100)


def mascara_valida(formato: str) -> bool:
    """Máscara de 13 posições começando com 2: C (código), T ou P (total ou peso, só um dos dois), D e outros dígitos
    ignorados. Ex.: 2CCCCCTTTTTTD, 2CCCCPPPPPP0D."""
    m = (formato or "").upper()
    return (len(m) == 13 and m[0] == "2" and "C" in m and (("T" in m) != ("P" in m))
            and all(ch in "CTPD" or ch.isdigit() for ch in m))
