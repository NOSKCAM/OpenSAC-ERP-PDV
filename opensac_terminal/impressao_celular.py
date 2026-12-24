"""Recebe impressões pedidas pelo celular para as impressoras deste computador (Configurações locais > Geral).

Roda numa linha separada: a cada minuto avisa ao servidor as impressoras daqui; a cada poucos segundos busca a fila,
imprime e dá baixa. Não mexe na tela (o Tk só roda na linha principal).
"""
from __future__ import annotations

import socket
import threading

from opensac_core import impressao_remota
from opensac_core.servicos import ErroNegocio
from opensac_terminal.cliente import ClienteApi, ErroApi

INTERVALO_FILA = 5
INTERVALO_REGISTRO = 60


class Recebedor(threading.Thread):
    def __init__(self, base_url: str, token: str, computador: str | None = None):
        super().__init__(daemon=True, name="impressao-celular")
        self.api = ClienteApi(base_url)
        self.api.token = token  # cópia: sem pedir autorização em janela (isso é só na linha principal)
        self.computador = computador or socket.gethostname() or "Terminal"
        self.parar = threading.Event()
        self.impressos = 0

    def registrar(self) -> None:
        self.api._chamar("/api/impressoras/registrar", "POST",
                         {"computador": self.computador, "impressoras": impressao_remota.listar_locais()})

    def uma_vez(self) -> int:
        """Imprime o que estiver na fila deste computador; devolve quantos tratou."""
        from urllib.parse import quote
        nome = quote(self.computador)
        pedidos = self.api._chamar(f"/api/impressoras/fila?computador={nome}")
        for ped in pedidos:
            erro = ""
            try:
                pdf = self.api._baixar(f"/api/impressoras/arquivo?id={ped['id']}&computador={nome}")
                impressao_remota.imprimir_pdf(pdf, ped.get("impressora") or None)
                self.impressos += 1
            except (ErroApi, ErroNegocio) as e:
                erro = str(e) or "falhou"
            self.api._chamar("/api/impressoras/feito", "POST", {"id": ped["id"], "computador": self.computador, "erro": erro})
        return len(pedidos)

    def run(self) -> None:
        espera_registro = 0
        while not self.parar.is_set() and self.api.token:
            try:
                if espera_registro <= 0:
                    self.registrar()
                    espera_registro = INTERVALO_REGISTRO
                self.uma_vez()
            except ErroApi:
                pass  # servidor fora do ar ou sessão vencida: tenta de novo na próxima volta
            espera_registro -= INTERVALO_FILA
            self.parar.wait(INTERVALO_FILA)
