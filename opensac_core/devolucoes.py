"""Devolução de produtos de uma venda já concluída (total ou parcial).

O produto volta ao estoque e o valor é abatido das parcelas em aberto da venda, da última para a
primeira. O que sobrar (parcelas já pagas ou venda à vista) é o valor a devolver ao cliente.
"""
import json
from datetime import date

from opensac_core import configuracao
from opensac_core.dinheiro import BRUTO_ITEM_VENDA, arredondar, num_txt, reais
from opensac_core.servicos import ErroNegocio, filtro_de_movimento


def quantidades_devolvidas(con, venda_id: int) -> dict[int, float]:
    linhas = con.execute(
        "SELECT i.produto_id, SUM(i.quantidade) q FROM itens_devolucao i JOIN devolucoes d ON d.id = i.devolucao_id "
        "WHERE d.venda_id = ? AND d.estornada = 0 GROUP BY i.produto_id", (venda_id,)).fetchall()
    return {l["produto_id"]: l["q"] for l in linhas}


def itens_devolviveis(con, venda_id: int) -> list[dict]:
    """Itens da venda com quanto foi vendido, quanto já voltou e quanto ainda pode voltar."""
    venda = con.execute("SELECT estornada, orcamento FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    if venda is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    devolvidas = quantidades_devolvidas(con, venda_id)
    linhas = con.execute(
        "SELECT i.produto_id, p.codigo, p.descricao, SUM(i.quantidade) vendida, "
        f"SUM({BRUTO_ITEM_VENDA} - i.desconto) / SUM(i.quantidade) preco "
        "FROM itens_venda i JOIN produtos p ON p.id = i.produto_id WHERE i.venda_id = ? "
        "GROUP BY i.produto_id ORDER BY MIN(i.id)", (venda_id,)).fetchall()
    saida = []
    for l in linhas:
        volta = devolvidas.get(l["produto_id"], 0)
        saida.append({"produto_id": l["produto_id"], "codigo": l["codigo"], "descricao": l["descricao"],
                      "vendida": l["vendida"], "devolvida": volta, "disponivel": round(l["vendida"] - volta, 4),
                      "preco": round(l["preco"], 6)})  # sem arredondar para centavo: 100 parafusos a 0,095 são 9,50
    return saida


def vendas_com_produto(con, produto_id: int, limite: int = 20, so: tuple[str, list] = ("", [])) -> list[dict]:
    """Vendas mais recentes que têm o produto e ainda podem devolvê-lo (para achar a venda do cliente)."""
    linhas = con.execute(
        "SELECT v.id, v.data, COALESCE(c.nome, '') cliente, SUM(i.quantidade) vendida "
        "FROM vendas v JOIN itens_venda i ON i.venda_id = v.id LEFT JOIN clientes c ON c.id = v.cliente_id "
        "WHERE i.produto_id = ? AND v.estornada = 0 AND v.orcamento = 0 " + (f"AND {so[0]} " if so[0] else "") +
        "GROUP BY v.id ORDER BY v.data DESC, v.id DESC LIMIT ?", (produto_id, *so[1], limite * 3)).fetchall()
    saida = []
    for l in linhas:
        volta = quantidades_devolvidas(con, l["id"]).get(produto_id, 0)
        if l["vendida"] - volta > 0:
            saida.append({"venda_id": l["id"], "data": l["data"], "cliente": l["cliente"], "vendida": l["vendida"],
                          "devolvida": volta, "disponivel": round(l["vendida"] - volta, 4)})
        if len(saida) == limite:
            break
    return saida


def _abater_parcelas(con, venda_id: int, valor: float) -> tuple[float, list[dict]]:
    """Reduz as parcelas em aberto (da última para a primeira). Devolve quanto conseguiu abater e como cada parcela
    era antes (`_tirado` = quanto saiu dela), para poder estornar a devolução."""
    abatido, antes = 0.0, []
    for t in con.execute("SELECT * FROM titulos WHERE tipo = 'receber' AND origem_id = ? AND quitado = 0 "
                         "ORDER BY parcela DESC, id DESC", (venda_id,)).fetchall():
        if valor - abatido <= 0.005:
            break
        preso = ("um cheque ainda não baixado: exclua o cheque (ele volta para o cliente)" if con.execute(
                     "SELECT 1 FROM cheques WHERE titulo_id = ? AND situacao IN ('carteira', 'depositado')", (t["id"],)).fetchone()
                 else "um boleto em aberto: cancele o boleto" if con.execute(
                     "SELECT 1 FROM boletos WHERE titulo_id = ? AND cancelado = 0 AND recebido_em IS NULL", (t["id"],)).fetchone() else "")
        if preso:  # diminuir a parcela por baixo do cheque ou do boleto deixaria os dois sem poder ser baixados
            raise ErroNegocio(f"a parcela {t['parcela']} desta venda tem {preso} antes de devolver o produto")
        tira = round(min(t["valor"] - t["pago"], valor - abatido), 2)
        novo = round(t["valor"] - tira, 2)
        antes.append({**dict(t), "_tirado": tira})
        if novo <= 0.005 and t["pago"] == 0:
            antes[-1]["_cheques"] = [c[0] for c in con.execute("SELECT id FROM cheques WHERE titulo_id = ? ORDER BY id", (t["id"],))]
            con.execute("UPDATE cheques SET titulo_id = NULL WHERE titulo_id = ?", (t["id"],))  # só sobrou o devolvido pelo banco
            con.execute("DELETE FROM boletos WHERE titulo_id = ?", (t["id"],))  # e o boleto cancelado
            con.execute("DELETE FROM titulos WHERE id = ?", (t["id"],))
        else:
            con.execute("UPDATE titulos SET valor = ?, quitado = ? WHERE id = ?",
                        (novo, int(t["pago"] + 0.005 >= novo), t["id"]))
        abatido = round(abatido + tira, 2)
    return abatido, antes


def _venda_que_devolve(con, venda_id: int):
    venda = con.execute("SELECT estornada, orcamento, data FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    if venda is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    if venda["estornada"]:
        raise ErroNegocio(f"a venda {venda_id} foi estornada: não há o que devolver")
    if venda["orcamento"]:
        raise ErroNegocio("orçamento não tem produto entregue para devolver")
    return venda


def _conferir_itens(con, venda_id: int, itens) -> tuple[dict[int, float], dict[int, dict]]:
    """Soma os itens por produto e confere se ainda podem voltar. Devolve (quantidades pedidas, itens da venda)."""
    itens = [(int(p), float(q)) for p, q in itens if float(q) > 0]
    if not itens:
        raise ErroNegocio("informe ao menos um produto e a quantidade a devolver")
    disponiveis = {i["produto_id"]: i for i in itens_devolviveis(con, venda_id)}
    pedidas: dict[int, float] = {}
    for produto_id, qtd in itens:
        pedidas[produto_id] = round(pedidas.get(produto_id, 0) + qtd, 4)
    for produto_id, qtd in pedidas.items():
        item = disponiveis.get(produto_id)
        if item is None:
            raise ErroNegocio(f"o produto {produto_id} não faz parte da venda {venda_id}")
        if qtd > item["disponivel"] + 1e-9:
            if item["disponivel"] <= 0:
                raise ErroNegocio(f"{item['descricao']}: tudo o que foi vendido já foi devolvido")
            raise ErroNegocio(f"{item['descricao']}: só {num_txt(item['disponivel'])} ainda pode(m) ser devolvido(s)")
    return pedidas, disponiveis


def devolver(con, venda_id: int, itens: list[tuple[int, float]], motivo: str | None = None,
             data: str | None = None, chave: str | None = None, caixa_id: int | None = None, usuario: str = "",
             _refazer: int | None = None, _aberta: int | None = None) -> dict:
    """Registra a devolução. itens: [(produto_id, quantidade)]. Tudo ou nada.
    Com `caixa_id` (caixa aberto), o dinheiro devolvido ao cliente sai do caixa como sangria “Devolução da venda N”.
    `_refazer`: número da devolução cancelada que volta a valer; `_aberta`: devolução guardada que está sendo concluída."""
    if chave:
        ja = con.execute("SELECT id, valor, abatido, a_devolver FROM devolucoes WHERE chave = ?", (chave,)).fetchone()
        if ja:  # reenvio do mesmo pedido: não devolve duas vezes
            return {"id": ja["id"], "valor": ja["valor"], "abatido": ja["abatido"], "a_devolver": ja["a_devolver"]}
    venda = _venda_que_devolve(con, venda_id)
    if data and not _refazer:
        try:
            data = date.fromisoformat(data).isoformat()
        except ValueError as e:
            raise ErroNegocio("data da devolução inválida") from e
        if data < str(venda["data"])[:10]:
            raise ErroNegocio("a data da devolução não pode ser antes da data da venda")
        if not _aberta and data != date.today().isoformat() and configuracao.obter(con, "devolucao_alterar_data") != "1":
            raise ErroNegocio("a data da devolução é a de hoje (para poder mudar: Configurações > Vendas)")
        if data > date.today().isoformat():
            raise ErroNegocio("a data da devolução não pode ser depois de hoje")
    motivo = configuracao.conferir_texto(con, "devolucao_obs", motivo) or None
    pedidas, disponiveis = _conferir_itens(con, venda_id, itens)
    valor = round(sum(arredondar(q * disponiveis[p]["preco"]) for p, q in pedidas.items()), 2)  # item a item, como no original
    try:
        abatido, antes = _abater_parcelas(con, venda_id, valor)
        a_devolver = round(valor - abatido, 2)
        movimento = None
        if caixa_id and a_devolver > 0.005:
            from opensac_core import caixa
            movimento = caixa.movimentar(con, int(caixa_id), "sangria", a_devolver, f"Devolução da venda {venda_id}",
                                         usuario, gravar=False)
    except Exception:
        con.rollback()  # nada de parcela abatida sem a devolução registrada
        raise
    if _refazer:
        con.execute("UPDATE devolucoes SET estornada = 0, cancelada = 0, valor = ?, abatido = ?, a_devolver = ?, caixa_id = ?, "
                    "movimento_id = ?, parcelas_antes = ? WHERE id = ?",
                    (valor, abatido, a_devolver, caixa_id if movimento else None, movimento, json.dumps(antes), _refazer))
        for produto_id, qtd in pedidas.items():
            con.execute("UPDATE produtos SET estoque = ROUND(estoque + ?, 6) WHERE id = ?", (qtd, produto_id))
        con.commit()
        return {"id": _refazer, "valor": valor, "abatido": abatido, "a_devolver": a_devolver, "saiu_do_caixa": bool(movimento)}
    dev = con.execute("INSERT INTO devolucoes (venda_id, data, motivo, valor, abatido, a_devolver, chave, caixa_id, "
                      "usuario, movimento_id, parcelas_antes) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (venda_id, data or date.today().isoformat(), motivo, valor, abatido, a_devolver, chave,
                       caixa_id if movimento else None, usuario or None, movimento, json.dumps(antes))).lastrowid
    for produto_id, qtd in pedidas.items():
        con.execute("INSERT INTO itens_devolucao (devolucao_id, produto_id, quantidade, preco_unitario) VALUES (?,?,?,?)",
                    (dev, produto_id, qtd, disponiveis[produto_id]["preco"]))
        con.execute("UPDATE produtos SET estoque = ROUND(estoque + ?, 6) WHERE id = ?", (qtd, produto_id))
    if _aberta:  # junto com a devolução: ou as duas coisas, ou nenhuma
        con.execute("UPDATE devolucoes_abertas SET concluida = 1 WHERE id = ?", (_aberta,))
    con.commit()
    return {"id": dev, "valor": valor, "abatido": abatido, "a_devolver": a_devolver, "saiu_do_caixa": bool(movimento)}


def _nova_conta(con, t, valor: float, mae: int | None) -> None:
    con.execute("INSERT INTO titulos (tipo, origem_id, parte, parcela, valor, vencimento, documento, emissao, juro_mensal, observacao, "
                "titulo_origem_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (t["tipo"], t["origem_id"], t["parte"], t["parcela"], valor, t["vencimento"],
                                                                     t["documento"], t["emissao"], t["juro_mensal"], t["observacao"], mae))


