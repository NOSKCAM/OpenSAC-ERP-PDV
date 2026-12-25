"""A volta para o Tecnobyte sem Firebird: para o navegador (modo sozinho), onde não dá para instalar nada.

O backup guardado na importação (o modelo) é aberto num SQLite que se comporta como o banco do original: mesmos valores padrão,
campos obrigatórios, ligações entre tabelas, códigos únicos e o único gatilho que mexe em outra tabela (o do ajuste de estoque).
A exportação de sempre (exportar_sac) grava nele, e no fim o arquivo do modelo é copiado byte a byte, trocando só as linhas
mexidas. O que o OpenSAC não usa volta exatamente como veio. No computador continua valendo o caminho oficial (gbak)."""
from __future__ import annotations

import contextlib
import itertools
import re
import sqlite3
import struct
import unicodedata
import zipfile
import zlib
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from opensac_vault import fbk_puro as fbk
from opensac_vault.firebird import EXTENSOES_BACKUP, ErroFirebird

R_GATILHO, R_GERADOR, R_RESTRICAO, R_LIGACAO = 13, 26, 31, 32
PT_BR = (21, 16)  # nesta ordenação o original não liga para maiúscula nem acento
_TEXTOS = (fbk.TEXTO, fbk.VARIAVEL)
AJUSTE = "TG_AJUSTEESTOQUE_B"


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.rstrip(" ")) if not unicodedata.combining(c)).casefold()


def _comparar(a: str, b: str) -> int:
    a, b = _sem_acento(a), _sem_acento(b)
    return (a > b) - (a < b)


def _num(d: dict, a: int, padrao: int = 0) -> int:
    return int.from_bytes(d[a], "little", signed=True) if a in d else padrao


def _nome(b: bytes) -> str:
    return b.replace(b"\0", b"").decode("ascii").strip()


class Estrutura:
    """O que o backup diz sobre o banco além das linhas."""

    def __init__(self):
        self.globais, self.relacoes, self.indices = {}, {}, {}
        self.consultas: dict[str, str] = {}
        self.restricoes, self.apagar, self.geradores, self.gatilhos = {}, {}, {}, []

    def anotar(self, tipo: int, d: dict, relacao: str | None) -> None:
        if tipo == fbk.R_CAMPO_GLOBAL:
            self.globais[_nome(d[1])] = d
        elif tipo == fbk.R_CAMPO:
            g = self.globais.get(_nome(d.get(2, b"")), {})
            padrao = (d.get(39) or g.get(39) or b"").replace(b"\0", b"").decode("cp1252").strip()
            self.relacoes.setdefault(relacao, {})[_nome(d[1])] = {
                "obrigatorio": bool(_num(d, 38) or _num(g, 38)), "padrao": re.sub(r"^(DEFAULT\b|=)\s*", "", padrao, flags=re.I),
                "posicao": _num(d, 13), "letras": _num(g, 41), "pt_br": (_num(g, 42), _num(d, 43, _num(g, 43))) == PT_BR}
        elif tipo == fbk.R_RELACAO:
            fonte = next((v for a, v in d.items() if a != 1 and v.lstrip().upper().startswith(b"SELECT")), None)
            if fonte:
                self.consultas[_nome(d[1])] = fbk._traduzir_formula(fonte.replace(b"\0", b"").decode("cp1252"))
        elif tipo == R_GERADOR:
            self.geradores[_nome(d[1])] = int.from_bytes(d.get(3) or d.get(2) or b"", "little", signed=True)
        elif tipo == R_GATILHO:
            self.gatilhos.append((_nome(d[4]), _nome(d.get(5, b"")), _num(d, 1), _num(d, 8)))
        elif tipo == R_RESTRICAO and 6 in d:
            self.restricoes[_nome(d[6])] = _nome(d[1])
        elif tipo == R_LIGACAO:
            self.apagar[_nome(d[1])] = _nome(d.get(5, b"RESTRICT"))

    def indice(self, relacao: str, atributos: list) -> None:
        d = dict(atributos)
        self.indices[_nome(d[1])] = {"tabela": relacao, "colunas": [_nome(v) for a, v in atributos if a == 5], "unico": bool(_num(d, 4)),
                                     "ativo": not _num(d, 3), "pai": _nome(d[8]) if 8 in d else None}

    def gravar(self, con, sql: str, _relacao: dict, lote: list) -> None:
        con.executemany(sql, lote)

    def criar(self, con, relacao: dict) -> None:
        nome, campos = relacao["nome"], [c for c in relacao["campos"] if not c["calculado"]]
        con.execute("INSERT INTO RDB$RELATIONS VALUES (?)", (nome,))
        extra = self.relacoes.get(nome, {})
        for c in relacao["campos"]:
            con.execute("INSERT INTO RDB$RELATION_FIELDS VALUES (?, ?, ?)", (nome, c["nome"], f"{nome}.{c['nome']}"))
            con.execute("INSERT INTO RDB$FIELDS VALUES (?, ?)", (f"{nome}.{c['nome']}", extra[c["nome"]]["letras"] or None))
        if not campos:
            return
        colunas = []
        for c in campos:
            e = extra[c["nome"]]
            c["letras"] = e["letras"]
            tipo = "REAL" if c["escala"] < 0 else fbk._AFINIDADE.get(c["tipo"], "TEXT")
            colunas.append(f'"{c["nome"]}" {tipo}' + (" COLLATE PT_BR" if e["pt_br"] else "")
                           + (f" DEFAULT ({e['padrao']})" if e["padrao"] else "")
                           + (" NOT NULL" if e["obrigatorio"] and c["nome"] != "ID" else ""))  # o ID vazio ganha número logo depois
        con.execute(f'CREATE TABLE "{nome}" ({", ".join(colunas)})')


