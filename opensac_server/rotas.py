"""Tabela de rotas da API: cada rota declara método, caminho e permissão num lugar só.

Assim nenhuma rota nova fica sem permissão: quem não está na tabela responde 404.
Cada função recebe um `Pedido` e devolve (código HTTP, dados) ou um `Arquivo`.
"""
import base64
import copy
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from opensac_core import (
    acesso,
    acesso_remoto,
    backup,
    bancario,
    bobina,
    boleto_internet,
    boleto_pdf,
    boletos,
    cadastros,
    caixa,
    cartoes,
    catalogo,
    cheques,
    conferencia,
    configuracao,
    contas,
    copia_terminal,
    cupom,
    devolucoes,
    diagnostico,
    embalagens,
    etiquetas,
    filtro_sql,
    financeiro,
    formularios,
    impressao_remota,
    integracoes,
    inventario,
    listas,
    logo,
    notificacoes,
    pdf,
    pessoas,
    pix,
    primeiros_passos,
    promocoes,
    ramos,
    relatorios,
    relatorios_gerais,
    seguranca,
    servicos,
    tabelas_preco,
    tecnobyte,
    tef,
    transporte_compra,
    usuarios,
    vinculos_produto,
    vinculos_vendedor,
)
from opensac_core.db import conectar
from opensac_core.dinheiro import num_txt, reais
from opensac_core.servicos import ErroNegocio

QUALQUER_LOGADO = ""  # rota aberta a qualquer usuário com sessão válida


@dataclass
class Arquivo:
    dados: bytes
    nome: str
    tipo: str = "application/pdf"


@dataclass
class Pedido:
    con: object
    sessao: object
    estado: object
    origem: str
    corpo: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)
    copia: object = None  # Tecnobyte ao vivo: a cópia que o app consulta (nas rotas que ficam no banco daqui)

    def auditar(self, acao: str, detalhe: str = "") -> None:
        seguranca.registrar_auditoria(self.con, self.sessao.login, acao, detalhe, self.origem)

    def opcional(self, campo: str) -> str | None:
        valor = self.corpo.get(campo)
        valor = str(valor).strip() if valor is not None else ""
        return valor or None

    def inteiro_ou_nada(self, campo: str) -> int | None:
        valor = self.corpo.get(campo)
        return int(valor) if valor not in (None, "") else None


ROTAS: dict[tuple[str, str], tuple[str, Callable]] = {}


def rota(metodo: str, caminho: str, permissao: str):
    assert isinstance(permissao, str), caminho  # alternativas vão no mesmo texto: "a|b"

    def registrar(funcao):
        ROTAS[(metodo, caminho)] = (permissao, funcao)
        return funcao
    return registrar


# ---------- sessão ----------

@rota("POST", "/api/logout", QUALQUER_LOGADO)
def _logout(p: Pedido):  # atendido pelo próprio servidor (precisa do token); fica aqui para constar na tabela
    raise NotImplementedError

@rota("POST", "/api/trocar-senha", QUALQUER_LOGADO)
def _trocar_senha(p: Pedido):
    login = p.sessao.login
    if not servicos.autenticar(p.con, login, str(p.corpo.get("atual", ""))):
        p.auditar("troca-senha-recusada")
        return 401, {"erro": "senha atual incorreta"}
    servicos.trocar_senha(p.con, login, str(p.corpo.get("nova", "")))
    p.estado.revogar_usuario(login)  # derruba todas as sessões abertas
    p.auditar("troca-senha")
    return 200, {"ok": True}


@rota("POST", "/api/sair-todos", QUALQUER_LOGADO)
def _sair_todos(p: Pedido):
    alvo = p.opcional("login") or p.sessao.login
    if alvo != p.sessao.login and not seguranca.pode(p.sessao.permissoes, "usuarios:gerenciar"):
        p.auditar("sair-todos-recusado", alvo)
        return 403, {"erro": "só o admin pode derrubar as sessões de outro usuário"}
    p.estado.revogar_usuario(alvo)
    p.auditar("sair-todos", alvo)
    return 200, {"ok": True}


# ---------- cadastros (mesmo padrão em todos) ----------

# Listas grandes (20 mil produtos) custam ~200 ms de processador em máquina rápida e vários segundos num Celeron;
# cada terminal pede de novo a cada tela aberta. Guarda a última resposta e só refaz depois de uma alteração.
MUDANCAS = [0]            # o servidor soma 1 a cada POST (qualquer alteração passa por ali)
_CACHE_LISTAS: dict = {}


def _marca_do_banco(estado) -> tuple:
    """Pega alteração feita fora do servidor (restaurar backup, outro programa): tamanho e hora do arquivo do banco."""
    marca = []
    for sufixo in ("", "-wal"):
        try:
            st = os.stat(estado.caminho_banco + sufixo)
            marca.append((st.st_mtime_ns, st.st_size))
        except OSError:
            marca.append(None)
    return tuple(marca)


def estado_da_copia(estado, arquivo: str):
    """O mesmo servidor, mas com o banco apontando para a cópia do Tecnobyte (listas guardadas, filtro SQL)."""
    outro = copy.copy(estado)
    outro.caminho_banco = arquivo
    return outro


def _quem(p: Pedido) -> tuple:
    return p.con, p.sessao.login, p.sessao.permissoes


def _conferir_venda(p: Pedido, venda_id: int, devolucao: bool = False) -> None:
    """Quem não pode ver as vendas dos outros vendedores não abre, não imprime e não mexe nelas."""
    vinculos_vendedor.conferir_venda(*_quem(p), venda_id, devolucao)


def _filtro_da_lista(p: Pedido) -> dict:
    """“Filtrar por…” das listas de movimento: texto, campo e período."""
    return {k: p.query.get(k, "") for k in ("texto", "campo", "de", "ate")} | {"limite": _limite(p)}


def _limite(p: Pedido, padrao: int = 200) -> int:
    """?limite= das listas grandes (“Mostrar mais” pede de novo com um número maior; 0 = todas)."""
    pedido = p.query.get("limite", "")
    return (int(pedido) or -1) if pedido.isdigit() and len(pedido) < 10 else padrao


def _filtro_devolucoes(p: Pedido) -> tuple[str, list]:
    onde, args = vinculos_vendedor.filtro_vendas(*_quem(p))
    proprio = vinculos_vendedor.restrito(*_quem(p), "devolucoes")
    return (onde, args) if proprio is None else (" AND ".join(filter(None, (onde, "v.vendedor_id = ?"))), [*args, proprio])


_COM_CAMPOS = {"produtos": "produto", "clientes": "cliente"}


def _campos_do_corpo(p: Pedido, onde: str | None, corpo: dict) -> dict[int, str]:
    """Tira do corpo os campos do ramo ({"extras": {campo: valor}}), já conferidos: erro aqui não deixa nada gravado pela metade."""
    extras = corpo.pop("extras", None)
    return ramos.conferir(p.con, onde, extras) if onde and extras else {}


def _registrar_cadastro(tabela: str) -> None:
    rotulo = cadastros.ROTULO[tabela]

    def listar(p: Pedido):
        leve = p.query.get("leve") == "1"
        pode_custo = seguranca.pode(p.sessao.permissoes, "produtos:editar")
        inativos = tabela != "produtos" or seguranca.pode(p.sessao.permissoes, "produtos:ver-inativos")
        vendedor = vinculos_produto.vendedor_restrito(p.con, p.sessao.login, p.sessao.permissoes) if tabela == "produtos" else None
        if tabela == "clientes":
            vendedor = vinculos_vendedor.restrito(*_quem(p), "clientes")
        chave = (tabela, leve, pode_custo, inativos, vendedor, date.today().isoformat(), p.estado.caminho_banco)
        marca = (MUDANCAS[0], _marca_do_banco(p.estado))
        guardado = _CACHE_LISTAS.get(chave)
        if guardado and guardado[0] == marca:
            return 200, guardado[1]
        dados = cadastros.listar(p.con, tabela, leve=leve)
        if not inativos:
            dados = [d for d in dados if d.get("ativo", 1)]
        if vendedor is not None:  # só os produtos (ou clientes) vinculados ao vendedor deste usuário
            livres = (vinculos_vendedor.clientes_visiveis if tabela == "clientes" else vinculos_produto.visiveis)(p.con, vendedor)
            dados = [d for d in dados if d["id"] in livres]
        if (onde := _COM_CAMPOS.get(tabela)) and (textos := ramos.textos(p.con, onde)):  # tamanho, cor, peça...: entram na busca da lista
            for d in dados:
                if d["id"] in textos:
                    d["extras_texto"] = textos[d["id"]]
        if tabela == "produtos" and not pode_custo:
            for d in dados:
                d.pop("custo", None)  # custo é informação sensível: só quem edita produtos vê
        if len(_CACHE_LISTAS) > 12:
            _CACHE_LISTAS.clear()
        _CACHE_LISTAS[chave] = (marca, dados)
        return 200, dados

    def criar(p: Pedido):
        corpo = dict(p.corpo)
        extras = _campos_do_corpo(p, _COM_CAMPOS.get(tabela), corpo)
        estoque = float(corpo.pop("estoque", 0) or 0) if tabela == "produtos" else 0
        if estoque < 0:
            raise ErroNegocio("estoque não pode ser negativo")
        if estoque:
            servicos.conferir_limites("estoque", estoque)
        novo = cadastros.criar(p.con, tabela, corpo)
        pessoas.refletir_do_papel(p.con, tabela, novo, "criar")
        if extras:
            ramos.gravar(p.con, _COM_CAMPOS[tabela], novo, extras)
        if estoque:
            servicos.ajustar_estoque(p.con, novo, estoque, p.sessao.login, "estoque inicial")  # sem isto o movimento não fecha com o estoque
        p.auditar(f"{rotulo}-criado", f"id {novo}")
        return 201, {"id": novo}

    def atualizar(p: Pedido):
        id_ = int(p.corpo["id"])
        if tabela == "clientes":
            vinculos_vendedor.conferir_cliente(*_quem(p), id_)
        corpo = {k: v for k, v in p.corpo.items() if k != "id"}
        extras = _campos_do_corpo(p, _COM_CAMPOS.get(tabela), corpo)
        if corpo:
            cadastros.atualizar(p.con, tabela, id_, corpo)
        if extras:
            ramos.gravar(p.con, _COM_CAMPOS[tabela], id_, extras)
        pessoas.refletir_do_papel(p.con, tabela, id_, "alterar")
        p.auditar(f"{rotulo}-alterado", f"id {id_}")
        return 200, {"ok": True}

    def excluir(p: Pedido):
        id_ = int(p.corpo["id"])
        if tabela == "clientes":
            vinculos_vendedor.conferir_cliente(*_quem(p), id_)
        ficha = p.con.execute(f"SELECT pessoa_id FROM {tabela} WHERE id = ?", (id_,)).fetchone() if tabela != "produtos" else None
        cadastros.excluir(p.con, tabela, id_)
        pessoas.perdeu_papel(p.con, tabela, ficha and ficha[0])
        p.auditar(f"{rotulo}-excluido", f"id {id_}")
        return 200, {"ok": True}

    rota("GET", f"/api/{tabela}", f"{tabela}:ver")(listar)
    rota("POST", f"/api/{tabela}", f"{tabela}:editar")(criar)
    rota("POST", f"/api/{tabela}/atualizar", f"{tabela}:editar")(atualizar)
    rota("POST", f"/api/{tabela}/excluir", f"{tabela}:excluir")(excluir)


for _tabela in cadastros.CAMPOS:
    _registrar_cadastro(_tabela)


# ---------- Pessoas: ficha única (cliente, fornecedor, vendedor, transportador) ----------
def _sem_permissao_nos_papeis(p: Pedido, papeis, acao: str = "editar"):
    """Quem não pode editar fornecedores não pode criar um fornecedor por aqui."""
    for papel in papeis:
        tabela = pessoas.TABELA_DO_PAPEL[papel]
        permissao = f"{tabela}:{acao}"
        if seguranca.pode(p.sessao.permissoes, permissao) or (tabela == "transportadores" and
                                                                  seguranca.pode(p.sessao.permissoes, "fornecedores:editar")):
            continue
        return 403, {"erro": f"você não tem permissão para {acao} {papel}"}
    return None


def _papeis_pedidos(corpo: dict) -> list[str]:
    return [papel for papel in pessoas.PAPEIS if str(corpo.get(papel, "")).strip().lower() in ("1", "sim", "true")]


@rota("GET", "/api/pessoas", "clientes:ver")
def _listar_pessoas(p: Pedido):
    if p.query.get("id"):
        vinculos_vendedor.conferir_pessoa(*_quem(p), int(p.query["id"]))
        return 200, pessoas.obter(p.con, int(p.query["id"]))
    return 200, _sem_clientes_dos_outros(p, pessoas.listar(p.con))


def _sem_clientes_dos_outros(p: Pedido, linhas: list[dict], campo: str = "id") -> list[dict]:
    vendedor = vinculos_vendedor.restrito(*_quem(p), "clientes")
    if vendedor is None:
        return linhas
    fora = vinculos_vendedor.pessoas_escondidas(p.con, vendedor)
    return [l for l in linhas if l[campo] not in fora]


@rota("GET", "/api/pessoas/telefones", "vendas:ver")
def _lista_telefonica(p: Pedido):
    return 200, _sem_clientes_dos_outros(p, pessoas.lista_telefonica(p.con), "pessoa_id")


@rota("GET", "/api/pessoas/localizar", "vendas:ver")
def _localizar_pessoas(p: Pedido):
    papel = p.query.get("papel", "cliente")
    linhas = pessoas.localizar(p.con, papel)
    return 200, _sem_clientes_dos_outros(p, linhas, "pessoa_id") if papel == "cliente" else linhas


@rota("POST", "/api/pessoas", "clientes:editar")
def _criar_pessoa(p: Pedido):
    negado = _sem_permissao_nos_papeis(p, _papeis_pedidos(p.corpo))
    if negado:
        return negado
    novo = pessoas.salvar(p.con, dict(p.corpo))
    p.auditar("pessoa-criada", f"id {novo}")
    return 201, {"id": novo}


@rota("POST", "/api/pessoas/atualizar", "clientes:editar")
def _atualizar_pessoa(p: Pedido):
    id_ = int(p.corpo["id"])
    vinculos_vendedor.conferir_pessoa(*_quem(p), id_)
    negado = _sem_permissao_nos_papeis(p, set(_papeis_pedidos(p.corpo)) | set(pessoas.papeis_da_pessoa(p.con, id_)))
    if negado:
        return negado
    dados = {k: v for k, v in p.corpo.items() if k not in ("id", "_era")}
    cadastros.conferir_se_mudou(pessoas.obter(p.con, id_), p.corpo.get("_era"), dados)
    pessoas.salvar(p.con, dados, id_)
    p.auditar("pessoa-alterada", f"id {id_}")
    return 200, {"ok": True}


@rota("POST", "/api/pessoas/excluir", "clientes:editar")
def _excluir_pessoa(p: Pedido):
    id_ = int(p.corpo["id"])
    vinculos_vendedor.conferir_pessoa(*_quem(p), id_)
    negado = _sem_permissao_nos_papeis(p, pessoas.papeis_da_pessoa(p.con, id_), "excluir")
    if negado:
        return negado
    pessoas.excluir(p.con, id_)
    p.auditar("pessoa-excluida", f"id {id_}")
    return 200, {"ok": True}


@rota("GET", "/api/produtos/proximo-codigo", "produtos:ver")
def _proximo_codigo(p: Pedido):
    return 200, {"codigo": servicos.proximo_codigo_produto(p.con)}


@rota("POST", "/api/produtos/conferir-codigo", "produtos:editar")
def _conferir_codigo(p: Pedido):
    codigo = (p.opcional("codigo") or "").upper()
    livre = bool(codigo) and servicos.codigo_produto_livre(p.con, codigo)
    return 200, {"livre": livre, "sugestao": servicos.sugerir_codigo_produto(p.con, codigo)}


@rota("POST", "/api/produtos/estoque", "produtos:estoque")
def _ajustar_estoque(p: Pedido):
    produto_id, novo = int(p.corpo["produto_id"]), float(p.corpo["estoque"])
    antes = servicos.ajustar_estoque(p.con, produto_id, novo, p.sessao.login, str(p.corpo.get("motivo") or "")[:120])
    p.auditar("estoque-ajustado", f"produto {produto_id}: {num_txt(antes)} -> {num_txt(novo)}")
    return 200, {"anterior": antes, "estoque": novo}


@rota("POST", "/api/pessoas/unificar", "clientes:editar")
def _unificar_pessoas(p: Pedido):
    manter, sai = int(p.corpo["manter"]), int(p.corpo["excluir"])
    for pessoa in (manter, sai):
        vinculos_vendedor.conferir_pessoa(*_quem(p), pessoa)
    papeis = set(pessoas.papeis_da_pessoa(p.con, manter)) | set(pessoas.papeis_da_pessoa(p.con, sai))
    negado = _sem_permissao_nos_papeis(p, papeis, "excluir")
    if negado:
        return negado
    r = pessoas.unificar(p.con, manter, sai)
    p.auditar("pessoas-unificadas", f"{sai} ({r['excluida']}) em {manter}; {r['movidos']} registro(s)")
    return 200, r


@rota("POST", "/api/clientes/vincular-vendedor", "clientes:editar")
def _vincular_vendedor(p: Pedido):
    vendedor = p.corpo.get("vendedor_id")
    n = pessoas.vincular_vendedor(p.con, int(vendedor) if vendedor else None, [int(c) for c in p.corpo["clientes"]])
    p.auditar("clientes-vinculados", f"vendedor {vendedor or '-'}: {n} cliente(s)")
    return 200, {"clientes": n}


@rota("GET", "/api/produtos/do-vendedor", "clientes:editar")
def _produtos_do_vendedor(p: Pedido):
    return 200, {"produtos": vinculos_produto.do_vendedor(p.con, int(p.query["vendedor_id"]))}


@rota("POST", "/api/produtos/do-vendedor", "clientes:editar")
def _vincular_produtos(p: Pedido):
    """Produtos vinculados ao vendedor: liga e desliga de uma vez ({vendedor_id, vincular: [ids], desvincular: [ids]})."""
    vendedor = int(p.corpo["vendedor_id"])
    r = vinculos_produto.alterar(p.con, vendedor, p.corpo.get("vincular") or [], p.corpo.get("desvincular") or [])
    p.auditar("produtos-vinculados", f"vendedor {vendedor}: +{r['vinculados']} -{r['desvinculados']}")
    return 200, r


@rota("POST", "/api/produtos/zerar-estoque", "produtos:estoque")
def _zerar_estoque(p: Pedido):
    grupo, fabricante, tudo = p.opcional("grupo") or "", p.opcional("fabricante") or "", bool(p.corpo.get("tudo"))
    n = servicos.zerar_estoque(p.con, grupo, fabricante, tudo, p.sessao.login)
    p.auditar("estoque-zerado", f"{n} produto(s); grupo: {grupo or '-'}; fabricante: {fabricante or '-'}; todos: {tudo}")
    return 200, {"produtos": n}


