"""Cadastros genéricos (clientes, fornecedores, vendedores, produtos): criar, alterar, excluir, listar.

Uma só regra para todos: campos conhecidos, validados, CPF/CNPJ único e normalizado, código de produto
único, e exclusão recusada quando já há movimentação (o caminho certo é marcar como inativo).
"""
from datetime import date, timedelta

from opensac_core import promocoes
from opensac_core.db import numero_do_papel
from opensac_core.dinheiro import arredondar
from opensac_core.servicos import (
    PRECO_MAX,
    ErroDuplicado,
    ErroNegocio,
    _nome_obrigatorio,
    normalizar_documento,
    proximo_codigo_produto,
    sugerir_codigo_produto,
)

T, N, B, I = "texto", "numero", "bool", "inteiro"   # tipos de campo (I: código de outro cadastro, vazio = nenhum)
_ENDERECO = {c: T for c in ("logradouro", "numero", "complemento", "bairro", "cep", "localidade", "uf", "pais")}
_PESSOA = {"nome": T, "nome_usual": T, "documento": T, "rg_ie": T, "telefone": T, "celular": T,
           "data_cadastro": T, "ativo": B, "observacoes": T, **_ENDERECO}

CAMPOS = {
    "clientes": {**_PESSOA, "email": T, "grupo": T, "limite_credito": N, "aviso": T, "fax": T, "residencia": T,
                 "renda_mensal": N, "data_nascimento": T, "sexo": T, "estado_civil": T, "nome_pai": T, "nome_mae": T,
                 "nome_conjuge": T, "profissao": T, "local_trabalho": T},
    "fornecedores": {**_PESSOA, "email": T},
    "vendedores": {**_PESSOA, "email": T},
    "produtos": {"codigo": T, "codigo_barras": T, "referencia": T, "descricao": T, "unidade": T, "fabricante": T,
                 "grupo": T, "ncm": T, "preco": N, "custo": N, "estoque_minimo": N, "localizacao": T, "ativo": B,
                 "preco_promocao": N, "promocao_inicio": T, "promocao_fim": T, "comissao": N,
                 "situacao_tributaria": T, "icms": N,
                 "tipo": T, "complemento": T, "peso_liquido": N, "peso_bruto": N, "escala_relevante": T, "aviso": T,
                 "ex_tipi": T, "cest": T, "origem": T, "grupo_beneficio": T, "grupo_cfop": T, "grupo_ipi": T,
                 "grupo_pis": T, "grupo_cofins": T, "grupo_icms": T, "grupo_ibs_cbs": T, "un_tributavel": T,
                 "gtin_tributavel": T, "qtd_tributavel": N, "valor_pauta": N, "fornecedor_id": I, "aviso_reposicao": B, "servico": B},
}
DATAS = {"data_cadastro": "data de cadastro", "data_nascimento": "data de nascimento",
         "promocao_inicio": "início da promoção", "promocao_fim": "fim da promoção"}
ROTULO = {"clientes": "cliente", "fornecedores": "fornecedor", "vendedores": "vendedor", "produtos": "produto"}
# onde cada cadastro é usado: (descrição, SQL que conta, parâmetro é o id)
USOS = {
    "clientes": [("venda(s)", "SELECT COUNT(*) FROM vendas WHERE cliente_id = ?"),
                 ("conta(s) a receber", "SELECT COUNT(*) FROM titulos WHERE tipo = 'receber' AND parte = CAST(? AS TEXT)"),
                 ("cheque(s)", "SELECT COUNT(*) FROM cheques WHERE cliente_id = ?"),
                 ("pagamento(s) de venda", "SELECT COUNT(*) FROM pagamentos_venda WHERE cliente_id = ?")],
    "fornecedores": [("compra(s)", "SELECT COUNT(*) FROM compras WHERE fornecedor_id = ?"),
                     ("conta(s) a pagar", "SELECT COUNT(*) FROM titulos WHERE tipo = 'pagar' AND parte = CAST(? AS TEXT)"),
                     ("lista(s) de pedido", "SELECT COUNT(*) FROM listas WHERE fornecedor_id = ?")],
    "transportadores": [("transporte(s) de compra", "SELECT COUNT(*) FROM compra_transportes WHERE transportador_id = ?")],
    "vendedores": [("venda(s)", "SELECT COUNT(*) FROM vendas WHERE vendedor_id = ?")],
    "produtos": [("item(ns) de venda", "SELECT COUNT(*) FROM itens_venda WHERE produto_id = ?"),
                 ("item(ns) de compra", "SELECT COUNT(*) FROM itens_compra WHERE produto_id = ?"),
                 ("baixa(s) de estoque", "SELECT COUNT(*) FROM itens_baixa WHERE produto_id = ?"),
                 ("inventário(s)", "SELECT COUNT(*) FROM itens_inventario WHERE produto_id = ?"),
                 ("conferência(s)", "SELECT COUNT(*) FROM itens_conferencia WHERE produto_id = ?"),
                 ("lista(s) de pedido", "SELECT COUNT(*) FROM itens_lista WHERE produto_id = ?")],
}


