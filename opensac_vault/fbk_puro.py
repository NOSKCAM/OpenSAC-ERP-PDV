"""Lê o backup do Firebird 2.x (.fbk) sem Firebird: para onde não dá para instalar nada, como o navegador (modo sozinho).

O arquivo é uma fila de registros (estrutura e depois os dados de cada tabela). Aqui as tabelas pedidas vão para um SQLite
temporário e `Banco` responde às mesmas consultas que o importador faz no Firebird. Só leitura; nada é gravado no backup.
No computador, com o Firebird instalado, continua valendo a restauração oficial (gbak)."""
from __future__ import annotations

import codecs
import contextlib
import re
import sqlite3
import struct
import zipfile
import zlib
from datetime import date, datetime
from pathlib import Path

from opensac_core.dinheiro import centavos
from opensac_vault.firebird import EXTENSOES_BACKUP, ErroFirebird

# tipos de registro
(R_BURP, R_RELACAO, R_CAMPO_GLOBAL, R_CAMPO, R_INDICE, R_DADO, R_BLOB, R_DADOS_DE, R_FIM_RELACAO, R_FIM, R_FIM_FUNCAO, R_ARRAY, R_FIM_PROC) = (
    0, 3, 2, 4, 5, 6, 7, 8, 9, 10, 17, 23, 29)
SEM_ATRIBUTOS = {R_FIM_RELACAO, R_FIM_FUNCAO, R_FIM_PROC}
# atributos em que o número lido é o tamanho de um texto comprido que vem logo depois
COMPRIDOS = {1: {6, 10}, 2: {6, 15, 16, 17, 18, 19, 20, 21, 35, 36, 37, 39, 40}, 3: {2, 3, 9, 11, 13, 14, 15}, 5: {6, 9, 10, 11}, 12: {12, 13, 19},
             13: {2, 3, 7, 10, 11, 14}, 15: {2, 9}, 19: {4, 13}, 20: {7, 12}, 26: {4}, 27: {4, 5, 6, 7, 8, 13}, 28: {5, 6, 7, 8},
             30: {3, 4}, 34: {7}, 35: {7, 10}, 36: {3}}
COMPRIDOS[R_CAMPO] = COMPRIDOS[R_CAMPO_GLOBAL]
TEXTO_16 = {(30, 5)}  # mensagem de exceção: tamanho em 2 bytes
CURTO, INTEIRO, QUAD, FLOAT, DATA, HORA, TEXTO, INT64, DUPLO, QUANDO, VARIAVEL, BLOB = 7, 8, 9, 10, 12, 13, 14, 16, 27, 35, 37, 261
_FIXOS = {CURTO: "i", INTEIRO: "i", INT64: "q", DATA: "i", HORA: "I", FLOAT: "f", DUPLO: "d", QUANDO: "iI", QUAD: "8x", BLOB: "8x"}
_AFINIDADE = {CURTO: "INTEGER", INTEIRO: "INTEGER", INT64: "INTEGER", FLOAT: "REAL", DUPLO: "REAL", BLOB: "BLOB", DATA: "DIA_FB", QUANDO: "QUANDO_FB"}
_DIA_ZERO = date(1858, 11, 17).toordinal()
sqlite3.register_converter("DIA_FB", lambda b: date.fromisoformat(b.decode()) if b else None)  # o Firebird entrega data, não texto
sqlite3.register_converter("QUANDO_FB", lambda b: datetime.fromisoformat(b.decode()) if b else None)
PEDACO = 1 << 20
IGNORAR = re.compile("NF|DF_|MDF|CTE")  # documentos fiscais: o importador não usa e ocupam muito


