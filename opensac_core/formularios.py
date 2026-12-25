"""Formulários impressos de cobrança: carnê, nota promissória e duplicata (A4, Carta ou papel personalizado).

São documentos do próprio comércio, gerados a partir das contas a receber. Não são boleto bancário:
boleto exige convênio e registro no banco.
"""
from opensac_core import logo as _logo
from opensac_core.dinheiro import arredondar, num_txt
from opensac_core.extenso import moeda_por_extenso
from opensac_core.pdf import Documento, _brl
from opensac_core.servicos import ErroNegocio

A4 = (595.28, 841.89)
M = 36.0


def _data(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def _cliente(con, parte) -> dict:
    c = con.execute("SELECT * FROM clientes WHERE id = ?", (parte,)).fetchone()
    return dict(c) if c else {"nome": "cliente não identificado"}


def _endereco(c: dict) -> str:
    rua = " ".join(x for x in (c.get("logradouro"), c.get("numero")) if x)
    cidade = "/".join(x for x in (c.get("localidade"), c.get("uf")) if x)
    return ", ".join(x for x in (rua, c.get("bairro"), cidade) if x)


def _moeda(con):
    from opensac_core import configuracao
    return configuracao.obter(con, "moeda_singular"), configuracao.obter(con, "moeda_plural")


def _quebrar(texto: str, largura_pt: float, corpo: float) -> list[str]:
    cols = max(20, int(largura_pt / (corpo * 0.5)))
    linhas, atual = [], ""
    for palavra in texto.split():
        if len(atual) + len(palavra) + 1 > cols:
            linhas.append(atual)
            atual = palavra
        else:
            atual = f"{atual} {palavra}".strip()
    return linhas + ([atual] if atual else [])


def _titulo_receber(con, titulo_id: int):
    t = con.execute("SELECT * FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if t is None or t["tipo"] != "receber":
        raise ErroNegocio("título a receber não encontrado")
    return t


def titulo_e_cliente(con, item) -> tuple:
    """(título, cliente) de um id de conta a receber, ou de uma ficha avulsa {"titulo": {...}, "cliente": {...}}
    (Ferramentas > promissória / duplicata avulsa)."""
    if isinstance(item, dict):
        return item["titulo"], item["cliente"]
    t = _titulo_receber(con, item)
    return t, _cliente(con, t["parte"])


def venda_do_titulo(con, t) -> dict:
    """{numero, total, vendedor} da venda que gerou a conta; vazio em conta avulsa."""
    origem = t.get("origem_id") if isinstance(t, dict) else t["origem_id"]
    v = con.execute("SELECT v.id, v.total, d.nome AS vendedor FROM vendas v LEFT JOIN vendedores d ON d.id = v.vendedor_id WHERE v.id = ?",
                    (origem,)).fetchone() if origem else None
    return dict(v) if v else {}


def documento_empresa(con) -> str:
    from opensac_core import configuracao
    return (configuracao.obter(con, "empresa_documento") or "").strip()


def _referente(t) -> str:
    return f", referente à parcela {t['parcela']} do documento {t['documento'] or t['id']}" if t["parcela"] else ""


def _corte_h(d, y: float) -> None:
    """Linha de corte tracejada de ponta a ponta da folha: um só risco de estilete passa por todas as folhas empilhadas."""
    d.paginas[-1].append(b"[4 3] 0 d 0.4 w 0 %.2f m %.2f %.2f l S [] 0 d 0.5 w" % (y, d.largura, y))


def _corte_v(d, x: float, y0: float, y1: float) -> None:
    d.paginas[-1].append(b"[4 3] 0 d 0.4 w %.2f %.2f m %.2f %.2f l S [] 0 d 0.5 w" % (x, y0, x, y1))


def _faixas(d, quantos: int, altura_base: float, cortes: bool = True):
    """Percorre as faixas de largura total (quantas couberem na folha, de ~altura_base); devolve (índice, topo, altura).
    Todas as faixas têm o mesmo tamanho e a mesma posição em todas as folhas: os cortes alinham."""
    por_pagina = max(1, round(d.altura / altura_base))
    altura = d.altura / por_pagina
    for n in range(quantos):
        if n and n % por_pagina == 0:
            d.nova_pagina()
        topo = d.altura - (n % por_pagina) * altura
        if n % por_pagina and cortes:
            _corte_h(d, topo)
        yield n, topo, altura


def folha(papel: str | None) -> tuple[float, float]:
    """(largura, altura) em pontos: a4 | carta | personalizado "LxA" em mm (Configurações locais > Carnê / Promissória)."""
    from opensac_core.papeis import pontos, valido
    if not valido(papel) or papel.startswith(("bobina", "et_")) or papel == "meia":
        return A4
    larg, alt, _m = pontos(papel)
    return larg, alt


def _escritor(d, ajuste: tuple[float, float]):
    """texto_em deslocado pelo ajuste (mm, + = para a direita / para baixo), para acertar o formulário pré-impresso."""
    dx, dy = (v * 72 / 25.4 for v in ajuste)
    return lambda x, y, *a, **k: d.texto_em(x + dx, y - dy, *a, **k)


def _ids_da_venda(con, titulo_id: int) -> list[int]:
    """Os títulos (parcelas) da mesma venda; se o título não veio de venda, só ele."""
    t = _titulo_receber(con, titulo_id)
    if not t["origem_id"]:
        return [titulo_id]
    return [r[0] for r in con.execute("SELECT id FROM titulos WHERE tipo = 'receber' AND origem_id = ? ORDER BY parcela",
                                      (t["origem_id"],))]


def carne_pdf(con, venda_id: int, empresa: str = "OpenSAC", modelo: str = "desenhado", papel: str = "a4",
              ajuste: tuple[float, float] = (0, 0)) -> bytes:
    """Carnê: uma ficha por parcela em faixas de largura total (4 por folha A4), com o canhoto à esquerda.
    modelo (Configurações locais > Carnê): desenhado = com código de barras e cortes; simples = só o texto e os cortes;
    preimpresso = só os dados, sem rótulos nem linhas, para papel já impresso (ajuste em mm acerta a posição)."""
    from opensac_core import layout_documentos as LD
    lay = LD.layout_escolhido(con, "carne")
    if lay:  # desenhado no editor de layout: vale mais que o modelo
        return LD.documentos_pdf(lay, LD.fichas_carne(con, venda_id, empresa), _logo.obter(con), folha(papel), f"Carnê venda {venda_id}")
    titulos = con.execute("SELECT * FROM titulos WHERE tipo = 'receber' AND origem_id = ? ORDER BY parcela", (venda_id,)).fetchall()
    if not titulos:
        raise ErroNegocio("esta venda não tem parcelas a receber (só o crediário gera carnê)")
    cli = _cliente(con, titulos[0]["parte"])
    vendedor = venda_do_titulo(con, titulos[0]).get("vendedor") or ""
    total = len(titulos)
    d = Documento(f"Carnê venda {venda_id}", *folha(papel), M)
    pre = modelo == "preimpresso"
    d.rodape = not pre  # no papel já impresso não sai nada além dos dados
    em = _escritor(d, ajuste if pre else (0, 0))
    rot = (lambda _r, v: v) if pre else (lambda r, v: f"{r}{v}")
    corte = 150.0
    for n, topo, altura in _faixas(d, total, A4[1] / 4, cortes=not pre):
        t = titulos[n]
        y0 = topo - altura
        topo_t = topo - 22
        doc = t["documento"] or t["id"]
        if not pre:
            d.texto_em(M + 8, topo_t, "CANHOTO", 8, True)
        em(M + 8, topo_t - 16, rot("Parcela ", f"{t['parcela']}/{total}"), 10, True)
        em(M + 8, topo_t - 32, rot("Vence: ", _data(t["vencimento"])), 9)
        em(M + 8, topo_t - 46, rot("Valor: ", _brl(t["valor"])), 9)
        em(M + 8, topo_t - 62, cli["nome"][:24], 8)
        em(M + 8, topo_t - 76, rot("Doc. ", str(doc)), 8)
        x = M + corte + 12
        if not pre:
            d.texto_em(x, topo_t, empresa, 12, True)
        em(x, topo_t - 16, rot("Cliente: ", cli["nome"]), 9)
        em(x, topo_t - 32, f"Parcela {t['parcela']} de {total}   ·   Documento {doc}" if not pre else f"{t['parcela']}/{total}   {doc}", 9)
        em(x, topo_t - 50, rot("Vencimento: ", _data(t["vencimento"])), 11, True)
        em(x + 190, topo_t - 50, rot("Valor: ", _brl(t["valor"])), 11, True)
        if t["juro_mensal"] and not pre:
            d.texto_em(x, topo_t - 66, f"Após o vencimento: juros de {num_txt(t['juro_mensal'])}% ao mês.", 8)
        emissao = _data(t["emissao"]) if t["emissao"] else ""
        em(x, topo_t - 82, "   ·   ".join(v for v in (rot("Emissão: ", emissao) if emissao else "",
                                                   rot("Vendedor: ", vendedor) if vendedor else "") if v)[:70], 9)
        if not pre:  # para preencher à mão no balcão, como no carnê 2 do original
            d.texto_em(x, topo_t - 106, "Juro __________  Desconto __________  Total __________  Pago __________", 8.5)
        if modelo == "desenhado":
            d.barras(x, y0 + 16, 230, 24, str(t["id"]).zfill(8))
            d.texto_em(x + 250, y0 + 22, "Pague no balcão do comércio.", 8, cinza=0.3)
        if not pre:
            _corte_v(d, M + corte, y0 + 6, topo - 6)
    return d.gerar()


def _cabecalho_faixa(d, con, topo: float, titulo: str, numero: str) -> None:
    d.texto_em(M, topo - 28, titulo, 17, True)
    d.texto_em(d.largura - M - 250, topo - 28, f"Nº {numero}", 11, True)
    png = _logo.obter(con)
    if png:
        d.imagem_em(png, d.largura - M - 90, topo - 44, 30, 90)


def _paragrafo(d, texto: str, x: float, y: float, corpo: float, largura: float, passo: float) -> float:
    for linha in _quebrar(texto, largura, corpo):
        d.texto_em(x, y, linha, corpo)
        y -= passo
    return y


def _localidade_empresa(con) -> str:
    from opensac_core import configuracao
    end = configuracao.obter(con, "empresa_endereco")
    return end.split(",")[-1].strip() if end else ""


def promissoria_pdf(con, titulo_id: int | list[int], empresa: str = "OpenSAC", praca: str = "credor", modelo: str = "comum",
                    numeracao: str = "parcela", papel: str = "a4", ajuste: tuple[float, float] = (0, 0)) -> bytes:
    """Notas promissórias em faixas de largura total (3 por folha A4; um corte reto separa cada uma).
    Configurações locais > Promissória: praca credor = cidade da empresa, devedor = cidade do cliente;
    numeracao parcela = código da parcela (título), documento = nº do documento; modelo comum | preimpresso (só os dados)."""
    ids = [titulo_id] if isinstance(titulo_id, (int, dict)) else list(titulo_id)
    from opensac_core import layout_documentos as LD
    lay = LD.layout_escolhido(con, "promissoria")
    if lay:
        return LD.documentos_pdf(lay, LD.fichas_promissoria(con, ids, empresa, praca, numeracao), _logo.obter(con), folha(papel),
                                 "Notas promissórias")
    d = Documento("Notas promissórias", *folha(papel), M)
    util = d.largura - 2 * M
    direita = d.largura - M - 250
    pre = modelo == "preimpresso"
    d.rodape = not pre
    doc_empresa = documento_empresa(con)
    em = _escritor(d, ajuste if pre else (0, 0))
    for n, topo, _h in _faixas(d, len(ids), A4[1] / 3, cortes=not pre):
        t, cli = titulo_e_cliente(con, ids[n])
        numero = str(t["documento"] or t["id"]) if numeracao == "documento" else str(t["id"])
        local = t.get("praca") if isinstance(t, dict) and t.get("praca") is not None else (
            " - ".join(x for x in (cli.get("localidade"), cli.get("uf")) if x) if praca == "devedor" else _localidade_empresa(con))
        credor = t.get("credor") or empresa if isinstance(t, dict) else empresa
        extenso = moeda_por_extenso(t["valor"], *_moeda(con))
        emitente = " · ".join(x for x in (cli["nome"], cli.get("documento"), _endereco(cli)) if x)[:95]
        if pre:  # papel já impresso: só os dados variáveis, nas mesmas posições do modelo comum
            em(direita, topo - 28, numero, 11, True)
            em(direita, topo - 62, local[:40], 8.5)
            em(M, topo - 50, _data(t["vencimento"]), 11, True)
            em(direita, topo - 50, _brl(t["valor"]), 12, True)
            em(M, topo - 74, credor, 10.5)
            y = topo - 88
            for linha in _quebrar(extenso, util, 10.5):
                em(M, y, linha, 10.5)
                y -= 14
            em(M, y - 6, emitente, 9.5)
            continue
        _cabecalho_faixa(d, con, topo, "NOTA PROMISSÓRIA", numero)
        d.texto_em(M, topo - 50, f"Vencimento: {_data(t['vencimento'])}", 11, True)
        d.texto_em(direita, topo - 50, f"Valor: {_brl(t['valor'])}", 12, True)
        if t["emissao"]:
            d.texto_em(M, topo - 63, f"Emissão: {_data(t['emissao'])}", 8.5)
        if credor == empresa and doc_empresa:
            credor = f"{credor}, CPF/CNPJ {doc_empresa}"
        texto = (f"No dia {_data(t['vencimento'])} pagarei por esta única via de NOTA PROMISSÓRIA a {credor}, ou à sua ordem, "
                 f"a quantia de {_brl(t['valor'])} ({extenso}), em moeda corrente nacional{_referente(t)}.")
        y = _paragrafo(d, texto, M, topo - 82, 10.5, util, 14)
        d.texto_em(M, y - 6, "Emitente: " + emitente, 9.5)
        if local:
            d.texto_em(direita, topo - 62, f"Praça de pagamento: {local}"[:48], 8.5)
        d.texto_em(M, y - 34, "Local e data: ______________________________, ____ / ____ / ________", 10)
        d.paginas[-1].append(b"%.2f %.2f m %.2f %.2f l S" % (M, y - 72, M + 280, y - 72))
        d.texto_em(M, y - 84, "Assinatura do emitente", 8, cinza=0.3)
    return d.gerar()


def _condicao_juro(t, condicao: str, juro_padrao: float) -> str:
    juro = t["juro_mensal"] if "juro_mensal" in t.keys() and t["juro_mensal"] else juro_padrao
    if condicao == "nenhuma" or not juro:
        return ""
    if condicao == "mora":
        return f"Após o vencimento, mora diária de {_brl(arredondar(t['valor'] * juro / 100 / 30, 2))}."
    return f"Após o vencimento, juros de mora de {f'{num_txt(juro)}'.replace('.', ',')}% ao mês."


def duplicata_pdf(con, titulo_id: int | list[int], empresa: str = "OpenSAC", condicao1: str = "",
                  condicao2: str = "juro") -> bytes:
    """Duplicatas de cobrança, 3 por folha em faixas de largura total.
    condicao1/condicao2 (Configurações locais > Duplicata): texto livre e juro de mora | mora diária | nenhuma."""
    from opensac_core import configuracao
    juro_padrao = float(configuracao.obter(con, "juros_padrao") or 0)
    ids = [titulo_id] if isinstance(titulo_id, (int, dict)) else list(titulo_id)
    d = Documento("Duplicatas", *A4, M)
    util = A4[0] - 2 * M
    for n, topo, _h in _faixas(d, len(ids), A4[1] / 3):
        t, cli = titulo_e_cliente(con, ids[n])
        _cabecalho_faixa(d, con, topo, "DUPLICATA", str(t["documento"] or t["id"]))
        d.texto_em(M, topo - 46, empresa, 10, True)
        campos = [("Emissão", _data(t["emissao"] or t["vencimento"])), ("Vencimento", _data(t["vencimento"])), ("Valor", _brl(t["valor"]))]
        for i, (rot, val) in enumerate(campos):
            d.texto_em(M + i * 170, topo - 73, rot, 8, cinza=0.3)
            d.texto_em(M + i * 170, topo - 86, val, 11.5, True)
        if isinstance(t, dict) and t.get("fatura"):  # duplicata avulsa: dados da fatura e praça
            d.texto_em(M + 340, topo - 51, t["fatura"][:40], 9)
        venda = venda_do_titulo(con, t)
        if venda:
            d.texto_em(M + 340, topo - 51, f"Fatura nº {venda['id']} · {_brl(venda['total'])}"[:40], 9)
        codigo = f"{cli['codigo']} - " if cli.get("codigo") else ""
        d.texto_em(M, topo - 101, "Sacado: " + " · ".join(x for x in (codigo + cli["nome"], cli.get("documento"), cli.get("rg_ie")) if x)[:110], 9.5)
        d.texto_em(M, topo - 112, " · ".join(x for x in (_endereco(cli), f"CEP {cli['cep']}" if cli.get("cep") else "") if x)[:120], 8.5)
        praca = t.get("praca") if isinstance(t, dict) else _localidade_empresa(con)
        if praca:
            d.texto_em(M + 340, topo - 61, f"Praça de pagamento: {praca}"[:48], 8.5)
        y = _paragrafo(d, f"Valor por extenso: {moeda_por_extenso(t['valor'], *_moeda(con))}.", M, topo - 126, 9.5, util, 13)
        for linha in filter(None, (condicao1.strip(), _condicao_juro(t, condicao2, juro_padrao))):
            d.texto_em(M, y - 2, linha[:110], 8.5)
            y -= 12
        d.texto_em(M, y - 4, "Reconheço a exatidão desta duplicata, que pagarei na data do vencimento.", 8.5)
        d.paginas[-1].append(b"%.2f %.2f m %.2f %.2f l S" % (M, y - 44, M + 280, y - 44))
        d.texto_em(M, y - 56, "Aceite do sacado (assinatura e data)", 8, cinza=0.3)
    return d.gerar()
