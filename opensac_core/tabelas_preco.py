"""Tabelas de preço (atacado, varejo, convênio…): um ajuste em % sobre o preço do produto e preços fixos por produto.

Preço de um produto numa tabela = preço fixo dessa tabela, se houver; senão o preço normal × (1 + ajuste/100).
Se a tabela tem promoção valendo hoje para o produto, o preço dela entra no lugar (opensac_core/promocoes.py).
"""
from opensac_core.dinheiro import arredondar
from opensac_core.servicos import ErroNegocio


def _nome(nome) -> str:
    nome = " ".join(str(nome or "").split())
    if not nome:
        raise ErroNegocio("a tabela precisa de um nome")
    return nome


def _ajuste(valor) -> float:
    try:
        ajuste = float(valor or 0)
    except (TypeError, ValueError):
        raise ErroNegocio("ajuste inválido (use % — ex.: -10 para 10% mais barato)") from None
    if not -100 < ajuste <= 1000:
        raise ErroNegocio("ajuste fora do limite (entre -100% e 1000%)")
    return ajuste


def criar(con, nome, ajuste_pct=0) -> int:
    nome = _nome(nome)
    if con.execute("SELECT 1 FROM tabelas_preco WHERE nome = ? COLLATE NOCASE", (nome,)).fetchone():
        raise ErroNegocio(f"já existe a tabela '{nome}'")
    cur = con.execute("INSERT INTO tabelas_preco (nome, ajuste_pct) VALUES (?, ?)", (nome, _ajuste(ajuste_pct)))
    con.commit()
    return cur.lastrowid


def salvar(con, tabela_id: int, nome, ajuste_pct, ativo=True) -> None:
    obter_linha(con, tabela_id)
    nome = _nome(nome)
    if con.execute("SELECT 1 FROM tabelas_preco WHERE nome = ? COLLATE NOCASE AND id <> ?", (nome, tabela_id)).fetchone():
        raise ErroNegocio(f"já existe a tabela '{nome}'")
    con.execute("UPDATE tabelas_preco SET nome = ?, ajuste_pct = ?, ativo = ? WHERE id = ?",
                (nome, _ajuste(ajuste_pct), int(bool(ativo)), tabela_id))
    con.commit()


def obter_linha(con, tabela_id: int):
    t = con.execute("SELECT * FROM tabelas_preco WHERE id = ?", (tabela_id,)).fetchone()
    if t is None:
        raise ErroNegocio(f"a tabela de preço {tabela_id} não existe")
    return t


def listar(con, so_ativas: bool = False) -> list[dict]:
    onde = "WHERE ativo = 1" if so_ativas else ""
    return [dict(t) for t in con.execute(f"SELECT id, nome, ajuste_pct, ativo FROM tabelas_preco {onde} ORDER BY nome")]


def preco_sem_promocao(con, tabela_id: int, produto) -> float:
    """Preço de uma unidade do produto (linha de `produtos`) na tabela."""
    t = obter_linha(con, tabela_id)
    fixo = con.execute("SELECT preco FROM precos_tabela WHERE tabela_id = ? AND produto_id = ?",
                       (tabela_id, produto["id"])).fetchone()
    return fixo["preco"] if fixo else arredondar(produto["preco"] * (1 + t["ajuste_pct"] / 100), 2)


def preco_unitario(con, tabela_id: int, produto) -> float:
    """O preço da tabela com a promoção que vale hoje nela (cada tabela tem as suas, como no original)."""
    from opensac_core import promocoes
    return promocoes.na_tabela(preco_sem_promocao(con, tabela_id, produto),
                               promocoes.coeficientes(con, tabela_id, produto_id=produto["id"]).get(produto["id"]))


def obter(con, tabela_id: int) -> dict:
    """A tabela com o preço de cada produto ativo: base, fixo (se houver) e o que valerá na venda."""
    t = dict(obter_linha(con, tabela_id))
    fixos = {l["produto_id"]: l["preco"] for l in con.execute(
        "SELECT produto_id, preco FROM precos_tabela WHERE tabela_id = ?", (tabela_id,))}
    from opensac_core import promocoes
    em_promocao = promocoes.coeficientes(con, tabela_id)
    t["produtos"], fator = [], 1 + t["ajuste_pct"] / 100  # mesma conta de preco_unitario, sem consultar o banco produto a produto
    for p in con.execute("SELECT * FROM produtos WHERE ativo = 1 ORDER BY descricao"):
        preco = fixos[p["id"]] if p["id"] in fixos else arredondar(p["preco"] * fator, 2)
        t["produtos"].append({"produto_id": p["id"], "codigo": p["codigo"], "descricao": p["descricao"], "base": p["preco"],
                              "fixo": fixos.get(p["id"]),
                              "preco": promocoes.na_tabela(preco, em_promocao.get(p["id"]))})
    return t


def definir_precos(con, tabela_id: int, precos: dict) -> int:
    """precos: {produto_id: preço}; preço vazio/None volta a seguir o ajuste em %. Devolve quantos mudaram."""
    obter_linha(con, tabela_id)
    n = 0
    for produto_id, preco in precos.items():
        if con.execute("SELECT 1 FROM produtos WHERE id = ?", (int(produto_id),)).fetchone() is None:
            raise ErroNegocio(f"produto {produto_id} não existe")
        if preco in (None, ""):
            n += con.execute("DELETE FROM precos_tabela WHERE tabela_id = ? AND produto_id = ?", (tabela_id, int(produto_id))).rowcount
            continue
        if float(preco) < 0:
            raise ErroNegocio("preço não pode ser negativo")
        con.execute("INSERT INTO precos_tabela (tabela_id, produto_id, preco) VALUES (?, ?, ?) "
                    "ON CONFLICT(tabela_id, produto_id) DO UPDATE SET preco = excluded.preco",
                    (tabela_id, int(produto_id), round(float(preco), 2)))
        n += 1
    con.commit()
    return n


def excluir(con, tabela_id: int) -> None:
    obter_linha(con, tabela_id)
    usos = con.execute("SELECT COUNT(*) FROM vendas WHERE tabela_preco_id = ?", (tabela_id,)).fetchone()[0]
    if usos:
        raise ErroNegocio(f"a tabela foi usada em {usos} venda(s): marque como inativa em vez de excluir")
    con.execute("DELETE FROM precos_tabela WHERE tabela_id = ?", (tabela_id,))
    con.execute("DELETE FROM promocoes WHERE tabela_id = ?", (tabela_id,))
    con.execute("DELETE FROM tabelas_preco WHERE id = ?", (tabela_id,))
    con.commit()
