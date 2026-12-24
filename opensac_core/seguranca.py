"""Segurança do OpenSAC: papéis e permissões, política de senha e trilha de auditoria.

Princípio: menor privilégio. Quem não tem permissão explícita para algo não faz.
"""
import hashlib
import json
from datetime import UTC, datetime

# ---------- Papéis e permissões ----------

PERMISSOES_POR_PAPEL = {
    "admin": {"*"},
    "gerente": {
        "produtos:ver", "produtos:ver-inativos", "produtos:ver-nao-vinculados", "produtos:editar", "clientes:ver", "clientes:editar",
        "fornecedores:ver", "fornecedores:editar", "vendas:criar",
        "financeiro:ver", "financeiro:baixar", "auditoria:ver", "diagnostico:ver",
        "vendas:ver", "vendas:estornar", "vendas:estornar-dia", "vendas:devolver", "produtos:estoque", "vendas:liberar-credito", "vendas:alterar-preco",
        "vendas:preco-diferente", "vendas:alterar-comissao", "vendas:alterar-impostos", "vendas:alterar-data", "vendas:alterar-vendedor",
        "vendas:devolver-data", "compras:alterar-data", "estoque:alterar-data",
        "vendedores:ver", "vendedores:editar", "vendedores:excluir", "clientes:excluir", "fornecedores:excluir",
        "produtos:excluir", "estoque:ver", "estoque:baixar", "listas:ver", "listas:editar", "compras:ver", "compras:criar",
        "compras:estornar", "tabelas:ver", "tabelas:editar", "relatorios:ver",
        "clientes:ver-nao-vinculados", "vendas:ver-nao-vinculadas", "vendas:ver-orcamentos-nao-vinculados", "vendas:ver-devolucoes-nao-vinculadas",
        "vendas:cliente-de-outro-vendedor",
    },
    "vendedor": {"produtos:ver", "produtos:ver-inativos", "produtos:ver-nao-vinculados", "clientes:ver", "clientes:editar", "vendas:criar", "vendas:ver", "vendedores:ver", "tabelas:ver",
                 "vendas:alterar-data", "vendas:alterar-vendedor", "vendas:preco-diferente",
                 "clientes:ver-nao-vinculados", "vendas:ver-nao-vinculadas", "vendas:ver-orcamentos-nao-vinculados", "vendas:ver-devolucoes-nao-vinculadas", "vendas:cliente-de-outro-vendedor"},
    "financeiro": {"financeiro:ver", "financeiro:baixar", "clientes:ver", "clientes:ver-nao-vinculados", "fornecedores:ver", "compras:ver", "relatorios:ver"},
    "leitura": {"listas:ver", "produtos:ver", "produtos:ver-inativos", "produtos:ver-nao-vinculados", "clientes:ver", "fornecedores:ver", "financeiro:ver", "vendas:ver", "vendedores:ver", "estoque:ver", "compras:ver", "tabelas:ver", "relatorios:ver",
                "clientes:ver-nao-vinculados", "vendas:ver-nao-vinculadas", "vendas:ver-orcamentos-nao-vinculados", "vendas:ver-devolucoes-nao-vinculadas"},
}
PAPEIS = tuple(PERMISSOES_POR_PAPEL)


