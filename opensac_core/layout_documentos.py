"""Carnê, nota promissória e recibo desenhados pelo usuário no editor de layout (o mesmo do cupom e das etiquetas).

O layout é o tamanho de UMA ficha (uma parcela ou um recibo) com os itens em mm. Na impressão as fichas são postas lado a
lado e uma embaixo da outra na folha escolhida (A4, Carta ou personalizada), com linhas de corte entre elas.
Escolha em Configurações gerais (carne_layout, promissoria_layout, recibo_layout); vazio = o modelo padrão do OpenSAC.
"""
from __future__ import annotations

from datetime import date

from opensac_core.cupom import LINHA_X, _desenhar_texto, _quebrar
from opensac_core.dinheiro import num_txt
from opensac_core.etiquetas import MM, ErroEtiqueta
from opensac_core.pdf import Documento, _brl

DOCUMENTOS = {
    "carne": {"nome": "Carnê", "campos": {
        "empresa": "Nome da empresa", "cliente": "Cliente", "endereco": "Endereço do cliente", "parcela": "Parcela (1/3)",
        "vencimento": "Vencimento", "valor": "Valor", "documento": "Documento", "juro": "Juros após o vencimento",
        "codigo": "Código da parcela", "emissao": "Emissão", "vendedor": "Vendedor"}},
    "promissoria": {"nome": "Nota promissória", "campos": {
        "empresa": "Empresa (credor)", "numero": "Número", "vencimento": "Vencimento", "valor": "Valor",
        "extenso": "Valor por extenso", "texto": "Texto da promissória", "emitente": "Emitente (cliente)",
        "documento_cliente": "CPF/CNPJ emitente", "endereco": "Endereço do emitente", "praca": "Praça de pagamento",
        "parcela": "Parcela", "emissao": "Emissão", "documento_credor": "CPF/CNPJ do credor", "obs": "Observação da conta"}},
    "recibo": {"nome": "Recibo", "campos": {
        "empresa": "Nome da empresa", "numero": "Número", "valor": "Valor recebido", "extenso": "Valor por extenso",
        "cliente": "Cliente (pagador)", "texto": "Texto do recibo", "situacao": "Quitada / saldo",
        "data": "Data de hoje", "vencimento": "Vencimento"}},
}
TIPOS_ITEM = ("campo", "texto", "linha", "logo", "barras")


def _c(campo, x, y, w, h, corpo=10, negrito=False, alinha="esq"):
    return {"tipo": "campo", "campo": campo, "x": x, "y": y, "w": w, "h": h, "corpo": corpo, "negrito": negrito, "alinha": alinha}


# pontos de partida (o usuário abre, ajusta e salva com outro nome)
LAYOUTS_DOCUMENTOS = {
    "Carnê (modelo)": {"largura_mm": 190, "altura_mm": 70, "tipo": "carne", "campos": [
        _c("parcela", 3, 3, 45, 6, 10, True), _c("vencimento", 3, 11, 45, 5, 9), _c("valor", 3, 17, 45, 5, 9),
        _c("cliente", 3, 24, 45, 5, 8), _c("documento", 3, 30, 45, 5, 8),
        {"tipo": "linha", "x": 52, "y": 2, "w": 0.5, "h": 66},
        _c("empresa", 56, 3, 130, 7, 12, True), _c("cliente", 56, 12, 130, 5, 9), _c("documento", 56, 18, 80, 5, 9),
        _c("parcela", 140, 18, 46, 5, 9, False, "dir"), _c("vencimento", 56, 26, 70, 6, 11, True),
        _c("valor", 126, 26, 60, 6, 11, True, "dir"), _c("juro", 56, 34, 130, 5, 8),
        {"tipo": "barras", "campo": "codigo", "x": 56, "y": 50, "w": 80, "h": 12}]},
    "Promissória (modelo)": {"largura_mm": 190, "altura_mm": 90, "tipo": "promissoria", "campos": [
        {"tipo": "texto", "texto": "NOTA PROMISSÓRIA", "x": 3, "y": 3, "w": 100, "h": 8, "corpo": 16, "negrito": True},
        _c("numero", 120, 3, 66, 6, 11, True, "dir"), _c("vencimento", 3, 14, 90, 6, 11, True),
        _c("valor", 110, 14, 76, 6, 12, True, "dir"), _c("praca", 110, 21, 76, 5, 8, False, "dir"),
        _c("texto", 3, 28, 183, 22, 10.5), _c("emitente", 3, 52, 183, 5, 9), _c("documento_cliente", 3, 58, 90, 5, 9),
        _c("endereco", 3, 64, 183, 5, 9),
        {"tipo": "linha", "x": 3, "y": 80, "w": 100, "h": 1},
        {"tipo": "texto", "texto": "Assinatura do emitente", "x": 3, "y": 82, "w": 100, "h": 5, "corpo": 8}]},
    "Recibo (modelo)": {"largura_mm": 190, "altura_mm": 90, "tipo": "recibo", "campos": [
        {"tipo": "logo", "x": 3, "y": 3, "w": 25, "h": 14}, _c("empresa", 32, 4, 100, 7, 14, True),
        {"tipo": "texto", "texto": "RECIBO", "x": 3, "y": 20, "w": 60, "h": 7, "corpo": 13, "negrito": True},
        _c("numero", 66, 20, 50, 7, 12, True), _c("valor", 120, 20, 66, 7, 13, True, "dir"),
        _c("texto", 3, 32, 183, 20, 10), _c("situacao", 3, 54, 183, 5, 10), _c("data", 3, 62, 100, 5, 10),
        {"tipo": "linha", "x": 90, "y": 78, "w": 96, "h": 1}, _c("empresa", 90, 80, 96, 5, 9, False, "centro")]},
}

