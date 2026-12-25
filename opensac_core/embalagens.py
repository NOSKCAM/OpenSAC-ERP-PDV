"""Embalagens de um produto (fardo, caixa, saco): o estoque fica sempre na menor unidade.

Fardo de 6 UN: vender 1 fardo baixa 6 do estoque; entrar 3 fardos soma 18. Saco de 60 KG: o estoque é em KG.
"""
from opensac_core.dinheiro import num_txt
from opensac_core.servicos import ErroNegocio

MAX_EMBALAGENS = 1000  # só trava engano (o original não tem limite)


def _produto(con, produto_id: int):
    p = con.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if p is None:
        raise ErroNegocio(f"o produto {produto_id} não existe")
    return p


def listar(con, produto_id: int) -> list[dict]:
    return [dict(l) for l in con.execute(
        "SELECT nome, fator, preco FROM embalagens WHERE produto_id = ? ORDER BY fator, id", (produto_id,))]


def salvar(con, produto_id: int, embalagens: list[dict], venda_padrao: str | None = None) -> None:
    """Troca a lista de embalagens do produto e define como ele aparece por padrão na venda."""
    produto = _produto(con, produto_id)
    base = (produto["unidade"] or "UN").upper()
    if len(embalagens) > MAX_EMBALAGENS:
        raise ErroNegocio(f"no máximo {MAX_EMBALAGENS} embalagens por produto")
    limpas, vistos = [], {base}
    for e in embalagens:
        nome = " ".join(str(e.get("nome") or "").split()).upper()[:10]
        try:
            fator, preco = float(e.get("fator") or 0), float(e.get("preco") or 0)
        except (TypeError, ValueError):
            raise ErroNegocio("quantidade e preço da embalagem precisam ser números") from None
        if not nome:
            raise ErroNegocio("toda embalagem precisa de um nome (ex.: FARDO, CX, SACO)")
        if nome in vistos:
            raise ErroNegocio(f"embalagem repetida ou igual à unidade do produto: {nome}")
        if fator <= 0:
            raise ErroNegocio(f"{nome}: informe quantas {base} tem a embalagem")
        if preco < 0:
            raise ErroNegocio(f"{nome}: o preço não pode ser negativo")
        vistos.add(nome)
        limpas.append((nome, fator, round(preco, 2)))
    padrao = (venda_padrao or "").strip().upper() or None
    if padrao and padrao != base and padrao not in vistos:
        raise ErroNegocio(f"a venda padrão '{padrao}' não é uma embalagem deste produto")
    with con:
        con.execute("DELETE FROM embalagens WHERE produto_id = ?", (produto_id,))
        con.executemany("INSERT INTO embalagens (produto_id, nome, fator, preco) VALUES (?, ?, ?, ?)",
                        [(produto_id, *l) for l in limpas])
        con.execute("UPDATE produtos SET venda_padrao = ? WHERE id = ?", (None if padrao == base else padrao, produto_id))


def achar(con, produto_id: int, nome: str | None):
    """Embalagem pelo nome, ou None para a unidade-base. Nome desconhecido é erro."""
    if not nome or nome.upper() == (_produto(con, produto_id)["unidade"] or "UN").upper():
        return None
    e = con.execute("SELECT nome, fator, preco FROM embalagens WHERE produto_id = ? AND nome = ?",
                    (produto_id, nome.upper())).fetchone()
    if e is None:
        raise ErroNegocio(f"o produto {produto_id} não tem a embalagem '{nome}'")
    return e


def entrada(con, produto_id: int, embalagem: str | None, quantidade: float, usuario: str = "") -> dict:
    """Soma ao estoque: 3 fardos de 6 → +18 unidades. Devolve o que entrou e o novo estoque."""
    if quantidade <= 0:
        raise ErroNegocio("a quantidade deve ser maior que zero")
    e = achar(con, produto_id, embalagem)
    em_unidades = round(quantidade * (e["fator"] if e else 1), 6)
    from opensac_core.relatorios_produtos import registrar_ajuste
    antes = _produto(con, produto_id)["estoque"]
    with con:
        con.execute("UPDATE produtos SET estoque = ROUND(estoque + ?, 6) WHERE id = ?", (em_unidades, produto_id))
        registrar_ajuste(con, produto_id, antes, antes + em_unidades, usuario,
                         f"entrada de {num_txt(quantidade)} {e['nome'] if e else 'un.'}")
    return {"entrou": em_unidades, "estoque": con.execute("SELECT estoque FROM produtos WHERE id = ?",
                                                          (produto_id,)).fetchone()[0]}
