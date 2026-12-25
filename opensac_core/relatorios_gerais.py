"""Relatórios gerais: cada um devolve {titulo, colunas, linhas, totais} e serve tela, CSV e PDF do mesmo jeito.

Coluna: (chave, rótulo, tipo) com tipo texto | num | brl | data. Totais: soma das colunas brl/num marcadas.
"""
import csv
import io
from datetime import date

from opensac_core.dinheiro import BRUTO_ITEM_VENDA, arred_sql, arredondar, num_txt
from opensac_core.servicos import ErroNegocio


def _periodo(de, ate):
    hoje = date.today()
    de = de or hoje.replace(day=1).isoformat()
    ate = ate or hoje.isoformat()
    for v in (de, ate):
        try:
            date.fromisoformat(v)
        except ValueError:
            raise ErroNegocio("datas no formato AAAA-MM-DD") from None
    if de > ate:
        raise ErroNegocio("a data inicial é depois da final")
    return de, ate


def _pronto(titulo, colunas, linhas, somar=(), subtitulo=""):
    totais = {c: round(sum(l[c] or 0 for l in linhas), 2) for c in somar}
    return {"titulo": titulo, "subtitulo": subtitulo, "colunas": [dict(chave=c, rotulo=r, tipo=t) for c, r, t in colunas],
            "linhas": linhas, "totais": totais}


def _rows(con, sql, args=()):
    return [dict(l) for l in con.execute(sql, args)]


def limite_linhas(con) -> int:
    """Linhas de um relatório linha a linha: todas (-1, como no original) ou as N mais recentes, se ligado na configuração."""
    from opensac_core import configuracao
    if configuracao.obter(con, "relatorio_limitar") != "1":
        return -1
    return int(configuracao.obter(con, "relatorio_max_linhas") or 5000)


_ITEM = f"({BRUTO_ITEM_VENDA} - i.desconto)"


def vendas_por_vendedor(con, de=None, ate=None):
    de, ate = _periodo(de, ate)
    linhas = _rows(con, "SELECT COALESCE(vd.nome, '(sem vendedor)') vendedor, COUNT(DISTINCT v.id) vendas, "
                        f"ROUND(SUM({_ITEM}), 2) total, "
                        f"ROUND(SUM({arred_sql(_ITEM + ' * COALESCE(i.comissao, p.comissao, 0) / 100')}), 2) comissao "
                        "FROM vendas v JOIN itens_venda i ON i.venda_id = v.id JOIN produtos p ON p.id = i.produto_id "
                        "LEFT JOIN vendedores vd ON vd.id = v.vendedor_id "
                        "WHERE v.orcamento = 0 AND v.estornada = 0 AND v.data BETWEEN ? AND ? "
                        "GROUP BY v.vendedor_id ORDER BY total DESC", (de, ate))
    return _pronto("Vendas por vendedor", [("vendedor", "Vendedor", "texto"), ("vendas", "Vendas", "num"),
                                           ("total", "Total dos itens", "brl"), ("comissao", "Comissão", "brl")],
                   linhas, ("total", "comissao"), f"{de} a {ate} · comissão = % do item (mudada na venda) ou do cadastro do produto")


def lucro(con, de=None, ate=None):
    de, ate = _periodo(de, ate)
    linhas = _rows(con, "SELECT p.codigo, p.descricao, SUM(i.quantidade) quantidade, "
                        f"ROUND(SUM({_ITEM}), 2) venda, "
                        f"ROUND(SUM({arred_sql('i.quantidade * COALESCE(i.custo, p.custo, 0)')}), 2) custo FROM itens_venda i JOIN vendas v ON v.id = i.venda_id "
                        "JOIN produtos p ON p.id = i.produto_id "
                        "WHERE v.orcamento = 0 AND v.estornada = 0 AND v.data BETWEEN ? AND ? GROUP BY p.id", (de, ate))
    for l in linhas:
        l["lucro"] = round(l["venda"] - l["custo"], 2)
    linhas.sort(key=lambda l: -l["lucro"])
    return _pronto("Lucro estimado por produto", [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"),
                                                  ("quantidade", "Quantidade", "num"), ("venda", "Venda", "brl"),
                                                  ("custo", "Custo", "brl"), ("lucro", "Lucro", "brl")],
                   linhas, ("venda", "custo", "lucro"), f"{de} a {ate} · usa o custo do dia da venda")