class _Fonte:
    """Lê aos pedaços: o backup inteiro não cabe na memória de um celular."""

    def __init__(self, arq, total: int):
        self.arq, self.total, self.lido = arq, total, 0
        self.b, self.p = b"", 0
        self.marca, self.passou = None, []  # quem regrava o arquivo (fbk_volta) pede de volta os bytes que acabou de ler

    def marcar(self) -> None:
        self.marca, self.passou = self.p, []

    def desde_a_marca(self) -> bytes:
        self.passou.append(self.b[self.marca:self.p])
        v = b"".join(self.passou)
        self.marca = None
        return v

    def _encher(self, n: int) -> None:
        falta = [self.b[self.p:]]
        tem = len(falta[0])
        while tem < n:
            novo = self.arq.read(max(PEDACO, n - tem))
            if not novo:
                break
            falta.append(novo)
            tem += len(novo)
            self.lido += len(novo)
        if self.marca is not None:
            self.passou.append(self.b[self.marca:self.p])
            self.marca = 0
        self.b, self.p = b"".join(falta), 0  # mesmo no fim do arquivo: o que foi lido não se perde
        if tem < n:
            raise ErroFirebird("o backup está incompleto (o arquivo foi cortado)")

    def byte(self) -> int:
        if self.p >= len(self.b):
            self._encher(1)
        v = self.b[self.p]
        self.p += 1
        return v

    def bloco(self, n: int) -> bytes:
        if self.p + n > len(self.b):
            self._encher(n)
        v = self.b[self.p:self.p + n]
        self.p += n
        return v

    def curto(self) -> bytes:
        return self.bloco(self.byte())

    def numero(self) -> int:
        return int.from_bytes(self.curto(), "little", signed=True)

    def comprimido(self, n: int) -> bytes:
        """Repetições vêm como (-vezes, byte); o resto, como (quantos, bytes)."""
        if self.p + n + n // 100 + 300 > len(self.b):
            with contextlib.suppress(ErroFirebird):  # perto do fim do arquivo sobra menos que isso
                self._encher(n + n // 100 + 300)
        b, p, partes, tem = self.b, self.p, [], 0
        try:
            while tem < n:
                c = b[p]
                if c < 128:
                    partes.append(b[p + 1:p + 1 + c])
                    p += 1 + c
                    tem += c
                else:
                    c = 256 - c
                    partes.append(b[p + 1:p + 2] * c)
                    p += 2
                    tem += c
        except IndexError:
            raise ErroFirebird("o backup está incompleto (o arquivo foi cortado)") from None
        self.p = p
        return b"".join(partes)[:n]


def _decodificador(campos: list[dict], exato: bool = False):
    """Função montada para a tabela: bytes do registro -> tupla de valores (blob fica None e é preenchido depois)."""
    erro = "fb_exato" if exato else "replace"
    nomes = {"dia": _Dias(), "hora": _hora_exata if exato else _hora, "U": struct.unpack_from, "INT": struct.Struct(">i").unpack_from}
    corpo, saida, fmt, alvos = [], [], ">", []

    def fechar():
        nonlocal fmt, alvos
        if alvos or len(fmt) > 1:
            s = struct.Struct(fmt)
            nomes[f"S{len(corpo)}"] = s.unpack_from
            corpo.append(f"{', '.join(alvos)}{',' if alvos else ''}{' = ' if alvos else ''}S{len(corpo)}(b, p)\n    p += {s.size}")
        fmt, alvos = ">", []

    for i, c in enumerate(campos):
        t, tam = c["tipo"], c["tamanho"]
        nomes[f"cod{i}"] = c["codificacao"]
        if c["array"]:
            fmt += "8x"
            saida.append("None")
        elif t == VARIAVEL:
            fmt += "i"
            alvos.append(f"n{i}")
            fechar()
            corpo.append(f"v{i} = b[p:p + n{i}].decode(cod{i}, '{erro}'); p += (n{i} + 3) & -4")
            saida.append(f"v{i}")
        elif t == TEXTO:
            fmt += f"{tam}s{-tam % 4}x"
            alvos.append(f"v{i}")
            saida.append(f"v{i}.decode(cod{i}, '{erro}')")
        elif t == QUANDO:
            fmt += "iI"
            alvos += [f"v{i}", f"h{i}"]
            saida.append(f"dia[v{i}] + 'T' + hora(h{i})")
        elif t in _FIXOS:
            fmt += _FIXOS[t]
            if "x" in _FIXOS[t]:
                saida.append("None")
            else:
                alvos.append(f"v{i}")
                escala = c["escala"]
                saida.append(f"dia[v{i}]" if t == DATA else f"hora(v{i})" if t == HORA else
                             f"v{i} / {10 ** -escala}" if escala < 0 and t in (CURTO, INTEIRO, INT64) else f"v{i}")
        else:
            raise ErroFirebird(f"tipo de campo desconhecido no backup: {t}")
    fechar()
    nulos = ", ".join(f"z{i}" for i in range(len(campos)))
    nomes["NULOS"] = struct.Struct(f">{len(campos)}i").unpack_from
    linha = ", ".join(f"None if z{i} else {s}" for i, s in enumerate(saida))
    fonte = "def le(b):\n    p = 0\n    " + "\n    ".join(corpo) + f"\n    {nulos}, = NULOS(b, p)\n    return [{linha}]\n"
    exec(fonte, nomes)  # noqa: S102 - código montado aqui, só com os tipos das colunas
    return nomes["le"]


class _Dias(dict):
    def __missing__(self, n):
        try:
            self[n] = d = date.fromordinal(n + _DIA_ZERO).isoformat()
        except (ValueError, OverflowError):
            d = ""
        return d


def _hora(n: int) -> str:
    s = n // 10000
    return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}"