AMOSTRAS = {
    "carne": {"empresa": "Minha Loja", "cliente": "Maria da Silva", "endereco": "Rua das Flores, 120, Centro, Recife/PE",
              "parcela": "Parcela 2/5", "vencimento": "Vencimento: 10/02/2027", "valor": "Valor: R$ 50,00",
              "documento": "Documento 25", "juro": "Após o vencimento: juros de 2% ao mês.", "codigo": "00000042",
              "emissao": "Emissão: 10/12/2026", "vendedor": "Vendedor: João"},
    "promissoria": {"empresa": "Minha Loja", "numero": "Nº 42", "vencimento": "Vencimento: 10/02/2027", "valor": "Valor: R$ 50,00",
                    "extenso": "cinquenta reais", "texto": "No dia 10/02/2027 pagarei por esta única via de NOTA PROMISSÓRIA a "
                    "Minha Loja, ou à sua ordem, a quantia de R$ 50,00 (cinquenta reais), em moeda corrente nacional.",
                    "emitente": "Emitente: Maria da Silva", "documento_cliente": "CPF 123.456.789-00",
                    "endereco": "Rua das Flores, 120, Centro, Recife/PE", "praca": "Praça de pagamento: Recife - PE",
                    "parcela": "Parcela 2", "emissao": "Emissão: 10/12/2026", "documento_credor": "CPF/CNPJ 00.000.000/0001-00",
                    "obs": "Observação"},
    "recibo": {"empresa": "Minha Loja", "numero": "Nº 42", "valor": "Valor: R$ 50,00", "extenso": "cinquenta reais",
               "cliente": "Maria da Silva", "texto": "Recebi de Maria da Silva a quantia de R$ 50,00 (cinquenta reais), "
               "referente à parcela 2 (título 42, vencimento 10/02/2027).", "situacao": "Esta parcela foi quitada.",
               "data": "Recife, 20/12/2026", "vencimento": "10/02/2027"},
}


def validar(layout: dict) -> dict:
    tipo = layout.get("tipo")
    if tipo not in DOCUMENTOS:
        raise ErroEtiqueta("layout: tipo de documento desconhecido")
    try:
        w, h = float(layout["largura_mm"]), float(layout["altura_mm"])
        campos = layout["campos"]
    except (KeyError, TypeError, ValueError):
        raise ErroEtiqueta("layout inválido: faltam largura, altura ou itens") from None
    if not (30 <= w <= 300 and 20 <= h <= 300) or not isinstance(campos, list) or len(campos) > 60:
        raise ErroEtiqueta("documento: largura e altura de 30 a 300 mm e até 60 itens")
    for c in campos:
        if c.get("tipo") not in TIPOS_ITEM:
            raise ErroEtiqueta("documento: tipo de item desconhecido")
        if c["tipo"] == "campo" and c.get("campo") not in DOCUMENTOS[tipo]["campos"]:
            raise ErroEtiqueta(f"documento: campo desconhecido ({c.get('campo')})")
        if c["tipo"] == "barras" and (tipo != "carne" or c.get("campo") != "codigo"):
            raise ErroEtiqueta("documento: código de barras só no carnê (código da parcela)")
        try:
            x, y, cw, ch = (float(c[k]) for k in ("x", "y", "w", "h"))
            corpo = float(c.get("corpo", 9))
        except (KeyError, TypeError, ValueError):
            raise ErroEtiqueta("documento: cada item precisa de x, y, w e h") from None
        if x < 0 or y < 0 or cw <= 0 or ch <= 0 or x + cw > w + 0.01 or y + ch > h + 0.01 or not 4 <= corpo <= 72:
            raise ErroEtiqueta("documento: item fora da ficha ou com tamanho impossível")
        if c.get("alinha", "esq") not in ("esq", "centro", "dir"):
            raise ErroEtiqueta("documento: alinhamento inválido")
    return layout


