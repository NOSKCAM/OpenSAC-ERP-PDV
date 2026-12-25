"""Calculadora simples e segura (sem eval): + - * / ( ) e vírgula decimal."""
import ast
import operator

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def calcular(expressao: str) -> float:
    def avaliar(no):
        if isinstance(no, ast.Expression):
            return avaliar(no.body)
        if isinstance(no, ast.Constant) and isinstance(no.value, (int, float)) and not isinstance(no.value, bool):
            return float(no.value)
        if isinstance(no, ast.BinOp) and type(no.op) in _OPS:
            return _OPS[type(no.op)](avaliar(no.left), avaliar(no.right))
        if isinstance(no, ast.UnaryOp) and type(no.op) in _OPS:
            return _OPS[type(no.op)](avaliar(no.operand))
        raise ValueError("expressão inválida")
    texto = expressao.strip().replace(".", "").replace(",", ".") if "," in expressao else expressao.strip()
    if not texto:
        raise ValueError("digite uma conta")
    try:
        return avaliar(ast.parse(texto, mode="eval"))
    except ZeroDivisionError:
        raise ValueError("divisão por zero") from None
    except SyntaxError:
        raise ValueError("expressão inválida") from None


class Calculadora:
    """Calculadora comum (como a do Windows): cada operação faz a conta anterior na hora; = repete a última.
    Teclas: 0-9 , + - * / = % ± C ⌫. `visor` é o número grande; `conta` é a linha de cima (ex.: "12 + 3 =")."""

    LIMITE = 16  # algarismos digitados

    def __init__(self):
        self.limpar()

    def limpar(self) -> None:
        self.acum, self.op, self.atual, self.novo, self.ultima, self.conta, self.erro = None, None, "0", True, None, "", ""

    @staticmethod
    def formatar(valor) -> str:
        from decimal import Decimal
        v = Decimal(valor).quantize(Decimal("1e-10")).normalize()
        if v == v.to_integral():
            v = v.quantize(Decimal(1))
        inteiro, _, dec = f"{abs(v):f}".partition(".")
        inteiro = f"{int(inteiro):,}".replace(",", ".")
        return ("-" if v < 0 else "") + inteiro + ("," + dec if dec else "")

    def _valor(self):
        from decimal import Decimal
        return Decimal(self.atual.replace(".", "").replace(",", ".") or "0")

    def _aplicar(self, a, op, b):
        if op == "/":
            if b == 0:
                raise ZeroDivisionError
            return a / b
        return {"+": a + b, "-": a - b, "*": a * b}[op]

    @property
    def visor(self) -> str:
        if self.erro:
            return self.erro
        if self.novo:
            return self.atual
        inteiro, virgula, dec = self.atual.partition(",")
        sinal = "-" if inteiro.startswith("-") else ""
        inteiro = inteiro.lstrip("-")
        return sinal + f"{int(inteiro or 0):,}".replace(",", ".") + virgula + dec

    SIMBOLO = {"+": "+", "-": "−", "*": "×", "/": "÷"}

    def tecla(self, t: str) -> None:
        if self.erro and t not in ("C", "Escape"):
            self.limpar()
        try:
            self._tecla(t)
        except ZeroDivisionError:
            self.limpar()
            self.erro = "Não dá para dividir por zero"
        except ArithmeticError:  # número com mais casas do que a conta aguenta
            self.limpar()
            self.erro = "Número grande demais"

    def _tecla(self, t: str) -> None:
        if t.isdigit() and len(t) == 1:
            if self.novo:
                self.atual, self.novo = t, False
                if self.op is None:
                    self.conta = ""
            elif len(self.atual.replace(",", "").replace("-", "")) < self.LIMITE:
                self.atual = t if self.atual in ("0", "-0") and t != "0" and "," not in self.atual else \
                    (self.atual if self.atual == "0" else self.atual + t)
        elif t in (",", "."):
            if self.novo:
                self.atual, self.novo = "0,", False
            elif "," not in self.atual:
                self.atual += ","
        elif t in self.SIMBOLO:
            if self.op and not self.novo:
                self.acum = self._aplicar(self.acum, self.op, self._valor())
                self.atual = self.formatar(self.acum)
            elif self.op is None:
                self.acum = self._valor()
            self.op, self.novo = t, True
            self.conta = f"{self.formatar(self.acum)} {self.SIMBOLO[t]}"
        elif t == "=":
            if self.op:
                b = self._valor()
                self.ultima = (self.op, b)
                a = self.acum
            elif self.ultima:
                a, (op, b) = self._valor(), self.ultima
                self.op = op
            else:
                self.conta, self.novo = f"{self.formatar(self._valor())} =", True
                return
            res = self._aplicar(a, self.op, b)
            self.conta = f"{self.formatar(a)} {self.SIMBOLO[self.op]} {self.formatar(b)} ="
            self.atual, self.acum, self.op, self.novo = self.formatar(res), None, None, True
        elif t == "%":
            v = self._valor()
            v = self.acum * v / 100 if self.op in ("+", "-") and self.acum is not None else v / 100
            self.atual, self.novo = self.formatar(v), True
        elif t == "±":
            v = -self._valor()
            self.atual = self.formatar(v) if self.novo else (self.atual[1:] if self.atual.startswith("-") else "-" + self.atual)
        elif t == "C":
            self.limpar()
        elif t == "⌫":
            if not self.novo:
                self.atual = self.atual[:-1]
                if self.atual in ("", "-"):
                    self.atual, self.novo = "0", True
