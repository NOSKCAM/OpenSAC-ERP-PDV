"""Várias etiquetas por folha (grade colunas × linhas) sem desperdiçar papel.

O usuário diz quantas colunas e linhas cabem, as margens e o espaço entre as etiquetas; o tamanho de cada
etiqueta sai da conta. "Começar na posição N" aproveita uma folha já usada pela metade.
"""
from opensac_core.dinheiro import num_txt
from opensac_core.papeis import PAPEIS as _CATALOGO
from opensac_core.pdf import Documento

MM = 72 / 25.4  # pontos por milímetro
MEDIDAS = ("topo", "espaco_v", "larg_et", "alt_et")
GUIA = "▲ topo da folha · frente (lado impresso)"


def _guia(d: Documento, g: dict, margem_mm: float, papel: str) -> None:
    """Texto pequeno e bem claro na margem de cima (lado certo da folha) e marcas de corte nas margens:
    uma risquinha por linha/coluna, para passar o estilete reto por todas as folhas empilhadas."""
    if papel != "a4" or margem_mm < 5 or g["topo_mm"] < 5:
        return
    larg, alt = d.largura, d.altura
    d.texto_em(MM * 5, alt - MM * 3.2, GUIA.replace("▲", "^"), 6, cinza=0.72)   # fonte padrão do PDF não tem a seta
    # pontilhadas, cinza claro, da borda da grade até a borda da folha: ficam alinhadas com cada corte e não invadem etiqueta
    x0, y0, w, h = (g[k] * MM for k in ("margem_mm", "topo_mm", "largura_mm", "altura_mm"))
    ex, ey, colunas, linhas = g["espaco_mm"] * MM, g["espaco_v_mm"] * MM, g["colunas"], g["linhas"]
    xf, yf = x0 + colunas * w + (colunas - 1) * ex, alt - y0 - linhas * h - (linhas - 1) * ey
    xs = [x0] + [x0 + k * (w + ex) - ex / 2 for k in range(1, colunas)] + [xf]
    ys = [alt - y0] + [alt - y0 - k * (h + ey) + ey / 2 for k in range(1, linhas)] + [yf]
    tracos = []
    for x in xs:
        tracos += [(x, alt - y0 - 1, x, alt - 4.5 * MM), (x, yf + 1, x, 1)]
    for y in ys:
        tracos += [(x0 + 1, y, 1, y), (xf - 1, y, larg - 1, y)]
    for xa, ya, xb, yb in tracos:
        d.paginas[-1].append(b"0.3 w 0.6 G [1 1.5] 0 d %.2f %.2f m %.2f %.2f l S [] 0 d 0 G 0.5 w" % (xa, ya, xb, yb))


def _tamanho(papel: str) -> tuple[float, float]:
    """Largura e altura do papel em pontos: folha, etiqueta de rolo ou "LARGURAxALTURA" em mm."""
    from opensac_core.papeis import personalizado
    livre = personalizado(papel)
    if livre:
        return livre[0] * MM, livre[1] * MM
    p = _CATALOGO.get(papel)
    if p is None or p["altura"] is None:
        raise ErroEtiqueta("para etiquetas use uma folha ou uma etiqueta de rolo")
    return p["largura"] * MM, p["altura"] * MM


class ErroEtiqueta(ValueError):
    pass