# Catálogo mostrado na tela de usuários: área -> [(permissão, o que a pessoa consegue fazer)]
CATALOGO = [
    ("Vendas", [("vendas:criar", "Vender e fazer orçamentos"), ("vendas:ver", "Consultar vendas"),
                ("vendas:estornar", "Estornar vendas de qualquer dia"),
                ("vendas:estornar-dia", "Estornar só as vendas do dia"), ("vendas:devolver", "Fazer devoluções"),
                ("vendas:devolver-data", "Alterar a data da devolução"),
                ("vendas:ver-nao-vinculadas", "Ver também as vendas dos outros vendedores"),
                ("vendas:ver-orcamentos-nao-vinculados", "Ver também os orçamentos dos outros vendedores"),
                ("vendas:ver-devolucoes-nao-vinculadas", "Ver também as devoluções das vendas dos outros vendedores"),
                ("vendas:cliente-de-outro-vendedor", "Vender para cliente de outro vendedor"),
                ("vendas:liberar-credito", "Liberar venda acima do limite de crédito"),
                ("vendas:alterar-preco", "Alterar o preço na venda (sem desconto máximo)"),
                ("vendas:preco-diferente", "Confirmar venda com preço diferente da tabela"),
                ("vendas:alterar-data", "Alterar a data da venda (se ligado nas Configurações gerais)"),
                ("vendas:alterar-vendedor", "Escolher outro vendedor na venda e no orçamento"),
                ("vendas:alterar-comissao", "Alterar a comissão do item na venda (se ligado nas Configurações gerais)"),
                ("vendas:alterar-impostos", "Alterar o ST e o ICMS do item na venda (se ligado nas Configurações gerais)")]),
    ("Produtos e estoque", [("produtos:ver", "Ver produtos"), ("produtos:ver-inativos", "Ver também os produtos inativos"),
                            ("produtos:ver-nao-vinculados", "Ver também os produtos não vinculados ao vendedor dele"),
                            ("produtos:editar", "Cadastrar e alterar produtos (e ver o custo)"),
                            ("produtos:excluir", "Excluir produtos"), ("produtos:estoque", "Alterar o estoque"),
                            ("estoque:ver", "Ver movimentos de estoque"), ("estoque:baixar", "Dar baixa de estoque (perda, consumo, doação)"),
                            ("estoque:alterar-data", "Alterar a data da baixa de estoque"),
                            ("tabelas:ver", "Ver tabelas de preço"), ("tabelas:editar", "Alterar tabelas de preço")]),
    ("Pessoas", [("clientes:ver", "Ver clientes"), ("clientes:ver-nao-vinculados", "Ver também os clientes não vinculados ao vendedor dele"),
                 ("clientes:editar", "Cadastrar e alterar clientes"),
                 ("clientes:excluir", "Excluir clientes"), ("fornecedores:ver", "Ver fornecedores"),
                 ("fornecedores:editar", "Cadastrar e alterar fornecedores"), ("fornecedores:excluir", "Excluir fornecedores"),
                 ("vendedores:ver", "Ver vendedores"), ("vendedores:editar", "Cadastrar e alterar vendedores"),
                 ("vendedores:excluir", "Excluir vendedores")]),
    ("Compras", [("compras:ver", "Ver compras"), ("compras:criar", "Lançar compras"),
                 ("compras:alterar-data", "Alterar a data de entrada da compra"), ("compras:estornar", "Estornar compras")]),
    ("Financeiro", [("financeiro:ver", "Ver contas a receber e a pagar"), ("financeiro:baixar", "Dar baixa em contas"),
                    ("relatorios:ver", "Ver relatórios")]),
    ("Listas", [("listas:ver", "Ver listas de compras"), ("listas:editar", "Alterar listas")]),
    ("Sistema", [("configuracoes:ver", "Ver configurações"), ("configuracoes:editar", "Alterar configurações"),
                 ("auditoria:ver", "Ver o histórico de ações"), ("diagnostico:ver", "Ver o diagnóstico"),
                 ("diagnostico:corrigir", "Corrigir problemas do diagnóstico"),
                 ("usuarios:gerenciar", "Criar e alterar usuários e permissões")]),
]
NOMES_PAPEL = {"admin": "Administrador (faz tudo)", "gerente": "Gerente", "vendedor": "Vendedor", "financeiro": "Financeiro",
               "leitura": "Somente consulta"}


def permissoes_efetivas(papel: str, extras=(), negadas=()) -> frozenset:
    """Permissões do papel, mais as liberadas à parte, menos as bloqueadas. Administrador sempre pode tudo."""
    base = PERMISSOES_POR_PAPEL.get(papel, set())
    if "*" in base:
        return frozenset({"*"})
    return frozenset((set(base) | set(extras)) - set(negadas))


def pode(permissoes, permissao: str) -> bool:
    """`permissao` pode ter alternativas: "a|b" = basta ter uma delas."""
    return "*" in permissoes or any(p in permissoes for p in permissao.split("|"))


