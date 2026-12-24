"""Ferramentas > OpenSAC Portátil (no original: Integração com Vendor), do nosso jeito.

Escritório -> vendedor: um arquivo por vendedor com clientes, produtos e as regras dele (desconto máximo,
cadastrar clientes, alterar preços, alterar data, ver custo, senha). Vendedor -> escritório: clientes novos e
pedidos. Os pedidos entram como vendas NÃO CONCLUÍDAS (Vendas > Opções > Concluir), com as condições nas
observações; cliente já cadastrado nunca é alterado por aqui.

Cada vendedor tem uma chave própria: o arquivo de volta vem assinado com ela, então o arquivo de um vendedor não
entra como se fosse de outro (nem alterado no caminho).

Número da venda, como no original: o pedido entra como uma venda à parte, com o próximo número da loja (e continua com
ele ao concluir). De qual pedido ela veio fica em vendas_importadas, com o uuid que o Portátil dá a cada pedido: importar
de novo o mesmo arquivo não duplica nada."""
import hashlib
import hmac
import json
import math
import secrets
from datetime import date, datetime, timedelta

from opensac_core.servicos import ErroNegocio

FORMATO_IDA, FORMATO_VOLTA = "opensac-vendedor", "opensac-pedidos"
# as mesmas opções (e os mesmos padrões) da janela de exportação do original; validade_dias 0 = sem vencimento (nosso)
OPCOES = {"desconto_max": 0.0, "cadastrar_clientes": True, "preco_menor": False, "preco_maior": False, "alterar_data": False,
          "ver_custo": False, "todas_tabelas": False, "validade_dias": 30, "clientes": "todos", "produtos": "todos", "estoque": "todos"}
_LISTAS = {"clientes": ("todos", "vinculados", "sem_outros"), "produtos": ("todos", "vinculados", "sem_outros"),
           "estoque": ("todos", "positivo", "disponivel")}
_CAMPOS_CLIENTE = ("id", "nome", "documento", "telefone", "celular", "email", "logradouro", "numero", "bairro",
                   "localidade", "uf", "cep", "limite_credito")
_NOVO_CLIENTE = ("nome", "documento", "telefone", "celular", "email", "logradouro", "numero", "bairro", "localidade", "uf", "cep")


def _tabela(con):
    # token_hmac: o nome com "token" deixa a coluna fora da Consulta SQL / Filtro SQL
    con.execute("CREATE TABLE IF NOT EXISTS vendedores_externos (vendedor_id INTEGER PRIMARY KEY REFERENCES vendedores(id), "
                "token_hmac TEXT NOT NULL, opcoes TEXT NOT NULL, exportado_em TEXT)")
    # cliente novo já importado (mandar o arquivo de novo não cadastra outra vez, mesmo sem CPF/CNPJ)
    con.execute("CREATE TABLE IF NOT EXISTS vendedores_externos_clientes (vendedor_id INTEGER NOT NULL, ref TEXT NOT NULL, "
                "cliente_id INTEGER NOT NULL, PRIMARY KEY (vendedor_id, ref))")


def assinar(dados: dict, chave: str) -> str:
    corpo = json.dumps({k: v for k, v in dados.items() if k != "assinatura"}, sort_keys=True, ensure_ascii=False)
    return hmac.new(chave.encode(), corpo.encode(), hashlib.sha512).hexdigest()


def hash_senha(senha: str, sal: str) -> str:
    return hashlib.pbkdf2_hmac("sha512", senha.encode(), sal.encode(), 200_000).hex()


