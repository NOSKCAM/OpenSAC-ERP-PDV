"""Filtros das listas de movimento (vendas, compras, devoluções, saídas), como os “Filtrar por…” do original."""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.telas.registro import _data_banco

LIMITE = 200  # primeira leva; “Mostrar mais” pede 5 vezes mais (não pesa no PC fraco e nada fica escondido)


class FiltroMovimento(ttk.Frame):
    """Filtrar por [campo] [texto] De [data] Até [data]. `campos`: [(nome para o servidor, rótulo)]."""

    def __init__(self, mestre, campos: list[tuple[str, str]], ao_buscar, estilo: str = "TLabel"):
        super().__init__(mestre, style="Plano.TFrame" if estilo != "TLabel" else "TFrame")
        self.campos, self.ao_buscar = campos, ao_buscar
        self.var_campo = tk.StringVar(value=campos[0][1])
        self.var_texto, self.var_de, self.var_ate = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(self, text="Filtrar por", style=estilo).pack(side="left", padx=(0, 6))
        cb = ttk.Combobox(self, textvariable=self.var_campo, state="readonly", width=max(len(r) for _c, r in campos) + 1, values=[r for _c, r in campos])
        cb.pack(side="left")
        self.entrada = ttk.Entry(self, textvariable=self.var_texto, width=22)
        self.entrada.pack(side="left", padx=(6, 14), fill="x", expand=True)
        entradas = [self.entrada]
        for rotulo, var in (("De", self.var_de), ("Até", self.var_ate)):
            ttk.Label(self, text=rotulo, style=estilo).pack(side="left", padx=(0, 6))
            entradas.append(ttk.Entry(self, textvariable=var, width=11))
            entradas[-1].pack(side="left", padx=(0, 10))
        for e in entradas:
            e.bind("<Return>", lambda _e: (self.ao_buscar(), "break")[1])
        ttk.Button(self, text="🔍 Localizar", command=self.ao_buscar).pack(side="left")
        ttk.Button(self, text="Mostrar todas", command=self.limpar).pack(side="left", padx=(6, 0))

    def definir(self, campo: str, texto: str = "", de: str = "", ate: str = "") -> None:
        self.var_campo.set(dict(self.campos)[campo])
        for var, valor in ((self.var_texto, texto), (self.var_de, de), (self.var_ate, ate)):
            var.set(valor)

    def limpar(self) -> None:
        self.definir(self.campos[0][0])
        self.ao_buscar()

    def consulta(self) -> dict | None:
        """{campo, texto, de, ate} para a API, ou None (com aviso) se a data não serve."""
        try:
            de, ate = _data_banco(self.var_de.get()), _data_banco(self.var_ate.get())
        except ValueError as e:
            messagebox.showinfo("Localizar", str(e), parent=self)
            return None
        return {"campo": next(c for c, r in self.campos if r == self.var_campo.get()), "texto": self.var_texto.get().strip(), "de": de, "ate": ate}


class MostrarMais(ttk.Label):
    """Rodapé da lista: diz quantas linhas há e, se ainda faltam, clicar nele traz mais. Outra busca volta à primeira leva."""

    def __init__(self, mestre, ao_buscar, estilo: str = "Suave.TLabel"):
        super().__init__(mestre, style=estilo)
        self.ao_buscar, self.limite, self.quantos, self.anterior, self.pediu = ao_buscar, LIMITE, 0, None, False
        self.bind("<Button-1>", lambda _e: self.mais())

    def da_consulta(self, consulta: dict) -> dict:
        """A consulta com o limite desta leva."""
        if not self.pediu and consulta != self.anterior:
            self.limite = LIMITE
        self.anterior, self.pediu = consulta, False
        return consulta | {"limite": self.limite}

    def mostrar(self, quantos: int, resto: str = "") -> None:
        self.quantos = quantos
        falta = quantos >= self.limite
        self.config(cursor="hand2" if falta else "",
                    text=(f"Mostrando {quantos} registros, os mais novos.  ▼ Mostrar mais" if falta else f"{quantos} registro(s)") + resto)

    def mais(self) -> None:
        if self.quantos >= self.limite:
            self.limite, self.pediu = self.limite * 5, True
            self.ao_buscar()
