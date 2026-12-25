"""Contatos e referências do cliente: duas listas pequenas dentro do cadastro."""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal.telas.base import Grade, para_numero


class PainelEmbalagens(ttk.Frame):
    """Aba "Embalagens" do produto: fardo, caixa, saco... e como o produto aparece por padrão na venda."""

    def __init__(self, mestre, app):
        super().__init__(mestre, style="Plano.TFrame", padding=10)
        self.app, self.lista, self.base = app, [], "UN"
        ttk.Label(self, text="Quanto cabe em cada embalagem, na unidade do produto. Ex.: produto em G (vendido por grama): "
                       "Tubo = 3000; Caixa = 18000 (6 tubos). Ex.: produto em UN: Fardo = 6.",
                  style="CardSuave.TLabel", wraplength=520).grid(row=0, column=0, columnspan=2, sticky="w")
        self.arvore = Grade(self, columns=("nome", "fator", "preco"), show="headings", height=5, selectmode="browse")
        self.arvore.ordenavel = False  # os itens são guardados pela posição da linha
        for nome, rotulo, larg in (("nome", "Embalagem", 160), ("fator", "Unidades dentro", 150), ("preco", "Preço (opcional)", 150)):
            self.arvore.heading(nome, text=rotulo, anchor="w")
            self.arvore.column(nome, width=larg, anchor="w")
        self.arvore.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 4))
        form = ttk.Frame(self, style="Plano.TFrame")
        form.grid(row=2, column=0, columnspan=2, sticky="w")
        self.vars = {c: tk.StringVar() for c in ("nome", "fator", "preco")}
        self.entradas = []
        for rotulo, chave, larg in (("Nome", "nome", 12), ("Unidades dentro", "fator", 8), ("Preço", "preco", 9)):
            ttk.Label(form, text=rotulo, style="CardSuave.TLabel").pack(side="left", padx=(0, 4))
            e = ttk.Entry(form, textvariable=self.vars[chave], width=larg)
            e.pack(side="left", padx=(0, 8))
            self.entradas.append(e)
        self.botoes = [ttk.Button(form, text="＋ Adicionar", command=self.adicionar),
                       ttk.Button(form, text="Remover", command=self.remover)]
        for b in self.botoes:
            b.pack(side="left", padx=2)
        ttk.Label(self, text="Na venda, este produto aparece por padrão em", style="CardSuave.TLabel").grid(
            row=3, column=0, sticky="w", pady=(14, 0))
        self.var_padrao = tk.StringVar()
        self.cb_padrao = ttk.Combobox(self, textvariable=self.var_padrao, state="disabled", width=14)
        self.cb_padrao.grid(row=3, column=1, sticky="w", padx=8, pady=(14, 0))
        self.habilitar(False)

    def habilitar(self, sim: bool):
        for w in self.entradas + self.botoes:
            w.state(["!disabled"] if sim else ["disabled"])
        self.cb_padrao.state(["!disabled", "readonly"] if sim else ["disabled"])

    def carregar(self, produto: dict | None):
        self.lista = [dict(e) for e in (produto or {}).get("embalagens", [])]
        self.base = ((produto or {}).get("unidade") or "UN").upper()
        self._desenhar((produto or {}).get("venda_padrao") or self.base)

    def definir_base(self, unidade: str):
        self.base = (unidade or "UN").strip().upper() or "UN"
        self._desenhar(self.var_padrao.get())

    def _desenhar(self, padrao: str):
        self.arvore.delete(*self.arvore.get_children())
        for e in self.lista:
            self.arvore.insert("", "end", values=(e["nome"], f"{num_txt(e['fator'])}".replace(".", ","),
                                                  f"{e['preco']:.2f}".replace(".", ",") if e["preco"] else ""))
        nomes = [self.base] + [e["nome"] for e in self.lista]
        self.cb_padrao.config(values=nomes)
        self.var_padrao.set(padrao if padrao in nomes else self.base)

    def adicionar(self) -> bool:
        try:
            nome = self.vars["nome"].get().strip().upper()
            fator = para_numero(self.vars["fator"].get())
            preco = para_numero(self.vars["preco"].get()) if self.vars["preco"].get().strip() else 0.0
        except ValueError:
            messagebox.showinfo("Embalagens", "Use números em 'Unidades dentro' e em 'Preço'.", parent=self.winfo_toplevel())
            return False
        if not nome or fator <= 0 or nome == self.base or any(e["nome"] == nome for e in self.lista):
            messagebox.showinfo("Embalagens", f"Informe um nome novo (diferente de {self.base}) e quantas unidades "
                                "cabem na embalagem.", parent=self.winfo_toplevel())
            return False
        self.lista.append({"nome": nome, "fator": fator, "preco": preco})
        self.lista.sort(key=lambda e: e["fator"])
        for v in self.vars.values():
            v.set("")
        self._desenhar(self.var_padrao.get())
        return True

    def remover(self):
        sel = self.arvore.selection()
        if sel:
            del self.lista[self.arvore.index(sel[0])]
            self._desenhar(self.var_padrao.get())

    def dados(self) -> tuple[list[dict], str]:
        padrao = self.var_padrao.get()
        return self.lista, "" if padrao == self.base else padrao