# ---------- vendas ----------

@rota("GET", "/api/vendas/proximo", "vendas:ver")
def _proximo_numero_venda(p: Pedido):
    if tecnobyte.opcoes(p.con)["mao_dupla"]:  # a sequência é a do Tecnobyte (orçamentos e vendas esperando usam outra faixa)
        ultima = p.con.execute("SELECT COALESCE(MAX(id), 0) FROM vendas WHERE id < 800000000").fetchone()[0]
        return 200, {"numero": max(ultima, p.estado.ponte.ultima_venda) + 1}
    seq = p.con.execute("SELECT seq FROM sqlite_sequence WHERE name = 'vendas'").fetchone()
    ultimo = p.con.execute("SELECT COALESCE(MAX(id), 0) FROM vendas").fetchone()[0]
    return 200, {"numero": max(seq[0] if seq else 0, ultimo) + 1}


@rota("GET", "/api/vendas", "vendas:ver")
def _listar_vendas(p: Pedido):
    q = p.query
    if "id" in q:
        _conferir_venda(p, int(q["id"]))
        return 200, servicos.obter_venda(p.con, int(q["id"]))
    return 200, servicos.listar_vendas(p.con, **_filtro_da_lista(p),
                                         abertas=q.get("abertas") == "1",
                                         so=vinculos_vendedor.filtro_vendas(*_quem(p)))


@rota("GET", "/api/vendas/contagem", "vendas:ver")
def _contar_vendas(p: Pedido):
    return 200, servicos.contar_vendas(p.con, vinculos_vendedor.filtro_vendas(*_quem(p)))


@rota("GET", "/api/vendas/navegar", "vendas:ver")
def _navegar_venda(p: Pedido):
    atual = int(p.query["id"]) if p.query.get("id") else None
    return 200, {"id": servicos.navegar_venda(p.con, atual, p.query.get("direcao", ""),
                                                vinculos_vendedor.filtro_vendas(*_quem(p)))}


@rota("GET", "/api/vendas/aviso-situacao", "vendas:ver")
def _aviso_situacao(p: Pedido):
    return 200, {"aviso": servicos.aviso_situacao(p.con, int(p.query["id"]))}


@rota("POST", "/api/vendas/rascunho", QUALQUER_LOGADO)
def _salvar_rascunho(p: Pedido):
    """Venda em andamento: cópia gravada a cada item (não perde se o programa fechar sem querer)."""
    from opensac_core import rascunhos
    dados = p.corpo.get("dados")
    if not isinstance(dados, dict):
        raise ErroNegocio("rascunho inválido")
    tela = p.opcional("tela") or "vendas"
    precisa = {"compra": "compras:criar", "perda": "estoque:baixar", "consumo": "estoque:baixar", "doacao": "estoque:baixar"}
    if not seguranca.pode(p.sessao.permissoes, precisa.get(tela, "vendas:criar")):
        raise ErroNegocio("você não tem permissão para esta operação")
    rascunhos.salvar(p.con, p.opcional("id") or "", p.sessao.login, tela, dados)
    return 200, {"ok": True}


@rota("POST", "/api/vendas/rascunho/apagar", QUALQUER_LOGADO)
def _apagar_rascunho(p: Pedido):
    from opensac_core import rascunhos
    rascunhos.apagar(p.con, p.opcional("id") or "", p.sessao.login)
    return 200, {"ok": True}


@rota("GET", "/api/vendas/rascunhos", QUALQUER_LOGADO)
def _listar_rascunhos(p: Pedido):
    from opensac_core import rascunhos
    return 200, {"rascunhos": rascunhos.listar(p.con, p.sessao.login, p.query.get("tela") or None)}


def _exigir_troca_de_data(p: Pedido, permissao: str, data: str | None) -> None:
    """Data diferente da de hoje só para quem tem a permissão (como no original)."""
    if data and data[:10] != date.today().isoformat() and not seguranca.pode(p.sessao.permissoes, permissao):
        raise ErroNegocio("você não tem permissão para mudar a data")


@rota("POST", "/api/vendas", "vendas:criar")
def _criar_venda(p: Pedido):
    itens = [(int(i["produto_id"]), float(i["quantidade"]),
              float(i["preco"]) if i.get("preco") is not None else None, float(i.get("desconto") or 0),
              i.get("embalagem") or None, {k: i.get(k) for k in ("comissao", "situacao_tributaria", "icms")})
             for i in p.corpo["itens"]]
    if not itens:
        raise ErroNegocio("a venda precisa de ao menos um item")
    vinculos_produto.conferir(p.con, p.sessao.login, p.sessao.permissoes, [i[0] for i in itens],
                              p.inteiro_ou_nada("origem_id") or p.inteiro_ou_nada("precos_de"))
    vinculos_vendedor.conferir_cliente_da_venda(*_quem(p), p.inteiro_ou_nada("cliente_id"))
    vinculos_vendedor.conferir_cliente(*_quem(p), p.inteiro_ou_nada("cliente_id"))
    if p.inteiro_ou_nada("origem_id"):
        _conferir_venda(p, p.inteiro_ou_nada("origem_id"))
    preco_livre = (configuracao.obter(p.con, "venda_alterar_preco") == "1"
                   and seguranca.pode(p.sessao.permissoes, "vendas:alterar-preco"))
    combinados = servicos.precos_combinados(p.con, p.inteiro_ou_nada("precos_de")) if p.inteiro_ou_nada("precos_de") else set()
    if not preco_livre and any(i[2] is not None and (i[0], i[4], round(i[2], 4)) not in combinados for i in itens):
        p.auditar("alterar-preco-recusado")
        return 403, {"erro": "alterar o preço na venda está desligado (Configurações gerais > Vendas) ou você não tem permissão"}
    for chaves, opcao, permissao, nome in ((("comissao",), "venda_alterar_comissao", "vendas:alterar-comissao", "a comissão"),
                                          (("situacao_tributaria", "icms"), "venda_alterar_st_icms", "vendas:alterar-impostos",
                                           "o ST e o ICMS")):
        if any(i[5].get(k) not in (None, "") for i in itens for k in chaves) and not (
                configuracao.obter(p.con, opcao) == "1" and seguranca.pode(p.sessao.permissoes, permissao)):
            return 403, {"erro": f"alterar {nome} na venda está desligado (Configurações gerais > Vendas) ou você não tem permissão"}
    data = p.opcional("data")
    if data and data != date.today().isoformat():
        if configuracao.obter(p.con, "venda_alterar_data") != "1":
            raise ErroNegocio("mudar a data da venda está desligado (Configurações gerais > Vendas)")
        _exigir_troca_de_data(p, "vendas:alterar-data", data)
        try:
            date.fromisoformat(data)
        except ValueError:
            raise ErroNegocio("data da venda inválida") from None
    if (not p.corpo.get("orcamento") and not seguranca.pode(p.sessao.permissoes, "vendas:preco-diferente")
            and servicos.precos_diferentes(p.con, itens, p.inteiro_ou_nada("tabela_id"))):
        return 403, {"erro": "o preço de venda está diferente do preço de tabela e você não tem permissão para confirmar",
                     "autorizacao": True}
    liberar = bool(p.corpo.get("liberar_credito"))
    if liberar and not seguranca.pode(p.sessao.permissoes, "vendas:liberar-credito"):
        p.auditar("liberar-credito-recusado")
        return 403, {"erro": "sem permissão para liberar crédito"}
    if not seguranca.pode(p.sessao.permissoes, "vendas:alterar-vendedor"):
        usuarios.conferir_vendedor(p.con, p.sessao.login, p.inteiro_ou_nada("vendedor_id"), p.inteiro_ou_nada("cliente_id"),
                                   p.inteiro_ou_nada("origem_id"))
    if (not p.corpo.get("orcamento") and p.inteiro_ou_nada("vendedor_id") is None
            and configuracao.obter(p.con, "venda_exige_vendedor") == "1"
            and p.con.execute("SELECT 1 FROM vendedores WHERE ativo = 1 LIMIT 1").fetchone()):
        raise ErroNegocio("escolha o vendedor: a venda não pode ser concluída sem vendedor")
    if isinstance(p.corpo.get("cheque"), dict) and not p.corpo.get("orcamento"):
        a_prazo = p.corpo.get("forma") == "cheque_pre"
        cheques.conferir_da_venda(p.con, p.corpo["cheque"], int(p.corpo.get("parcelas", 1)) if a_prazo else 1)
    # a venda que estava em aberto dá lugar à concluída: os campos do ramo passam junto, e o que veio da tela vale mais
    extras = (ramos.de(p.con, "venda", p.inteiro_ou_nada("origem_id")) if p.inteiro_ou_nada("origem_id") else {}) | _campos_do_corpo(p, "venda", p.corpo)
    venda = servicos.registrar_venda(
        p.con, p.inteiro_ou_nada("cliente_id"), itens, data=data or None, preco_livre=preco_livre,
        orcamento=bool(p.corpo.get("orcamento")), parcelas=int(p.corpo.get("parcelas", 1)),
        chave=p.opcional("chave"), vendedor_id=p.inteiro_ou_nada("vendedor_id"),
        observacoes=p.opcional("observacoes"), liberar_credito=liberar, forma=p.opcional("forma"),
        recebido=float(p.corpo["recebido"]) if p.corpo.get("recebido") not in (None, "") else None,
        taxa_pct=float(p.corpo.get("taxa_pct") or 0), origem_id=p.inteiro_ou_nada("origem_id"),
        pendente=bool(p.corpo.get("pendente")), tabela_id=p.inteiro_ou_nada("tabela_id"),
        desc_max_usuario=p.sessao.desconto_max, bandeira_id=p.inteiro_ou_nada("bandeira_id"),
        pagamentos=p.corpo.get("pagamentos") if isinstance(p.corpo.get("pagamentos"), list) else None,
        caixa_id=None if p.corpo.get("orcamento") else caixa.exigir_para_vender(p.con, p.inteiro_ou_nada("caixa_id")),
        acrescimos=p.corpo.get("acrescimos") if isinstance(p.corpo.get("acrescimos"), dict) else None,
        plano=p.corpo.get("plano") if isinstance(p.corpo.get("plano"), list) else None,
        juro=p.corpo.get("juro") if p.corpo.get("juro") not in (None, "") else None,
        cartao=p.corpo.get("cartao") if isinstance(p.corpo.get("cartao"), dict) else None)
    if extras:
        ramos.gravar(p.con, "venda", venda, extras)
    if liberar:
        p.auditar("credito-liberado", f"venda {venda}")
    if p.corpo.get("obs_nas_contas") and not p.corpo.get("orcamento"):
        servicos.gravar_observacoes_nas_contas(p.con, venda)
    if isinstance(p.corpo.get("cheque"), dict) and not p.corpo.get("orcamento"):
        cheques.da_venda(p.con, venda, p.corpo["cheque"])
    total = p.con.execute("SELECT total FROM vendas WHERE id = ?", (venda,)).fetchone()[0]
    p.auditar("venda-criada", f"id {venda} total {total:.2f}")
    troco = p.con.execute("SELECT troco FROM vendas WHERE id = ?", (venda,)).fetchone()[0]
    return 201, {"id": venda, "total": total, "troco": troco, "numero": servicos.numero_visivel(venda)}


@rota("POST", "/api/vendas/descartar", "vendas:criar")
def _descartar_orcamento(p: Pedido):
    venda_id = int(p.corpo["venda_id"])
    _conferir_venda(p, venda_id)
    servicos.descartar_orcamento(p.con, venda_id)
    p.auditar("orcamento-descartado", f"id {venda_id}")
    return 200, {"ok": True}


@rota("POST", "/api/vendas/estornar", "vendas:estornar|vendas:estornar-dia")
def _estornar_venda(p: Pedido):
    venda_id = int(p.corpo["venda_id"])
    _conferir_venda(p, venda_id)
    if not seguranca.pode(p.sessao.permissoes, "vendas:estornar"):  # só tem a permissão das vendas do dia
        v = p.con.execute("SELECT data FROM vendas WHERE id = ?", (venda_id,)).fetchone()
        if v and v["data"][:10] != date.today().isoformat():
            return 403, {"erro": "você só pode estornar vendas de hoje", "autorizacao": True}
    servicos.estornar_venda(p.con, venda_id)
    p.auditar("venda-estornada", f"id {venda_id}")
    return 200, {"ok": True, "maquininha": [{k: t[k] for k in ("id", "valor", "forma")} for t in tef.da_venda(p.con, venda_id)]}


# ---------- maquininha pela internet (TEF; desligada de fábrica) ----------
@rota("GET", "/api/tef", "vendas:criar")
def _tef_situacao(p: Pedido):
    return 200, tef.situacao(p.con)


@rota("POST", "/api/tef/configurar", "configuracoes:editar")
def _tef_configurar(p: Pedido):
    chaves = p.corpo.get("chaves") if isinstance(p.corpo.get("chaves"), dict) else {}
    r = tef.configurar(p.con, str(p.corpo.get("integrador") or ""), chaves)
    p.auditar("maquininha-configurada", r["integrador"] or "desligada")  # as chaves nunca vão para o registro
    return 200, r


@rota("POST", "/api/tef/terminais/buscar", "configuracoes:editar")
def _tef_buscar_terminais(p: Pedido):
    return 200, {"terminais": tef.buscar_terminais(p.con)}


@rota("POST", "/api/tef/terminais", "configuracoes:editar")
def _tef_salvar_terminal(p: Pedido):
    tid = tef.salvar_terminal(p.con, p.corpo.get("nome"), p.corpo.get("serial"), p.corpo.get("ativo", True) is not False, p.inteiro_ou_nada("id"))
    p.auditar("maquininha-salva", f"id {tid}")
    return 200, {"id": tid}


@rota("POST", "/api/tef/cobrar", "vendas:criar")
def _tef_cobrar(p: Pedido):
    r = tef.cobrar(p.con, str(p.corpo.get("forma")), float(p.corpo["valor"]), int(p.corpo.get("parcelas") or 1), p.inteiro_ou_nada("terminal_id"),
                   p.corpo.get("juros_cliente") is True, p.inteiro_ou_nada("cliente_id"), p.sessao.login)
    p.auditar("maquininha-cobranca", f"id {r['id']} {r['forma']} {reais(r['valor'])}")
    return 201, r


@rota("GET", "/api/tef/pagamento", "vendas:criar")
def _tef_consultar(p: Pedido):
    return 200, tef.consultar(p.con, int(p.query["id"]))


@rota("GET", "/api/tef/solto", "vendas:criar")
def _tef_solto(p: Pedido):
    return 200, {"pagamento": tef.solto_igual(p.con, p.query.get("forma", ""), float(p.query["valor"]), p.sessao.login)}


@rota("POST", "/api/tef/cancelar", "vendas:criar")
def _tef_cancelar(p: Pedido):
    r = tef.cancelar(p.con, int(p.corpo["id"]))
    p.auditar("maquininha-cancelada", f"id {r['id']}: {r['situacao']}")
    return 200, r


@rota("POST", "/api/tef/estornar", "vendas:estornar|vendas:estornar-dia")
def _tef_estornar(p: Pedido):
    pagamento = tef.obter(p.con, int(p.corpo["id"]))
    if not seguranca.pode(p.sessao.permissoes, "vendas:estornar") and pagamento["criado_em"][:10] != date.today().isoformat():
        return 403, {"erro": "você só pode estornar pagamentos de hoje", "autorizacao": True}
    r = tef.estornar(p.con, pagamento["id"])
    p.auditar("maquininha-estorno", f"id {r['id']} {reais(r['valor'])}: {r['situacao']}")
    return 200, r


@rota("GET", "/api/tef/pagamentos", "financeiro:ver")
def _tef_listar(p: Pedido):
    q = p.query
    return 200, {"pagamentos": tef.listar(p.con, q.get("de", ""), q.get("ate", ""), q.get("situacao", ""))}


@rota("POST", "/api/vendas/observacoes", "vendas:criar")
def _observacoes_venda(p: Pedido):
    venda_id = int(p.corpo["venda_id"])
    _conferir_venda(p, venda_id)
    servicos.alterar_observacoes_venda(p.con, venda_id, p.opcional("observacoes"))
    p.auditar("venda-observacao", f"id {venda_id}")
    return 200, {"ok": True}


@rota("POST", "/api/vendas/avisos", "vendas:criar")
def _avisos_venda(p: Pedido):
    produtos = [int(x) for x in p.corpo.get("produto_ids", [])]
    return 200, servicos.avisos_da_venda(p.con, p.inteiro_ou_nada("cliente_id"), produtos)


@rota("GET", "/api/devolucoes/vendas-do-produto", "vendas:ver")
def _vendas_do_produto(p: Pedido):
    return 200, devolucoes.vendas_com_produto(p.con, int(p.query["produto_id"]), so=_filtro_devolucoes(p))


@rota("GET", "/api/devolucoes", "vendas:ver")
def _devolucoes_feitas(p: Pedido):
    return 200, devolucoes.listar(p.con, **_filtro_da_lista(p), so=_filtro_devolucoes(p))


@rota("GET", "/api/devolucoes/itens", "vendas:ver")
def _itens_devolviveis(p: Pedido):
    _conferir_venda(p, int(p.query["venda_id"]), devolucao=True)
    return 200, devolucoes.itens_devolviveis(p.con, int(p.query["venda_id"]))


@rota("POST", "/api/devolucoes", "vendas:devolver")
def _devolver(p: Pedido):
    venda_id = int(p.corpo["venda_id"])
    itens = [(int(i["produto_id"]), float(i["quantidade"])) for i in p.corpo["itens"]]
    caixa_id = p.opcional("caixa_id")
    _conferir_venda(p, venda_id, devolucao=True)
    _exigir_troca_de_data(p, "vendas:devolver-data", p.opcional("data"))
    r = devolucoes.devolver(p.con, venda_id, itens, p.opcional("motivo"), data=p.opcional("data"), chave=p.opcional("chave"),
                            caixa_id=int(caixa_id) if caixa_id else None, usuario=p.sessao.login)
    p.auditar("devolucao", f"venda {venda_id}: {reais(r['valor'])} (a devolver {reais(r['a_devolver'])})")
    return 201, r


@rota("POST", "/api/devolucoes/estornar", "vendas:devolver")
def _estornar_devolucao(p: Pedido):
    _conferir_devolucao(p, "devolucoes")
    cancelar = p.corpo.get("cancelar") is True
    r = devolucoes.estornar(p.con, int(p.corpo["devolucao_id"]), p.inteiro_ou_nada("caixa_id"), p.sessao.login, cancelar)
    p.auditar("devolucao-cancelada" if cancelar else "devolucao-estornada", f"{r['id']} da venda {r['venda_id']}: {reais(r['valor'])}")
    return 200, r


def _conferir_devolucao(p: Pedido, tabela: str) -> None:
    """A devolução é de uma venda que este usuário pode ver?"""
    l = p.con.execute(f"SELECT venda_id FROM {tabela} WHERE id = ?", (int(p.corpo["devolucao_id"]),)).fetchone()
    if l:
        _conferir_venda(p, l[0], devolucao=True)


