"""Inventário de estoque: tira uma "foto" do estoque, o usuário conta as prateleiras e o sistema ajusta.

O estoque só muda ao concluir. Como vendas podem acontecer durante a contagem, o ajuste respeita o que
saiu/entrou depois da foto: novo estoque = contado + (estoque atual − esperado na foto).
"""
from datetime import date, datetime

from opensac_core import configuracao
from opensac_core.dinheiro import num_txt
from opensac_core.servicos import ErroNegocio


def abrir(con, descricao: str, grupo: str | None = None, fabricante: str | None = None) -> int:
    descricao = " ".join(str(descricao or "").split()) or f"Inventário de {date.today().strftime('%d/%m/%Y')}"
    descricao = configuracao.conferir_texto(con, "inventario_obs", descricao)
    onde, args = ["ativo = 1"], []
    if grupo:
        onde.append("grupo = ?")
        args.append(grupo)
    if fabricante:
        onde.append("fabricante = ?")
        args.append(fabricante)
    repetido = con.execute(  # como no original: pode haver dois abertos, desde que nenhum produto esteja nos dois
        "SELECT i.descricao, p.descricao produto FROM itens_inventario t JOIN inventarios i ON i.id = t.inventario_id "
        f"JOIN produtos p ON p.id = t.produto_id WHERE i.situacao = 'aberto' AND t.produto_id IN "
        f"(SELECT id FROM produtos WHERE {' AND '.join(onde)}) LIMIT 1", args).fetchone()
    if repetido:
        raise ErroNegocio(f"{repetido['produto']} já está no inventário aberto “{repetido['descricao']}”: conclua ou cancele ele antes")
    cur = con.execute("INSERT INTO inventarios (data, descricao) VALUES (?, ?)", (date.today().isoformat(), descricao))
    inv = cur.lastrowid
    n = con.execute("INSERT INTO itens_inventario (inventario_id, produto_id, esperado) "
                    f"SELECT ?, id, estoque FROM produtos WHERE {' AND '.join(onde)}", (inv, *args)).rowcount
    if n == 0:
        con.rollback()
        raise ErroNegocio("nenhum produto ativo nesse filtro")
    con.commit()
    return inv


def _aberto(con, inv: int) -> dict:
    r = con.execute("SELECT * FROM inventarios WHERE id = ?", (inv,)).fetchone()
    if r is None:
        raise ErroNegocio(f"o inventário {inv} não existe")
    return dict(r)


def listar(con) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT i.*, (SELECT COUNT(*) FROM itens_inventario t WHERE t.inventario_id = i.id) AS itens, "
        "(SELECT COUNT(*) FROM itens_inventario t WHERE t.inventario_id = i.id AND t.contado IS NOT NULL) AS contados "
        "FROM inventarios i ORDER BY i.id DESC")]


def itens(con, inv: int, so_diferencas: bool = False, busca: str = "", limite: int = 2000) -> dict:
    cab = _aberto(con, inv)
    onde, args = ["t.inventario_id = ?"], [inv]
    if so_diferencas:
        onde.append("t.contado IS NOT NULL AND t.contado <> t.esperado")
    if busca.strip():
        onde.append("(p.descricao LIKE ? OR p.codigo LIKE ? OR p.codigo_barras = ?)")
        args += [f"%{busca.strip()}%", f"%{busca.strip()}%", busca.strip()]
    sql = (f"FROM itens_inventario t JOIN produtos p ON p.id = t.produto_id WHERE {' AND '.join(onde)}")
    total = con.execute(f"SELECT COUNT(*) {sql}", args).fetchone()[0]
    linhas = [dict(r) for r in con.execute(
        f"SELECT t.produto_id, p.codigo, p.descricao, p.unidade, t.esperado, t.contado {sql} ORDER BY p.descricao LIMIT ?",
        (*args, limite))]
    return {**cab, "total_linhas": total, "linhas": linhas}


def contar(con, inv: int, produto_id: int, contado: float | None, somar: bool = False) -> float | None:
    """Anota a contagem (ou soma à contagem anterior, para leitor de código de barras). None limpa a contagem."""
    if _aberto(con, inv)["situacao"] != "aberto":
        raise ErroNegocio("este inventário já foi encerrado")
    if contado is not None and contado < 0:
        raise ErroNegocio("a quantidade contada não pode ser negativa")
    atual = con.execute("SELECT contado FROM itens_inventario WHERE inventario_id = ? AND produto_id = ?",
                        (inv, produto_id)).fetchone()
    if atual is None:
        raise ErroNegocio("esse produto não faz parte deste inventário")
    novo = (atual[0] or 0) + contado if somar and contado is not None else contado
    con.execute("UPDATE itens_inventario SET contado = ? WHERE inventario_id = ? AND produto_id = ?", (novo, inv, produto_id))
    con.commit()
    return novo


def _conferir_mais_recente(con, inv: int, desde: str) -> None:
    """Como no original: não estorna se um produto dele está em outro inventário concluído depois."""
    r = con.execute("SELECT i.descricao, i.concluido_em FROM itens_inventario t JOIN inventarios i ON i.id = t.inventario_id "
                    "WHERE i.situacao = 'concluido' AND i.id <> ? AND i.concluido_em > ? AND t.ajuste IS NOT NULL AND t.produto_id IN "
                    "(SELECT produto_id FROM itens_inventario WHERE inventario_id = ?) ORDER BY i.concluido_em DESC LIMIT 1",
                    (inv, desde, inv)).fetchone()
    if r:
        quando = datetime.fromisoformat(r["concluido_em"]).strftime("%d/%m/%Y %H:%M")
        raise ErroNegocio(f"há um inventário mais recente com os mesmos produtos: “{r['descricao']}”, concluído em {quando}")


