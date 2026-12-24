"""Promoções de um produto, como no original: quantas quiser, uma por tabela de preço e período, sem dois períodos por cima do outro.

Cada promoção é um coeficiente sobre o preço do produto naquela tabela. `tabela_id` vazio = preço normal (e a tabela principal, a
"PADRÃO" do original). As colunas `preco_promocao`/`promocao_inicio`/`promocao_fim` de `produtos` são o espelho da promoção do preço
normal que vale hoje (ou da próxima, ou da última que acabou): telas, relatórios e o app leem dali."""
from __future__ import annotations

from datetime import date

from opensac_core.dinheiro import arredondar
from opensac_core.servicos import ErroNegocio

NORMAL = "Preço normal"
_ABERTO = ("0000-00-00", "9999-99-99")


def _hoje(hoje: str | None = None) -> str:
    return hoje or date.today().isoformat()


def situacao(inicio, fim, hoje: str) -> str:
    return "futura" if hoje < (inicio or _ABERTO[0]) else "vencida" if hoje > (fim or _ABERTO[1]) else "vigente"


def principal(con) -> int | None:
    """A tabela que é o próprio preço normal (sem ajuste): a promoção dela é a do preço normal."""
    return con.execute("SELECT MIN(id) FROM tabelas_preco WHERE ativo = 1 AND ajuste_pct = 0").fetchone()[0]


def _tabela(con, tabela_id) -> int | None:
    if tabela_id in (None, "", 0, "0"):
        return None
    tabela_id = int(tabela_id)
    if tabela_id == principal(con):
        return None
    if con.execute("SELECT 1 FROM tabelas_preco WHERE id = ?", (tabela_id,)).fetchone() is None:
        raise ErroNegocio(f"a tabela de preço {tabela_id} não existe")
    return tabela_id


def _da_vez(promos: list, hoje: str):
    """Das promoções do preço normal, a que aparece na ficha: a que vale hoje; senão a próxima; senão a última."""
    ordem = {"vigente": 0, "futura": 1, "vencida": 2}
    por = {k: [p for p in promos if situacao(p["inicio"], p["fim"], hoje) == k] for k in ordem}
    if por["vigente"]:
        return por["vigente"][0]
    if por["futura"]:
        return min(por["futura"], key=lambda p: p["inicio"])
    return max(por["vencida"], key=lambda p: p["fim"], default=None)


def espelhar(con, produto_ids=None, hoje: str | None = None) -> None:
    """Põe na ficha do produto a promoção do preço normal da vez. Não confirma a gravação: quem chama confirma."""
    hoje = _hoje(hoje)
    so = "" if produto_ids is None else f" AND p.id IN ({','.join(str(int(i)) for i in produto_ids) or 'NULL'})"
    # promoção gravada só na ficha (banco de versão anterior): entra na lista
    con.execute("INSERT INTO promocoes (produto_id, coeficiente, inicio, fim) SELECT p.id, p.preco_promocao / p.preco, NULLIF(p.promocao_inicio, ''), "
                "NULLIF(p.promocao_fim, '') FROM produtos p WHERE p.preco_promocao > 0 AND p.preco > 0 "
                f"AND NOT EXISTS (SELECT 1 FROM promocoes x WHERE x.produto_id = p.id AND x.tabela_id IS NULL){so}")
    por_produto: dict[int, list] = {}
    fichas = {}
    for r in con.execute("SELECT x.*, p.preco, p.preco_promocao, p.promocao_inicio, p.promocao_fim FROM promocoes x JOIN produtos p ON p.id = x.produto_id "
                         f"WHERE x.tabela_id IS NULL{so} ORDER BY x.id"):
        por_produto.setdefault(r["produto_id"], []).append(r)
        fichas[r["produto_id"]] = r
    novas = []
    for pid, promos in por_produto.items():
        r, vez = fichas[pid], _da_vez(promos, hoje)
        novo = (arredondar(r["preco"] * vez["coeficiente"], 2), vez["inicio"], vez["fim"])
        if novo != (r["preco_promocao"], r["promocao_inicio"], r["promocao_fim"]):
            novas.append((*novo, pid))
    con.executemany("UPDATE produtos SET preco_promocao = ?, promocao_inicio = ?, promocao_fim = ? WHERE id = ?", novas)
    con.execute("UPDATE produtos AS p SET preco_promocao = 0, promocao_inicio = NULL, promocao_fim = NULL WHERE preco_promocao > 0 "
                f"AND NOT EXISTS (SELECT 1 FROM promocoes x WHERE x.produto_id = p.id AND x.tabela_id IS NULL){so}")