@rota("POST", "/api/devolucoes/desfazer-cancelamento", "vendas:devolver")
def _desfazer_cancelamento_devolucao(p: Pedido):
    _conferir_devolucao(p, "devolucoes")
    r = devolucoes.desfazer_cancelamento(p.con, int(p.corpo["devolucao_id"]), p.inteiro_ou_nada("caixa_id"), p.sessao.login)
    p.auditar("devolucao-descancelada", f"{r['id']}: {reais(r['valor'])}")
    return 200, r


@rota("GET", "/api/devolucoes/abertas", "vendas:devolver")
def _devolucoes_abertas(p: Pedido):
    linhas = devolucoes.abertas(p.con)
    onde, args = _filtro_devolucoes(p)
    if onde:
        minhas = {l[0] for l in p.con.execute(f"SELECT v.id FROM vendas v WHERE {onde}", args)}
        linhas = [l for l in linhas if l["venda_id"] in minhas]
    return 200, {"abertas": linhas}


@rota("POST", "/api/devolucoes/abertas", "vendas:devolver")
def _guardar_devolucao(p: Pedido):
    venda_id = int(p.corpo["venda_id"])
    _conferir_venda(p, venda_id, devolucao=True)
    r = devolucoes.guardar(p.con, venda_id, [(int(i["produto_id"]), float(i["quantidade"])) for i in p.corpo["itens"]],
                           p.opcional("motivo"), p.sessao.login)
    p.auditar("devolucao-guardada", f"{r['id']} da venda {venda_id}: {r['itens']} produto(s)")
    return 201, r


@rota("POST", "/api/devolucoes/abertas/concluir", "vendas:devolver")
def _concluir_devolucao_aberta(p: Pedido):
    _conferir_devolucao(p, "devolucoes_abertas")
    r = devolucoes.concluir_aberta(p.con, int(p.corpo["devolucao_id"]), p.inteiro_ou_nada("caixa_id"), p.sessao.login)
    p.auditar("devolucao", f"concluída a devolução guardada {p.corpo['devolucao_id']}: {reais(r['valor'])} (a devolver {reais(r['a_devolver'])})")
    return 200, r


@rota("POST", "/api/devolucoes/abertas/excluir", "vendas:devolver")
def _excluir_devolucao_aberta(p: Pedido):
    _conferir_devolucao(p, "devolucoes_abertas")
    venda_id = devolucoes.excluir_aberta(p.con, int(p.corpo["devolucao_id"]))
    p.auditar("devolucao-aberta-excluida", f"{p.corpo['devolucao_id']} da venda {venda_id}")
    return 200, {"ok": True}


@rota("GET", "/api/listas", "listas:ver")
def _listas(p: Pedido):
    if "id" in p.query:
        return 200, listas.obter(p.con, int(p.query["id"]))
    return 200, listas.listar(p.con)


@rota("POST", "/api/listas", "listas:editar")
def _salvar_lista(p: Pedido):
    lista_id = listas.salvar(p.con, p.corpo, p.inteiro_ou_nada("id"))
    p.auditar("lista", f"lista {lista_id} salva")
    return 201, {"id": lista_id}


def _nome_da_loja(con) -> str:
    """Vazio enquanto ninguém pôs o nome da loja: a lista não sai “De: OpenSAC”."""
    nome = configuracao.obter(con, "empresa_nome")
    return "" if nome == configuracao.PADROES["empresa_nome"] else nome


@rota("GET", "/api/listas/contatos", "listas:ver")
def _contatos_da_lista(p: Pedido):
    """Quem atende no fornecedor, e o nome da loja que vai no cabeçalho."""
    fornecedor = p.query.get("fornecedor_id")
    return 200, {"contatos": listas.contatos(p.con, int(fornecedor)) if fornecedor else [], "empresa": _nome_da_loja(p.con)}


@rota("POST", "/api/listas/excluir", "listas:editar")
def _excluir_lista(p: Pedido):
    lista_id = int(p.corpo["id"])
    listas.excluir(p.con, lista_id)
    p.auditar("lista", f"lista {lista_id} excluída")
    return 200, {"ok": True}


@rota("POST", "/api/listas/enviada", "listas:editar")
def _lista_enviada(p: Pedido):
    lista_id = int(p.corpo["id"])
    enviada = bool(p.corpo.get("enviada", True))
    listas.marcar_enviada(p.con, lista_id, enviada)
    p.auditar("lista", f"lista {lista_id} marcada como {'enviada' if enviada else 'não enviada'}")
    return 200, {"ok": True}


# lista de pedido automática: quem vende é perguntado se põe na lista os produtos que zeraram ou ficaram no mínimo
@rota("GET", "/api/listas/repor", "vendas:criar")
def _repor(p: Pedido):
    ids = [x for x in str(p.query.get("ids") or "").split(",") if x.strip().isdigit()][:300]
    return 200, listas.produtos_para_repor(p.con, ids)


@rota("POST", "/api/listas/repor", "vendas:criar")
def _por_na_lista(p: Pedido):
    saida = []
    for item in (p.corpo.get("itens") or [])[:300]:
        r = listas.por_na_lista(p.con, int(item["produto_id"]), item.get("quantidade"))
        saida.append({**r, "produto_id": int(item["produto_id"])})
    if saida:
        p.auditar("lista", f"{len(saida)} produto(s) na lista de pedido")
    return 200, saida


@rota("GET", "/api/listas/whatsapp", "listas:ver")
def _lista_whatsapp(p: Pedido):
    lista = listas.obter(p.con, int(p.query["id"]))
    empresa = _nome_da_loja(p.con)
    return 200, {"texto": listas.texto(lista, empresa), "link": listas.link_whatsapp(lista, empresa)}


@contextmanager
def _acentos(p: Pedido):
    """sem_acentos=1 (Configurações locais > Relatórios): o PDF sai sem acentos e cedilha."""
    marca = pdf.SEM_ACENTOS.set(p.query.get("sem_acentos") == "1")
    try:
        yield
    finally:
        pdf.SEM_ACENTOS.reset(marca)


@rota("GET", "/api/vendas/pdf", "vendas:ver")
def _pdf_venda(p: Pedido):
    venda_id = int(p.query.get("id", 0))
    _conferir_venda(p, venda_id)
    opcoes = {k: p.query[k] for k in ("imprimir", "ordem", "compacto", "sem_valores", "sem_descricao") if p.query.get(k)}
    if "cabecalho" in p.query:  # lista separada por vírgulas (vazia = nenhum dado extra)
        opcoes["cabecalho"] = [x for x in p.query["cabecalho"].split(",") if x in pdf.CABECALHO_OPCOES]
    with _acentos(p):
        dados = pdf.pedido_pdf(p.con, venda_id, configuracao.obter(p.con, "empresa_nome"), p.query.get("papel") or None, opcoes)
    return Arquivo(dados, f"pedido-{venda_id}.pdf")


@rota("GET", "/api/vendas/lote", "vendas:ver")
def _vendas_em_lote(p: Pedido):
    """Pedidos diversos (vários pedidos num PDF) ou Romaneio de carga e entrega, das vendas do período + filtros."""
    from opensac_core import romaneio
    q = p.query
    tipo = q.get("tipo")
    if tipo not in ("pedidos", "romaneio"):
        raise ErroNegocio("escolha pedidos ou romaneio")
    ids = romaneio.vendas_do_filtro(p.con, q.get("de"), q.get("ate"), por_endereco=tipo == "romaneio", **_filtros_vendas(q))
    onde, args = vinculos_vendedor.filtro_vendas(*_quem(p))
    if onde:
        minhas = {l[0] for l in p.con.execute(f"SELECT v.id FROM vendas v WHERE {onde}", args)}
        ids = [i for i in ids if i in minhas]
    empresa = configuracao.obter(p.con, "empresa_nome")
    with _acentos(p):
        if tipo == "romaneio":
            dados = romaneio.romaneio_pdf(p.con, ids, empresa, sem_valores=q.get("sem_valores") == "1")
        else:
            dados = pdf.pedidos_pdf(p.con, ids, empresa, q.get("papel") or None,
                                    {"sem_valores": q.get("sem_valores") == "1"})
    return Arquivo(dados, f"{tipo}.pdf")


@rota("GET", "/api/vendas/html", "vendas:ver")
def _html_venda(p: Pedido):
    """Pedido/orçamento em HTML (abre no navegador, bom para mandar por e-mail)."""
    venda_id = int(p.query.get("id", 0))
    _conferir_venda(p, venda_id)
    texto = cupom.venda_html(p.con, venda_id, configuracao.obter(p.con, "empresa_nome"))
    return Arquivo(texto.encode("utf-8"), f"pedido-{venda_id}.html", "text/html; charset=utf-8")


@rota("GET", "/api/vendas/cupom", "vendas:ver")
def _cupom_bobina(p: Pedido):
    """Linhas de texto do cupom para a impressora de bobina do caixa (o terminal manda direto para a impressora)."""
    venda_id = int(p.query.get("id", 0))
    _conferir_venda(p, venda_id)
    largura = int(p.query.get("colunas") or 48)
    campos = ([x for x in p.query["campos"].split(",") if x in bobina.CAMPOS_BOBINA] if "campos" in p.query
              else bobina.CAMPOS_PADRAO)
    return 200, {"linhas": bobina.cupom_texto(p.con, venda_id, configuracao.obter(p.con, "empresa_nome"), largura, campos)}


@rota("GET", "/api/contas/recibo", "financeiro:ver")
def _recibo(p: Pedido):
    titulo = int(p.query.get("id", 0))
    return Arquivo(pdf.recibo_pdf(p.con, titulo, configuracao.obter(p.con, "empresa_nome"), p.query.get("papel") or None),
                   f"recibo-{titulo}.pdf")


def _ajuste(p: Pedido) -> tuple[float, float]:
    """Deslocamento (mm) do formulário pré-impresso, de -50 a 50."""
    def mm(chave):
        try:
            return max(-50.0, min(50.0, float((p.query.get(chave) or "0").replace(",", "."))))
        except ValueError:
            return 0.0
    return mm("dx"), mm("dy")


@rota("GET", "/api/formularios/carne", "financeiro:ver")
def _carne(p: Pedido):
    venda = int(p.query.get("venda", 0))
    modelo = p.query.get("modelo") if p.query.get("modelo") in ("desenhado", "simples", "preimpresso") else "desenhado"
    return Arquivo(formularios.carne_pdf(p.con, venda, configuracao.obter(p.con, "empresa_nome"), modelo,
                                         p.query.get("papel") or "a4", _ajuste(p)), f"carne-{venda}.pdf")


def _titulo_da_venda(p: Pedido) -> int:
    """Primeiro título a receber da venda (para imprimir promissória/duplicata direto da tela de vendas)."""
    linha = p.con.execute("SELECT id FROM titulos WHERE tipo = 'receber' AND origem_id = ? ORDER BY parcela LIMIT 1",
                          (int(p.query["venda"]),)).fetchone()
    if linha is None:
        raise ErroNegocio("esta venda não tem parcelas a receber (foi à vista)")
    return linha[0]


@rota("POST", "/api/avulsos", "vendas:criar")
def _avulso(p: Pedido):
    """Ferramentas > Recibos / Promissória / Duplicata avulsa: PDF com os dados digitados (nada é gravado)."""
    from opensac_core import avulsos
    tipo, dados = str(p.corpo.get("tipo", "")), p.corpo.get("dados") or {}
    empresa = configuracao.obter(p.con, "empresa_nome")
    papel = str(p.corpo.get("papel") or "") or None
    if not isinstance(dados, dict):
        raise ErroNegocio("dados do documento inválidos")
    if tipo == "recibo":
        return Arquivo(avulsos.recibo_pdf(p.con, dados, empresa, papel), "recibo.pdf")
    if tipo == "promissoria":
        return Arquivo(avulsos.promissoria_pdf(p.con, dados, empresa, papel or "a4"), "promissoria.pdf")
    if tipo == "duplicata":
        return Arquivo(avulsos.duplicata_pdf(p.con, dados, empresa), "duplicata.pdf")
    raise ErroNegocio("documento avulso: recibo, promissoria ou duplicata")


@rota("GET", "/api/formularios/promissoria", "financeiro:ver")
def _promissoria(p: Pedido):
    t = _titulo_da_venda(p) if p.query.get("venda") else int(p.query.get("id", 0))
    ids = formularios._ids_da_venda(p.con, t) if p.query.get("todas") == "1" else t
    praca = "devedor" if p.query.get("praca") == "devedor" else "credor"
    modelo = "preimpresso" if p.query.get("modelo") == "preimpresso" else "comum"
    numeracao = "documento" if p.query.get("numeracao") == "documento" else "parcela"
    return Arquivo(formularios.promissoria_pdf(p.con, ids, configuracao.obter(p.con, "empresa_nome"), praca, modelo, numeracao,
                                               p.query.get("papel") or "a4", _ajuste(p)), f"promissoria-{t}.pdf")


@rota("GET", "/api/formularios/duplicata", "financeiro:ver")
def _duplicata(p: Pedido):
    t = _titulo_da_venda(p) if p.query.get("venda") else int(p.query.get("id", 0))
    ids = formularios._ids_da_venda(p.con, t) if p.query.get("todas") == "1" else t
    cond2 = p.query.get("condicao2") if p.query.get("condicao2") in ("juro", "mora", "nenhuma") else "juro"
    return Arquivo(formularios.duplicata_pdf(p.con, ids, configuracao.obter(p.con, "empresa_nome"),
                                             (p.query.get("condicao1") or "")[:200], cond2), f"duplicata-{t}.pdf")


@rota("GET", "/api/etiquetas/grade", "produtos:ver")
def _grade_etiquetas(p: Pedido):
    q = p.query
    try:
        return 200, etiquetas.grade(int(q.get("colunas", 3)), int(q.get("linhas", 8)),
                                    float(q.get("margem", 8)), float(q.get("espaco", 2)))
    except etiquetas.ErroEtiqueta as e:
        raise ErroNegocio(str(e)) from e


@rota("GET", "/api/etiquetas/pdf", "produtos:ver")
def _pdf_etiquetas(p: Pedido):
    """ids=1:3,2:1 (id:quantidade) · tipo=produtos|clientes|fornecedores · layout=nome · colunas, linhas, margem, espaco, comeco, borda, papel"""
    q = p.query
    try:
        itens = [(int(a), int(b or 1)) for a, _, b in (x.partition(":") for x in q.get("ids", "").split(",") if x)]
        tabela = q.get("tipo") if q.get("tipo") in ("clientes", "fornecedores") else None
        clientes = tabela is not None
        args = (int(q.get("colunas", 3)), int(q.get("linhas", 8)), float(q.get("margem", 8)), float(q.get("espaco", 2)),
                int(q.get("comeco", 1)), q.get("borda") == "1")
        papel = q.get("papel", "a4")
        medidas = {k: q[k] for k in etiquetas.MEDIDAS if q.get(k)}  # folha comprada pronta: medidas exatas
        titulo = (q.get("titulo") or "").strip()[:60]
        if q.get("layout"):
            layout = etiquetas.obter_layout(p.con, q["layout"])
            registros = (etiquetas.registros_clientes(p.con, itens, tabela) if clientes
                         else etiquetas.registros_produtos(p.con, itens))
            registros = [{**r, "titulo": titulo} for r in registros]
            dados = etiquetas.etiquetas_layout_pdf(registros, layout, *args[:2], args[2], args[3], args[4], args[5], papel, medidas)
        else:
            textos = etiquetas.textos_clientes(p.con, itens, tabela) if clientes else etiquetas.textos_produtos(p.con, itens)
            if titulo and not clientes:  # Configurações locais > Produtos > Título das etiquetas
                textos = [[titulo, *t] for t in textos]
            dados = etiquetas.etiquetas_pdf(textos, *args[:2], args[2], args[3], args[4], args[5], papel=papel, medidas=medidas)
    except etiquetas.ErroEtiqueta as e:
        raise ErroNegocio(str(e)) from e
    return Arquivo(dados, "etiquetas.pdf")


@rota("GET", "/api/layouts", "produtos:ver")
def _layouts(p: Pedido):
    return 200, etiquetas.listar_layouts(p.con)


@rota("POST", "/api/layouts", "produtos:editar")
def _salvar_layout(p: Pedido):
    try:
        etiquetas.salvar_layout(p.con, p.corpo.get("nome", ""), p.corpo.get("layout") or {})
    except etiquetas.ErroEtiqueta as e:
        raise ErroNegocio(str(e)) from e
    p.auditar("layout-salvo", str(p.corpo.get("nome")))
    return 200, {"ok": True}


@rota("POST", "/api/layouts/teste-cupom", "produtos:ver")
def _teste_cupom(p: Pedido):
    from opensac_core import cupom
    from opensac_core import logo as _logo
    try:
        dados = cupom.cupom_pdf(p.corpo.get("layout") or {}, {**cupom.DADOS_AMOSTRA, "empresa": configuracao.obter(p.con, "empresa_nome")},
                                _logo.obter(p.con, "impressao"))
    except etiquetas.ErroEtiqueta as e:
        raise ErroNegocio(str(e)) from e
    return Arquivo(dados, "teste-cupom.pdf")


@rota("POST", "/api/layouts/teste-documento", "produtos:ver")
def _teste_documento(p: Pedido):
    """Carnê/promissória/recibo de amostra com o layout que está no editor (antes de salvar)."""
    from opensac_core import layout_documentos as LD
    from opensac_core import logo as _logo
    layout = p.corpo.get("layout") or {}
    amostra = {**LD.AMOSTRAS.get(layout.get("tipo"), {}), "empresa": configuracao.obter(p.con, "empresa_nome")}
    try:
        dados = LD.documentos_pdf(layout, [amostra] * 3, _logo.obter(p.con), titulo="Teste")
    except etiquetas.ErroEtiqueta as e:
        raise ErroNegocio(str(e)) from e
    return Arquivo(dados, "teste-documento.pdf")


@rota("POST", "/api/layouts/excluir", "produtos:editar")
def _excluir_layout(p: Pedido):
    try:
        etiquetas.excluir_layout(p.con, p.corpo.get("nome", ""))
    except etiquetas.ErroEtiqueta as e:
        raise ErroNegocio(str(e)) from e
    p.auditar("layout-excluido", str(p.corpo.get("nome")))
    return 200, {"ok": True}


# ---------- relatórios ----------

def _filtros_vendas(q: dict) -> dict:
    """Filtros das 3 páginas dos relatórios de vendas (vendedor, cliente, grupo, localidade, UF, país, produto...)."""
    from opensac_core.relatorios_vendas import FILTROS
    return {k: q[k] for k in FILTROS if q.get(k)}


