"""Produtos vinculados ao vendedor, como no original (Pessoas e Produtos > Ferramentas)."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.busca import _sem_acento
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, montar_grade, quadro

MOSTRAR = 300  # linhas desenhadas de uma vez; as ações valem para tudo o que o filtro achou
COLUNAS = [("codigo", "Código", 110, "w", False), ("descricao", "Descrição", 320, "w", True),
           ("fabricante", "Fabricante", 140, "w", False), ("grupo", "Grupo", 140, "w", False)]


class _ListaProdutos(ttk.Frame):
    """Filtro (texto, fabricante e grupo) + grade de produtos, com o total achado embaixo."""

    def __init__(self, mestre):
        super().__init__(mestre)
        self.produtos: list[dict] = []
        self.achados: list[dict] = []
        q, c = quadro(self, "Procurar", padding=8)
        q.pack(fill="x", padx=12, pady=(4, 0))
        self.var_texto, self.var_fabricante, self.var_grupo = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for col, texto in enumerate(("Código ou descrição", "Fabricante", "Grupo")):
            ttk.Label(c, text=texto, style="CardSuave.TLabel").grid(row=0, column=col, sticky="w", padx=(0, 8))
        self.entrada = ttk.Entry(c, textvariable=self.var_texto)
        self.entrada.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.cb_fabricante = ttk.Combobox(c, textvariable=self.var_fabricante, state="readonly", width=22)
        self.cb_fabricante.grid(row=1, column=1, padx=(0, 8))
        self.cb_grupo = ttk.Combobox(c, textvariable=self.var_grupo, state="readonly", width=22)
        self.cb_grupo.grid(row=1, column=2)
        c.columnconfigure(0, weight=1)
        self.rotulo = ttk.Label(self, style="Suave.TLabel")
        self.rotulo.pack(anchor="w", padx=14, side="bottom")
        self.grade = montar_grade(self, COLUNAS, selectmode="extended")
        self.grade.pack(fill="both", expand=True, padx=12, pady=6)
        self._espera = None
        for v in (self.var_texto, self.var_fabricante, self.var_grupo):
            v.trace_add("write", lambda *_a: self._agendar())

    def _agendar(self):
        if self._espera:
            self.after_cancel(self._espera)
        self._espera = self.after(180, self.filtrar)

    def definir(self, produtos: list[dict]) -> None:
        self.produtos = sorted(produtos, key=lambda p: p["descricao"])
        for cb, campo in ((self.cb_fabricante, "fabricante"), (self.cb_grupo, "grupo")):
            cb.config(values=["", *sorted({p[campo] for p in produtos if p.get(campo)})])
        self.filtrar()

    def filtrar(self) -> list[dict]:
        self._espera = None
        termos = _sem_acento(self.var_texto.get()).split()
        fabricante, grupo = self.var_fabricante.get(), self.var_grupo.get()
        self.achados = [p for p in self.produtos if (not fabricante or p.get("fabricante") == fabricante)
                        and (not grupo or p.get("grupo") == grupo)
                        and all(t in _sem_acento(f"{p['codigo']} {p['descricao']}") for t in termos)]
        self.grade.delete(*self.grade.get_children())
        for p in self.achados[:MOSTRAR]:
            self.grade.insert("", "end", iid=str(p["id"]), values=[p.get(c[0]) or "" for c in COLUNAS])
        n = len(self.achados)
        self.rotulo.config(text=f"{n} produto(s)" + (f", mostrando os {MOSTRAR} primeiros (os botões de “todos” valem para os {n})" if n > MOSTRAR else ""))
        return self.achados

    def selecionados(self) -> list[int]:
        return [int(i) for i in self.grade.selection()]


class JanelaEscolherProdutos(Janela):
    """Adicionar: marca um ou mais produtos, ou leva todos os que o filtro achou."""
    AJUDA = "pessoas"

    def __init__(self, app, produtos: list[dict], nome: str, ao_escolher):
        super().__init__(app, "Adicionar produtos ao vendedor", "860x540")
        self.minsize(760, 420)
        self.nome, self.ao_escolher = nome, ao_escolher
        rodape = ttk.Frame(self, padding=(12, 4, 12, 12))
        rodape.pack(fill="x", side="bottom")
        ttk.Button(rodape, text="✔ Adicionar os marcados", style="Primario.TButton", command=self.adicionar).pack(side="left")
        ttk.Button(rodape, text="＋ Adicionar todos da lista", command=self.adicionar_todos).pack(side="left", padx=6)
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        self.lista = _ListaProdutos(self)
        self.lista.pack(fill="both", expand=True, pady=(16, 0))
        self.lista.definir(produtos)
        self.lista.grade.bind("<Double-1>", lambda _e: self.adicionar())
        self.lista.grade.bind("<Return>", lambda _e: self.adicionar())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(60, self.lista.entrada.focus_set)

    def _levar(self, ids: list[int]) -> bool:
        if not ids:
            messagebox.showinfo(self.title(), "Marque ao menos um produto na lista.", parent=self)
            return False
        self.ao_escolher(ids)
        self.destroy()
        return True

    def adicionar(self) -> bool:
        return self._levar(self.lista.selecionados())

    def adicionar_todos(self) -> bool:
        ids = [p["id"] for p in self.lista.filtrar()]
        if ids and not messagebox.askyesno(self.title(), f"Vincular ao vendedor “{self.nome}” os {len(ids)} produtos listados?", parent=self):
            return False
        return self._levar(ids)


class JanelaProdutosVendedor(Janela):
    """Produtos vinculados ao vendedor: quem não tem a permissão de ver os não vinculados só acha e vende estes."""
    AJUDA = "pessoas"

    def __init__(self, app, vendedor_id: int | None = None):
        super().__init__(app, "Produtos vinculados ao vendedor", "860x560")
        self.minsize(780, 440)
        try:
            self.vendedores = [v for v in app.api.vendedores() if v.get("ativo", 1)]
            self.produtos = [p for p in app.api.produtos() if p.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            self.vendedores, self.produtos = [], []
        self.vinculados: set[int] = set()
        topo = ttk.Frame(self, padding=(14, 14, 14, 4))
        topo.pack(fill="x")
        ttk.Label(topo, text="Vendedor", style="Suave.TLabel").pack(side="left")
        self.cb = ttk.Combobox(topo, state="readonly", width=44, values=[f"{v['id']} · {v['nome']}" for v in self.vendedores])
        self.cb.pack(side="left", padx=8)
        self.cb.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        rodape = ttk.Frame(self, padding=(12, 4, 12, 12))
        rodape.pack(fill="x", side="bottom")
        for texto, acao in (("＋ Adicionar…", self.adicionar), ("－ Excluir marcados", self.excluir),
                            ("－ Excluir os da lista", self.excluir_lista), ("－ Excluir todos", self.excluir_todos)):
            ttk.Button(rodape, text=texto, command=acao).pack(side="left", padx=(0, 6))
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        self.lista = _ListaProdutos(self)
        self.lista.pack(fill="both", expand=True)
        self.lista.grade.bind("<Delete>", lambda _e: self.excluir())
        ids = [v["id"] for v in self.vendedores]
        if ids:
            self.cb.current(ids.index(vendedor_id) if vendedor_id in ids else 0)
            self.carregar()

    def _vendedor(self) -> dict | None:
        return self.vendedores[self.cb.current()] if self.cb.current() >= 0 else None

    def carregar(self) -> None:
        v = self._vendedor()
        try:
            self.vinculados = set(self.app.api.produtos_do_vendedor(v["id"])) if v else set()
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return
        self.lista.definir([p for p in self.produtos if p["id"] in self.vinculados])

    def _gravar(self, vincular=(), desvincular=()) -> int:
        v = self._vendedor()
        if v is None or not (vincular or desvincular):
            return 0
        try:
            r = self.app.api.vincular_produtos(v["id"], list(vincular), list(desvincular))
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return 0
        self.carregar()
        return r["vinculados"] + r["desvinculados"]

    def adicionar(self):
        v = self._vendedor()
        if v is None:
            messagebox.showinfo(self.title(), "Cadastre um vendedor primeiro.", parent=self)
            return None
        return JanelaEscolherProdutos(self.app, [p for p in self.produtos if p["id"] not in self.vinculados], v["nome"],
                                      lambda ids: self._gravar(vincular=ids))

    def excluir(self) -> int:
        return self._gravar(desvincular=self.lista.selecionados())

    def _excluir_varios(self, ids: list[int], pergunta: str) -> int:
        if not ids or not messagebox.askyesno(self.title(), pergunta, parent=self):
            return 0
        return self._gravar(desvincular=ids)

    def excluir_lista(self) -> int:
        ids = [p["id"] for p in self.lista.filtrar()]
        return self._excluir_varios(ids, f"Desvincular deste vendedor os {len(ids)} produtos listados?")

    def excluir_todos(self) -> int:
        return self._excluir_varios(sorted(self.vinculados), f"Desvincular deste vendedor todos os {len(self.vinculados)} produtos dele?")