def proximo_codigo_cliente(con) -> int | None:
    """Configurações gerais > Geral > Autocodificação de clientes: próximo código dentro da faixa mínimo–máximo
    (None = sem faixa, vale o próximo número livre). Faixa cheia não deixa cadastrar."""
    from opensac_core import configuracao
    if hasattr(con, "proxima_pessoa"):  # na cópia do terminal o código é provisório: o da faixa sai quando entrar no servidor
        return None
    minimo = int(float(configuracao.obter(con, "cliente_codigo_min") or 0))
    maximo = int(float(configuracao.obter(con, "cliente_codigo_max") or 0))
    if minimo <= 0 and maximo <= 0:
        return None
    minimo, maximo = max(minimo, 1), maximo if maximo > 0 else 2**62
    ultimo = con.execute("SELECT MAX(id) FROM clientes WHERE id BETWEEN ? AND ?", (minimo, maximo)).fetchone()[0]
    codigo = (ultimo + 1) if ultimo else minimo
    if codigo > maximo:
        raise ErroNegocio(f"a faixa de códigos de clientes ({minimo} a {maximo}) está cheia: aumente o máximo "
                          "em Configurações gerais > Geral > Autocodificação de clientes")
    return codigo


def _tabela(tabela):
    if tabela not in CAMPOS:
        raise ErroNegocio(f"cadastro desconhecido: {tabela}")
    return CAMPOS[tabela]


VARIAS_LINHAS = {"aviso", "observacoes"}  # campos em que a quebra de linha é da pessoa e fica


def texto_do_campo(campo: str, valor) -> str | None:
    """Tira espaços sobrando; em Aviso e Observações mantém as linhas como foram digitadas."""
    texto = str(valor if valor is not None else "")
    if campo not in VARIAS_LINHAS:
        return " ".join(texto.split()) or None
    return "\n".join(" ".join(linha.split()) for linha in texto.splitlines()).strip() or None


def _limpar(tabela, dados: dict, parcial: bool) -> dict:
    """Mantém só campos conhecidos, converte tipos e valida. Campo vazio vira NULL (ou 0 nos números)."""
    campos, saida = _tabela(tabela), {}
    desconhecidos = set(dados) - set(campos)
    if desconhecidos:
        raise ErroNegocio(f"campo(s) desconhecido(s): {', '.join(sorted(desconhecidos))}")
    for nome, valor in dados.items():
        tipo = campos[nome]
        if tipo == B:
            saida[nome] = 0 if str(valor).strip().lower() in ("0", "false", "não", "nao", "n", "") else 1
        elif tipo == I:
            texto = str(valor if valor is not None else "").strip().partition(" ")[0]
            if texto and not texto.isdigit():
                raise ErroNegocio(f"{nome} precisa ser um código (número)")
            saida[nome] = int(texto) if texto and int(texto) > 0 else None
        elif tipo == N:
            texto = str(valor if valor is not None else "").strip()
            try:
                numero = float(texto.replace(".", "").replace(",", ".") if "," in texto else texto or 0)
            except ValueError:
                raise ErroNegocio(f"{nome} precisa ser um número") from None
            if numero < 0:
                raise ErroNegocio(f"{nome} não pode ser negativo")
            if tabela == "produtos" and numero > (100 if nome == "comissao" else PRECO_MAX):
                raise ErroNegocio("a comissão deve ficar entre 0 e 100%" if nome == "comissao" else
                                  f"{nome} grande demais (o código de barras foi lido no campo errado?)")
            saida[nome] = numero
        else:
            saida[nome] = texto_do_campo(nome, valor)
    if "documento" in saida:
        saida["documento"] = normalizar_documento(saida["documento"])
    for campo, nome in DATAS.items():
        if saida.get(campo):
            try:
                date.fromisoformat(saida[campo])
            except ValueError:
                raise ErroNegocio(f"{nome} deve ser AAAA-MM-DD") from None
    if saida.get("preco_promocao") and tabela == "produtos" and saida["preco_promocao"] > saida.get("preco", 1e18):
        raise ErroNegocio("o preço promocional deve ser menor que o preço de venda")
    if tabela == "produtos" and saida.get("promocao_inicio") and saida.get("promocao_fim") \
            and saida["promocao_fim"] < saida["promocao_inicio"]:
        raise ErroNegocio("o fim da promoção é antes do início")
    return saida


