"""O que o usuário ligado a um vendedor pode ver e fazer com o que é de outro vendedor, como no original.

Sem a permissão de cada área, ele só vê os clientes ligados a ele e as vendas, orçamentos e devoluções dele. Usuário que não
está ligado a vendedor nenhum vê tudo. Todos os papéis já vêm com as permissões: nada muda até o administrador tirar."""
from opensac_core import seguranca, usuarios
from opensac_core.servicos import ErroNegocio

PERMISSOES = {"clientes": "clientes:ver-nao-vinculados", "vendas": "vendas:ver-nao-vinculadas",
              "orcamentos": "vendas:ver-orcamentos-nao-vinculados", "devolucoes": "vendas:ver-devolucoes-nao-vinculadas"}
VENDER_PARA_OUTRO = "vendas:cliente-de-outro-vendedor"
_E_ORCAMENTO = "(v.orcamento = 1 AND v.pendente = 0)"


def restrito(con, login: str, permissoes, area: str) -> int | None:
    """O vendedor deste usuário, se ele só pode ver o que é dele nesta área; None = vê tudo."""
    return None if seguranca.pode(permissoes, PERMISSOES[area]) else usuarios.vendedor_do_login(con, login)


def clientes_visiveis(con, vendedor_id: int) -> set[int]:
    """Clientes ligados ao vendedor, e o cadastro dele mesmo (se também for cliente)."""
    return {l[0] for l in con.execute(
        "SELECT id FROM clientes WHERE vendedor_vinculado = ? "
        "OR pessoa_id = (SELECT pessoa_id FROM vendedores WHERE id = ? AND pessoa_id IS NOT NULL)", (vendedor_id, vendedor_id))}


def pessoas_escondidas(con, vendedor_id: int) -> set[int]:
    """Cadastros de clientes que não são deste vendedor (quem não é cliente continua aparecendo)."""
    livres = clientes_visiveis(con, vendedor_id)
    return {l["pessoa_id"] for l in con.execute("SELECT id, pessoa_id FROM clientes WHERE pessoa_id IS NOT NULL") if l["id"] not in livres}


def filtro_vendas(con, login: str, permissoes) -> tuple[str, list]:
    """Pedaço de WHERE (apelido `v`) com as vendas e os orçamentos que este usuário pode ver. Vazio = todos."""
    vendas, orcamentos = (restrito(con, login, permissoes, a) for a in ("vendas", "orcamentos"))
    partes, args = [], []
    if vendas is not None:
        partes.append(f"({_E_ORCAMENTO} OR v.vendedor_id = ?)"); args.append(vendas)
    if orcamentos is not None:
        partes.append(f"(NOT {_E_ORCAMENTO} OR v.vendedor_id = ?)"); args.append(orcamentos)
    return " AND ".join(partes), args


def conferir_cliente(con, login: str, permissoes, cliente_id: int | None) -> None:
    vendedor = restrito(con, login, permissoes, "clientes")
    if vendedor is not None and cliente_id and cliente_id not in clientes_visiveis(con, vendedor):
        raise ErroNegocio("este cliente não está vinculado ao seu vendedor")


def conferir_pessoa(con, login: str, permissoes, pessoa_id: int) -> None:
    vendedor = restrito(con, login, permissoes, "clientes")
    if vendedor is not None and pessoa_id in pessoas_escondidas(con, vendedor):
        raise ErroNegocio("este cliente não está vinculado ao seu vendedor")


def conferir_venda(con, login: str, permissoes, venda_id: int, devolucao: bool = False) -> None:
    """Recusa a venda (ou o orçamento) de outro vendedor. `devolucao`: vale também a permissão das devoluções."""
    onde, args = filtro_vendas(con, login, permissoes)
    outro = restrito(con, login, permissoes, "devolucoes") if devolucao else None
    if outro is not None:
        onde, args = " AND ".join(filter(None, (onde, "v.vendedor_id = ?"))), [*args, outro]
    if onde and con.execute("SELECT 1 FROM vendas WHERE id = ?", (venda_id,)).fetchone() and not con.execute(
            f"SELECT 1 FROM vendas v WHERE v.id = ? AND {onde}", (venda_id, *args)).fetchone():
        raise ErroNegocio(f"a venda {venda_id} é de outro vendedor e você não tem permissão para ver")


def conferir_cliente_da_venda(con, login: str, permissoes, cliente_id: int | None) -> None:
    """“Vender para cliente de outro vendedor”: cliente sem vendedor é de todos."""
    if not cliente_id or seguranca.pode(permissoes, VENDER_PARA_OUTRO):
        return
    proprio = usuarios.vendedor_do_login(con, login)
    dono = con.execute("SELECT vendedor_vinculado FROM clientes WHERE id = ?", (cliente_id,)).fetchone()
    if proprio and dono and dono[0] and dono[0] != proprio:
        raise ErroNegocio("este cliente é de outro vendedor e você não tem permissão para vender para ele")