def _hora_exata(n: int) -> str:
    return _hora(n) + (f".{n % 10000:04}00" if n % 10000 else "")


def _byte_solto(e: UnicodeError):
    """Os 5 bytes que a tabela do Windows não define: vão e voltam sem virar "?"."""
    if isinstance(e, UnicodeDecodeError):
        return "".join(map(chr, e.object[e.start:e.end])), e.end
    return bytes(ord(c) if ord(c) < 256 else 63 for c in e.object[e.start:e.end]), e.end


codecs.register_error("fb_exato", _byte_solto)


def _codificacao(conjunto: int) -> str:
    return "utf-8" if conjunto in (3, 4) else "cp1252"


def _pular_array(f: _Fonte) -> None:
    while (a := f.byte()) != 7:
        if not a:
            raise ErroFirebird("backup em formato não reconhecido (vetor)")
        f.curto()
    n = int.from_bytes(f.bloco(4), "little")
    if n:
        if f.byte() != 18:
            raise ErroFirebird("backup em formato não reconhecido (vetor)")
        f.bloco(int.from_bytes(f.bloco(4), "little"))


def _blob(f: _Fonte) -> tuple[int, bytes]:
    campo = segmentos = 0
    while (a := f.byte()) != 7:
        v = f.numero()
        if a == 3:
            campo = v
        elif a == 5:
            segmentos = v
    return campo, b"".join(f.bloco(int.from_bytes(f.bloco(2), "little")) for _ in range(segmentos))


def _atributos(f: _Fonte, tipo: int, todos: list | None = None) -> dict[int, bytes]:
    compridos, d = COMPRIDOS.get(tipo, ()), {}
    while a := f.byte():
        if (tipo, a) in TEXTO_16:
            d[a] = f.bloco(int.from_bytes(f.bloco(2), "little"))
        else:
            v = f.curto()
            d[a] = f.bloco(int.from_bytes(v, "little")) if a in compridos else v
        if todos is not None:
            todos.append((a, d[a]))
    return d


def _campo(d: dict[int, bytes]) -> dict:
    n = lambda a, padrao=0: int.from_bytes(d[a], "little", signed=True) if a in d else padrao  # noqa: E731
    return {"nome": d[1].decode("ascii").strip(), "tipo": n(8), "subtipo": n(9), "tamanho": n(10), "escala": n(11), "numero": n(22),
            "calculado": bool(n(23)), "array": 29 in d and n(29) > 0, "codificacao": _codificacao(n(42)),
            "origem": d.get(2, b"").strip()}


def carregar(arq, total: int, con: sqlite3.Connection, progresso=lambda _t: None, estrutura=None) -> dict[str, int]:
    """Lê o .fbk do arquivo aberto `arq` para o SQLite `con`. Devolve linhas por tabela.
    `estrutura` (fbk_volta.Estrutura): quem vai gravar de volta precisa de tudo, também das regras entre as tabelas."""
    f, relacoes, formulas, atual, contagem, avisado = _Fonte(arq, total), {}, {}, None, {}, 0
    if f.byte() != R_BURP:
        raise ErroFirebird("este arquivo não é um backup do Firebird")
    cab = _atributos(f, R_BURP)
    if 5 not in cab or 4 not in cab:
        raise ErroFirebird("backup do Firebird em formato que ainda não sei ler sem o Firebird instalado")
    con.execute('CREATE TABLE RDB$RELATIONS (RDB$RELATION_NAME TEXT)')
    con.execute('CREATE TABLE RDB$RELATION_FIELDS (RDB$RELATION_NAME TEXT, RDB$FIELD_NAME TEXT, RDB$FIELD_SOURCE TEXT)')
    while (tipo := f.byte()) != R_FIM:
        if tipo in SEM_ATRIBUTOS:
            if tipo == R_FIM_RELACAO and atual:  # fim da descrição de uma tabela
                (estrutura.criar if estrutura else _criar)(con, relacoes[atual])
                atual = None
        elif tipo == R_DADOS_DE:
            nome = _atributos(f, 3)[1].decode("ascii").strip()
            contagem[nome] = _dados(f, con, relacoes[nome], estrutura is not None or not IGNORAR.match(nome), estrutura)
            pct = f.lido * 100 // max(total, 1)
            if pct >= avisado + 5:
                avisado = pct
                progresso(f"Lendo o backup… {min(pct, 100)}%")
        else:
            d = _atributos(f, tipo)
            if estrutura:
                estrutura.anotar(tipo, d, atual)
            if tipo == R_RELACAO:
                atual = d[1].decode("ascii").strip()
                relacoes[atual] = {"nome": atual, "campos": []}
            elif tipo == R_CAMPO_GLOBAL:
                formulas[d[1].strip()] = (d.get(37) or d.get(19) or b"").replace(b"\0", b"").decode("cp1252")
            elif tipo == R_CAMPO:
                relacoes[atual]["campos"].append(_campo(d))
    _calculados(con, relacoes, formulas)
    con.commit()
    return contagem


