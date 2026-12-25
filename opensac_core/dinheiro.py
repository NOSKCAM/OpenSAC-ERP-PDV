"""Arredondamento de dinheiro, igual ao do programa original: no meio exato do centavo vai para o centavo par
(2,665 → 2,66 e 2,675 → 2,68). O round() do Python erra esses casos porque 2,675 não existe exato em binário."""
from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal

_CASAS = {n: Decimal(1).scaleb(-n) for n in range(0, 7)}


def arredondar(valor: float, casas: int = 2) -> float:
    """Tira antes a sujeira do ponto flutuante (6 casas) e só então decide para que lado vai."""
    return float(Decimal(str(round(valor, 6))).quantize(_CASAS[casas], ROUND_HALF_EVEN)) + 0.0


def centavos(valor: float) -> int:
    """O valor em centavos inteiros, com a mesma conta da função SP_Round do banco do original (meio centavo vai para o par)."""
    v = abs(valor * 100)
    n = int(v)
    resto = v - n
    if 0.499 < resto < 0.501 and abs(resto - 0.5) < 10.0 ** (len(str(n)) - 15 if n else -15):
        n += n % 2
    elif resto > 0.5:
        n += 1
    return n if valor >= 0 else -n


def dividir(total: float, partes: int) -> list[float]:
    """Divide em parcelas; o centavo que sobra vai na última, como no original. Quando isso deixaria a última zerada ou
    negativa (R$ 1,00 em 200 vezes), espalha os centavos: nenhuma parcela passa de um centavo de diferença."""
    base = round(total / partes, 2)
    ultima = round(total - base * (partes - 1), 2)
    if base > 0 and ultima > 0 or total <= 0:
        return [base] * (partes - 1) + [ultima]
    cent, sobra = divmod(round(total * 100), partes)
    return [(cent + (n < sobra)) / 100 for n in range(partes)]


def arred_sql(expr: str) -> str:
    """A mesma conta em SQL, para somar linhas já arredondadas nos relatórios (valores a partir de zero)."""
    c = f"(({expr}) * 100 + 0.5004)"  # folga de 0,0004 de centavo (o preço por unidade tem 6 casas); com 0,001, 1,703 kg a 411,33 subia
    return (f"((CAST({c} AS INTEGER) - (CASE WHEN {c} - CAST({c} AS INTEGER) < 0.0008 "
            f"AND CAST({c} AS INTEGER) % 2 = 1 THEN 1 ELSE 0 END)) / 100.0)")


def reais(v) -> str:
    """1234.5 → R$ 1.234,50 (mensagens para quem usa)."""
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