def _resto(con, t, valor: float) -> None:
    """A parcela já foi recebida: o que volta a ser devido vira a conta restante dela, igual a um recebimento em parte. Reabrir a
    parcela recebida fazia o próximo recebimento apagar o anterior do caixa."""
    filha = con.execute("SELECT id, quitado FROM titulos WHERE titulo_origem_id = ?", (t["id"],)).fetchone()
    if filha and not filha["quitado"]:
        con.execute("UPDATE titulos SET valor = ROUND(valor + ?, 2) WHERE id = ?", (valor, filha["id"]))
    elif filha:
        con.execute("UPDATE titulos SET valor = ROUND(valor + ?, 2) WHERE id = ?", (valor, filha["id"]))
        _resto(con, con.execute("SELECT * FROM titulos WHERE id = ?", (filha["id"],)).fetchone(), valor)
    else:
        _nova_conta(con, t, valor, t["id"])


def _voltar_parcelas(con, dev) -> None:
    """Devolve às parcelas o que a devolução tinha abatido (a parcela que sumiu é criada de novo, igual era)."""
    antes = json.loads(dev["parcelas_antes"] or "[]")
    if not antes and dev["abatido"] > 0.005:
        raise ErroNegocio("esta devolução foi feita antes de o programa guardar as parcelas: não dá para estornar sozinho. "
                          "Lance a conta de novo em Contas a receber")
    colunas = [r[1] for r in con.execute("PRAGMA table_info(titulos)")]
    criadas: set[int] = set()
    for t in antes:
        tirado, os_cheques = t.pop("_tirado"), t.pop("_cheques", [])
        atual = con.execute("SELECT * FROM titulos WHERE id = ?", (t["id"],)).fetchone()
        mesma = bool(atual and atual["id"] not in criadas and (atual["origem_id"], atual["parcela"]) == (t["origem_id"], t["parcela"]))
        if not mesma and t.get("titulo_origem_id"):  # era o resto de uma conta recebida em parte, e esse recebimento já foi estornado
            mae = con.execute("SELECT * FROM titulos WHERE tipo = 'receber' AND origem_id = ? AND parcela = ? AND parte = ? AND quitado = 0 "
                              "ORDER BY id = ? DESC, id LIMIT 1", (t["origem_id"], t["parcela"], t["parte"], t["titulo_origem_id"])).fetchone()
            if mae:
                atual, mesma = mae, True
            elif not con.execute("SELECT 1 FROM titulos WHERE id = ? AND COALESCE(forma_recebimento, '') <> 'cancelada'",
                                 (t["titulo_origem_id"],)).fetchone():  # presa a uma conta cancelada, sumiria ao desfazer o cancelamento
                t["titulo_origem_id"] = None
        if mesma:
            if atual["quitado"] and atual["forma_recebimento"] == "cancelada":  # o cancelamento perdoou só o que ela valia na hora
                _nova_conta(con, atual, tirado, None)
                continue
            con.execute("UPDATE titulos SET valor = ? WHERE id = ?", (round(atual["valor"] + tirado, 2), atual["id"]))
            if atual["quitado"]:
                _resto(con, atual, tirado)
            continue
        t["valor"] = tirado
        t["sac_id"] = None  # no Tecnobyte ela foi apagada junto: entra lá de novo (com o número antigo, ninguém a mandava e ela sumia)
        campos = [c for c in t if c in colunas and not (c == "id" and (atual or t["id"] is None))]  # número já usado por outra conta: ganha um novo
        nova = con.execute(f"INSERT INTO titulos ({', '.join(campos)}) VALUES ({', '.join('?' * len(campos))})", [t[c] for c in campos]).lastrowid
        criadas.add(nova)
        for cheque in os_cheques:  # o cheque que era desta parcela volta a baixá-la
            con.execute("UPDATE cheques SET titulo_id = ? WHERE id = ? AND titulo_id IS NULL AND situacao <> 'compensado' AND COALESCE(venda_id, ?) = ?",
                        (nova, cheque, t["origem_id"], t["origem_id"]))


