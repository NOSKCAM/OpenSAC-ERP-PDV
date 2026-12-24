"""Reconhece leitura de código de barras pelo ritmo das teclas (sem tkinter, para testar à parte).

Leitor USB "digita" o código inteiro em poucos milissegundos e termina com Enter; uma pessoa leva bem mais de 60 ms
entre teclas. Então: sequência de letras/números com intervalo curto + Enter logo em seguida = leitura. Custa uma
comparação por tecla; não há timer nem varredura rodando em segundo plano.
"""
INTERVALO = 0.06   # segundos entre teclas de uma mesma leitura
MINIMO = 5         # menos que isso (ex.: "12") nunca é tratado como leitura


class DetectorLeitor:
    def __init__(self, intervalo: float = INTERVALO, minimo: int = MINIMO):
        self.intervalo, self.minimo = intervalo, minimo
        self._buf: list[str] = []
        self._ultimo = 0.0

    def tecla(self, char: str, agora: float) -> None:
        if not char:  # Shift, Ctrl… (sem caractere): não interrompe a leitura
            return
        if not (char.isalnum() or char in "-./"):  # espaço, Tab, Backspace, Esc…: não é leitura
            self._buf.clear()
            return
        if agora - self._ultimo > self.intervalo:
            self._buf.clear()
        self._buf.append(char)
        self._ultimo = agora

    def enter(self, agora: float) -> str | None:
        """Chamado no Enter. Devolve o código lido ou None (digitação normal). Sempre zera a memória."""
        codigo = "".join(self._buf) if len(self._buf) >= self.minimo and agora - self._ultimo <= self.intervalo else None
        self._buf.clear()
        return codigo
