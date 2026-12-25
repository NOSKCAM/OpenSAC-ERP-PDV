"""Gerador de PDF mínimo (sem dependências): páginas A4 com texto em Courier/Helvetica e linhas.

Margens fixas e quebra de página automática: nada é desenhado fora da área útil.
"""
from opensac_core.dinheiro import num_txt

LARGURA, ALTURA = 595.28, 841.89            # A4 em pontos
ALTURA_ROLO = 6000.0                        # folha "infinita" usada só enquanto o rolo é montado; depois é cortada
MARGEM = 42.5                               # ≈ 15 mm em todos os lados
LARGURA_COURIER = 0.6                       # Courier tem largura fixa: 0,6 × corpo


import contextvars
import unicodedata

SEM_ACENTOS = contextvars.ContextVar("sem_acentos", default=False)  # Configurações locais > Relatórios (vale por pedido)


def _esc(texto: str) -> bytes:
    if SEM_ACENTOS.get():
        texto = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    b = texto.encode("cp1252", "replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


class Documento:
    def __init__(self, titulo: str = "", largura: float = LARGURA, altura: float | None = ALTURA, margem: float = MARGEM):
        """altura None = rolo contínuo (bobina): uma página só, do tamanho do conteúdo."""
        self.titulo = titulo
        self.continuo = altura is None
        self.largura, self.altura, self.margem = largura, (ALTURA_ROLO if altura is None else altura), margem
        self.paginas: list[list[bytes]] = [[]]
        self.rodape = True  # "título - página n de m" no pé de cada folha
        self.compacto = False  # reduzir o espaçamento entre linhas (Configurações locais > Vendas)
        self.recuo_dir = 0.0  # espaço reservado à direita (para uma imagem ao lado do texto)
        self.imagens: list[dict] = []  # PNGs de impressão já lidos (ver opensac_core.logo)
        self.y = self.altura - self.margem

    @property
    def colunas(self) -> int:
        """Quantos caracteres cabem numa linha Courier de corpo 9."""
        return int((self.largura - 2 * self.margem) / (9 * LARGURA_COURIER))

    def _nova_pagina(self):
        self.paginas.append([])
        self.y = self.altura - self.margem

    def _garantir(self, altura: float):
        if self.y - altura < self.margem:
            self._nova_pagina()

    def texto(self, linha: str, corpo: float = 9, negrito: bool = False, mono: bool = True, espaco: float = 3):
        if self.compacto:
            espaco, corpo_linha = espaco * 0.3, corpo * 0.85
        else:
            corpo_linha = corpo
        self._garantir(corpo_linha + espaco)
        fonte = ("F2" if negrito else "F1") if mono else ("F3" if negrito else "F4")
        linha = linha[: int((self.largura - 2 * self.margem - self.recuo_dir) / (corpo * LARGURA_COURIER))] if mono else linha
        self.y -= corpo_linha
        self.paginas[-1].append(b"BT /%s %.1f Tf %.2f %.2f Td (%s) Tj ET" % (
            fonte.encode(), corpo, self.margem, self.y, _esc(linha)))
        self.y -= espaco

    def texto_longo(self, linha: str, corpo: float = 9, negrito: bool = False, mono: bool = True, espaco: float = 3) -> None:
        """Como texto(), mas quebra em várias linhas em vez de cortar o que não cabe na largura."""
        import textwrap
        util = self.largura - 2 * self.margem - self.recuo_dir
        cols = int(util / (corpo * (LARGURA_COURIER if mono else (0.58 if negrito else 0.52)))) or 1
        for parte in textwrap.wrap(linha, cols, break_long_words=True) or [""]:
            self.texto(parte, corpo, negrito, mono, espaco)

    def linha(self):
        self._garantir(8)
        self.y -= 4
        self.paginas[-1].append(b"%.2f %.2f m %.2f %.2f l S" % (self.margem, self.y, self.largura - self.margem, self.y))
        self.y -= 4

    # ---- posicionamento livre (etiquetas): coordenadas em pontos, origem no canto inferior esquerdo ----
    def texto_em(self, x: float, y: float, linha: str, corpo: float = 9, negrito: bool = False,
                 cinza: float | None = None) -> None:
        """cinza: 0 (preto) a 1 (branco); None = preto."""
        cor = b"%.2f g " % cinza if cinza is not None else b""
        volta = b" 0 g" if cinza is not None else b""
        self.paginas[-1].append(cor + b"BT /%s %.1f Tf %.2f %.2f Td (%s) Tj ET" % (
            b"F3" if negrito else b"F4", corpo, x, y, _esc(linha)) + volta)

    def _imagem(self, png: bytes) -> int:
        from opensac_core.logo import validar_impressao
        info = validar_impressao(png)
        self.imagens.append(info)
        return len(self.imagens)

    def imagem_em(self, png: bytes, x: float, y: float, altura: float, largura_max: float | None = None) -> float:
        """Desenha o PNG (versão de impressão) com `altura` pontos, no canto inferior esquerdo (x, y). Devolve a largura usada."""
        n = self._imagem(png)
        info = self.imagens[-1]
        larg = altura * info["largura"] / info["altura"]
        if largura_max and larg > largura_max:
            larg, altura = largura_max, largura_max * info["altura"] / info["largura"]
        self.paginas[-1].append(b"q %.2f 0 0 %.2f %.2f %.2f cm /Im%d Do Q" % (larg, altura, x, y, n))
        return larg

    def logo(self, png: bytes | None, altura: float = 36) -> None:
        """Logo no fluxo do documento. Sem logo não faz nada.
        Em papel estreito (bobina) fica centralizada e, se for quadrada ou redonda, maior (até 56 pt) para não ficar minúscula;
        a proporção da imagem nunca é alterada."""
        if not png:
            return
        from opensac_core.logo import validar_impressao
        info = validar_impressao(png)
        util = self.largura - 2 * self.margem
        estreito = util < 250
        if estreito and info["largura"] / info["altura"] <= 1.3:
            altura = max(altura, 56)
        larg = min(util, altura * info["largura"] / info["altura"])
        altura = larg * info["altura"] / info["largura"]
        self._garantir(altura + 6)
        self.y -= altura
        self.imagem_em(png, self.margem + ((util - larg) / 2 if estreito else 0), self.y, altura, util)
        self.y -= 6

    def logo_ao_lado(self, png: bytes, y_topo: float, lado: float = 58) -> None:
        """Logo no canto direito, alinhada ao topo do bloco de texto que começa em y_topo (cabe num quadrado de `lado` pt)."""
        from opensac_core.logo import validar_impressao
        info = validar_impressao(png)
        larg = min(lado, lado * info["largura"] / info["altura"])
        alt = larg * info["altura"] / info["largura"]
        self.imagem_em(png, self.largura - self.margem - larg, y_topo - alt, alt, larg)

    def retangulo(self, x: float, y: float, largura: float, altura: float) -> None:
        self.paginas[-1].append(b"%.2f %.2f %.2f %.2f re S" % (x, y, largura, altura))

    def nova_pagina(self) -> None:
        self._nova_pagina()

    def barras(self, x: float, y: float, largura: float, altura: float, texto: str) -> None:
        """Desenha o código de barras (EAN-13 se for válido, senão Code 128) dentro da caixa dada."""
        from opensac_core.codigo_barras import barras, modulos_para
        mod = modulos_para(texto)
        largura_modulo = largura / (len(mod) + 20)  # 10 módulos de silêncio de cada lado
        for ini, larg in barras(mod):
            self.paginas[-1].append(b"%.3f %.2f %.3f %.2f re f" % (x + (ini + 10) * largura_modulo, y, larg * largura_modulo, altura))

    def barras_i25(self, x: float, y: float, largura: float, altura: float, digitos: str) -> None:
        """Código de barras do boleto (2 de 5 intercalado), sem margem: a ficha já deixa o espaço em branco."""
        from opensac_core.codigo_barras import barras, i25
        mod = i25(digitos)
        m = largura / len(mod)
        for ini, larg in barras(mod):
            self.paginas[-1].append(b"%.3f %.2f %.3f %.2f re f" % (x + ini * m, y, larg * m, altura))

    def espaco(self, pontos: float = 8):
        self.y -= pontos

    def gerar(self) -> bytes:
        objs: list[bytes] = []

        def add(b: bytes) -> int:
            objs.append(b)
            return len(objs)

        add(b"<< /Type /Catalog /Pages 2 0 R >>")
        add(b"")  # preenchido depois (Pages)
        fontes = [add(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % n)
                  for n in (b"Courier", b"Courier-Bold", b"Helvetica-Bold", b"Helvetica")]
        ids = []
        for n, pag in enumerate(self.paginas, 1):
            rodape = b"" if self.continuo or not self.rodape else b"BT /F4 8 Tf %.2f %.2f Td (%s) Tj ET" % (
                self.margem, self.margem - 12, _esc(f"{self.titulo}  -  página {n} de {len(self.paginas)}"))
            deslocamento = b"1 0 0 1 0 %.2f cm\n" % (self.margem - self.y) if self.continuo else b""
            fluxo = deslocamento + b"0.5 w\n" + b"\n".join(pag) + b"\n" + rodape
            c = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(fluxo), fluxo))
            ids.append(add(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                           b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R /F3 %d 0 R /F4 %d 0 R >> >> >>"
                           % (self.largura, (self.altura - self.y + self.margem) if self.continuo else self.altura, c, *fontes)))
        objs[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % i for i in ids), len(ids))
        xobjs = []
        for n, im in enumerate(self.imagens, 1):
            esp, cols = (b"/DeviceRGB", 3) if im["cor"] == 2 else (b"/DeviceGray", 1)
            xobjs.append(b"/Im%d %d 0 R" % (n, add(
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s /BitsPerComponent 8 "
                b"/Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors %d /Columns %d >> /Length %d >>\nstream\n%s\nendstream"
                % (im["largura"], im["altura"], esp, cols, im["largura"], len(im["idat"]), im["idat"]))))
        recursos_img = b" /XObject << " + b" ".join(xobjs) + b" >>" if xobjs else b""
        for i in ids:
            objs[i - 1] = objs[i - 1].replace(b" >> >> >>", b" >>" + recursos_img + b" >> >>", 1)
        info = add(b"<< /Title (%s) /Producer (OpenSAC) >>" % _esc(self.titulo))
        saida = bytearray(b"%PDF-1.4\n")
        pos = []
        for i, o in enumerate(objs, 1):
            pos.append(len(saida))
            saida += b"%d 0 obj\n%s\nendobj\n" % (i, o)
        xref = len(saida)
        saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        for p in pos:
            saida += b"%010d 00000 n \n" % p
        saida += b"trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, info, xref)
        return bytes(saida)


