"""Importar produtos e pessoas de arquivo texto (uma linha por cadastro, colunas separadas por tabulação, ; ou |).

A ordem das colunas é a do original. Se a primeira linha for um cabeçalho com nomes conhecidos, as colunas podem vir em
qualquer ordem. Coluna vazia nunca apaga o que já está no cadastro."""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import datetime

from opensac_core import cadastros, configuracao, pessoas
from opensac_core.servicos import ErroNegocio, normalizar_documento

MAX_LINHAS = 50_000
MAX_PREVIA = 500
PRODUTOS = (("codigo", "Código"), ("codigo_barras", "Código de barras"), ("referencia", "Referência"), ("descricao", "Descrição"),
            ("unidade", "Unidade"), ("complemento", "Complemento"), ("fabricante", "Fabricante"), ("grupo", "Grupo"), ("ncm", "NCM"),
            ("localizacao", "Localização"), ("estoque_minimo", "Estoque mínimo"), ("custo", "Preço custo"), ("preco", "Preço venda"),
            ("comissao", "Comissão"))
PESSOAS = (("id", "Código"), ("nome", "Nome"), ("nome_usual", "Nome usual"), ("tipo_pessoa", "Tipo"), ("documento", "CPF/CNPJ"),
           ("ie", "Inscrição estadual"), ("im", "Inscrição municipal"), ("rg", "Identidade"), ("data_nascimento", "Data nascimento"),
           ("grupo", "Grupo"), ("logradouro", "Logradouro"), ("numero", "Número"), ("complemento", "Complemento"), ("bairro", "Bairro"),
           ("cep", "CEP"), ("localidade", "Localidade"), ("uf", "Unidade federativa"), ("pais", "País"), ("telefone", "Telefone"),
           ("email", "E-mail"), ("sexo", "Sexo"), ("nome_pai", "Pai"), ("nome_mae", "Mãe"), ("estado_civil", "Estado civil"),
           ("nome_conjuge", "Cônjuge"), ("local_trabalho", "Trabalho"), ("profissao", "Profissão"), ("renda_mensal", "Renda mensal"),
           ("limite_credito", "Limite crédito"), ("residencia", "Tipo imóvel"), ("data_cadastro", "Data cadastro"),
           ("vendedor", "Vendedor"), ("cliente", "Cliente"), ("fornecedor", "Fornecedor"), ("transportador", "Transportador"))
COLUNAS = {"produtos": PRODUTOS, "pessoas": PESSOAS}
OUTROS_NOMES = {"gtin": "codigo_barras", "codbarras": "codigo_barras", "codigobarras": "codigo_barras", "preco": "preco", "venda": "preco",
                "custo": "custo", "precodevenda": "preco", "precodecusto": "custo", "estoquemin": "estoque_minimo", "local": "localizacao",
                "cpfcnpj": "documento", "cpf": "documento", "cnpj": "documento", "documento": "documento", "ie": "ie", "im": "im",
                "rg": "rg", "endereco": "logradouro", "nimovel": "numero", "cidade": "localidade", "uf": "uf", "estado": "uf",
                "fone": "telefone", "celular": "telefone", "nascimento": "data_nascimento"}
_SIM = {"1", "s", "sim", "t", "true", "x", "verdadeiro"}
_PAPEIS = ("vendedor", "cliente", "fornecedor", "transportador")
_NUMEROS = {"estoque_minimo", "custo", "preco", "comissao", "renda_mensal", "limite_credito"}


def _simples(texto) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", sem)


def _numero(texto: str) -> str:
    """1.234,56 · 1234,56 · 1234.56 · R$ 10 · 5% → texto que o cadastro entende."""
    t = re.sub(r"[R$%\s]", "", texto)
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return repr(float(t))
    except ValueError:
        raise ErroNegocio(f"“{texto}” não é um número") from None


def _data(texto: str) -> str:
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto[:10].strip(), formato).date().isoformat()
        except ValueError:
            continue
    raise ErroNegocio(f"“{texto}” não é uma data (use dd/mm/aaaa)")


def ler(tipo: str, texto: str) -> list[dict]:
    """Linhas do arquivo como dicionários {campo: texto}, com `_linha`. Descobre o separador e o cabeçalho sozinho."""
    if tipo not in COLUNAS:
        raise ErroNegocio("escolha produtos ou pessoas")
    texto = (texto or "").lstrip("\ufeff")
    primeira = next((l for l in texto.splitlines() if l.strip()), "")
    separador = max("\t;|", key=primeira.count)
    if not primeira.count(separador):
        raise ErroNegocio("o arquivo precisa ter as colunas separadas por tabulação ou ponto e vírgula")
    campos = [c for c, _r in COLUNAS[tipo]]
    nomes = {**{k: v for k, v in OUTROS_NOMES.items() if v in campos}, **{_simples(r): c for c, r in COLUNAS[tipo]}, **{_simples(c): c for c in campos}}
    linhas, ordem = [], None
    for n, celulas in enumerate(csv.reader(io.StringIO(texto, newline=""), delimiter=separador), start=1):
        if not any(c.strip() for c in celulas):
            continue
        if ordem is None:
            achados = [nomes.get(_simples(c)) for c in celulas]
            conhecidos = [a for a in achados if a]
            if len(conhecidos) >= 2 and len(set(conhecidos)) == len(conhecidos) and len(conhecidos) * 2 >= sum(1 for c in celulas if c.strip()):
                ordem = achados
                continue
            ordem = campos
        if len(linhas) >= MAX_LINHAS:
            raise ErroNegocio(f"o arquivo tem mais de {MAX_LINHAS} linhas: divida em partes")
        linhas.append({"_linha": n, **{c: v.strip() for c, v in zip(ordem, celulas, strict=False) if c and v.strip()}})
    if not linhas:
        raise ErroNegocio("nenhum registro foi encontrado no arquivo")
    return linhas


