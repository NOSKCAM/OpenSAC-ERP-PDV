"""Listas de pedido para fornecedores: itens cadastrados ou não, com unidade, enviadas pelo WhatsApp.

O envio é só um link wa.me com o texto pronto; quem confirma o envio é a pessoa, no navegador.
"""
import re
from datetime import datetime
from urllib.parse import quote

from opensac_core.dinheiro import num_txt
from opensac_core.servicos import ErroNegocio

MAX_ITENS = 10_000  # só trava engano (o original não tem limite)


def _numero(valor) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def telefone_whatsapp(telefone: str) -> str:
    """Só dígitos, com 55 na frente quando o número for brasileiro sem código do país (DDD + 8/9 dígitos)."""
    digitos = _numero(telefone).lstrip("0")
    if len(digitos) in (10, 11):
        digitos = "55" + digitos
    if len(digitos) < 12:
        raise ErroNegocio("telefone inválido para o WhatsApp: use DDD + número (ex.: 11 91234-5678)")
    return digitos


def _qtd(q: float) -> str:
    return f"{num_txt(q)}".replace(".", ",")


def cabecalho_automatico(lista: dict, empresa: str = "") -> str:
    """“Lista para Estação Bebidas / Contato: João / De: Minha loja”. Sem fornecedor vai o nome da lista."""
    linhas = [f"*Lista para {lista['fornecedor']}*" if lista.get("fornecedor") else f"*Lista: {lista['nome']}*"]
    if lista.get("contato"):
        linhas.append(f"Contato: {lista['contato']}")
    if empresa:
        linhas.append(f"De: {empresa}")
    return "\n".join(linhas)


def texto(lista: dict, empresa: str = "") -> str:
    linhas = [lista.get("cabecalho") or cabecalho_automatico(lista, empresa), ""]
    linhas += [f"- {_qtd(i['quantidade'])} {i['unidade']} {i['descricao']}" for i in lista["itens"]]
    if lista.get("observacoes"):
        linhas += ["", f"Obs.: {lista['observacoes']}"]
    return "\n".join(linhas)


def link_whatsapp(lista: dict, empresa: str = "") -> str:
    telefone = lista.get("telefone") or lista.get("fornecedor_telefone")
    if not telefone:
        raise ErroNegocio("informe o telefone da lista ou cadastre o celular do fornecedor")
    if not lista["itens"]:
        raise ErroNegocio("a lista está vazia")
    return f"https://wa.me/{telefone_whatsapp(telefone)}?text={quote(texto(lista, empresa))}"


def _validar_itens(con, itens: list[dict]) -> list[tuple]:
    if len(itens) > MAX_ITENS:
        raise ErroNegocio(f"no máximo {MAX_ITENS} itens por lista")
    saida = []
    for i in itens:
        quantidade = float(i.get("quantidade") or 0)
        unidade = str(i.get("unidade") or "UN").strip().upper()[:6]
        produto_id = i.get("produto_id")
        descricao = str(i.get("descricao") or "").strip()
        if produto_id:
            p = con.execute("SELECT descricao FROM produtos WHERE id = ?", (int(produto_id),)).fetchone()
            if p is None:
                raise ErroNegocio(f"produto {produto_id} não existe")
            descricao = descricao or p["descricao"]
        if not descricao:
            raise ErroNegocio("cada item precisa de uma descrição")
        if quantidade <= 0:
            raise ErroNegocio(f"quantidade inválida em '{descricao}'")
        saida.append((int(produto_id) if produto_id else None, descricao[:120], quantidade, unidade))
    return saida


def contatos(con, fornecedor_id: int) -> list[dict]:
    """Quem atende no fornecedor: os contatos e telefones da ficha dele e quem já foi usado em outra lista."""
    f = con.execute("SELECT pessoa_id, celular, telefone FROM fornecedores WHERE id = ?", (fornecedor_id,)).fetchone()
    if f is None:
        raise ErroNegocio(f"fornecedor {fornecedor_id} não existe")
    achados = [(c["contato"], c["telefone"]) for c in con.execute(
        "SELECT contato, telefone FROM listas WHERE fornecedor_id = ? AND contato IS NOT NULL ORDER BY id DESC", (fornecedor_id,))]
    achados += [(c["nome"], c["observacao"]) for c in con.execute(
        "SELECT nome, observacao FROM pessoa_contatos WHERE pessoa_id = ? ORDER BY ordem, id", (f["pessoa_id"],))]
    achados += [(t["observacao"], t["numero"]) for t in con.execute(
        "SELECT numero, observacao FROM pessoa_telefones WHERE pessoa_id = ? ORDER BY ordem, id", (f["pessoa_id"],))]
    saida: dict[str, dict] = {}
    for nome, telefone in achados:
        nome, telefone = " ".join(str(nome or "").split())[:60], _numero(telefone)
        if not re.search(r"[^\W\d_]", nome):  # sem nome: é só mais um telefone
            continue
        c = saida.setdefault(nome.casefold(), {"nome": nome, "telefone": ""})
        if not c["telefone"] and 10 <= len(telefone) <= 13:
            c["telefone"] = telefone
    return list(saida.values())