class Modelo(fbk.Banco):
    """O backup aberto para gravar, com as regras do original."""

    def __init__(self, arquivo, temporario=":memory:", progresso=lambda _t: None):
        self.arquivo, self.est, self.relacoes = Path(arquivo), Estrutura(), {}
        con = sqlite3.connect(temporario, detect_types=sqlite3.PARSE_DECLTYPES, isolation_level=None)
        con.executescript("PRAGMA journal_mode = MEMORY; PRAGMA synchronous = OFF; PRAGMA temp_store = MEMORY; BEGIN;")
        con.create_collation("PT_BR", _comparar)
        con.create_function("proximo", 1, self._proximo)
        try:
            criar = self.est.criar

            def guardar(c, relacao):
                self.relacoes[relacao["nome"]] = relacao
                criar(c, relacao)
            self.est.criar = guardar
            con.executescript('CREATE TABLE RDB$FIELDS (RDB$FIELD_NAME TEXT, RDB$CHARACTER_LENGTH INTEGER);'
                              'CREATE TABLE RDB$DATABASE (HOJE DIA_FB); CREATE TABLE _MEXIDAS (TABELA TEXT, LINHA INTEGER, PRIMARY KEY (TABELA, LINHA)) WITHOUT ROWID;')
            con.execute("INSERT INTO RDB$DATABASE VALUES (?)", (date.today().isoformat(),))
            with self._abrir() as (arq, tamanho):
                super().__init__(con, fbk.carregar(arq, tamanho, con, progresso, self.est))
            if con.in_transaction:
                con.execute("COMMIT")
            con.execute("BEGIN")
            self._regras()
        except (struct.error, KeyError, IndexError, UnicodeDecodeError, zipfile.BadZipFile, zlib.error, EOFError) as e:
            con.close()
            raise ErroFirebird(f"não consegui ler o backup guardado do Tecnobyte: ele está estragado ou incompleto ({type(e).__name__})") from e
        except BaseException:
            con.close()
            raise

    @contextlib.contextmanager
    def _abrir(self):
        with contextlib.ExitStack() as pilha:
            if zipfile.is_zipfile(self.arquivo):
                z = pilha.enter_context(zipfile.ZipFile(self.arquivo))
                dentro = next((i for i in z.infolist() if i.filename.lower().endswith(EXTENSOES_BACKUP)), None)
                if dentro is None:
                    raise ErroFirebird("o arquivo guardado não tem um backup do Tecnobyte dentro")
                yield pilha.enter_context(z.open(dentro)), dentro.file_size
            else:
                yield pilha.enter_context(open(self.arquivo, "rb")), self.arquivo.stat().st_size

    def _proximo(self, gerador: str) -> int:
        self.est.geradores[gerador] += 1
        return self.est.geradores[gerador]

    def tabela(self, nome: str) -> str:
        """Tabela com campo calculado virou consulta: a gravação é na de baixo."""
        return f"{nome}_GRAVADA" if self.con.execute("SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = ?", (nome,)).fetchone() else nome

    def _regras(self) -> None:
        con, est = self.con, self.est
        for nome, fonte in est.consultas.items():
            con.execute(f'DROP TABLE IF EXISTS "{nome}"')
            con.execute(f'CREATE VIEW "{nome}" ({", ".join(sorted(est.relacoes[nome], key=lambda c: est.relacoes[nome][c]["posicao"]))}) AS {fonte}')
        reais = {n: self.tabela(n) for n in est.relacoes if n not in est.consultas and con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (n,)).fetchone()}
        passos = []
        for nome, i in est.indices.items():
            if not i["ativo"] or not i["colunas"] or i["tabela"] not in reais:
                continue
            cols = ", ".join(f'"{c}"' for c in i["colunas"])
            passos.append(f'CREATE {"UNIQUE" if i["unico"] else ""} INDEX "X_{nome}" ON "{reais[i["tabela"]]}" ({cols})')
            if i["pai"]:
                pai = est.indices[i["pai"]]
                self._ligacao(passos, nome, reais[i["tabela"]], i["colunas"], reais[pai["tabela"]], pai["colunas"], est.apagar.get(est.restricoes.get(nome, ""), "RESTRICT"))
        for nome, real in reais.items():
            ajustes, quando = [], []
            for c in (c for c in self.relacoes[nome]["campos"] if not c["calculado"]):
                q = f'"{c["nome"]}"'
                if c["tipo"] in (fbk.CURTO, fbk.INTEIRO, fbk.INT64):  # guarda com as casas do campo, como o banco do original
                    ajustes.append(f"{q} = ROUND({q}, {-c['escala']})")
                    quando.append(f"NEW.{q} <> ROUND(NEW.{q}, {-c['escala']})")
                elif c["tipo"] == fbk.DATA:
                    ajustes.append(f"{q} = SUBSTR({q}, 1, 10)")
                    quando.append(f"LENGTH(NEW.{q}) > 10")
            for ev in ("INSERT", "UPDATE"):
                corpo = f"INSERT OR IGNORE INTO _MEXIDAS VALUES ('{nome}', NEW.rowid);"
                if ev == "INSERT" and f"SQ_{nome}_ID" in est.geradores and "ID" in est.relacoes[nome]:
                    corpo += f" UPDATE \"{real}\" SET ID = proximo('SQ_{nome}_ID') WHERE rowid = NEW.rowid AND ID IS NULL;"
                passos.append(f'CREATE TRIGGER "M{ev[0]}_{nome}" AFTER {ev} ON "{real}" BEGIN {corpo} END')
                if ajustes:
                    passos.append(f'CREATE TRIGGER "A{ev[0]}_{nome}" AFTER {ev} ON "{real}" WHEN {" OR ".join(quando)} '
                                  f'BEGIN UPDATE "{real}" SET {", ".join(ajustes)} WHERE rowid = NEW.rowid; END')
            passos.append(f'CREATE TRIGGER "MD_{nome}" AFTER DELETE ON "{real}" BEGIN INSERT OR IGNORE INTO _MEXIDAS VALUES (\'{nome}\', OLD.rowid); END')
        if any(g[0] == AJUSTE for g in est.gatilhos):
            de, prod = reais["AJUSTEESTOQUE"], reais["PRODUTO"]
            tira, poe = (f'UPDATE "{prod}" SET ESTOQUE = ESTOQUE {s} {v}.QTD WHERE ID = {v}.PRODUTO_ID;' for s, v in (("-", "OLD"), ("+", "NEW")))
            for ev, corpo in (("INSERT", poe), ("DELETE", tira), ("UPDATE", tira + poe)):
                passos.append(f'CREATE TRIGGER "E{ev[0]}_AJUSTE" AFTER {ev} ON "{de}" BEGIN {corpo} END')
        for p in passos:
            con.execute(p)

    @staticmethod
    def _ligacao(passos: list, nome: str, filha: str, cols: list, pai: str, chaves: list, regra: str) -> None:
        novo = " AND ".join(f'NEW."{c}" IS NOT NULL' for c in cols)
        existe = " AND ".join(f'"{k}" = NEW."{c}"' for c, k in zip(cols, chaves, strict=True))
        for ev in ("INSERT", f"UPDATE OF {', '.join(cols)}"):
            passos.append(f'CREATE TRIGGER "F{ev[0]}_{nome}" BEFORE {ev} ON "{filha}" WHEN {novo} AND NOT EXISTS (SELECT 1 FROM "{pai}" WHERE {existe}) '
                          f"BEGIN SELECT RAISE(ABORT, 'ligação sem dono: {nome}'); END")
        dela = " AND ".join(f'"{c}" = OLD."{k}"' for c, k in zip(cols, chaves, strict=True))
        if regra == "CASCADE":
            passos.append(f'CREATE TRIGGER "D_{nome}" AFTER DELETE ON "{pai}" BEGIN DELETE FROM "{filha}" WHERE {dela}; END')
        elif regra == "SET NULL":
            passos.append(f'CREATE TRIGGER "D_{nome}" AFTER DELETE ON "{pai}" BEGIN UPDATE "{filha}" SET {", ".join(f"{chr(34)}{c}{chr(34)} = NULL" for c in cols)} WHERE {dela}; END')
        else:
            passos.append(f'CREATE TRIGGER "D_{nome}" BEFORE DELETE ON "{pai}" WHEN EXISTS (SELECT 1 FROM "{filha}" WHERE {dela}) '
                          f"BEGIN SELECT RAISE(ABORT, 'registro em uso: {nome}'); END")

    # ---------- a cara de conexão do Firebird que a exportação usa ----------
    def cursor(self):
        return _Cursor(self)

    def savepoint(self, nome: str) -> None:
        self.con.execute(f"SAVEPOINT {nome}")

    def rollback(self, savepoint: str | None = None) -> None:
        self.con.execute(f"ROLLBACK TO {savepoint}" if savepoint else "ROLLBACK")

    def commit(self) -> None:
        self.con.execute("COMMIT")
        self.con.execute("BEGIN")

    # ---------- gravar ----------
    def _conferir_gatilhos(self, tabelas: set[str]) -> None:
        """Banco com gatilho que não conheço numa tabela mexida: não invento, o computador resolve com o Firebird."""
        for nome, tabela, tipo, sistema in self.est.gatilhos:
            conhecido = nome.startswith("TG_AUTOINC$") or nome == AJUSTE or (sistema == 4 and tipo == 6)
            if tabela in tabelas and not conhecido:
                raise ErroFirebird(f"este banco do Tecnobyte tem uma regra que o navegador não conhece ({nome}). "
                                   "Abra a cópia no OpenSAC do computador e exporte por lá.")

    def gravar(self, destino, progresso=lambda _t: None) -> int:
        """Escreve o .bkp: o modelo com as linhas mexidas no lugar. Devolve quantas linhas mudaram."""
        mexidas: dict[str, set[int]] = {}
        for t, n in self.con.execute("SELECT TABELA, LINHA FROM _MEXIDAS"):
            mexidas.setdefault(t, set()).add(n)
        self._conferir_gatilhos(set(mexidas))
        contagem: dict[str, int] = {}
        with self._abrir() as (arq, tamanho), zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z, \
                z.open("copia.fbk", "w", force_zip64=True) as para:
            f, avisado = fbk._Fonte(arq, tamanho), 0
            f.marcar()
            f.byte()
            fbk._atributos(f, fbk.R_BURP)
            para.write(f.desde_a_marca())
            while True:
                f.marcar()
                tipo = f.byte()
                if tipo == fbk.R_FIM:
                    para.write(f.desde_a_marca())
                    while resto := (f.b[f.p:] or f.arq.read(fbk.PEDACO)):  # o enchimento do fim do arquivo
                        para.write(resto)
                        f.p = len(f.b)
                    break
                if tipo in fbk.SEM_ATRIBUTOS:
                    para.write(f.desde_a_marca())
                    continue
                atributos: list = []
                d = fbk._atributos(f, tipo, atributos)
                bruto = f.desde_a_marca()
                if tipo == R_GERADOR:
                    antigo = b"\x03\x08" + (d.get(3) or b"")
                    novo = b"\x03\x08" + self.est.geradores[_nome(d[1])].to_bytes(8, "little", signed=True)
                    if len(antigo) != 10 or bruto.count(antigo) != 1:
                        raise ErroFirebird("não reconheci a numeração no backup guardado")
                    bruto = bruto.replace(antigo, novo)
                para.write(bruto)
                if tipo == fbk.R_DADOS_DE:
                    nome = _nome(d[1])
                    contagem[nome] = self._linhas(f, para, nome, mexidas.get(nome, set()))
                    pct = f.lido * 100 // max(tamanho, 1)
                    if pct >= avisado + 5:
                        avisado = pct
                        progresso(f"Gravando o backup… {min(pct, 100)}%")
        self._conferir(destino, contagem, progresso)
        return sum(map(len, mexidas.values()))

    def _linhas(self, f, para, nome: str, mexidas: set[int]) -> int:
        cod = _Codificador(self, nome) if mexidas else None
        n = gravadas = 0
        while True:
            f.marcar()
            tipo = f.byte()
            if tipo == fbk.R_INDICE:  # as descrições dos índices ficam no meio das linhas: passam como estão
                fbk._atributos(f, tipo)
                para.write(f.desde_a_marca())
                continue
            if tipo != fbk.R_DADO:
                break
            n += 1
            f.byte()
            f.curto()
            f.byte()
            tamanho = f.numero() & 0xFFFF
            f.byte()
            f.comprimido(tamanho)
            while f.b[f.p:f.p + 1] in (b"\x07", b"\x17") or f.p >= len(f.b):
                if f.p >= len(f.b):
                    f._encher(1)
                    continue
                if f.byte() == fbk.R_BLOB:
                    fbk._blob(f)
                else:
                    fbk._pular_array(f)
            bruto = f.desde_a_marca()
            if n in mexidas:
                bruto = cod.linha(n)
            if bruto:
                para.write(bruto)
                gravadas += 1
        for r in sorted(x for x in mexidas if x > n):
            if bruto := cod.linha(r):
                para.write(bruto)
                gravadas += 1
        para.write(f.desde_a_marca())
        if tipo != fbk.R_FIM_RELACAO:
            raise ErroFirebird(f"backup em formato não reconhecido (dados de {nome})")
        return gravadas

    def _conferir(self, destino, contagem: dict[str, int], progresso) -> None:
        """Relê o arquivo pronto do começo ao fim e compara linha por linha das tabelas com o que era para estar nele."""
        progresso("Conferindo o backup…")
        for t, n in contagem.items():
            if t not in self.est.consultas and self.con.execute(f'SELECT COUNT(*) FROM "{self.tabela(t)}"').fetchone()[0] != n:
                raise ErroFirebird(f"o backup não passou na conferência ({t})")
        with zipfile.ZipFile(destino) as z, z.open("copia.fbk") as arq, contextlib.closing(sqlite3.connect(":memory:")) as con:
            conferidor = _Conferidor(self)
            fbk.carregar(arq, z.getinfo("copia.fbk").file_size, con, estrutura=conferidor)
            if conferidor.geradores != self.est.geradores:
                raise ErroFirebird("o backup não passou na conferência (numeração)")


