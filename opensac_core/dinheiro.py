"""Arredondamento de dinheiro, igual ao do programa original: no meio exato do centavo vai para o centavo par
(2,665 → 2,66 e 2,675 → 2,68). O round() do Python erra esses casos porque 2,675 não existe exato em binário."""
from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal

_CASAS = {n: Decimal(1).scaleb(-n) for n in range(0, 7)}


def arredondar(valor: float, casas: int = 2) -> float:
    """Tira antes a sujeira do ponto flutuante (6 casas) e só então decide para que lado vai."""
    return float(Decimal(str(round(valor, 6))).quantize(_CASAS[casas], ROUND_HALF_EVEN)) + 0.0


def num_txt(valor: float) -> str:
    """Quantidade, estoque ou porcentagem como texto, sem zeros à toa: 1963692.8, 2.5, 3. O formato "g" do Python só guarda 6
    algarismos: 1963692,8 virava 1,96369e+06 e 10000,25 virava 10000,2."""
    texto = f"{float(f'{float(valor):.12g}') + 0.0:.6f}".rstrip("0").rstrip(".")
    return "0" if texto == "-0" else texto


def milhar(valor: float) -> str:
    """Para só mostrar, como no original: 1.963.692,8."""
    inteiro, _, casas = num_txt(valor).partition(".")
    return ("-" if inteiro[0] == "-" else "") + f"{abs(int(inteiro)):,}".replace(",", ".") + ("," + casas if casas else "")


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
    c = f"(({expr}) * 100 + 0.50005)"  # a mesma folga do arredondar(): 6 casas. Com mais, 4,222 kg a 8,0045 (33,794999) subia para 33,80
    return (f"((CAST({c} AS INTEGER) - (CASE WHEN {c} - CAST({c} AS INTEGER) < 0.0001 "
            f"AND CAST({c} AS INTEGER) % 2 = 1 THEN 1 ELSE 0 END)) / 100.0)")


def repartir_desconto(linhas: list[float], desconto: float) -> list[float]:
    """Reparte o desconto do total pelos itens, na proporção do valor de cada um; o que sobra vai no último, como no original.
    Se o último não aguenta (é uma sacola de R$ 0,05) ou ficaria negativo, espalha os centavos: nenhum item passa do próprio valor."""
    total = round(sum(linhas), 2)
    if total <= 0:
        return [0.0] * len(linhas)
    partes = [arredondar(desconto * v / total) for v in linhas[:-1]]
    ultima = round(desconto - sum(partes), 2)
    if 0 <= ultima <= round(linhas[-1], 2) and all(p <= v + 0.001 for p, v in zip(partes, linhas)):
        return [*partes, ultima]
    d, t, vs = round(desconto * 100), round(total * 100), [round(v * 100) for v in linhas]
    cents = [d * v // t for v in vs]
    for i in sorted(range(len(vs)), key=lambda i: -(d * vs[i] % t))[:d - sum(cents)]:
        cents[i] += 1
    return [c / 100 for c in cents]


def preco_da_venda_sql(i: str = "i.") -> str:
    """Preço como foi vendido (o da caixa, quando saiu em caixa). O banco guarda o da unidade (12,616667); multiplicar de volta
    dava 75,700002 em vez de 75,70, e em muita quantidade a conta mudava 1 centavo."""
    caixa = f"{i}preco_unitario * {i}fator"
    return (f"(CASE WHEN {i}fator = 1 THEN {i}preco_unitario WHEN ABS({caixa} - ROUND({caixa}, 2)) <= {i}fator * 0.0000006 "
            f"THEN ROUND({caixa}, 2) ELSE {caixa} END)")


BRUTO_ITEM_VENDA = arred_sql(f"i.quantidade / i.fator * {preco_da_venda_sql()}")  # total da linha, antes do desconto
_POR_CUSTO = arred_sql("i.quantidade * i.custo_unitario")
_PELA_NOTA = f"({arred_sql('i.quantidade / i.fator * i.preco')} - i.desconto)"
# Total do item da compra (já com o desconto). O custo por unidade é guardado com 6 casas: numa caixa de 5.000 a sobra vira centavos,
# então vale a conta da nota (quantidade × preço − desconto) sempre que as duas só diferem por esse arredondamento.
TOTAL_ITEM_COMPRA = (f"(CASE WHEN i.preco IS NOT NULL AND ABS({_PELA_NOTA} - {_POR_CUSTO}) <= i.quantidade * 0.0000006 + 0.011 "
                     f"THEN {_PELA_NOTA} ELSE {_POR_CUSTO} END)")


def reais(v) -> str:
    """1234.5 → R$ 1.234,50 (mensagens para quem usa)."""
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
