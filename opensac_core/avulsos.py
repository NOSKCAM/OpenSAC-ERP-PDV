"""Documentos avulsos (Ferramentas > Recibos / Promissória / Duplicata): digitados na hora, sem conta a receber.

Reaproveitam os mesmos PDFs dos documentos das contas (e o layout desenhado no editor, se escolhido)."""
from datetime import date

from opensac_core.servicos import ErroNegocio

TIPOS_RECIBO = {"recebimento": "Recebimento", "pagamento": "Pagamento", "outro": "Outro"}


def _valor(dados: dict, chave: str = "valor") -> float:
    try:
        v = round(float(str(dados.get(chave) or 0).replace(",", ".")), 2)
    except ValueError:
        raise ErroNegocio("valor inválido") from None
    if v <= 0:
        raise ErroNegocio("informe um valor maior que zero")
    return v


def _dia(dados: dict, chave: str, padrao: str | None = None) -> str:
    texto = str(dados.get(chave) or padrao or "").strip()
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError:
        raise ErroNegocio(f"data inválida em {chave}") from None


def _texto(dados: dict, chave: str, limite: int = 120) -> str:
    return str(dados.get(chave) or "").strip()[:limite]


def _ficha(dados: dict, numero_chave: str = "numero") -> dict:
    numero = _texto(dados, numero_chave, 20) or "1"
    titulo = {"id": numero, "documento": numero, "parcela": None, "valor": _valor(dados),
              "vencimento": _dia(dados, "vencimento"), "emissao": _dia(dados, "emissao", date.today().isoformat()),
              "juro_mensal": 0, "praca": _texto(dados, "praca", 60)}
    return titulo


def promissoria_pdf(con, dados: dict, empresa: str, papel: str = "a4") -> bytes:
    """Nota promissória avulsa: número, emissão, vencimento, valor, credor (+ CPF/CNPJ), praça, emitente (+ CPF/CNPJ e endereço)."""
    from opensac_core import formularios
    t = _ficha(dados)
    credor = _texto(dados, "credor") or empresa
    if _texto(dados, "credor_documento", 20):
        credor += f" (CPF/CNPJ {_texto(dados, 'credor_documento', 20)})"
    t["credor"] = credor
    emitente = _texto(dados, "emitente")
    if not emitente:
        raise ErroNegocio("informe o emitente (quem vai pagar)")
    cli = {"nome": emitente, "documento": _texto(dados, "emitente_documento", 20), "logradouro": _texto(dados, "emitente_endereco")}
    return formularios.promissoria_pdf(con, {"titulo": t, "cliente": cli}, empresa, papel=papel)


def duplicata_pdf(con, dados: dict, empresa: str) -> bytes:
    """Duplicata avulsa: fatura (valor e nº), duplicata (valor e nº), emissão, vencimento, condições, sacado e praça."""
    from opensac_core import formularios
    from opensac_core.pdf import _brl
    t = _ficha(dados)
    if dados.get("fatura_valor") not in (None, "") or _texto(dados, "fatura_numero", 20):
        fat_valor = _valor(dados, "fatura_valor") if dados.get("fatura_valor") not in (None, "") else t["valor"]
        t["fatura"] = f"Fatura nº {_texto(dados, 'fatura_numero', 20) or t['id']} de {_brl(fat_valor)}"
    sacado = _texto(dados, "sacado")
    if not sacado:
        raise ErroNegocio("informe o sacado (quem vai pagar)")
    if _texto(dados, "sacado_codigo", 12):
        sacado = f"{_texto(dados, 'sacado_codigo', 12)} · {sacado}"
    cli = {"nome": sacado, "documento": _texto(dados, "sacado_documento", 20), "rg_ie": _texto(dados, "sacado_rg_ie", 20),
           "logradouro": _texto(dados, "sacado_endereco"), "bairro": _texto(dados, "sacado_cep", 10),
           "localidade": _texto(dados, "sacado_localidade", 60), "uf": _texto(dados, "sacado_uf", 2)}
    return formularios.duplicata_pdf(con, {"titulo": t, "cliente": cli}, empresa, _texto(dados, "condicoes", 110), "nenhuma")


def recibo_pdf(con, dados: dict, empresa: str, papel: str | None = None) -> bytes:
    """Recibo avulso (Ferramentas > Recibos): Recebimento (a empresa recebeu de alguém), Pagamento (alguém recebeu da
    empresa) ou Outro (texto livre de quem recebe e de quem paga)."""
    from opensac_core import layout_documentos as LD
    from opensac_core import logo
    from opensac_core.extenso import moeda_por_extenso
    from opensac_core.formularios import _localidade_empresa, _moeda, folha
    from opensac_core.pdf import Documento, _brl, _folha, cabecalho
    tipo = dados.get("tipo") or "recebimento"
    if tipo not in TIPOS_RECIBO:
        raise ErroNegocio("tipo de recibo: recebimento, pagamento ou outro")
    valor = _valor(dados)
    pessoa = _texto(dados, "pessoa")
    if not pessoa:
        raise ErroNegocio("informe de quem foi recebido (ou para quem foi pago)")
    pagador, recebedor = {"recebimento": (pessoa, empresa), "pagamento": (empresa, pessoa),
                          "outro": (pessoa, _texto(dados, "recebedor") or empresa)}[tipo]
    extenso = moeda_por_extenso(valor, *_moeda(con))
    referente = _texto(dados, "referente", 200)
    numero = _texto(dados, "numero", 20)
    dia = _dia(dados, "data", date.today().isoformat())
    texto = f"Recebi de {pagador} a quantia de {_brl(valor)} ({extenso})" + (f", referente a {referente}" if referente else "") + "."
    local = _texto(dados, "cidade", 60) or _localidade_empresa(con)
    quando = ", ".join(x for x in (local, f"{dia[8:]}/{dia[5:7]}/{dia[:4]}") if x)
    lay = LD.layout_escolhido(con, "recibo")
    if lay:  # desenhado no editor de layout
        ficha = {"empresa": empresa, "numero": f"Nº {numero}" if numero else "", "valor": f"Valor: {_brl(valor)}", "extenso": extenso,
                 "cliente": pagador, "texto": texto, "situacao": "", "data": quando, "vencimento": ""}
        return LD.documentos_pdf(lay, [ficha], logo.obter(con), folha(papel or "a4"), "Recibo")
    larg, alt, marg = _folha(con, "recibo_papel", papel)
    d = Documento("Recibo", larg, alt, marg)
    cabecalho(d, con, empresa, 14, 30)
    d.texto("RECIBO" + (f" Nº {numero}" if numero else ""), 12, negrito=True, mono=False, espaco=6)
    d.texto(f"Valor: {_brl(valor)}", 12, negrito=True, mono=False, espaco=6)
    d.texto_longo(texto, 10, mono=False)
    d.espaco(10)
    d.texto_longo(quando, 10, mono=False)
    d.espaco(30)
    d.texto("_" * min(44, d.colunas), 9)
    d.texto_longo(recebedor, 9, mono=False)
    return d.gerar()