def estornar(con, devolucao_id: int, caixa_id: int | None = None, usuario: str = "", cancelar: bool = False) -> dict:
    """`cancelar`: em vez de estornada fica “cancelada”, e dá para desfazer o cancelamento depois.
    Desfaz a devolução, como no original: o produto sai do estoque de novo e as parcelas voltam ao que eram.
    Se o dinheiro tinha saído de um caixa, entra como suprimento no caixa aberto informado."""
    dev = con.execute("SELECT * FROM devolucoes WHERE id = ?", (devolucao_id,)).fetchone()
    if dev is None:
        raise ErroNegocio(f"a devolução {devolucao_id} não existe")
    if dev["estornada"]:
        raise ErroNegocio(f"a devolução {devolucao_id} já foi {'cancelada' if dev['cancelada'] else 'estornada'}")
    if con.execute("SELECT estornada FROM vendas WHERE id = ?", (dev["venda_id"],)).fetchone()[0]:
        raise ErroNegocio("a venda desta devolução já foi estornada")
    if dev["movimento_id"] and not caixa_id:
        raise ErroNegocio(f"o dinheiro desta devolução ({reais(dev['a_devolver'])}) saiu de um caixa: abra o caixa para ele voltar")
    from opensac_core import caixa, configuracao
    livre = configuracao.obter(con, "venda_sem_estoque") == "1"
    try:
        for it in con.execute("SELECT i.produto_id, i.quantidade, p.descricao, p.estoque, p.servico FROM itens_devolucao i "
                              "JOIN produtos p ON p.id = i.produto_id WHERE i.devolucao_id = ?", (devolucao_id,)).fetchall():
            if it["estoque"] + 1e-9 < it["quantidade"] and not livre and not it["servico"]:
                raise ErroNegocio(f"{it['descricao']}: o estoque tem {num_txt(it['estoque'])} e a devolução tinha posto {num_txt(it['quantidade'])}. "
                                  "O produto devolvido já saiu de novo")
            con.execute("UPDATE produtos SET estoque = ROUND(estoque - ?, 6) WHERE id = ?", (it["quantidade"], it["produto_id"]))
        _voltar_parcelas(con, dev)
        if dev["movimento_id"]:
            caixa.movimentar(con, int(caixa_id), "suprimento", dev["a_devolver"],
                             f"{'Cancelamento' if cancelar else 'Estorno'} da devolução da venda {dev['venda_id']}", usuario, gravar=False)
        con.execute("UPDATE devolucoes SET estornada = 1, cancelada = ? WHERE id = ?", (int(cancelar), devolucao_id))
    except Exception:
        con.rollback()  # tudo ou nada
        raise
    con.commit()
    return {"id": devolucao_id, "venda_id": dev["venda_id"], "valor": dev["valor"], "entrou_no_caixa": bool(dev["movimento_id"])}


