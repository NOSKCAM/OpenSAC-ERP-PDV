"""Usuários do sistema: papel, permissões liberadas ou bloqueadas à parte, limite de desconto e situação."""
from __future__ import annotations

import json

from opensac_core import seguranca, servicos
from opensac_core.servicos import ErroNegocio

TODAS = {perm for _area, itens in seguranca.CATALOGO for perm, _r in itens}


def _lista(texto) -> list[str]:
    try:
        return [x for x in json.loads(texto or "[]") if isinstance(x, str)]
    except ValueError:
        return []


def _montar(l) -> dict:
    extra, negadas = _lista(l["permissoes_extra"]), _lista(l["permissoes_negadas"])
    efetivas = seguranca.permissoes_efetivas(l["papel"], extra, negadas)
    return {"id": l["id"], "login": l["login"], "nome": l["nome"] or "", "papel": l["papel"], "ativo": bool(l["ativo"]),
            "extras": extra, "negadas": negadas, "desconto_max": l["desconto_max"], "vendedor_id": l["vendedor_id"],
            "permissoes": sorted(TODAS) if "*" in efetivas else sorted(efetivas)}


def listar(con) -> list[dict]:
    return [_montar(l) for l in con.execute("SELECT * FROM usuarios ORDER BY login COLLATE NOCASE")]


def obter(con, login: str) -> dict | None:
    l = con.execute("SELECT * FROM usuarios WHERE login = ?", (login,)).fetchone()
    return _montar(l) if l else None


def dados_do_login(con, login: str) -> tuple[str, frozenset, float | None, bool]:
    """(papel, permissões efetivas, limite de desconto, ativo) para a sessão que vai ser aberta."""
    l = con.execute("SELECT papel, permissoes_extra, permissoes_negadas, desconto_max, ativo FROM usuarios WHERE login = ?",
                    (login,)).fetchone()
    if l is None:
        return "leitura", frozenset(), None, False
    return (l["papel"], seguranca.permissoes_efetivas(l["papel"], _lista(l["permissoes_extra"]), _lista(l["permissoes_negadas"])),
            l["desconto_max"], bool(l["ativo"]))


def vendedor_do_login(con, login: str) -> int | None:
    """Vendedor (ativo) que este usuário é: vem escolhido na venda nova."""
    l = con.execute("SELECT v.id FROM usuarios u JOIN vendedores v ON v.id = u.vendedor_id AND v.ativo = 1 WHERE u.login = ?",
                    (login,)).fetchone()
    return l["id"] if l else None


def conferir_vendedor(con, login: str, vendedor_id: int | None, cliente_id: int | None, origem_id: int | None) -> None:
    """Quem não pode alterar o vendedor só vende como ele mesmo, com o vendedor que atende o cliente ou com o do orçamento."""
    proprio = vendedor_do_login(con, login)
    if proprio is None or vendedor_id == proprio:
        return
    aceitos = {l[0] for l in con.execute(
        "SELECT p.vendedor_vinculado FROM clientes c JOIN pessoas p ON p.id = c.pessoa_id WHERE c.id = ? "
        "UNION SELECT vendedor_id FROM vendas WHERE id = ?", (cliente_id, origem_id))} - {None}
    if vendedor_id not in aceitos:
        raise ErroNegocio("você não tem permissão para vender com outro vendedor")


def _admins_ativos(con, exceto: str = "") -> int:
    return con.execute("SELECT COUNT(*) FROM usuarios WHERE papel = 'admin' AND ativo = 1 AND login <> ?", (exceto,)).fetchone()[0]