def _achar_produto(con, l: dict) -> int | None:
    if l.get("codigo"):
        r = con.execute("SELECT id FROM produtos WHERE UPPER(codigo) = ?", (l["codigo"].upper(),)).fetchone()
        return r["id"] if r else None
    if l.get("codigo_barras"):
        r = con.execute("SELECT id FROM produtos WHERE codigo_barras = ?", (l["codigo_barras"],)).fetchone()
        return r["id"] if r else None
    return None


def _achar_pessoa(con, l: dict) -> int | None:
    if l.get("documento"):
        r = con.execute("SELECT id FROM pessoas WHERE documento = ?", (normalizar_documento(l["documento"]),)).fetchone()
        return r["id"] if r else None
    if l.get("id", "").isdigit():
        r = con.execute("SELECT id FROM pessoas WHERE id = ?", (int(l["id"]),)).fetchone()
        return r["id"] if r else None
    # só pelo nome: o nome usual também tem que bater (nome igual com nome usual diferente são cadastros diferentes)
    nome = l.get("nome", "").strip().casefold()
    usual = (l.get("nome_usual") or "").strip().casefold() or nome
    iguais = [r["id"] for r in con.execute("SELECT id, nome, nome_usual FROM pessoas")
              if r["nome"].casefold() == nome and ((r["nome_usual"] or r["nome"]).casefold() == usual)]
    return iguais[0] if len(iguais) == 1 else None


def _dados(l: dict) -> dict:
    d = {k: v for k, v in l.items() if not k.startswith("_")}
    for c in _NUMEROS & set(d):
        d[c] = _numero(d[c])
    for c in {"data_nascimento", "data_cadastro"} & set(d):
        d[c] = _data(d[c])
    return d


def _gravar_produto(con, l: dict, atual: int | None) -> None:
    d = _dados(l)
    unidade = (d.get("unidade") or "").upper()
    if unidade and unidade not in configuracao.unidades(con):
        configuracao.adicionar_unidade(con, unidade)
    if atual is not None:
        d.pop("codigo", None)
        cadastros.atualizar(con, "produtos", atual, d)
        return
    d.setdefault("preco", "0")
    cadastros.criar(con, "produtos", d)


def _gravar_pessoa(con, l: dict, atual: int | None) -> None:
    d = _dados(l)
    if d.get("tipo_pessoa"):
        d["tipo_pessoa"] = "Jurídica" if _simples(d["tipo_pessoa"])[:1] in ("j", "1") else "Física"
    if d.get("sexo"):
        d["sexo"] = {"m": "Masculino", "f": "Feminino"}.get(_simples(d["sexo"])[:1], d["sexo"])
    rg = d.pop("rg", None)
    if rg and not d.get("ie"):
        d["ie"] = rg  # no nosso cadastro, RG e inscrição estadual são o mesmo campo
    telefone, email = d.pop("telefone", None), d.pop("email", None)
    papeis = {p: int(_simples(d.pop(p)) in _SIM) for p in _PAPEIS if p in d}
    if atual is None:
        d.update(papeis if any(papeis.values()) else {"cliente": 1})
        d["telefones"] = [{"numero": telefone}] if telefone else []
        d["internet"] = [{"tipo": "E-mail", "endereco": email}] if email else []
        pessoas.salvar(con, d)
        return
    d.pop("id", None)
    ficha = pessoas.obter(con, atual)
    d.update({p: 1 for p, v in papeis.items() if v})  # a importação dá papel novo, mas não tira o que a pessoa já tem
    if telefone and telefone not in [t["numero"] for t in ficha["telefones"]]:
        d["telefones"] = [*ficha["telefones"], {"numero": telefone}]
    if email and email not in [i["endereco"] for i in ficha["internet"]]:
        d["internet"] = [*ficha["internet"], {"tipo": "E-mail", "endereco": email}]
    pessoas.salvar(con, d, atual)


def previa(con, tipo: str, texto: str) -> dict:
    """O que o arquivo tem: quantos são novos, quantos já existem e as primeiras linhas para conferir."""
    achar = _achar_produto if tipo == "produtos" else _achar_pessoa
    linhas = ler(tipo, texto)
    for l in linhas:
        l["_situacao"] = "novo" if achar(con, l) is None else "já existe"
    return {"colunas": [{"campo": c, "rotulo": r} for c, r in COLUNAS[tipo]], "total": len(linhas),
            "novos": sum(l["_situacao"] == "novo" for l in linhas), "linhas": linhas[:MAX_PREVIA]}


def importar(con, tipo: str, texto: str, atualizar: bool = False) -> dict:
    """Grava os novos e, se pedido, atualiza os que já existem. Linha com erro é pulada e listada."""
    achar, gravar = (_achar_produto, _gravar_produto) if tipo == "produtos" else (_achar_pessoa, _gravar_pessoa)
    r = {"criados": 0, "atualizados": 0, "pulados": 0, "erros": []}
    for l in ler(tipo, texto):
        try:
            atual = achar(con, l)
            if atual is not None and not atualizar:
                r["pulados"] += 1
                continue
            gravar(con, l, atual)
            r["criados" if atual is None else "atualizados"] += 1
        except (ErroNegocio, ValueError) as e:
            con.rollback()
            r["erros"].append(f"linha {l['_linha']}: {e}")
    return r
