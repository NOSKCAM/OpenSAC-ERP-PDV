"""Fabricantes, grupos de produtos, listas simples das pessoas (profissão, grupo, localidade, país) e promoções.

Fabricante e grupo ficam gravados como texto no produto (leve, sem junção); a tabela `classificacoes`
tem um registro por nome (o id é o código automático do manual). Renomear muda o nome em todos os produtos.
"""
import json
from datetime import date

from opensac_core import configuracao, promocoes
from opensac_core.dinheiro import arred_sql
from opensac_core.servicos import ErroNegocio

# tipo -> (tabela contada, coluna, outras tabelas com a mesma coluna para manter iguais)
_COLUNA = {"fabricante": ("produtos", "fabricante", ()), "grupo": ("produtos", "grupo", ()),
           "profissao": ("pessoas", "profissao", ("clientes",)), "grupo_pessoa": ("pessoas", "grupo", ()),
           "localidade": ("pessoas", "localidade", ("clientes",)), "pais": ("pessoas", "pais", ("clientes",))}
TIPOS_PESSOAS = {"profissao", "grupo_pessoa", "localidade", "pais"}


def _coluna(tipo: str) -> str:
    if tipo not in _COLUNA:
        raise ErroNegocio("tipo inválido")
    return _COLUNA[tipo][1]


def _tabelas(tipo: str) -> tuple:
    _coluna(tipo)
    tabela, _c, outras = _COLUNA[tipo]
    return (tabela, *outras)


def _nome(con, nome) -> str:
    nome = " ".join(str(nome or "").split())
    if not nome:
        raise ErroNegocio("o nome é obrigatório")
    return configuracao.maiusculo(con, nome)


def listar(con, tipo: str) -> list[dict]:
    """[{nome, produtos}] com os nomes cadastrados e os que já aparecem em produtos."""
    col, tabela = _coluna(tipo), _tabelas(tipo)[0]
    usados = {r[0]: r[1] for r in con.execute(
        f"SELECT {col}, COUNT(*) FROM {tabela} WHERE {col} IS NOT NULL AND {col} <> '' GROUP BY {col}")}
    # código automático (manual): todo nome em uso ganha seu registro na lista, e o id dele é o código
    if con.execute("INSERT OR IGNORE INTO classificacoes (tipo, nome) SELECT ?, value FROM json_each(?)",
                   (tipo, json.dumps(list(usados)))).rowcount > 0:
        con.commit()
    extra = {}
    for cid, nome, uf, pais in con.execute("SELECT id, nome, uf, pais FROM classificacoes WHERE tipo = ?", (tipo,)):
        usados.setdefault(nome, 0)
        extra[nome] = {"codigo": cid} | ({"uf": uf or "", "pais": pais or ""} if tipo == "localidade" else {})
    return [{"nome": n, "produtos": q} | extra.get(n, {}) for n, q in sorted(usados.items(), key=lambda x: x[0].lower())]


def definir_uf(con, nome: str, uf: str) -> dict:
    """Localidade: guarda a UF (sigla do cadastro de UFs) e o país, que vem da UF. UF vazia limpa os dois."""
    from opensac_core import codigos
    nome, uf = _nome(con, nome), str(uf or "").strip().upper()
    pais = ""
    if uf:
        achada = next((u for u in codigos.listar(con, "uf", uf) if u["codigo"] == uf), None)
        if achada is None:
            raise ErroNegocio(f"a UF {uf} não está no cadastro de unidades federativas")
        pais = achada.get("pais") or ""
    if not con.execute("SELECT 1 FROM classificacoes WHERE tipo = 'localidade' AND nome = ?", (nome,)).fetchone():
        con.execute("INSERT INTO classificacoes (tipo, nome) VALUES ('localidade', ?)", (nome,))
    con.execute("UPDATE classificacoes SET uf = ?, pais = ? WHERE tipo = 'localidade' AND nome = ?", (uf or None, pais or None, nome))
    con.commit()
    return {"nome": nome, "uf": uf, "pais": pais}


def criar(con, tipo: str, nome: str) -> str:
    col, nome = _coluna(tipo), _nome(con, nome)
    existe = con.execute(f"SELECT 1 FROM {_tabelas(tipo)[0]} WHERE {col} = ? COLLATE NOCASE LIMIT 1", (nome,)).fetchone() \
        or con.execute("SELECT 1 FROM classificacoes WHERE tipo = ? AND nome = ? COLLATE NOCASE", (tipo, nome)).fetchone()
    if existe:
        raise ErroNegocio(f"já existe {tipo} com o nome {nome}")
    con.execute("INSERT INTO classificacoes (tipo, nome) VALUES (?, ?)", (tipo, nome))
    con.commit()
    return nome