def _grupo_id(con, nome):
    if not nome:
        return None
    con.execute("INSERT OR IGNORE INTO grupos_clientes (nome) VALUES (?)", (nome,))
    return con.execute("SELECT id FROM grupos_clientes WHERE nome = ?", (nome,)).fetchone()["id"]


def _validar_unicos(con, tabela, dados, id_atual=None):
    """Recusa documento, código ou código de barras já usados por OUTRO registro, dizendo quem usa."""
    rot = ROTULO[tabela]
    if dados.get("documento"):
        dono = con.execute(f"SELECT id, nome FROM {tabela} WHERE documento = ? AND id <> ?",
                           (dados["documento"], id_atual or 0)).fetchone()
        if dono:
            raise ErroDuplicado(f"CPF/CNPJ já cadastrado em {rot} {dono['id']} ({dono['nome']})")
    if tabela == "produtos":
        if dados.get("fornecedor_id") and con.execute("SELECT 1 FROM fornecedores WHERE id = ?",
                                                      (dados["fornecedor_id"],)).fetchone() is None:
            raise ErroNegocio(f"fornecedor {dados['fornecedor_id']} não está cadastrado")
        if dados.get("codigo"):
            dono = con.execute("SELECT id, descricao FROM produtos WHERE UPPER(codigo) = ? AND id <> ?",
                               (dados["codigo"], id_atual or 0)).fetchone()
            if dono:
                raise ErroDuplicado(f"código {dados['codigo']} já usado no produto {dono['id']} ({dono['descricao']})",
                                    sugestao=sugerir_codigo_produto(con, dados["codigo"]))
        if dados.get("codigo_barras"):
            dono = con.execute("SELECT id, descricao FROM produtos WHERE codigo_barras = ? AND id <> ?",
                               (dados["codigo_barras"], id_atual or 0)).fetchone()
            if dono:
                raise ErroDuplicado(f"código de barras já usado no produto {dono['id']} ({dono['descricao']})")


def _conferir_tamanhos(con, tabela: str, dados: dict) -> None:
    from opensac_core import configuracao
    configuracao.conferir_cadastro(con, "produto" if tabela == "produtos" else "pessoa", dados)


def _proxima_pessoa(con) -> int:
    propria = getattr(con, "proxima_pessoa", None)  # na cópia do terminal, a faixa de números dela
    return propria() if propria else con.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM pessoas").fetchone()[0]


def criar(con, tabela: str, dados: dict) -> int:
    dados = _limpar(tabela, dados, parcial=False)
    _conferir_tamanhos(con, tabela, dados)
    if tabela == "produtos":
        if not dados.get("descricao"):
            raise ErroNegocio("descrição é obrigatória")
        if "preco" not in dados:
            raise ErroNegocio("preço de venda é obrigatório")
        dados["codigo"] = (dados.get("codigo") or "").upper() or proximo_codigo_produto(con)
        from opensac_core import configuracao
        dados["unidade"] = configuracao.conferir_unidade(con, dados.get("unidade"))
    else:
        dados["nome"] = _nome_obrigatorio(dados.get("nome"))
        dados["data_cadastro"] = dados.get("data_cadastro") or date.today().isoformat()
    if tabela == "clientes":
        dados["grupo_id"] = _grupo_id(con, dados.pop("grupo", None))
        codigo = proximo_codigo_cliente(con)
        if codigo is not None:
            dados["id"] = codigo
    _validar_unicos(con, tabela, dados)
    if tabela != "produtos" and "id" not in dados and getattr(con, "mesmo_numero", False):  # ligado ao Tecnobyte: o código é o da pessoa
        ja = dados.get("documento") and con.execute("SELECT id FROM pessoas WHERE documento = ?", (dados["documento"],)).fetchone()
        codigo = numero_do_papel(con, tabela, ja[0] if ja else _proxima_pessoa(con))
        if codigo is not None:
            dados["id"] = codigo
    colunas = list(dados)
    cur = con.execute(f"INSERT INTO {tabela} ({', '.join(colunas)}) VALUES ({', '.join('?' * len(colunas))})",
                      [dados[c] for c in colunas])
    if tabela == "produtos":
        promocoes.da_ficha(con, cur.lastrowid, None, dados)
    con.commit()
    return cur.lastrowid


