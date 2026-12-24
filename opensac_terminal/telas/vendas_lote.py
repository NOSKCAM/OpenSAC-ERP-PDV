"""Vendas > Relatórios: Pedidos diversos (vários pedidos num PDF) e Romaneio de carga e entrega, das vendas
concluídas do período e dos filtros escolhidos."""
import tempfile
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.contas import _Dialogo

TITULOS = {"pedidos": "Pedidos diversos", "romaneio": "Romaneio de carga e entrega"}


class DialogoVendasLote(_Dialogo):
    def __init__(self, janela, app, tipo: str):
        super().__init__(janela, TITULOS[tipo])
        self.app, self.tipo = app, tipo
        hoje = date.today().strftime("%d/%m/%Y")
        self.var_de, ent = self.campo(0, 0, "De (dd/mm/aaaa)", hoje, largura=12)
        ent.focus_set()
        self.var_ate, _e = self.campo(0, 1, "Até", hoje, largura=12)
        try:
            self.vendedores = {v["nome"]: v["id"] for v in app.api.vendedores()}
        except ErroApi:
            self.vendedores = {}
        ttk.Label(self.c, text="Vendedor", style="CardSuave.TLabel").grid(row=2, column=0, sticky="w")
        self.cb_vendedor = ttk.Combobox(self.c, values=["(todos)", *self.vendedores], state="readonly", width=20)
        self.cb_vendedor.current(0)
        self.cb_vendedor.grid(row=3, column=0, sticky="ew", padx=(0, 10), pady=(0, 8))
        self.var_grupo, _e = self.campo(2, 1, "Grupo de clientes", largura=18)
        self.var_localidade, _e = self.campo(4, 0, "Localidade (cidade)", largura=18)
        self.var_uf, _e = self.campo(4, 1, "UF", largura=6)
        dica = ("Uma entrega por venda, em ordem de cidade e bairro, e a carga total no fim." if tipo == "romaneio"
                else "Cada pedido sai numa folha do mesmo PDF.")
        ttk.Label(self.c, text=dica + " Só vendas concluídas.", style="CardSuave.TLabel").grid(
            row=6, column=0, columnspan=2, sticky="w")
        self.var_sem_valores = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.c, text="Sem os valores (só o que foi levado)", variable=self.var_sem_valores,
                        style="Card.TCheckbutton").grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def filtros(self) -> dict:
        from opensac_terminal.telas.registro import _data_banco
        return {"de": _data_banco(self.var_de.get()), "ate": _data_banco(self.var_ate.get()),
                "vendedor_id": self.vendedores.get(self.cb_vendedor.get(), ""), "grupo_clientes": self.var_grupo.get().strip(),
                "localidade": self.var_localidade.get().strip(), "uf": self.var_uf.get().strip().upper(),
                "sem_valores": "1" if self.var_sem_valores.get() else ""}

    def ok(self, abrir=None):
        from opensac_terminal.telas.base import abrir_arquivo
        try:
            f = self.filtros()
            dados = self.app.api.vendas_em_lote(self.tipo, f.pop("de"), f.pop("ate"), **f)
        except (ValueError, ErroApi) as e:
            messagebox.showinfo(self.title(), str(e), parent=self)
            return
        arq = Path(tempfile.gettempdir()) / f"opensac-{self.tipo}.pdf"
        arq.write_bytes(dados)
        (abrir or abrir_arquivo)(str(arq))
        self.resultado = arq
        self.destroy()
