"""Impressão do boleto em PDF: recibo do pagador em cima e ficha de compensação (com o código de barras) embaixo,
um boleto por folha A4, no padrão FEBRABAN. O modelo "preimpresso" (Configurações gerais > Boleto bancário) só
escreve os dados, para o papel que o banco fornece já impresso."""
from opensac_core import configuracao
from opensac_core import logo as _logo
from opensac_core.boletos import NOMES as BANCOS
from opensac_core.dinheiro import arredondar, num_txt
from opensac_core.pdf import Documento, _brl

A4 = (595.28, 841.89)
M = 28.0
LARG = A4[0] - 2 * M
DV_BANCO = {"001": "9", "033": "7", "104": "0", "237": "2", "341": "7", "756": "0", "077": "9", "461": "8"}


def _data(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else ""


def _doc_cliente(c: dict) -> str:
    return str(c.get("cpf_cnpj") or c.get("documento") or c.get("cpf") or c.get("cnpj") or "")


def _endereco(c: dict) -> str:
    rua = ", ".join(x for x in (c.get("logradouro"), c.get("numero"), c.get("complemento")) if x)
    cidade = " - ".join(x for x in (c.get("localidade"), c.get("uf")) if x)
    cep = f"CEP {c['cep']}" if c.get("cep") else ""
    return "   ".join(x for x in (rua, c.get("bairro"), cidade, cep) if x)


def _agencia_codigo(b: dict) -> str:
    ag = (b.get("agencia") or "") + (f"-{b['agencia_dv']}" if b.get("agencia_dv") else "")
    if b["banco"] in ("104", "033", "756"):
        return f"{ag} / {b.get('cedente') or ''}"
    return f"{ag} / {b.get('conta') or ''}" + (f"-{b['conta_dv']}" if b.get("conta_dv") else "")


def instrucoes(con, b: dict, obs_venda: bool) -> list[str]:
    cfg = configuracao.todas(con)
    linhas = [cfg[f"boleto_instrucao{n}"] for n in (1, 2, 3) if cfg[f"boleto_instrucao{n}"]]
    juro = b.get("juro_mensal") or 0
    if juro and cfg["boleto_instrucao4"] != "nenhuma":
        if cfg["boleto_instrucao4"] == "mora_diaria":
            linhas.append(f"Após o vencimento cobrar mora diária de {_brl(arredondar(b['valor'] * juro / 100 / 30, 2))}.")
        else:
            linhas.append(f"Após o vencimento cobrar juros de {f'{num_txt(juro)}'.replace('.', ',')}% ao mês.")
    if b.get("multa"):
        multa = f"{num_txt(b['multa'])}".replace(".", ",")
        linhas.append(f"Após o vencimento cobrar multa de {multa}%.")
    if obs_venda and b.get("venda_id"):
        obs = con.execute("SELECT observacoes FROM vendas WHERE id = ?", (b["venda_id"],)).fetchone()
        if obs and obs[0]:
            linhas.append(str(obs[0])[:90])
    return linhas


class _Ficha:
    """Caixas com rótulo pequeno em cima e o dado embaixo, como em todo boleto."""

    def __init__(self, d: Documento, pre: bool):
        self.d, self.pre = d, pre

    def caixa(self, x, y, w, h, rotulo, valor="", corpo=9, negrito=False, direita=False):
        d = self.d
        if not self.pre:
            d.retangulo(x, y, w, h)
            d.texto_em(x + 2, y + h - 7, rotulo, 5.5, cinza=0.35)
        if valor:
            def largura(tam):  # Helvetica: algarismo = 0,556 da letra; negrito um pouco mais largo
                return len(valor) * tam * (0.6 if negrito else 0.556)
            while corpo > 6 and largura(corpo) > w - 6:  # nunca corta: diminui a letra até caber na caixa
                corpo -= 0.5
            vx = x + w - 3 - largura(corpo) if direita else x + 3
            d.texto_em(max(vx, x + 3), y + 3, valor, corpo, negrito)


def boletos_pdf(con, boletos: list[dict], empresa: str = "", obs_venda: bool = False) -> bytes:
    cfg = configuracao.todas(con)
    pre = cfg["boleto_modelo"] == "preimpresso"
    empresa = empresa or cfg["empresa_nome"]
    beneficiario = empresa + (f"  -  CPF/CNPJ {cfg['empresa_documento']}" if cfg["empresa_documento"] else "")
    d = Documento("Boleto bancário", *A4, M)
    d.rodape = False
    f = _Ficha(d, pre)
    logo = None if pre else _logo.obter(con)
    for n, b in enumerate(boletos):
        if n:
            d.nova_pagina()
        cli = b["cliente"]
        banco = b["banco"]
        cab_banco = f"{banco}-{DV_BANCO.get(banco, '')}"
        pagador = cli.get("nome", "") + (f"  -  CPF/CNPJ {_doc_cliente(cli)}" if _doc_cliente(cli) else "")
        doc = str(b.get("documento") or b["titulo_id"])
        valor = _brl(b["valor"])
        # ---------- recibo do pagador ----------
        topo = A4[1] - M
        if not pre:
            if logo:
                d.imagem_em(logo, M, topo - 26, 24, 90)
            d.texto_em(M + (96 if logo else 0), topo - 18, BANCOS.get(banco, banco), 11, True)
            d.texto_em(M + 250, topo - 18, cab_banco, 13, True)
            d.texto_em(M + LARG - 110, topo - 18, "Recibo do Pagador", 10, True)
        y = topo - 30
        f.caixa(M, y - 22, LARG * .62, 22, "Beneficiário", beneficiario[:70])
        f.caixa(M + LARG * .62, y - 22, LARG * .2, 22, "Agência / Código do beneficiário", _agencia_codigo(b))
        f.caixa(M + LARG * .82, y - 22, LARG * .18, 22, "Vencimento", _data(b["vencimento"]), 10, True, True)
        y -= 22
        f.caixa(M, y - 22, LARG * .62, 22, "Pagador", pagador[:70])
        f.caixa(M + LARG * .62, y - 22, LARG * .2, 22, "Nosso número", b["nosso_numero"], direita=True)
        f.caixa(M + LARG * .82, y - 22, LARG * .18, 22, "(=) Valor do documento", valor, 10, True, True)
        y -= 22
        f.caixa(M, y - 22, LARG * .25, 22, "Número do documento", doc)
        f.caixa(M + LARG * .25, y - 22, LARG * .25, 22, "Data do documento", _data(b["emissao"]))
        f.caixa(M + LARG * .5, y - 22, LARG * .5, 22, "Autenticação mecânica")
        y -= 40
        if not pre:  # linha de corte entre o recibo e a ficha
            for x in range(int(M), int(M + LARG), 8):
                d.paginas[-1].append(b"%.2f %.2f m %.2f %.2f l S" % (x, y, x + 4, y))
            d.texto_em(M + LARG - 60, y + 3, "corte aqui", 6, cinza=0.4)
        # ---------- ficha de compensação ----------
        y -= 30
        if not pre:
            d.texto_em(M, y + 4, BANCOS.get(banco, banco), 11, True)
            d.texto_em(M + 150, y + 4, cab_banco, 13, True)
            d.texto_em(M + 205, y + 4, b["linha_digitavel"], 10.5, True)
        h = 22
        col = LARG * .74
        direita = LARG - col
        y -= h
        f.caixa(M, y, col, h, "Local de pagamento", cfg["boleto_local_pagamento"][:80])
        f.caixa(M + col, y, direita, h, "Vencimento", _data(b["vencimento"]), 10, True, True)
        y -= h
        f.caixa(M, y, col, h, "Beneficiário", beneficiario[:80])
        f.caixa(M + col, y, direita, h, "Agência / Código do beneficiário", _agencia_codigo(b), direita=True)
        y -= h
        w = col / 6
        for i, (rot, val) in enumerate((("Data do documento", _data(b["emissao"])), ("Nº do documento", doc),
                                        ("Espécie doc.", b.get("especie") or cfg["boleto_especie"]),
                                        ("Aceite", b.get("aceite") or cfg["boleto_aceite"]),
                                        ("Data do processamento", _data(b["emissao"])), ("", ""))):
            if i < 5:
                f.caixa(M + i * w, y, w if i < 4 else w * 2, h, rot, val)
        f.caixa(M + col, y, direita, h, "Nosso número", b["nosso_numero"], direita=True)
        y -= h
        for i, (rot, val) in enumerate((("Uso do banco", ""), ("Carteira", b.get("carteira") or ""),
                                        ("Espécie", cfg["boleto_moeda"]), ("Quantidade", ""), ("Valor", ""))):
            f.caixa(M + i * w, y, w if i < 4 else w * 2, h, rot, val)
        f.caixa(M + col, y, direita, h, "(=) Valor do documento", valor, 10, True, True)
        # instruções à esquerda, e as caixas de desconto/juros/valor cobrado à direita
        alto = 5 * h
        y -= alto
        f.caixa(M, y, col, alto, "Instruções (texto de responsabilidade do beneficiário)")
        for k, linha in enumerate(instrucoes(con, b, obs_venda)[:6]):
            d.texto_em(M + 4, y + alto - 20 - k * 12, linha[:95], 8.5)
        for k, rot in enumerate(("(-) Desconto / Abatimento", "(-) Outras deduções", "(+) Mora / Multa",
                                 "(+) Outros acréscimos", "(=) Valor cobrado")):
            f.caixa(M + col, y + alto - (k + 1) * h, direita, h, rot)
        alto = 40
        y -= alto
        f.caixa(M, y, LARG, alto, "Pagador")
        d.texto_em(M + 4, y + alto - 18, pagador[:95], 9)
        d.texto_em(M + 4, y + alto - 30, _endereco(cli)[:110], 8)
        y -= 12
        if not pre:
            d.texto_em(M + LARG - 160, y + 2, "Autenticação mecânica - Ficha de Compensação", 6.5)
        d.barras_i25(M, y - 40, 292, 36.8, b["codigo_barras"])  # 103 mm × 13 mm, como pede a FEBRABAN
        if b.get("situacao") == "cancelado":
            d.texto_em(M + 320, y - 30, "BOLETO CANCELADO", 16, True, cinza=0.3)
    return d.gerar()