def _mesmo_valor(a, b) -> bool:
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        try:
            return abs(float(a or 0) - float(b or 0)) < 1e-9
        except ValueError:
            pass
    return str(a if a is not None else "").strip() == str(b if b is not None else "").strip()


def conferir_se_mudou(atual, era: dict | None, novos: dict) -> None:
    """Como no original: não grava por cima do que outro computador mudou enquanto a ficha estava aberta aqui.
    era = a ficha como a pessoa a abriu. Só recusa quando gravar desfaria a mudança do outro."""
    atual = dict(atual or {})
    mudou = [c for c, antes in (era or {}).items()
             if c in atual and c in novos and not isinstance(antes, (list, dict))
             and not _mesmo_valor(atual[c], antes) and not _mesmo_valor(atual[c], novos[c])]
    if mudou:
        raise ErroNegocio("este cadastro foi alterado em outra tela ou computador depois que você o abriu ("
                          + ", ".join(sorted(m.replace("_", " ") for m in mudou))
                          + "). Nada foi gravado: cancele, clique em Atualizar e altere de novo")


def atualizar(con, tabela: str, id_: int, dados: dict) -> None:
    dados = dict(dados)
    era = dados.pop("_era", None)
    atual = con.execute(f"SELECT * FROM {tabela} WHERE id = ?", (id_,)).fetchone() if tabela in CAMPOS else None
    if atual is None:
        raise ErroNegocio(f"{ROTULO.get(tabela, tabela)} {id_} não existe")
    dados = _limpar(tabela, dados, parcial=True)
    conferir_se_mudou(atual, era, dados)
    _conferir_tamanhos(con, tabela, dados)
    if tabela == "produtos":
        if "descricao" in dados and not dados["descricao"]:
            raise ErroNegocio("descrição é obrigatória")
        if "codigo" in dados:
            if not dados["codigo"]:
                raise ErroNegocio("código é obrigatório ao alterar (apague só para gerar um novo ao cadastrar)")
            dados["codigo"] = dados["codigo"].upper()
        if "unidade" in dados:
            nova = (dados["unidade"] or "UN").strip().upper()
            if nova != (atual["unidade"] or "").upper():  # a que já estava (ex.: veio do original) continua valendo
                from opensac_core import configuracao
                nova = configuracao.conferir_unidade(con, nova)
            dados["unidade"] = nova
    elif "nome" in dados:
        dados["nome"] = _nome_obrigatorio(dados["nome"])
    if tabela == "clientes" and "grupo" in dados:
        dados["grupo_id"] = _grupo_id(con, dados.pop("grupo"))
    _validar_unicos(con, tabela, dados, id_)
    if dados:
        con.execute(f"UPDATE {tabela} SET {', '.join(f'{c} = ?' for c in dados)} WHERE id = ?",
                    [*dados.values(), id_])
        if tabela == "produtos":
            try:
                promocoes.da_ficha(con, id_, atual, dados)
            except ErroNegocio:
                con.rollback()
                raise
        con.commit()


def usos(con, tabela: str, id_: int) -> list[str]:
    return [f"{n} {nome}" for nome, sql in USOS[tabela] if (n := con.execute(sql, (id_,)).fetchone()[0])]


def soltar(con, tabela: str, id_: int) -> None:
    """Apaga o que só existe por causa deste cadastro (preços, vínculos, contatos). Sem commit."""
    if tabela == "produtos":
        for ligada in ("embalagens", "promocoes", "precos_tabela", "vinculos_fornecedor"):
            con.execute(f"DELETE FROM {ligada} WHERE produto_id = ?", (id_,))
    if tabela == "fornecedores":  # o código que ele usava para o produto e o “fornecedor principal” do produto
        con.execute("DELETE FROM vinculos_fornecedor WHERE fornecedor_id = ?", (id_,))
        con.execute("UPDATE produtos SET fornecedor_id = NULL WHERE fornecedor_id = ?", (id_,))
    if tabela == "clientes":
        con.execute("DELETE FROM contatos_cliente WHERE cliente_id = ?", (id_,))
        con.execute("DELETE FROM referencias_cliente WHERE cliente_id = ?", (id_,))