def desfazer_cancelamento(con, devolucao_id: int, caixa_id: int | None = None, usuario: str = "") -> dict:
    """A devolução cancelada volta a valer, como no original: o produto entra de novo no estoque e o valor sai das parcelas."""
    dev = con.execute("SELECT * FROM devolucoes WHERE id = ?", (devolucao_id,)).fetchone()
    if dev is None:
        raise ErroNegocio(f"a devolução {devolucao_id} não existe")
    if not dev["cancelada"]:
        raise ErroNegocio("só dá para desfazer o cancelamento de uma devolução cancelada")
    itens = [tuple(i) for i in con.execute("SELECT produto_id, quantidade FROM itens_devolucao WHERE devolucao_id = ?", (devolucao_id,))]
    return devolver(con, dev["venda_id"], itens, dev["motivo"], caixa_id=caixa_id, usuario=usuario, _refazer=devolucao_id)


# ---------- devolução guardada para concluir depois ----------
# Não mexe em estoque, contas nem caixa. Fica à parte da tabela devolucoes para nenhum relatório contar o que não aconteceu.

def _aberta(con, aberta_id: int):
    a = con.execute("SELECT * FROM devolucoes_abertas WHERE id = ? AND concluida = 0", (aberta_id,)).fetchone()
    if a is None:
        raise ErroNegocio(f"a devolução em aberto {aberta_id} não existe (já foi concluída ou excluída)")
    return a