def documentos_pdf(layout: dict, fichas: list[dict], logo: bytes | None = None,
                   folha: tuple[float, float] = (595.28, 841.89), titulo: str = "Documentos") -> bytes:
    """Uma ficha por item de `fichas` (textos por campo), quantas couberem em cada folha, com linhas de corte."""
    validar(layout)
    w, h = layout["largura_mm"] * MM, layout["altura_mm"] * MM
    margem = 8 * MM
    cols = max(1, int((folha[0] - 2 * margem + 0.01) // w))
    lins = max(1, int((folha[1] - 2 * margem + 0.01) // h))
    d = Documento(titulo, folha[0], folha[1], margem)
    d.rodape = False
    for n, dados in enumerate(fichas):
        k = n % (cols * lins)
        if n and k == 0:
            d.nova_pagina()
        ox = margem + (k % cols) * w
        topo = folha[1] - margem - (k // cols) * h
        if k % cols:
            d.paginas[-1].append(b"[4 3] 0 d 0.4 w %.2f %.2f m %.2f %.2f l S [] 0 d 0.5 w" % (ox, topo, ox, topo - h))
        if k // cols:
            d.paginas[-1].append(b"[4 3] 0 d 0.4 w %.2f %.2f m %.2f %.2f l S [] 0 d 0.5 w" % (ox, topo, ox + w, topo))
        _ficha(d, layout, dados, ox, topo, logo)
    return d.gerar()


def _ficha(d: Documento, layout: dict, dados: dict, ox: float, topo: float, logo: bytes | None) -> None:
    for c in layout["campos"]:
        x, y_topo, cw, ch = ox + c["x"] * MM, topo - c["y"] * MM, c["w"] * MM, c["h"] * MM
        corpo, neg = float(c.get("corpo", 9)), bool(c.get("negrito"))
        if c["tipo"] == "linha":
            if c["w"] >= c["h"]:
                d.paginas[-1].append(b"0.6 w %.2f %.2f m %.2f %.2f l S" % (x, y_topo, x + cw, y_topo))
            else:  # linha em pé (separa o canhoto)
                d.paginas[-1].append(b"0.6 w %.2f %.2f m %.2f %.2f l S" % (x, y_topo, x, y_topo - ch))
        elif c["tipo"] == "logo":
            if logo:
                d.imagem_em(logo, x, y_topo - ch, ch, cw)
        elif c["tipo"] == "barras":
            if dados.get("codigo"):
                d.barras(x, y_topo - ch, cw, ch, dados["codigo"])
        else:
            texto = c.get("texto", "") if c["tipo"] == "texto" else str(dados.get(c["campo"], ""))
            cabe = max(1, int(ch / (corpo * LINHA_X) + 0.3))  # a ficha tem tamanho fixo: o que não cabe é cortado
            _desenhar_texto(d, c, _quebrar(texto, cw, corpo, neg)[:cabe], x, y_topo, cw, corpo, neg)


# ---------- dados de cada documento (os mesmos textos dos modelos padrão) ----------

def _data(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def fichas_carne(con, venda_id: int, empresa: str) -> list[dict]:
    from opensac_core.formularios import _cliente, _endereco, venda_do_titulo
    titulos = con.execute("SELECT * FROM titulos WHERE tipo = 'receber' AND origem_id = ? ORDER BY parcela", (venda_id,)).fetchall()
    if not titulos:
        from opensac_core.servicos import ErroNegocio
        raise ErroNegocio("esta venda não tem parcelas a receber (só o crediário gera carnê)")
    cli = _cliente(con, titulos[0]["parte"])
    total = len(titulos)
    vendedor = venda_do_titulo(con, titulos[0]).get("vendedor")
    return [{"emissao": f"Emissão: {_data(t['emissao'])}" if t["emissao"] else "", "vendedor": f"Vendedor: {vendedor}" if vendedor else "",
             "empresa": empresa, "cliente": cli["nome"], "endereco": _endereco(cli), "parcela": f"Parcela {t['parcela']}/{total}",
             "vencimento": f"Vencimento: {_data(t['vencimento'])}", "valor": f"Valor: {_brl(t['valor'])}",
             "documento": f"Documento {t['documento'] or t['id']}", "codigo": str(t["id"]).zfill(8),
             "juro": f"Após o vencimento: juros de {num_txt(t['juro_mensal'])}% ao mês." if t["juro_mensal"] else ""} for t in titulos]


def fichas_promissoria(con, ids: list[int], empresa: str, praca: str = "credor", numeracao: str = "parcela") -> list[dict]:
    from opensac_core.extenso import moeda_por_extenso
    from opensac_core.formularios import (
        _endereco,
        _localidade_empresa,
        _moeda,
        _referente,
        documento_empresa,
        titulo_e_cliente,
    )
    saida = []
    for item in ids:
        t, cli = titulo_e_cliente(con, item)
        avulsa = isinstance(t, dict)
        credor = (t.get("credor") or empresa) if avulsa else empresa
        extenso = moeda_por_extenso(t["valor"], *_moeda(con))
        local = t.get("praca") if avulsa and t.get("praca") is not None else (
            " - ".join(x for x in (cli.get("localidade"), cli.get("uf")) if x) if praca == "devedor" else _localidade_empresa(con))
        saida.append({
            "empresa": credor, "numero": "Nº " + (str(t["documento"] or t["id"]) if numeracao == "documento" else str(t["id"])),
            "vencimento": f"Vencimento: {_data(t['vencimento'])}", "valor": f"Valor: {_brl(t['valor'])}", "extenso": extenso,
            "texto": (f"No dia {_data(t['vencimento'])} pagarei por esta única via de NOTA PROMISSÓRIA a {credor}, ou à sua ordem, "
                      f"a quantia de {_brl(t['valor'])} ({extenso}), em moeda corrente nacional{_referente(t)}."),
            "emissao": f"Emissão: {_data(t['emissao'])}" if t["emissao"] else "",
            "documento_credor": f"CPF/CNPJ {documento_empresa(con)}" if credor == empresa and documento_empresa(con) else "",
            "obs": (None if avulsa else t["observacao"]) or "",
            "emitente": f"Emitente: {cli['nome']}", "documento_cliente": cli.get("documento") or "",
            "endereco": _endereco(cli), "praca": f"Praça de pagamento: {local}" if local else "", "parcela": f"Parcela {t['parcela']}" if t["parcela"] else ""})
    return saida


def ficha_recibo(con, titulo_id: int, empresa: str) -> dict:
    from opensac_core.extenso import moeda_por_extenso
    from opensac_core.formularios import _cliente, _localidade_empresa, _moeda
    from opensac_core.servicos import ErroNegocio
    t = con.execute("SELECT * FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if t is None or t["tipo"] != "receber":
        raise ErroNegocio("recibo: título a receber não encontrado")
    if t["pago"] <= 0:
        raise ErroNegocio("este título ainda não recebeu nenhum pagamento: não há o que dar recibo")
    nome = _cliente(con, t["parte"])["nome"]
    extenso = moeda_por_extenso(t["pago"], *_moeda(con))
    local = _localidade_empresa(con)
    return {"empresa": empresa, "numero": f"Nº {titulo_id}", "valor": f"Valor: {_brl(t['pago'])}", "extenso": extenso, "cliente": nome,
            "texto": f"Recebi de {nome} a quantia de {_brl(t['pago'])} ({extenso}), referente à parcela {t['parcela']} "
                     f"(título {titulo_id}, vencimento {_data(t['vencimento'])}).",
            "situacao": "Esta parcela foi quitada." if t["quitado"] else f"Saldo restante: {_brl(round(t['valor'] - t['pago'], 2))}",
            "data": ", ".join(x for x in (local, date.today().strftime("%d/%m/%Y")) if x), "vencimento": _data(t["vencimento"])}


def layout_escolhido(con, tipo: str) -> dict | None:
    """Layout escolhido em Configurações gerais para o documento (carne | promissoria | recibo), ou None = modelo padrão."""
    from opensac_core import configuracao, etiquetas
    nome = configuracao.obter(con, f"{tipo}_layout")
    if not nome:
        return None
    try:
        lay = etiquetas.obter_layout(con, nome)
    except ErroEtiqueta:
        return None
    return lay if lay.get("tipo") == tipo else None