# ---------- preço ----------

def coeficientes(con, tabela_id: int, hoje: str | None = None, produto_id: int | None = None) -> dict[int, float]:
    """{produto: coeficiente} das promoções que valem hoje na tabela de preço."""
    hoje, principal_ = _hoje(hoje), tabela_id == principal(con)
    onde, args = ("tabela_id IS NULL", []) if principal_ else ("tabela_id = ?", [tabela_id])
    if produto_id is not None:
        onde, args = onde + " AND produto_id = ?", [*args, produto_id]
    return dict(con.execute(f"SELECT produto_id, coeficiente FROM promocoes WHERE {onde} AND COALESCE(inicio, '') <= ? "
                            "AND COALESCE(NULLIF(fim, ''), '9999') >= ? ORDER BY id DESC", (*args, hoje, hoje)).fetchall())


def na_tabela(preco: float, coeficiente: float | None) -> float:
    """Preço da tabela com a promoção dela; como no original, a promoção só vale se for menor."""
    return arredondar(preco * coeficiente, 2) if coeficiente and 0 < coeficiente < 1 else preco


# ---------- cadastro ----------

def _periodo(inicio: str, fim: str) -> None:
    try:
        if date.fromisoformat(fim) < date.fromisoformat(inicio):
            raise ErroNegocio("a promoção não pode terminar antes de começar")
    except (ValueError, TypeError):
        raise ErroNegocio("datas da promoção inválidas (use aaaa-mm-dd)") from None


def _sobrepostas(con, produto_id: int, tabela_id, inicio, fim, fora: int | None = None) -> list:
    return con.execute("SELECT * FROM promocoes WHERE produto_id = ? AND tabela_id IS ? AND id <> ? AND COALESCE(NULLIF(fim, ''), '9999') >= ? "
                       "AND COALESCE(inicio, '') <= ?", (produto_id, tabela_id, fora or 0, inicio or "", fim or "9999")).fetchall()


def _br(iso) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else "…"


def _recusar_sobreposta(con, produto_id, tabela_id, inicio, fim, fora=None) -> None:
    if outras := _sobrepostas(con, produto_id, tabela_id, inicio, fim, fora):
        o = outras[0]
        raise ErroNegocio(f"este produto já tem promoção nesta tabela de {_br(o['inicio'])} a {_br(o['fim'])}: altere aquela ou use outras datas")