def guardar(con, venda_id: int, itens: list[tuple[int, float]], motivo: str | None = None, usuario: str = "") -> dict:
    """Põe itens na devolução em aberto da venda (só há uma por venda; cria se não houver)."""
    _venda_que_devolve(con, venda_id)
    motivo = configuracao.conferir_texto(con, "devolucao_obs", motivo) or None
    atual = con.execute("SELECT id, itens, motivo FROM devolucoes_abertas WHERE venda_id = ? AND concluida = 0", (venda_id,)).fetchone()
    ja = json.loads(atual["itens"]) if atual else []
    novos = [(int(p), float(q)) for p, q in itens if float(q) > 0]
    if not novos:
        raise ErroNegocio("informe ao menos um produto e a quantidade a devolver")
    pedidas, _d = _conferir_itens(con, venda_id, [*ja, *novos])
    texto = json.dumps([[p, q] for p, q in pedidas.items()])
    with con:
        if atual:
            aid = atual["id"]
            con.execute("UPDATE devolucoes_abertas SET itens = ?, motivo = ? WHERE id = ?", (texto, motivo or atual["motivo"], aid))
        else:
            aid = con.execute("INSERT INTO devolucoes_abertas (venda_id, data, motivo, itens, usuario) VALUES (?,?,?,?,?)",
                              (venda_id, date.today().isoformat(), motivo, texto, usuario or None)).lastrowid
    return {"id": aid, "venda_id": venda_id, "itens": len(pedidas)}