class _Conferidor(Estrutura):
    """Durante a releitura, compara cada linha do arquivo com a do banco em vez de guardar."""

    def __init__(self, modelo: Modelo):
        super().__init__()
        self.modelo, self.abertos = modelo, {}

    def criar(self, con, relacao: dict) -> None: ...

    def gravar(self, con, sql: str, relacao: dict, lote: list) -> None:
        nome = relacao["nome"]
        if nome not in self.abertos:
            campos = ", ".join(_sem_conversor(c) for c in relacao["campos"] if not c["calculado"])
            self.abertos[nome] = sqlite3.Connection.cursor(self.modelo.con).execute(f'SELECT {campos} FROM "{self.modelo.tabela(nome)}" ORDER BY rowid')
        for linha, certa in itertools.zip_longest(lote, self.abertos[nome].fetchmany(len(lote)), fillvalue=()):
            if tuple(linha) != certa and (len(linha) != len(certa) or not all(map(_igual, linha, certa))):
                raise ErroFirebird(f"o backup não passou na conferência ({nome})")


def _sem_conversor(c: dict) -> str:
    """Data como o texto que está guardado."""
    return f'"{c["nome"]}"' + (" || ''" if c["tipo"] in (fbk.DATA, fbk.QUANDO) else "")


def _igual(a, b) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return a.rstrip(" ") == b.rstrip(" ")
    return a == b or (isinstance(a, float) and b is not None and abs(a - b) < 1e-6) or (a in (None, b"", "") and b in (None, b"", ""))