def excluir(con, tabela: str, id_: int) -> None:
    """Exclui só quem nunca foi usado. Com movimentação, manda marcar como inativo (como o original)."""
    _tabela(tabela)
    if con.execute(f"SELECT 1 FROM {tabela} WHERE id = ?", (id_,)).fetchone() is None:
        raise ErroNegocio(f"{ROTULO[tabela]} {id_} não existe")
    em_uso = usos(con, tabela, id_)
    if em_uso:
        raise ErroNegocio(f"não dá para excluir: o {ROTULO[tabela]} {id_} tem " + ", ".join(em_uso)
                          + ". Marque como inativo (Ativo = Não) para parar de usá-lo.")
    soltar(con, tabela, id_)
    con.execute(f"DELETE FROM {tabela} WHERE id = ?", (id_,))
    con.commit()


# campos de cadastro que as telas de venda, compra e busca nunca usam: ficam de fora da lista "leve"
_PESADOS = {"clientes": {"observacoes", "nome_pai", "nome_mae", "nome_conjuge", "profissao", "local_trabalho", "residencia",
                         "renda_mensal", "data_nascimento", "sexo", "estado_civil", "fax", "rg_ie", "pais"},
            "produtos": {"observacoes", "tipo", "complemento",
                         "peso_liquido", "peso_bruto", "escala_relevante", "aviso", "ex_tipi", "cest", "origem",
                         "grupo_beneficio", "grupo_cfop", "grupo_ipi", "grupo_pis", "grupo_cofins", "grupo_icms",
                         "grupo_ibs_cbs", "un_tributavel", "gtin_tributavel", "qtd_tributavel", "valor_pauta"}}


def listar(con, tabela: str, leve: bool = False) -> list[dict]:
    _tabela(tabela)
    ordem = "descricao" if tabela == "produtos" else "nome"
    extra = ", (SELECT nome FROM grupos_clientes g WHERE g.id = c.grupo_id) AS grupo" if tabela == "clientes" else ""
    linhas = [dict(l) for l in con.execute(f"SELECT c.*{extra} FROM {tabela} c ORDER BY {ordem}").fetchall()]
    if leve:
        fora = _PESADOS.get(tabela, set())
        linhas = [{k: v for k, v in l.items() if k not in fora} for l in linhas]
    if tabela == "clientes":  # cliente com conta vencida aparece em vermelho na busca da venda
        atrasados = {r[0] for r in con.execute("SELECT DISTINCT parte FROM titulos WHERE tipo = 'receber' AND quitado = 0 "
                                                "AND vencimento < ?", (date.today().isoformat(),))}
        for c in linhas:
            c["atrasado"] = str(c["id"]) in atrasados
    if tabela == "produtos":
        hoje = date.today().isoformat()
        embalagens: dict[int, list] = {}
        for e in con.execute("SELECT produto_id, nome, fator, preco FROM embalagens ORDER BY fator, id"):
            embalagens.setdefault(e["produto_id"], []).append({"nome": e["nome"], "fator": e["fator"], "preco": e["preco"]})
        vendidos = _vendidos_recentes(con)
        for p in linhas:
            p["preco_vigente"] = preco_vigente(p, hoje)
            p["embalagens"] = embalagens.get(p["id"], [])
            p["vendidos"] = vendidos.get(p["id"], 0)
    return linhas


def _vendidos_recentes(con, dias: int = 180) -> dict[int, float]:
    """Quanto saiu de cada produto nos últimos meses: desempata a busca (o mais vendido aparece primeiro)."""
    desde = (date.today() - timedelta(days=dias)).isoformat()
    return dict(con.execute("SELECT i.produto_id, SUM(i.quantidade) FROM vendas v JOIN itens_venda i ON i.venda_id = v.id "
                            "WHERE v.data >= ? AND v.orcamento = 0 AND v.estornada = 0 GROUP BY i.produto_id", (desde,)).fetchall())


def preco_vigente(produto, hoje: str | None = None) -> float:
    """Preço promocional enquanto vigente e menor que o normal; senão o preço de venda."""
    hoje = hoje or date.today().isoformat()
    promo = produto["preco_promocao"] or 0
    if 0 < promo < produto["preco"] and (not produto["promocao_inicio"] or produto["promocao_inicio"] <= hoje) \
            and (not produto["promocao_fim"] or hoje <= produto["promocao_fim"]):
        return promo
    return produto["preco"]


