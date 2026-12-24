"""Vendas > Relatórios: Romaneio de carga e entrega e a escolha das vendas para os Pedidos diversos.

O romaneio lista cada entrega (cliente, endereço, telefone, itens, valor e espaço para quem recebe assinar) e, no fim,
quanto de cada produto vai no carro (a carga). As vendas vêm do período + filtros dos relatórios de vendas."""
from opensac_core.pdf import Documento, _brl, cabecalho
from opensac_core.servicos import ErroNegocio


def vendas_do_filtro(con, de=None, ate=None, por_endereco: bool = False, **filtros) -> list[int]:
    """Vendas concluídas (não estornadas) do período e dos filtros da venda (vendedor, cliente, grupo de clientes,
    localidade, UF, país). por_endereco: em ordem de cidade e bairro (rota de entrega)."""
    from opensac_core.relatorios_vendas import _JUNCOES, FILTROS, _onde
    da_venda = {k: v for k, v in filtros.items() if k in FILTROS and not FILTROS[k][1]}
    onde, args, _itens, _texto = _onde(de or "0001-01-01", ate or "9999-12-31", da_venda, con)
    ordem = "COALESCE(c.localidade, ''), COALESCE(c.bairro, ''), v.id" if por_endereco else "v.id"
    return [r[0] for r in con.execute(f"SELECT v.id {_JUNCOES} WHERE {onde} ORDER BY {ordem}", args)]


def _br(iso) -> str:
    iso = str(iso or "")
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) >= 10 else iso


def romaneio_pdf(con, venda_ids: list[int], empresa: str, subtitulo: str = "", sem_valores: bool = False) -> bytes:
    """sem_valores: a folha do entregador sai sem o valor de cada venda e sem o valor total."""
    if not venda_ids:
        raise ErroNegocio("nenhuma venda no filtro escolhido")
    d = Documento("Romaneio de carga e entrega")
    cabecalho(d, con, empresa, 14, 30)
    d.texto("ROMANEIO DE CARGA E ENTREGA", 13, negrito=True, mono=False, espaco=4)
    if subtitulo:
        d.texto_longo(subtitulo, 9, mono=False)
    carga: dict[str, list] = {}
    total = 0.0
    for vid in venda_ids:
        v = con.execute("SELECT v.id, v.data, v.total, v.observacoes, c.* FROM vendas v LEFT JOIN clientes c ON c.id = v.cliente_id "
                        "WHERE v.id = ?", (vid,)).fetchone()
        if v is None:
            continue
        v = dict(v)
        total += v["total"] or 0
        d.espaco(8)
        d.linha()
        d.texto(f"Venda {vid}  ·  {_br(v['data'])}" + ("" if sem_valores else f"  ·  {_brl(v['total'] or 0)}"), 10, negrito=True, mono=False)
        d.texto_longo(f"Cliente: {v.get('nome') or 'consumidor'}" + (f"  ·  Tel. {v['telefone']}" if v.get("telefone") else ""), 9, mono=False)
        rua = ", ".join(str(v[k]) for k in ("logradouro", "numero", "complemento") if v.get(k))
        lugar = " - ".join(str(v[k]) for k in ("bairro", "localidade", "uf") if v.get(k))
        if rua or lugar:
            d.texto_longo("Entrega: " + " · ".join(x for x in (rua, lugar) if x), 9, mono=False)
        if v.get("observacoes"):
            d.texto_longo(f"Obs.: {v['observacoes']}", 9, mono=False)
        for i in con.execute("SELECT p.codigo, p.descricao, p.unidade, i.quantidade FROM itens_venda i JOIN produtos p ON p.id = i.produto_id "
                             "WHERE i.venda_id = ? ORDER BY i.id", (vid,)):
            d.texto(f"  {i['quantidade']:>9g} {(i['unidade'] or 'UN')[:3]:<3} {i['codigo']} {i['descricao']}", 9)
            item = carga.setdefault(str(i["codigo"]), [i["descricao"], i["unidade"] or "UN", 0.0])
            item[2] += i["quantidade"]
        d.espaco(16)
        d.texto("Recebido por: " + "_" * 40 + "   Data: ___/___/____", 9, mono=False)
    d.espaco(10)
    d.linha()
    d.texto("CARGA (total por produto)", 11, negrito=True, mono=False, espaco=4)
    for codigo, (descricao, unidade, qtd) in sorted(carga.items(), key=lambda x: x[1][0]):
        d.texto(f"  {qtd:>9g} {unidade[:3]:<3} {codigo} {descricao}", 9)
    d.espaco(6)
    d.texto(f"{len(venda_ids)} entrega(s)" + ("" if sem_valores else f"  ·  valor total {_brl(round(total, 2))}"), 10, negrito=True, mono=False)
    d.espaco(24)
    d.texto("Motorista / entregador: " + "_" * 40, 9, mono=False)
    return d.gerar()