class _Codificador:
    """Linha do banco -> bytes do backup."""

    def __init__(self, modelo: Modelo, nome: str):
        self.nome, self.campos = nome, [c for c in modelo.relacoes[nome]["campos"] if not c["calculado"]]
        self.sql = ("SELECT " + ", ".join(map(_sem_conversor, self.campos))
                    + f' FROM "{modelo.tabela(nome)}" WHERE rowid = ?')
        self.con = modelo.con
        p = 0
        for c in self.campos:  # tamanho da linha na memória do gbak
            t = fbk.BLOB if c["array"] else c["tipo"]
            alinhar, tam = {fbk.TEXTO: (1, c["tamanho"]), fbk.VARIAVEL: (2, c["tamanho"] + 2), fbk.CURTO: (2, 2), fbk.INT64: (8, 8),
                            fbk.DUPLO: (8, 8), fbk.QUANDO: (4, 8), fbk.BLOB: (4, 8), fbk.QUAD: (4, 8)}.get(t, (4, 4))
            p = (p + alinhar - 1) // alinhar * alinhar + tam
        self.tamanho = (p + 1) // 2 * 2 + 2 * len(self.campos)

    def linha(self, rowid: int) -> bytes:
        v = self.con.execute(self.sql, (rowid,)).fetchone()
        if v is None:
            return b""
        corpo, blobs = [], []
        for c, x in zip(self.campos, v, strict=True):
            corpo.append(self._valor(c, x, blobs))
        corpo.append(struct.pack(f">{len(v)}i", *(-1 if x is None else 0 for x in v)))
        dados = b"".join(corpo)
        return b"".join([b"\x06\x01\x04", self.tamanho.to_bytes(4, "little"), b"\x11\x04", len(dados).to_bytes(4, "little"), b"\x02", _comprimir(dados), *blobs])

    def _valor(self, c: dict, x, blobs: list) -> bytes:
        t = c["tipo"]
        if t == fbk.BLOB or c["array"]:
            if x is not None:
                if c["array"]:
                    raise ErroFirebird(f"campo que o navegador não sabe gravar: {self.nome}.{c['nome']}")
                blobs.append(_gravar_blob(c["numero"], x.encode(c["codificacao"], "fb_exato") if isinstance(x, str) else bytes(x)))
            return bytes(8)
        if t in _TEXTOS:
            b = b"" if x is None else str(x).encode(c["codificacao"], "fb_exato")
            if t == fbk.TEXTO:
                b = b.ljust(c["tamanho"], b" " if x is not None else b"\0")
            if len(b) > c["tamanho"] or (c["letras"] and x is not None and len(str(x).rstrip(" ")) > c["letras"]):
                raise ErroFirebird(f"texto maior que o campo do original: {self.nome}.{c['nome']}")
            return (struct.pack(">i", len(b)) if t == fbk.VARIAVEL else b"") + b + bytes(-len(b) % 4)
        if x is None:
            return bytes(8 if t in (fbk.INT64, fbk.DUPLO, fbk.QUANDO, fbk.QUAD) else 4)
        if t == fbk.DATA:
            return struct.pack(">i", _dia(x))
        if t == fbk.HORA:
            return struct.pack(">I", _hora(str(x)))
        if t == fbk.QUANDO:
            return struct.pack(">iI", _dia(x), _hora(x[11:]))
        if t in (fbk.FLOAT, fbk.DUPLO):
            return struct.pack(">f" if t == fbk.FLOAT else ">d", x)
        n = int(Decimal(repr(x)).scaleb(-c["escala"]).to_integral_value()) if isinstance(x, float) else int(x) * 10 ** -c["escala"]
        limite = {fbk.CURTO: 15, fbk.INTEIRO: 31, fbk.INT64: 63}[t]
        if not -(1 << limite) <= n < 1 << limite:
            raise ErroFirebird(f"número maior que o campo do original: {self.nome}.{c['nome']}")
        return struct.pack(">q" if t == fbk.INT64 else ">i", n)