def _opcoes(entrada: dict | None) -> dict:
    entrada = dict(entrada or {})
    if "alterar_precos" in entrada:  # arquivo gerado antes de separar "para menor" e "para maior"
        entrada = {"preco_menor": entrada["alterar_precos"], "preco_maior": entrada["alterar_precos"], **entrada}
    for antiga, nova in (("so_clientes_vinculados", "clientes"), ("so_produtos_vinculados", "produtos")):
        if entrada.get(antiga):
            entrada.setdefault(nova, "vinculados")
    if "validade_dias" not in entrada and "alterar_precos" in entrada:
        entrada["validade_dias"] = 0
    o = {**OPCOES, **{k: v for k, v in entrada.items() if k in OPCOES}}
    try:
        o["desconto_max"] = float(str(o["desconto_max"]).replace(",", "."))
        o["validade_dias"] = int(str(o["validade_dias"]).strip() or 0)
    except ValueError:
        raise ErroNegocio("desconto máximo ou validade inválidos: use só números") from None
    if not 0 <= o["validade_dias"] <= 365:
        raise ErroNegocio("validade dos dados: de 1 a 365 dias (0 = não vence)")
    for k, aceitos in _LISTAS.items():
        if o[k] not in aceitos:
            raise ErroNegocio(f"opção inválida em {k}")
    if not 0 <= o["desconto_max"] <= 100:
        raise ErroNegocio("desconto máximo: de 0 a 100%")
    for k in ("cadastrar_clientes", "preco_menor", "preco_maior", "alterar_data", "ver_custo", "todas_tabelas"):
        o[k] = bool(o[k]) and o[k] not in ("0", "false")
    return o


def configuracao_salva(con, vendedor_id: int) -> dict:
    _tabela(con)
    r = con.execute("SELECT opcoes, exportado_em FROM vendedores_externos WHERE vendedor_id = ?", (vendedor_id,)).fetchone()
    return {**_opcoes(json.loads(r[0]) if r else None), "exportado_em": r[1] if r else None}


def _produtos(con, vendedor_id: int, o: dict) -> list[dict]:
    from opensac_core import configuracao
    from opensac_core.cadastros import preco_vigente
    onde = {"vinculados": " AND id IN (SELECT produto_id FROM produto_vendedores WHERE vendedor_id = :v)",
            "sem_outros": " AND (id IN (SELECT produto_id FROM produto_vendedores WHERE vendedor_id = :v) "
                          "OR id NOT IN (SELECT produto_id FROM produto_vendedores))"}.get(o["produtos"], "")
    # disponível = estoque menos o que já está nas vendas em aberto, como no original
    abertas = dict(con.execute("SELECT i.produto_id, SUM(i.quantidade) FROM itens_venda i JOIN vendas v ON v.id = i.venda_id WHERE v.orcamento = 1 "
                               "AND v.pendente = 1 AND v.convertido_em IS NULL AND v.estornada = 0 GROUP BY i.produto_id").fetchall())
    trava_promo = configuracao.obter(con, "venda_bloquear_desc_promo") == "1"
    saida = []
    for p in con.execute(f"SELECT * FROM produtos WHERE ativo = 1{onde} ORDER BY descricao", {"v": vendedor_id}):
        disponivel = round(p["estoque"] - abertas.get(p["id"], 0), 6)
        if not p["servico"] and {"positivo": p["estoque"], "disponivel": disponivel}.get(o["estoque"], 1) <= 0:
            continue
        preco = preco_vigente(p)
        saida.append({"id": p["id"], "codigo": p["codigo"], "descricao": p["descricao"], "unidade": p["unidade"], "preco": preco,
                      "estoque": disponivel if o["estoque"] == "disponivel" else p["estoque"],
                      **({"custo": p["custo"]} if o["ver_custo"] else {}),
                      **({"servico": 1} if p["servico"] else {}),
                      **({"sem_desconto": True} if trava_promo and preco < p["preco"] else {})})
    return saida


def _tabelas(con, produtos: list[dict]) -> list[dict]:
    from opensac_core import tabelas_preco
    ids = {p["id"] for p in produtos}
    return [{"id": t["id"], "nome": t["nome"], "precos": {str(p["produto_id"]): p["preco"] for p in tabelas_preco.obter(con, t["id"])["produtos"]
                                                          if p["produto_id"] in ids}}
            for t in tabelas_preco.listar(con, so_ativas=True)]


