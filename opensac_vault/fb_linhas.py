"""Leitura rápida das linhas do Firebird 2.5: o pacote `_vendor/firebirdsql` decodifica campo a campo e gastava quase todo o
tempo da cópia do Tecnobyte nisso. Aqui cada consulta ganha um decodificador próprio, que lê a linha (ou o bloco) de uma vez.

O que não é comum (protocolo do Firebird 3, conexão compactada, tipos raros) continua com o código do pacote."""
from __future__ import annotations

import struct
import threading
from datetime import date
from decimal import Decimal

_BLOCO = 1 << 18
_DIA_ZERO = date(1858, 11, 17).toordinal()
_FETCH = 2000  # linhas pedidas por vez

TEXTO, VARIAVEL, CURTO, INTEIRO, LONGO, DATA, DUPLO, BLOB, ARRAY = 452, 448, 500, 496, 580, 570, 480, 520, 540
_COMUNS = {CURTO: "i", INTEIRO: "i", LONGO: "q", DATA: "i", DUPLO: "d"}


class _Dias(dict):
    """Número do dia no Firebird -> data. As mesmas datas se repetem em milhares de linhas."""
    def __missing__(self, n):
        self[n] = d = date.fromordinal(n + _DIA_ZERO)
        return d


def _valor(tipo: int, x, bruto: str, nulo: str, nomes: dict, i: int, com_float: bool) -> str:
    """Expressão Python que transforma o que veio da rede no valor da coluna."""
    if tipo in (CURTO, INTEIRO, LONGO):
        if not x.sqlscale:
            v = bruto
        elif com_float:
            v = f"{bruto} / {10 ** -x.sqlscale}" if x.sqlscale < 0 else f"float({bruto} * {10 ** x.sqlscale})"
        else:
            v = f"Dec({bruto}).scaleb({x.sqlscale})"
    elif tipo == DATA:
        v = f"dias[{bruto}]"
    elif tipo == DUPLO:
        v = bruto
    elif tipo == VARIAVEL:
        v = f"texto({bruto})"
    elif tipo in (BLOB, ARRAY):
        v = bruto
    else:
        nomes[f"v{i}"], nomes[f"t{i}"] = x.value, x.io_length()
        v = f"v{i}({bruto}[:t{i}])"
    return f"(None if {nulo} else {v})"


def decodificador(xsqlda, texto, com_float: bool):
    """(tamanho fixo ou None, função). Linha de tamanho fixo: função(tupla do struct com o cabeçalho). Senão: função(buffer, posição)."""
    nomes: dict = {"Dec": Decimal, "dias": _Dias(), "texto": texto}
    partes: list[tuple[str, list[str]]] = [("", [])]  # pedaços de tamanho fixo, separados pelos textos de tamanho variável
    saida, variaveis = [], []
    for i, x in enumerate(xsqlda):
        tipo = x.sqltype & ~1
        fmt, campos = partes[-1]
        if tipo == VARIAVEL:
            partes[-1] = (fmt + "i", [*campos, f"n{i}"])
            partes.append(("i", [f"z{i}"]))
            variaveis.append(i)
        else:
            tam = x.io_length()
            partes[-1] = (fmt + _COMUNS.get(tipo, f"{(tam + 3) // 4 * 4}s") + "i", [*campos, f"a{i}", f"z{i}"])
        saida.append(_valor(tipo, x, f"a{i}", f"z{i}", nomes, i, com_float))
    linha = "[" + ", ".join(saida) + "]"
    if not variaveis:
        fmt, campos = partes[0]
        nomes["S"] = s = struct.Struct(">3i" + fmt)
        fonte = f"def le(t):\n    _o, _s, _c, {', '.join(campos)} = t\n    return {linha}\n"
        exec(fonte, nomes)  # noqa: S102 - código montado aqui, só com os tipos das colunas
        return s, nomes["le"]
    corpo = ["def le(b, p):"]
    for k, (fmt, campos) in enumerate(partes):
        nomes[f"S{k}"] = s = struct.Struct(">" + fmt)
        corpo.append(f"    {', '.join(campos)}, = S{k}.unpack_from(b, p); p += {s.size}")
        if k < len(variaveis):
            i = variaveis[k]
            corpo.append(f"    a{i} = b[p:p + n{i}]; p += (n{i} + 3) & -4")
    corpo.append(f"    return {linha}, p")
    exec("\n".join(corpo), nomes)  # noqa: S102
    return None, nomes["le"]


_CONTA, _TRAVA_CONTA = {}, threading.Lock()


