"""Clientes > Consultas (Aniversariantes, Histórico do cliente, Clientes com/sem vendas) e Clientes > Relatórios
(Endereços, Maiores clientes), como no manual do original. Filtros dos clientes: os mesmos dos relatórios de
vendas (grupo de clientes, localidade, UF, país)."""
from datetime import date

from opensac_core.servicos import ErroNegocio

FILTROS_CLIENTE = ("grupo_clientes", "localidade", "uf", "pais")
_DOS_CLIENTES = "FROM clientes c LEFT JOIN grupos_clientes gc ON gc.id = c.grupo_id"
_VENDA_VALE = "v.orcamento = 0 AND v.estornada = 0 AND v.pendente = 0"
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro")


def _pronto(titulo, colunas, linhas, somar=(), subtitulo=""):
    from opensac_core.relatorios_gerais import _pronto as pronto
    return pronto(titulo, colunas, linhas, somar, subtitulo)


def _filtros(con, filtros: dict) -> tuple[str, list, str]:
    """WHERE dos clientes ativos + filtros de cliente pedidos, e o texto que os descreve."""
    from opensac_core.relatorios_vendas import _condicoes
    partes, args, _i, nomes = _condicoes({k: v for k, v in filtros.items() if k in FILTROS_CLIENTE}, con=con)
    return " AND ".join(["c.ativo = 1", *partes]), args, ", ".join(nomes)


def _sub(*textos) -> str:
    return " · ".join(t for t in textos if t)


def _periodo(de, ate) -> tuple[str, str, str]:
    de, ate = de or "0001-01-01", ate or "9999-12-31"
    from opensac_core.relatorios_vendas import _periodo_br
    return de, ate, _periodo_br(de, ate)


def _endereco(c: dict) -> str:
    rua = ", ".join(x for x in (c.get("logradouro"), c.get("numero")) if x)
    return " - ".join(x for x in (rua, c.get("complemento")) if x)


def aniversariantes(con, de=None, ate=None, mes=None, **filtros) -> dict:
    """Clientes que fazem aniversário no mês pedido (1 a 12; vazio = o mês de hoje), por dia."""
    mes = int(mes or date.today().month)
    if not 1 <= mes <= 12:
        raise ErroNegocio("informe o mês de 1 a 12")
    onde, args, texto = _filtros(con, filtros)
    linhas = []
    for c in con.execute(f"SELECT c.* {_DOS_CLIENTES} WHERE {onde} AND substr(c.data_nascimento, 6, 2) = ? "
                         "ORDER BY substr(c.data_nascimento, 9, 2), c.nome", (*args, f"{mes:02d}")):
        nasc = c["data_nascimento"] or ""
        idade = date.today().year - int(nasc[:4]) if nasc[:4].isdigit() and int(nasc[:4]) > 1900 else None
        linhas.append({"dia": nasc[8:10], "nome": c["nome"], "telefone": c["telefone"] or "", "celular": c["celular"] or "",
                       "idade": idade if idade is not None else ""})
    colunas = [("dia", "Dia", "texto"), ("nome", "Cliente", "texto"), ("telefone", "Telefone", "texto"),
               ("celular", "Celular", "texto"), ("idade", "Faz (anos)", "texto")]
    return _pronto("Aniversariantes", colunas, linhas, (), _sub(f"mês de {MESES[mes - 1]}", texto))


def clientes_com_vendas(con, de=None, ate=None, **filtros) -> dict:
    """Clientes com vendas no período, com a quantidade, o total e a última venda (maior total primeiro)."""
    de, ate, periodo = _periodo(de, ate)
    onde, args, texto = _filtros(con, filtros)
    linhas = [dict(r) for r in con.execute(
        f"SELECT c.nome, COALESCE(c.telefone, '') telefone, COUNT(v.id) vendas, ROUND(SUM(v.total), 2) total, "
        f"MAX(v.data) ultima {_DOS_CLIENTES} JOIN vendas v ON v.cliente_id = c.id "
        f"WHERE {onde} AND {_VENDA_VALE} AND v.data BETWEEN ? AND ? GROUP BY c.id ORDER BY total DESC, c.nome",
        (*args, de, ate))]
    colunas = [("nome", "Cliente", "texto"), ("telefone", "Telefone", "texto"), ("vendas", "Vendas", "num"),
               ("total", "Total", "brl"), ("ultima", "Última venda", "data")]
    return _pronto("Clientes com vendas", colunas, linhas, ("vendas", "total"), _sub(periodo, texto))


def clientes_sem_vendas(con, de=None, ate=None, **filtros) -> dict:
    """Clientes ativos SEM venda no período, com a última venda de antes (se houver)."""
    de, ate, periodo = _periodo(de, ate)
    onde, args, texto = _filtros(con, filtros)
    linhas = [dict(r) for r in con.execute(
        f"SELECT c.nome, COALESCE(c.telefone, '') telefone, COALESCE(c.celular, '') celular, "
        f"(SELECT MAX(v.data) FROM vendas v WHERE v.cliente_id = c.id AND {_VENDA_VALE}) ultima {_DOS_CLIENTES} "
        f"WHERE {onde} AND NOT EXISTS (SELECT 1 FROM vendas v WHERE v.cliente_id = c.id AND {_VENDA_VALE} "
        f"AND v.data BETWEEN ? AND ?) ORDER BY c.nome", (*args, de, ate))]
    for linha in linhas:
        linha["ultima"] = linha["ultima"] or ""
    colunas = [("nome", "Cliente", "texto"), ("telefone", "Telefone", "texto"), ("celular", "Celular", "texto"),
               ("ultima", "Última venda (antes)", "data")]
    return _pronto("Clientes sem vendas", colunas, linhas, (), _sub(periodo, texto))