def _dia(texto: str) -> int:
    return date.fromisoformat(texto[:10]).toordinal() - fbk._DIA_ZERO


def _hora(texto: str) -> int:
    if not texto:
        return 0
    h = time.fromisoformat(texto)
    return ((h.hour * 60 + h.minute) * 60 + h.second) * 10000 + h.microsecond // 100


def _gravar_blob(campo: int, b: bytes) -> bytes:
    pedacos = [b[i:i + 32000] for i in range(0, len(b), 32000)]
    atributo = lambda a, v: bytes((a, 4)) + v.to_bytes(4, "little")  # noqa: E731
    return b"".join([b"\x07", atributo(3, campo), atributo(6, max(map(len, pedacos), default=0)), atributo(5, len(pedacos)), atributo(4, 0), b"\x07",
                     *(len(p).to_bytes(2, "little") + p for p in pedacos)])


def _comprimir(b: bytes) -> bytes:
    saida, p = [], 0

    def soltos(ate):
        for i in range(p, ate, 127):
            parte = b[i:min(i + 127, ate)]
            saida.append(bytes((len(parte),)) + parte)
    for m in re.finditer(rb"(.)\1{2,}", b, re.S):
        soltos(m.start())
        falta = m.end() - m.start()
        while falta:
            vezes = min(falta, 127)
            saida.append(bytes((256 - vezes,)) + m[1])
            falta -= vezes
        p = m.end()
    soltos(len(b))
    return b"".join(saida)