def renomear(con, tipo: str, antigo: str, novo: str) -> int:
    """Troca o nome em todos os produtos (juntar dois nomes iguais vira um só). Devolve quantos produtos mudaram."""
    col, novo = _coluna(tipo), _nome(con, novo)
    tabelas = _tabelas(tipo)
    n = con.execute(f"UPDATE {tabelas[0]} SET {col} = ? WHERE {col} = ?", (novo, antigo)).rowcount
    for outra in tabelas[1:]:
        con.execute(f"UPDATE {outra} SET {col} = ? WHERE {col} = ?", (novo, antigo))
    # o código (id) e a UF da localidade continuam; juntando com um nome que já existe, fica o registro dele
    ja_existe = con.execute("SELECT 1 FROM classificacoes WHERE tipo = ? AND nome = ?", (tipo, novo)).fetchone()
    if ja_existe and novo != antigo:
        con.execute("DELETE FROM classificacoes WHERE tipo = ? AND nome = ?", (tipo, antigo))
    elif not con.execute("UPDATE classificacoes SET nome = ? WHERE tipo = ? AND nome = ?", (novo, tipo, antigo)).rowcount:
        con.execute("INSERT OR IGNORE INTO classificacoes (tipo, nome) VALUES (?, ?)", (tipo, novo))
    con.commit()
    return n


def excluir(con, tipo: str, nome: str) -> int:
    """Tira o nome da lista e dos produtos que o usavam (os produtos ficam sem ele). Devolve quantos produtos."""
    col = _coluna(tipo)
    tabelas = _tabelas(tipo)
    n = con.execute(f"UPDATE {tabelas[0]} SET {col} = NULL WHERE {col} = ?", (nome,)).rowcount
    for outra in tabelas[1:]:
        con.execute(f"UPDATE {outra} SET {col} = NULL WHERE {col} = ?", (nome,))
    con.execute("DELETE FROM classificacoes WHERE tipo = ? AND nome = ?", (tipo, nome))
    con.commit()
    return n


# ---------- promoções ----------

def _filtro(grupo, fabricante, ids):
    onde, args = ["ativo = 1"], []
    if grupo:
        onde.append("grupo = ?")
        args.append(grupo)
    if fabricante:
        onde.append("fabricante = ?")
        args.append(fabricante)
    if ids:
        onde.append(f"id IN ({','.join('?' * len(ids))})")
        args += [int(i) for i in ids]
    if len(onde) == 1:
        raise ErroNegocio("escolha um grupo, um fabricante ou produtos: a promoção não vale para o cadastro inteiro por engano")
    return " AND ".join(onde), args


def aplicar_promocao(con, desconto_pct: float, inicio: str, fim: str, grupo=None, fabricante=None, ids=None, tabela_id=None) -> int:
    """Põe a promoção (preço − desconto%) nos produtos do filtro, valendo de início a fim. Devolve quantos."""
    onde, args = _filtro(grupo, fabricante, ids)
    return promocoes.aplicar(con, [r[0] for r in con.execute(f"SELECT id FROM produtos WHERE {onde}", args)], desconto_pct, inicio, fim, tabela_id)


def _filtro_lote(grupo=None, fabricante=None, contem=None) -> tuple[str, list]:
    """Filtro das alterações em lote (Produtos > Opções): vazio = todos os produtos, como no original."""
    onde, args = ["1 = 1"], []
    for campo, valor in (("grupo", grupo), ("fabricante", fabricante)):
        if valor:
            onde.append(f"{campo} = ?")
            args.append(valor)
    if contem:
        onde.append("(descricao LIKE ? OR codigo LIKE ?)")
        args += [f"%{contem}%"] * 2
    return " AND ".join(onde), args


def reajustar_precos(con, percentual: float, alvo: str = "venda", grupo=None, fabricante=None) -> int:
    """Produtos > Opções > Alterar preços: reajusta custo, venda ou ambos em `percentual` (negativo baixa).
    Vale para todos os produtos ou só os de um grupo/fabricante. Vendas já feitas não mudam. Devolve quantos."""
    colunas = {"venda": ("preco",), "custo": ("custo",), "ambos": ("preco", "custo")}.get(alvo)
    if colunas is None:
        raise ErroNegocio("escolha o que reajustar: custo, venda ou ambos")
    if not percentual or percentual <= -100:
        raise ErroNegocio("informe um percentual de reajuste diferente de zero e maior que -100%")
    onde, args = _filtro_lote(grupo, fabricante)
    fator = 1 + percentual / 100.0
    sets = ", ".join(f"{c} = {arred_sql(f'COALESCE({c}, 0) * {fator!r}')}" for c in colunas)
    n = con.execute(f"UPDATE produtos SET {sets} WHERE {onde}", args).rowcount
    promocoes.espelhar(con)  # a promoção é uma parte do preço: acompanha
    con.commit()
    return n