def estoque(con, de=None, ate=None):
    linhas = _rows(con, "SELECT codigo, descricao, unidade, estoque, estoque_minimo, "
                        "MAX(estoque_minimo - estoque, 0) comprar, custo, "
                        "0.0 valor FROM produtos WHERE ativo = 1 AND servico = 0 ORDER BY descricao")
    for l in linhas:
        l["valor"] = arredondar(l["estoque"] * (l["custo"] or 0))  # em Python: o estoque pode ser negativo
    return _pronto("Posição de estoque", [("codigo", "Código", "texto"), ("descricao", "Produto", "texto"), ("unidade", "Un.", "texto"),
                                          ("estoque", "Estoque", "num"), ("estoque_minimo", "Mínimo", "num"),
                                          ("comprar", "Comprar", "num"),
                                          ("custo", "Custo", "brl"), ("valor", "Valor em estoque", "brl")],
                   linhas, ("valor",), "produtos ativos · valor = estoque × custo")


def estoque_baixo(con, de=None, ate=None):
    r = estoque(con)
    r["linhas"] = [l for l in r["linhas"] if l["estoque_minimo"] > 0 and l["estoque"] <= l["estoque_minimo"]]
    r["titulo"], r["subtitulo"] = "Estoque no mínimo ou abaixo", "para repor: produtos com estoque ≤ mínimo"
    r["totais"] = {"valor": round(sum(l["valor"] for l in r["linhas"]), 2)}
    return r


def _contas(con, tipo, de, ate, titulo):
    de, ate = _periodo(de, ate)
    hoje = date.today().isoformat()
    linhas = _rows(con, "SELECT t.id, t.parte, t.documento, t.vencimento, ROUND(t.valor - t.pago, 2) saldo FROM titulos t "
                        "WHERE t.tipo = ? AND t.quitado = 0 AND t.vencimento BETWEEN ? AND ? ORDER BY t.vencimento", (tipo, de, ate))
    tabela = "clientes" if tipo == "receber" else "fornecedores"
    nomes = {str(l["id"]): l["nome"] for l in con.execute(f"SELECT id, nome FROM {tabela}")}
    for l in linhas:
        l["nome"] = nomes.get(l["parte"], l["parte"])
        l["situacao"] = "atrasada" if l["vencimento"] < hoje else "a vencer"
    return _pronto(titulo, [("documento", "Documento", "texto"), ("nome", "Cliente" if tipo == "receber" else "Fornecedor", "texto"),
                            ("vencimento", "Vencimento", "data"), ("situacao", "Situação", "texto"), ("saldo", "Saldo", "brl")],
                   linhas, ("saldo",), f"vencimentos de {de} a {ate} · só o que está em aberto")


def contas_receber(con, de=None, ate=None):
    return _contas(con, "receber", de, ate, "Contas a receber em aberto")


def contas_pagar(con, de=None, ate=None):
    return _contas(con, "pagar", de, ate, "Contas a pagar em aberto")


def cheques(con, de=None, ate=None):
    linhas = _rows(con, "SELECT ch.bom_para, ch.numero, ch.banco, ch.emitente, ch.valor, ch.situacao FROM cheques ch "
                        "WHERE ch.situacao IN ('carteira', 'depositado') ORDER BY ch.bom_para")
    return _pronto("Cheques em carteira e depositados", [("bom_para", "Bom para", "data"), ("numero", "Cheque", "texto"),
                                                         ("banco", "Banco", "texto"), ("emitente", "Emitente", "texto"),
                                                         ("valor", "Valor", "brl"), ("situacao", "Situação", "texto")],
                   linhas, ("valor",), "ainda não compensados")


