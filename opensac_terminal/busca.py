"""Busca de produtos enquanto se digita (sem dependência de interface)."""
import contextlib
import unicodedata


def _sem_acento(texto: str) -> str:
    texto = str(texto).lower()
    if texto.isascii():  # caminho rápido: a maioria dos textos não tem acento
        return texto
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _chave(p: dict) -> tuple:
    """Textos já normalizados do produto, calculados uma vez só (com 20 mil produtos refazer isso a cada tecla trava)."""
    k = p.get("_k")
    if k is None:
        codigo, desc = _sem_acento(p["codigo"]), _sem_acento(p["descricao"])
        barras, ref = _sem_acento(p.get("codigo_barras") or ""), _sem_acento(p.get("referencia") or "")
        palavras = desc.split() + [codigo] + [x for x in (barras, ref) if x]
        k = p["_k"] = (codigo, desc, barras, ref, " " + " ".join(palavras))
    return k


class Achados(list):
    """Lista de sugestões que também sabe quantos produtos bateram no total (para a linha "+N produtos")."""
    total = 0


MODOS = ("tudo", "codigo", "descricao")  # Configurações locais > Produtos > procurar por
_PADRAO = {"modo": "tudo", "limite": 8}


@contextlib.contextmanager
def preferencias(modo: str | None = None, limite: int | None = None):
    """Muda o modo/limite padrão só durante a busca (o campo de busca usa a opção do computador e o Alt+↓)."""
    antes = dict(_PADRAO)
    _PADRAO.update({k: v for k, v in (("modo", modo), ("limite", limite)) if v is not None})
    try:
        yield
    finally:
        _PADRAO.update(antes)


def _rank(termos: list[str], codigo: str, desc: str, barras: str, ref: str) -> int:
    """Ordem: código exato; só números = códigos antes da descrição; texto = descrição que começa com ele antes do resto."""
    t0 = termos[0]
    if len(termos) == 1 and t0 in (codigo, barras, ref):
        return 0
    if codigo.startswith(t0):
        return 1
    if len(termos) == 1 and t0.isdigit():
        if barras.startswith(t0):
            return 2
        if ref.startswith(t0):
            return 3
        return 5
    return 4 if desc.startswith(t0) else 5


def filtrar_produtos(produtos: list[dict], texto: str, limite: int | None = None, modo: str | None = None) -> Achados:
    """Produtos cujo código ou palavras da descrição COMEÇAM com o que foi digitado.

    Cada palavra digitada precisa começar uma palavra do produto ('ca ver' acha 'Caneta Vermelha'). Ordem: código exato,
    códigos que começam com o texto (com só números, código de barras e referência também vêm antes da descrição),
    descrição que começa com o texto, palavra no meio. No empate, o mais vendido (campo "vendidos") e depois o nome.
    modo "codigo" procura só em código/barras/referência; "descricao" só na descrição.
    """
    limite = _PADRAO["limite"] if limite is None else limite
    modo = modo or _PADRAO["modo"]
    termos = _sem_acento(texto).split()
    achados = Achados()
    if not termos:
        return achados
    procurados = [" " + t for t in termos]
    lista = []
    for p in produtos:
        codigo, desc, barras, ref, blob = _chave(p)
        if modo == "codigo":
            if len(termos) != 1 or not any(x.startswith(termos[0]) for x in (codigo, barras, ref) if x):
                continue
        elif modo == "descricao":
            palavras = " " + desc
            if not all(t in palavras for t in procurados):
                continue
        elif not all(t in blob for t in procurados):
            continue
        lista.append((_rank(termos, codigo, desc, barras, ref), -(p.get("vendidos") or 0), desc, p))
    lista.sort(key=lambda x: x[:3])
    achados.extend(p for *_r, p in lista[:limite])
    achados.total = len(lista)
    return achados


def trechos(p: dict, texto: str) -> dict:
    """Onde o texto bateu, para destacar na lista: {"codigo": (ini, fim) ou None, "descricao": [(ini, fim), ...]}."""
    termos = _sem_acento(texto).split()
    codigo, desc = _sem_acento(p["codigo"]), _sem_acento(p["descricao"])
    marca = {"codigo": None, "descricao": []}
    if termos and codigo.startswith(termos[0]):
        marca["codigo"] = (0, len(termos[0]))
    pos = 0
    for palavra in desc.split():
        ini = desc.index(palavra, pos)
        pos = ini + len(palavra)
        maior = max((t for t in termos if palavra.startswith(t)), key=len, default="")
        if maior:
            marca["descricao"].append((ini, ini + len(maior)))
    return marca


def _digitos(texto) -> str:
    return "".join(c for c in str(texto or "") if c.isdigit())


def _chave_pessoa(p: dict) -> tuple:
    k = p.get("_kp")
    if k is None:
        nome, usual = _sem_acento(p.get("nome") or ""), _sem_acento(p.get("nome_usual") or "")
        fones = " ".join(_digitos(p.get(c)) for c in ("telefone", "celular", "telefones") if p.get(c))
        doc = _digitos(p.get("documento"))
        k = p["_kp"] = (str(p.get("id", "")), nome, usual, doc, fones, " " + " ".join((nome + " " + usual).split()))
    return k


def filtrar_pessoas(pessoas: list[dict], texto: str, limite: int | None = None) -> Achados:
    """Clientes/vendedores enquanto digita: número = código exato, código que começa, CPF/CNPJ ou telefone;
    letras = nome (ou nome usual) que começa com o texto, depois palavra no meio. Texto vazio lista todos."""
    limite = _PADRAO["limite"] if limite is None else limite
    termos = _sem_acento(texto).split()
    lista = []
    for p in pessoas:
        codigo, nome, usual, doc, fones, blob = _chave_pessoa(p)
        if not termos:
            rank = 0
        elif len(termos) == 1 and termos[0].isdigit():
            t = termos[0]
            if t == codigo:
                rank = 0
            elif codigo.startswith(t):
                rank = 1
            elif doc.startswith(t) or (len(t) >= 4 and t in fones):
                rank = 2
            else:
                continue
        elif all(" " + t in blob for t in termos):
            rank = 3 if nome.startswith(termos[0]) else 4 if usual.startswith(termos[0]) else 5
        else:
            continue
        lista.append((rank, nome, p))
    lista.sort(key=lambda x: x[:2])
    achados = Achados(p for *_r, p in lista[:limite])
    achados.total = len(lista)
    return achados