def tem_permissao(papel: str, permissao: str) -> bool:
    permitidas = PERMISSOES_POR_PAPEL.get(papel, set())  # papel desconhecido não pode nada
    return "*" in permitidas or permissao in permitidas


# ---------- Política de senha ----------

TAMANHO_MINIMO_SENHA = 10
SENHAS_PROIBIDAS = {
    "12345", "123456", "1234567890", "password", "senha", "masterkey", "admin", "adm",
    "qwerty", "abc123", "sysdba", "tecnobyte", "opensac", "letmein",
}


class SenhaFraca(ValueError):
    pass


def validar_senha(senha: str, login: str = "") -> None:
    """Levanta SenhaFraca com o motivo, ou não faz nada se a senha for aceitável."""
    if len(senha) < TAMANHO_MINIMO_SENHA:
        raise SenhaFraca(f"a senha deve ter ao menos {TAMANHO_MINIMO_SENHA} caracteres")
    baixa = senha.lower()
    if baixa in SENHAS_PROIBIDAS or any(p in baixa for p in ("12345", "masterkey", "password")):
        raise SenhaFraca("essa senha é comum demais")
    if login and (baixa == login.lower() or login.lower() in baixa):
        raise SenhaFraca("a senha não pode conter o nome de usuário")
    if len(set(senha)) < 4:
        raise SenhaFraca("a senha tem caracteres repetidos demais")


# ---------- Trilha de auditoria (encadeada por hash) ----------

HASH_INICIAL = "0" * 64


def _calcular_hash(anterior: str, registro: dict) -> str:
    corpo = json.dumps(registro, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256((anterior + corpo).encode()).hexdigest()


def registrar_auditoria(con, usuario: str | None, acao: str, detalhe: str = "", origem: str = "") -> None:
    """Acrescenta um registro. Nunca grave senhas ou tokens em 'detalhe'."""
    encadear_auditoria(con, {
        "quando": datetime.now(UTC).isoformat(timespec="seconds"),
        "usuario": usuario or "",
        "acao": acao,
        "detalhe": detalhe[:500],
        "origem": origem,
    })
    con.commit()


def encadear_auditoria(con, registro: dict) -> None:
    """Põe o registro (quando, usuario, acao, detalhe, origem) no fim da corrente. Não grava sozinho."""
    ultimo = con.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
    anterior = ultimo["hash"] if ultimo else HASH_INICIAL
    con.execute("INSERT INTO auditoria (quando, usuario, acao, detalhe, origem, hash_anterior, hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (*(registro[c] for c in ("quando", "usuario", "acao", "detalhe", "origem")), anterior, _calcular_hash(anterior, registro)))


def hora_local(quando: str) -> str:
    """A auditoria guarda a hora universal; aqui ela sai na hora deste computador."""
    return datetime.fromisoformat(quando).astimezone().isoformat(timespec="seconds")


def verificar_auditoria(con) -> int | None:
    """Confere a cadeia. Devolve o id do primeiro registro adulterado, ou None se íntegra."""
    anterior = HASH_INICIAL
    for linha in con.execute("SELECT * FROM auditoria ORDER BY id"):
        registro = {k: linha[k] for k in ("quando", "usuario", "acao", "detalhe", "origem")}
        if linha["hash_anterior"] != anterior or linha["hash"] != _calcular_hash(anterior, registro):
            return linha["id"]
        anterior = linha["hash"]
    return None


# ---------- Exportação segura ----------

_INICIOS_PERIGOSOS = ("=", "+", "-", "@", "\t", "\r")


def celula_segura(valor) -> str:
    """Neutraliza 'injeção de fórmula' em CSV: planilhas executam células que começam com = + - @.

    Um nome de cliente como =HYPERLINK(...) viraria comando ao abrir o arquivo no Excel.
    Textos perigosos ganham um apóstrofo na frente. Use só em campos de texto, não em números.
    """
    texto = "" if valor is None else str(valor)
    return "'" + texto if texto.startswith(_INICIOS_PERIGOSOS) else texto