def _rcl():
    from opensac_core import relatorios_clientes
    return relatorios_clientes


def _rp():
    from opensac_core import relatorios_produtos
    return relatorios_produtos


CATALOGO = {
    "vendas": ("Listagem de vendas", lambda con, de=None, ate=None, **o: _rv().listagem(con, de, ate, **o), True),
    "vendas_por_produto": ("Produtos vendidos", lambda con, de=None, ate=None, **o: _rv().produtos_vendidos(con, de, ate, **o), True),
    "produtos_devolvidos": ("Produtos devolvidos", lambda con, de=None, ate=None, **o: _rv().produtos_devolvidos(con, de, ate, **o), True),
    "extrato_devolucao": ("Extrato da devolução", lambda con, de=None, ate=None, **o: _rv().extrato_devolucao(con, de, ate, **o), False),
    "vendas_por_vendedor": ("Vendas por vendedor e comissão", vendas_por_vendedor, True),
    "lucro": ("Lucro estimado por produto", lucro, True), "estoque": ("Posição de estoque", estoque, False),
    "estoque_baixo": ("Estoque no mínimo (repor)", estoque_baixo, False),
    "aniversariantes": ("Aniversariantes do mês", lambda con, de=None, ate=None, **o: _rcl().aniversariantes(con, de, ate, **o), False),
    "historico_cliente": ("Histórico do cliente", lambda con, de=None, ate=None, **o: _rcl().historico_cliente(con, de, ate, **o), False),
    "clientes_com_vendas": ("Clientes com vendas no período", lambda con, de=None, ate=None, **o: _rcl().clientes_com_vendas(con, de, ate, **o), True),
    "clientes_sem_vendas": ("Clientes sem vendas no período", lambda con, de=None, ate=None, **o: _rcl().clientes_sem_vendas(con, de, ate, **o), True),
    "maiores_clientes": ("Maiores clientes", lambda con, de=None, ate=None, **o: _rcl().maiores_clientes(con, de, ate, **o), True),
    "enderecos_clientes": ("Endereços de clientes", lambda con, de=None, ate=None, **o: _rcl().enderecos(con, de, ate, **o), False),
    "tabela_precos": ("Tabela de preços", lambda con, de=None, ate=None, **o: _rp().tabela_precos(con, de, ate, **o), False),
    "estoque_sintetico": ("Estoque sintético (custo ou venda)", lambda con, de=None, ate=None, **o: _rp().estoque_sintetico(con, de, ate, **o), False),
    "estoque_analitico": ("Estoque analítico (custo, venda e margem)", lambda con, de=None, ate=None, **o: _rp().estoque_analitico(con, de, ate, **o), False), 
    "estoque_medio": ("Estoque médio e sugestão de compra", lambda con, de=None, ate=None, **o: _rp().estoque_medio(con, de, ate, **o), True),
    "sugestao_compra": ("Sugestão de compra", lambda con, de=None, ate=None, **o: _rp().sugestao_compra(con, de, ate, **o), True),
    "compras": ("Listagem de compras", lambda con, de=None, ate=None, **o: _rc().listagem(con, de, ate), True),
    "produtos_comprados": ("Produtos comprados", lambda con, de=None, ate=None, **o: _rc().produtos_comprados(con, de, ate), True),
    "compras_por_data": ("Total de compra por data de entrada", lambda con, de=None, ate=None, **o: _rc().total_por(con, de, ate, "data"), True),
    "compras_por_mes": ("Total de compra por mês de entrada", lambda con, de=None, ate=None, **o: _rc().total_por(con, de, ate, "mes"), True),
    "compras_por_fornecedor": ("Total de compra por fornecedor", lambda con, de=None, ate=None, **o: _rc().total_por(con, de, ate, "fornecedor"), True),
    "esta_compra": ("Esta compra", lambda con, de=None, ate=None, **o: _rc().esta_compra(con, de, ate, **o), False),
    "perdas_extrato": ("Extrato de perdas", lambda con, de=None, ate=None, **o: _rb().extrato(con, de, ate, "perda"), True),
    "perdas_por_motivo": ("Total de perdas por motivo", lambda con, de=None, ate=None, **o: _rb().total_por_motivo(con, de, ate), True),
    "perdas_por_produto": ("Total de perdas por produto", lambda con, de=None, ate=None, **o: _rb().total_por_produto(con, de, ate, "perda"), True),
    "consumo_extrato": ("Extrato de consumo interno", lambda con, de=None, ate=None, **o: _rb().extrato(con, de, ate, "consumo"), True),
    "consumo_por_produto": ("Total de consumo interno por produto",
                            lambda con, de=None, ate=None, **o: _rb().total_por_produto(con, de, ate, "consumo"), True),
    "doacoes_extrato": ("Extrato de doações", lambda con, de=None, ate=None, **o: _rb().extrato(con, de, ate, "doacao"), True),
    "doacoes_por_produto": ("Total de doações por produto", lambda con, de=None, ate=None, **o: _rb().total_por_produto(con, de, ate, "doacao"), True),
    "cheques_periodo": ("Cheques recebidos, baixados e a receber",
                        lambda con, de=None, ate=None, **o: _ch().relatorio_periodo(con, de, ate), True),
    "bancario_saldos": ("Saldos das contas bancárias", lambda con, de=None, ate=None, **o: _banc().relatorio_saldos(con, de, ate), False),
    "bancario_extrato": ("Extrato da conta bancária", lambda con, de=None, ate=None, **o: _banc().relatorio_extrato(con, de, ate, **o), True),
    "guia_doacao": ("Guia de doação", lambda con, de=None, ate=None, **o: _rb().guia_doacao(con, de, ate, **o), False),
    "contas_receber": ("Contas a receber em aberto", contas_receber, True),
    "contas_pagar": ("Contas a pagar em aberto", contas_pagar, True),
    "recebimentos": ("Recebimentos por forma de pagamento", lambda con, de=None, ate=None, **o: _rec().por_periodo(con, de, ate, **o), True),
    "repasses_cartao": ("Cartões e Pix: crédito, débito e Pix por vencimento", lambda con, de=None, ate=None, **o: _cart().relatorio(con, de, ate, o.get("formas")), True),
    "total_vendas": ("Total de vendas por… (data, mês, produto, vendedor, cliente…)", lambda con, de=None, ate=None, **o: _rv().total_por(con, de, ate, **o), True),
    "comissao": ("Comissão do vendedor (por vendedor, produto ou venda)", lambda con, de=None, ate=None, **o: _rv().comissao(con, de, ate, **o), True),
    "comissao_recebida": ("Comissão do vendedor sobre o que já foi recebido",
                          lambda con, de=None, ate=None, **o: _rv().comissao_recebida(con, de, ate), True),
    "comissao_baixada": ("Comissão sobre o recebido (só cheque compensado e cartão depositado)",
                         lambda con, de=None, ate=None, **o: _rv().comissao_recebida(con, de, ate, so_baixados=True), True),
    "resumo_movimento": ("Resumo do movimento", lambda con, de=None, ate=None, **o: _rv().resumo_movimento(con, de, ate), True),
    "lucro_venda": ("Lucro bruto e comissão desta venda", lambda con, de=None, ate=None, **o: _rv().lucro_da_venda(con, de, ate, **o), False),
    "vendas_por_forma": ("Vendas por forma de pagamento", lambda con, de=None, ate=None, **o: _rec().vendas_por_forma(con, de, ate, **o), True), "cheques": ("Cheques a compensar", cheques, False),
}


