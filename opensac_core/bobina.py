"""Texto do cupom para impressora de bobina (térmica), em colunas fixas.

Gera só as linhas de texto; quem transforma em comandos da impressora (corte, gaveta, acentos) é o terminal,
porque a impressora fica ligada no computador do caixa, não no servidor.
"""
from __future__ import annotations

from opensac_core import cupom

COLUNAS = {58: 32, 80: 48}  # largura do papel (mm) -> caracteres por linha na fonte normal


def _quebrar(texto: str, largura: int) -> list[str]:
    """Quebra por palavras; palavra maior que a linha é cortada em pedaços."""
    linhas: list[str] = []
    for paragrafo in str(texto).split("\n"):
        atual = ""
        for palavra in paragrafo.split():
            while len(palavra) > largura:
                if atual:
                    linhas.append(atual)
                    atual = ""
                linhas.append(palavra[:largura])
                palavra = palavra[largura:]
            if not atual:
                atual = palavra
            elif len(atual) + 1 + len(palavra) <= largura:
                atual += " " + palavra
            else:
                linhas.append(atual)
                atual = palavra
        if atual:
            linhas.append(atual)
    return linhas


def _centro(texto: str, largura: int) -> list[str]:
    return [linha.center(largura).rstrip() for linha in _quebrar(texto, largura)]


def _dois_lados(esquerda: str, direita: str, largura: int) -> str:
    espaco = largura - len(direita)
    esquerda = esquerda[: max(espaco - 1, 0)]
    return esquerda + " " * (espaco - len(esquerda)) + direita


CAMPOS_BOBINA = ("empresa_doc", "empresa_end", "empresa_email", "empresa_fone", "data_hora", "cliente_end", "cliente_fone", "cliente_email", "assinatura")
CAMPOS_PADRAO = CAMPOS_BOBINA[1:]  # o que vem marcado no original (tudo, menos o CPF/CNPJ da empresa)


def cupom_texto(con, venda_id: int, empresa: str, largura: int = 48, campos=CAMPOS_PADRAO) -> list[str]:
    """Linhas do cupom da venda (largura = caracteres por linha: 48 na bobina de 80 mm, 32 na de 58 mm).
    campos (Configurações locais > Relatórios da venda > Pedido em bobina): dados extras de CAMPOS_BOBINA."""
    from datetime import datetime

    from opensac_core import configuracao
    from opensac_core.pdf import _brl
    largura = max(24, min(int(largura), 64))
    campos = set(campos)
    d = cupom.dados_da_venda(con, venda_id, empresa)
    traco = "-" * largura
    linhas = _centro(d["empresa"], largura)
    for campo, chave, rotulo in (("empresa_doc", "empresa_documento", "CPF/CNPJ "), ("empresa_end", "empresa_endereco", ""), ("empresa_fone", "empresa_telefone", "Tel. "),
                                 ("empresa_email", "empresa_email", "")):
        valor = configuracao.obter(con, chave) if campo in campos else ""
        if valor:
            linhas += _centro(rotulo + valor, largura)
    linhas += [traco] + _centro(d["titulo"], largura)
    if "data_hora" in campos:
        d["data"] += f"  (impresso {datetime.now():%d/%m/%Y %H:%M})"
    v = con.execute("SELECT cliente_id, orcamento FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    cli = con.execute("SELECT * FROM clientes WHERE id = ?", (v["cliente_id"],)).fetchone() if v["cliente_id"] else None
    endereco = ""
    email = str(dict(cli).get("email") or "").strip() if cli is not None and "cliente_email" in campos else ""
    if cli is not None and "cliente_end" in campos:
        c = dict(cli)
        endereco = ", ".join(str(c[k]) for k in ("logradouro", "numero", "complemento", "bairro", "localidade", "uf") if c.get(k))
    for chave in ("data", "cliente", "telefone", "vendedor", "tabela"):
        if d.get(chave) and not (chave == "telefone" and "cliente_fone" not in campos):
            linhas += _quebrar(d[chave], largura)
        if chave == "cliente" and endereco:
            linhas += _quebrar(endereco, largura)
        if chave == "telefone" and email:
            linhas += _quebrar(f"E-mail: {email}", largura)
    linhas.append(traco)
    for item in d["itens"]:
        linhas += _quebrar(f"{item['codigo']} {item['descricao']}", largura)
        linhas.append(_dois_lados(f"  {item['qtd']} x {item['preco']}", _brl(item["total"]), largura))
        linhas += [linha[:largura] for linha in item["extras"]]
    linhas.append(traco)
    for chave in ("descontos", "total", "extenso", "pagamento", "parcelas", "observacoes"):
        if d.get(chave):
            linhas += _quebrar(d[chave], largura)
    if "assinatura" in campos and d.get("parcelas") and not v["orcamento"]:  # só no crediário, como no original
        linhas += ["", "", "_" * min(largura, 40), *_quebrar(d["cliente"].removeprefix("Cliente: "), largura)]
    if d.get("rodape"):
        linhas += [""] + [t for parte in d["rodape"].splitlines() for t in _centro(parte, largura)]
    return linhas
