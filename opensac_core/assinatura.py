"""Assinatura Ed25519 (RFC 8032) em Python puro: confere que um pacote de atualização foi feito por nós e não foi
mexido. Só a chave PÚBLICA vai no programa; a privada fica fora dele (quem gera as atualizações). Lento (~10 ms),
mas roda uma vez por atualização."""
import hashlib

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _h(m: bytes) -> int:
    return int.from_bytes(hashlib.sha512(m).digest(), "little")


def _soma(a, b):
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    a_ = (y1 - x1) * (y2 - x2) % _P
    b_ = (y1 + x1) * (y2 + x2) % _P
    c = t1 * 2 * _D * t2 % _P
    d = z1 * 2 * z2 % _P
    e, f, g, h = b_ - a_, d - c, d + c, b_ + a_
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _vezes(s: int, p):
    q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            q = _soma(q, p)
        p = _soma(p, p)
        s >>= 1
    return q


def _iguais(a, b) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _x(y: int, sinal: int):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    if x2 == 0:
        return None if sinal else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _I % _P
    if (x * x - x2) % _P:
        return None
    if (x & 1) != sinal:
        x = _P - x
    return x


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _comprimir(p) -> bytes:
    zi = pow(p[2], _P - 2, _P)
    x, y = p[0] * zi % _P, p[1] * zi % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _descomprimir(s: bytes):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sinal = y >> 255
    y &= (1 << 255) - 1
    x = _x(y, sinal)
    return None if x is None else (x, y, 1, x * y % _P)


def _segredo(privada: bytes):
    h = hashlib.sha512(privada).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def chave_publica(privada: bytes) -> bytes:
    return _comprimir(_vezes(_segredo(privada)[0], _G))


def assinar(privada: bytes, msg: bytes) -> bytes:
    a, prefixo = _segredo(privada)
    publica = _comprimir(_vezes(a, _G))
    r = _h(prefixo + msg) % _L
    rs = _comprimir(_vezes(r, _G))
    s = (r + _h(rs + publica + msg) * a) % _L
    return rs + int.to_bytes(s, 32, "little")


def verificar(publica: bytes, msg: bytes, assinatura: bytes) -> bool:
    if len(publica) != 32 or len(assinatura) != 64:
        return False
    a = _descomprimir(publica)
    r = _descomprimir(assinatura[:32])
    if a is None or r is None:
        return False
    s = int.from_bytes(assinatura[32:], "little")
    if s >= _L:
        return False
    h = _h(assinatura[:32] + publica + msg) % _L
    return _iguais(_vezes(s, _G), _soma(r, _vezes(h, a)))
