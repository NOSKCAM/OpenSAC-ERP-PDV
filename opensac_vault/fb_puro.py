"""Conversa com o Firebird direto pela rede, sem nenhuma DLL (pyfirebirdsql, em `_vendor`).

O programa original instala o Firebird 2.5; o pacote `firebird-driver` só funciona com o cliente 3 ou mais novo, e por isso
não abre com a DLL que o original deixa no computador. Aqui basta o serviço do Firebird estar ligado (porta 3050)."""
from __future__ import annotations

import contextlib
import socket
import sys
from pathlib import Path

PORTA = 3050
_SAL = "9z"  # o Firebird até o 2.5 usa sempre este sal na senha
_LETRAS = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

# ---------- tabelas do DES (FIPS 46-3) ----------
_IP = [linha - 8 * coluna for linha in (58, 60, 62, 64, 57, 59, 61, 63) for coluna in range(8)]
_FP = [_IP.index(i) + 1 for i in range(1, 65)]
_E = [(4 * bloco + i - 1) % 32 + 1 for bloco in range(8) for i in range(6)]
_P = [16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10, 2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25]
_PC1 = [57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18, 10, 2, 59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36,
        63, 55, 47, 39, 31, 23, 15, 7, 62, 54, 46, 38, 30, 22, 14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 28, 20, 12, 4]
_PC2 = [14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10, 23, 19, 12, 4, 26, 8, 16, 7, 27, 20, 13, 2,
        41, 52, 31, 37, 47, 55, 30, 40, 51, 45, 33, 48, 44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32]
_GIROS = (1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1)
_S = [[int(c, 16) for c in caixa] for caixa in (
    "E4D12FB83A6C59070F74E2D1A6CB953841E8D62BFC973A50FC8249175B3EA06D",
    "F18E6B34972DC05A3D47F28EC01A69B50E7BA4D158C6932FD8A13F42B67C05E9",
    "A09E63F51DC7B428D709346A285ECBF1D6498F30B12C5AE71AD069874FE3B52C",
    "7DE3069A1285BC4FD8B56F03472C1AE9A690CB7DF13E52843F06A1D8945BC72E",
    "2C417AB6853FD0E9EB2C47D150FA3986421BAD78F9C5630EB8C71E2D6F09A453",
    "C1AF92680D34E75BAF427C9561DE0B389EF528C3704A1DB6432C95FABE17608D",
    "4B2EF08D3C975A61D0B7491AE35C2F8614BDC37EAF6805926BD814A7950FE23C",
    "D2846FB1A93E50C71FD8A374C56B0E927B419CE206ADF35821E74A8DFC90356B",
)]


def _trocar(bits: list[int], tabela) -> list[int]:
    return [bits[i - 1] for i in tabela]


def _bits(dados: bytes) -> list[int]:
    return [(b >> (7 - i)) & 1 for b in dados for i in range(8)]


def _chaves(senha: str) -> list[list[int]]:
    bruta = bytes((b << 1) & 0xFF for b in senha.encode("latin-1", "replace")[:8].ljust(8, b"\0"))
    cd = _trocar(_bits(bruta), _PC1)
    c, d, saida = cd[:28], cd[28:], []
    for giro in _GIROS:
        c, d = c[giro:] + c[:giro], d[giro:] + d[:giro]
        saida.append(_trocar(c + d, _PC2))
    return saida


def senha_antiga(senha: str) -> str:
    """O "crypt" tradicional do Unix (DES 25 vezes), que o Firebird 2.5 pede no lugar da senha."""
    n = _LETRAS.index(_SAL[0]) | _LETRAS.index(_SAL[1]) << 6
    expansao = list(_E)
    for i in range(12):
        if n >> i & 1:
            expansao[i], expansao[i + 24] = expansao[i + 24], expansao[i]
    chaves, bloco = _chaves(senha), [0] * 64
    for _ in range(25):
        bloco = _trocar(bloco, _IP)
        e, d = bloco[:32], bloco[32:]
        for chave in chaves:
            x = [a ^ b for a, b in zip(_trocar(d, expansao), chave, strict=True)]
            f = []
            for k in range(8):
                v = x[6 * k:6 * k + 6]
                s = _S[k][(v[0] * 2 + v[5]) * 16 + v[1] * 8 + v[2] * 4 + v[3] * 2 + v[4]]
                f += [s >> 3 & 1, s >> 2 & 1, s >> 1 & 1, s & 1]
            e, d = d, [a ^ b for a, b in zip(e, _trocar(f, _P), strict=True)]
        bloco = _trocar(d + e, _FP)
    bloco += [0, 0]
    return "".join(_LETRAS[int("".join(map(str, bloco[i:i + 6])), 2)] for i in range(0, 66, 6))


