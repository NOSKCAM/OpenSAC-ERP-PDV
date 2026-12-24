"""Códigos de barras em módulos (1 = barra, 0 = espaço): EAN-13 e Code 128 (modo B), sem dependências."""

_C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 "
         "113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 "
         "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 "
         "113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
         "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 "
         "241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
         "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 "
         "211232").split()
_STOP = "2331112"
_L = "0001101 0011001 0010011 0111101 0100011 0110001 0101111 0111011 0110111 0001011".split()
_G = "0100111 0110011 0011011 0100001 0011101 0111001 0000101 0010001 0001001 0010111".split()
_R = "1110010 1100110 1101100 1000010 1011100 1001110 1010000 1000100 1001000 1110100".split()
_PARIDADE = "LLLLLL LLGLGG LLGGLG LLGGGL LGLLGG LGGLLG LGGGLL LGLGLG LGLGGL LGGLGL".split()


class ErroCodigo(ValueError):
    pass


def _modulos(larguras: str) -> str:
    saida, barra = "", True
    for n in larguras:
        saida += ("1" if barra else "0") * int(n)
        barra = not barra
    return saida


def digito_ean13(doze: str) -> int:
    soma = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(doze))
    return (10 - soma % 10) % 10


def ean13_valido(texto: str) -> bool:
    return len(texto) == 13 and texto.isdigit() and digito_ean13(texto[:12]) == int(texto[12])


def gtin_valido(texto: str) -> bool:
    """GTIN-8, 12, 13 ou 14 com o dígito verificador certo (a conta do EAN-13 vale para todos, completando com zeros)."""
    if not texto.isdigit() or len(texto) not in (8, 12, 13, 14):
        return False
    corpo = texto[:-1].zfill(13)
    soma = sum(int(d) * (1 if i % 2 else 3) for i, d in enumerate(corpo))
    return (10 - soma % 10) % 10 == int(texto[-1])


def ean13(texto: str) -> str:
    if not ean13_valido(texto):
        raise ErroCodigo("EAN-13 precisa de 13 dígitos com o dígito verificador certo")
    paridade = _PARIDADE[int(texto[0])]
    esq = "".join((_L if p == "L" else _G)[int(d)] for p, d in zip(paridade, texto[1:7]))
    dir_ = "".join(_R[int(d)] for d in texto[7:])
    return "101" + esq + "01010" + dir_ + "101"


def code128(texto: str) -> str:
    """Code 128 conjunto B: letras, números e símbolos ASCII 32–126."""
    if not texto or any(not 32 <= ord(c) <= 126 for c in texto):
        raise ErroCodigo("Code 128: use só caracteres comuns (sem acentos)")
    valores = [104] + [ord(c) - 32 for c in texto]
    soma = valores[0] + sum(v * i for i, v in enumerate(valores[1:], 1))
    valores.append(soma % 103)
    return "".join(_modulos(_C128[v]) for v in valores) + _modulos(_STOP)


def modulos_para(texto: str) -> str:
    """Escolhe sozinho: 13 dígitos válidos = EAN-13; o resto = Code 128."""
    return ean13(texto) if ean13_valido(texto) else code128(texto)


def barras(modulos: str) -> list[tuple[int, int]]:
    """Lista de (posição, largura) das barras pretas, em módulos."""
    saida, i = [], 0
    while i < len(modulos):
        if modulos[i] == "1":
            j = i
            while j < len(modulos) and modulos[j] == "1":
                j += 1
            saida.append((i, j - i))
            i = j
        else:
            i += 1
    return saida


_I25 = "NNWWN WNNNW NWNNW WWNNN NNWNW WNWNN NWWNN NNNWW WNNWN NWNWN".split()


def i25(digitos: str) -> str:
    """Intercalado 2 de 5 (o do boleto bancário, FEBRABAN): fina = 1 módulo, larga = 3."""
    if not digitos.isdigit() or len(digitos) % 2:
        raise ErroCodigo("o 2 de 5 intercalado precisa de uma quantidade par de dígitos")
    larg = {"N": "1", "W": "3"}
    saida = "1111"  # início: barra, espaço, barra, espaço finos
    for i in range(0, len(digitos), 2):
        a, b = _I25[int(digitos[i])], _I25[int(digitos[i + 1])]
        saida += "".join(larg[a[k]] + larg[b[k]] for k in range(5))
    return _modulos(saida + "311")  # fim: barra larga, espaço fino, barra fina
