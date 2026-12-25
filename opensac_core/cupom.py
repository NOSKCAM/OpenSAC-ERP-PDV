"""Cupom/pedido de bobina desenhado pelo usuário no editor (arrastar e soltar).

Cada item tem posição (x, y) e tamanho (w, h) em milímetros. Texto, lista de itens, parcelas e observações crescem
conforme o conteúdo; tudo o que está logo abaixo de um item que cresceu desce junto (o cupom é um rolo contínuo)."""
from __future__ import annotations

import textwrap

from opensac_core.dinheiro import num_txt
from opensac_core.etiquetas import MM, ErroEtiqueta
from opensac_core.pdf import LARGURA_COURIER, Documento

CAMPOS_CUPOM = {"empresa": "Nome da empresa", "titulo": "Título (VENDA Nº …)", "data": "Data", "cliente": "Cliente", "telefone": "Telefone do cliente",
                "vendedor": "Vendedor", "tabela": "Tabela de preço", "descontos": "Descontos e taxa", "total": "TOTAL",
                "extenso": "Total por extenso", "pagamento": "Pagamento", "parcelas": "Parcelas",
                "observacoes": "Observações", "rodape": "Rodapé (Configurações gerais)"}
TIPOS = ("campo", "texto", "linha", "logo", "itens")
LINHA_X = 1.2  # altura da linha = corpo × isto


def _c(campo, x, y, w, h, corpo=10, negrito=False, alinha="esq"):
    return {"tipo": "campo", "campo": campo, "x": x, "y": y, "w": w, "h": h, "corpo": corpo, "negrito": negrito, "alinha": alinha}


LAYOUTS_CUPOM = {
    "Cupom bobina 80 mm": {"largura_mm": 80, "altura_mm": 150, "tipo": "cupom", "campos": [
        _c("empresa", 2, 2, 76, 7, 14, True, "centro"),
        {"tipo": "logo", "x": 58, "y": 11, "w": 20, "h": 20},
        _c("titulo", 2, 11, 54, 7, 13, True), _c("data", 2, 19, 54, 5), _c("cliente", 2, 25, 54, 5),
        _c("vendedor", 2, 31, 54, 5), _c("tabela", 2, 36, 54, 5),
        {"tipo": "linha", "x": 2, "y": 42, "w": 76, "h": 1},
        {"tipo": "itens", "x": 2, "y": 44, "w": 76, "h": 30, "corpo": 9},
        {"tipo": "linha", "x": 2, "y": 76, "w": 76, "h": 1},
        _c("descontos", 2, 78, 76, 5), _c("total", 2, 84, 76, 8, 15, True), _c("extenso", 2, 93, 76, 8, 9),
        _c("pagamento", 2, 102, 76, 6), _c("parcelas", 2, 109, 76, 14, 9), _c("observacoes", 2, 124, 76, 12, 9)]},
    "Cupom bobina 58 mm": {"largura_mm": 58, "altura_mm": 170, "tipo": "cupom", "campos": [
        _c("empresa", 2, 2, 54, 7, 12, True, "centro"),
        {"tipo": "logo", "x": 19, "y": 10, "w": 20, "h": 18},
        _c("titulo", 2, 30, 54, 7, 12, True, "centro"), _c("data", 2, 38, 54, 5, 9), _c("cliente", 2, 44, 54, 5, 9),
        _c("vendedor", 2, 50, 54, 5, 9), _c("tabela", 2, 56, 54, 5, 9),
        {"tipo": "linha", "x": 2, "y": 62, "w": 54, "h": 1},
        {"tipo": "itens", "x": 2, "y": 64, "w": 54, "h": 34, "corpo": 8},
        {"tipo": "linha", "x": 2, "y": 100, "w": 54, "h": 1},
        _c("descontos", 2, 102, 54, 5, 9), _c("total", 2, 108, 54, 8, 14, True), _c("extenso", 2, 117, 54, 9, 8),
        _c("pagamento", 2, 127, 54, 6, 9), _c("parcelas", 2, 134, 54, 14, 8), _c("observacoes", 2, 149, 54, 12, 8)]},
}


def _com_telefone(layout: dict) -> dict:
    """Põe a linha do telefone logo abaixo do cliente e empurra o resto 6 mm para baixo."""
    cli = next(c for c in layout["campos"] if c.get("campo") == "cliente")
    passo = cli["h"] + 1
    for c in layout["campos"]:
        if c["y"] > cli["y"]:
            c["y"] += passo
    layout["campos"].append({**cli, "campo": "telefone", "y": cli["y"] + passo, "h": cli["h"]})
    layout["altura_mm"] += passo
    return layout