def _modulo():
    pasta = str(Path(__file__).resolve().parent / "_vendor")
    if pasta not in sys.path:
        sys.path.append(pasta)
    import firebirdsql
    from firebirdsql import consts, fbcore, wireprotocol

    from opensac_vault import fb_linhas
    fb_linhas.instalar(fbcore)
    wireprotocol.get_crypt = senha_antiga  # no lugar do pacote passlib
    blocos = fbcore.Transaction.transaction_parameter_block
    if len(blocos) == 5:  # mais duas: a "foto" do momento (como o gbak), só de leitura (o próprio Firebird recusa gravar),
        fbcore.Transaction.transaction_parameter_block = (*blocos, bytes([  # e a que grava, desistindo logo se o registro estiver preso
            consts.isc_tpb_version3, consts.isc_tpb_read, consts.isc_tpb_wait, consts.isc_tpb_concurrency]), bytes([
                consts.isc_tpb_version3, consts.isc_tpb_write, consts.isc_tpb_wait, consts.isc_tpb_concurrency,
                consts.isc_tpb_lock_timeout, 4, ESPERA_TRAVA, 0, 0, 0]))
    return firebirdsql


FOTO_SO_LEITURA, FOTO_GRAVAR = 5, 6
ESPERA_TRAVA = 2  # segundos esperando outro programa soltar o registro


def ouvindo(host: str = "localhost", porta: int = PORTA, espera: float = 3) -> bool:
    try:
        socket.create_connection((host, int(porta)), espera).close()
        return True
    except OSError:
        return False


def conectar(banco: str, host: str = "localhost", porta: int = PORTA, usuario: str = "SYSDBA", senha: str = "masterkey",
             so_leitura: bool = False, ao_vivo: bool = False, espera: float | None = None, numeros_float: bool = False):
    """`so_leitura`: transação de leitura; qualquer INSERT/UPDATE/DELETE é recusado pelo servidor do Firebird.
    `ao_vivo`: grava num banco em uso (não espera para sempre por um registro preso).
    `numeros_float`: valores com casas vêm como float e não Decimal (a importação grava float; é bem mais rápido)."""
    fb = _modulo()
    foto = FOTO_SO_LEITURA if so_leitura else FOTO_GRAVAR if ao_vivo else fb.ISOLATION_LEVEL_SNAPSHOT
    con = fb.connect(host=host, port=int(porta), database=str(banco), user=usuario, password=senha, charset="WIN1252",
                      isolation_level=foto, timeout=espera)
    con.numeros_float = numeros_float
    if ao_vivo or so_leitura:
        _perceber_queda(con)
    return con


def fazer_backup(banco: str, destino: str, host: str = "localhost", porta: int = PORTA, usuario: str = "SYSDBA", senha: str = "masterkey", linha=None) -> None:
    """O Firebird de lá faz o backup (o mesmo do gbak), com o programa em uso. `destino`: caminho no computador dele."""
    import importlib
    servicos = importlib.import_module(_modulo().__name__ + ".services").connect(host=host, port=int(porta), user=usuario, password=senha, timeout=600)
    erros, fim = [], []

    def ler(texto: str) -> None:
        if "ERROR" in texto:
            erros.append(texto)
        if "closing file" in texto:
            fim.append(texto)
        if linha:
            linha(texto)
    try:
        servicos.backup_database(str(banco), str(destino), garbageCollect=False, callback=ler)
    finally:
        servicos.close()
    if erros or not fim:
        raise RuntimeError(erros[0].split("ERROR:")[-1].strip() if erros else "o backup não chegou ao fim")


def _perceber_queda(con) -> None:
    """Cabo tirado ou computador desligado no meio de uma leitura: o próprio sistema percebe em uns 10 segundos, sem apressar um banco lento."""
    with contextlib.suppress(OSError, AttributeError, ValueError):
        meio = con.sock._sock
        meio.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        if hasattr(meio, "ioctl"):  # Windows: (ligado, espera, intervalo) em milésimos; ele tenta 10 vezes
            meio.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 5000, 500))
        else:
            for opcao, valor in ((socket.TCP_KEEPIDLE, 5), (socket.TCP_KEEPINTVL, 1), (socket.TCP_KEEPCNT, 5)):
                meio.setsockopt(socket.IPPROTO_TCP, opcao, valor)