def _limites(con) -> dict:
    """Tamanho dos textos e regras gerais da loja: o Portátil confere na hora, para o pedido não ser recusado na volta."""
    from opensac_core import configuracao
    com_limite = configuracao.obter(con, "textos_limite_original") == "1"
    return {"observacao": configuracao.limite_texto(con, "venda_obs"),
            "cliente": {k: v for k, v in configuracao.LIMITES_CADASTRO["pessoa"].items() if k in _NOVO_CLIENTE} if com_limite else {},
            "preco_zerado": configuracao.obter(con, "orcamento_preco_zerado") == "1"}


def exportar(con, vendedor_id: int, opcoes: dict | None = None, senha: str = "", empresa: str = "") -> tuple[str, bytes]:
    """Gera o arquivo do vendedor: (nome sugerido, conteúdo). A chave dele é criada na 1ª vez e reaproveitada."""
    _tabela(con)
    vend = con.execute("SELECT id, nome, ativo FROM vendedores WHERE id = ?", (vendedor_id,)).fetchone()
    if vend is None:
        raise ErroNegocio(f"o vendedor {vendedor_id} não existe")
    if not vend["ativo"]:
        raise ErroNegocio(f"o vendedor {vend['nome']} está inativo")
    o = _opcoes(opcoes)
    from opensac_core import configuracao
    if not o["preco_menor"]:  # o limite do vendedor nunca passa do limite geral da loja
        o["desconto_max"] = min(o["desconto_max"], float(configuracao.obter(con, "venda_desconto_maximo")))
    linha = con.execute("SELECT token_hmac FROM vendedores_externos WHERE vendedor_id = ?", (vendedor_id,)).fetchone()
    chave = linha[0] if linha else secrets.token_hex(32)
    agora = datetime.now().isoformat(timespec="seconds")
    con.execute("INSERT INTO vendedores_externos (vendedor_id, token_hmac, opcoes, exportado_em) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(vendedor_id) DO UPDATE SET opcoes = excluded.opcoes, exportado_em = excluded.exportado_em",
                (vendedor_id, chave, json.dumps(o), agora))
    clientes = [{k: c[k] for k in _CAMPOS_CLIENTE if k in c.keys()}
                for c in con.execute("SELECT * FROM clientes WHERE ativo = 1" + {
                    "vinculados": " AND vendedor_vinculado = :v",
                    "sem_outros": " AND (vendedor_vinculado IS NULL OR vendedor_vinculado = :v)"}.get(o["clientes"], "") + " ORDER BY nome",
                    {"v": vendedor_id})]
    produtos = _produtos(con, vendedor_id, o)
    if not produtos:
        raise ErroNegocio("nenhum produto para levar com estas opções (confira “Exportar produtos” e “Estoque de produtos”)")
    sal = secrets.token_hex(8)
    # as chaves antigas (alterar_precos) vão junto para um Portátil ainda não atualizado continuar abrindo o arquivo
    regras = {**o, "alterar_precos": o["preco_menor"] and o["preco_maior"]}
    dados = {"formato": FORMATO_IDA, "versao": 2, "empresa": empresa, "gerado_em": agora,
             "vendedor": {"id": vend["id"], "nome": vend["nome"]}, "chave": chave, "opcoes": regras, "limites": _limites(con),
             "vence_em": (date.today() + timedelta(days=o["validade_dias"])).isoformat() if o["validade_dias"] else None,
             "tabelas": _tabelas(con, produtos) if o["todas_tabelas"] else [],
             "senha": {"sal": sal, "hash": hash_senha(senha, sal)} if senha else None,
             "clientes": clientes, "produtos": produtos}
    dados["assinatura"] = assinar(dados, chave)
    con.commit()
    nome = f"OpenSAC - {vend['nome']} - {date.today().strftime('%Y-%m-%d')}.osv"
    return "".join(ch for ch in nome if ch not in '\\/:*?"<>|'), json.dumps(dados, ensure_ascii=False).encode()