for _l in LAYOUTS_CUPOM.values():
    _com_telefone(_l)


def validar(layout: dict) -> dict:
    try:
        w, h = float(layout["largura_mm"]), float(layout["altura_mm"])
        campos = layout["campos"]
    except (KeyError, TypeError, ValueError):
        raise ErroEtiqueta("layout inválido: faltam largura, altura ou itens") from None
    if not (40 <= w <= 120 and 40 <= h <= 600) or not isinstance(campos, list) or len(campos) > 60:
        raise ErroEtiqueta("cupom: largura de 40 a 120 mm, altura de 40 a 600 mm e até 60 itens")
    if sum(c.get("tipo") == "itens" for c in campos) > 1 or sum(c.get("tipo") == "logo" for c in campos) > 1:
        raise ErroEtiqueta("cupom: só pode haver uma lista de itens e uma logo")
    for c in campos:
        if c.get("tipo") not in TIPOS:
            raise ErroEtiqueta("cupom: tipo de item desconhecido")
        if c["tipo"] == "campo" and c.get("campo") not in CAMPOS_CUPOM:
            raise ErroEtiqueta(f"cupom: campo desconhecido ({c.get('campo')})")
        try:
            x, y, cw, ch = (float(c[k]) for k in ("x", "y", "w", "h"))
            corpo = float(c.get("corpo", 9))
        except (KeyError, TypeError, ValueError):
            raise ErroEtiqueta("cupom: cada item precisa de x, y, w e h") from None
        if x < 0 or y < 0 or cw <= 0 or ch <= 0 or x + cw > w + 0.01 or y + ch > h + 0.01 or not 4 <= corpo <= 72:
            raise ErroEtiqueta("cupom: item fora do papel ou com tamanho impossível")
        if c.get("alinha", "esq") not in ("esq", "centro", "dir"):
            raise ErroEtiqueta("cupom: alinhamento inválido")
    return layout


def _largura_texto(texto: str, corpo: float, negrito: bool, mono: bool = False) -> float:
    return len(texto) * corpo * (LARGURA_COURIER if mono else (0.58 if negrito else 0.52))


def _quebrar(texto: str, largura_pt: float, corpo: float, negrito: bool, mono: bool = False) -> list[str]:
    cols = max(1, int(largura_pt / _largura_texto("x", corpo, negrito, mono)))
    saida: list[str] = []
    for par in str(texto).split("\n"):
        saida += textwrap.wrap(par, cols, break_long_words=True) or [""]
    return saida


def _linhas_itens(itens: list[dict], w_pt: float, corpo: float) -> list[tuple[str, str]]:
    """Cada linha: (texto à esquerda, texto à direita)."""
    saida: list[tuple[str, str]] = []
    for i in itens:
        for parte in _quebrar(f"{i['codigo'][:6]} {i['descricao']}", w_pt, corpo, False, True):
            saida.append((parte, ""))
        saida.append((f"{i['qtd']} x {i['preco']}", f"{i['total']:.2f}"))
        saida += [(e, "") for e in i["extras"]]
    return saida


def _desenhar_texto(d: Documento, c: dict, linhas: list[str], x: float, y_topo: float, w: float, corpo: float, neg: bool):
    for n, linha in enumerate(linhas):
        larg = _largura_texto(linha, corpo, neg)
        dx = {"centro": (w - larg) / 2, "dir": w - larg}.get(c.get("alinha", "esq"), 0)
        d.texto_em(x + max(0, dx), y_topo - corpo * 0.9 - n * corpo * LINHA_X, linha, corpo, neg)


