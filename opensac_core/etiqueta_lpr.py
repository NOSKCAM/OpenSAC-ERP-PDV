"""Abre um modelo de etiqueta do Tecnobyte (.lpr) e transforma no desenho do OpenSAC.

O arquivo é um cabeçalho de tamanho fixo (a folha: linhas, colunas, margens, tamanho e espaços, em cm) seguido de um
registro de tamanho fixo por campo (nome, posição, letra). Só leitura: o arquivo da loja nunca é alterado.
"""
from __future__ import annotations

import struct

from opensac_core.dinheiro import num_txt
from opensac_core.etiquetas import ErroEtiqueta, validar_layout

CABECALHO, REGISTRO = 0x88, 0x80
FOLHAS = {1: (215.9, 279.4), 9: (210.0, 297.0)}   # números de papel do Windows: carta e A4
PRODUTO = {"Titulo": "titulo", "Data": "data", "Descricao": "descricao", "Unidade": "unidade", "Referencia": "referencia",
           "Codigo": "codigo_puro", "PrecoVenda": "preco_puro", "Preco_venda": "preco_puro", "CodigoBarras": "codigo_barras",
           "Codigo_barras": "codigo_barras", "Complemento": "complemento", "Localizacao": "localizacao"}
CLIENTE = {"Nome": "nome", "Logradouro": "endereco", "Endereco": "endereco", "Bairro": "bairro", "CEP": "cep_puro",
           "Localidade": "localidade", "Municipio": "localidade", "UF": "uf", "Pais": "pais"}
ALINHA = {2: "centro", 3: "dir"}


def _texto(b: bytes, o: int) -> str:
    return b[o + 1:o + 1 + b[o]].decode("cp1252", "replace").strip()


def ler(dados: bytes) -> dict:
    """{"nome", "layout", "folha": {colunas, linhas, margem, topo, espaco, espaco_v, larg_et, alt_et, papel}, "avisos"}"""
    if len(dados) < CABECALHO + REGISTRO or not dados[1:].startswith(b"TBLabelPrinter"):
        raise ErroEtiqueta("este arquivo não é um modelo de etiqueta do Tecnobyte (.lpr)")
    linhas, colunas = struct.unpack_from("<HH", dados, 0x38)
    esq, topo, larg, alt = (round(v * 10, 2) for v in struct.unpack_from("<4d", dados, 0x40))
    papel_larg, papel_alt = (round(v * 10, 1) for v in struct.unpack_from("<2d", dados, 0x68))
    esp_h, esp_v = (round(v * 10, 2) for v in struct.unpack_from("<2d", dados, 0x78))
    if papel_larg < 50 or papel_alt < 50:
        papel_larg, papel_alt = FOLHAS.get(dados[0x60], FOLHAS[9])
    papel = "a4" if (papel_larg, papel_alt) == FOLHAS[9] else f"{num_txt(papel_larg)}x{num_txt(papel_alt)}"
    campos, avisos, tipo = [], [], None
    for o in range(CABECALHO, len(dados) - REGISTRO + 1, REGISTRO):
        b = dados[o:o + REGISTRO]
        nome = _texto(b, 0)
        if not nome or not b[0x78]:      # campo desligado no modelo ("Imprimir?" = não)
            continue
        if tipo is None:
            tipo = "clientes" if nome in CLIENTE else "produtos"
        campo = (CLIENTE if tipo == "clientes" else PRODUTO).get(nome)
        x, y, w, h = (round(max(0.0, v) * 10, 2) for v in struct.unpack_from("<4d", b, 0x28))
        if campo is None or x >= larg or y >= alt:
            avisos.append(f"campo “{nome}” ficou de fora")
            continue
        corpo = min(72, max(4, abs(struct.unpack_from("<i", b, 0x6c)[0]) or 10))
        w = min(w or larg - x, larg - x)                       # sem tamanho no modelo = até o fim da etiqueta
        h = min(h or corpo * 0.42, alt - y)
        item = {"tipo": "campo", "campo": campo, "x": x, "y": y, "w": w, "h": h, "corpo": corpo,
                "negrito": bool(b[0x70] & 1), "alinha": ALINHA.get(b[0x48], "esq")}
        if campo == "codigo_barras" and h >= 8:                # quadro alto: cabe o desenho das barras
            item = {"tipo": "barras", "campo": campo, "x": x, "y": y, "w": w, "h": h}
        campos.append(item)
    if not campos:
        raise ErroEtiqueta("o modelo não tem nenhum campo para imprimir")
    layout = validar_layout({"largura_mm": larg, "altura_mm": alt, "tipo": tipo, "campos": campos})
    return {"nome": _texto(dados, 0x18) or "Etiqueta do Tecnobyte", "layout": layout, "avisos": avisos,
            "folha": {"colunas": colunas, "linhas": linhas, "margem": esq, "topo": topo, "espaco": esp_h, "espaco_v": esp_v,
                      "larg_et": larg, "alt_et": alt, "papel": papel}}
