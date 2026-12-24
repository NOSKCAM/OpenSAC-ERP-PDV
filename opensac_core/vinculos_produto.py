"""Produtos vinculados ao vendedor, como no original: um produto pode ter vários vendedores e um vendedor, vários produtos.

O usuário ligado a um vendedor, sem a permissão “Ver também os produtos não vinculados a ele”, só acha e só vende os
produtos vinculados a esse vendedor. Desbloqueio (desligado): produto sem nenhum vendedor vinculado aparece para todos."""
from opensac_core import configuracao, seguranca, usuarios
from opensac_core.servicos import ErroNegocio

PERMISSAO = "produtos:ver-nao-vinculados"


def do_vendedor(con, vendedor_id: int) -> list[int]:
    return [l[0] for l in con.execute("SELECT produto_id FROM produto_vendedores WHERE vendedor_id = ? ORDER BY produto_id", (vendedor_id,))]


def alterar(con, vendedor_id: int, vincular=(), desvincular=()) -> dict:
    """Liga e desliga produtos de um vendedor de uma vez. Repetir um vínculo que já existe não faz nada."""
    if con.execute("SELECT 1 FROM vendedores WHERE id = ?", (vendedor_id,)).fetchone() is None:
        raise ErroNegocio(f"o vendedor {vendedor_id} não está cadastrado")
    with con:
        novos = sum(con.execute("INSERT OR IGNORE INTO produto_vendedores (produto_id, vendedor_id) SELECT id, ? FROM produtos "
                                "WHERE id = ? AND ativo = 1", (vendedor_id, int(p))).rowcount for p in vincular)
        saem = sum(con.execute("DELETE FROM produto_vendedores WHERE vendedor_id = ? AND produto_id = ?",
                               (vendedor_id, int(p))).rowcount for p in desvincular)
    return {"vinculados": novos, "desvinculados": saem}


def vendedor_restrito(con, login: str, permissoes) -> int | None:
    """O vendedor deste usuário, se ele só pode ver os produtos vinculados; None = vê todos."""
    return None if seguranca.pode(permissoes, PERMISSAO) else usuarios.vendedor_do_login(con, login)


def visiveis(con, vendedor_id: int) -> set[int]:
    ids = set(do_vendedor(con, vendedor_id))
    if configuracao.obter(con, "produto_sem_vinculo_para_todos") == "1":
        ids |= {l[0] for l in con.execute("SELECT id FROM produtos WHERE id NOT IN (SELECT produto_id FROM produto_vendedores)")}
    return ids


def conferir(con, login: str, permissoes, produtos, origem_id: int | None = None) -> None:
    """Recusa produto que este usuário não pode ver (o que já estava no orçamento de origem continua valendo)."""
    vendedor = vendedor_restrito(con, login, permissoes)
    if vendedor is None:
        return
    livres = visiveis(con, vendedor) | {l[0] for l in con.execute("SELECT produto_id FROM itens_venda WHERE venda_id = ?", (origem_id,))}
    fora = next((p for p in produtos if p not in livres), None)
    if fora is not None:
        nome = con.execute("SELECT descricao FROM produtos WHERE id = ?", (fora,)).fetchone()
        raise ErroNegocio(f"o produto {nome[0] if nome else fora} não está vinculado ao seu vendedor")