def _gerar_relatorio(p: Pedido) -> dict:
    q = p.query
    return relatorios_gerais.gerar(p.con, q.get("nome", ""), q.get("de"), q.get("ate"), formas=q.get("formas"), agrupar=q.get("agrupar"),
                                  parte_id=q.get("parte_id"), obs_venda=q.get("obs_venda") == "1", venda_id=q.get("venda_id"), compra_id=q.get("compra_id"), baixa_id=q.get("baixa_id"), conta_id=q.get("conta_id"), devolucao_id=q.get("devolucao_id"),
                                  tabelas=q.get("tabelas"), base=q.get("base"), estoque=q.get("estoque") == "1", mes=q.get("mes"),
                                  dias=q.get("dias"), exibir=q.get("exibir"), zeradas=q.get("zeradas") == "1",
                                  **_filtros_vendas(q))


@rota("GET", "/api/relatorios", "relatorios:ver")
def _relatorios(p: Pedido):
    q = p.query
    if "nome" not in q:
        return 200, relatorios_gerais.catalogo()
    rel = _gerar_relatorio(p)
    maximo = int(q["limite"]) if q.get("limite", "").isdigit() else 0
    if maximo and len(rel["linhas"]) > maximo:  # a tela mostra só o começo (totais são do relatório inteiro); PDF e CSV vêm completos
        rel["total_linhas"], rel["linhas"] = len(rel["linhas"]), rel["linhas"][:maximo]
    return 200, rel


@rota("GET", "/api/relatorios/arquivo", "relatorios:ver")
def _relatorio_arquivo(p: Pedido):
    q = p.query
    rel = _gerar_relatorio(p)
    if q.get("formato") == "csv":
        return Arquivo(relatorios_gerais.para_csv(rel), f"{q['nome']}.csv", "text/csv; charset=utf-8")
    with _acentos(p):
        return Arquivo(relatorios_gerais.para_pdf(rel, configuracao.obter(p.con, "empresa_nome"), logo.obter(p.con)), f"{q['nome']}.pdf")


# ---------- cheques ----------

@rota("GET", "/api/cheques", "financeiro:ver")
def _cheques(p: Pedido):
    q = p.query
    return 200, cheques.listar(p.con, q.get("situacao", ""), q.get("pendentes_ate", ""), q.get("texto", ""), q.get("de", ""),
                               q.get("ate", ""), q.get("valor_min"), q.get("valor_max"))


@rota("POST", "/api/cheques", "financeiro:baixar")
def _criar_cheque(p: Pedido):
    c = p.corpo
    novo = cheques.criar(p.con, c.get("valor"), c.get("bom_para"), c.get("emitente", ""), c.get("banco", ""),
                         c.get("agencia", ""), c.get("conta", ""), str(c.get("numero", "")), p.inteiro_ou_nada("cliente_id"),
                         p.inteiro_ou_nada("titulo_id"), p.opcional("emissao"), c.get("observacoes", ""),
                         c.get("documento", ""), p.inteiro_ou_nada("venda_id"))
    p.auditar("cheque-criado", f"id {novo} valor {float(c['valor']):.2f}")
    return 201, {"id": novo}


@rota("POST", "/api/cheques/situacao", "financeiro:baixar")
def _situacao_cheque(p: Pedido):
    nova = cheques.mudar_situacao(p.con, int(p.corpo["id"]), p.corpo.get("situacao", ""), p.opcional("data"))
    p.auditar("cheque-situacao", f"id {p.corpo['id']} → {nova}")
    return 200, {"situacao": nova}


@rota("POST", "/api/cheques/excluir", "financeiro:baixar")
def _excluir_cheque(p: Pedido):
    cheques.excluir(p.con, int(p.corpo["id"]))
    p.auditar("cheque-excluido", f"id {p.corpo['id']}")
    return 200, {"ok": True}


# ---------- tabelas de preço ----------

@rota("GET", "/api/tabelas-preco", "tabelas:ver")
def _tabelas(p: Pedido):
    if "id" in p.query:
        return 200, tabelas_preco.obter(p.con, int(p.query["id"]))
    return 200, tabelas_preco.listar(p.con, so_ativas=p.query.get("ativas") == "1")


@rota("POST", "/api/tabelas-preco", "tabelas:editar")
def _salvar_tabela(p: Pedido):
    c = p.corpo
    if c.get("id"):
        tabelas_preco.salvar(p.con, int(c["id"]), c.get("nome"), c.get("ajuste_pct"), c.get("ativo", True))
        p.auditar("tabela-preco-alterada", f"id {c['id']}")
        return 200, {"id": int(c["id"])}
    novo = tabelas_preco.criar(p.con, c.get("nome"), c.get("ajuste_pct"))
    p.auditar("tabela-preco-criada", f"id {novo}")
    return 201, {"id": novo}


@rota("POST", "/api/tabelas-preco/precos", "tabelas:editar")
def _precos_tabela(p: Pedido):
    n = tabelas_preco.definir_precos(p.con, int(p.corpo["id"]), p.corpo.get("precos", {}))
    p.auditar("tabela-preco-precos", f"id {p.corpo['id']} · {n} preço(s)")
    return 200, {"alterados": n}


@rota("POST", "/api/tabelas-preco/excluir", "tabelas:editar")
def _excluir_tabela(p: Pedido):
    tabelas_preco.excluir(p.con, int(p.corpo["id"]))
    p.auditar("tabela-preco-excluida", f"id {p.corpo['id']}")
    return 200, {"ok": True}


# ---------- compras ----------

@rota("GET", "/api/compras", "compras:ver")
def _listar_compras(p: Pedido):
    if "id" in p.query:
        return 200, servicos.obter_compra(p.con, int(p.query["id"]))
    return 200, servicos.listar_compras(p.con, **_filtro_da_lista(p), so_abertas=p.query.get("abertas") == "1")


@rota("POST", "/api/compras", "compras:criar")
def _criar_compra(p: Pedido):
    campos = ("produto_id", "quantidade", "custo", "embalagem", "conversao", "desconto", "ipi", "st", "icms")
    itens = [{k: i.get(k) for k in campos} for i in p.corpo["itens"]]  # o núcleo confere e converte cada um
    guardada = p.con.execute("SELECT data FROM compras WHERE id = ?", (p.inteiro_ou_nada("compra_id"),)).fetchone()
    if not (guardada and guardada["data"] == p.opcional("data")):  # a data que já estava na compra guardada continua valendo
        _exigir_troca_de_data(p, "compras:alterar-data", p.opcional("data"))
    compra = servicos.registrar_compra(
        p.con, p.inteiro_ou_nada("fornecedor_id"), itens, data=p.opcional("data"), parcelas=int(p.corpo.get("parcelas", 1)),
        documento=p.opcional("documento"), observacoes=p.opcional("observacoes"), chave=p.opcional("chave"),
        data_emissao=p.opcional("data_emissao"), frete=p.corpo.get("frete") or 0, outros=p.corpo.get("outros") or 0,
        concluir=p.corpo.get("concluir", True) is not False, pagamentos=p.corpo.get("pagamentos"),
        caixa_id=p.inteiro_ou_nada("caixa_id"), usuario=p.sessao.login, compra_id=p.inteiro_ou_nada("compra_id"))
    c = servicos.obter_compra(p.con, compra)
    p.auditar("compra-criada" if c["concluida"] else "compra-guardada", f"id {compra} total {c['total']:.2f} pago {c['pago']:.2f}")
    return 201, {"id": compra, "total": c["total"], "concluida": bool(c["concluida"]), "resto": c["resto"], "pago": c["pago"]}


@rota("POST", "/api/importar-texto", "produtos:editar|clientes:editar")
def _importar_texto(p: Pedido):
    """Produtos ou pessoas de arquivo texto (colunas do original). Sem gravar=true devolve só a prévia."""
    from opensac_core import importar_texto
    tipo, texto = p.corpo.get("tipo"), str(p.corpo.get("texto") or "")
    if not seguranca.pode(p.sessao.permissoes, "produtos:editar" if tipo == "produtos" else "clientes:editar"):
        return 403, {"erro": "sem permissão para importar"}
    if not p.corpo.get("gravar"):
        return 200, importar_texto.previa(p.con, tipo, texto)
    r = importar_texto.importar(p.con, tipo, texto, atualizar=bool(p.corpo.get("atualizar")))
    p.auditar("importar-texto", f"{tipo}: {r['criados']} novos, {r['atualizados']} atualizados, {len(r['erros'])} com erro")
    return 200, r


@rota("POST", "/api/compras/importar/ler", "compras:criar")
def _importar_compra_ler(p: Pedido):
    """Lê o XML da NF-e ou a lista/planilha do fornecedor (base64) e devolve os itens com o produto achado, para conferir."""
    import base64
    import binascii

    from opensac_core import importar_compra
    if isinstance(p.corpo.get("texto"), str):  # texto que o celular leu da foto da lista
        return 200, importar_compra.preparar(p.con, "", b"", p.inteiro_ou_nada("fornecedor_id"), texto=p.corpo["texto"][:200_000])
    try:
        dados = base64.b64decode(p.corpo.get("conteudo") or "", validate=True)
    except (binascii.Error, ValueError):
        raise ErroNegocio("arquivo inválido") from None
    return 200, importar_compra.preparar(p.con, str(p.corpo.get("nome") or ""), dados, p.inteiro_ou_nada("fornecedor_id"))


@rota("POST", "/api/produtos/unidades", "produtos:editar")
def _nova_unidade(p: Pedido):
    """“Outra…” no cadastro do produto: põe a unidade nova na lista de Configurações gerais."""
    sigla = p.opcional("sigla") or ""
    lista = configuracao.adicionar_unidade(p.con, sigla)
    p.auditar("unidade-nova", sigla.strip().upper())
    return 200, {"unidades": lista}


@rota("POST", "/api/compras/importar/gravar", "compras:criar")
def _importar_compra_gravar(p: Pedido):
    """Dá entrada no que foi conferido: cadastra produtos novos, lembra o código do fornecedor e põe o preço pela margem."""
    from opensac_core import importar_compra
    novos = [i for i in p.corpo.get("itens") or [] if not i.get("produto_id")]
    if novos and not seguranca.pode(p.sessao.permissoes, "produtos:editar"):
        raise ErroNegocio("você não pode cadastrar produtos: ligue cada item a um produto que já existe")
    if any(i.get("margem") not in (None, "") for i in p.corpo.get("itens") or []) and not seguranca.pode(p.sessao.permissoes, "produtos:editar"):
        raise ErroNegocio("você não pode mudar o preço dos produtos: deixe a margem em branco")
    cab = p.corpo.get("cabecalho") or {}
    r = importar_compra.gravar(p.con, cab, p.corpo.get("itens") or [], usuario=p.sessao.login,
                               parcelas=int(p.corpo.get("parcelas") or 1), pagamentos=p.corpo.get("pagamentos"),
                               caixa_id=p.inteiro_ou_nada("caixa_id"), chave=p.opcional("chave"), documento=p.opcional("documento"))
    p.auditar("compra-importada", f"id {r['compra_id']} · {r['novos']} produto(s) novo(s) · {r['precos']} preço(s) pela margem")
    return 201, r


@rota("POST", "/api/compras/pagar", "compras:criar")
def _pagar_compra(p: Pedido):
    """Concluir (F2) uma compra não concluída com as formas de pagamento."""
    compra_id = int(p.corpo["compra_id"])
    r = servicos.pagar_compra(p.con, compra_id, p.corpo.get("pagamentos") or [], p.inteiro_ou_nada("caixa_id"), p.sessao.login)
    p.auditar("compra-paga", f"id {compra_id} resto {r['resto']:.2f}")
    return 200, r


@rota("GET", "/api/compras/pdf", "compras:ver")
def _pdf_compra(p: Pedido):
    compra_id = int(p.query.get("id", 0))
    return Arquivo(pdf.compra_pdf(p.con, compra_id, configuracao.obter(p.con, "empresa_nome")), f"compra-{compra_id}.pdf")


@rota("POST", "/api/compras/estornar", "compras:estornar")
def _estornar_compra(p: Pedido):
    compra_id = int(p.corpo["compra_id"])
    avisos = servicos.estornar_compra(p.con, compra_id, p.sessao.login, p.inteiro_ou_nada("caixa_id"), bool(p.corpo.get("com_transporte")))
    p.auditar("compra-estornada", f"id {compra_id}" + (f" · {' '.join(avisos)}" if avisos else ""))
    return 200, {"ok": True, "avisos": avisos}


@rota("POST", "/api/compras/observacoes", "compras:criar")
def _observacoes_compra(p: Pedido):
    compra_id = int(p.corpo["compra_id"])
    servicos.alterar_observacoes_compra(p.con, compra_id, p.opcional("observacoes"))
    p.auditar("compra-observacao", f"id {compra_id}")
    return 200, {"ok": True}


@rota("POST", "/api/devolucoes/observacoes", "vendas:devolver")
def _observacoes_devolucao(p: Pedido):
    devolucao_id = int(p.corpo["devolucao_id"])
    _conferir_devolucao(p, "devolucoes")
    servicos.alterar_observacoes_devolucao(p.con, devolucao_id, p.opcional("observacoes"))
    p.auditar("devolucao-observacao", f"id {devolucao_id}")
    return 200, {"ok": True}


@rota("POST", "/api/compras/transporte", "compras:criar")
def _transporte_salvar(p: Pedido):
    """Tela Transporte da compra: modalidade do frete e transportadora."""
    compra_id = int(p.corpo["compra_id"])
    r = transporte_compra.salvar(p.con, compra_id, int(p.corpo.get("modalidade") or 0), p.inteiro_ou_nada("transportador_id"))
    p.auditar("transporte-alterado", f"compra {compra_id}: {r['modalidade_nome'] if r else 'sem transporte'}")
    return 200, {"transporte": r}


@rota("POST", "/api/compras/transporte/concluir", "compras:criar")
def _transporte_concluir(p: Pedido):
    compra_id = int(p.corpo["compra_id"])
    r = transporte_compra.concluir(p.con, compra_id, p.corpo.get("pagamentos") or [], p.inteiro_ou_nada("caixa_id"), p.sessao.login)
    p.auditar("transporte-pago", f"compra {compra_id} resto {r['resto']:.2f}")
    return 200, r


@rota("POST", "/api/compras/transporte/estornar", "compras:estornar")
def _transporte_estornar(p: Pedido):
    compra_id = int(p.corpo["compra_id"])
    avisos = transporte_compra.estornar(p.con, compra_id, p.sessao.login, p.inteiro_ou_nada("caixa_id"))
    p.auditar("transporte-estornado", f"compra {compra_id}" + (f" · {' '.join(avisos)}" if avisos else ""))
    return 200, {"ok": True, "avisos": avisos}


@rota("GET", "/api/painel", "vendas:ver")
def _painel(p: Pedido):
    return 200, relatorios.painel(p.con)


# ---------- estoque ----------

@rota("GET", "/api/clientes/documento", "clientes:ver")
def _documento_cliente(p: Pedido):
    """Ficha cadastral e cartas de inclusão/exclusão no SPC (PDF) de um cliente: ?tipo=&cliente_id=."""
    from opensac_core import cartas_clientes
    tipo, cid = p.query.get("tipo", ""), p.query.get("cliente_id", "")
    if not cid.isdigit():
        raise ErroNegocio("escolha o cliente")
    vinculos_vendedor.conferir_cliente(*_quem(p), int(cid))
    with _acentos(p):
        dados = cartas_clientes.documento_pdf(p.con, tipo, int(cid), configuracao.obter(p.con, "empresa_nome"))
    p.auditar("documento-cliente", f"{tipo} cliente {cid}")
    return Arquivo(dados, f"{tipo}-{cid}.pdf")


@rota("GET", "/api/clientes/extras", "clientes:ver")
def _extras_cliente(p: Pedido):
    vinculos_vendedor.conferir_cliente(*_quem(p), int(p.query["id"]))
    return 200, cadastros.extras_cliente(p.con, int(p.query["id"]))


@rota("POST", "/api/clientes/extras", "clientes:editar")
def _salvar_extras_cliente(p: Pedido):
    vinculos_vendedor.conferir_cliente(*_quem(p), int(p.corpo["id"]))
    cadastros.salvar_extras_cliente(p.con, int(p.corpo["id"]), p.corpo.get("contatos") or [],
                                    p.corpo.get("referencias") or [])
    p.auditar("cliente-extras", f"cliente {p.corpo['id']}")
    return 200, {"ok": True}


@rota("GET", "/api/produtos/detalhe", "produtos:ver")
def _detalhe_produto(p: Pedido):
    vinculos_produto.conferir(p.con, p.sessao.login, p.sessao.permissoes, [int(p.query["id"])])
    return 200, cadastros.detalhe_produto(p.con, int(p.query["id"]))


@rota("POST", "/api/produtos/embalagens", "produtos:editar")
def _salvar_embalagens(p: Pedido):
    produto_id = int(p.corpo["id"])
    embalagens.salvar(p.con, produto_id, p.corpo.get("embalagens") or [], p.opcional("venda_padrao"))
    p.auditar("embalagens", f"produto {produto_id}")
    return 200, {"ok": True}


@rota("POST", "/api/produtos/entrada", "produtos:estoque")
def _entrada_estoque(p: Pedido):
    produto_id, quantidade = int(p.corpo["produto_id"]), float(p.corpo["quantidade"])
    r = embalagens.entrada(p.con, produto_id, p.opcional("embalagem"), quantidade, p.sessao.login)
    p.auditar("estoque-entrada", f"produto {produto_id}: +{num_txt(r['entrou'])} ({num_txt(quantidade)} {p.opcional('embalagem') or 'un'})")
    return 200, r


@rota("GET", "/api/produtos/margem", "produtos:ver")
def _margem(p: Pedido):
    return 200, {"preco": cadastros.margem_para_preco(float(p.query["custo"]), float(p.query["margem"]))}


@rota("GET", "/api/baixas", "estoque:ver")
def _listar_baixas(p: Pedido):
    return 200, servicos.listar_baixas(p.con, p.query.get("tipo") or None, **_filtro_da_lista(p))


@rota("GET", "/api/baixas/detalhe", "estoque:ver")
def _detalhe_baixa(p: Pedido):
    return 200, servicos.obter_baixa(p.con, int(p.query.get("id", 0)))


@rota("POST", "/api/baixas/observacoes", "estoque:baixar")
def _observacoes_baixa(p: Pedido):
    baixa_id = int(p.corpo["baixa_id"])
    servicos.alterar_observacoes_baixa(p.con, baixa_id, p.opcional("observacoes"))
    p.auditar("baixa-observacao", f"id {baixa_id}")
    return 200, {"ok": True}


@rota("POST", "/api/baixas", "estoque:baixar")
def _criar_baixa(p: Pedido):
    itens = [(int(i["produto_id"]), float(i["quantidade"])) for i in p.corpo["itens"]]
    _exigir_troca_de_data(p, "estoque:alterar-data", p.opcional("data"))
    baixa = servicos.registrar_baixa(p.con, str(p.corpo["tipo"]), itens, data=p.opcional("data"), motivo=p.opcional("motivo"),
                                     destinatario=p.opcional("destinatario"),
                                     observacoes=p.opcional("observacoes"), chave=p.opcional("chave"))
    p.auditar(f"baixa-{p.corpo['tipo']}", f"id {baixa}")
    return 201, {"id": baixa}


