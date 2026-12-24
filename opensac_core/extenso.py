"""Valor por extenso em português (ex.: 120,50 → "cento e vinte reais e cinquenta centavos")."""
_UN = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze",
       "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CT = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos",
       "novecentos"]


def _ate_999(n: int) -> str:
    if n == 100:
        return "cem"
    c, resto = divmod(n, 100)
    partes = [_CT[c]] if c else []
    if resto:
        partes.append(_UN[resto] if resto < 20 else _DZ[resto // 10] + (f" e {_UN[resto % 10]}" if resto % 10 else ""))
    return " e ".join(partes)


def inteiro_por_extenso(n: int) -> str:
    if n == 0:
        return "zero"
    escalas = [(10 ** 9, "bilhão", "bilhões"), (10 ** 6, "milhão", "milhões"), (1000, "mil", "mil")]
    partes = []
    for valor, sing, plur in escalas:
        q, n = divmod(n, valor)
        if q:
            partes.append("mil" if valor == 1000 and q == 1 else f"{_ate_999(q)} {sing if q == 1 else plur}")
    if n:
        partes.append(_ate_999(n))
    # "e" só antes do último bloco quando ele é menor que 100 ou múltiplo de 100
    if len(partes) > 1 and (n and (n < 100 or n % 100 == 0) or not n):
        return ", ".join(partes[:-1]) + " e " + partes[-1]
    return ", ".join(partes)


def moeda_por_extenso(valor: float, singular: str = "real", plural: str = "reais") -> str:
    centavos = round(abs(valor) * 100)
    reais, cts = divmod(centavos, 100)
    partes = []
    if reais or not cts:
        partes.append(f"{inteiro_por_extenso(reais)} {singular if reais == 1 else plural}")
    if cts:
        partes.append(f"{inteiro_por_extenso(cts)} {'centavo' if cts == 1 else 'centavos'}")
    return " e ".join(partes)
