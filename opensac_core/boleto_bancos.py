"""Nosso número e campo livre de cada banco (a parte do boleto que muda de banco para banco).

O resto do boleto (fator de vencimento, valor, DV geral e linha digitável) está em boleto.py.
Exemplos de conferência: tabela "Como identificar o número do boleto" do manual do original (tests/test_boleto_bancos.py).
"""
from dataclasses import dataclass

from opensac_core.boleto import ErroBoleto, dv_modulo10


@dataclass
class DadosCobranca:
    """O que vem do cadastro da cobrança bancária (só dígitos; o que tem traço é separado em número e DV)."""
    banco: str              # 001, 033, 104, 237, 341, 756
    agencia: str = ""
    conta: str = ""         # conta corrente sem o DV
    carteira: str = ""
    cedente: str = ""       # convênio (BB), código do cedente/beneficiário (Caixa, Santander), cliente (Sicoob)
    modalidade: str = "01"  # Sicoob
    registrada: bool = True  # Caixa: 1 = registrada, 2 = sem registro (o original só emitia sem registro)


BANCOS = {"001": "Banco do Brasil", "033": "Santander", "104": "Caixa Econômica Federal", "237": "Bradesco",
          "341": "Itaú", "756": "Sicoob"}


def _num(valor: str, tamanho: int, nome: str) -> str:
    v = "".join(c for c in str(valor or "") if c.isdigit())
    if not v:
        raise ErroBoleto(f"Informe {nome} na cobrança bancária.")
    if len(v) > tamanho:
        raise ErroBoleto(f"{nome} tem mais de {tamanho} dígitos.")
    return v.zfill(tamanho)


def _mod11(digitos: str, base: int = 9) -> int:
    """Soma com pesos 2..base da direita para a esquerda; devolve o resto da divisão por 11."""
    soma, peso = 0, 2
    for ch in reversed(digitos):
        soma += int(ch) * peso
        peso = 2 if peso == base else peso + 1
    return soma % 11


def dv_bradesco(carteira: str, nn: str) -> str:
    resto = _mod11(carteira + nn, base=7)
    return "0" if resto == 0 else "P" if resto == 1 else str(11 - resto)


def dv_caixa(digitos: str) -> str:
    dv = 11 - _mod11(digitos)
    return "0" if dv > 9 else str(dv)


def dv_santander(nn: str) -> str:
    resto = _mod11(nn)
    return "0" if resto in (0, 1) else "1" if resto == 10 else str(11 - resto)


def dv_sicoob(agencia: str, cliente: str, nn: str) -> str:
    seq = agencia + cliente + nn
    soma = sum(int(c) * int("3197"[i % 4]) for i, c in enumerate(seq))
    resto = soma % 11
    return "0" if resto in (0, 1) else str(11 - resto)


# Itaú: nestas carteiras o DAC do nosso número usa só carteira + nosso número
_ITAU_SO_CARTEIRA = {"126", "131", "146", "150", "168"}


def dac_itau(agencia: str, conta: str, carteira: str, nn: str) -> str:
    base = carteira + nn if carteira in _ITAU_SO_CARTEIRA else agencia + conta + carteira + nn
    return str(dv_modulo10(base))


def nosso_numero(c: DadosCobranca, sequencia: int) -> tuple[str, str]:
    """(nosso número como vai impresso no boleto e no extrato, campo livre de 25 dígitos)."""
    if sequencia <= 0:
        raise ErroBoleto("O número do boleto precisa ser maior que zero.")
    b = c.banco.zfill(3)
    if b == "001":  # convênio de 7 dígitos (carteiras 17/18): nosso número = convênio + 10 dígitos, sem DV
        conv, nn = _num(c.cedente, 7, "o convênio"), _num(sequencia, 10, "o número")
        return conv + nn, "000000" + conv + nn + _num(c.carteira, 2, "a carteira")
    if b == "237":
        cart, nn = _num(c.carteira, 2, "a carteira"), _num(sequencia, 11, "o número")
        livre = _num(c.agencia, 4, "a agência") + cart + nn + _num(c.conta, 7, "a conta") + "0"
        return f"{cart}/{nn}-{dv_bradesco(cart, nn)}", livre
    if b == "341":
        ag, ct = _num(c.agencia, 4, "a agência"), _num(c.conta, 5, "a conta")
        cart, nn = _num(c.carteira, 3, "a carteira"), _num(sequencia, 8, "o número")
        dac = dac_itau(ag, ct, cart, nn)
        return f"{cart}/{nn}-{dac}", cart + nn + dac + ag + ct + str(dv_modulo10(ag + ct)) + "000"
    if b == "104":  # SIGCB: 1ª constante 1 = registrada / 2 = sem registro; 2ª constante 4 = emitido pelo beneficiário
        ced = _num(c.cedente, 6, "o código do beneficiário")
        nn = ("1" if c.registrada else "2") + "4" + _num(sequencia, 15, "o número")
        livre = ced + dv_caixa(ced) + nn[2:5] + nn[0] + nn[5:8] + nn[1] + nn[8:17]
        return f"{nn}-{dv_caixa(nn)}", livre + dv_caixa(livre)
    if b == "033":
        nn = _num(sequencia, 12, "o número")
        nn13 = nn + dv_santander(nn)
        return nn13, "9" + _num(c.cedente, 7, "o código do beneficiário") + nn13 + "0" + _num(c.carteira, 3, "a carteira")
    if b == "756":
        ag, cli, nn = _num(c.agencia, 4, "a cooperativa"), _num(c.cedente, 7, "o código do cliente"), _num(sequencia, 7, "o número")
        dv = dv_sicoob(ag, cli.zfill(10), nn)
        livre = _num(c.carteira, 1, "a carteira") + ag + _num(c.modalidade, 2, "a modalidade") + cli + nn + dv + "001"
        return f"{nn}-{dv}", livre
    raise ErroBoleto(f"Banco {b} ainda não é aceito para boleto. Aceitos: " +
                     ", ".join(f"{k} {v}" for k, v in BANCOS.items()) + ".")