def salvar(con, dados: dict, lista_id: int | None = None) -> int:
    """Cria (lista_id=None) ou substitui uma lista inteira, com seus itens."""
    nome = str(dados.get("nome") or "").strip()
    if not nome:
        raise ErroNegocio("dê um nome para a lista")
    fornecedor_id = dados.get("fornecedor_id") or None
    if fornecedor_id and con.execute("SELECT 1 FROM fornecedores WHERE id = ?", (int(fornecedor_id),)).fetchone() is None:
        raise ErroNegocio(f"fornecedor {fornecedor_id} não existe")
    telefone = _numero(dados.get("telefone")) or None
    itens = _validar_itens(con, dados.get("itens") or [])
    contato = " ".join(str(dados.get("contato") or "").split())[:60] or None
    cabecalho = str(dados.get("cabecalho") or "").strip()[:500] or None
    campos = (nome[:80], fornecedor_id, telefone, dados.get("observacoes") or None, contato, cabecalho)
    with con:
        if lista_id is None:
            lista_id = con.execute("INSERT INTO listas (nome, fornecedor_id, telefone, observacoes, contato, cabecalho, criada, alterada) "
                                   "VALUES (?,?,?,?,?,?,?,?)", (*campos, _agora(), _agora())).lastrowid
        elif con.execute("UPDATE listas SET nome=?, fornecedor_id=?, telefone=?, observacoes=?, contato=?, cabecalho=?, alterada=? WHERE id=?",
                         (*campos, _agora(), lista_id)).rowcount == 0:
            raise ErroNegocio(f"a lista {lista_id} não existe")
        con.execute("DELETE FROM itens_lista WHERE lista_id = ?", (lista_id,))
        con.executemany("INSERT INTO itens_lista (lista_id, produto_id, descricao, quantidade, unidade) VALUES (?,?,?,?,?)",
                        [(lista_id, *i) for i in itens])
    return lista_id


def listar(con) -> list[dict]:
    return [dict(l) for l in con.execute(
        "SELECT l.id, l.nome, l.criada, l.alterada, l.enviada, l.enviada_em, l.fornecedor_id, f.nome fornecedor, "
        "(SELECT COUNT(*) FROM itens_lista i WHERE i.lista_id = l.id) itens "
        "FROM listas l LEFT JOIN fornecedores f ON f.id = l.fornecedor_id ORDER BY l.enviada, l.id DESC")]


def obter(con, lista_id: int) -> dict:
    l = con.execute("SELECT l.*, f.nome fornecedor, COALESCE(NULLIF(f.celular, ''), f.telefone) fornecedor_telefone "
                    "FROM listas l LEFT JOIN fornecedores f ON f.id = l.fornecedor_id WHERE l.id = ?", (lista_id,)).fetchone()
    if l is None:
        raise ErroNegocio(f"a lista {lista_id} não existe")
    lista = dict(l)
    lista["itens"] = [dict(i) for i in con.execute(
        "SELECT produto_id, descricao, quantidade, unidade FROM itens_lista WHERE lista_id = ? ORDER BY id", (lista_id,))]
    return lista


def excluir(con, lista_id: int) -> None:
    with con:
        con.execute("DELETE FROM itens_lista WHERE lista_id = ?", (lista_id,))
        if con.execute("DELETE FROM listas WHERE id = ?", (lista_id,)).rowcount == 0:
            raise ErroNegocio(f"a lista {lista_id} não existe")


def _agora() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def marcar_enviada(con, lista_id: int, enviada: bool = True) -> None:
    """Marca (ou desmarca) a lista como enviada ao fornecedor, com data e hora. Depois de enviada, os próximos
    produtos a repor daquele fornecedor vão para uma lista nova."""
    with con:
        if con.execute("UPDATE listas SET enviada = ?, enviada_em = ?, alterada = ? WHERE id = ?",
                       (1 if enviada else 0, _agora() if enviada else None, _agora(), lista_id)).rowcount == 0:
            raise ErroNegocio(f"a lista {lista_id} não existe")


SEM_FORNECEDOR = "Pedido (produtos sem fornecedor)"