def cabecalho(d, con, empresa: str, corpo: float = 16, altura_logo: float = 36) -> None:
    """Logo (se houver) e nome da empresa no topo do documento."""
    from opensac_core import logo
    d.logo(logo.obter(con, "impressao"), altura_logo)
    d.texto_longo(empresa, corpo, negrito=True, mono=False, espaco=4)


def _dados_empresa(d, con, cab: set) -> None:
    """CPF/CNPJ, IE, endereço e telefone da empresa (Configurações gerais), só os preenchidos e pedidos."""
    from opensac_core import configuracao
    partes = []
    if "empresa_doc" in cab:
        doc, ie = configuracao.obter(con, "empresa_documento"), configuracao.obter(con, "empresa_ie")
        partes.append("  ".join(x for x in (f"CPF/CNPJ {doc}" if doc else "", f"IE {ie}" if ie else "") if x))
    if "empresa_end" in cab:
        end, fone = configuracao.obter(con, "empresa_endereco"), configuracao.obter(con, "empresa_telefone")
        partes.append("  ".join(x for x in (end, f"Tel. {fone}" if fone else "") if x))
    for linha in filter(None, partes):
        d.texto_longo(linha, 8)


def _dados_cliente(d, con, cliente_id: int, cab: set) -> None:
    c = con.execute("SELECT * FROM clientes WHERE id = ?", (cliente_id,)).fetchone()
    if c is None:
        return
    c = dict(c)
    if "cliente_doc" in cab:
        doc = c.get("cpf_cnpj") or c.get("documento") or ""
        ie = c.get("rg_ie") or c.get("ie") or ""
        linha = "  ".join(x for x in (f"CPF/CNPJ {doc}" if doc else "", f"IE/RG {ie}" if ie else "") if x)
        if linha:
            d.texto_longo(linha, 9)
    if "cliente_email" in cab and (c.get("email") or "").strip():
        d.texto_longo(f"E-mail {c['email'].strip()}", 9)
    if "cliente_end" in cab:
        end = ", ".join(str(c[k]) for k in ("logradouro", "numero", "complemento", "bairro") if c.get(k))
        cidade = " - ".join(str(c[k]) for k in ("localidade", "uf") if c.get(k))
        linha = " · ".join(x for x in (end, cidade) if x)
        if linha:
            d.texto_longo(linha, 9)