def salvar(con, produto_id: int, inicio: str, fim: str, preco=None, desconto=None, tabela_id=None, promocao_id=None) -> dict:
    """Cria (ou altera a `promocao_id`) promoção do produto. Informe o preço promocional OU o desconto %; o outro é calculado."""
    from opensac_core import tabelas_preco
    produto = con.execute("SELECT * FROM produtos WHERE id = ?", (int(produto_id),)).fetchone()
    if produto is None:
        raise ErroNegocio("produto não encontrado")
    tabela_id = _tabela(con, tabela_id)
    normal = float(tabelas_preco.preco_sem_promocao(con, tabela_id, produto) if tabela_id else produto["preco"] or 0)
    if normal <= 0:
        raise ErroNegocio("o produto está sem preço de venda: não dá para calcular a promoção")
    if preco is None:
        if desconto is None or not 0 < float(desconto) < 100:
            raise ErroNegocio("o desconto da promoção precisa estar entre 0 e 100%")
        preco = arredondar(normal * (1 - float(desconto) / 100), 2)
    preco = round(float(preco), 2)
    if not 0 < preco < normal:
        raise ErroNegocio("o preço da promoção precisa ser maior que zero e menor que o preço normal")
    _periodo(inicio, fim)
    espelhar(con, [produto["id"]])
    antiga = None
    if promocao_id:
        antiga = con.execute("SELECT * FROM promocoes WHERE id = ? AND produto_id = ?", (int(promocao_id), produto["id"])).fetchone()
        if antiga is None:
            raise ErroNegocio("esta promoção não existe mais: atualize a lista")
    _recusar_sobreposta(con, produto["id"], tabela_id, inicio, fim, promocao_id and int(promocao_id))
    dados = (tabela_id, preco / normal, inicio, fim)
    if antiga:
        con.execute("UPDATE promocoes SET tabela_id = ?, coeficiente = ?, inicio = ?, fim = ? WHERE id = ?", (*dados, antiga["id"]))
        numero = antiga["id"]
    else:
        numero = con.execute("INSERT INTO promocoes (tabela_id, coeficiente, inicio, fim, produto_id) VALUES (?,?,?,?,?)", (*dados, produto["id"])).lastrowid
    espelhar(con, [produto["id"]])
    con.commit()
    return {"id": numero, "preco": normal, "preco_promocao": preco, "desconto": arredondar((1 - preco / normal) * 100, 2)}


def aplicar(con, produto_ids: list[int], desconto_pct: float, inicio: str, fim: str, tabela_id=None) -> int:
    """A mesma promoção em vários produtos. As que caem no mesmo período e tabela são trocadas; as de outros períodos ficam."""
    if not 0 < desconto_pct < 100:
        raise ErroNegocio("o desconto da promoção precisa estar entre 0 e 100%")
    _periodo(inicio, fim)
    tabela_id = _tabela(con, tabela_id)
    espelhar(con, produto_ids)
    for pid in produto_ids:
        for velha in _sobrepostas(con, pid, tabela_id, inicio, fim):
            con.execute("DELETE FROM promocoes WHERE id = ?", (velha["id"],))
    con.executemany("INSERT INTO promocoes (produto_id, tabela_id, coeficiente, inicio, fim) VALUES (?,?,?,?,?)",
                    [(pid, tabela_id, 1 - float(desconto_pct) / 100, inicio, fim) for pid in produto_ids])
    espelhar(con, produto_ids)
    con.commit()
    return len(produto_ids)


def encerrar(con, produto_ids: list[int] | None = None, tabela_id=None, promocao_ids=None) -> int:
    """Apaga as promoções marcadas, ou todas as dos produtos (com `tabela_id`, só as daquela tabela; 0 = preço normal)."""
    if promocao_ids:
        marcas = ",".join(str(int(i)) for i in promocao_ids)
        produto_ids = [r[0] for r in con.execute(f"SELECT DISTINCT produto_id FROM promocoes WHERE id IN ({marcas})")]
        n = con.execute(f"DELETE FROM promocoes WHERE id IN ({marcas})").rowcount
    else:
        espelhar(con, produto_ids)
        onde, args = "", []
        if tabela_id not in (None, ""):
            onde, args = " AND tabela_id IS ?", [_tabela(con, tabela_id)]
        n = con.execute(f"DELETE FROM promocoes WHERE produto_id IN ({','.join(str(int(i)) for i in produto_ids or ()) or 'NULL'}){onde}", args).rowcount
    # tira da ficha antes: senão a promoção apagada voltaria para a lista
    con.execute("UPDATE produtos SET preco_promocao = 0, promocao_inicio = NULL, promocao_fim = NULL WHERE preco_promocao > 0 "
                f"AND id IN ({','.join(str(int(i)) for i in produto_ids or ()) or 'NULL'}) "
                "AND NOT EXISTS (SELECT 1 FROM promocoes x WHERE x.produto_id = produtos.id AND x.tabela_id IS NULL)")
    espelhar(con, produto_ids)
    con.commit()
    return n