@rota("POST", "/api/baixas/estornar", "estoque:baixar")
def _estornar_baixa(p: Pedido):
    servicos.estornar_baixa(p.con, int(p.corpo["baixa_id"]))
    p.auditar("baixa-estornada", f"id {int(p.corpo['baixa_id'])}")
    return 200, {"ok": True}


# ---------- financeiro ----------

def _contas_em_aberto(tipo: str):
    def listar(p: Pedido):
        limite = int(p.query["limite"]) if p.query.get("limite", "").isdigit() else None
        return 200, [dict(linha) for linha in servicos.contas_em_aberto(p.con, tipo, limite)]
    rota("GET", f"/api/contas/{tipo}", "financeiro:ver")(listar)


_contas_em_aberto("receber")
_contas_em_aberto("pagar")


@rota("GET", "/api/contas/calcular", "financeiro:ver")
def _calcular_titulo(p: Pedido):
    q = p.query
    juro = q.get("juro_mensal")
    return 200, financeiro.calcular(p.con, int(q["titulo_id"]), q.get("data"), float(q.get("desconto", 0)),
                                    float(juro) if juro not in (None, "") else None)


@rota("GET", "/api/contas/parte", "financeiro:ver")
def _contas_da_parte(p: Pedido):
    q = p.query
    return 200, financeiro.contas_da_parte(p.con, q.get("tipo", "receber"), q.get("parte_id"),
                                           q.get("quitadas") == "1", q.get("data"))


@rota("GET", "/api/contas/lista", "financeiro:ver")
def _contas_lista(p: Pedido):
    q = p.query
    return 200, contas.listar(p.con, q.get("tipo", "receber"), q.get("parte_id"), q.get("situacao", "abertas"),
                              q.get("venc_de"), q.get("venc_ate"), q.get("rec_de"), q.get("rec_ate"), q.get("documento"),
                              q.get("origem_id"), q.get("obs_venda") == "1")


@rota("GET", "/api/contas/titulo", "financeiro:ver")
def _conta(p: Pedido):
    return 200, contas.obter(p.con, int(p.query["id"]))


@rota("GET", "/api/contas/itens", "financeiro:ver")
def _conta_itens(p: Pedido):
    return 200, contas.itens_da_origem(p.con, int(p.query["id"]))


@rota("GET", "/api/contas/resumo", "financeiro:ver")
def _conta_resumo(p: Pedido):
    return 200, contas.resumo_da_parte(p.con, p.query.get("tipo", "receber"), p.query["parte_id"])


@rota("POST", "/api/contas/salvar", "financeiro:baixar")
def _conta_salvar(p: Pedido):
    tid = p.corpo.get("id")
    novo = contas.salvar(p.con, p.corpo.get("tipo", "receber"), p.corpo, int(tid) if tid else None)
    p.auditar("conta-salva", f"título {novo}")
    return 200, {"id": novo}


@rota("POST", "/api/contas/excluir", "financeiro:baixar")
def _conta_excluir(p: Pedido):
    tid = int(p.corpo["id"])
    contas.excluir(p.con, tid)
    p.auditar("conta-excluida", f"título {tid}")
    return 200, {"ok": True}


@rota("GET", "/api/inadimplencia", "financeiro:ver")
def _inadimplencia(p: Pedido):
    return 200, relatorios.inadimplencia(p.con)


@rota("GET", "/api/lembretes", "financeiro:ver")
def _lembretes(p: Pedido):
    q = p.query
    return 200, relatorios.lembretes(p.con, q.get("data") or None, q.get("receber", "1") == "1",
                                     q.get("pagar", "1") == "1", q.get("aniversarios", "1") == "1")


@rota("POST", "/api/pagar", "financeiro:baixar")
def _pagar(p: Pedido):
    titulo, valor = int(p.corpo["titulo_id"]), float(p.corpo["valor"])
    saldo = servicos.receber(p.con, titulo, valor)
    p.auditar("pagamento", f"título {titulo} valor {valor:.2f}")
    return 200, {"saldo": saldo}


@rota("POST", "/api/contas/receber-titulo", "financeiro:baixar")
def _receber_titulo(p: Pedido):
    titulo = int(p.corpo["titulo_id"])
    dia = p.opcional("data")
    if (dia and dia != date.today().isoformat() and configuracao.obter(p.con, "crediario_alterar_data_receb") != "1"
            and p.con.execute("SELECT tipo FROM titulos WHERE id = ?", (titulo,)).fetchone()[0] == "receber"):
        raise ErroNegocio("mudar a data do recebimento está desligado (Configurações gerais > Crediário)")
    r = financeiro.receber_titulo(p.con, titulo, float(p.corpo["valor"]), p.opcional("data"),
                                  float(p.corpo.get("desconto", 0)), p.opcional("restante"),
                                  float(p.corpo["juro_mensal"]) if p.corpo.get("juro_mensal") not in (None, "") else None,
                                  p.opcional("forma"), p.inteiro_ou_nada("caixa_id"))
    p.auditar("recebimento", f"título {titulo} total {r['recebido']:.2f}"
              + (f" juro {float(p.corpo['juro_mensal']):.2f}%" if p.corpo.get("juro_mensal") not in (None, "") else ""))
    return 200, r


# ---------- caixa (abertura, sangria, suprimento, fechamento) ----------
@rota("GET", "/api/caixa/aberto", "vendas:ver")
def _caixa_aberto(p: Pedido):
    c = caixa.aberto(p.con, int(p.query.get("numero") or 1))
    return 200, {"caixa": c, "obrigatorio": configuracao.obter(p.con, "caixa_obrigatorio") == "1",
                 "troco_padrao": configuracao.obter(p.con, "caixa_troco_padrao")}


@rota("GET", "/api/caixa/resumo", "vendas:ver")
def _caixa_resumo(p: Pedido):
    return 200, caixa.resumo(p.con, int(p.query["id"]))


@rota("GET", "/api/caixa/pdf", "vendas:ver")
def _caixa_pdf(p: Pedido):
    caixa_id = int(p.query["id"])
    return Arquivo(pdf.caixa_pdf(p.con, caixa_id, configuracao.obter(p.con, "empresa_nome")), f"caixa-{caixa_id}.pdf")


@rota("GET", "/api/caixa/lista", "vendas:ver")
def _caixa_lista(p: Pedido):
    return 200, caixa.listar(p.con, p.query.get("numero") or None)


@rota("POST", "/api/caixa/abrir", "vendas:criar")
def _caixa_abrir(p: Pedido):
    novo = caixa.abrir(p.con, int(p.corpo.get("numero") or 1), p.corpo.get("troco_inicial") or 0, p.sessao.login)
    p.auditar("caixa-aberto", f"caixa {novo} troco {float(p.corpo.get('troco_inicial') or 0):.2f}")
    return 201, {"id": novo}


@rota("POST", "/api/caixa/movimento", "vendas:criar")
def _caixa_movimento(p: Pedido):
    tipo = p.corpo.get("tipo", "")
    motivo = configuracao.conferir_texto(p.con, "caixa_motivo", p.opcional("motivo"))
    novo = caixa.movimentar(p.con, int(p.corpo["caixa_id"]), tipo, p.corpo.get("valor"), motivo, p.sessao.login)
    p.auditar(f"caixa-{tipo}", f"caixa {p.corpo['caixa_id']} valor {float(p.corpo.get('valor') or 0):.2f}")
    return 201, {"id": novo}


@rota("POST", "/api/caixa/fechar", "vendas:criar")
def _caixa_fechar(p: Pedido):
    r = caixa.fechar(p.con, int(p.corpo["caixa_id"]), p.corpo.get("contado") or {}, p.sessao.login, p.opcional("observacoes") or "")
    p.auditar("caixa-fechado", f"caixa {p.corpo['caixa_id']} diferença {r['diferenca']:.2f}")
    return 200, r


@rota("POST", "/api/contas/estornar", "financeiro:baixar")
def _estornar_recebimento(p: Pedido):
    titulo = int(p.corpo["titulo_id"])
    financeiro.estornar_recebimento(p.con, titulo)
    p.auditar("recebimento-estornado", f"título {titulo}")
    return 200, {"ok": True}


@rota("POST", "/api/contas/cancelar", "financeiro:baixar")
def _cancelar_titulo(p: Pedido):
    titulo = int(p.corpo["titulo_id"])
    financeiro.cancelar_titulo(p.con, titulo, str(p.opcional("motivo") or ""))
    p.auditar("conta-cancelada", f"título {titulo}")
    return 200, {"ok": True}


@rota("GET", "/api/produtos/parados", "produtos:editar")
def _produtos_parados(p: Pedido):
    return 200, catalogo.parados(p.con, p.query.get("filtro", "recente"), int(p.query.get("dias") or 365))


@rota("POST", "/api/produtos/desativar", "produtos:editar")
def _desativar_produtos(p: Pedido):
    n = catalogo.desativar(p.con, [int(i) for i in p.corpo["produtos"]])
    p.auditar("produtos-desativados", f"{n} produto(s)")
    return 200, {"produtos": n}


@rota("POST", "/api/produtos/criar-codigos-barras", "produtos:editar")
def _criar_codigos_barras(p: Pedido):
    n = catalogo.criar_codigos_barras(p.con, p.corpo.get("produtos"))
    p.auditar("codigos-de-barras-criados", f"{n} produto(s)")
    return 200, {"produtos": n}


@rota("POST", "/api/contas/parcelar", "financeiro:baixar")
def _parcelar(p: Pedido):
    c = p.corpo
    ids = financeiro.parcelamento_manual(
        p.con, c.get("tipo", "receber"), c["parte_id"], float(c["valor"]), int(c["parcelas"]),
        int(c.get("prazo", 30)), int(c.get("intervalo", 30)), p.opcional("data"),
        documento=p.opcional("documento"), juro_mensal=float(c.get("juro_mensal", 0)),
        lista=[(x["vencimento"], x["valor"]) if isinstance(x, dict) else tuple(x) for x in c["lista"]] if c.get("lista") else None)
    p.auditar("parcelamento-manual", f"{len(ids)} parcela(s)")
    return 201, {"ids": ids}


@rota("POST", "/api/contas/juro-lote", "financeiro:baixar")
def _juro_em_lote(p: Pedido):
    juro = float(p.corpo["juro"])
    n = financeiro.alterar_juro_lote(p.con, p.corpo.get("tipo", "receber"), juro, p.opcional("parte_id"),
                                     p.opcional("venc_de"), p.opcional("venc_ate"))
    p.auditar("juro-em-lote", f"{n} título(s) → {juro:.2f}%")
    return 200, {"alterados": n}


# ---------- sistema ----------

@rota("GET", "/api/auditoria", "auditoria:ver")
def _auditoria(p: Pedido):
    linhas = p.con.execute(
        "SELECT id, quando, usuario, acao, detalhe, origem FROM auditoria ORDER BY quando DESC, id DESC LIMIT ?",
        (_limite(p),)).fetchall()
    return 200, {"integra": seguranca.verificar_auditoria(p.con) is None, "registros": [dict(x) for x in linhas]}


@rota("GET", "/api/produtos/consulta", "produtos:ver")
def _produto_consulta(p: Pedido):
    """Produtos > Consultas: ?tipo=vendas|compras|movimentacao|manual&produto_id= (manual sem produto = de todos)."""
    from opensac_core import relatorios_produtos as RP
    tipo, pid = p.query.get("tipo"), p.query.get("produto_id")
    pid = int(pid) if str(pid or "").isdigit() else None
    if tipo == "manual":
        return 200, RP.alteracoes_manuais(p.con, pid, _limite(p))
    if pid is None:
        raise ErroNegocio("escolha o produto")
    vinculos_produto.conferir(p.con, p.sessao.login, p.sessao.permissoes, [pid])
    if tipo == "compras":
        if not seguranca.pode(p.sessao.permissoes, "produtos:editar"):  # mostra o custo
            return 403, {"erro": "sem permissão para ver o custo das compras", "autorizacao": True}
        return 200, RP.ultimas_compras(p.con, pid, _limite(p))
    if tipo == "vendas":
        return 200, RP.ultimas_vendas(p.con, pid, _limite(p))
    if tipo == "movimentacao":
        return 200, RP.movimentacao(p.con, pid, _limite(p))
    raise ErroNegocio("consulta: vendas, compras, movimentacao ou manual")


@rota("GET", "/api/codigos", "produtos:ver")
def _codigos(p: Pedido):
    """Bancos, Unidades federativas e NCM (código + nome); ?tipo=banco|uf|ncm&busca=."""
    from opensac_core import codigos
    return 200, codigos.listar(p.con, str(p.query.get("tipo", "")), str(p.query.get("busca", "")))


@rota("POST", "/api/codigos", "configuracoes:editar")
def _codigos_salvar(p: Pedido):
    from opensac_core import codigos
    tipo = str(p.corpo.get("tipo", ""))
    if p.corpo.get("excluir"):
        codigos.excluir(p.con, tipo, str(p.corpo.get("codigo", "")))
        p.auditar("codigo-excluir", f"{tipo} {p.corpo.get('codigo')}")
        return 200, {"ok": True}
    codigo = codigos.salvar(p.con, tipo, p.corpo.get("dados") or {}, p.corpo.get("antigo") or None)
    p.auditar("codigo-salvar", f"{tipo} {codigo}")
    return 200, {"codigo": codigo}


@rota("GET", "/api/vendedor-externo", "vendedores:editar")
def _vendedor_externo_config(p: Pedido):
    """Regras do último arquivo gerado para o vendedor (para a tela já vir preenchida)."""
    from opensac_core import vendedor_externo as VE
    return 200, VE.configuracao_salva(p.con, int(p.query.get("vendedor") or 0))


@rota("POST", "/api/vendedor-externo/exportar", "vendedores:editar")
def _vendedor_externo_exportar(p: Pedido):
    """Ferramentas > OpenSAC Portátil > Exportar: arquivo (.osv) com clientes, produtos e as regras do vendedor."""
    from opensac_core import vendedor_externo as VE
    opcoes = p.corpo.get("opcoes") or {}
    if opcoes.get("ver_custo") and not seguranca.pode(p.sessao.permissoes, "produtos:editar"):
        return 403, {"erro": "sem permissão para liberar o preço de custo ao vendedor", "autorizacao": True}
    try:
        vid = int(p.corpo.get("vendedor_id"))
    except (TypeError, ValueError):
        raise ErroNegocio("escolha o vendedor") from None
    nome, conteudo = VE.exportar(p.con, vid, opcoes, str(p.corpo.get("senha") or ""),
                                 configuracao.obter(p.con, "empresa_nome"))
    p.auditar("vendedor-externo-exportar", f"vendedor {vid}")
    return 200, {"nome": nome, "conteudo": conteudo.decode()}


@rota("POST", "/api/vendedor-externo/importar", "vendas:criar")
def _vendedor_externo_importar(p: Pedido):
    """Ferramentas > OpenSAC Portátil > Importar: clientes novos e pedidos (viram vendas não concluídas)."""
    from opensac_core import vendedor_externo as VE
    r = VE.importar(p.con, str(p.corpo.get("conteudo") or "").encode())
    p.auditar("vendedor-externo-importar", f"vendedor {r['vendedor']}: {r['pedidos']} pedido(s), {r['clientes_novos']} cliente(s)")
    return 200, r


@rota("GET", "/api/vendas/importadas", "vendas:ver")
def _vendas_importadas(p: Pedido):
    from opensac_core import vendedor_externo as VE
    return 200, VE.importadas(p.con)


@rota("POST", "/api/consulta-sql", "usuarios:gerenciar")
def _consulta_sql(p: Pedido):
    """Ferramentas > Consulta SQL (só administrador): SELECT com :parâmetros, só leitura; fica na auditoria."""
    from opensac_core import consulta_sql
    sql, valores = str(p.corpo.get("sql", "")), p.corpo.get("valores") or {}
    try:
        limite = max(1, min(int(p.corpo.get("limite") or 1000), 1_000_000))
    except (TypeError, ValueError):
        limite = 1000
    if not isinstance(valores, dict):
        raise ErroNegocio("valores dos parâmetros inválidos")
    try:
        r = consulta_sql.executar(p.estado.caminho_banco, sql, valores, limite)
    except ErroNegocio:
        p.auditar("consulta-sql-recusada", sql[:300])
        raise
    p.auditar("consulta-sql", f"{sql[:300]} -> {len(r['linhas'])}")
    return 200, r


@rota("POST", "/api/ajustar-geradores", "diagnostico:corrigir")
def _ajustar_geradores(p: Pedido):
    """Ferramentas > Ajustar geradores de códigos: a contagem automática volta a seguir o último código de cada área."""
    from opensac_core import consulta_sql
    ajustados = consulta_sql.ajustar_geradores(p.con)
    p.auditar("ajustar-geradores", ", ".join(f"{a['area']} {a['antes']}->{a['agora']}" for a in ajustados) or "nada a ajustar")
    return 200, {"ajustados": ajustados}


@rota("POST", "/api/filtro-sql", "usuarios:gerenciar")
def _filtro_sql(p: Pedido):
    """Filtro SQL do manual (só administrador): devolve os ids que satisfazem a condição; só lê."""
    tela, expressao = str(p.corpo.get("tela", "")), str(p.corpo.get("expressao", ""))
    try:
        ids = filtro_sql.filtrar(p.estado.caminho_banco, tela, expressao)
    except filtro_sql.FiltroInvalido as e:
        p.auditar("filtro-sql-recusado", f"{tela}: {expressao[:200]}")
        return 400, {"erro": str(e)}
    p.auditar("filtro-sql", f"{tela}: {expressao[:200]} -> {len(ids)}")
    return 200, {"ids": ids}


@rota("GET", "/api/diagnostico", "diagnostico:ver")
def _diagnostico(p: Pedido):
    return 200, [a.como_dict() for a in diagnostico.diagnosticar(p.con, p.estado.caminho_banco)]


@rota("POST", "/api/diagnostico/corrigir", "diagnostico:corrigir")
def _corrigir(p: Pedido):
    ids = p.corpo.get("ids")
    resultado = diagnostico.corrigir(p.con, p.estado.caminho_banco, set(ids) if isinstance(ids, list) else None)
    p.auditar("diagnostico-corrigir", "; ".join(resultado["feito"]) or "nada a corrigir")
    return 200, resultado


PREFERENCIAS = ("venda_imprimir_ao_concluir", "pdv_imprimir_ao_concluir", "venda_nova_apos_concluir", "lista_unidades", "produto_unidade_da_lista", "produto_obrigatorios", "empresa_nome",
                "venda_alterar_data", "venda_alterar_preco", "venda_dados_cheque", "venda_alterar_comissao", "venda_alterar_st_icms", "crediario_alterar_data_receb",
                "crediario_verificar_orcamento", "crediario_verificar_pedido", "casas_desconto", "casas_preco", "casas_custo", "markup_tipo",
                "markup_ao_mudar_custo", "venda_aviso_cliente_concluir",
                # pagamento no app de celular (o mesmo do terminal)
                "taxa_credito", "taxa_debito", "taxa_pix", "pagamento_dividido", "crediario_parcelas", "crediario_alterar",
                "crediario_prazo_inicial", "crediario_intervalo", "crediario_dia_fixo", "crediario_mesmo_dia", "devolucao_alterar_data", "crediario_mostrar_situacao", "textos_limite_original", "relatorio_tabelas_sem_limite",
                "venda_exige_vendedor", "caixa_obrigatorio", "textos_maiusculos", "tef_integrador", "backup_tecnobyte", "conferencia_quantidade")