def grade(colunas: int, linhas: int, margem_mm: float = 8, espaco_mm: float = 2, papel: str = "a4",
          medidas: dict | None = None) -> dict:
    """Tamanho e posição das etiquetas (mm) para a grade pedida.

    `medidas` (folha comprada pronta, como no original) separa o que muda na vertical: topo (margem de cima), espaco_v
    (entre as linhas), larg_et e alt_et (tamanho exato da etiqueta). O que faltar sai da conta de sempre."""
    medidas = {k: float(v) for k, v in (medidas or {}).items() if k in MEDIDAS and v not in (None, "")}
    if not (1 <= colunas <= 10 and 1 <= linhas <= 30):
        raise ErroEtiqueta("use de 1 a 10 colunas e de 1 a 30 linhas")
    topo, espaco_v = medidas.get("topo", margem_mm), medidas.get("espaco_v", espaco_mm)
    if not all(0 <= m <= 40 for m in (margem_mm, topo)) or not all(0 <= e <= 20 for e in (espaco_mm, espaco_v)):
        raise ErroEtiqueta("margem de 0 a 40 mm e espaço de 0 a 20 mm")
    larg, alt = (v / MM for v in _tamanho(papel))
    w = medidas.get("larg_et") or (larg - 2 * margem_mm - (colunas - 1) * espaco_mm) / colunas
    h = medidas.get("alt_et") or (alt - 2 * topo - (linhas - 1) * espaco_v) / linhas
    if w < 15 or h < 8:
        raise ErroEtiqueta(f"cada etiqueta ficaria com {w:.0f} × {h:.0f} mm: pequena demais")
    if margem_mm + colunas * w + (colunas - 1) * espaco_mm > larg + 0.6 or topo + linhas * h + (linhas - 1) * espaco_v > alt + 0.6:
        raise ErroEtiqueta(f"não cabe na folha de {num_txt(larg)} × {num_txt(alt)} mm: diminua linhas, colunas, margens ou o tamanho da etiqueta")
    return {"largura_mm": round(w, 1), "altura_mm": round(h, 1), "por_folha": colunas * linhas, "colunas": colunas, "linhas": linhas,
            "margem_mm": margem_mm, "topo_mm": topo, "espaco_mm": espaco_mm, "espaco_v_mm": espaco_v,
            "folha_larg_mm": round(larg, 1), "folha_alt_mm": round(alt, 1)}