def cupom_pdf(layout: dict, dados: dict, logo: bytes | None = None) -> bytes:
    """dados: textos por campo (CAMPOS_CUPOM) + "itens": [{codigo, descricao, qtd, preco, total, extras}]."""
    validar(layout)
    campos = [dict(c) for c in layout["campos"]]
    larg = layout["largura_mm"] * MM
    preparados = []
    for c in campos:
        corpo, neg = float(c.get("corpo", 9)), bool(c.get("negrito"))
        w_pt = c["w"] * MM
        if c["tipo"] == "campo":
            texto = dados.get(c["campo"], "")
            linhas = _quebrar(texto, w_pt, corpo, neg) if texto else []
            need = max(c["h"], len(linhas) * corpo * LINHA_X / MM) if linhas else c["h"]
        elif c["tipo"] == "texto":
            linhas = _quebrar(c.get("texto", ""), w_pt, corpo, neg)
            need = max(c["h"], len(linhas) * corpo * LINHA_X / MM)
        elif c["tipo"] == "itens":
            linhas = _linhas_itens(dados.get("itens", []), w_pt, corpo)
            need = len(linhas) * corpo * LINHA_X / MM + 1
        else:
            linhas, need = [], c["h"]
        preparados.append((c, linhas, need))
    # o que está abaixo de um item que cresceu (ou encolheu) desce (ou sobe) junto
    desloc = [0.0] * len(preparados)
    for g, (cg, _l, need) in enumerate(preparados):
        extra = need - cg["h"]
        if abs(extra) < 0.01:
            continue
        for f, (cf, _l2, _n) in enumerate(preparados):
            if f != g and cf["y"] >= cg["y"] + cg["h"] - 0.01:
                desloc[f] += extra
    base = max(c["y"] + c["h"] + desloc[n] for n, (c, _l, _nd) in enumerate(preparados)) if preparados else 20
    alt = max(30.0, base + 3) * MM
    d = Documento("Cupom", larg, alt, 0)
    for n, (c, linhas, _need) in enumerate(preparados):
        x, y_topo, w = c["x"] * MM, alt - (c["y"] + desloc[n]) * MM, c["w"] * MM
        corpo, neg = float(c.get("corpo", 9)), bool(c.get("negrito"))
        if c["tipo"] == "linha":
            d.paginas[-1].append(b"0.6 w %.2f %.2f m %.2f %.2f l S" % (x, y_topo, x + w, y_topo))
        elif c["tipo"] == "logo":
            if logo:
                d.imagem_em(logo, x, y_topo - c["h"] * MM, c["h"] * MM, w)
        elif c["tipo"] == "itens":
            for k, (esq, dir_) in enumerate(linhas):
                y = y_topo - corpo * 0.9 - k * corpo * LINHA_X
                d.paginas[-1].append(b"BT /F1 %.1f Tf %.2f %.2f Td (%s) Tj ET" % (
                    corpo, x, y, esq.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace")))
                if dir_:
                    d.paginas[-1].append(b"BT /F1 %.1f Tf %.2f %.2f Td (%s) Tj ET" % (
                        corpo, x + w - len(dir_) * corpo * LARGURA_COURIER, y, dir_.encode("latin-1", "replace")))
        else:
            _desenhar_texto(d, c, linhas, x, y_topo, w, corpo, neg)
    return d.gerar()


def titulo_documento(con, v) -> str:
    """VENDA / ORÇAMENTO, ou o título das Configurações gerais (como no original: “Título do pedido/orçamento”)."""
    from opensac_core import configuracao
    if v["orcamento"] and v["pendente"]:
        return "VENDA NÃO CONCLUÍDA"
    chave, padrao = ("orcamento_titulo", "ORÇAMENTO") if v["orcamento"] else ("venda_titulo", "VENDA")
    return (configuracao.obter(con, chave) or "").strip() or padrao


def rodape_documento(con, v, bobina: bool = False) -> str:
    """Mensagem do fim do pedido/orçamento (Configurações gerais); na bobina usa o rodapé próprio dela."""
    from opensac_core import configuracao
    base = "orcamento_rodape" if v["orcamento"] and not v["pendente"] else "venda_rodape"
    return (configuracao.obter(con, base + ("_bobina" if bobina else "")) or "").strip()


def itens_impressos(con, venda, codigo: str = "p.codigo", ordem: str = "i.id") -> list[dict]:
    """Itens da venda para imprimir. Com a opção "Agrupar itens duplicados" ligada, o mesmo produto com o mesmo preço,
    desconto e embalagem sai numa linha só, com as quantidades somadas (só na impressão)."""
    from opensac_core import configuracao
    itens = [dict(i) for i in con.execute(
        f"SELECT {codigo} AS codigo, p.descricao, i.produto_id, i.quantidade q, i.preco_unitario pu, i.desconto, i.embalagem, i.fator, "
        f"p.unidade FROM itens_venda i JOIN produtos p ON p.id = i.produto_id WHERE i.venda_id = ? ORDER BY {ordem}", (venda["id"],))]
    orcamento = venda["orcamento"] and not venda["pendente"]
    if configuracao.obter(con, "orcamento_agrupar_itens" if orcamento else "venda_agrupar_itens") != "1":
        return itens
    juntos: dict[tuple, dict] = {}
    for i in itens:
        chave = (i["produto_id"], i["pu"], round(i["desconto"] / i["q"], 4) if i["q"] else 0, i["embalagem"], i["fator"])
        if chave in juntos:
            juntos[chave]["q"] = round(juntos[chave]["q"] + i["q"], 6)
            juntos[chave]["desconto"] = round(juntos[chave]["desconto"] + i["desconto"], 2)
        else:
            juntos[chave] = i
    return list(juntos.values())


def dados_da_venda(con, venda_id: int, empresa: str) -> dict:
    """Textos de cada campo do cupom para uma venda real (mesmos textos do pedido padrão)."""
    from opensac_core import configuracao, ramos
    from opensac_core.extenso import moeda_por_extenso
    from opensac_core.pdf import _brl, _preco, data_br
    from opensac_core.servicos import FORMAS_PAGAMENTO, ErroNegocio, numero_visivel
    v = con.execute("SELECT v.*, COALESCE(c.nome,'') cliente, COALESCE(c.telefone,'') fone, COALESCE(vd.nome,'') vendedor "
                    "FROM vendas v LEFT JOIN clientes c ON c.id = v.cliente_id "
                    "LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE v.id = ?", (venda_id,)).fetchone()
    if v is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    tipo = titulo_documento(con, v)
    casas = int(configuracao.obter(con, "casas_preco"))
    itens, dos_produtos = [], ramos.impressos_dos_produtos(con, venda_id)
    for i in itens_impressos(con, v):
        q = f"{num_txt(i['q'] / i['fator'])}"
        extras = (["  " + dos_produtos[i["produto_id"]]] if i["produto_id"] in dos_produtos else []) + \
                 ([f"  {q} {i['embalagem']} = {num_txt(i['q'])} {i['unidade'] or 'UN'}"] if i["embalagem"] else []) + \
                 ([f"  desconto de {_brl(i['desconto'])}"] if i["desconto"] else [])
        itens.append({"codigo": i["codigo"], "descricao": i["descricao"], "qtd": q, "preco": _preco(i["pu"] * i["fator"], casas),
                      "total": i["q"] * i["pu"] - i["desconto"], "extras": extras})
    forma = FORMAS_PAGAMENTO.get(v["forma_pagamento"] or "")
    if v["forma_pagamento"] == "varias":
        from opensac_core.servicos import texto_pagamento
        forma = texto_pagamento(con, venda_id)
    pagamento = ""
    if forma and not v["orcamento"]:
        pagamento = f"Pagamento: {forma}" + (f"   recebido {_brl(v['recebido'])}   troco {_brl(v['troco'])}" if v["troco"] else "")
    parcelas = con.execute("SELECT parcela, valor, vencimento FROM titulos WHERE tipo='receber' AND origem_id=? ORDER BY parcela",
                           (venda_id,)).fetchall() if not v["orcamento"] else []
    tabela = ""
    if v["tabela_preco_id"]:
        t = con.execute("SELECT nome FROM tabelas_preco WHERE id = ?", (v["tabela_preco_id"],)).fetchone()
        tabela = f"Tabela de preço: {t['nome'] if t else v['tabela_preco_id']}"
    desc = ([f"Descontos: {_brl(v['desconto'])}"] if v["desconto"] else []) + ([f"Taxa do pagamento: {_brl(v['taxa'])}"] if v["taxa"] else [])
    chaves = v.keys()
    desc += [f"{rotulo}: {_brl(v[c])}" for c, rotulo in (("frete", "Frete"), ("seguro", "Seguro"), ("despesas", "Outras despesas"))
             if c in chaves and v[c]]
    return {"empresa": empresa, "titulo": f"{tipo} Nº {numero_visivel(venda_id)}" + ("  (ESTORNADO)" if v["estornada"] else ""),
            "data": f"Data: {data_br(v['data'])}" + (f" {v['hora'][:5]}" if "hora" in v.keys() and v["hora"] else ""), "cliente": f"Cliente: {v['cliente'] or 'consumidor'}", "telefone": f"Telefone: {v['fone']}" if v["fone"] else "",
            "vendedor": f"Vendedor: {v['vendedor']}" if v["vendedor"] else "", "tabela": tabela, "descontos": "\n".join(desc),
            "total": f"TOTAL: {_brl(v['total'])}",
            "extenso": "(" + moeda_por_extenso(v["total"], configuracao.obter(con, "moeda_singular"),
                                               configuracao.obter(con, "moeda_plural")) + ")",
            "pagamento": pagamento,
            "parcelas": "Parcelas\n" + "\n".join(f"{venda_id}-{p['parcela']} vence {data_br(p['vencimento'])}  {_brl(p['valor'])}" for p in parcelas)
            if parcelas else "",
            "observacoes": "\n".join(ramos.linhas(con, "venda", venda_id, so_impresso=True) + ([f"Observações:\n{v['observacoes']}"] if v["observacoes"] else [])),
            "itens": itens,
            "rodape": rodape_documento(con, v, bobina=True)}


def venda_html(con, venda_id: int, empresa: str) -> str:
    """Pedido/orçamento em HTML (Shift+Ctrl+F5 no original): abre no navegador e vai por e-mail. O rodapé HTML
    das Configurações gerais entra como está (é HTML do próprio dono); o resto é escapado."""
    from html import escape

    from opensac_core import configuracao
    from opensac_core.pdf import _brl
    d = dados_da_venda(con, venda_id, empresa)
    v = con.execute("SELECT orcamento, pendente FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    chave = "orcamento_rodape_html" if v["orcamento"] and not v["pendente"] else "venda_rodape_html"
    rodape_html = (configuracao.obter(con, chave) or "").strip()

    def bloco(texto: str) -> str:
        return f"<p>{escape(texto).replace(chr(10), '<br>')}</p>" if texto else ""
    linhas = "".join(
        f"<tr><td>{escape(str(i['codigo']))}</td><td>{escape(i['descricao'])}"
        + "".join(f"<br><small>{escape(x.strip())}</small>" for x in i["extras"])
        + f"</td><td class=n>{escape(i['qtd'])}</td><td class=n>{escape(i['preco'])}</td><td class=n>{escape(_brl(i['total']))}</td></tr>"
        for i in d["itens"])
    cabecalho = " · ".join(escape(x) for x in (d["data"], d["cliente"], d["telefone"], d["vendedor"], d["tabela"]) if x)
    rodape = rodape_html or bloco(d["rodape"])
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{escape(d['titulo'])}</title>
<style>body{{font-family:Arial,Helvetica,sans-serif;max-width:800px;margin:24px auto;color:#222}}
table{{border-collapse:collapse;width:100%}}th,td{{border-bottom:1px solid #ccc;padding:6px;text-align:left;vertical-align:top}}
th{{background:#eee}}.n{{text-align:right}}h1{{margin:0}}h2{{margin:4px 0 12px}}.total{{font-size:1.3em;font-weight:bold;text-align:right}}</style>
</head><body>
<h1>{escape(d['empresa'])}</h1><h2>{escape(d['titulo'])}</h2>
<p>{cabecalho}</p>
<table><tr><th>Código</th><th>Descrição</th><th class=n>Qtde</th><th class=n>Preço</th><th class=n>Total</th></tr>{linhas}</table>
{bloco(d['descontos'])}<p class=total>{escape(d['total'])}</p><p>{escape(d['extenso'])}</p>
{bloco(d['pagamento'])}{bloco(d['parcelas'])}{bloco(d['observacoes'])}
<footer>{rodape}</footer>
</body></html>
"""


DADOS_AMOSTRA = {
    "empresa": "Minha Loja", "titulo": "VENDA Nº 25", "data": "Data: 18/12/2026 14:30", "cliente": "Cliente: Maria da Silva", "telefone": "Telefone: (81) 99999-0000",
    "vendedor": "Vendedor: Carlos", "tabela": "", "descontos": "Descontos: R$ 2,00", "total": "TOTAL: R$ 48,50",
    "extenso": "(quarenta e oito reais e cinquenta centavos)", "pagamento": "Pagamento: Dinheiro   recebido R$ 50,00   troco R$ 1,50",
    "parcelas": "", "observacoes": "", "rodape": "Obrigado pela preferência!",
    "itens": [{"codigo": "1", "descricao": "Caderno 96 folhas capa dura", "qtd": "2", "preco": "12,50", "total": 25.0, "extras": []},
              {"codigo": "27", "descricao": "Caneta azul", "qtd": "5", "preco": "5,10", "total": 25.5, "extras": []}]}


def obter_layout_pedido(con):
    """Layout escolhido em Configurações (pedido_layout) ou None para o pedido padrão."""
    from opensac_core import configuracao, etiquetas
    nome = configuracao.obter(con, "pedido_layout")
    if not nome:
        return None
    try:
        lay = etiquetas.obter_layout(con, nome)
    except ErroEtiqueta:
        return None
    return lay if lay.get("tipo") == "cupom" else None