def ler_arquivo(conteudo: bytes, formato: str) -> dict:
    try:
        dados = json.loads(conteudo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ErroNegocio("arquivo inválido: não é um arquivo do vendedor externo do OpenSAC") from None
    if not isinstance(dados, dict) or dados.get("formato") != formato:
        raise ErroNegocio("arquivo errado: escolha o arquivo " + ("de pedidos (.osp) que o vendedor mandou"
                                                                 if formato == FORMATO_VOLTA else "do vendedor (.osv)"))
    return dados


def _cliente_novo(con, c: dict, opcoes: dict) -> tuple[int, bool]:
    """(id, criado?). Mesmo CPF/CNPJ de um cliente já cadastrado: usa ele, sem alterar nada."""
    from opensac_core import servicos
    doc = str(c.get("documento") or "").strip()
    digitos = "".join(ch for ch in doc if ch.isdigit())
    if digitos:
        existente = con.execute("SELECT id FROM clientes WHERE ativo = 1 AND REPLACE(REPLACE(REPLACE(documento, '.', ''), '-', ''), '/', '') = ?",
                                (digitos,)).fetchone()
        if existente:
            return existente[0], False
    if not opcoes["cadastrar_clientes"]:
        raise ErroNegocio(f"o vendedor não tem permissão para cadastrar clientes ({c.get('nome', '')})")
    extras = {k: str(c[k]).strip() for k in _NOVO_CLIENTE if k not in ("nome", "documento", "email") and c.get(k)}
    cid = servicos.cadastrar_cliente(con, str(c.get("nome") or "").strip(), doc or None, c.get("email") or None, **extras)
    return cid, True


def importar(con, conteudo: bytes) -> dict:
    """Importa o arquivo de pedidos do vendedor. Devolve {vendedor, clientes_novos, pedidos, repetidos, vendas, falhas}.
    Como no original ("Importado parcialmente"), um pedido com problema não segura os outros: ele fica em `falhas`, e
    importar o mesmo arquivo depois de resolver traz só o que faltou."""
    from opensac_core import servicos
    _tabela(con)
    dados = ler_arquivo(conteudo, FORMATO_VOLTA)
    try:
        vid = int(dados.get("vendedor_id"))
    except (TypeError, ValueError):
        raise ErroNegocio("arquivo sem o vendedor") from None
    reg = con.execute("SELECT token_hmac, opcoes FROM vendedores_externos WHERE vendedor_id = ?", (vid,)).fetchone()
    if reg is None:
        raise ErroNegocio(f"o vendedor {vid} nunca recebeu arquivo daqui: exporte para ele primeiro")
    if not hmac.compare_digest(str(dados.get("assinatura") or ""), assinar(dados, reg[0])):
        raise ErroNegocio("este arquivo não é deste vendedor ou foi alterado depois de gerado: peça um novo")
    opcoes = _opcoes(json.loads(reg[1]))
    refs, novos, sem_cadastro = {}, 0, {}
    for c in dados.get("clientes_novos") or []:
        ref = str(c.get("ref"))
        ja = con.execute("SELECT cliente_id FROM vendedores_externos_clientes WHERE vendedor_id = ? AND ref = ?", (vid, ref)).fetchone()
        if ja:
            refs[ref] = ja[0]
            continue
        try:
            refs[ref], criado = _cliente_novo(con, c, opcoes)
        except ErroNegocio as e:
            sem_cadastro[ref] = f"cliente novo {c.get('nome', '')}: {e}"
            continue
        novos += criado
        con.execute("INSERT INTO vendedores_externos_clientes VALUES (?, ?, ?)", (vid, ref, refs[ref]))
    con.commit()
    vendas, repetidos, falhas = [], 0, []
    for p in dados.get("pedidos") or []:
        # uuid = identidade do pedido, como no original; arquivo de versão antiga só tem o número
        identidade = str(p.get("uuid") or f"vendedor-{vid}-{p.get('numero')}")
        if con.execute("SELECT 1 FROM vendas_importadas WHERE uuid = ?", (identidade,)).fetchone():
            repetidos += 1
            continue
        try:
            if str(p.get("cliente_ref")) in sem_cadastro:
                raise ErroNegocio(sem_cadastro[str(p["cliente_ref"])])
            cliente = refs.get(str(p.get("cliente_ref"))) if p.get("cliente_ref") else p.get("cliente_id")
            tabela = int(p["tabela_id"]) if opcoes["todas_tabelas"] and p.get("tabela_id") else None
            venda = servicos.registrar_venda(
                con, cliente, [_item(con, i, opcoes, tabela) for i in p.get("itens") or []], orcamento=True, pendente=True, vendedor_id=vid,
                chave=identidade, data=str(date.fromisoformat(p["data"])) if opcoes["alterar_data"] and p.get("data") else None, tabela_id=tabela,
                observacoes=_observacao(con, p), preco_livre=opcoes["preco_menor"],
                desc_max_usuario=None if opcoes["preco_menor"] else opcoes["desconto_max"])
        except (ErroNegocio, KeyError, TypeError, ValueError) as e:
            con.rollback()
            falhas.append({"pedido": p.get("numero"), "erro": str(e) if isinstance(e, ErroNegocio) else "dados do pedido incompletos"})
            continue
        con.execute("INSERT INTO vendas_importadas VALUES (?, ?, ?, ?, ?)",
                    (venda, vid, str(p.get("numero")), identidade, datetime.now().isoformat(timespec="seconds")))
        con.commit()
        vendas.append(venda)
    return {"vendedor": vid, "clientes_novos": novos, "pedidos": len(vendas), "repetidos": repetidos, "vendas": vendas, "falhas": falhas}


def _item(con, i: dict, opcoes: dict, tabela: int | None) -> tuple:
    """(produto, quantidade, preço, desconto). Preço diferente do da loja só entra com a permissão (para menor / para maior);
    sem ela vale o de hoje, com o mesmo desconto em % que o vendedor deu."""
    from opensac_core import servicos
    pid, q, desconto = int(i["produto_id"]), float(i["quantidade"]), float(i.get("desconto") or 0)
    prod = con.execute("SELECT * FROM produtos WHERE id = ?", (pid,)).fetchone()
    if prod is None:
        raise ErroNegocio(f"o produto {pid} não existe mais")
    da_loja = servicos._preco_padrao(con, pid, prod, None, tabela)
    pedido = float(i["preco"]) if i.get("preco") is not None else da_loja
    livre = opcoes["preco_menor"] if pedido < da_loja else opcoes["preco_maior"]
    preco = pedido if livre and abs(pedido - da_loja) >= 0.005 else da_loja
    if preco != pedido and 0 < desconto <= pedido * q:
        desconto = round(desconto / (pedido * q) * (preco * q), 2)
    teto = math.floor(round(opcoes["desconto_max"] * preco * q, 4) + 1e-6) / 100
    if not opcoes["preco_menor"] and 0 < desconto - teto < 0.011:
        desconto = teto  # 5% de 9,99 dá 0,4995: o centavo arredondado para cima passaria do limite
    return pid, q, preco if preco != da_loja else None, desconto


def _observacao(con, p: dict) -> str:
    """Pedido, condições e observações, cortado no tamanho do campo: o texto inteiro não pode segurar o pedido."""
    from opensac_core import configuracao
    obs = " · ".join(x for x in (f"Pedido {p.get('numero')}", str(p.get("condicoes") or "").strip(), str(p.get("observacoes") or "").strip()) if x)
    return obs[:configuracao.limite_texto(con, "venda_obs") or len(obs)]


def importadas(con, limite: int = -1) -> list[dict]:
    """Vendas > Consultas > Vendas importadas (as mais novas primeiro)."""
    return [dict(r) for r in con.execute(
        "SELECT v.id, v.data, v.total, v.pendente, v.orcamento, v.convertido_em, v.estornada, v.observacoes, i.pedido, i.importado_em, "
        "COALESCE(c.nome, '') cliente, COALESCE(d.nome, '') vendedor FROM vendas_importadas i JOIN vendas v ON v.id = i.venda_id "
        "LEFT JOIN clientes c ON c.id = v.cliente_id LEFT JOIN vendedores d ON d.id = v.vendedor_id "
        "ORDER BY v.id DESC LIMIT ?", (int(limite),))]