def _rv():
    from opensac_core import (
        relatorios_vendas,  # import tardio: usa funções deste módulo
    )
    return relatorios_vendas


def _rc():
    from opensac_core import (
        relatorios_compras,  # import tardio: usa funções deste módulo
    )
    return relatorios_compras


def _banc():
    from opensac_core import bancario  # import tardio
    return bancario


def _ch():
    from opensac_core import (
        cheques as ch,  # import tardio: cheques usa funções deste módulo
    )
    return ch


def _rb():
    from opensac_core import (
        relatorios_baixas,  # import tardio: usa funções deste módulo
    )
    return relatorios_baixas


def _cart():
    from opensac_core import cartoes
    return cartoes


def _rec():
    from opensac_core import (
        recebimentos,  # import tardio: recebimentos usa funções deste módulo
    )
    return recebimentos


def _contas_rel():
    from opensac_core import contas  # import tardio: contas usa funções deste módulo
    return contas.RELATORIOS


def _todos() -> dict:
    return CATALOGO | _contas_rel()


def catalogo() -> list[dict]:
    return [{"nome": n, "titulo": t, "periodo": p, "opcoes": n in COM_OPCOES, "filtros": n in COM_FILTROS,
             "agrupar": n in COM_FILTROS - SEM_AGRUPAR}
            for n, (t, _f, p) in _todos().items() if n not in POR_VENDA]