def _brl(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _preco(valor: float, casas: int) -> str:
    """Preço unitário com 2 a 4 casas, sem zeros à toa (2,50; 0,125)."""
    texto = f"{valor:.{casas}f}"
    while casas > 2 and texto.endswith("0"):
        texto, casas = texto[:-1], casas - 1
    return texto


def configuracao_obter(con, chave: str) -> str:
    from opensac_core import configuracao
    return configuracao.obter(con, chave)


def _margem(con) -> float:
    """Margem das folhas (Configurações > Impressão), em pontos. Padrão 15 mm."""
    from opensac_core import configuracao
    return float(configuracao.obter(con, "impressao_margem_mm")) / 25.4 * 72


def _folha(con, chave: str, forcar: str | None = None) -> tuple[float, float | None, float]:
    """(largura, altura ou None, margem) em pontos do papel escolhido nas Configurações > Impressão (ou `forcar`)."""
    from opensac_core import configuracao
    from opensac_core.papeis import PAPEIS, pontos, valido
    papel = forcar if valido(forcar) else {"bobina": "bobina80"}.get(configuracao.obter(con, chave), configuracao.obter(con, chave))
    larg, alt, marg = pontos(papel if valido(papel) else "a4")
    if PAPEIS.get(papel, {}).get("margem") == 15:  # folhas A4 e meia folha usam a margem das configurações
        marg = _margem(con)
    return larg, alt, marg


ORDEM_ITENS = {"inclusao": "i.id", "codigo": "p.codigo COLLATE NOCASE, i.id", "descricao": "p.descricao COLLATE NOCASE, i.id"}
CODIGO_IMPRESSO = {"codigo": "p.codigo", "codigo_barras": "COALESCE(NULLIF(p.codigo_barras, ''), p.codigo)",
                   "referencia": "COALESCE(NULLIF(p.referencia, ''), p.codigo)"}
def data_br(iso) -> str:
    """2026-12-23 -> 23/12/2026 (outro texto sai como veio)."""
    return "/".join(reversed(str(iso)[:10].split("-"))) if iso else "—"


CABECALHO_PADRAO = ("empresa_end", "data_hora", "cliente_doc", "cliente_end", "cliente_email", "assinatura")  # o que vem marcado no original
CABECALHO_OPCOES = CABECALHO_PADRAO + ("empresa_doc",)


def pedido_pdf(con, venda_id: int, empresa: str = "OpenSAC", papel: str | None = None, opcoes: dict | None = None,
               _doc: "Documento | None" = None) -> bytes:
    """opcoes (Configurações locais > Relatórios da venda/orçamento): imprimir = codigo|codigo_barras|referencia,
    ordem = inclusao|codigo|descricao, cabecalho = itens de CABECALHO_PADRAO a mostrar; sem_valores = pedido não financeiro
    (só o que foi levado: sem preço, total, pagamento nem parcelas)."""
    from opensac_core.servicos import FORMAS_PAGAMENTO, ErroNegocio, numero_visivel
    opcoes = opcoes or {}
    sem_valores = bool(opcoes.get("sem_valores"))
    parcelas = []
    cab = set(opcoes.get("cabecalho", CABECALHO_PADRAO))
    v = con.execute("SELECT v.*, COALESCE(c.nome,'') cliente, COALESCE(c.telefone,'') fone, COALESCE(vd.nome,'') vendedor "
                    "FROM vendas v LEFT JOIN clientes c ON c.id = v.cliente_id "
                    "LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE v.id = ?", (venda_id,)).fetchone()
    if v is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    from opensac_core import configuracao, cupom, ramos
    tipo = cupom.titulo_documento(con, v)
    simples = sem_valores or opcoes.get("sem_descricao")
    layout = cupom.obter_layout_pedido(con) if not papel and _doc is None and not simples else None  # papel escolhido na hora vale mais
    if layout:  # o usuário desenhou o cupom no editor
        from opensac_core import logo as _lg
        return cupom.cupom_pdf(layout, cupom.dados_da_venda(con, venda_id, empresa), _lg.obter(con, "impressao"))
    larg, alt, marg = _folha(con, "pedido_papel", papel)
    if _doc is not None:  # Pedidos diversos: cada pedido começa numa folha nova do mesmo PDF
        d = _doc
        if d.paginas[-1]:
            d.nova_pagina()
    else:
        d = Documento(f"{tipo.title()} {numero_visivel(venda_id)}", larg, alt, marg)
    d.compacto = bool(opcoes.get("compacto"))
    cols = d.colunas
    from opensac_core import logo as _logo
    png = _logo.obter(con, "impressao")
    ao_lado = bool(png) and 190 <= d.largura - 2 * d.margem < 250  # bobina 80: logo à direita de venda/data/cliente/vendedor (na 58 não cabe: fica no topo)
    if ao_lado:
        d.texto_longo(empresa, 16, negrito=True, mono=False, espaco=4)
        y_bloco, d.recuo_dir = d.y, 64.0
    else:
        cabecalho(d, con, empresa, 16, 30)
    _dados_empresa(d, con, cab)
    d.texto_longo(f"{tipo} Nº {numero_visivel(venda_id)}" + ("  (ESTORNADO)" if v["estornada"] else ""), 15, negrito=True, mono=False, espaco=6)
    d.texto(f"Data: {data_br(v['data'])}" + (f"  {v['hora']}" if "hora" in v.keys() and v["hora"] else ""), 10)
    if "data_hora" in cab:
        from datetime import datetime
        d.texto(f"Impresso em {datetime.now():%d/%m/%Y %H:%M}", 8)
    d.texto_longo(f"Cliente: {v['cliente'] or 'consumidor'}  {v['fone']}".rstrip(), 10)
    if v["cliente_id"]:
        _dados_cliente(d, con, v["cliente_id"], cab)
    if v["vendedor"]:
        d.texto_longo(f"Vendedor: {v['vendedor']}", 10)
    if v["tabela_preco_id"] and not sem_valores:
        t = con.execute("SELECT nome FROM tabelas_preco WHERE id = ?", (v["tabela_preco_id"],)).fetchone()
        d.texto_longo(f"Tabela de preço: {t['nome'] if t else v['tabela_preco_id']}", 10)
    if ao_lado:
        d.y = min(d.y, y_bloco - 58)  # o bloco de texto nunca fica mais baixo que a logo
        d.logo_ao_lado(png, y_bloco)
        d.recuo_dir = 0.0
    d.linha()
    estreito = cols < 60  # bobina: descrição numa linha e "qtd × preço = total" na de baixo
    lc = 15 if opcoes.get("imprimir") == "codigo_barras" else 8  # código de barras inteiro (13 dígitos) não é cortado
    larg_desc = cols - 23 - lc
    if not estreito:
        valores = "" if sem_valores else f"{'Unit.':>8}{'Total':>9}"
        d.texto(f"{'Cód.':<{lc}}{'Descrição':<{larg_desc}}{'Qtd':>6}{valores}"[:cols], 9, negrito=True)
        d.linha()
    casas = int(configuracao_obter(con, "casas_preco"))
    cod = CODIGO_IMPRESSO.get(opcoes.get("imprimir"), "p.codigo")
    ordem = ORDEM_ITENS.get(opcoes.get("ordem"), "i.id")
    itens = cupom.itens_impressos(con, v, cod, ordem)
    if opcoes.get("sem_descricao"):  # orçamento sem a descrição dos itens, só o total (opção do original)
        d.texto(f"{len(itens)} item(ns), sem descrição")
        itens = []
    dos_produtos = ramos.impressos_dos_produtos(con, venda_id)
    for i in itens:
        q, pu = f"{num_txt(i['q'] / i['fator'])}", i["pu"] * i["fator"]
        total_item = i["q"] * i["pu"] - i["desconto"]
        if estreito:
            d.texto_longo(f"{i['codigo'][:lc - 2 if lc > 8 else 6]} {i['descricao']}")
            if i["produto_id"] in dos_produtos:
                d.texto_longo("  " + dos_produtos[i["produto_id"]])
            if sem_valores:
                d.texto(f"  {q} {i['embalagem'] or i['unidade'] or 'UN'}")
                continue
            conta = f"{q} x {_preco(pu, casas)}"
            d.texto(f"{conta}{total_item:>{max(1, cols - len(conta))}.2f}")
        else:
            d.texto(f"{i['codigo'][:lc - 1]:<{lc}}{i['descricao'][:larg_desc - 1]:<{larg_desc}}{q:>6}"
                    + ("" if sem_valores else f"{_preco(pu, casas):>8}{total_item:>9.2f}"))
            if i["produto_id"] in dos_produtos:
                d.texto((" " * lc + "  " + dos_produtos[i["produto_id"]])[:cols])
        if i["embalagem"]:
            d.texto(f"{'' if estreito else ' ' * lc}  {q} {i['embalagem']} = {num_txt(i['q'])} {i['unidade'] or 'UN'}")
        if i["desconto"] and not sem_valores:
            d.texto(f"{'' if estreito else ' ' * lc}  desconto de {_brl(i['desconto'])}")
    d.linha()
    if not sem_valores:
        if v["desconto"]:
            d.texto(f"Descontos: {_brl(v['desconto'])}", 10)
        if v["taxa"]:
            d.texto(f"Taxa do pagamento: {_brl(v['taxa'])}", 10)
        d.texto(f"TOTAL: {_brl(v['total'])}", 13, negrito=True, mono=False, espaco=6)
        from opensac_core.extenso import moeda_por_extenso
        d.texto_longo("(" + moeda_por_extenso(v["total"], configuracao.obter(con, "moeda_singular"),
                                              configuracao.obter(con, "moeda_plural")) + ")", 9, mono=False)
        forma = FORMAS_PAGAMENTO.get(v["forma_pagamento"] or "")
        if v["forma_pagamento"] == "varias":
            from opensac_core.servicos import texto_pagamento
            forma = texto_pagamento(con, venda_id)
        if forma and not v["orcamento"]:
            extra = f"   recebido {_brl(v['recebido'])}   troco {_brl(v['troco'])}" if v["troco"] else ""
            d.texto_longo(f"Pagamento: {forma}{extra}", 10)
        parcelas = con.execute("SELECT parcela, valor, vencimento FROM titulos WHERE tipo='receber' AND origem_id=? "
                               "ORDER BY parcela", (venda_id,)).fetchall()
        if parcelas and not v["orcamento"]:
            d.espaco(4)
            d.texto("Parcelas", 10, negrito=True, mono=False)
            for p in parcelas:
                d.texto(f"{venda_id}-{p['parcela']:<3} vence {data_br(p['vencimento'])}   {_brl(p['valor'])}")
    if do_ramo := ramos.linhas(con, "venda", venda_id, so_impresso=True):
        d.espaco(4)
        for linha in do_ramo:
            d.texto_longo(linha, 10)
    if v["observacoes"]:
        d.espaco(4)
        d.texto("Observações:", 10, negrito=True, mono=False)
        txt = v["observacoes"]
        while txt:
            d.texto(txt[:cols]); txt = txt[cols:]
    if "assinatura" in cab and not v["orcamento"] and (parcelas or not estreito):  # na bobina só no crediário, como no original
        d.espaco(28)
        d.texto("_" * min(cols, 44), 9)
        d.texto(f"{v['cliente'] or 'Assinatura do cliente'}"[:cols], 8)
    rodape = cupom.rodape_documento(con, v, bobina=estreito)
    if rodape:
        d.espaco(6)
        d.texto_longo(rodape, 9, mono=False)
    return d.gerar() if _doc is None else b""


def pedidos_pdf(con, venda_ids: list[int], empresa: str = "OpenSAC", papel: str | None = None,
                opcoes: dict | None = None) -> bytes:
    """Relatórios > Pedidos diversos: vários pedidos num PDF só, cada um começando numa folha."""
    from opensac_core.servicos import ErroNegocio
    if not venda_ids:
        raise ErroNegocio("nenhuma venda no filtro escolhido")
    larg, alt, marg = _folha(con, "pedido_papel", papel)
    d = Documento("Pedidos", larg, alt, marg)
    for vid in venda_ids:
        pedido_pdf(con, vid, empresa, papel, opcoes, _doc=d)
    return d.gerar()


def compra_pdf(con, compra_id: int, empresa: str = "OpenSAC") -> bytes:
    from opensac_core.servicos import obter_compra
    c = obter_compra(con, compra_id)
    d = Documento(f"Compra {compra_id}")
    cols = d.colunas
    cabecalho(d, con, empresa, 16, 36)
    d.texto(f"COMPRA Nº {compra_id}" + ("  (ESTORNADA)" if c["situacao"] == "estornada" else ""), 12, negrito=True,
            mono=False, espaco=6)
    d.texto(f"Entrada: {data_br(c['data'])}" + (f"   Emissão: {data_br(c['data_emissao'])}" if c.get("data_emissao") else ""), 10)
    d.texto(f"Fornecedor: {c['fornecedor'] or '—'}", 10)
    if c["documento"]:
        d.texto(f"Número nota: {c['documento']}", 10)
    d.linha()
    larg = cols - 31
    d.texto(f"{'Cód.':<8}{'Descrição':<{larg}}{'Qtd':>6}{'Custo':>8}{'Total':>9}"[:cols], 9, negrito=True)
    d.linha()
    for i in c["itens"]:
        d.texto(f"{i['codigo'][:7]:<8}{i['descricao'][:larg - 1]:<{larg}}{i['quantidade']:>6g}{i['custo']:>8.2f}{i['total']:>9.2f}")
        if i["embalagem"]:
            d.texto(f"{'':<8}  {num_txt(i['quantidade'])} {i['embalagem']} = {num_txt(i['unidades'])} (unidade do produto)")
    d.linha()
    for rotulo, chave in (("Total produtos", "total_produtos"), ("Desconto", "desconto"), ("Frete", "frete"),
                          ("Outros valores", "outros"), ("Total IPI", "ipi")):
        if c.get(chave) and (chave != "total_produtos" or c["total_produtos"] != c["total"]):
            d.texto(f"{rotulo}: {_brl(c[chave])}", 10)
    d.texto(f"TOTAL DA COMPRA: {_brl(c['total'])}", 13, negrito=True, mono=False, espaco=6)
    if t := c["transporte"]:
        d.texto(f"Transporte: {t['modalidade_nome']}" + (" (pago à parte, fora do total)" if t["a_parte"] else ""), 10)
        if t["transportador"]:
            d.texto(f"Transportadora: {t['transportador']}", 10)
    if c["parcelas"]:
        d.espaco(4)
        d.texto("Contas a pagar", 10, negrito=True, mono=False)
        for p in c["parcelas"]:
            d.texto(f"{compra_id}-{p['parcela']:<3} vence {data_br(p['vencimento'])}   {_brl(p['valor'])}")
    if c["observacoes"]:
        d.espaco(4)
        d.texto("Observações:", 10, negrito=True, mono=False)
        txt = c["observacoes"]
        while txt:
            d.texto(txt[:cols]); txt = txt[cols:]
    return d.gerar()




def recibo_pdf(con, titulo_id: int, empresa: str = "OpenSAC", papel: str | None = None) -> bytes:
    """Recibo de um título a receber já pago (total ou parcialmente), no papel escolhido nas configurações."""
    from opensac_core import configuracao
    from opensac_core import layout_documentos as LD
    from opensac_core.extenso import moeda_por_extenso
    from opensac_core.servicos import ErroNegocio
    lay = LD.layout_escolhido(con, "recibo")
    if lay:  # desenhado no editor de layout
        from opensac_core import logo
        from opensac_core.formularios import folha
        return LD.documentos_pdf(lay, [LD.ficha_recibo(con, titulo_id, empresa)], logo.obter(con), folha(papel or "a4"),
                                 f"Recibo {titulo_id}")
    t = con.execute("SELECT * FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if t is None or t["tipo"] != "receber":
        raise ErroNegocio("recibo: título a receber não encontrado")
    if t["pago"] <= 0:
        raise ErroNegocio("este título ainda não recebeu nenhum pagamento: não há o que dar recibo")
    cliente = con.execute("SELECT nome FROM clientes WHERE id = ?", (t["parte"],)).fetchone()
    nome = cliente["nome"] if cliente else "cliente não identificado"
    larg, alt, marg = _folha(con, "recibo_papel", papel)  # papel: Configurações locais > Recibo (vazio = o das gerais)
    d = Documento(f"Recibo {titulo_id}", larg, alt, marg)
    cabecalho(d, con, empresa, 14, 30)
    d.texto(f"RECIBO Nº {titulo_id}", 12, negrito=True, mono=False, espaco=6)
    d.texto(f"Valor: {_brl(t['pago'])}", 12, negrito=True, mono=False, espaco=6)
    moeda = (configuracao.obter(con, "moeda_singular"), configuracao.obter(con, "moeda_plural"))
    texto = (f"Recebi de {nome} a quantia de {_brl(t['pago'])} ({moeda_por_extenso(t['pago'], *moeda)}), "
             f"referente à parcela {t['parcela']} (título {titulo_id}, vencimento {t['vencimento'][8:]}/{t['vencimento'][5:7]}/{t['vencimento'][:4]}).")
    cols = max(20, int((larg - 2 * d.margem) / (10 * 0.5)))
    linha = ""
    for palavra in texto.split():
        if len(linha) + len(palavra) + 1 > cols:
            d.texto(linha, 10, mono=False)
            linha = palavra
        else:
            linha = f"{linha} {palavra}".strip()
    d.texto(linha, 10, mono=False, espaco=6)
    if t["quitado"]:
        d.texto("Esta parcela foi quitada.", 10, mono=False)
    else:
        d.texto(f"Saldo restante: {_brl(round(t['valor'] - t['pago'], 2))}", 10, mono=False)
    d.espaco(24)
    d.linha()
    d.texto(f"{empresa}", 9, mono=False)
    return d.gerar()


def caixa_pdf(con, caixa_id: int, empresa: str = "OpenSAC") -> bytes:
    """Resumo do caixa (abertura, vendas por forma, sangrias/suprimentos, esperado × contado), no papel do recibo."""
    import json

    from opensac_core import caixa
    r = caixa.resumo(con, caixa_id)
    c = r["caixa"]
    larg, alt, marg = _folha(con, "recibo_papel")
    d = Documento(f"Caixa {caixa_id}", larg, alt, marg)
    cabecalho(d, con, empresa, 12, 24)
    d.texto(f"CAIXA {c['numero']} — movimento nº {caixa_id}", 11, negrito=True, mono=False, espaco=4)
    d.texto(f"Aberto: {c['aberto_em'].replace('T', ' ')} {c['aberto_por'] or ''}", 9)
    if c["fechado_em"]:
        d.texto(f"Fechado: {c['fechado_em'].replace('T', ' ')} {c['fechado_por'] or ''}", 9)
    d.texto(f"Troco inicial: {_brl(c['troco_inicial'])}", 9, espaco=4)
    d.texto(f"Vendas: {r['vendas']}  (estornadas: {r['estornadas']})  Total vendido: {_brl(r['total_vendido'])}", 9, espaco=4)
    if r["tecnobyte"]:
        d.texto(f"Do Tecnobyte: {r['tecnobyte']['vendas']} venda(s), {_brl(r['tecnobyte']['total'])}", 9, espaco=4)
        if r["tecnobyte"]["aviso"]:
            d.texto(r["tecnobyte"]["aviso"], 8, mono=False, espaco=4)
    contado = json.loads(c["contado"]) if c["contado"] else {}
    d.texto("Forma          Esperado     Contado", 9, negrito=True)
    for l in r["linhas"]:
        if l["conferir"]:
            cont = _brl(contado[l["forma"]]) if l["forma"] in contado else ""
            d.texto(f"{l['nome'][:13]:<13} {_brl(l['esperado']):>11} {cont:>11}", 9)
        else:
            d.texto(f"{l['nome'][:13]:<13} {_brl(l['vendas']):>11}  (a prazo)", 9)
    if r["movimentos"]:
        d.espaco(4)
        d.texto("Sangrias e suprimentos", 9, negrito=True)
        for m in r["movimentos"]:
            d.texto(f"{m['quando'][11:16]} {m['tipo']:<10} {_brl(m['valor']):>11} {m['motivo'] or ''}", 9)
    if c["fechado_em"]:
        d.espaco(4)
        d.texto(f"DIFERENÇA: {_brl(c['diferenca'] or 0)}", 11, negrito=True, mono=False)
        if c["observacoes"]:
            d.texto(f"Obs.: {c['observacoes']}", 9, mono=False)
    d.espaco(20)
    d.linha()
    d.texto("Conferido por", 9, mono=False)
    return d.gerar()
