"""Cadastro de tabelas de preço: nome, ajuste em % e preço fixo por produto."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal.busca import _sem_acento
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Grade,
    Janela,
    brl,
    ligar_ficha_produto,
    para_numero,
    quadro,
)

MAXIMO = 300  # linhas na tela; a busca acha o resto


class JanelaTabelasPreco(Janela):
    AJUDA = "tabelas"
    ATALHOS_TELA = [("Duplo clique no preço", "Definir preço fixo (vazio = seguir o ajuste)"),
                    ("Ctrl + S", "Salvar nome e ajuste")]

    def __init__(self, app):
        super().__init__(app, "Tabelas de preço", "900x560")
        self.minsize(760, 480)
        self.atual: dict | None = None
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        q, esq = quadro(self, "Tabelas")
        q.grid(row=0, column=0, sticky="ns", padx=(12, 6), pady=12)
        self.lista = tk.Listbox(esq, width=24, activestyle="none", exportselection=False, relief="flat", highlightthickness=1)
        self.lista.pack(fill="y", expand=True)
        self.lista.bind("<<ListboxSelect>>", lambda _e: self.escolher())
        ttk.Button(esq, text="＋ Nova tabela", command=self.nova).pack(fill="x", pady=(8, 0))
        ttk.Button(esq, text="Excluir", command=self.excluir).pack(fill="x", pady=(4, 0))

        q, dir_ = quadro(self, "Tabela")
        q.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=12)
        dir_.columnconfigure(0, weight=1)
        dir_.rowconfigure(1, weight=1)
        topo = ttk.Frame(dir_, style="Plano.TFrame")
        topo.grid(row=0, column=0, sticky="ew")
        suave = dict(style="CardSuave.TLabel")
        ttk.Label(topo, text="Nome", **suave).grid(row=0, column=0, sticky="w")
        ttk.Label(topo, text="Ajuste % (ex.: -10)", **suave).grid(row=0, column=1, sticky="w", padx=12)
        self.var_nome, self.var_ajuste, self.var_ativa = tk.StringVar(), tk.StringVar(value="0"), tk.BooleanVar(value=True)
        topo.columnconfigure(0, weight=1)
        ttk.Entry(topo, textvariable=self.var_nome).grid(row=1, column=0, sticky="ew")
        ttk.Entry(topo, textvariable=self.var_ajuste, width=10).grid(row=1, column=1, padx=12)
        ttk.Checkbutton(topo, text="Ativa", variable=self.var_ativa).grid(row=1, column=2)
        ttk.Button(topo, text="Salvar", style="Primario.TButton", command=self.salvar).grid(row=1, column=3, padx=(12, 0))
        self.bind("<Control-s>", lambda _e: (self.salvar(), "break")[1])
        ttk.Label(topo, text="Procurar produto (código ou nome)", **suave).grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.var_busca, self._espera = tk.StringVar(), None
        ttk.Entry(topo, textvariable=self.var_busca).grid(row=3, column=0, sticky="ew")
        self.rotulo_qtd = ttk.Label(topo, text="", **suave)
        self.rotulo_qtd.grid(row=3, column=1, columnspan=3, sticky="w", padx=12)
        self.var_busca.trace_add("write", lambda *_: self._busca_mudou())
        cols = ("codigo", "descricao", "base", "fixo", "preco")
        self.arvore = Grade(dir_, columns=cols, show="headings", selectmode="browse")
        for col, texto, larg, anc in zip(cols, ("Código", "Produto", "Preço normal", "Preço fixo", "Preço na tabela"),
                                         (80, 250, 100, 100, 110), "wweee"):
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "descricao")
        self.arvore.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        self.arvore.bind("<Double-1>", lambda _e: self.preco_fixo())
        ligar_ficha_produto(self.arvore, app, duplo=False)  # aqui o duplo clique já edita; cadastro no botão direito
        self.arvore.bind("<Return>", lambda _e: self.preco_fixo())
        self.tabelas: list[dict] = []
        self.carregar()

    def carregar(self, selecionar: int | None = None):
        try:
            self.tabelas = self.app.api.tabelas_preco()
        except ErroApi as e:
            messagebox.showerror("Tabelas", str(e), parent=self)
            return
        self.lista.delete(0, "end")
        for t in self.tabelas:
            self.lista.insert("end", t["nome"] + ("" if t["ativo"] else " (inativa)"))
        alvo = next((i for i, t in enumerate(self.tabelas) if t["id"] == selecionar), 0 if self.tabelas else None)
        if alvo is not None:
            self.lista.selection_set(alvo)
            self.escolher()

    def escolher(self):
        sel = self.lista.curselection()
        if not sel:
            return
        try:
            self.atual = self.app.api.tabela_preco(self.tabelas[sel[0]]["id"])
        except ErroApi as e:
            messagebox.showerror("Tabelas", str(e), parent=self)
            return
        t = self.atual
        self.var_nome.set(t["nome"])
        self.var_ajuste.set(f"{num_txt(t['ajuste_pct'])}".replace(".", ","))
        self.var_ativa.set(bool(t["ativo"]))
        self.mostrar_produtos()

    def mostrar_produtos(self) -> int:
        """Só os primeiros MAXIMO que batem com a busca: milhares de linhas de uma vez travam computador fraco."""
        if not self.atual:
            return 0
        palavras = _sem_acento(self.var_busca.get()).split()
        achados = [p for p in self.atual["produtos"]
                   if all(x in _sem_acento(f"{p['codigo']} {p['descricao']}") for x in palavras)]
        self.arvore.delete(*self.arvore.get_children())
        for p in achados[:MAXIMO]:
            self.arvore.insert("", "end", iid=str(p["produto_id"]), values=(
                p["codigo"], p["descricao"], brl(p["base"]), brl(p["fixo"]) if p["fixo"] is not None else "", brl(p["preco"])))
        self.rotulo_qtd.config(text=f"{len(achados)} produto(s)" if len(achados) <= MAXIMO
                               else f"{MAXIMO} de {len(achados)}: digite para achar o resto")
        return len(achados)

    def _busca_mudou(self) -> None:
        if self._espera:
            self.after_cancel(self._espera)
        self._espera = self.after(200, self.mostrar_produtos)

    def nova(self):
        nome = simpledialog.askstring("Nova tabela", "Nome da tabela (ex.: Atacado):", parent=self)
        if not nome:
            return None
        try:
            novo = self.app.api.salvar_tabela_preco(nome, 0)
        except ErroApi as e:
            messagebox.showerror("Tabelas", str(e), parent=self)
            return None
        self.carregar(novo)
        return novo

    def salvar(self) -> bool:
        if not self.atual:
            return False
        try:
            self.app.api.salvar_tabela_preco(self.var_nome.get(), para_numero(self.var_ajuste.get() or "0"),
                                             self.atual["id"], self.var_ativa.get())
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Tabelas", str(e), parent=self)
            return False
        self.carregar(self.atual["id"])
        return True

    def preco_fixo(self, valor: str | None = None) -> bool:
        sel = self.arvore.selection()
        if not sel or not self.atual:
            return False
        if valor is None:
            valor = simpledialog.askstring("Preço fixo", "Preço fixo desta tabela (vazio = seguir o ajuste em %):", parent=self)
            if valor is None:
                return False
        try:
            self.app.api.definir_precos_tabela(self.atual["id"], {sel[0]: para_numero(valor) if valor.strip() else None})
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Tabelas", str(e), parent=self)
            return False
        self.escolher()
        return True

    def excluir(self) -> bool:
        if not self.atual or not messagebox.askyesno("Excluir", f"Excluir a tabela '{self.atual['nome']}'?", parent=self):
            return False
        try:
            self.app.api.excluir_tabela_preco(self.atual["id"])
        except ErroApi as e:
            messagebox.showerror("Tabelas", str(e), parent=self)
            return False
        self.atual = None
        self.carregar()
        return True