@rota("GET", "/api/pix", "vendas:criar")
def _pix(p: Pedido):
    """Pix copia e cola + QR do valor, com a chave da loja (Configurações gerais > Pagamento e Pix)."""
    todas = configuracao.todas(p.con)
    codigo = pix.payload(todas.get("pix_chave", ""), todas.get("pix_nome", ""), todas.get("pix_cidade", ""),
                         float(p.query.get("valor") or 0) or None)
    return 200, {"codigo": codigo, "matriz": pix.matriz_qr(codigo)}


@rota("GET", "/api/preferencias", QUALQUER_LOGADO)
def _preferencias(p: Pedido):
    """O que o terminal precisa saber para funcionar (sem nada sensível): qualquer usuário logado lê."""
    todas = configuracao.todas(p.con)
    return 200, {k: todas[k] for k in PREFERENCIAS}


@rota("GET", "/api/configuracoes", "configuracoes:ver")
def _ver_configuracoes(p: Pedido):
    todas = configuracao.todas(p.con)
    todas["backup_pasta_completa"] = str(backup.pasta_backup(p.con, p.estado.caminho_banco))
    return 200, todas


def _senha_do_app(p: Pedido):
    """No app de celular, mudar configuração pede a senha de quem está mexendo (toque sem querer não muda nada).
    Devolve a resposta de recusa, ou None se pode seguir. O programa do computador não pede."""
    senha = str(p.corpo.pop("_senha", "") or "")
    if getattr(p.sessao, "canal", "terminal") != "app":
        return None
    if senha and servicos.autenticar(p.con, p.sessao.login, senha):
        return None
    p.auditar("senha-confirmacao-errada", "configuração pelo app")
    return 403, {"erro": "Senha errada: nada foi mudado." if senha else "Digite sua senha para confirmar.", "senha_errada": True}


@rota("POST", "/api/configuracoes", "configuracoes:editar")
def _salvar_configuracoes(p: Pedido):
    if (recusa := _senha_do_app(p)) is not None:
        return recusa
    for chave, valor in p.corpo.items():
        configuracao.definir(p.con, chave, valor)
    p.auditar("configuracao-alterada", ", ".join(sorted(p.corpo)))
    return 200, configuracao.todas(p.con)


@rota("POST", "/api/empresa/logo", "configuracoes:editar")
def _salvar_logo(p: Pedido):
    try:
        logo.salvar(p.con, str(p.corpo.get("tela", "")), str(p.corpo.get("impressao", "")))
    except logo.ErroLogo as e:
        raise ErroNegocio(str(e)) from None
    p.auditar("logo-alterada", "")
    return 200, {"ok": True}


@rota("POST", "/api/empresa/logo/remover", "configuracoes:editar")
def _remover_logo(p: Pedido):
    logo.remover(p.con)
    p.auditar("logo-removida", "")
    return 200, {"ok": True}



# ---------- imprimir pelo celular (impressoras do servidor e dos terminais) ----------

_IMPRESSORAS_SERVIDOR: dict = {"quando": 0.0, "lista": []}


def _impressoras_servidor() -> list[dict]:
    import time
    if time.monotonic() - _IMPRESSORAS_SERVIDOR["quando"] > 60:  # consultar o Windows demora: guarda por 1 minuto
        _IMPRESSORAS_SERVIDOR.update(quando=time.monotonic(), lista=impressao_remota.listar_locais())
    return _IMPRESSORAS_SERVIDOR["lista"]


def _nome_servidor() -> str:
    import socket
    return socket.gethostname() or "Servidor"


@rota("GET", "/api/impressoras", QUALQUER_LOGADO)
def _impressoras(p: Pedido):
    return 200, {"computadores": impressao_remota.computadores(p.con, _nome_servidor(), _impressoras_servidor())}


@rota("POST", "/api/impressoras/registrar", QUALQUER_LOGADO)
def _impressoras_registrar(p: Pedido):
    impressao_remota.registrar(p.con, str(p.corpo.get("computador") or ""), list(p.corpo.get("impressoras") or []))
    return 200, {"ok": True}


@rota("GET", "/api/impressoras/fila", QUALQUER_LOGADO)
def _impressoras_fila(p: Pedido):
    return 200, impressao_remota.pendentes(p.con, str(p.query.get("computador") or ""))


@rota("GET", "/api/impressoras/arquivo", QUALQUER_LOGADO)
def _impressoras_arquivo(p: Pedido):
    return Arquivo(impressao_remota.arquivo(p.con, int(p.query["id"]), str(p.query.get("computador") or "")), "imprimir.pdf")


@rota("POST", "/api/impressoras/feito", QUALQUER_LOGADO)
def _impressoras_feito(p: Pedido):
    impressao_remota.concluir(p.con, int(p.corpo["id"]), str(p.corpo.get("computador") or ""), str(p.corpo.get("erro") or ""))
    return 200, {"ok": True}


@rota("GET", "/api/impressoras/situacao", QUALQUER_LOGADO)
def _impressoras_situacao(p: Pedido):
    return 200, impressao_remota.situacao(p.con, int(p.query["id"]))


@rota("POST", "/api/imprimir", QUALQUER_LOGADO)
def _imprimir(p: Pedido):
    """Gera o PDF de uma rota do próprio servidor (com a permissão de quem pediu) e imprime no computador escolhido."""
    import urllib.parse
    alvo = urllib.parse.urlsplit(str(p.corpo.get("pdf") or ""))
    entrada = ROTAS.get(("GET", alvo.path))
    if entrada is None or not alvo.path.startswith("/api/"):
        raise ErroNegocio("só dá para imprimir os PDFs do OpenSAC")
    permissao, funcao = entrada
    if permissao and not seguranca.pode(p.sessao.permissoes, permissao):
        return 403, {"erro": "sem permissão para este documento"}
    consulta = {k: v[0] for k, v in urllib.parse.parse_qs(alvo.query).items()}
    da_copia = p.copia is not None and not tecnobyte.daqui(alvo.path)
    resposta = funcao(Pedido(p.copia if da_copia else p.con, p.sessao, p.estado, p.origem, {}, consulta))
    if not isinstance(resposta, Arquivo) or resposta.tipo != "application/pdf":
        raise ErroNegocio(resposta[1].get("erro", "não deu para gerar o PDF") if isinstance(resposta, tuple) else "não é um PDF")
    computador = str(p.corpo.get("computador") or "").strip()
    impressora = str(p.corpo.get("impressora") or "").strip() or None
    titulo = str(p.corpo.get("titulo") or resposta.nome)[:120]
    if not computador or computador == _nome_servidor():
        impressao_remota.imprimir_pdf(resposta.dados, impressora)
        p.auditar("imprimir-celular", f"{titulo} em {impressora or 'padrão'} (servidor)")
        return 200, {"impresso": True}
    pedido = impressao_remota.enfileirar(p.con, computador, impressora or "", titulo, resposta.dados, p.sessao.login)
    p.auditar("imprimir-celular", f"{titulo} em {impressora or 'padrão'} ({computador})")
    return 200, {"impresso": False, "pedido": pedido}


# ---------- Tecnobyte ao vivo (só leitura lá) ----------
_CHAVES_TECNOBYTE = ("ativo", "banco", "servidor", "porta", "minutos", "na_hora", "mao_dupla")


@rota("GET", "/api/tecnobyte", "configuracoes:ver")
def _tecnobyte(p: Pedido):
    s = tecnobyte.situacao(p.estado.caminho_banco)
    op = tecnobyte.opcoes(p.con)
    return 200, {**op, "bandeja": configuracao.obter(p.con, "servidor_bandeja") == "1", "senha_guardada": bool(integracoes.segredos("tecnobyte").get("senha")),
                 "sugestoes": [] if op["banco"] else tecnobyte.procurar_banco(), "pronta": bool(tecnobyte.copia(p.estado.caminho_banco, op)),
                 **{k: s.get(k) for k in ("fase", "progresso", "erro", "atualizado_em")}, **_situacao_mao_dupla(p, op, s)}


def _situacao_mao_dupla(p: Pedido, op: dict, s: dict) -> dict:
    """O que a tela mostra da mão dupla: as vendas esperando e, antes de ligar, o que só existe no OpenSAC."""
    from opensac_vault import esperando, gemeo
    if op["mao_dupla"]:
        return {"esperando": esperando.listar(p.con), "guardado": s.get("guardado"), "guardado_la": s.get("guardado_la")}
    return {"esperando": [], **({"so_da_loja": gemeo.so_da_loja(p.con)} if p.query.get("contar") else {})}


def _opcoes_tecnobyte(p: Pedido) -> dict:
    op = {**tecnobyte.opcoes(p.con), **{k: p.corpo[k] for k in _CHAVES_TECNOBYTE if k in p.corpo}}
    porta, minutos = int(op["porta"] or 3050), int(op["minutos"] or 5)
    if not 1 <= porta <= 65535 or not 1 <= minutos <= 1440:
        raise ErroNegocio("porta entre 1 e 65535; atualizar a cada 1 a 1440 minutos")
    return {"ativo": bool(op["ativo"]), "banco": str(op["banco"] or "").strip()[:250],
            "servidor": str(op["servidor"] or "").strip()[:100] or "localhost", "porta": porta, "minutos": minutos, "na_hora": bool(op["na_hora"]),
            "mao_dupla": bool(op["ativo"] and op["mao_dupla"])}


@rota("POST", "/api/tecnobyte", "configuracoes:editar")
def _tecnobyte_salvar(p: Pedido):
    op, era = _opcoes_tecnobyte(p), tecnobyte.opcoes(p.con)
    if era["mao_dupla"] and op["mao_dupla"] and any(op[k] != era[k] for k in ("banco", "servidor", "porta")) and (n := tecnobyte.esperando_por_la(p.con)):
        raise ErroNegocio(f"há {n} venda(s) esperando para entrar no Tecnobyte: ligue o computador dele, clique em Atualizar agora e tente de novo")
    if p.corpo.get("senha"):
        integracoes.guardar_segredos("tecnobyte", {"senha": str(p.corpo["senha"])[:100]})
    if op["ativo"]:
        tecnobyte.testar(op)  # só liga se abrir de verdade
    for k, v in op.items():
        configuracao.definir(p.con, f"tecnobyte_{k}", v)
    if "bandeja" in p.corpo:
        configuracao.definir(p.con, "servidor_bandeja", bool(p.corpo["bandeja"]))
    if era["mao_dupla"] and not op["mao_dupla"]:
        with p.estado.ponte.trava:  # nada sendo gravado lá neste instante
            tecnobyte.separar(p.estado.caminho_banco)
    p.auditar("tecnobyte", f"{'mão dupla ligada' if op['mao_dupla'] else 'ligado' if op['ativo'] else 'desligado'}: {op['servidor']} {op['banco']}")
    p.estado.ponte.pedir()
    return _tecnobyte(p)


@rota("POST", "/api/tecnobyte/testar", "configuracoes:editar")
def _tecnobyte_testar(p: Pedido):
    if p.corpo.get("senha"):
        integracoes.guardar_segredos("tecnobyte", {"senha": str(p.corpo["senha"])[:100]})
    return 200, tecnobyte.testar(_opcoes_tecnobyte(p))


@rota("POST", "/api/tecnobyte/atualizar", "configuracoes:editar")
def _tecnobyte_atualizar(p: Pedido):
    p.estado.ponte.pedir(refazer=bool(p.corpo.get("refazer")), recusadas=True)
    return 202, {"ok": True}


@rota("POST", "/api/tecnobyte/descartar", "configuracoes:editar")
def _tecnobyte_descartar(p: Pedido):
    from opensac_vault import esperando
    total = esperando.descartar(p.con, int(p.corpo["id"]))
    p.auditar("tecnobyte-venda-descartada", f"venda recusada pelo Tecnobyte: {reais(total)}")
    return _tecnobyte(p)


# ---------- terminal com a última cópia do banco ----------
@rota("GET", "/api/copia/terminais", "usuarios:gerenciar")
def _copia_terminais(p: Pedido):
    return 200, copia_terminal.listar(p.con)


@rota("POST", "/api/copia/autorizar", "usuarios:gerenciar")
def _copia_autorizar(p: Pedido):
    novo = copia_terminal.autorizar(p.con, str(p.corpo.get("nome", "")), p.sessao.login)
    p.auditar("copia-no-terminal-autorizada", str(p.corpo.get("nome", ""))[:60])
    return 201, novo


@rota("POST", "/api/copia/cancelar", "usuarios:gerenciar")
def _copia_cancelar(p: Pedido):
    copia_terminal.cancelar(p.con, int(p.corpo["id"]))
    p.auditar("copia-no-terminal-cancelada", str(p.corpo["id"]))
    return 200, {"ok": True}


@rota("POST", "/api/backup/senha", "configuracoes:editar")
def _senha_backup(p: Pedido):
    backup.definir_senha(p.con, str(p.corpo.get("senha", "")))
    p.auditar("backup-senha-definida")
    return 200, {"ok": True}


@rota("GET", "/api/notificacoes", QUALQUER_LOGADO)
def _notificacoes(p: Pedido):
    """Avisos que este usuário pode receber e o que este aparelho escolheu (endpoint = a inscrição do aparelho)."""
    eventos = notificacoes.eventos_para(p.sessao.permissoes)
    pref = notificacoes.preferencias(p.con, p.sessao.login, str(p.query.get("endpoint", "")))
    return 200, {"chave": notificacoes.chave_publica(p.con), **pref,
                 "lista": [{"id": k, "titulo": v[0], "texto": v[1]} for k, v in eventos.items()],
                 "hora_resumo": configuracao.obter(p.con, "notificacao_hora_resumo")}


@rota("POST", "/api/notificacoes/inscrever", QUALQUER_LOGADO)
def _notificacoes_inscrever(p: Pedido):
    r = notificacoes.inscrever(p.con, p.sessao.login, p.corpo.get("inscricao") or {}, p.corpo.get("eventos"),
                               p.corpo.get("venda_minima"))
    p.auditar("notificacoes-ativadas", "")
    return 200, r


@rota("POST", "/api/notificacoes/preferencias", QUALQUER_LOGADO)
def _notificacoes_preferencias(p: Pedido):
    return 200, notificacoes.alterar(p.con, p.sessao.login, str(p.corpo.get("endpoint", "")), p.corpo.get("eventos"),
                                     p.corpo.get("venda_minima"))


@rota("POST", "/api/notificacoes/sair", QUALQUER_LOGADO)
def _notificacoes_sair(p: Pedido):
    notificacoes.sair(p.con, p.sessao.login, str(p.corpo.get("endpoint", "")))
    return 200, {"ok": True}


@rota("POST", "/api/notificacoes/testar", QUALQUER_LOGADO)
def _notificacoes_testar(p: Pedido):
    endpoint = str(p.corpo.get("endpoint", ""))
    l = p.con.execute("SELECT * FROM inscricoes_push WHERE endpoint = ? AND login = ?", (endpoint, p.sessao.login)).fetchone()
    if l is None:
        raise ErroNegocio("ative as notificações neste aparelho primeiro")
    import json as _json
    corpo = _json.dumps({"titulo": "OpenSAC", "texto": "Notificações funcionando neste aparelho.", "tela": "inicio",
                         "tag": "teste"}, ensure_ascii=False).encode()
    try:
        cod = notificacoes.ENVIAR(endpoint, notificacoes.cifrar(corpo, l["p256dh"], l["auth"]),
                                  notificacoes._vapid(p.con, endpoint), 600)
    except OSError as e:
        raise ErroNegocio(f"o servidor da loja não conseguiu falar com o serviço de avisos (internet?): {e}") from None
    if cod >= 300:
        raise ErroNegocio(f"o serviço de avisos recusou ({cod}); desative e ative de novo neste aparelho")
    return 200, {"ok": True}


@rota("GET", "/api/backup/situacao", "configuracoes:editar")
def _situacao_backup(p: Pedido):
    return 200, backup.situacao(p.con, p.estado.caminho_banco)


@rota("GET", "/api/backup/andamento", QUALQUER_LOGADO)
def _andamento_backup(_p: Pedido):
    return 200, backup.andamento()


def _comecar_backup_completo(p: Pedido):
    """Um arquivo só, para o OpenSAC e o Tecnobyte. Só para quem ligou a opção (usa os dois programas)."""
    if configuracao.obter(p.con, "backup_tecnobyte") != "1":
        raise ErroNegocio("o backup que serve também no Tecnobyte está desligado (OpenSAC Vault, no computador servidor)")
    comecou = backup.pedir_unico(p.estado.caminho_banco, notificacoes.backup_feito)
    if comecou:
        p.auditar("backup-completo-pedido", "OpenSAC e Tecnobyte")
    return 202, {"feito": False, "comecou": comecou, "andamento": True}


@rota("POST", "/api/backup/pedir", QUALQUER_LOGADO)
def _pedir_backup(p: Pedido):
    """O terminal não tem programa de backup: pede, e o servidor faz a cópia aqui, na pasta dele. Quem não cuida das
    configurações pede no máximo um por hora (as cópias antigas são apagadas, então pedir sem parar gastaria as boas)."""
    s = backup.situacao(p.con, p.estado.caminho_banco)
    if not seguranca.pode(p.sessao.permissoes, "configuracoes:editar") and s["horas"] is not None and 0 <= s["horas"] < 1:
        return 200, {"feito": False, "ultimo": s["ultimo"]}
    if p.corpo.get("completo"):
        return _comecar_backup_completo(p)
    destino = backup.fazer_backup(p.con, p.estado.caminho_banco)
    p.auditar("backup-pedido-pelo-terminal", destino)
    return 200, {"feito": True, "arquivo": destino.replace("\\", "/").split("/")[-1],
                 "ultimo": backup.situacao(p.con, p.estado.caminho_banco)["ultimo"]}


@rota("POST", "/api/backup", "configuracoes:editar")
def _backup_agora(p: Pedido):
    if p.corpo.get("completo"):
        return _comecar_backup_completo(p)
    destino = backup.fazer_backup(p.con, p.estado.caminho_banco)
    p.auditar("backup-manual", destino)
    return 200, {"arquivo": destino}


# ---------- fabricantes, grupos e promoções ----------

def _tipo_lista(p: Pedido, pessoas: bool) -> str:
    """Fabricante/grupo usam as rotas de produtos; profissão, grupo de pessoa, localidade e país, as de pessoas."""
    tipo = str(p.query.get("tipo") or (p.corpo or {}).get("tipo") or "")
    if (tipo in catalogo.TIPOS_PESSOAS) != pessoas:
        raise ErroNegocio("tipo inválido para esta lista")
    return tipo


