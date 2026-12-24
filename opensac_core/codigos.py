"""Cadastros de código + nome: Bancos (código de compensação, 3 dígitos), Unidades federativas (sigla, nome,
código IBGE, país) e NCM (8 dígitos + descrição). Já vêm com os mais comuns; o usuário inclui, altera e exclui."""
import re

from opensac_core.servicos import ErroNegocio

TIPOS = {
    "banco": {"titulo": "Bancos", "codigo": r"\d{3}", "msg": "o código do banco tem 3 dígitos (ex.: 001)"},
    "uf": {"titulo": "Unidades federativas", "codigo": r"[A-Z]{2}", "msg": "a sigla da UF tem 2 letras (ex.: PE)"},
    "ncm": {"titulo": "NCM", "codigo": r"\d{8}", "msg": "o NCM tem 8 dígitos (ex.: 22021000)"},
}

BANCOS = [("001", "Banco do Brasil"), ("004", "Banco do Nordeste"), ("021", "Banestes"), ("033", "Santander"),
          ("037", "Banpará"), ("041", "Banrisul"), ("070", "BRB"), ("077", "Banco Inter"), ("104", "Caixa Econômica Federal"),
          ("212", "Banco Original"), ("237", "Bradesco"), ("260", "Nu Pagamentos (Nubank)"), ("290", "PagSeguro"),
          ("323", "Mercado Pago"), ("336", "C6 Bank"), ("341", "Itaú Unibanco"), ("380", "PicPay"), ("422", "Safra"),
          ("748", "Sicredi"), ("756", "Sicoob")]
UFS = [("AC", "Acre", "12"), ("AL", "Alagoas", "27"), ("AP", "Amapá", "16"), ("AM", "Amazonas", "13"), ("BA", "Bahia", "29"),
       ("CE", "Ceará", "23"), ("DF", "Distrito Federal", "53"), ("ES", "Espírito Santo", "32"), ("GO", "Goiás", "52"),
       ("MA", "Maranhão", "21"), ("MT", "Mato Grosso", "51"), ("MS", "Mato Grosso do Sul", "50"), ("MG", "Minas Gerais", "31"),
       ("PA", "Pará", "15"), ("PB", "Paraíba", "25"), ("PR", "Paraná", "41"), ("PE", "Pernambuco", "26"), ("PI", "Piauí", "22"),
       ("RJ", "Rio de Janeiro", "33"), ("RN", "Rio Grande do Norte", "24"), ("RS", "Rio Grande do Sul", "43"),
       ("RO", "Rondônia", "11"), ("RR", "Roraima", "14"), ("SC", "Santa Catarina", "42"), ("SP", "São Paulo", "35"),
       ("SE", "Sergipe", "28"), ("TO", "Tocantins", "17")]
NCMS = [("22011000", "Águas minerais e águas gaseificadas"),
        ("22021000", "Águas, incluindo minerais e gaseificadas, adicionadas de açúcar ou aromatizadas (refrigerantes)"),
        ("19059090", "Outros produtos de padaria, pastelaria e indústria de bolachas e biscoitos"),
        ("48202000", "Cadernos"), ("96081000", "Canetas esferográficas")]


def _tabela(con):
    con.execute("CREATE TABLE IF NOT EXISTS codigos (tipo TEXT NOT NULL, codigo TEXT NOT NULL, nome TEXT NOT NULL, "
                "extra TEXT, PRIMARY KEY (tipo, codigo))")
    if con.execute("SELECT 1 FROM codigos LIMIT 1").fetchone() is None:  # 1ª vez: os mais comuns
        con.executemany("INSERT INTO codigos VALUES ('banco', ?, ?, NULL)", BANCOS)
        con.executemany("INSERT INTO codigos VALUES ('uf', ?, ?, ?)", [(s, n, f"{i}|Brasil") for s, n, i in UFS])
        con.executemany("INSERT INTO codigos VALUES ('ncm', ?, ?, NULL)", NCMS)
        con.commit()


def _tipo(tipo: str) -> dict:
    if tipo not in TIPOS:
        raise ErroNegocio("cadastro desconhecido")
    return TIPOS[tipo]


def _codigo(tipo: str, codigo) -> str:
    c = str(codigo or "").strip().upper()
    if tipo != "uf":
        c = re.sub(r"\D", "", c)
    if not re.fullmatch(_tipo(tipo)["codigo"], c):
        raise ErroNegocio(_tipo(tipo)["msg"])
    return c


def listar(con, tipo: str, busca: str = "", limite: int = 500) -> list[dict]:
    """Por código ou parte do nome (NCM pode ter milhares: vem só o que bate com a busca)."""
    _tipo(tipo)
    _tabela(con)
    b = f"%{busca.strip()}%"
    linhas = con.execute("SELECT codigo, nome, extra FROM codigos WHERE tipo = ? AND (codigo LIKE ? OR nome LIKE ?) "
                         "ORDER BY codigo LIMIT ?", (tipo, b.replace(".", ""), b, int(limite))).fetchall()
    saida = []
    for codigo, nome, extra in linhas:
        item = {"codigo": codigo, "nome": nome}
        if tipo == "uf":
            ibge, _, pais = (extra or "").partition("|")
            item |= {"ibge": ibge, "pais": pais}
        saida.append(item)
    return saida


def salvar(con, tipo: str, dados: dict, antigo: str | None = None) -> str:
    """Inclui ou altera (antigo = código que está sendo alterado)."""
    _tabela(con)
    codigo = _codigo(tipo, dados.get("codigo"))
    nome = str(dados.get("nome") or "").strip()
    if not nome:
        raise ErroNegocio("informe o nome")
    extra = None
    if tipo == "uf":
        ibge = re.sub(r"\D", "", str(dados.get("ibge") or ""))
        extra = f"{ibge}|{str(dados.get('pais') or 'Brasil').strip()}"
    antigo = _codigo(tipo, antigo) if antigo else None
    if codigo != antigo and con.execute("SELECT 1 FROM codigos WHERE tipo = ? AND codigo = ?", (tipo, codigo)).fetchone():
        raise ErroNegocio(f"o código {codigo} já está cadastrado")
    if antigo:
        con.execute("UPDATE codigos SET codigo = ?, nome = ?, extra = ? WHERE tipo = ? AND codigo = ?",
                    (codigo, nome, extra, tipo, antigo))
    else:
        con.execute("INSERT INTO codigos VALUES (?, ?, ?, ?)", (tipo, codigo, nome, extra))
    con.commit()
    return codigo


def excluir(con, tipo: str, codigo: str) -> None:
    _tabela(con)
    con.execute("DELETE FROM codigos WHERE tipo = ? AND codigo = ?", (tipo, _codigo(tipo, codigo)))
    con.commit()