COM_OPCOES = {"recebimentos", "vendas_por_forma", "repasses_cartao"}  # aceitam formas=… e agrupar=…
COM_FILTROS = {"vendas", "vendas_por_produto", "total_vendas", "comissao"}  # filtros de relatorios_vendas.FILTROS
POR_VENDA = {"lucro_venda": "venda_id", "esta_compra": "compra_id", "guia_doacao": "baixa_id", "bancario_extrato": "conta_id",
             "extrato_devolucao": "devolucao_id"}  # abertos de dentro do registro; fora da lista
DE_PRODUTOS = {"tabela_precos", "estoque_sintetico", "estoque_analitico", "sugestao_compra"}  # grupo, fabricante, agrupar, tabelas, base, estoque
DE_CLIENTES = {"aniversariantes", "historico_cliente", "clientes_com_vendas", "clientes_sem_vendas", "maiores_clientes",
               "enderecos_clientes"}  # filtros de cliente (grupo, localidade, UF, país), mes e cliente_id
SEM_AGRUPAR = {"vendas", "vendas_por_produto"}  # têm os filtros das 3 páginas, mas não o "Agrupar por"


def gerar(con, nome: str, de=None, ate=None, **opcoes) -> dict:
    todos = _todos()
    if nome not in todos:
        raise ErroNegocio(f"relatório desconhecido: {nome}")
    if nome not in CATALOGO:  # relatórios de contas: aceitam parte_id (cliente/fornecedor) e obs_venda
        extra = {k: v for k, v in opcoes.items() if v and k in ("parte_id", "obs_venda")}
    elif nome in POR_VENDA:
        extra = {POR_VENDA[nome]: opcoes.get(POR_VENDA[nome])}
    elif nome in DE_PRODUTOS:
        extra = {k: v for k, v in opcoes.items() if v and k in ("grupo", "fabricante", "agrupar", "tabelas", "base", "estoque", "dias", "exibir", "zeradas")}
    elif nome in DE_CLIENTES:
        extra = {k: v for k, v in opcoes.items() if v and k in ("mes", "cliente_id", "grupo_clientes", "localidade", "uf", "pais")}
    elif nome in COM_FILTROS:
        extra = {k: v for k, v in opcoes.items() if v and ((k == "agrupar" and nome not in SEM_AGRUPAR) or k in _rv().FILTROS)}
    else:
        extra = {k: v for k, v in opcoes.items() if v and nome in COM_OPCOES and (k == "formas" or (k == "agrupar" and nome == "recebimentos"))}
    return todos[nome][1](con, de or None, ate or None, **extra)


