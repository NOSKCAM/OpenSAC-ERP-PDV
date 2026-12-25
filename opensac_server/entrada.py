"""Porteiro do servidor: confere o que chega (JSON) e traduz erro do Python para português simples."""
import json
import re
import sqlite3

from opensac_core.servicos import ErroNegocio

MAIOR_NUMERO = 1e15   # acima disso não é preço, quantidade nem código: é digitação errada
GERAL = "Alguma informação está num formato que não serve. Confira os campos e tente de novo."
GRANDE = "Número grande demais. Confira o valor digitado."
_VALOR = re.compile(r"^(?:invalid literal for int\(\) with base 10|could not convert string to float|Invalid isoformat string): (.*)$", re.S)
_INFINITO = re.compile(r"^\s*[+-]?(nan|inf|infinity|[\d.,]+e\+?\d{3,})\s*$", re.I)  # o Python lê estes textos como número
# campos de texto: um código de produto “7E1234” ou um cliente “Nan” são válidos; e nenhum precisa de mais de MAIOR_TEXTO letras
CURTOS = frozenset(("nome", "descricao", "codigo", "codigo_barras", "unidade", "grupo", "fabricante", "documento", "telefone", "celular", "email", "login",
                    "cidade", "bairro", "endereco", "novo", "numero", "emitente", "referencia", "fantasia", "nome_usual", "categoria", "localizacao"))
LIVRES = CURTOS | {"senha", "nova", "atual", "texto", "busca", "q", "observacoes", "motivo", "titulo", "praca", "empresa_nome", "valor_texto", "chave"}
MAIOR_TEXTO = 300
# frases que só o Python escreve: os avisos do programa são em português e passam como estão
_DO_PYTHON = re.compile(r"\b(argument|must be|object|subscriptable|unpack|has no|not iterable|unsupported|cannot|codec|indices|"
                        r"out of range|does not match|not supported|month must|unconverted|expected|base64|padding|decimal\.|string to float|"
                        r"year \d+|day \d+|not in list|Expecting|embedded null|invalid mode|math domain|day of month)\b", re.I)


def _numero_ruim(texto: str):
    raise ErroNegocio("O valor não é um número.")


def _conferir(valor, campo: str = "") -> None:
    if isinstance(valor, dict):
        for k, v in valor.items():
            _conferir(v, k)
    elif isinstance(valor, list):
        for v in valor:
            _conferir(v, campo)
    elif isinstance(valor, str):
        if campo in CURTOS and len(valor) > MAIOR_TEXTO:
            raise ErroNegocio(f"Texto grande demais em {campo.replace('_', ' ')}: use até {MAIOR_TEXTO} letras.")
        if campo not in LIVRES and len(valor) < 20 and _INFINITO.match(valor):
            raise ErroNegocio(GRANDE)
    elif isinstance(valor, (int, float)) and abs(valor) > MAIOR_NUMERO:
        raise ErroNegocio(GRANDE)


def ler(dados: bytes) -> dict:
    """O corpo do pedido. Recusa o que não é um objeto JSON, NaN, infinito e número absurdo."""
    try:
        corpo = json.loads(dados or b"{}", parse_constant=_numero_ruim)
        _conferir(corpo)
    except (ValueError, RecursionError):
        raise ErroNegocio("JSON inválido") from None
    if not isinstance(corpo, dict):
        raise ErroNegocio("o corpo deve ser um objeto JSON")
    return corpo


def ler_consulta(consulta: dict) -> dict:
    """Os campos do endereço (?id=1&…): vêm sempre como texto."""
    _conferir(consulta)
    return consulta


def explicar(e: Exception) -> str:
    """O texto que a pessoa vê quando algo que ela mandou não serve."""
    if isinstance(e, ErroNegocio) and not _VALOR.match(str(e)):
        return str(e)
    if isinstance(e, sqlite3.IntegrityError):
        texto = str(e)
        if "UNIQUE" in texto or "PRIMARY KEY" in texto:
            return "já existe um registro com esse código ou documento"
        if "FOREIGN KEY" in texto:
            return "Isto está ligado a outro registro que não existe mais, ou que ainda é usado. Atualize a tela e confira."
        falta = re.search(r"NOT NULL constraint failed: \w+\.(\w+)", texto)
        return f"Falta preencher: {falta[1].replace('_', ' ')}." if falta else GERAL
    if isinstance(e, KeyError):
        return f"Falta informar: {str(e.args[0]).replace('_', ' ') if e.args else '?'}."
    if isinstance(e, OverflowError):
        return GRANDE
    texto = str(e)
    achado = _VALOR.match(texto)
    if achado:
        valor = achado[1].strip("'\"")
        if texto.startswith("Invalid iso"):
            return f"Data inválida: {valor[:30]}."
        return f"Isto não é um número: {valor[:30]}." if valor.strip() and "\\" not in valor else "Falta preencher um número."
    if isinstance(e, ValueError) and texto and not _DO_PYTHON.search(texto):
        return texto
    return GERAL


def erro_de_quem_mandou(e: Exception) -> bool:
    """Informação em formato errado (400) ou defeito do programa (500, vai para a auditoria)?"""
    if isinstance(e, (ErroNegocio, KeyError, ValueError, TypeError, OverflowError)):
        return True
    return isinstance(e, sqlite3.ProgrammingError) and "binding parameter" in str(e) or type(e).__name__ == "InvalidOperation" \
        or isinstance(e, AttributeError) and bool(re.match(r"'(str|int|float|bool|list|dict|NoneType)' object has no attribute", str(e)))