class _Cursor(fbk._Cursor):
    def __init__(self, modelo: Modelo):
        super().__init__(modelo.con)
        self.modelo = modelo

    def execute(self, sql: str, params=()):
        self.cur.execute(self._gravacao(sql), tuple(map(_parametro, params or ())))
        return self

    def _gravacao(self, sql: str) -> str:
        if m := re.match(r"SET GENERATOR (\w+) TO (-?\d+)$", sql):
            self.modelo.est.geradores[m[1]] = int(m[2])
            return "SELECT 1"
        sql = re.sub(r"\bNEXT VALUE FOR (\w+)", r"proximo('\1')", sql)
        sql = re.sub(r"UPPER\(([\w.]+)\) = UPPER\(CAST\(\? AS VARCHAR\(\d+\)\)\)", r"\1 = ? COLLATE PT_BR", sql)
        if "CURRENT_DATE" in sql:
            sql = "SELECT HOJE FROM RDB$DATABASE" if sql.startswith("SELECT CURRENT_DATE") else sql.replace("CURRENT_DATE", "(SELECT HOJE FROM RDB$DATABASE)")
        if m := re.match(r"UPDATE OR INSERT INTO CONFIG \(NOME, VALOR\) VALUES \(\?, \?\) MATCHING \(NOME\)$", sql):
            return "INSERT INTO CONFIG (NOME, VALOR) VALUES (?, ?) ON CONFLICT (NOME) DO UPDATE SET VALOR = excluded.VALOR"
        if m := re.match(r"(INSERT INTO|UPDATE|DELETE FROM) (\w+)", sql):
            return f'{m[1]} "{self.modelo.tabela(m[2])}"{sql[m.end():]}'
        return fbk._traduzir(sql)