def _fmt(valor, tipo) -> str:
    if valor is None:
        return ""
    if tipo == "brl":
        return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if tipo == "data":
        p = str(valor).split("-")
        return "/".join(reversed(p)) if len(p) == 3 else str(valor)
    if tipo == "num":
        return f"{num_txt(valor)}"
    return str(valor)


def para_csv(rel: dict) -> bytes:
    """CSV com ponto e vírgula e vírgula decimal (abre direto no Excel/LibreOffice em português)."""
    saida = io.StringIO()
    w = csv.writer(saida, delimiter=";")
    w.writerow([c["rotulo"] for c in rel["colunas"]])
    for l in rel["linhas"]:
        w.writerow([_fmt(l[c["chave"]], c["tipo"]) for c in rel["colunas"]])
    if rel["totais"]:
        w.writerow(["TOTAL" if i == 0 else _fmt(rel["totais"].get(c["chave"]), "num" if c["tipo"] == "num" else "brl") if c["chave"] in rel["totais"] else ""
                    for i, c in enumerate(rel["colunas"])])
    return ("\ufeff" + saida.getvalue()).encode("utf-8")


def para_pdf(rel: dict, empresa: str = "OpenSAC", logo: bytes | None = None) -> bytes:
    from opensac_core.pdf import Documento
    d = Documento(rel["titulo"])
    fixas = {"num": 7, "brl": 12, "data": 11}
    minimo = sum(fixas.get(c["tipo"], 8) + 1 for c in rel["colunas"])
    for corpo in (8, 7, 6):  # muitas colunas (recebimentos por forma): diminui a letra até caber
        cols = int((595 - 2 * 40) / (corpo * 0.6))
        if cols >= minimo:
            break
    d.logo(logo, 34)
    d.texto(empresa, 14, negrito=True, mono=False, espaco=3)
    d.texto(rel["titulo"], 11, negrito=True, mono=False, espaco=2)
    if rel["subtitulo"]:
        d.texto(rel["subtitulo"], 9, mono=False, espaco=4)
    d.texto(f"Emitido em {_fmt(date.today().isoformat(), 'data')}", 8, mono=False, espaco=4)
    # larguras: colunas de texto dividem o que sobra
    texto_cols = [c for c in rel["colunas"] if c["tipo"] == "texto"]
    sobra = cols - sum(fixas[c["tipo"]] + 1 for c in rel["colunas"] if c["tipo"] != "texto") - len(texto_cols)
    larg_texto = max(6, sobra // max(len(texto_cols), 1))
    larguras = [larg_texto if c["tipo"] == "texto" else fixas[c["tipo"]] for c in rel["colunas"]]

    def linha(valores, cabecalho=False):
        partes = []
        for c, v, w in zip(rel["colunas"], valores, larguras):
            t = str(v)[:w]
            partes.append(t.ljust(w) if c["tipo"] == "texto" else t.rjust(w))
        return " ".join(partes)
    d.linha()
    d.texto(linha([c["rotulo"] for c in rel["colunas"]]), corpo, negrito=True)
    d.linha()
    for l in rel["linhas"]:
        d.texto(linha([_fmt(l[c["chave"]], c["tipo"]) for c in rel["colunas"]]), corpo)
    d.linha()
    if rel["totais"]:
        d.texto(linha(["TOTAL" if i == 0 else _fmt(rel["totais"].get(c["chave"]), "num" if c["tipo"] == "num" else "brl") if c["chave"] in rel["totais"] else ""
                       for i, c in enumerate(rel["colunas"])]), corpo, negrito=True)
    d.texto(f"{len(rel['linhas'])} linha(s)", 8, mono=False)
    return d.gerar()