def encerrar_vencidas(con, hoje: str | None = None) -> int:
    hoje = _hoje(hoje)
    espelhar(con, hoje=hoje)
    vencidas = [r[0] for r in con.execute("SELECT id FROM promocoes WHERE NULLIF(fim, '') < ?", (hoje,))]
    return encerrar(con, promocao_ids=vencidas) if vencidas else 0


def da_ficha(con, produto_id: int, antes, novos: dict) -> None:
    """A ficha do produto mostra uma promoção (a da vez): o que a pessoa mudou ali vale para essa. Não confirma a gravação."""
    campos = ("preco_promocao", "promocao_inicio", "promocao_fim")
    if not {"preco", *campos} & novos.keys():
        return
    p = con.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    promos = con.execute("SELECT * FROM promocoes WHERE produto_id = ? AND tabela_id IS NULL ORDER BY id", (produto_id,)).fetchall()
    vez = _da_vez(promos, _hoje())
    if set(campos) & novos.keys():
        valor, ini, fim = p["preco_promocao"] or 0, p["promocao_inicio"] or None, p["promocao_fim"] or None
        if vez and not valor:
            con.execute("DELETE FROM promocoes WHERE id = ?", (vez["id"],))
        elif valor and p["preco"] > 0 and (vez is None or antes is None or any(p[c] != antes[c] for c in (*campos, "preco"))):
            _recusar_sobreposta(con, produto_id, None, ini, fim, vez and vez["id"])
            if vez:
                con.execute("UPDATE promocoes SET coeficiente = ?, inicio = ?, fim = ? WHERE id = ?", (valor / p["preco"], ini, fim, vez["id"]))
            else:
                con.execute("INSERT INTO promocoes (produto_id, coeficiente, inicio, fim) VALUES (?,?,?,?)", (produto_id, valor / p["preco"], ini, fim))
    espelhar(con, [produto_id])


def listar(con, hoje: str | None = None, produto_id: int | None = None) -> list[dict]:
    """Uma linha por promoção: `id` é o produto e `promocao_id` a promoção; o preço é o do produto naquela tabela."""
    from opensac_core import tabelas_preco
    hoje = _hoje(hoje)
    padrao = con.execute("SELECT nome FROM tabelas_preco WHERE id = ?", (principal(con) or 0,)).fetchone()
    saida, onde = [], "" if produto_id is None else f"WHERE p.id = {int(produto_id)}"
    for r in con.execute("SELECT p.id, p.codigo, p.descricao, p.grupo, p.fabricante, p.preco, x.id promocao_id, x.tabela_id, t.nome tabela, x.coeficiente, "
                         "x.inicio promocao_inicio, x.fim promocao_fim FROM promocoes x JOIN produtos p ON p.id = x.produto_id "
                         f"LEFT JOIN tabelas_preco t ON t.id = x.tabela_id {onde} ORDER BY x.fim, p.descricao, x.id").fetchall():
        d = dict(r)
        if d["tabela_id"]:
            d["preco"] = tabelas_preco.preco_sem_promocao(con, d["tabela_id"], d)
        d["tabela"] = d["tabela"] or (padrao[0] if padrao else NORMAL)
        coef = d.pop("coeficiente")
        d["preco_promocao"], d["desconto"] = arredondar(d["preco"] * coef, 2), arredondar((1 - coef) * 100, 2)
        d["situacao"] = situacao(d["promocao_inicio"], d["promocao_fim"], hoje)
        saida.append(d)
    return saida