def _parametro(v):
    if isinstance(v, (date, datetime, time)):
        return v.isoformat()
    return float(v) if isinstance(v, Decimal) else v


def exportar(modelo, copia, destino, pasta, progresso=lambda _t: None) -> dict:
    """Gera `destino` (.bkp do Tecnobyte) = modelo + o que o OpenSAC tem de novo.
    `copia` é uma cópia do banco da loja: a exportação anota coisas nela. `pasta`: onde ficam os arquivos de trabalho."""
    from opensac_core import pessoas
    from opensac_core.db import conectar
    from opensac_vault import exportar_sac, importar_sac
    log: list[str] = []
    pasta = Path(pasta)
    with contextlib.ExitStack() as pilha:
        fb = pilha.enter_context(contextlib.closing(Modelo(modelo, str(pasta / "modelo.db"), progresso)))
        progresso("Lendo os cadastros do modelo para comparar…")
        base = pilha.enter_context(contextlib.closing(conectar(str(pasta / "base.db"))))
        importar_sac.importar_aberto(fb, base, vendas=False, progresso=lambda _t: None, so_cadastros=True)
        base.commit()
        con = pilha.enter_context(contextlib.closing(conectar(str(copia))))
        pessoas.importar(con)
        con.commit()
        resumo = exportar_sac._mesclar(fb, con, base, lambda t: progresso(t[:1].upper() + t[1:]), log)
        fb.commit()
        resumo["linhas"] = fb.gravar(destino, progresso)
    return {**resumo, "avisos": log}
