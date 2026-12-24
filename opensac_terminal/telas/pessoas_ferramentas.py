"""Pessoas > Ferramentas: unificar cadastro repetido e ligar clientes a um vendedor (como no original)."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, montar_grade, quadro

_RESUMO = (("nome", "Nome"), ("nome_usual", "Nome usual"), ("documento", "CPF/CNPJ"), ("logradouro", "Logradouro"),
           ("bairro", "Bairro"), ("localidade", "Localidade"))


class JanelaUnificarPessoas(Janela):
    AJUDA = "pessoas"

    def __init__(self, app, manter: int | None = None, ao_concluir=None):
        super().__init__(app, "Unificar cadastro de pessoa duplicado", "820x470")
        self.minsize(760, 440)
        self.ao_concluir = ao_concluir
        ttk.Label(self, style="Suave.TLabel", wraplength=780, justify="left",
                  text="Use só quando a MESMA pessoa foi cadastrada duas vezes sem querer. O programa nunca faz isso sozinho. "
                       "As vendas, compras, contas e cheques do repetido passam para o que fica, e o repetido é excluído. "
                       "Nome, nome usual ou endereço diferentes: não unifica. Não tem volta: faça um backup antes.").pack(fill="x", padx=14, pady=(26, 4))
        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True, padx=8)
        self.fichas: dict[str, dict | None] = {"manter": None, "excluir": None}
        self.codigos = {k: tk.StringVar() for k in self.fichas}
        self.dados: dict[str, dict[str, ttk.Label]] = {}
        for col, (chave, titulo) in enumerate((("manter", "Cadastro que FICA"), ("excluir", "Cadastro repetido (será EXCLUÍDO)"))):
            corpo.columnconfigure(col, weight=1, uniform="u")
            self._lado(corpo, col, chave, titulo)
        corpo.rowconfigure(0, weight=1)
        self.var_ciente = tk.BooleanVar(value=False)
        ttk.Checkbutton(self, text="Estou ciente de que o cadastro repetido será excluído", variable=self.var_ciente,
                        command=self._estado).pack(anchor="w", padx=16, pady=4)
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        self.bt_unificar = ttk.Button(rodape, text="✔ Unificar", style="Primario.TButton", command=self.unificar)
        self.bt_unificar.pack(side="right", padx=8)
        if manter:
            self.definir("manter", manter)
        self._estado()

    def _lado(self, pai, col: int, chave: str, titulo: str) -> None:
        q, c = quadro(pai, titulo)
        q.grid(row=0, column=col, sticky="nsew", padx=6, pady=(8, 6))
        linha = ttk.Frame(c, style="Plano.TFrame")
        linha.pack(fill="x", pady=(0, 6))
        ttk.Label(linha, text="Código", style="CardSuave.TLabel").pack(side="left")
        ent = ttk.Entry(linha, textvariable=self.codigos[chave], width=8, justify="right")
        ent.pack(side="left", padx=6)
        for ev in ("<Return>", "<FocusOut>"):
            ent.bind(ev, lambda _e, k=chave: self.definir(k, self.codigos[k].get()))
        ttk.Button(linha, text="…", width=2, style="Mini.TButton", command=lambda: self.procurar(chave)).pack(side="left")
        self.dados[chave] = {}
        for campo, rotulo in _RESUMO:
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").pack(anchor="w")
            self.dados[chave][campo] = ttk.Label(c, text="", style="Caixa.TLabel", anchor="w")
            self.dados[chave][campo].pack(fill="x")

    def procurar(self, chave: str):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        try:
            todas = self.app.api.pessoas()
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return None
        return JanelaLocalizarPessoa(self.app, "pessoa", lambda p: self.definir(chave, p["id"]), dados=todas)

    def definir(self, chave: str, codigo) -> bool:
        texto = str(codigo or "").strip()
        ficha = self.fichas[chave]
        if ficha and str(ficha["id"]) == texto:
            return True
        ficha = None
        if texto:
            try:
                ficha = self.app.api.pessoa(int(texto)) if texto.isdigit() else None
            except ErroApi:
                ficha = None
            if ficha is None:
                messagebox.showinfo(self.title(), f"A pessoa {texto} não existe.", parent=self)
        self.fichas[chave] = ficha
        self.codigos[chave].set(str(ficha["id"]) if ficha else "")
        for campo, rotulo in self.dados[chave].items():
            rotulo.config(text=str((ficha or {}).get(campo) or ""))
        self.var_ciente.set(False)
        self._estado()
        return ficha is not None

    def _estado(self) -> None:
        pronto = all(self.fichas.values()) and self.var_ciente.get()
        self.bt_unificar.state(["!disabled"] if pronto else ["disabled"])

    def unificar(self) -> bool:
        try:
            r = self.app.api.unificar_pessoas(self.fichas["manter"]["id"], self.fichas["excluir"]["id"])
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return False
        messagebox.showinfo(self.title(), f"Pronto: {r['excluida']} foi unificado em {r['id']} · {r['nome']}.\n"
                                          f"{r['movidos']} registro(s) passaram para ele.", parent=self)
        self.destroy()
        if hasattr(self.app, "cadastros_mudaram"):
            self.app.cadastros_mudaram()
        if self.ao_concluir:
            self.ao_concluir()
        return True


class JanelaVendedorClientes(Janela):
    """Clientes vinculados ao vendedor: ao escolher um deles em Vendas, o vendedor já vem preenchido."""
    AJUDA = "pessoas"

    def __init__(self, app, da_lista: list[int] | None = None, vendedor_id: int | None = None):
        super().__init__(app, "Clientes vinculados ao vendedor", "760x500")
        self.minsize(700, 420)
        self.da_lista = da_lista or []  # números de cadastro dos clientes que estão na lista de Pessoas
        try:
            self.vendedores = [v for v in app.api.vendedores() if v.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            self.vendedores = []
        topo = ttk.Frame(self, padding=(14, 12, 14, 4))
        topo.pack(fill="x")
        ttk.Label(topo, text="Vendedor", style="Suave.TLabel").pack(side="left")
        self.cb = ttk.Combobox(topo, state="readonly", width=44, values=[f"{v['id']} · {v['nome']}" for v in self.vendedores])
        self.cb.pack(side="left", padx=8)
        self.cb.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        rodape = ttk.Frame(self, padding=(12, 0, 12, 12))
        rodape.pack(fill="x", side="bottom")
        self.rotulo = ttk.Label(self, style="Suave.TLabel")
        self.rotulo.pack(anchor="w", padx=14, side="bottom")
        self.grade = montar_grade(self, [("id", "Código", 80, "center", False), ("nome", "Nome", 300, "w", True),
                                         ("localidade", "Localidade", 180, "w", False)], selectmode="extended")
        self.grade.pack(fill="both", expand=True, padx=12, pady=6)
        for texto, acao in (("＋ Adicionar", self.adicionar), ("＋ Todos da lista de Pessoas", self.adicionar_lista),
                            ("－ Excluir", self.excluir), ("－ Excluir todos", self.excluir_todos)):
            ttk.Button(rodape, text=texto, command=acao).pack(side="left", padx=(0, 6))
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        ids = [v["id"] for v in self.vendedores]
        if self.vendedores:
            self.cb.current(ids.index(vendedor_id) if vendedor_id in ids else 0)
            self.carregar()

    def _vendedor(self) -> int | None:
        return self.vendedores[self.cb.current()]["id"] if self.cb.current() >= 0 else None

    def carregar(self) -> None:
        try:
            clientes = [c for c in self.app.api.clientes() if c.get("vendedor_vinculado") == self._vendedor() and c.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return
        self.grade.delete(*self.grade.get_children())
        for c in clientes:
            self.grade.insert("", "end", iid=str(c["id"]), values=(c["id"], c["nome"], c.get("localidade") or ""))
        self.rotulo.config(text=f"{len(clientes)} cliente(s) vinculado(s)")

    def _gravar(self, vendedor: int | None, ids: list[int]) -> int:
        if self._vendedor() is None or not ids:
            return 0
        try:
            n = self.app.api.vincular_vendedor(vendedor, ids)
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return 0
        self.carregar()
        if hasattr(self.app, "cadastros_mudaram"):
            self.app.cadastros_mudaram()
        return n

    def adicionar(self):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        return JanelaLocalizarPessoa(self.app, "cliente", lambda p: self._gravar(self._vendedor(), [p["id"]]))

    def adicionar_lista(self) -> int:
        if not self.da_lista:
            messagebox.showinfo(self.title(), "Não há clientes na lista de Pessoas.", parent=self)
            return 0
        if not messagebox.askyesno(self.title(), f"Vincular a este vendedor os {len(self.da_lista)} cliente(s) que estão na lista de "
                                                 "Pessoas? (Use o filtro de lá para escolher quais.)", parent=self):
            return 0
        return self._gravar(self._vendedor(), self.da_lista)

    def excluir(self) -> int:
        return self._gravar(None, [int(i) for i in self.grade.selection()])

    def excluir_todos(self) -> int:
        ids = [int(i) for i in self.grade.get_children()]
        if not ids or not messagebox.askyesno(self.title(), f"Desvincular os {len(ids)} cliente(s) deste vendedor?", parent=self):
            return 0
        return self._gravar(None, ids)