def _traduzir_formula(texto: str) -> str:
    """As fórmulas vêm escritas no próprio backup; aqui só se troca o que o SQLite escreve de outro jeito."""
    texto = re.sub(r"SELECT\s+SP\.RValue\s+FROM\s+SP_Round\s*\(", "arredondar(", texto, flags=re.I)
    texto = re.sub(r"\)\s*AS\s+SP\s*\)", "))", texto, flags=re.I)
    return re.sub(r"\bROWS\s+(\d+)", r"LIMIT \1", texto, flags=re.I)


def _arredondar(v, casas):
    return None if v is None else centavos(v * 10 ** (casas - 2)) / 10 ** casas  # a mesma regra do original: meio vai para o par


def _calculados(con, relacoes: dict, formulas: dict[bytes, str]) -> None:
    """Campos calculados (total da venda, telefone principal...): cada tabela vira uma consulta com o campo a mais.
    Um campo pode usar outro, até de outra tabela: tenta de novo enquanto alguma rodada resolver mais algum."""
    con.create_function("arredondar", 2, _arredondar, deterministic=True)
    tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    faltam: dict[str, list] = {}
    for r in relacoes.values():
        campos = [(c["nome"], _traduzir_formula(formulas.get(c["origem"], ""))) for c in r["campos"] if c["calculado"]]
        if r["nome"] in tabelas and (campos := [x for x in campos if x[1].strip()]):
            faltam[r["nome"]] = campos
    vistas: dict[str, str] = {}
    andou = True
    while faltam and andou:
        andou = False
        for nome, campos in list(faltam.items()):
            fonte = vistas.get(nome) or f'"{nome}"'
            prontos = []
            for campo, formula in campos:
                with contextlib.suppress(sqlite3.Error):  # usa um campo que ainda não existe: fica para a próxima rodada
                    con.execute(f'SELECT {formula} FROM {fonte} AS "{nome}" LIMIT 0')
                    prontos.append((campo, formula))
            if not prontos:
                continue
            andou = True
            if nome in vistas:
                con.execute(f'DROP VIEW "{nome}"')
            else:
                con.execute(f'ALTER TABLE "{nome}" RENAME TO "{nome}_GRAVADA"')
                fonte = f'"{nome}_GRAVADA"'
            # os da mesma rodada entram juntos: uma consulta dentro da outra por campo passa do limite do SQLite do navegador
            novo = f'SELECT "{nome}".*, {", ".join(f"{f} AS {chr(34)}{c}{chr(34)}" for c, f in prontos)} FROM {fonte} AS "{nome}"'
            con.execute(f'CREATE VIEW "{nome}" AS {novo}')
            vistas[nome] = f"({novo})"
            faltam[nome] = [x for x in campos if x not in prontos]
            if not faltam[nome]:
                del faltam[nome]


def _criar(con, relacao: dict) -> None:
    nome, campos = relacao["nome"], [c for c in relacao["campos"] if not c["calculado"]]
    con.execute("INSERT INTO RDB$RELATIONS VALUES (?)", (nome,))
    con.executemany("INSERT INTO RDB$RELATION_FIELDS VALUES (?, ?, NULL)", [(nome, c["nome"]) for c in relacao["campos"]])
    if not campos:
        return
    colunas = [f'"{c["nome"]}" {"REAL" if c["escala"] < 0 else _AFINIDADE.get(c["tipo"], "TEXT")}' for c in campos]
    con.execute(f'CREATE TABLE "{nome}" ({", ".join(colunas)})')


