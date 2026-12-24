"""Código de barras e linha digitável de boleto bancário (padrão FEBRABAN).

O campo livre (25 dígitos) é específico de cada banco e precisa ser informado
pelo chamador. Este módulo cuida do resto: fator de vencimento, valor, dígitos
verificadores e formatação da linha digitável.
"""
from datetime import date

DATA_BASE_FEBRABAN = date(1997, 10, 7)
# A partir de 22/02/2025 o fator reinicia: conta a partir de 1000 nessa data.
DATA_BASE_NOVA = date(2025, 2, 22)
FATOR_INICIAL_NOVO = 1000
MOEDA_REAL = "9"


class ErroBoleto(ValueError):
    pass


def _so_digitos(texto: str, tamanho: int, nome: str) -> str:
    if not texto.isdigit() or len(texto) != tamanho:
        raise ErroBoleto(f"{nome} deve ter exatamente {tamanho} dígitos")
    return texto


def fator_vencimento(vencimento: date | None) -> str:
    """Dias corridos desde 07/10/1997, com 4 dígitos. Sem vencimento vira 0000."""
    if vencimento is None:
        return "0000"
    if vencimento >= DATA_BASE_NOVA:
        fator = (vencimento - DATA_BASE_NOVA).days + FATOR_INICIAL_NOVO
    else:
        fator = (vencimento - DATA_BASE_FEBRABAN).days
    if not 0 <= fator <= 9999:
        raise ErroBoleto("vencimento fora do intervalo que o fator aceita")
    return f"{fator:04d}"


def valor_em_centavos(valor: float) -> str:
    centavos = round(valor * 100)
    if centavos < 0 or centavos > 9_999_999_999:
        raise ErroBoleto("valor fora do intervalo do boleto")
    return f"{centavos:010d}"


def dv_modulo11(digitos: str) -> int:
    """DV do código de barras: módulo 11 com pesos 2 a 9. Resultado 0, 1 ou 10 vira 1."""
    soma = 0
    peso = 2
    for ch in reversed(digitos):
        soma += int(ch) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    dv = 11 - resto
    if dv in (0, 1, 10, 11):
        return 1
    return dv


def dv_modulo10(digitos: str) -> int:
    """DV dos campos da linha digitável: módulo 10, pesos alternados 2 e 1."""
    soma = 0
    peso = 2
    for ch in reversed(digitos):
        produto = int(ch) * peso
        soma += produto // 10 + produto % 10
        peso = 1 if peso == 2 else 2
    return (10 - soma % 10) % 10


def codigo_barras(banco: str, vencimento: date | None, valor: float, campo_livre: str,
                  moeda: str = MOEDA_REAL) -> str:
    """Monta o código de barras de 44 dígitos."""
    banco = _so_digitos(banco, 3, "código do banco")
    campo_livre = _so_digitos(campo_livre, 25, "campo livre")
    sem_dv = banco + moeda + fator_vencimento(vencimento) + valor_em_centavos(valor) + campo_livre
    dv = dv_modulo11(sem_dv)
    return sem_dv[:4] + str(dv) + sem_dv[4:]


def linha_digitavel(codigo: str) -> str:
    """Converte o código de barras de 44 dígitos na linha digitável formatada."""
    if len(codigo) != 44 or not codigo.isdigit():
        raise ErroBoleto("código de barras precisa ter 44 dígitos")
    campo1 = codigo[0:4] + codigo[19:24]
    campo2 = codigo[24:34]
    campo3 = codigo[34:44]
    campo4 = codigo[4]
    campo5 = codigo[5:19]
    partes = [
        campo1 + str(dv_modulo10(campo1)),
        campo2 + str(dv_modulo10(campo2)),
        campo3 + str(dv_modulo10(campo3)),
    ]
    formatada = (
        f"{partes[0][:5]}.{partes[0][5:]} "
        f"{partes[1][:5]}.{partes[1][5:]} "
        f"{partes[2][:5]}.{partes[2][5:]} "
        f"{campo4} {campo5}"
    )
    return formatada


def verificar_linha(linha: str) -> bool:
    """Confere os três dígitos verificadores de campo e o formato da linha digitável."""
    limpa = linha.replace(".", "").replace(" ", "")
    if len(limpa) != 47 or not limpa.isdigit():
        return False
    blocos = [limpa[0:10], limpa[10:21], limpa[21:32]]
    return all(dv_modulo10(b[:-1]) == int(b[-1]) for b in blocos)