def abertas(con) -> list[dict]:
    """Devoluções guardadas que ainda não foram concluídas, da mais nova para a mais velha."""
    saida = []
    for a in con.execute(
            "SELECT a.*, COALESCE(c.nome, '') cliente, COALESCE(vd.nome, '') vendedor FROM devolucoes_abertas a "
            "JOIN vendas v ON v.id = a.venda_id LEFT JOIN clientes c ON c.id = v.cliente_id "
            "LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE a.concluida = 0 ORDER BY a.id DESC").fetchall():
        da = {i["produto_id"]: i for i in itens_devolviveis(con, a["venda_id"])}
        itens = [{"produto_id": p, "codigo": da[p]["codigo"], "descricao": da[p]["descricao"], "quantidade": q,
                  "preco": da[p]["preco"], "total": arredondar(q * da[p]["preco"])} for p, q in json.loads(a["itens"]) if p in da]
        saida.append({k: a[k] for k in ("id", "venda_id", "data", "motivo", "usuario", "cliente", "vendedor")}
                     | {"itens": itens, "valor": round(sum(i["total"] for i in itens), 2)})
    return saida


def concluir_aberta(con, aberta_id: int, caixa_id: int | None = None, usuario: str = "") -> dict:
    a = _aberta(con, aberta_id)
    # como no original: fica com a data em que foi guardada, a não ser com “Atualizar a data ao concluir a devolução”
    data = None if configuracao.obter(con, "devolucao_atualizar_data") == "1" else a["data"]
    return devolver(con, a["venda_id"], json.loads(a["itens"]), a["motivo"], data, caixa_id=caixa_id, usuario=usuario, _aberta=aberta_id)


def excluir_aberta(con, aberta_id: int) -> int:
    """Descarta a devolução em aberto. Nada tinha mudado, então não há o que desfazer. Devolve o número da venda."""
    a = _aberta(con, aberta_id)
    with con:
        con.execute("UPDATE devolucoes_abertas SET concluida = 2 WHERE id = ?", (aberta_id,))
    return a["venda_id"]


def listar(con, texto: str = "", campo: str = "", de: str = "", ate: str = "", so: tuple[str, list] = ("", []), limite: int = 200) -> list[dict]:
    """Devoluções já feitas, da mais nova para a mais velha. `texto`: número ou cliente (ou `campo`: vendedor, produto, venda)."""
    if campo == "venda":
        onde, args = filtro_de_movimento("", "", de, ate, tabela="d", itens="itens_devolucao", ligacao="devolucao_id")
        if texto.strip():
            onde.append("d.venda_id = ?"); args.append(int(texto) if texto.strip().isdigit() else 0)
    else:
        onde, args = filtro_de_movimento(campo, texto, de, ate, tabela="d", itens="itens_devolucao", ligacao="devolucao_id", vendedor="vd.nome",
                                         pessoa="(c.nome LIKE ? ESCAPE '\\' OR c.nome_usual LIKE ? ESCAPE '\\')")
    if so[0]:
        onde.append(so[0]); args += so[1]
    return [dict(l) | {"situacao": "cancelada" if l["cancelada"] else "estornada" if l["estornada"] else "concluída"} for l in con.execute(
        "SELECT d.id, d.data, d.venda_id, d.valor, COALESCE(d.motivo, '') motivo, COALESCE(d.usuario, '') usuario, d.estornada, d.cancelada, "
        "COALESCE(c.nome, '') cliente, COALESCE(vd.nome, '') vendedor, (SELECT group_concat(p.descricao, ', ') FROM itens_devolucao i "
        "JOIN produtos p ON p.id = i.produto_id WHERE i.devolucao_id = d.id) itens FROM devolucoes d JOIN vendas v ON v.id = d.venda_id "
        f"LEFT JOIN clientes c ON c.id = v.cliente_id LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE {' AND '.join(onde or ['1=1'])} "
        "ORDER BY d.id DESC LIMIT ?", (*args, limite))]


def da_venda(con, venda_id: int) -> list[dict]:
    """Devoluções de uma venda (para mostrar na tela da venda): quando, quanto, de qual caixa e quais itens."""
    saida = []
    for d in con.execute("SELECT d.*, c.numero caixa_numero FROM devolucoes d LEFT JOIN caixas c ON c.id = d.caixa_id "
                         "WHERE d.venda_id = ? ORDER BY d.id", (venda_id,)):
        d = dict(d)
        d.pop("chave", None)
        d.pop("parcelas_antes", None)
        d["itens"] = [dict(i) for i in con.execute(
            "SELECT p.codigo, p.descricao, i.quantidade, i.preco_unitario FROM itens_devolucao i "
            "JOIN produtos p ON p.id = i.produto_id WHERE i.devolucao_id = ? ORDER BY i.id", (d["id"],))]
        saida.append(d)
    return saida