def _dados(f: _Fonte, con, relacao: dict, guardar: bool, estrutura=None) -> int:
    campos = [c for c in relacao["campos"] if not c["calculado"]]
    le = _decodificador(campos, estrutura is not None) if guardar and campos else None
    blobs = {c["numero"]: (i, c["codificacao"] if c["subtipo"] == 1 else None) for i, c in enumerate(campos) if c["tipo"] == BLOB}
    sql = f'INSERT INTO "{relacao["nome"]}" ({", ".join(chr(34) + c["nome"] + chr(34) for c in campos)}) VALUES ({",".join("?" * len(campos))})'
    gravar = estrutura.gravar if estrutura else lambda con, sql, _r, lote: con.executemany(sql, lote)
    n, lote, tipo = 0, [], f.byte()
    while tipo != R_FIM_RELACAO:
        if tipo == R_INDICE:  # os índices da tabela vêm depois das linhas
            _atributos(f, tipo, segmentos := [])
            if estrutura:
                estrutura.indice(relacao["nome"], segmentos)
            tipo = f.byte()
            continue
        if tipo != R_DADO or f.byte() != 1:
            raise ErroFirebird(f"backup em formato não reconhecido (dados de {relacao['nome']})")
        f.curto()
        if f.byte() != 17:
            raise ErroFirebird("backup do Firebird em formato que ainda não sei ler sem o Firebird instalado")
        tamanho = f.numero() & 0xFFFF
        f.byte()
        bruto = f.comprimido(tamanho)
        linha = le(bruto) if le else None
        tipo = f.byte()
        while tipo in (R_BLOB, R_ARRAY):
            if tipo == R_BLOB:
                campo, conteudo = _blob(f)
                if linha:
                    i, cod = blobs[campo]
                    linha[i] = conteudo.decode(cod, "fb_exato" if estrutura else "replace") if cod else conteudo
            else:
                _pular_array(f)
            tipo = f.byte()
        n += 1
        if linha:
            lote.append(linha)
            if len(lote) >= 5000:
                gravar(con, sql, relacao, lote)
                lote.clear()
    if lote:
        gravar(con, sql, relacao, lote)
    if n > 50 and guardar and not estrutura:
        for c in campos:
            if c["nome"] == "ID" or c["nome"].endswith("_ID"):  # as consultas ligam as tabelas por aqui
                con.execute(f'CREATE INDEX "I_{relacao["nome"]}_{c["nome"]}" ON "{relacao["nome"]}" ("{c["nome"]}")')
    return n


class Banco:
    """As tabelas do backup, com a mesma cara da conexão do Firebird que o importador usa."""

    def __init__(self, con: sqlite3.Connection, contagem: dict[str, int]):
        self.con, self.contagem = con, contagem

    def cursor(self):
        return _Cursor(self.con)

    def close(self) -> None:
        self.con.close()

    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class _Cursor:
    def __init__(self, con):
        self.cur = con.cursor()

    def execute(self, sql: str, params=()):
        self.cur.execute(_traduzir(sql), tuple(params or ()))
        return self

    def __getattr__(self, nome):
        return getattr(self.cur, nome)

    def __iter__(self):
        return iter(self.cur)


def _traduzir(sql: str) -> str:
    sql = re.sub(r"\bSTARTING WITH \?", "LIKE ? || '%'", sql)
    if m := re.match(r"\s*SELECT FIRST (\d+) ", sql):
        sql = "SELECT " + sql[m.end():] + f" LIMIT {m[1]}"
    return sql


def abrir(arquivo: str | Path, temporario: str | Path = ":memory:", progresso=lambda _t: None) -> Banco:
    """Abre um .fbk, ou o .bkp do Tecnobyte (um zip com o .fbk dentro)."""
    con = sqlite3.connect(temporario, detect_types=sqlite3.PARSE_DECLTYPES)
    con.executescript("PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF; PRAGMA temp_store = MEMORY;")
    try:
        if zipfile.is_zipfile(arquivo):
            with zipfile.ZipFile(arquivo) as z:
                dentro = next((i for i in z.infolist() if i.filename.lower().endswith(EXTENSOES_BACKUP)), None)
                if dentro is None:
                    raise ErroFirebird("este arquivo não tem um backup do Tecnobyte dentro")
                with z.open(dentro) as arq:
                    return Banco(con, carregar(arq, dentro.file_size, con, progresso))
        with open(arquivo, "rb") as arq:
            return Banco(con, carregar(arq, Path(arquivo).stat().st_size, con, progresso))
    except (struct.error, LookupError, ValueError, TypeError, ArithmeticError, MemoryError, zipfile.BadZipFile, zlib.error, EOFError, sqlite3.Error) as e:
        if isinstance(e, ErroFirebird):
            raise
        con.close()
        raise ErroFirebird(f"não consegui ler este backup: ele está estragado ou incompleto ({type(e).__name__})") from e
    except BaseException:
        con.close()
        raise