def maiores_clientes(con, de=None, ate=None, **filtros) -> dict:
    """Ranking dos clientes pelo total comprado no período, com a participação de cada um."""
    rel = clientes_com_vendas(con, de, ate, **filtros)
    soma = sum(l["total"] or 0 for l in rel["linhas"]) or 1
    linhas = [{"posicao": i, **l, "participacao": round((l["total"] or 0) * 100 / soma, 2)}
              for i, l in enumerate(rel["linhas"], 1)]
    colunas = [("posicao", "Nº", "num"), ("nome", "Cliente", "texto"), ("vendas", "Vendas", "num"),
               ("total", "Total", "brl"), ("participacao", "% do total", "num"), ("ultima", "Última venda", "data")]
    return _pronto("Maiores clientes", colunas, linhas, ("vendas", "total"), rel["subtitulo"])


def enderecos(con, de=None, ate=None, **filtros) -> dict:
    """Clientes ativos com endereço completo e telefones (com os filtros de cliente)."""
    onde, args, texto = _filtros(con, filtros)
    linhas = [{"nome": c["nome"], "endereco": _endereco(dict(c)), "bairro": c["bairro"] or "",
               "cidade": c["localidade"] or "", "uf": c["uf"] or "", "cep": c["cep"] or "",
               "telefone": c["telefone"] or c["celular"] or ""}
              for c in con.execute(f"SELECT c.* {_DOS_CLIENTES} WHERE {onde} ORDER BY c.nome", args)]
    colunas = [("nome", "Cliente", "texto"), ("endereco", "Endereço", "texto"), ("bairro", "Bairro", "texto"),
               ("cidade", "Cidade", "texto"), ("uf", "UF", "texto"), ("cep", "CEP", "texto"), ("telefone", "Telefone", "texto")]
    return _pronto("Endereços de clientes", colunas, linhas, (), texto or "clientes ativos")


def historico_cliente(con, de=None, ate=None, cliente_id=None, **_o) -> dict:
    """Resumo do cliente: estatísticas de vendas, contas a receber (em aberto/vencidas) e contas recebidas."""
    colunas = [("grupo", "Assunto", "texto"), ("item", "Item", "texto"), ("valor", "Valor", "texto")]
    if not cliente_id:  # pela lista geral de relatórios: avisa onde escolher o cliente
        return _pronto("Histórico do cliente", colunas, [], (), "escolha o cliente em Pessoas > Consultas > Histórico do cliente")
    cli = con.execute("SELECT nome FROM clientes WHERE id = ?", (int(cliente_id),)).fetchone()
    if not cli:
        raise ErroNegocio("cliente não encontrado")
    cid, hoje = int(cliente_id), date.today().isoformat()
    v = con.execute(f"SELECT COUNT(*) n, COALESCE(SUM(total), 0) t, MIN(data) pri, MAX(data) ult, COALESCE(MAX(total), 0) maior "
                    f"FROM vendas v WHERE v.cliente_id = ? AND {_VENDA_VALE}", (cid,)).fetchone()
    aberto = con.execute("SELECT COUNT(*) n, COALESCE(SUM(valor - pago), 0) s, "
                         "COALESCE(SUM(CASE WHEN vencimento < ? THEN valor - pago END), 0) venc, "
                         "COUNT(CASE WHEN vencimento < ? THEN 1 END) nv FROM titulos "
                         "WHERE tipo = 'receber' AND parte = ? AND quitado = 0", (hoje, hoje, str(cid))).fetchone()
    recebido = con.execute("SELECT COUNT(*) n, COALESCE(SUM(pago), 0) s, "
                           "COUNT(CASE WHEN data_recebimento > vencimento THEN 1 END) atraso FROM titulos "
                           "WHERE tipo = 'receber' AND parte = ? AND quitado = 1 AND COALESCE(forma_recebimento, '') <> 'cancelada'", (str(cid),)).fetchone()

    def br(iso):
        return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else "—"

    def dinheiro(valor):
        return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    itens = [("Vendas", "Quantidade de vendas", str(v["n"])), ("Vendas", "Total comprado", dinheiro(v["t"])),
             ("Vendas", "Valor médio por venda", dinheiro(v["t"] / v["n"] if v["n"] else 0)),
             ("Vendas", "Maior venda", dinheiro(v["maior"])), ("Vendas", "Primeira compra", br(v["pri"])),
             ("Vendas", "Última compra", br(v["ult"])),
             ("A receber", "Contas em aberto", f"{aberto['n']} — {dinheiro(aberto['s'])}"),
             ("A receber", "Já vencidas", f"{aberto['nv']} — {dinheiro(aberto['venc'])}"),
             ("Recebidas", "Contas recebidas", f"{recebido['n']} — {dinheiro(recebido['s'])}"),
             ("Recebidas", "Recebidas com atraso", str(recebido["atraso"]))]
    linhas = [{"grupo": g, "item": i, "valor": val} for g, i, val in itens]
    return _pronto("Histórico do cliente", colunas, linhas, (), cli["nome"])