def alterar_margem(con, percentual: float, tipo: str = "margem", grupo=None, fabricante=None) -> int:
    """Produtos > Opções > Alterar margem: refaz o preço de venda a partir do custo. "margem" é sobre a venda (custo 60 e 40% = 100);
    "markup" é sobre o custo (custo 60 e 40% = 84). Quem não tem custo não muda. Devolve quantos."""
    if tipo not in ("margem", "markup") or not 0 <= percentual <= (99.99 if tipo == "margem" else 10000):
        raise ErroNegocio("a margem vai de 0 a 99,99%; o markup, de 0 a 10.000%")
    fator = 100 / (100 - percentual) if tipo == "margem" else 1 + percentual / 100
    onde, args = _filtro_lote(grupo, fabricante)
    n = con.execute(f"UPDATE produtos SET preco = {arred_sql(f'custo * {fator!r}')} WHERE custo > 0 AND ({onde})", args).rowcount
    promocoes.espelhar(con)
    con.commit()
    return n


def alterar_comissao(con, comissao: float, grupo=None, fabricante=None, contem=None) -> int:
    """Produtos > Opções > Alterar comissão: põe a mesma taxa (%) nos produtos do filtro (vazio = todos)."""
    if comissao is None or not 0 <= comissao <= 100:
        raise ErroNegocio("a comissão precisa estar entre 0 e 100%")
    onde, args = _filtro_lote(grupo, fabricante, contem)
    n = con.execute(f"UPDATE produtos SET comissao = ? WHERE {onde}", [comissao, *args]).rowcount
    con.commit()
    return n


def encerrar_promocao(con, grupo=None, fabricante=None, ids=None, tabela_id=None, promocao_ids=None) -> int:
    if promocao_ids:
        return promocoes.encerrar(con, promocao_ids=promocao_ids)
    onde, args = _filtro(grupo, fabricante, ids)
    return promocoes.encerrar(con, [r[0] for r in con.execute(f"SELECT id FROM produtos WHERE {onde}", args)], tabela_id)


# ---------- assistentes de Produtos > Opções (como no original) ----------
_ULTIMA = ("(SELECT MAX(d) FROM (SELECT MAX(v.data) d FROM itens_venda i JOIN vendas v ON v.id = i.venda_id "
           "WHERE i.produto_id = p.id AND v.orcamento = 0 AND v.estornada = 0 UNION ALL SELECT MAX(c.data) FROM itens_compra i "
           "JOIN compras c ON c.id = i.compra_id WHERE i.produto_id = p.id AND c.estornada = 0))")


def parados(con, filtro: str = "recente", dias: int = 365) -> list[dict]:
    """Produtos ativos sem estoque e parados: "nunca" (sem venda nem compra), "recente" (nada nos últimos `dias`) ou
    "antiga" (nada nos últimos `dias`, mas já teve movimento antes)."""
    from datetime import timedelta

    from opensac_core.servicos import ErroNegocio
    if filtro not in ("nunca", "recente", "antiga") or not 1 <= int(dias) <= 36500:
        raise ErroNegocio("filtro ou quantidade de dias inválida")
    limite = (date.today() - timedelta(days=int(dias))).isoformat()
    onde = {"nunca": "ultima IS NULL", "recente": "(ultima IS NULL OR ultima < ?)", "antiga": "ultima < ?"}[filtro]
    return [dict(r) for r in con.execute(
        f"SELECT * FROM (SELECT p.id, p.codigo, p.descricao, p.estoque, SUBSTR({_ULTIMA}, 1, 10) ultima FROM produtos p "
        f"WHERE p.ativo = 1 AND p.servico = 0 AND p.estoque <= 0) WHERE {onde} ORDER BY descricao COLLATE NOCASE", () if filtro == "nunca" else (limite,))]


def desativar(con, produtos: list[int]) -> int:
    with con:
        return sum(con.execute("UPDATE produtos SET ativo = 0 WHERE id = ? AND ativo = 1", (int(i),)).rowcount for i in produtos)


def criar_codigos_barras(con, produtos: list[int] | None = None) -> int:
    """Código de barras interno (13 dígitos, começa com 2, reservado para uso da própria loja) para quem está sem nenhum."""
    from opensac_core.codigo_barras import digito_ean13
    pedidos = None if produtos is None else {int(i) for i in produtos}
    n = 0
    with con:
        for r in con.execute("SELECT id FROM produtos WHERE COALESCE(codigo_barras, '') = '' ORDER BY id").fetchall():
            if pedidos is not None and r["id"] not in pedidos:
                continue
            doze = f"2{r['id']:011d}"
            n += con.execute("UPDATE OR IGNORE produtos SET codigo_barras = ? WHERE id = ?", (doze + str(digito_ean13(doze)), r["id"])).rowcount
    return n