def _validar_opcoes(dados: dict) -> dict:
    saida = {}
    if "papel" in dados and dados["papel"] not in seguranca.PAPEIS:
        raise ErroNegocio(f"papel inválido: {dados['papel']}")
    for campo in ("extras", "negadas"):
        if campo in dados:
            lista = list(dict.fromkeys(dados[campo] or []))
            desconhecidas = [x for x in lista if x not in TODAS]
            if desconhecidas:
                raise ErroNegocio(f"permissão desconhecida: {desconhecidas[0]}")
            saida[campo] = lista
    if "vendedor_id" in dados:
        saida["vendedor_id"] = int(dados["vendedor_id"]) if dados["vendedor_id"] not in (None, "") else None
    if "desconto_max" in dados:
        v = dados["desconto_max"]
        if v in (None, ""):
            saida["desconto_max"] = None
        else:
            try:
                saida["desconto_max"] = float(str(v).replace(",", "."))
            except ValueError:
                raise ErroNegocio("o limite de desconto precisa ser um número") from None
            if not 0 <= saida["desconto_max"] <= 100:
                raise ErroNegocio("o limite de desconto fica entre 0 e 100%")
    return saida


def criar(con, login: str, senha: str, papel: str, nome: str = "", extras=(), negadas=(), desconto_max=None,
          vendedor_id=None) -> None:
    login = login.strip()
    if " " in login or len(login) < 2:
        raise ErroNegocio("o login precisa ter ao menos 2 letras, sem espaços")
    if con.execute("SELECT 1 FROM usuarios WHERE login = ? COLLATE NOCASE", (login,)).fetchone():
        raise ErroNegocio("já existe um usuário com esse login")
    op = _validar_opcoes({"papel": papel, "extras": extras, "negadas": negadas, "desconto_max": desconto_max,
                          "vendedor_id": vendedor_id})
    servicos.criar_usuario(con, login, senha, papel=papel)
    con.execute("UPDATE usuarios SET nome = ?, permissoes_extra = ?, permissoes_negadas = ?, desconto_max = ?, vendedor_id = ? WHERE login = ?",
                (nome.strip() or None, json.dumps(op["extras"]), json.dumps(op["negadas"]), op["desconto_max"], op["vendedor_id"], login))
    con.commit()


def atualizar(con, login: str, dados: dict, quem_altera: str) -> None:
    atual = obter(con, login)
    if atual is None:
        raise ErroNegocio(f"usuário {login} não existe")
    op = _validar_opcoes(dados)
    novo_papel = dados.get("papel", atual["papel"])
    ativo = bool(dados.get("ativo", atual["ativo"]))
    if atual["papel"] == "admin" and (novo_papel != "admin" or not ativo) and _admins_ativos(con, login) == 0:
        raise ErroNegocio("o sistema precisa de pelo menos um administrador ativo")
    if login == quem_altera and (not ativo or novo_papel != atual["papel"]):
        raise ErroNegocio("você não pode desativar nem mudar o papel do seu próprio usuário")
    campos = {"papel": novo_papel, "admin": int(novo_papel == "admin"), "ativo": int(ativo)}
    if "nome" in dados:
        campos["nome"] = (dados["nome"] or "").strip() or None
    if "extras" in op:
        campos["permissoes_extra"] = json.dumps(op["extras"])
    if "negadas" in op:
        campos["permissoes_negadas"] = json.dumps(op["negadas"])
    if "desconto_max" in op:
        campos["desconto_max"] = op["desconto_max"]
    if "vendedor_id" in op:
        campos["vendedor_id"] = op["vendedor_id"]
    con.execute(f"UPDATE usuarios SET {', '.join(f'{c} = ?' for c in campos)} WHERE login = ?", [*campos.values(), login])
    con.commit()


def definir_senha(con, login: str, senha: str) -> None:
    if obter(con, login) is None:
        raise ErroNegocio(f"usuário {login} não existe")
    servicos.trocar_senha(con, login, senha)


def excluir(con, login: str, quem_altera: str) -> None:
    atual = obter(con, login)
    if atual is None:
        raise ErroNegocio(f"usuário {login} não existe")
    if login == quem_altera:
        raise ErroNegocio("você não pode excluir o seu próprio usuário")
    if atual["papel"] == "admin" and _admins_ativos(con, login) == 0:
        raise ErroNegocio("o sistema precisa de pelo menos um administrador ativo")
    con.execute("DELETE FROM usuarios WHERE login = ?", (login,))
    con.commit()