def _listar_classificacoes(p: Pedido, pessoas: bool):
    return 200, catalogo.listar(p.con, _tipo_lista(p, pessoas))


def _criar_classificacao(p: Pedido, pessoas: bool):
    tipo = _tipo_lista(p, pessoas)
    nome = catalogo.criar(p.con, tipo, p.corpo.get("nome"))
    p.auditar(f"{tipo}-criado", nome)
    return 201, {"nome": nome}


def _renomear_classificacao(p: Pedido, pessoas: bool):
    tipo = _tipo_lista(p, pessoas)
    n = catalogo.renomear(p.con, tipo, str(p.corpo.get("antigo", "")), p.corpo.get("novo"))
    p.auditar(f"{tipo}-renomeado", f"{p.corpo['antigo']} -> {p.corpo['novo']} ({n})")
    return 200, {"produtos": n}


def _excluir_classificacao(p: Pedido, pessoas: bool):
    tipo = _tipo_lista(p, pessoas)
    n = catalogo.excluir(p.con, tipo, str(p.corpo.get("nome", "")))
    p.auditar(f"{tipo}-excluido", f"{p.corpo['nome']} ({n})")
    return 200, {"produtos": n}


@rota("POST", "/api/listas-pessoas/uf", "clientes:editar")
def _localidade_uf(p: Pedido):
    r = catalogo.definir_uf(p.con, str(p.corpo.get("nome", "")), p.corpo.get("uf"))
    p.auditar("localidade-uf", f"{r['nome']} -> {r['uf'] or '(sem UF)'}")
    return 200, r


for _base, _pessoas, _area in (("/api/classificacoes", False, "produtos"), ("/api/listas-pessoas", True, "clientes")):
    rota("GET", _base, f"{_area}:ver")(lambda p, x=_pessoas: _listar_classificacoes(p, x))
    rota("POST", _base, f"{_area}:editar")(lambda p, x=_pessoas: _criar_classificacao(p, x))
    rota("POST", _base + "/renomear", f"{_area}:editar")(lambda p, x=_pessoas: _renomear_classificacao(p, x))
    rota("POST", _base + "/excluir", f"{_area}:editar")(lambda p, x=_pessoas: _excluir_classificacao(p, x))


@rota("GET", "/api/promocoes", "produtos:ver")
def _promocoes(p: Pedido):
    return 200, promocoes.listar(p.con)


@rota("POST", "/api/promocoes", "produtos:editar")
def _promocao_aplicar(p: Pedido):
    c = p.corpo
    n = catalogo.aplicar_promocao(p.con, float(c["desconto"]), str(c["inicio"]), str(c["fim"]),
                                  p.opcional("grupo"), p.opcional("fabricante"), c.get("ids"), c.get("tabela_id"))
    p.auditar("promocao-aplicada", f"{c['desconto']}% em {n} produtos até {c['fim']}")
    return 200, {"produtos": n}


@rota("POST", "/api/promocoes/produto", "produtos:editar")
def _promocao_produto(p: Pedido):
    c = p.corpo
    num = (lambda v: None if v in (None, "") else float(str(v).replace(",", ".")))
    try:
        preco, desconto = num(c.get("preco")), num(c.get("desconto"))
    except ValueError:
        raise ErroNegocio("valor inválido") from None
    r = promocoes.salvar(p.con, int(c["produto_id"]), str(c["inicio"]), str(c["fim"]), preco, desconto, c.get("tabela_id"), c.get("promocao_id"))
    p.auditar("promocao-produto", f"produto {c['produto_id']}: {r['preco_promocao']} ({r['desconto']}%) até {c['fim']}")
    return 200, r


@rota("POST", "/api/produtos/lote", "produtos:editar")
def _produtos_em_lote(p: Pedido):
    """Produtos > Opções: alterar preços (reajuste %) ou comissão de vários produtos de uma vez."""
    c = p.corpo
    filtro = {"grupo": p.opcional("grupo"), "fabricante": p.opcional("fabricante")}
    try:
        valor = float(str(c.get("valor")).replace(",", "."))
    except ValueError:
        raise ErroNegocio("valor inválido") from None
    if c.get("acao") == "precos":
        n = catalogo.reajustar_precos(p.con, valor, str(c.get("alvo") or "venda"), **filtro)
        p.auditar("precos-reajustados", f"{valor}% em {c.get('alvo')} de {n} produtos {filtro}")
    elif c.get("acao") == "margem":
        n = catalogo.alterar_margem(p.con, valor, str(c.get("alvo") or "margem"), **filtro)
        p.auditar("margem-alterada", f"{c.get('alvo')} {valor}% em {n} produtos {filtro}")
    elif c.get("acao") == "comissao":
        n = catalogo.alterar_comissao(p.con, valor, contem=p.opcional("contem"), **filtro)
        p.auditar("comissao-alterada", f"{valor}% em {n} produtos {filtro}")
    else:
        raise ErroNegocio("ação desconhecida")
    return 200, {"produtos": n}


@rota("POST", "/api/promocoes/encerrar", "produtos:editar")
def _promocao_encerrar(p: Pedido):
    n = catalogo.encerrar_promocao(p.con, p.opcional("grupo"), p.opcional("fabricante"), p.corpo.get("ids"), p.corpo.get("tabela_id"),
                                   p.corpo.get("promocao_ids"))
    p.auditar("promocao-encerrada", f"{n} promoção(ões)")
    return 200, {"produtos": n}


# ---------- primeiros passos (loja nova) ----------
@rota("GET", "/api/primeiros-passos", "configuracoes:editar")
def _primeiros_passos(p: Pedido):
    return 200, primeiros_passos.situacao(p.con) | {"senha_de_fabrica": primeiros_passos.senha_de_fabrica(p.con, p.sessao.login)}


@rota("POST", "/api/primeiros-passos", "configuracoes:editar")
def _gravar_primeiros_passos(p: Pedido):
    # loja nova: responde sem confirmar a senha a cada etapa. Depois de feito, vale a regra das Configurações
    if not primeiros_passos.falta(p.con) and (recusa := _senha_do_app(p)) is not None:
        return recusa
    dados = p.corpo.get("dados") or {}
    if not isinstance(dados, dict):
        raise ErroNegocio("dados inválidos")
    r = primeiros_passos.gravar(p.con, dados, bool(p.corpo.get("fim")))
    p.auditar("primeiros-passos", ", ".join(sorted(dados)) or ("terminou" if p.corpo.get("fim") else "nada"))
    return 200, r


# ---------- ramo da loja ----------
@rota("GET", "/api/ramo", "produtos:ver")
def _ramo(p: Pedido):
    return 200, ramos.situacao(p.con) | ({"ramos": ramos.listar(), "pedidos": ramos.pedidos(p.con), "unidades": configuracao.unidades(p.con)}
                                         if p.query.get("tudo") == "1" else {})


@rota("POST", "/api/ramo", "configuracoes:editar")
def _escolher_ramo(p: Pedido):
    r = ramos.escolher(p.con, p.corpo.get("ramo"), p.corpo.get("nome"), p.corpo.get("grupos"), p.corpo.get("unidades"), p.corpo.get("campos"))
    p.auditar("ramo-escolhido", r["nome"] or "nenhum")
    return 200, r


@rota("POST", "/api/ramo/campos", "configuracoes:editar")
def _salvar_campo_do_ramo(p: Pedido):
    id_ = ramos.salvar_campo(p.con, p.corpo)
    p.auditar("campo-salvo", f"{p.corpo.get('onde')}: {p.corpo.get('nome')}")
    return 200, {"id": id_}


@rota("POST", "/api/ramo/campos/excluir", "configuracoes:editar")
def _excluir_campo_do_ramo(p: Pedido):
    ramos.excluir_campo(p.con, int(p.corpo["id"]))
    p.auditar("campo-excluido", f"id {int(p.corpo['id'])}")
    return 200, {"ok": True}


def _dono_do_campo(p: Pedido, onde: str, dono: int, mexer: bool):
    """Quem pode ver (ou mudar) o cadastro ou a venda pode ver (ou mudar) os campos do ramo dele. Devolve a recusa, ou None."""
    if onde not in ramos.ONDE:
        raise ErroNegocio("diga de que são os campos: produto, cliente ou venda")
    permissao = {"produto": "produtos", "cliente": "clientes", "venda": "vendas"}[onde] + ((":criar" if onde == "venda" else ":editar") if mexer else ":ver")
    if not seguranca.pode(p.sessao.permissoes, permissao):
        return 403, {"erro": "você não tem permissão para isso", "autorizacao": True}
    if onde == "venda":
        _conferir_venda(p, dono)
    if onde == "cliente":
        vinculos_vendedor.conferir_cliente(*_quem(p), dono)
    return None


@rota("GET", "/api/ramo/valores", "produtos:ver")
def _valores_do_ramo(p: Pedido):
    onde, dono = p.query.get("onde", ""), int(p.query.get("id") or 0)
    if dono and (recusa := _dono_do_campo(p, onde, dono, False)):
        return recusa
    return 200, {"campos": ramos.campos(p.con, onde), "valores": ramos.de(p.con, onde, dono) if dono else {}}


@rota("POST", "/api/ramo/valores", "produtos:ver")
def _gravar_valores_do_ramo(p: Pedido):
    onde, dono = str(p.corpo.get("onde") or ""), int(p.corpo["id"])
    if recusa := _dono_do_campo(p, onde, dono, True):
        return recusa
    ramos.gravar(p.con, onde, dono, ramos.conferir(p.con, onde, p.corpo.get("extras")))
    p.auditar("campos-do-ramo", f"{onde} {dono}")
    return 200, {"ok": True}


@rota("POST", "/api/ramo/pedir", "produtos:ver")
def _pedir_no_ramo(p: Pedido):
    n = ramos.pedir(p.con, p.corpo.get("texto"), p.sessao.login)
    p.auditar("ramo-pedido", f"id {n}")
    return 201, {"id": n}


@rota("POST", "/api/ramo/pedir/feito", "configuracoes:editar")
def _pedido_feito(p: Pedido):
    ramos.marcar_pedido(p.con, int(p.corpo["id"]), bool(p.corpo.get("feito", True)))
    return 200, {"ok": True}


# ---------- inventário de estoque ----------

@rota("GET", "/api/conferencias", "estoque:ver")
def _conferencias(p: Pedido):
    return 200, conferencia.ver(p.con, int(p.query["id"])) if p.query.get("id") else conferencia.listar(p.con)


@rota("POST", "/api/conferencias", "estoque:ver")
def _conferencia_nova(p: Pedido):
    cid = conferencia.criar(p.con, str(p.corpo.get("tipo", "")), int(p.corpo.get("numero") or 0), p.sessao.login)
    return 201, {"id": cid}


@rota("POST", "/api/conferencias/acao", "estoque:ver")
def _conferencia_acao(p: Pedido):
    """acao: contar (codigo e, com a opção ligada, quantidade), reiniciar, concluir, estornar, observar (texto) ou excluir."""
    c, cid, acao = p.corpo, int(p.corpo.get("id") or 0), p.corpo.get("acao")
    if acao == "contar":
        try:
            quantidade = float(str(c["quantidade"]).replace(",", ".")) if c.get("quantidade") not in (None, "") else None
        except ValueError:
            raise ErroNegocio("quantidade inválida") from None
        return 200, conferencia.contar(p.con, cid, c.get("codigo", ""), quantidade)
    feitas = {"reiniciar": lambda: conferencia.reiniciar(p.con, cid), "concluir": lambda: conferencia.concluir(p.con, cid, p.sessao.login),
              "estornar": lambda: conferencia.estornar(p.con, cid), "observar": lambda: conferencia.observar(p.con, cid, c.get("texto", "")),
              "excluir": lambda: conferencia.excluir(p.con, cid)}
    if acao not in feitas:
        raise ErroNegocio("ação desconhecida")
    feitas[acao]()
    p.auditar(f"conferencia-{acao}", f"id {cid}")
    return 200, {"id": cid}


@rota("GET", "/api/inventarios", "estoque:ver")
def _inventarios(p: Pedido):
    if p.query.get("id"):
        return 200, inventario.itens(p.con, int(p.query["id"]), p.query.get("diferencas") == "1", p.query.get("busca", ""),
                                     _limite(p, 2000))
    return 200, inventario.listar(p.con)


@rota("POST", "/api/inventarios", "estoque:baixar")
def _inventario_abrir(p: Pedido):
    inv = inventario.abrir(p.con, p.corpo.get("descricao", ""), p.opcional("grupo"), p.opcional("fabricante"))
    p.auditar("inventario-aberto", f"id {inv}")
    return 201, {"id": inv}


@rota("POST", "/api/inventarios/contar", "estoque:baixar")
def _inventario_contar(p: Pedido):
    c = p.corpo
    valor = None if c.get("contado") in (None, "") else float(c["contado"])
    return 200, {"contado": inventario.contar(p.con, int(c["inventario_id"]), int(c["produto_id"]), valor, bool(c.get("somar")))}


@rota("POST", "/api/inventarios/concluir", "estoque:baixar")
def _inventario_concluir(p: Pedido):
    r = inventario.concluir(p.con, int(p.corpo["inventario_id"]), bool(p.corpo.get("zerar_nao_contados")))
    p.auditar("inventario-concluido", f"id {p.corpo['inventario_id']}: {r['resumo']}")
    return 200, r


@rota("POST", "/api/inventarios/estornar", "estoque:baixar")
def _inventario_estornar(p: Pedido):
    r = inventario.estornar(p.con, int(p.corpo["inventario_id"]))
    p.auditar("inventario-estornado", f"id {p.corpo['inventario_id']}: {r['produtos']} produto(s)")
    return 200, r


@rota("POST", "/api/inventarios/cancelar", "estoque:baixar")
def _inventario_cancelar(p: Pedido):
    inventario.cancelar(p.con, int(p.corpo["inventario_id"]))
    p.auditar("inventario-cancelado", f"id {p.corpo['inventario_id']}")
    return 200, {"ok": True}


# ---------- conciliação de cartões e Pix ----------

@rota("GET", "/api/cartoes", "financeiro:ver")
def _cartoes(p: Pedido):
    q = p.query
    if q.get("visao") == "meses":
        return 200, cartoes.mes_a_mes(p.con, min(int(q.get("meses", 12)), 36))
    return 200, cartoes.listar(p.con, q.get("mes"), q.get("forma", ""), q.get("situacao", "todos"))


@rota("POST", "/api/cartoes/receber", "financeiro:baixar")
def _cartoes_receber(p: Pedido):
    c = p.corpo
    n = cartoes.marcar(p.con, c.get("ids"), c.get("mes"), c.get("forma", ""), c.get("ate"), c.get("data"))
    p.auditar("cartoes-recebidos", f"{n} repasse(s)")
    return 200, {"marcados": n}


@rota("POST", "/api/cartoes/desfazer", "financeiro:baixar")
def _cartoes_desfazer(p: Pedido):
    n = cartoes.desfazer(p.con, p.corpo.get("ids"))
    p.auditar("cartoes-desfeitos", f"{n} repasse(s)")
    return 200, {"desfeitos": n}


@rota("GET", "/api/cartoes/sem-plano", "financeiro:ver")
def _cartoes_sem_plano(p: Pedido):
    return 200, cartoes.sem_plano(p.con)


@rota("POST", "/api/cartoes/sem-plano", "financeiro:baixar")
def _cartoes_resolver_sem_plano(p: Pedido):
    n = cartoes.resolver_sem_plano(p.con, p.corpo.get("pagamentos"), p.inteiro_ou_nada("bandeira_id"), p.inteiro_ou_nada("administradora_id"))
    p.auditar("cartoes-com-plano", f"{n} pagamento(s)")
    return 200, {"resolvidos": n}


@rota("GET", "/api/bandeiras", "vendas:criar")
def _bandeiras(p: Pedido):
    """Bandeiras de cartão (o pagamento da venda usa as ativas) e se a loja usa taxa por bandeira."""
    return 200, {"por_bandeira": cartoes.por_bandeira(p.con),
                 "bandeiras": cartoes.listar_bandeiras(p.con, so_ativas=p.query.get("ativas") == "1"),
                 "administradoras": cartoes.listar_administradoras(p.con, so_ativas=p.query.get("ativas") == "1")}


@rota("POST", "/api/administradoras", "configuracoes:editar")
def _salvar_administradora(p: Pedido):
    aid = cartoes.salvar_administradora(p.con, p.corpo, p.inteiro_ou_nada("id"))
    p.auditar("administradora", f"administradora de cartões {aid} salva")
    return 201, {"id": aid}


@rota("POST", "/api/administradoras/excluir", "configuracoes:editar")
def _excluir_administradora(p: Pedido):
    aid = int(p.corpo["id"])
    cartoes.excluir_administradora(p.con, aid)
    p.auditar("administradora", f"administradora de cartões {aid} excluída")
    return 200, {"ok": True}


@rota("POST", "/api/bandeiras", "configuracoes:editar")
def _salvar_bandeira(p: Pedido):
    bid = cartoes.salvar_bandeira(p.con, p.corpo, p.inteiro_ou_nada("id"))
    p.auditar("bandeira", f"bandeira {bid} salva")
    return 201, {"id": bid}


@rota("POST", "/api/bandeiras/excluir", "configuracoes:editar")
def _excluir_bandeira(p: Pedido):
    bid = int(p.corpo["id"])
    cartoes.excluir_bandeira(p.con, bid)
    p.auditar("bandeira", f"bandeira {bid} excluída")
    return 200, {"ok": True}



# ---------- usuários e permissões (só quem tem "usuarios:gerenciar", normalmente o administrador) ----------
# ---------- horário de acesso pelo app (celular/navegador) ----------
@rota("GET", "/api/acesso", "usuarios:gerenciar")
def _acesso_situacao(p: Pedido):
    login = p.query.get("login", "")
    acesso.existe(p.con, login)
    return 200, acesso.situacao(p.con, login)


@rota("POST", "/api/acesso/horarios", "usuarios:gerenciar")
def _acesso_horarios(p: Pedido):
    if (recusa := _senha_do_app(p)) is not None:
        return recusa
    login = str(p.corpo.get("login", ""))
    faixas = acesso.salvar_horarios(p.con, login, p.corpo.get("horarios") if isinstance(p.corpo.get("horarios"), list) else [])
    p.estado.esquecer_acesso(login)
    p.auditar("acesso-horarios", f"{login}: {len(faixas)} faixa(s)")
    return 200, acesso.situacao(p.con, login)


@rota("POST", "/api/acesso/liberar", "usuarios:gerenciar")
def _acesso_liberar(p: Pedido):
    login = str(p.corpo.get("login", ""))
    ate = acesso.liberar(p.con, login, p.corpo.get("minutos"), p.sessao.login)
    p.estado.esquecer_acesso(login)
    p.auditar("acesso-liberado", f"{login} até {ate}")
    return 200, acesso.situacao(p.con, login)