def canto(g: dict, posicao: int) -> tuple[float, float]:
    """(esquerda, topo) em mm da etiqueta na posição 0, 1, 2… da folha."""
    return (g["margem_mm"] + posicao % g["colunas"] * (g["largura_mm"] + g["espaco_mm"]),
            g["topo_mm"] + posicao // g["colunas"] * (g["altura_mm"] + g["espaco_v_mm"]))


def paginas_necessarias(total: int, colunas: int, linhas: int, comeco: int = 1) -> int:
    por = colunas * linhas
    return max(1, -(-(total + comeco - 1) // por))


def etiquetas_pdf(textos: list[list[str]], colunas: int, linhas: int, margem_mm: float = 8, espaco_mm: float = 2,
                  comeco: int = 1, borda: bool = False, corpo: float = 9, papel: str = "a4",
                  medidas: dict | None = None) -> bytes:
    """textos: uma lista de linhas por etiqueta (a primeira sai em negrito). Devolve o PDF."""
    g = grade(colunas, linhas, margem_mm, espaco_mm, papel, medidas)
    por = colunas * linhas
    if not 1 <= comeco <= por:
        raise ErroEtiqueta(f"começar na posição de 1 a {por}")
    if not textos:
        raise ErroEtiqueta("nada para imprimir")
    larg, alt = _tamanho(papel)
    w, h = g["largura_mm"] * MM, g["altura_mm"] * MM
    d = Documento("Etiquetas", larg, alt, margem_mm * MM)
    _guia(d, g, margem_mm, papel)
    pos = comeco - 1
    for n, linhas_txt in enumerate(textos):
        if n and pos and pos % por == 0:
            d.nova_pagina()
            _guia(d, g, margem_mm, papel)
        if n == 0 and pos >= por:
            raise ErroEtiqueta("posição inicial inválida")
        x, y_topo = canto(g, pos % por)
        x, y_topo = x * MM, alt - y_topo * MM
        if borda:
            d.retangulo(x, y_topo - h, w, h)
        cols_max = max(5, int((w - 8) / (corpo * 0.5)))
        y = y_topo - 4 - corpo
        for i, t in enumerate(linhas_txt):
            if y < y_topo - h + 2:
                break  # não cabe mais: nunca desenha fora da etiqueta
            d.texto_em(x + 4, y, str(t)[:cols_max], corpo, negrito=(i == 0))
            y -= corpo + 2
        pos += 1
    return d.gerar()


def textos_produtos(con, itens: list[tuple[int, int]]) -> list[list[str]]:
    """itens: (produto_id, quantidade de etiquetas). Nome em destaque, código e preço."""
    saida = []
    for pid, qtd in itens:
        p = con.execute("SELECT codigo, descricao, preco, unidade, codigo_barras FROM produtos WHERE id = ?", (pid,)).fetchone()
        if p is None:
            raise ErroEtiqueta(f"produto {pid} não existe")
        preco = f"R$ {p['preco']:.2f}".replace(".", ",") + (f" / {p['unidade']}" if p["unidade"] else "")
        linhas = [p["descricao"], f"Cód. {p['codigo']}", preco] + ([p["codigo_barras"]] if p["codigo_barras"] else [])
        saida += [linhas] * max(1, int(qtd))
    return saida


def _pessoa(con, tabela: str, pid: int):
    if tabela not in ("clientes", "fornecedores"):
        raise ErroEtiqueta("etiqueta de endereço: clientes ou fornecedores")
    c = con.execute(f"SELECT * FROM {tabela} WHERE id = ?", (pid,)).fetchone()
    if c is None:
        raise ErroEtiqueta(f"{tabela[:-1]} {pid} não existe")
    return c


def textos_clientes(con, itens: list[tuple[int, int]], tabela: str = "clientes") -> list[list[str]]:
    """Etiqueta de endereço (cliente ou fornecedor): nome, rua e número, bairro, cidade/UF e CEP."""
    saida = []
    for cid, qtd in itens:
        c = _pessoa(con, tabela, cid)
        rua = " ".join(x for x in (c["logradouro"], c["numero"]) if x)
        cidade = "/".join(x for x in (c["localidade"], c["uf"]) if x)
        linhas = [c["nome"], rua, c["bairro"] or "", cidade + (f"  CEP {c['cep']}" if c["cep"] else "")]
        saida += [[l for l in linhas if l]] * max(1, int(qtd))
    return saida


# ---------- layouts desenhados pelo usuário (editor) ----------
CAMPOS_PRODUTO = {"descricao": "Nome do produto", "codigo": "Código", "codigo_puro": "Código (só o número)", "preco": "Preço",
                  "preco_puro": "Preço (sem a unidade)", "unidade": "Unidade", "referencia": "Referência", "complemento": "Complemento",
                  "localizacao": "Localização", "data": "Data de hoje", "codigo_barras": "Código de barras (número)",
                  "titulo": "Título das etiquetas"}
CAMPOS_CLIENTE = {"nome": "Nome", "endereco": "Rua e número", "bairro": "Bairro", "cidade": "Cidade/UF", "cep": "CEP",
                  "localidade": "Cidade", "uf": "UF", "cep_puro": "CEP (só o número)", "complemento": "Complemento", "pais": "País"}

LAYOUTS_PRONTOS = {
    "Produto com código de barras": {"largura_mm": 63, "altura_mm": 33, "tipo": "produtos", "campos": [
        {"tipo": "campo", "campo": "descricao", "x": 2, "y": 2, "w": 59, "h": 6, "corpo": 9, "negrito": True},
        {"tipo": "campo", "campo": "preco", "x": 2, "y": 9, "w": 59, "h": 8, "corpo": 14, "negrito": True},
        {"tipo": "barras", "campo": "codigo_barras", "x": 4, "y": 19, "w": 55, "h": 10}]},
    "Prateleira (nome e preço grande)": {"largura_mm": 63, "altura_mm": 33, "tipo": "produtos", "campos": [
        {"tipo": "campo", "campo": "descricao", "x": 2, "y": 2, "w": 59, "h": 7, "corpo": 10, "negrito": False},
        {"tipo": "campo", "campo": "preco", "x": 2, "y": 11, "w": 59, "h": 14, "corpo": 24, "negrito": True},
        {"tipo": "campo", "campo": "codigo", "x": 2, "y": 27, "w": 40, "h": 4, "corpo": 7, "negrito": False}]},
    "Endereço do cliente": {"largura_mm": 63, "altura_mm": 33, "tipo": "clientes", "campos": [
        {"tipo": "campo", "campo": "nome", "x": 2, "y": 3, "w": 59, "h": 6, "corpo": 10, "negrito": True},
        {"tipo": "campo", "campo": "endereco", "x": 2, "y": 11, "w": 59, "h": 5, "corpo": 9, "negrito": False},
        {"tipo": "campo", "campo": "bairro", "x": 2, "y": 17, "w": 59, "h": 5, "corpo": 9, "negrito": False},
        {"tipo": "campo", "campo": "cidade", "x": 2, "y": 23, "w": 59, "h": 5, "corpo": 9, "negrito": False}]},
}


def validar_layout(layout: dict) -> dict:
    """Confere o layout salvo pelo editor; recusa o que desenharia fora da etiqueta ou com campo desconhecido."""
    if layout.get("tipo") == "cupom":
        from opensac_core import cupom
        return cupom.validar(layout)
    if layout.get("tipo") in ("carne", "promissoria", "recibo"):
        from opensac_core import layout_documentos
        return layout_documentos.validar(layout)
    try:
        w, h = float(layout["largura_mm"]), float(layout["altura_mm"])
        campos = layout["campos"]
    except (KeyError, TypeError, ValueError):
        raise ErroEtiqueta("layout inválido: faltam largura, altura ou campos") from None
    if not (15 <= w <= 300 and 8 <= h <= 300) or not isinstance(campos, list) or len(campos) > 40:
        raise ErroEtiqueta("layout: tamanho de 15 a 300 mm e até 40 itens")
    validos = set(CAMPOS_PRODUTO) | set(CAMPOS_CLIENTE)
    for c in campos:
        if c.get("tipo") not in ("campo", "texto", "barras"):
            raise ErroEtiqueta("layout: tipo de item desconhecido")
        if c["tipo"] != "texto" and c.get("campo") not in validos:
            raise ErroEtiqueta(f"layout: campo desconhecido ({c.get('campo')})")
        try:
            x, y, cw, ch = (float(c[k]) for k in ("x", "y", "w", "h"))
            corpo = float(c.get("corpo", 9))
        except (KeyError, TypeError, ValueError):
            raise ErroEtiqueta("layout: cada item precisa de x, y, w e h") from None
        if x < 0 or y < 0 or cw <= 0 or ch <= 0 or x + cw > w + 0.01 or y + ch > h + 0.01 or not 4 <= corpo <= 72:
            raise ErroEtiqueta("layout: item fora da etiqueta ou com tamanho impossível")
        if c.get("alinha", "esq") not in ("esq", "centro", "dir"):
            raise ErroEtiqueta("layout: alinhamento inválido")
    return layout


def registros_produtos(con, itens: list[tuple[int, int]]) -> list[dict]:
    from datetime import date
    hoje, saida = f"{date.today():%d/%m/%Y}", []
    for pid, qtd in itens:
        p = con.execute("SELECT * FROM produtos WHERE id = ?", (pid,)).fetchone()
        if p is None:
            raise ErroEtiqueta(f"produto {pid} não existe")
        valor = f"R$ {p['preco']:.2f}".replace(".", ",")
        saida += [{"descricao": p["descricao"], "codigo": f"Cód. {p['codigo']}", "codigo_puro": p["codigo"], "preco_puro": valor,
                   "preco": valor + (f" / {p['unidade']}" if p["unidade"] else ""), "unidade": p["unidade"] or "",
                   "referencia": p["referencia"] or "", "complemento": p["complemento"] or "", "localizacao": p["localizacao"] or "",
                   "data": hoje, "codigo_barras": p["codigo_barras"] or p["codigo"]}] * max(1, int(qtd))
    return saida


def registros_clientes(con, itens: list[tuple[int, int]], tabela: str = "clientes") -> list[dict]:
    saida = []
    for cid, qtd in itens:
        c = _pessoa(con, tabela, cid)
        saida += [{"nome": c["nome"], "endereco": " ".join(x for x in (c["logradouro"], c["numero"]) if x),
                   "bairro": c["bairro"] or "", "cidade": "/".join(x for x in (c["localidade"], c["uf"]) if x),
                   "cep": f"CEP {c['cep']}" if c["cep"] else "", "cep_puro": c["cep"] or "", "localidade": c["localidade"] or "",
                   "uf": c["uf"] or "", "complemento": c["complemento"] or "", "pais": c["pais"] or ""}] * max(1, int(qtd))
    return saida


def desenhar_layout(d: Documento, layout: dict, dados: dict, x: float, y_topo: float, w: float, h: float) -> None:
    """Desenha um layout dentro de uma etiqueta de w × h pontos (o layout se ajusta ao tamanho da célula)."""
    from opensac_core.cupom import _largura_texto
    ex, ey = w / (layout["largura_mm"] * MM), h / (layout["altura_mm"] * MM)
    for c in layout["campos"]:
        cx, cw = x + c["x"] * MM * ex, c["w"] * MM * ex
        cy_topo, ch = y_topo - c["y"] * MM * ey, c["h"] * MM * ey
        if c["tipo"] == "barras":
            texto = str(dados.get(c["campo"], "")).strip()
            if texto:
                try:
                    d.barras(cx, cy_topo - ch, cw, ch, texto)
                except ValueError:
                    d.texto_em(cx, cy_topo - ch / 2, texto[:30], 8)   # código com acento etc.: escreve em vez de desenhar
            continue
        texto = c["texto"] if c["tipo"] == "texto" else str(dados.get(c["campo"], ""))
        corpo, neg = float(c.get("corpo", 9)), bool(c.get("negrito"))
        if texto:  # não coube: a letra encolhe até 65% antes de cortar o texto
            corpo = max(corpo * 0.65, min(corpo, corpo * cw / _largura_texto(texto, corpo, neg)))
        larg_letra = _largura_texto("x", corpo, neg)
        texto = texto[:max(3, int(cw / larg_letra + 0.01))]
        sobra = max(0.0, cw - len(texto) * larg_letra)
        dx = {"centro": sobra / 2, "dir": sobra}.get(c.get("alinha", "esq"), 0)
        d.texto_em(cx + dx, cy_topo - min(ch, corpo * 1.1) - 0.2 * corpo, texto, corpo, neg)


def etiquetas_layout_pdf(registros: list[dict], layout: dict, colunas: int, linhas: int, margem_mm: float = 8,
                         espaco_mm: float = 2, comeco: int = 1, borda: bool = False, papel: str = "a4",
                         medidas: dict | None = None) -> bytes:
    """Mesma grade de `etiquetas_pdf`, mas cada etiqueta é desenhada pelo layout do usuário (com código de barras)."""
    validar_layout(layout)
    g = grade(colunas, linhas, margem_mm, espaco_mm, papel, medidas)
    por = colunas * linhas
    if not 1 <= comeco <= por:
        raise ErroEtiqueta(f"começar na posição de 1 a {por}")
    if not registros:
        raise ErroEtiqueta("nada para imprimir")
    larg, alt = _tamanho(papel)
    w, h = g["largura_mm"] * MM, g["altura_mm"] * MM
    d = Documento("Etiquetas", larg, alt, margem_mm * MM)
    _guia(d, g, margem_mm, papel)
    for n, dados in enumerate(registros):
        pos = comeco - 1 + n
        if n and pos % por == 0:
            d.nova_pagina()
            _guia(d, g, margem_mm, papel)
        x, y_topo = canto(g, pos % por)
        x, y_topo = x * MM, alt - y_topo * MM
        if borda:
            d.retangulo(x, y_topo - h, w, h)
        desenhar_layout(d, layout, dados, x, y_topo, w, h)
    return d.gerar()


# ---------- layouts guardados no banco (valem para todos os computadores) ----------
def _garantir(con) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS layouts_impressao (nome TEXT PRIMARY KEY, json TEXT NOT NULL)")


def listar_layouts(con) -> dict:
    import json
    _garantir(con)
    saida = {n: {**l, "pronto": True} for n, l in _prontos().items()}
    for linha in con.execute("SELECT nome, json FROM layouts_impressao ORDER BY nome"):
        saida[linha["nome"]] = {**json.loads(linha["json"]), "pronto": False}
    return saida


def _prontos() -> dict:
    from opensac_core.cupom import LAYOUTS_CUPOM
    from opensac_core.layout_documentos import LAYOUTS_DOCUMENTOS
    return {**LAYOUTS_PRONTOS, **LAYOUTS_CUPOM, **LAYOUTS_DOCUMENTOS}


def obter_layout(con, nome: str) -> dict:
    todos = listar_layouts(con)
    if nome not in todos:
        raise ErroEtiqueta(f"layout '{nome}' não existe")
    return todos[nome]


def salvar_layout(con, nome: str, layout: dict) -> None:
    import json
    nome = (nome or "").strip()
    if not nome or len(nome) > 60:
        raise ErroEtiqueta("dê um nome ao layout (até 60 letras)")
    if nome in _prontos():
        raise ErroEtiqueta("esse nome é de um layout pronto: use “Salvar como…” com outro nome")
    limpo = {k: layout[k] for k in ("largura_mm", "altura_mm", "tipo", "campos") if k in layout}
    validar_layout(limpo)
    _garantir(con)
    con.execute("INSERT INTO layouts_impressao (nome, json) VALUES (?, ?) ON CONFLICT(nome) DO UPDATE SET json = excluded.json",
                (nome, json.dumps(limpo)))
    con.commit()


def excluir_layout(con, nome: str) -> None:
    if nome in _prontos():
        raise ErroEtiqueta("layout pronto não se apaga")
    _garantir(con)
    con.execute("DELETE FROM layouts_impressao WHERE nome = ?", (nome,))
    con.commit()