def lista_aberta(con, fornecedor_id: int | None) -> int | None:
    """A lista ainda não enviada daquele fornecedor (a mais nova), onde os produtos a repor vão se juntando."""
    if fornecedor_id:
        r = con.execute("SELECT id FROM listas WHERE fornecedor_id = ? AND enviada = 0 ORDER BY id DESC LIMIT 1",
                        (fornecedor_id,)).fetchone()
    else:
        r = con.execute("SELECT id FROM listas WHERE fornecedor_id IS NULL AND nome = ? AND enviada = 0 "
                        "ORDER BY id DESC LIMIT 1", (SEM_FORNECEDOR,)).fetchone()
    return r["id"] if r else None


def _precisa_repor(p) -> bool:
    return p["estoque"] <= 0 or (p["estoque_minimo"] > 0 and p["estoque"] <= p["estoque_minimo"])


def produtos_para_repor(con, produto_ids) -> list[dict]:
    """Dos produtos informados (ex.: os da venda que acabou), os marcados para avisar que estão zerados ou no
    estoque mínimo e que ainda não estão na lista aberta do seu fornecedor."""
    saida = []
    for pid in dict.fromkeys(int(x) for x in produto_ids):
        p = con.execute("SELECT p.id, p.descricao, p.estoque, p.estoque_minimo, p.fornecedor_id, f.nome fornecedor "
                        "FROM produtos p LEFT JOIN fornecedores f ON f.id = p.fornecedor_id "
                        "WHERE p.servico = 0 AND p.id = ? AND p.aviso_reposicao = 1", (pid,)).fetchone()
        if p is None or not _precisa_repor(p):
            continue
        aberta = lista_aberta(con, p["fornecedor_id"])
        if aberta and con.execute("SELECT 1 FROM itens_lista WHERE lista_id = ? AND produto_id = ?", (aberta, pid)).fetchone():
            continue
        saida.append({"produto_id": p["id"], "descricao": p["descricao"], "estoque": p["estoque"],
                      "estoque_minimo": p["estoque_minimo"], "fornecedor_id": p["fornecedor_id"],
                      "fornecedor": p["fornecedor"] or "", "quantidade": quantidade_sugerida(p)})
    return saida


def quantidade_sugerida(p) -> float:
    """Repõe até o dobro do estoque mínimo (pelo menos 1); dá para mudar na lista."""
    return max(round(2 * p["estoque_minimo"] - max(p["estoque"], 0), 3), 1)


def por_na_lista(con, produto_id: int, quantidade: float | None = None) -> dict:
    """Põe o produto na lista aberta do fornecedor dele (cria a lista se não houver). Devolve a lista usada."""
    p = con.execute("SELECT p.id, p.descricao, p.unidade, p.estoque, p.estoque_minimo, p.fornecedor_id, f.nome fornecedor "
                    "FROM produtos p LEFT JOIN fornecedores f ON f.id = p.fornecedor_id WHERE p.id = ?", (produto_id,)).fetchone()
    if p is None:
        raise ErroNegocio(f"produto {produto_id} não existe")
    qtd = float(quantidade) if quantidade else quantidade_sugerida(p)
    if qtd <= 0:
        raise ErroNegocio("quantidade inválida")
    with con:
        lista_id, nova = lista_aberta(con, p["fornecedor_id"]), False
        if lista_id is None:
            nome = f"Pedido - {p['fornecedor']}"[:80] if p["fornecedor"] else SEM_FORNECEDOR
            lista_id = con.execute("INSERT INTO listas (nome, fornecedor_id, criada, alterada) VALUES (?,?,?,?)",
                                   (nome, p["fornecedor_id"], _agora(), _agora())).lastrowid
            nova = True
        ja = con.execute("SELECT 1 FROM itens_lista WHERE lista_id = ? AND produto_id = ?", (lista_id, p["id"])).fetchone()
        if not ja:
            if con.execute("SELECT COUNT(*) FROM itens_lista WHERE lista_id = ?", (lista_id,)).fetchone()[0] >= MAX_ITENS:
                raise ErroNegocio(f"a lista {lista_id} já tem {MAX_ITENS} itens")
            con.execute("INSERT INTO itens_lista (lista_id, produto_id, descricao, quantidade, unidade) VALUES (?,?,?,?,?)",
                        (lista_id, p["id"], p["descricao"][:120], qtd, (p["unidade"] or "UN")[:6]))
            con.execute("UPDATE listas SET alterada = ? WHERE id = ?", (_agora(), lista_id))
    nome = con.execute("SELECT nome FROM listas WHERE id = ?", (lista_id,)).fetchone()["nome"]
    return {"lista_id": lista_id, "lista": nome, "nova": nova, "ja_estava": bool(ja)}
