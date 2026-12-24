"""Janela Exportar dados (manual: Tipo de exportação + Seleção de campos para exportação)."""
import tkinter as tk
from tkinter import ttk

from opensac_terminal.telas.base import COR, emoldurar

TEXTO, PADRAO = "texto", "padrao"


class DialogoExportar(tk.Toplevel):
    """Escolhe arquivo texto (marca os campos) ou arquivo padrão (tudo, para importar em outro computador).
    Depois de fechar: `self.resultado` = (TEXTO, [(chave, rótulo)...]) ou (PADRAO, []) ou None (cancelou)."""

    def __init__(self, mestre, titulo: str, campos: list[tuple[str, str]], com_padrao: bool = True,
                 quantos: int | None = None):
        super().__init__(mestre)
        self.title(f"Exportar dados · {titulo}")
        self.transient(mestre)
        self.configure(background=COR["fundo"])
        emoldurar(self)
        self.campos, self.resultado = campos, None
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        if quantos is not None:
            ttk.Label(corpo, text=f"{quantos} registro(s) da lista atual", style="Suave.TLabel").pack(anchor="w", pady=(0, 6))
        self.var_tipo = tk.StringVar(value=TEXTO)
        tipo = ttk.LabelFrame(corpo, text="Tipo de exportação", padding=8)
        tipo.pack(fill="x")
        ttk.Radiobutton(tipo, text="Arquivo texto (abre no Excel; escolha os campos)", value=TEXTO,
                        variable=self.var_tipo, command=self._tipo).pack(anchor="w")
        if com_padrao:
            ttk.Radiobutton(tipo, text="Arquivo padrão (para importar no OpenSAC de outro computador)", value=PADRAO,
                            variable=self.var_tipo, command=self._tipo).pack(anchor="w")
        self.quadro_campos = ttk.LabelFrame(corpo, text="Campos para exportar", padding=8)
        self.quadro_campos.pack(fill="both", expand=True, pady=8)
        self.lista = tk.Listbox(self.quadro_campos, selectmode="multiple", height=min(14, max(len(campos), 4)),
                                exportselection=False, activestyle="none",
                                background=COR["card"], foreground=COR["texto"], selectbackground=COR["acento"],
                                selectforeground="#ffffff", highlightthickness=0)
        for _chave, rotulo in campos:
            self.lista.insert("end", rotulo)
        self.lista.selection_set(0, "end")
        rolagem = ttk.Scrollbar(self.quadro_campos, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=rolagem.set)
        self.lista.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="left", fill="y")
        marcar = ttk.Frame(self.quadro_campos)
        marcar.pack(side="left", fill="y", padx=(8, 0))
        ttk.Button(marcar, text="Todos", command=lambda: self.lista.selection_set(0, "end")).pack(fill="x")
        ttk.Button(marcar, text="Nenhum", command=lambda: self.lista.selection_clear(0, "end")).pack(fill="x", pady=4)
        botoes = ttk.Frame(corpo)
        botoes.pack(fill="x")
        self.aviso = ttk.Label(botoes, style="Suave.TLabel")
        self.aviso.pack(side="left")
        ttk.Button(botoes, text="✕ Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(botoes, text="⇩ Exportar", style="Primario.TButton", command=self.ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Return>", lambda _e: self.ok())

    def _tipo(self):
        estado = "normal" if self.var_tipo.get() == TEXTO else "disabled"
        self.lista.configure(state=estado)

    def ok(self):
        if self.var_tipo.get() == PADRAO:
            self.resultado = (PADRAO, [])
        else:
            escolhidos = [self.campos[i] for i in self.lista.curselection()]
            if not escolhidos:
                self.aviso.config(text="Marque pelo menos um campo.")
                return
            self.resultado = (TEXTO, escolhidos)
        self.destroy()


def perguntar(mestre, titulo, campos, com_padrao=True, quantos=None):
    """Abre o diálogo e espera; devolve o resultado (ou None)."""
    d = DialogoExportar(mestre, titulo, campos, com_padrao, quantos)
    d.grab_set()
    mestre.wait_window(d)
    return d.resultado
