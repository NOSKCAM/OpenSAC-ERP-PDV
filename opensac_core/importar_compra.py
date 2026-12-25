"""Importar a mercadoria que chegou: XML da NF-e do fornecedor, planilha (.xlsx) ou lista em texto (.csv/.txt).

Lê as linhas (código de barras, código do fornecedor, descrição, unidade, quantidade, custo), acha o produto da loja de
cada uma e devolve tudo para a pessoa conferir antes de dar entrada. Ao gravar, lembra o código do fornecedor de cada
produto (na próxima nota ele já vem ligado), cadastra os produtos novos e, se pedido, põe o preço de venda pela margem.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
import zlib
from xml.etree import ElementTree

from opensac_core import cadastros
from opensac_core.dinheiro import arredondar
from opensac_core.servicos import ErroNegocio

MAX_LINHAS = 20_000


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn").lower().strip()


def _numero(texto) -> float:
    """'1.234,56', '1234.56', '1,5', 'R$ 3,20' → float (0 se vazio)."""
    t = re.sub(r"[^\d,.\-]", "", str(texto or ""))
    if not t:
        return 0.0
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return 0.0


def _gtin(texto) -> str:
    t = re.sub(r"\D", "", str(texto or ""))
    return t if 8 <= len(t) <= 14 else ""


# ---------- leitura dos arquivos ----------

def _tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _filho(e, nome):
    if e is None:
        return None
    for x in e:
        if _tag(x) == nome:
            return x
    return None


def _texto(e, *caminho) -> str:
    for nome in caminho:
        e = _filho(e, nome)
    return (e.text or "").strip() if e is not None and e.text else ""


def ler_nfe(dados: bytes) -> dict:
    try:
        raiz = ElementTree.fromstring(dados)
    except ElementTree.ParseError:
        raise ErroNegocio("o arquivo não é um XML válido de nota fiscal") from None
    inf = next((e for e in raiz.iter() if _tag(e) == "infNFe"), None)
    if inf is None:
        raise ErroNegocio("este XML não é de uma NF-e (não achei a nota dentro dele)")
    ide, emit = _filho(inf, "ide"), _filho(inf, "emit")
    chave = re.sub(r"\D", "", inf.get("Id", ""))
    linhas = []
    for det in (x for x in inf if _tag(x) == "det"):
        prod = _filho(det, "prod")
        qtd, total = _numero(_texto(prod, "qCom")), _numero(_texto(prod, "vProd"))
        desconto = _numero(_texto(prod, "vDesc"))
        linhas.append({"codigo_barras": _gtin(_texto(prod, "cEAN")) or _gtin(_texto(prod, "cEANTrib")),
                       "codigo_fornecedor": _texto(prod, "cProd"), "descricao": _texto(prod, "xProd"),
                       "unidade": _texto(prod, "uCom").upper()[:6], "quantidade": qtd, "desconto": round(desconto, 2),
                       "custo": round(_numero(_texto(prod, "vUnCom")) or (total / qtd if qtd else 0), 4),
                       "ncm": _texto(prod, "NCM")})
    emissao = (_texto(ide, "dhEmi") or _texto(ide, "dEmi"))[:10]
    return {"tipo": "nfe", "chave": chave, "numero": _texto(ide, "nNF"), "emissao": emissao,
            "fornecedor": {"nome": _texto(emit, "xNome"), "nome_usual": _texto(emit, "xFant"),
                           "documento": _texto(emit, "CNPJ") or _texto(emit, "CPF")},
            "total_nota": _numero(_texto(_filho(_filho(inf, "total"), "ICMSTot"), "vNF")), "linhas": linhas}


MAX_PLANILHA = 80_000_000  # tamanho aberto: um .xlsx pequeno pode esconder um arquivo gigante


def _tabela_xlsx(dados: bytes) -> list[list[str]]:
    try:
        return _abrir_xlsx(dados)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ElementTree.ParseError):
        raise ErroNegocio("a planilha não abriu: salve como .xlsx ou .csv e tente de novo") from None


def _abrir_xlsx(dados: bytes) -> list[list[str]]:
    """Primeira aba de um .xlsx, sem biblioteca de fora (o .xlsx é um zip com XML)."""
    z = zipfile.ZipFile(io.BytesIO(dados))
    nomes = z.namelist()
    if sum(i.file_size for i in z.infolist()) > MAX_PLANILHA:
        raise ErroNegocio("a planilha é grande demais: deixe só a lista de produtos e tente de novo")
    comuns = []
    if "xl/sharedStrings.xml" in nomes:
        for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")):
            comuns.append("".join(t.text or "" for t in si.iter() if _tag(t) == "t"))
    aba = next((n for n in sorted(nomes) if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), None)
    if aba is None:
        raise ErroNegocio("a planilha não tem nenhuma aba")
    linhas = []
    for row in (e for e in ElementTree.fromstring(z.read(aba)).iter() if _tag(e) == "row"):
        celulas = {}
        for c in (x for x in row if _tag(x) == "c"):
            col = 0
            for letra in re.sub(r"\d", "", c.get("r", "")):
                col = col * 26 + ord(letra.upper()) - 64
            v = next((x for x in c if _tag(x) == "v"), None)
            texto = v.text if v is not None and v.text is not None else "".join(t.text or "" for t in c.iter() if _tag(t) == "t")
            if c.get("t") == "s" and texto.isdigit() and int(texto) < len(comuns):
                texto = comuns[int(texto)]
            if col <= 200:  # a lista usa poucas colunas; uma célula perdida lá no fim não pode encher a memória
                celulas[col - 1 if col else len(celulas)] = texto.strip()
        if celulas:
            linhas.append([celulas.get(i, "") for i in range(max(celulas) + 1)])
    return linhas


def _tabela_texto(dados: bytes) -> list[list[str]]:
    for cod in (("utf-16",) if dados[:2] in (b"\xff\xfe", b"\xfe\xff") else ()) + ("utf-8-sig", "cp1252", "latin-1"):  # utf-16: “Texto Unicode” do Excel
        try:
            texto = dados.decode(cod)
            break
        except UnicodeDecodeError:
            continue
    amostra = texto[:2000]
    sep = max(";\t,|", key=amostra.count) if any(s in amostra for s in ";\t,|") else ";"
    try:
        return [[c.strip() for c in linha[:200]] for linha in csv.reader(io.StringIO(texto, newline=""), delimiter=sep) if any(c.strip() for c in linha)]
    except csv.Error:
        raise ErroNegocio("não consegui ler este arquivo: use o XML da nota, ou uma planilha .xlsx ou .csv") from None


# palavras de cabeçalho que indicam cada coluna
_COLUNAS = {
    "codigo_barras": ("ean", "gtin", "barras", "cod barras", "codigo de barras", "cod. barras"),
    "codigo_fornecedor": ("codigo", "cod", "cód", "ref", "referencia", "cprod", "item"),
    "descricao": ("descricao", "produto", "nome", "mercadoria", "item descricao", "xprod"),
    "unidade": ("un", "und", "unid", "unidade", "ucom"),
    "quantidade": ("qtd", "qtde", "quant", "quantidade", "qcom", "volumes"),
    "custo": ("custo", "valor unit", "vl unit", "unitario", "preco unit", "preco", "valor unitario", "vuncom", "vlr unit"),
    "total": ("total", "valor total", "vl total", "vprod", "subtotal"),
}


def _mapear(cabecalho: list[str]) -> dict:
    achado = {}
    nomes = [_sem_acento(c).replace(".", " ").replace("_", " ") for c in cabecalho]
    for campo in ("codigo_barras", "quantidade", "custo", "total", "descricao", "unidade", "codigo_fornecedor"):
        for i, n in enumerate(nomes):
            if i in achado.values():
                continue
            palavras = _COLUNAS[campo]
            if n in palavras or any(n.startswith(p + " ") or (" " + p) in (" " + n) for p in palavras if len(p) > 3):
                achado[campo] = i
                break
    return achado


def ler_tabela(linhas: list[list[str]]) -> dict:
    if not linhas:
        raise ErroNegocio("o arquivo está vazio")
    mapa = _mapear(linhas[0])
    if "quantidade" in mapa and ("descricao" in mapa or "codigo_barras" in mapa or "codigo_fornecedor" in mapa):
        corpo = linhas[1:]
    else:
        # sem cabeçalho: código de barras ou código; descrição; quantidade; custo (a ordem mais comum)
        mapa, corpo = {"codigo_fornecedor": 0, "descricao": 1, "quantidade": 2, "custo": 3}, linhas
    saida = []
    for ln in corpo:
        pega = lambda k: ln[mapa[k]] if k in mapa and mapa[k] < len(ln) else ""  # noqa: E731
        qtd = _numero(pega("quantidade"))
        if qtd <= 0:
            continue
        custo = _numero(pega("custo")) or (_numero(pega("total")) / qtd if pega("total") else 0)
        cod = pega("codigo_fornecedor")
        barras = _gtin(pega("codigo_barras")) or (_gtin(cod) if len(re.sub(r"\D", "", cod)) >= 8 else "")
        saida.append({"codigo_barras": barras, "codigo_fornecedor": cod.strip(), "descricao": pega("descricao").strip(),
                      "unidade": pega("unidade").strip().upper()[:6], "quantidade": qtd, "custo": round(custo, 4), "desconto": 0.0})
    if not saida:
        raise ErroNegocio("não achei nenhum item com quantidade no arquivo. A lista precisa de uma coluna de quantidade "
                          "e uma de código ou descrição (pode ter custo).")
    return {"tipo": "lista", "chave": "", "numero": "", "emissao": "", "fornecedor": None, "linhas": saida}


# ---------- texto lido de uma foto da lista (o celular faz a leitura) ----------
_DINHEIRO = re.compile(r"(?:r\$\s*)?(\d{1,3}(?:\.\d{3})*,\d{2}|\d+[.,]\d{2})(?!\d)", re.I)
# kg, g, l e ml ficam de fora: no fim do nome são o tamanho do produto (Arroz 5KG), não a quantidade
_UNIDADES = r"(?:un|und|unid|cx|caixa|caixas|pct|pcts|pc|fd|fardo|fardos|dz|duzia|par|sc|saco|sacos|fr|frasco|gf|lata|latas|bd)"
_QTD_INICIO = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(?:x\s*|" + _UNIDADES + r"\.?\s+|-\s*)?(?=[a-zà-ú])", re.I)
_QTD_FIM = re.compile(r"(?:^|\s)(\d+(?:[.,]\d+)?)\s*(" + _UNIDADES + r")\.?\s*$", re.I)
_QTD_X = re.compile(r"(?:^|\s)(\d+(?:[.,]\d+)?)\s*x\s*$", re.I)
_LIXO = re.compile(r"^\W*(total|subtotal|sub-total|valor total|desconto|troco|pagamento|data|cnpj|cpf|tel|fone|end|cliente|vendedor|obs|"
                   r"pedido|nota|n[ºo°]|item|qtd|quant|descri|produto|cod|código|pág|pag)\b", re.I)


def ler_texto(texto: str) -> dict:
    """Separa cada linha em nome, quantidade e valor: “12 ARROZ 5KG 3,50 42,00”, “ARROZ 5KG 12 UN 3,50”,
    “2 x Café 500g R$ 18,90”. Linhas sem nome de produto (total, data, cabeçalho) são puladas."""
    linhas = []
    for bruta in (texto or "").splitlines():
        ln = re.sub(r"\s+", " ", bruta.replace("|", " ").replace("—", "-")).strip(" .-:;")
        if len(ln) < 3 or _LIXO.match(ln) or not re.search(r"[a-zA-ZÀ-ú]{3}", ln):
            continue
        valores = [_numero(v) for v in _DINHEIRO.findall(ln)]
        resto = _DINHEIRO.sub(" ", ln)
        resto = re.sub(r"r\$", " ", resto, flags=re.I).strip()
        qtd = None
        m = _QTD_INICIO.match(resto)
        if m:
            qtd, resto = _numero(m.group(1)), resto[m.end():]
        else:
            m = _QTD_FIM.search(resto) or _QTD_X.search(resto)
            if m:
                qtd, resto = _numero(m.group(1)), resto[:m.start()]
        if qtd is None and len(valores) >= 2:  # “BISC 140G 24 2,10 50,40”: número solto antes dos valores que bate com o total
            m = re.search(r"\s(\d+(?:[.,]\d+)?)\s*$", resto)
            if m and abs(_numero(m.group(1)) * valores[-2] - valores[-1]) <= max(0.05, valores[-1] * 0.02):
                qtd, resto = _numero(m.group(1)), resto[:m.start()]
        if qtd is None and not valores:
            continue  # sem quantidade nem valor: título, nome da loja, endereço
        nome = re.sub(r"^\W+|\W+$", "", re.sub(r"\s+", " ", resto)).strip()
        if len(re.sub(r"[^a-zA-ZÀ-ú]", "", nome)) < 3:
            continue
        qtd = qtd or 1.0
        if len(valores) >= 2 and abs(valores[-2] * qtd - valores[-1]) <= max(0.05, valores[-1] * 0.02):
            custo = valores[-2]                       # unitário e total que batem
        elif len(valores) >= 2:
            custo = valores[-2]
        elif valores:
            custo = valores[0]
        else:
            custo = 0.0
        linhas.append({"codigo_barras": "", "codigo_fornecedor": "", "descricao": nome[:120], "unidade": "",
                       "quantidade": qtd, "custo": round(custo, 4), "desconto": 0.0, "lido": bruta.strip()})
    if not linhas:
        raise ErroNegocio("não consegui ler nenhum produto na foto. Tire outra mais de perto, reta e com boa luz.")
    if len(linhas) > MAX_LINHAS:
        raise ErroNegocio(f"a lista tem {len(linhas)} itens; o máximo é {MAX_LINHAS} por entrada")
    return {"tipo": "foto", "chave": "", "numero": "", "emissao": "", "fornecedor": None, "linhas": linhas}


def ler_arquivo(nome: str, dados: bytes) -> dict:
    nome = (nome or "").lower()
    if not dados:
        raise ErroNegocio("o arquivo está vazio")
    if nome.endswith(".xml") or dados.lstrip()[:5] in (b"<?xml", b"<nfeP", b"<NFe ", b"<NFe>"):
        r = ler_nfe(dados)
    elif nome.endswith((".xlsx", ".xlsm")) or dados[:2] == b"PK":
        r = ler_tabela(_tabela_xlsx(dados))
    elif nome.endswith(".xls"):
        raise ErroNegocio("planilha .xls antiga: abra no Excel e salve como .xlsx ou .csv")
    elif b"\0" in dados[:4000] and dados[:2] not in (b"\xff\xfe", b"\xfe\xff"):  # programa, foto, PDF, backup…
        raise ErroNegocio("este arquivo não é uma lista: use o XML da nota, ou uma planilha .xlsx ou .csv")
    else:
        r = ler_tabela(_tabela_texto(dados))
    if len(r["linhas"]) > MAX_LINHAS:
        raise ErroNegocio(f"o arquivo tem {len(r['linhas'])} itens; o máximo é {MAX_LINHAS} por entrada")
    return r


# ---------- achar o produto de cada linha ----------

def _produto(con, sql: str, args) -> dict | None:
    r = con.execute("SELECT id, codigo, descricao, unidade, custo, preco, estoque FROM produtos WHERE " + sql + " LIMIT 1", args).fetchone()
    return dict(r) if r else None


def achar_fornecedor(con, dados: dict | None) -> dict | None:
    if not dados:
        return None
    doc = re.sub(r"\D", "", dados.get("documento") or "")
    if doc:
        for f in con.execute("SELECT id, nome, documento FROM fornecedores"):
            if re.sub(r"\D", "", f["documento"] or "") == doc:
                return dict(f)
    if dados.get("nome"):
        achados = con.execute("SELECT id, nome, documento FROM fornecedores WHERE nome = ? COLLATE NOCASE", (dados["nome"],)).fetchall()
        return dict(achados[0]) if len(achados) == 1 else None  # dois com o mesmo nome: a pessoa escolhe
    return None


# ---------- produto parecido (o nome na nota quase nunca é igual ao do cadastro) ----------
_ABREV = {"cx": "caixa", "pct": "pacote", "pc": "pacote", "fd": "fardo", "und": "un", "unid": "un", "lt": "l", "litro": "l", "litros": "l",
          "gr": "g", "grs": "g", "gramas": "g", "kilo": "kg", "kilos": "kg", "quilo": "kg", "mls": "ml", "choc": "chocolate",
          "refri": "refrigerante", "bisc": "biscoito", "cafe": "cafe", "trad": "tradicional", "integ": "integral"}
_POUCO = {"de", "da", "do", "das", "dos", "com", "c", "e", "a", "o", "em", "p", "para", "s", "tp", "tipo"}


def _palavras(texto: str) -> list[str]:
    t = re.sub(r"(\d)([a-z])", r"\1 \2", _sem_acento(texto))
    t = re.sub(r"([a-z])(\d)", r"\1 \2", t)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    return [_ABREV.get(w, w) for w in re.findall(r"[a-z]+|\d+(?:\.\d+)?", t) if w not in _POUCO]


def _semelhanca(a: list[str], b: list[str]) -> float:
    """0 a 1: palavras em comum; número diferente (5 kg × 1 kg) derruba muito."""
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    base = 2 * len(sa & sb) / (len(sa) + len(sb))
    na, nb = {w for w in sa if w[0].isdigit()}, {w for w in sb if w[0].isdigit()}
    if na and nb and not (na & nb):
        base -= 0.35
    # prefixo: "biscoito" × "bisc", "refrigerante" × "refrig"
    resto_a, resto_b = sa - sb, sb - sa
    base += 0.5 * sum(1 for w in resto_a if len(w) >= 3 and any(x.startswith(w) or w.startswith(x) for x in resto_b if len(x) >= 3)) / max(len(sa), len(sb))
    return max(0.0, min(1.0, base))


class _Catalogo:
    """Índice das palavras dos produtos ativos, para achar os parecidos sem comparar com todos (PC fraco)."""

    def __init__(self, con):
        self.produtos, self.indice = {}, {}
        for r in con.execute("SELECT id, codigo, descricao, unidade, custo, preco, estoque FROM produtos WHERE ativo = 1"):
            p = dict(r)
            p["_p"] = _palavras(p["descricao"])
            self.produtos[p["id"]] = p
            for w in set(p["_p"]):
                if len(w) >= 3 and not w[0].isdigit():
                    self.indice.setdefault(w[:5], []).append(p["id"])

    def parecidos(self, descricao: str, quantos: int = 4) -> list[tuple[float, dict]]:
        alvo = _palavras(descricao)
        cand = set()
        for w in set(alvo):
            if len(w) >= 3 and not w[0].isdigit():
                cand.update(self.indice.get(w[:5], ())[:3000])
        notas = sorted(((_semelhanca(alvo, self.produtos[i]["_p"]), self.produtos[i]) for i in cand), key=lambda x: -x[0])
        return [(round(n, 2), {k: v for k, v in p.items() if k != "_p"}) for n, p in notas[:quantos] if n >= 0.3]


CERTEZA = 0.8      # a partir daqui liga sozinho (e mostra que foi por parecido)
FOLGA = 0.15       # ... se o segundo colocado estiver bem atrás


def casar(con, linhas: list[dict], fornecedor_id: int | None) -> list[dict]:
    """Põe em cada linha o produto achado e como (`por`): vínculo, código de barras, referência, código, nome igual ou
    parecido. Sem certeza, deixa sem produto e manda as `sugestoes` (os mais parecidos) para a pessoa escolher."""
    catalogo = None
    saida = []
    for ln in linhas:
        prod, por = None, ""
        cod, barras = (ln.get("codigo_fornecedor") or "").strip(), ln.get("codigo_barras") or ""
        if fornecedor_id and cod:
            v = con.execute("SELECT produto_id FROM vinculos_fornecedor WHERE fornecedor_id = ? AND codigo = ?", (fornecedor_id, cod)).fetchone()
            if v:
                prod, por = _produto(con, "id = ?", (v[0],)), "já ligado antes"
        if prod is None and barras:
            prod, por = _produto(con, "codigo_barras = ? AND ativo = 1", (barras,)) or _produto(con, "codigo_barras = ?", (barras,)), "código de barras"
        if prod is None and cod:
            prod, por = _produto(con, "referencia = ? COLLATE NOCASE", (cod,)), "referência"
        if prod is None and cod and not fornecedor_id:
            prod, por = _produto(con, "UPPER(codigo) = ?", (cod.upper(),)), "código"
        if prod is None and ln.get("descricao"):
            prod, por = _produto(con, "descricao = ? COLLATE NOCASE", (ln["descricao"].strip(),)), "nome igual"
        sugestoes = []
        if prod is None and ln.get("descricao"):
            catalogo = catalogo or _Catalogo(con)
            parecidos = catalogo.parecidos(ln["descricao"])
            sugestoes = [{**p, "semelhanca": n} for n, p in parecidos]
            melhor, segundo = parecidos[0][0] if parecidos else 0, parecidos[1][0] if len(parecidos) > 1 else 0
            if melhor >= CERTEZA and (segundo <= melhor - FOLGA or (melhor >= 0.95 and segundo < melhor)):
                prod, por = parecidos[0][1], f"parecido ({round(parecidos[0][0] * 100)}%)"
        saida.append({**ln, "produto": prod, "achado_por": por if prod else "", "sugestoes": sugestoes})
    return saida


def preparar(con, nome: str, dados: bytes, fornecedor_id: int | None = None, texto: str | None = None) -> dict:
    """Lê o arquivo (ou o texto da foto) e devolve o que a tela mostra para conferir (nada é gravado aqui)."""
    r = ler_texto(texto) if texto is not None else ler_arquivo(nome, dados)
    forn = None
    if fornecedor_id:
        f = con.execute("SELECT id, nome, documento FROM fornecedores WHERE id = ?", (fornecedor_id,)).fetchone()
        forn = dict(f) if f else None
    forn = forn or achar_fornecedor(con, r.get("fornecedor"))
    r["fornecedor_achado"] = forn
    r["linhas"] = casar(con, r["linhas"], forn["id"] if forn else None)
    if r.get("chave"):
        ja = con.execute("SELECT id FROM compras WHERE chave = ?", ("nfe:" + r["chave"],)).fetchone()
        r["ja_importada"] = ja[0] if ja else None
    r["achados"] = sum(1 for ln in r["linhas"] if ln["produto"])
    r["perguntas"] = sum(1 for ln in r["linhas"] if not ln["produto"])
    return r


# ---------- gravar ----------

def _unidade_nova(con, unidade) -> str:
    """Produto novo vindo da nota: usa a unidade da nota se ela estiver na lista; senão UN (a nota pode trazer “CX12”)."""
    from opensac_core import configuracao
    u = (unidade or "UN").strip().upper()[:6]
    try:
        return configuracao.conferir_unidade(con, u)
    except Exception:
        return "UN"


def preco_com_margem(custo: float, margem: float) -> float:
    return arredondar(custo * (1 + margem / 100), 2)


def gravar(con, cabecalho: dict, itens: list[dict], usuario: str = "", **compra) -> dict:
    """Tudo ou nada: se a compra for recusada (faltou dinheiro no caixa, por exemplo), os produtos e o fornecedor que tinham
    acabado de ser criados saem também. Sem isso, tentar de novo cadastrava tudo em dobro. Ver _gravar."""
    chave = ("nfe:" + cabecalho["chave"]) if cabecalho.get("chave") else compra.get("chave")
    ja = chave and con.execute("SELECT id, fornecedor_id FROM compras WHERE chave = ?", (chave,)).fetchone()
    if ja:  # o mesmo pedido chegou de novo: não cria nada
        return {"compra_id": ja["id"], "fornecedor_id": ja["fornecedor_id"], "novos": 0, "precos": 0}
    criados: list[tuple[str, int]] = []
    try:
        return _gravar(con, cabecalho, itens, criados, usuario, **compra)
    except Exception:
        con.rollback()
        for tabela, id_ in reversed(criados):
            cadastros.excluir(con, tabela, id_)
        raise


def _gravar(con, cabecalho: dict, itens: list[dict], criados: list, usuario: str = "", **compra) -> dict:
    """itens: {produto_id | novo:{descricao, codigo_barras, unidade, ncm}, codigo_fornecedor, quantidade, custo,
    desconto, conversao, margem (None = não mexe no preço)}. Cria o fornecedor da nota se pedido, os produtos novos,
    os vínculos, a compra (registrar_compra) e os preços pela margem. Devolve {compra_id, novos, precos}."""
    from opensac_core import configuracao, servicos
    if not itens:
        raise ErroNegocio("nenhum item para dar entrada")
    for n, it in enumerate(itens, 1):
        if not it.get("produto_id") and not (it.get("novo") or {}).get("descricao"):
            raise ErroNegocio(f"o item {n} não está ligado a nenhum produto: escolha o produto ou marque para cadastrar")
        if float(it.get("quantidade") or 0) <= 0:
            raise ErroNegocio(f"o item {n} está sem quantidade")
    fornecedor_id = cabecalho.get("fornecedor_id")
    if not fornecedor_id and cabecalho.get("criar_fornecedor"):
        f = cabecalho["criar_fornecedor"]
        limite = 50 if configuracao.obter(con, "textos_limite_original") == "1" else None
        fornecedor_id = servicos.cadastrar_fornecedor(con, (f.get("nome") or "")[:limite], documento=f.get("documento") or None,
                                                      nome_usual=(f.get("nome_usual") or "")[:limite] or None)
        criados.append(("fornecedores", fornecedor_id))
    limite_desc = 50 if configuracao.obter(con, "textos_limite_original") == "1" else None
    novos, precos, itens_compra = [], [], []
    for it in itens:
        margem = it.get("margem")
        custo = float(it.get("custo") or 0)
        conv = float(it.get("conversao") or 0) or 1
        custo_un = (custo * float(it["quantidade"]) - float(it.get("desconto") or 0)) / (float(it["quantidade"]) * conv)
        pid = it.get("produto_id")
        if not pid:
            nv = it["novo"]
            barras = _gtin(nv.get("codigo_barras"))
            if barras and con.execute("SELECT 1 FROM produtos WHERE codigo_barras = ?", (barras,)).fetchone():
                barras = ""
            preco = preco_com_margem(custo_un, float(margem)) if margem not in (None, "") else round(custo_un, 2)
            pid = servicos.cadastrar_produto(con, None, nv["descricao"].strip()[:limite_desc], preco, round(custo_un, 4),
                                             unidade=_unidade_nova(con, nv.get("unidade")), ncm=nv.get("ncm") or None,
                                             codigo_barras=barras or None,
                                             **({"fornecedor_id": fornecedor_id} if fornecedor_id else {}))
            novos.append(pid)
            criados.append(("produtos", pid))
        if fornecedor_id and (it.get("codigo_fornecedor") or "").strip():
            con.execute("INSERT OR REPLACE INTO vinculos_fornecedor (fornecedor_id, codigo, produto_id) VALUES (?, ?, ?)",
                        (fornecedor_id, it["codigo_fornecedor"].strip(), pid))
        itens_compra.append({"produto_id": pid, "quantidade": it["quantidade"], "custo": custo,
                             "desconto": it.get("desconto") or 0, "conversao": it.get("conversao") or 0})
        if margem not in (None, "") and it.get("produto_id"):
            precos.append((pid, preco_com_margem(custo_un, float(margem))))
    con.commit()
    chave = ("nfe:" + cabecalho["chave"]) if cabecalho.get("chave") else compra.pop("chave", None)
    compra.pop("chave", None)
    compra_id = servicos.registrar_compra(con, fornecedor_id, itens_compra, documento=cabecalho.get("numero") or compra.pop("documento", None),
                                          data_emissao=cabecalho.get("emissao") or None, chave=chave, usuario=usuario,
                                          **{k: v for k, v in compra.items() if k != "documento"})
    with con:
        for pid, preco in precos:
            con.execute("UPDATE produtos SET preco = ? WHERE id = ?", (preco, pid))
    return {"compra_id": compra_id, "fornecedor_id": fornecedor_id, "novos": len(novos), "precos": len(precos)}