def transacoes(con) -> tuple[int, int]:
    """(começadas, prontas): quantas transações este programa já abriu no banco desta conexão."""
    with _TRAVA_CONTA:
        return tuple(_CONTA.get((con.hostname, con.port, con.filename), (0, 0)))


def _contar_transacoes(fbcore) -> None:
    comecar = fbcore.Transaction._begin

    def _begin(self):
        c = self.connection
        with _TRAVA_CONTA:
            conta = _CONTA.setdefault((c.hostname, c.port, c.filename), [0, 0])
            conta[0] += 1
        try:
            comecar(self)
        except BaseException:  # não se sabe se chegou lá: conta como não feita (no máximo, lê uma vez à toa)
            with _TRAVA_CONTA:
                conta[0] -= 1
            raise
        with _TRAVA_CONTA:
            conta[1] += 1
    fbcore.Transaction._begin = _begin


def instalar(fbcore) -> None:
    """Troca, no pacote, a leitura das linhas pela rápida."""
    if getattr(fbcore, "_opensac_rapido", False):
        return
    fbcore._opensac_rapido = True
    _contar_transacoes(fbcore)
    base, comando = fbcore.Connection, fbcore.Statement
    resposta_do_pacote, gerador_do_pacote = base._op_fetch_response, comando.fetch_generator

    def receber(self, buf) -> None:
        self._wait_readable()
        chegou = self.sock.recv(_BLOCO)
        if not chegou:
            raise fbcore.OperationalError("Can not recv() packets")
        buf.extend(chegou)

    def resposta(self, stmt_handle, xsqlda):
        if self.accept_version >= fbcore.PROTOCOL_VERSION13 or getattr(self.sock, "_decompressor", None) is not None:
            return resposta_do_pacote(self, stmt_handle, xsqlda)
        if not hasattr(self, "_recv_buf"):
            self._recv_buf = bytearray()
        guardado = getattr(self, "_decodificador", None)
        if guardado is None or guardado[0] is not xsqlda:
            guardado = self._decodificador = (xsqlda, *decodificador(xsqlda, self.bytes_to_str, getattr(self, "numeros_float", False)))
        _, fixo, le = guardado
        buf, pos, linhas = self._recv_buf, 0, []
        try:
            while True:
                while len(buf) - pos < 4:
                    receber(self, buf)
                op = int.from_bytes(buf[pos:pos + 4], "big", signed=True)
                if op == self.op_dummy:
                    pos += 4
                    continue
                if op == self.op_response:
                    atrasada = self.lazy_response_count > 0 and not linhas
                    self.lazy_response_count -= atrasada
                    del buf[:pos + 4]
                    pos = 0
                    self._parse_op_response()  # se for um erro do Firebird, é aqui que ele aparece
                    if atrasada:
                        continue
                if op != self.op_fetch_response:
                    raise fbcore.InternalError(f"op_fetch_response:op_code = {op}")
                while len(buf) - pos < 12:
                    receber(self, buf)
                situacao, quantas = struct.unpack_from(">2i", buf, pos + 4)
                if quantas == 0:
                    pos += 12
                    return linhas, situacao != 100
                if fixo is not None:
                    n = (len(buf) - pos) // fixo.size
                    if n == 0:
                        receber(self, buf)
                        continue
                    for t in fixo.iter_unpack(bytes(memoryview(buf)[pos:pos + n * fixo.size])):
                        if t[0] != op or t[2] != 1:
                            break  # o fim do bloco (ou outra resposta): quem trata é o começo do laço
                        linhas.append(le(t))
                        pos += fixo.size
                    continue
                try:
                    linha, fim = le(buf, pos + 12)
                except struct.error:
                    fim = None
                if fim is None or fim > len(buf):  # a linha ainda não chegou inteira
                    receber(self, buf)
                    continue
                linhas.append(linha)
                pos = fim
        finally:
            del buf[:pos]

    def gerador(self, rows, more_data, fetch_count):
        if any(x.sqltype & ~1 in (BLOB, ARRAY) for x in self.xsqlda):
            yield from gerador_do_pacote(self, rows, more_data, fetch_count)
            return
        con = self.trans.connection
        while rows:
            yield from map(tuple, rows)
            if not more_data:
                return
            con._op_fetch(self.handle, fbcore.calc_blr(self.xsqlda), max(fetch_count, _FETCH))
            rows, more_data = con._op_fetch_response(self.handle, self.xsqlda)

    base._op_fetch_response, comando.fetch_generator = resposta, gerador
