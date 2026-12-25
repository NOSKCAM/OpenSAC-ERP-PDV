"""Pergunta rápida do primeiro acesso: visual como no original ou com o que o OpenSAC trouxe de novo.

Só entra aqui o que é aparência e jeito de digitar, guardado neste computador: nada disso toca no banco de dados.
Respondida uma vez, não volta; depois muda em Configurações locais > Original × OpenSAC.
"""
import tkinter as tk
from tkinter import ttk

from opensac_terminal.opcoes_locais import NOVIDADES, opcao
from opensac_terminal.telas.base import Janela, ler_config, quadro, salvar_config


def falta_responder() -> bool:
    return not ler_config().get("visual_escolhido")


class JanelaEscolhaVisual(Janela):
    ABRE_SEM_SERVIDOR = True
    AJUDA = "config_local"

    def __init__(self, app, ao_fechar=None):
        super().__init__(app, "Escolha o visual", "600x470")
        self.minsize(560, 450)
        self.ao_fechar = ao_fechar
        cfg = ler_config()
        self.vars = {k: tk.BooleanVar(value=bool(opcao(k, cfg))) for k, _r, _p in NOVIDADES}
        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        self.botao = ttk.Button(rodape, text="Igual ao original", style="Primario.TButton", command=lambda: self.responder(False))
        self.botao.pack(side="left")
        ttk.Button(rodape, text="Tudo novo", command=lambda: self.responder(True)).pack(side="left", padx=8)
        ttk.Button(rodape, text="Usar só o que marquei", command=self.responder).pack(side="right")
        q, c = quadro(self, "Como você quer o programa?")
        q.pack(fill="both", expand=True, padx=12, pady=(18, 10))
        ttk.Label(c, text="Escolha com um clique, ou marque só o que quiser. É só aparência: não muda nada nos seus dados.",
                  style="CardSuave.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(0, 8))
        for chave, rotulo, _p in NOVIDADES:
            ttk.Checkbutton(c, text=rotulo, variable=self.vars[chave]).pack(anchor="w", pady=1)
        ttk.Label(c, text="Esta pergunta aparece uma vez só. Para mudar depois: Ferramentas > Configurações locais > Original × OpenSAC.",
                  style="CardSuave.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(10, 0))
        self.bind("<Escape>", lambda _e: self.destroy())  # fechou sem responder: pergunta de novo na próxima entrada

    def responder(self, tudo: bool | None = None) -> None:
        """tudo: True liga todas, False desliga todas, None vale o que está marcado."""
        salvar_config(visual_escolhido=True, **{k: bool(v.get() if tudo is None else tudo) for k, v in self.vars.items()})
        self.destroy()

    def destroy(self) -> None:
        continuar, self.ao_fechar = self.ao_fechar, None
        super().destroy()
        if continuar:
            continuar()
