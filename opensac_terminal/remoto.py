"""Atende o pedido de acesso remoto feito pelo administrador no celular (RustDesk).

Linha separada: a cada INTERVALO segundos pergunta ao servidor se há pedido para este computador; se houver, abre o
RustDesk, troca a senha e devolve ID e senha. Depois de 2 horas troca a senha de novo (a dada deixa de valer).
Não mexe na tela: o aviso para quem está no computador vai pela fila `avisos`, que a linha principal lê.
"""
from __future__ import annotations

import queue
import socket
import threading
from urllib.parse import quote

from opensac_core import acesso_remoto
from opensac_terminal.cliente import ClienteApi, ErroApi

INTERVALO = 10


class Atendente(threading.Thread):
    def __init__(self, base_url: str, token: str, computador: str | None = None, caminho: str | None = None,
                 registrar: bool = False):
        super().__init__(daemon=True, name="acesso-remoto")
        self.api = ClienteApi(base_url)
        self.api.token = token
        self.computador = computador or socket.gethostname() or "Terminal"
        self.caminho = caminho
        self.registrar = registrar  # sem "receber impressões": avisa sozinho que está ligado (para aparecer no app)
        self.parar = threading.Event()
        self.avisos: queue.Queue = queue.Queue()

    def uma_vez(self, preparar=acesso_remoto.preparar) -> int:
        pedidos = self.api._chamar(f"/api/remoto/pendentes?computador={quote(self.computador)}")
        for ped in pedidos:
            r = preparar(self.caminho)
            self.api._chamar("/api/remoto/responder", "POST", {
                "id": ped["id"], "computador": self.computador, "id_rustdesk": r.get("id"), "senha": r.get("senha"),
                "erro": r.get("erro"), "valida_ate": r.get("valida_ate")})
            if r.get("senha"):
                threading.Timer(acesso_remoto.VALIDADE_S, acesso_remoto.revogar, args=(self.caminho,)).start()
            self.avisos.put(f"O administrador {ped.get('quem') or ''} pediu acesso remoto a este computador pelo celular."
                            + (" O OpenSAC Assist (acesso remoto) foi aberto; a senha vale 2 horas." if r.get("id") else f"\n{r.get('erro')}"))
        return len(pedidos)

    def run(self) -> None:
        voltas = 0
        while not self.parar.is_set() and self.api.token:
            try:
                if self.registrar and voltas % 6 == 0:
                    self.api._chamar("/api/impressoras/registrar", "POST", {"computador": self.computador, "impressoras": []})
                voltas += 1
                self.uma_vez()
            except ErroApi:
                pass  # servidor fora do ar ou sessão vencida: tenta de novo na próxima volta
            self.parar.wait(INTERVALO)