@rota("POST", "/api/acesso/encerrar", "usuarios:gerenciar")
def _acesso_encerrar(p: Pedido):
    login = str(p.corpo.get("login", ""))
    acesso.encerrar(p.con, login)
    p.estado.esquecer_acesso(login)
    p.auditar("acesso-encerrado", login)
    return 200, acesso.situacao(p.con, login)


def _usuarios_do_tecnobyte(p: Pedido, ja_tem: set[str]) -> list[str]:
    """Quem é usuário no Tecnobyte (ligado ao vivo) e ainda não tem acesso aqui. A senha de lá não vem: ela é escolhida ao criar o acesso."""
    op = tecnobyte.opcoes(p.con)
    arquivo = tecnobyte.copia(p.estado.caminho_banco, op) if op["ativo"] else None
    if not arquivo:
        return []
    con = conectar(arquivo)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'espelho_usuarios'").fetchone():
            return []
        return [n for (n,) in con.execute("SELECT nome FROM espelho_usuarios WHERE ativo = 1 ORDER BY nome") if n.casefold() not in ja_tem]
    finally:
        con.close()


@rota("GET", "/api/usuarios", "usuarios:gerenciar")
def _listar_usuarios(p: Pedido):
    daqui = usuarios.listar(p.con)
    return 200, {"usuarios": daqui, "do_tecnobyte": _usuarios_do_tecnobyte(p, {u["login"].casefold() for u in daqui}),
                 "catalogo": [{"area": a, "itens": [{"permissao": k, "rotulo": r} for k, r in itens]} for a, itens in seguranca.CATALOGO],
                 "papeis": [{"papel": k, "nome": seguranca.NOMES_PAPEL[k],
                             "permissoes": sorted(usuarios.TODAS) if "*" in v else sorted(v & usuarios.TODAS)}
                            for k, v in seguranca.PERMISSOES_POR_PAPEL.items()]}


@rota("POST", "/api/usuarios", "usuarios:gerenciar")
def _criar_usuario(p: Pedido):
    c = p.corpo
    usuarios.criar(p.con, str(c.get("login", "")), str(c.get("senha", "")), str(c.get("papel", "leitura")), str(c.get("nome", "")),
                   c.get("extras") or [], c.get("negadas") or [], c.get("desconto_max"), c.get("vendedor_id"))
    p.auditar("usuario-criado", f"{c.get('login')} ({c.get('papel')})")
    return 201, {"ok": True}


@rota("POST", "/api/usuarios/atualizar", "usuarios:gerenciar")
def _atualizar_usuario(p: Pedido):
    login = str(p.corpo["login"])
    usuarios.atualizar(p.con, login, {k: v for k, v in p.corpo.items() if k != "login"}, p.sessao.login)
    p.estado.revogar_usuario(login)  # as novas permissões valem no próximo login
    p.auditar("usuario-alterado", login)
    return 200, {"ok": True}


@rota("POST", "/api/usuarios/senha", "usuarios:gerenciar")
def _senha_do_usuario(p: Pedido):
    login = str(p.corpo["login"])
    usuarios.definir_senha(p.con, login, str(p.corpo.get("nova", "")))
    p.estado.revogar_usuario(login)
    p.auditar("usuario-senha-redefinida", login)
    return 200, {"ok": True}


@rota("POST", "/api/usuarios/excluir", "usuarios:gerenciar")
def _excluir_usuario(p: Pedido):
    login = str(p.corpo["login"])
    usuarios.excluir(p.con, login, p.sessao.login)
    p.estado.revogar_usuario(login)
    p.auditar("usuario-excluido", login)
    return 200, {"ok": True}


# ---------- boleto bancário (cobranças, emissão, impressão, receber, consulta) ----------

@rota("GET", "/api/boletos/cobrancas", "financeiro:ver")
def _boleto_cobrancas(p: Pedido):
    return 200, boletos.listar_cobrancas(p.con, p.query.get("ativas") == "1")


@rota("POST", "/api/boletos/cobrancas", "financeiro:baixar")
def _boleto_salvar_cobranca(p: Pedido):
    cid = p.inteiro_ou_nada("id")
    if any(k in p.corpo for k in ("internet", "producao", "chaves", "certificados")) and not seguranca.pode(p.sessao.permissoes, "configuracoes:editar"):
        return 403, {"erro": "sem permissão para ligar o boleto pela internet", "autorizacao": True}
    novo = boletos.salvar_cobranca(p.con, p.corpo, cid)
    _guardar_chaves_do_banco(p, novo)
    p.auditar("cobranca-bancaria-" + ("alterada" if cid else "criada"), str(p.corpo.get("nome", ""))[:60])
    return 200, {"id": novo}


def _guardar_chaves_do_banco(p: Pedido, cobranca_id: int) -> None:
    """Chaves e certificado do banco: vão para o arquivo do servidor, nunca para o banco de dados nem para a auditoria."""
    import base64
    banco = p.con.execute("SELECT banco FROM cobrancas_bancarias WHERE id = ?", (cobranca_id,)).fetchone()[0]
    aceitas = {c for c, _r in boleto_internet.campos(banco)}
    novas = {k: v for k, v in (p.corpo.get("chaves") or {}).items() if k in aceitas and not k.startswith("certificado")}
    for c in p.corpo.get("certificados") or []:
        try:
            conteudo = base64.b64decode(c["conteudo"], validate=True)
        except (ValueError, KeyError, TypeError):
            raise ErroNegocio("arquivo de certificado inválido") from None
        novas |= boleto_internet.ler_certificado(conteudo, str(c.get("senha") or ""))
    if novas:
        integracoes.guardar_segredos(boleto_internet.nome_segredo(cobranca_id), novas)


@rota("GET", "/api/boletos/internet", "financeiro:ver")
def _boleto_internet(p: Pedido):
    """Bancos com registro pela internet e as chaves que cada um pede."""
    return 200, {b: {"nome": boletos.NOMES[b], "campos": [{"campo": c, "rotulo": r} for c, r in boleto_internet.campos(b)]}
                 for b in sorted(boleto_internet.POR_BANCO)}


@rota("POST", "/api/boletos/registrar", "financeiro:baixar")
def _boleto_registrar(p: Pedido):
    r = [boletos.registrar(p.con, int(i)) for i in p.corpo["ids"][:100]]
    p.auditar("boletos-registrados", ", ".join(f"{b['numero']}: {b['situacao_banco']}" for b in r)[:200])
    return 200, r


@rota("POST", "/api/boletos/conciliar", "financeiro:baixar")
def _boleto_conciliar(p: Pedido):
    r = boletos.conciliar(p.con, p.inteiro_ou_nada("cobranca_id"))
    p.auditar("boletos-conciliados", f"{r['conferidos']} conferidos, {r['pagos']} pagos ({reais(r['valor'])}), {r['cancelados']} cancelados")
    return 200, r


@rota("POST", "/api/boletos/vencimento", "financeiro:baixar")
def _boleto_vencimento(p: Pedido):
    r = boletos.mudar_vencimento(p.con, int(p.corpo["id"]), str(p.corpo.get("vencimento") or ""))
    p.auditar("boleto-vencimento", f"boleto {r['numero']}: {r['vencimento']}")
    return 200, r


@rota("POST", "/api/boletos/emitir", "financeiro:baixar")
def _boleto_emitir(p: Pedido):
    ids = [int(t) for t in (p.corpo.get("titulos") or [])]
    if not ids and p.corpo.get("venda_id"):  # Vendas > Relatórios > Boletos: as contas em aberto daquela venda
        ids = [r[0] for r in p.con.execute("SELECT id FROM titulos WHERE tipo = 'receber' AND origem_id = ? AND quitado = 0 "
                                           "ORDER BY parcela", (int(p.corpo["venda_id"]),))]
        if not ids:
            raise ErroNegocio("esta venda não tem contas a receber em aberto (boleto só para venda a prazo)")
    if not ids:
        raise ErroNegocio("escolha as contas a receber que vão ter boleto")
    feitos = boletos.emitir(p.con, ids, int(p.corpo["cobranca_id"]))
    p.auditar("boletos-emitidos", ", ".join(str(b["numero"]) for b in feitos)[:200])
    return 200, feitos


@rota("GET", "/api/boletos/pdf", "financeiro:ver")
def _boleto_pdf(p: Pedido):
    ids = [int(x) for x in str(p.query.get("ids", "")).split(",") if x.strip().isdigit()]
    if not ids:
        raise ErroNegocio("nenhum boleto escolhido")
    lista = [boletos.obter(p.con, i) for i in ids[:500]]
    boletos.conferir_para_imprimir(lista)
    return Arquivo(boleto_pdf.boletos_pdf(p.con, lista, obs_venda=p.query.get("obs") == "1"), "boletos.pdf")


@rota("GET", "/api/boletos/localizar", "financeiro:ver")
def _boleto_localizar(p: Pedido):
    return 200, boletos.localizar(p.con, int(p.query["cobranca_id"]), int(p.query["numero"]), p.query.get("data") or None)


@rota("POST", "/api/boletos/receber", "financeiro:baixar")
def _boleto_receber(p: Pedido):
    c = p.corpo
    r = boletos.receber(p.con, int(c["id"]), float(c["valor"]), c.get("data") or None,
                        float(c["juro_mensal"]) if c.get("juro_mensal") not in (None, "") else None, c.get("restante") or None)
    p.auditar("boleto-recebido", f"boleto {c['id']} valor {float(c['valor']):.2f}")
    return 200, r


@rota("POST", "/api/boletos/cancelar", "financeiro:baixar")
def _boleto_cancelar(p: Pedido):
    boletos.cancelar(p.con, int(p.corpo["id"]))
    p.auditar("boleto-cancelado", str(p.corpo["id"]))
    return 200, {"ok": True}


@rota("GET", "/api/boletos", "financeiro:ver")
def _boleto_consultar(p: Pedido):
    return 200, boletos.consultar(p.con, p.query)


# ---------- contas bancárias e movimento bancário ----------

@rota("GET", "/api/bancario/contas", "financeiro:ver")
def _contas_bancarias(p: Pedido):
    return 200, bancario.listar_contas(p.con, p.query.get("ativas") == "1")


@rota("POST", "/api/bancario/contas", "financeiro:baixar")
def _salvar_conta_bancaria(p: Pedido):
    conta_id = p.inteiro_ou_nada("id")
    novo = bancario.salvar_conta(p.con, p.corpo, conta_id)
    p.auditar("conta-bancaria-" + ("alterada" if conta_id else "criada"), str(p.corpo.get("nome")))
    return 200, {"id": novo}


@rota("POST", "/api/bancario/contas/excluir", "financeiro:baixar")
def _excluir_conta_bancaria(p: Pedido):
    bancario.excluir_conta(p.con, int(p.corpo.get("id", 0)))
    p.auditar("conta-bancaria-excluida", str(p.corpo.get("id")))
    return 200, {"ok": True}


@rota("GET", "/api/bancario/extrato", "financeiro:ver")
def _extrato_bancario(p: Pedido):
    return 200, bancario.extrato(p.con, int(p.query.get("conta", 0)), p.query.get("inicio"), p.query.get("fim"))


@rota("POST", "/api/bancario/lancar", "financeiro:baixar")
def _lancar_bancario(p: Pedido):
    c = p.corpo
    mid = bancario.lancar(p.con, int(c.get("conta", 0)), str(c.get("tipo", "")), c.get("valor"), c.get("descricao"),
                          c.get("data"), c.get("documento"), p.sessao.login, c.get("vencimento"), c.get("compensacao"))
    p.auditar("movimento-bancario", f"{c.get('tipo')} {c.get('valor')} conta {c.get('conta')}")
    return 201, {"id": mid}


@rota("POST", "/api/bancario/ofx", "financeiro:baixar")
def _ofx_bancario(p: Pedido):
    """Sem `chaves`: só confere o extrato. Com `chaves` e `conta`: importa os escolhidos."""
    conteudo = base64.b64decode(str(p.corpo["arquivo"]), validate=True)
    if p.corpo.get("chaves") is None:
        return 200, bancario.conferir_ofx(p.con, conteudo)
    n = bancario.importar_ofx(p.con, int(p.corpo.get("conta", 0)), conteudo, [str(c) for c in p.corpo["chaves"]], p.sessao.login)
    p.auditar("extrato-ofx-importado", f"{n} lançamento(s) conta {p.corpo.get('conta')}")
    return 200, {"importados": n}


@rota("POST", "/api/bancario/transferir", "financeiro:baixar")
def _transferir_bancario(p: Pedido):
    c = p.corpo
    a, b = bancario.transferir(p.con, int(c.get("origem", 0)), int(c.get("destino", 0)), c.get("valor"), c.get("data"),
                               c.get("descricao"), p.sessao.login)
    p.auditar("transferencia-bancaria", f"{c.get('valor')} de {c.get('origem')} para {c.get('destino')}")
    return 201, {"ids": [a, b]}


@rota("POST", "/api/bancario/compensar", "financeiro:baixar")
def _compensar_bancario(p: Pedido):
    mid = int(p.corpo.get("id", 0))
    if p.corpo.get("estornar"):
        bancario.estornar_compensacao(p.con, mid)
        p.auditar("movimento-bancario-compensacao-estornada", str(mid))
        return 200, {"compensacao": None}
    dia = bancario.compensar(p.con, mid, p.opcional("data"))
    p.auditar("movimento-bancario-compensado", f"{mid} em {dia}")
    return 200, {"compensacao": dia}


@rota("GET", "/api/bancario/consulta", "financeiro:ver")
def _consulta_bancaria(p: Pedido):
    q = p.query
    return 200, bancario.consultar(p.con, q.get("pendentes") == "1", q.get("ate"), q.get("conta_id"), q.get("texto", ""),
                                   q.get("de"), q.get("valor_min"), q.get("valor_max"),
                                   *(q.get(c) for c in ("venc_de", "venc_ate", "comp_de", "comp_ate")))


@rota("POST", "/api/bancario/alterar", "financeiro:baixar")
def _alterar_movimento_bancario(p: Pedido):
    mid = int(p.corpo.get("id", 0))
    bancario.alterar(p.con, mid, p.corpo)
    p.auditar("movimento-bancario-alterado", str(mid))
    return 200, {"id": mid}


@rota("GET", "/api/bancario/origem", "financeiro:ver")
def _origem_bancaria(p: Pedido):
    return 200, bancario.origem(p.con, int(p.query.get("id", 0)))


@rota("GET", "/api/bancario/cancelados", "financeiro:ver")
def _cancelados_bancario(p: Pedido):
    return 200, bancario.cancelados(p.con, p.query.get("conta_id"))


@rota("POST", "/api/bancario/cancelar", "financeiro:baixar")
def _cancelar_movimento_bancario(p: Pedido):
    mid, desfazer = int(p.corpo.get("id", 0)), bool(p.corpo.get("desfazer"))
    n = bancario.desfazer_cancelamento(p.con, mid) if desfazer else bancario.cancelar(p.con, mid, p.sessao.login)
    p.auditar("movimento-bancario-cancelamento-desfeito" if desfazer else "movimento-bancario-cancelado", str(mid))
    return 200, {"lancamentos": n}


@rota("POST", "/api/bancario/excluir", "financeiro:baixar")
def _excluir_movimento_bancario(p: Pedido):
    n = bancario.excluir_movimento(p.con, int(p.corpo.get("id", 0)))
    p.auditar("movimento-bancario-excluido", str(p.corpo.get("id")))
    return 200, {"apagados": n}


# ---------- atualização do programa (o servidor repassa aos terminais a que foi aplicada nele) ----------

@rota("GET", "/api/atualizacao", QUALQUER_LOGADO)
def _atualizacao_info(p: Pedido):
    from opensac_core import atualizacao
    ultimo = atualizacao.ultimo_pacote()
    return 200, {"versao": ultimo[0] if ultimo else atualizacao.versao_em_uso(), "tem_pacote": bool(ultimo)}


@rota("POST", "/api/atualizacao/reiniciar", QUALQUER_LOGADO)
def _atualizacao_reiniciar(p: Pedido):
    """A versão nova já está instalada neste computador: o servidor abre de novo com ela. Sem versão nova, não faz nada."""
    from opensac_core import atualizacao
    if p.estado.reiniciar is None or atualizacao.versao_instalada() == atualizacao.versao_em_uso():
        return 200, {"reiniciando": False}
    p.auditar("servidor-reiniciado", f"versão {atualizacao.versao_em_uso()} para {atualizacao.versao_instalada()}")
    p.estado.reiniciar()
    return 200, {"reiniciando": True}


@rota("GET", "/api/atualizacao/pacote", QUALQUER_LOGADO)
def _atualizacao_pacote(p: Pedido):
    from opensac_core import atualizacao
    ultimo = atualizacao.ultimo_pacote()
    if not ultimo:
        return 404, {"erro": "o servidor não tem atualização para repassar"}
    return Arquivo(ultimo[1].read_bytes(), ultimo[1].name, "application/octet-stream")


# ---------- acesso remoto (RustDesk): só o administrador pede; o computador escolhido abre e devolve ID e senha ----------

def _atender_remoto_no_servidor(pid: int, computador: str) -> None:
    import threading

    def fazer():
        resultado = acesso_remoto.preparar(os.environ.get("OPENSAC_RUSTDESK"))
        acesso_remoto.responder(pid, computador, resultado)
        if resultado.get("senha"):
            threading.Timer(acesso_remoto.VALIDADE_S, acesso_remoto.revogar).start()
    threading.Thread(target=fazer, daemon=True, name="acesso-remoto").start()


@rota("POST", "/api/remoto/pedir", "remoto:usar")
def _remoto_pedir(p: Pedido):
    computador = str(p.corpo.get("computador") or "").strip() or _nome_servidor()
    try:
        ped = acesso_remoto.pedir(computador, p.sessao.login)
    except ValueError as e:
        raise ErroNegocio(str(e)) from e
    p.auditar("acesso-remoto-pedido", computador)
    if computador == _nome_servidor():
        _atender_remoto_no_servidor(ped["id"], computador)
    return 200, {"id": ped["id"], "computador": computador}


@rota("GET", "/api/remoto/situacao", "remoto:usar")
def _remoto_situacao(p: Pedido):
    try:
        return 200, acesso_remoto.situacao(int(p.query.get("id") or 0))
    except (KeyError, ValueError):
        return 404, {"erro": "pedido não encontrado (o servidor foi reiniciado?)"}


@rota("GET", "/api/remoto/pendentes", QUALQUER_LOGADO)
def _remoto_pendentes(p: Pedido):
    return 200, acesso_remoto.pendentes(str(p.query.get("computador") or ""))


@rota("POST", "/api/remoto/responder", QUALQUER_LOGADO)
def _remoto_responder(p: Pedido):
    ok = acesso_remoto.responder(int(p.corpo.get("id") or 0), str(p.corpo.get("computador") or ""),
                                 {"id": p.corpo.get("id_rustdesk"), "senha": p.corpo.get("senha"),
                                  "erro": p.corpo.get("erro"), "valida_ate": p.corpo.get("valida_ate")})
    return (200, {"ok": True}) if ok else (404, {"erro": "pedido vencido ou de outro computador"})