def margem_para_preco(custo: float, margem_pct: float) -> float:
    """Preço = custo × 100 / (100 − margem): a margem é sobre o preço de venda (como no original)."""
    if not 0 <= margem_pct < 100:
        raise ErroNegocio("a margem de lucro deve estar entre 0 e 99,99%")
    return arredondar(custo * 100 / (100 - margem_pct), 2)


# ---------- contatos e referências do cliente ----------

def extras_cliente(con, cliente_id: int) -> dict:
    return {"contatos": [dict(l) for l in con.execute(
                "SELECT ordem, nome, observacao FROM contatos_cliente WHERE cliente_id = ? ORDER BY ordem, id", (cliente_id,))],
            "referencias": [dict(l) for l in con.execute(
                "SELECT nome, telefone, observacao FROM referencias_cliente WHERE cliente_id = ? ORDER BY id", (cliente_id,))]}


def salvar_extras_cliente(con, cliente_id: int, contatos: list[dict], referencias: list[dict]) -> None:
    """Troca todos os contatos e referências do cliente (a tela manda a lista inteira)."""
    if con.execute("SELECT 1 FROM clientes WHERE id = ?", (cliente_id,)).fetchone() is None:
        raise ErroNegocio(f"cliente {cliente_id} não existe")
    if len(contatos) > 50 or len(referencias) > 50:
        raise ErroNegocio("no máximo 50 contatos e 50 referências")
    limpa = lambda v: " ".join(str(v or "").split()) or None  # noqa: E731
    with con:
        con.execute("DELETE FROM contatos_cliente WHERE cliente_id = ?", (cliente_id,))
        con.execute("DELETE FROM referencias_cliente WHERE cliente_id = ?", (cliente_id,))
        for n, c in enumerate(contatos, start=1):
            if not limpa(c.get("nome")):
                raise ErroNegocio("todo contato precisa de nome")
            con.execute("INSERT INTO contatos_cliente (cliente_id, ordem, nome, observacao) VALUES (?,?,?,?)",
                        (cliente_id, int(c.get("ordem") or n), limpa(c["nome"]), limpa(c.get("observacao"))))
        for r in referencias:
            if not limpa(r.get("nome")):
                raise ErroNegocio("toda referência precisa de nome")
            con.execute("INSERT INTO referencias_cliente (cliente_id, nome, telefone, observacao) VALUES (?,?,?,?)",
                        (cliente_id, limpa(r["nome"]), limpa(r.get("telefone")), limpa(r.get("observacao"))))
        pessoa = con.execute("SELECT pessoa_id FROM clientes WHERE id = ?", (cliente_id,)).fetchone()[0]
        if pessoa:  # a ficha em Pessoas mostra os mesmos
            for tabela, campos in (("contatos", "ordem, nome, observacao"), ("referencias", "nome, telefone, observacao")):
                con.execute(f"DELETE FROM pessoa_{tabela} WHERE pessoa_id = ?", (pessoa,))
                con.execute(f"INSERT INTO pessoa_{tabela} (pessoa_id, {campos}) SELECT ?, {campos} FROM {tabela}_cliente WHERE cliente_id = ? ORDER BY id",
                            (pessoa, cliente_id))


def detalhe_produto(con, produto_id: int) -> dict:
    """O que a ficha do produto mostra além dos campos: última compra e o preço do produto em cada tabela de preços."""
    from opensac_core import tabelas_preco
    p = con.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if p is None:
        raise ErroNegocio(f"produto {produto_id} não existe")
    c = con.execute("SELECT c.data, i.quantidade, i.custo_unitario FROM itens_compra i JOIN compras c ON c.id = i.compra_id "
                    "WHERE i.produto_id = ? AND c.estornada = 0 AND c.concluida = 1 ORDER BY c.data DESC, c.id DESC LIMIT 1", (produto_id,)).fetchone()
    tabelas = []
    for t in tabelas_preco.listar(con, so_ativas=True):
        preco = tabelas_preco.preco_sem_promocao(con, t["id"], p)
        coef = promocoes.coeficientes(con, t["id"], produto_id=produto_id).get(produto_id)
        tabelas.append({"id": t["id"], "nome": t["nome"], "desconto": abs(min(t["ajuste_pct"], 0)), "acrescimo": max(t["ajuste_pct"], 0),
                        "preco_tabela": preco, "preco_promocao": arredondar(preco * coef, 2) if coef else 0})
    return {"ultima_compra": dict(c) if c else None, "tabelas": tabelas}