def estornar(con, inv: int) -> dict:
    """Desfaz a conclusão: tira do estoque só o que o inventário tinha mudado (as vendas de depois ficam) e ele volta a abrir."""
    cab = _aberto(con, inv)
    if cab["situacao"] != "concluido":
        raise ErroNegocio("só dá para estornar inventário concluído")
    if not cab["concluido_em"]:
        raise ErroNegocio("este inventário foi concluído numa versão antiga, que não guardava o ajuste: não dá para estornar")
    _conferir_mais_recente(con, inv, cab["concluido_em"])
    if con.execute("SELECT 1 FROM itens_inventario t JOIN inventarios i ON i.id = t.inventario_id WHERE i.situacao = 'aberto' "
                   "AND t.produto_id IN (SELECT produto_id FROM itens_inventario WHERE inventario_id = ?)", (inv,)).fetchone():
        raise ErroNegocio("há outro inventário aberto com os mesmos produtos: conclua ou cancele ele antes")
    from opensac_core.relatorios_produtos import registrar_ajuste
    voltaram = 0
    for r in con.execute("SELECT t.produto_id, t.ajuste, p.estoque, p.descricao FROM itens_inventario t JOIN produtos p "
                         "ON p.id = t.produto_id WHERE t.inventario_id = ? AND COALESCE(t.ajuste, 0) <> 0", (inv,)).fetchall():
        novo = round(r["estoque"] - r["ajuste"], 4)
        if novo < 0 <= r["estoque"]:
            con.rollback()
            raise ErroNegocio(f"{r['descricao']}: o estoque ficaria negativo ({num_txt(novo)}), porque já saiu mercadoria depois do inventário")
        con.execute("UPDATE produtos SET estoque = ? WHERE id = ?", (novo, r["produto_id"]))
        registrar_ajuste(con, r["produto_id"], r["estoque"], novo, "", f"estorno do inventário {inv}")
        voltaram += 1
    # a foto passa a ser o estoque de agora: ao concluir de novo, a conta parte do lugar certo
    con.execute("UPDATE itens_inventario SET ajuste = NULL, contado = CASE WHEN contado IS NULL THEN NULL ELSE "
                "contado + (SELECT estoque FROM produtos p WHERE p.id = produto_id) - esperado END WHERE inventario_id = ?", (inv,))
    con.execute("UPDATE itens_inventario SET contado = MAX(contado, 0), esperado = (SELECT estoque FROM produtos p WHERE p.id = produto_id) "
                "WHERE inventario_id = ?", (inv,))
    con.execute("UPDATE inventarios SET situacao = 'aberto', concluido_em = NULL, resumo = NULL WHERE id = ?", (inv,))
    con.commit()
    return {"produtos": voltaram}


def concluir(con, inv: int, zerar_nao_contados: bool = False) -> dict:
    cab = _aberto(con, inv)
    if cab["situacao"] != "aberto":
        raise ErroNegocio("este inventário já foi encerrado")
    if not zerar_nao_contados and not con.execute("SELECT 1 FROM itens_inventario WHERE inventario_id = ? AND contado IS NOT NULL LIMIT 1",
                                                  (inv,)).fetchone():
        raise ErroNegocio("nenhum produto foi contado ainda: conte ao menos um antes de concluir")
    ajustados = sobras = faltas = 0
    for r in con.execute("SELECT t.produto_id, t.esperado, t.contado, p.estoque FROM itens_inventario t "
                         "JOIN produtos p ON p.id = t.produto_id WHERE t.inventario_id = ?", (inv,)).fetchall():
        contado = r["contado"] if r["contado"] is not None else (0.0 if zerar_nao_contados else None)
        if contado is None:
            continue
        novo = max(0.0, round(contado + (r["estoque"] - r["esperado"]), 4))
        con.execute("UPDATE itens_inventario SET ajuste = ? WHERE inventario_id = ? AND produto_id = ?",
                    (round(novo - r["estoque"], 4), inv, r["produto_id"]))
        if novo == r["estoque"]:
            continue
        con.execute("UPDATE produtos SET estoque = ? WHERE id = ?", (novo, r["produto_id"]))
        from opensac_core.relatorios_produtos import registrar_ajuste
        registrar_ajuste(con, r["produto_id"], r["estoque"], novo, "", f"inventário {inv}")
        ajustados += 1
        sobras += novo > r["estoque"]
        faltas += novo < r["estoque"]
    resumo = f"{ajustados} produto(s) ajustado(s): {sobras} com sobra, {faltas} com falta"
    con.execute("UPDATE inventarios SET situacao = 'concluido', resumo = ?, concluido_em = ? WHERE id = ?",
                (resumo, datetime.now().isoformat(timespec="microseconds"), inv))
    con.commit()
    return {"ajustados": ajustados, "sobras": sobras, "faltas": faltas, "resumo": resumo}


def cancelar(con, inv: int) -> None:
    if _aberto(con, inv)["situacao"] != "aberto":
        raise ErroNegocio("este inventário já foi encerrado")
    con.execute("UPDATE inventarios SET situacao = 'cancelado' WHERE id = ?", (inv,))
    con.commit()
