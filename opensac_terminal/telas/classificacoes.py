"""Listas simples: fabricantes e grupos de produtos; profissões, grupos de pessoas, localidades e países.
Mostra quantos produtos/pessoas usam cada nome; criar, renomear (junta nomes iguais), excluir."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, montar_grade
from opensac_terminal.telas.contas import _Dialogo

NOMES = {"fabricante": ("Fabricantes", "fabricante"), "grupo": ("Grupos de produtos", "grupo"),
         "profissao": ("Profissões", "profissão"), "grupo_pessoa": ("Grupos de pessoas", "grupo"),
         "localidade": ("Localidades (cidades)", "localidade"), "pais": ("Países", "país")}
DAS_PESSOAS = {"profissao", "grupo_pessoa", "localidade", "pais"}


class JanelaClassificacoes(Janela):
    AJUDA = "classificacoes"
    MENU_REGISTRO = True  # botão direito: Primeiro/Anterior/Próximo/Último, Novo, Alterar, Excluir, Atualizar
    ATALHOS_TELA = [("Ctrl + Insert", "Novo"), ("F2", "Renomear"), ("Delete", "Excluir")]

    def __init__(self, app, tipo: str = "grupo", escolher=None):
        self.tipo, self.escolher = tipo, escolher  # escolher(nome): “…” do cadastro — duplo clique/Enter devolve o nome
        self.titulo, self.um = NOMES[tipo]
        super().__init__(app, self.titulo, "640x500")
        botoes = [("＋ Novo", self.novo, "novo"), ("✎ Renomear (F2)", self.renomear, "ren"), None, ("Excluir", self.excluir, "exc")]
        if tipo == "localidade":  # manual: localidade tem Unidade federativa e País (o país vem da UF)
            botoes[2:2] = [("UF… (F3)", self.definir_uf, "uf")]
            self.bind("<F3>", lambda _e: self.definir_uf())
        self.barra(botoes)
        self.quem = "pessoas" if tipo in DAS_PESSOAS else "produtos"
        colunas = [("codigo", "Código", 70, "e", False), ("nome", "Nome", 320, "w", True)]
        if tipo == "localidade":
            colunas += [("uf", "UF", 50, "center", False), ("pais", "País", 120, "w", False)]
        self.arvore = montar_grade(self, colunas + [("produtos", self.quem.title(), 100, "e", False)])
        self.arvore.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        self.bind("<Control-Insert>", lambda _e: (self.novo(), "break")[1])
        self.bind("<F2>", lambda _e: self.renomear())
        self.arvore.bind("<Delete>", lambda _e: self.excluir())
        self.arvore.bind("<Double-1>", lambda _e: self.usar() if self.escolher else self.renomear())
        if escolher:
            self.title(f"{self.titulo}: escolha um (duplo clique ou Enter)")
            self.arvore.bind("<Return>", lambda _e: self.usar())
        self.carregar()
        filhos = self.arvore.get_children()
        if filhos:
            self.arvore.selection_set(filhos[0]); self.arvore.focus(filhos[0]); self.arvore.focus_set()

    def usar(self) -> bool:
        """Devolve o escolhido para o campo que abriu esta lista e fecha."""
        nome = self._nome()
        if not nome or not self.escolher:
            return False
        self.escolher(nome)
        self.destroy()
        return True

    def carregar(self):
        self.arvore.delete(*self.arvore.get_children())
        try:
            for i, c in enumerate(self.app.api.classificacoes(self.tipo)):
                meio = (c.get("uf", ""), c.get("pais", "")) if self.tipo == "localidade" else ()
                self.arvore.insert("", "end", iid=str(i), values=(c.get("codigo", ""), c["nome"], *meio, c["produtos"]))
        except ErroApi as e:
            messagebox.showerror(self.titulo, str(e), parent=self)

    def _nome(self) -> str | None:
        sel = self.arvore.selection()
        return str(self.arvore.item(sel[0], "values")[1]) if sel else None

    def _executar(self, funcao, *args) -> bool:
        try:
            funcao(*args)
        except ErroApi as e:
            messagebox.showinfo(self.titulo, str(e), parent=self)
            return False
        self.carregar()
        return True

    def novo(self):
        nome = simpledialog.askstring(self.titulo, f"Nome do novo {self.um}:", parent=self)
        return bool(nome) and self._executar(self.app.api.classificacao_nova, self.tipo, nome)

    def definir_uf(self, uf: str | None = None):
        """Localidade: informa a sigla da UF; o país vem do cadastro de unidades federativas."""
        nome = self._nome()
        if nome is None:
            messagebox.showinfo(self.titulo, f"Escolha uma {self.um} na lista.", parent=self)
            return False
        if uf is None:
            atual = str(self.arvore.item(self.arvore.selection()[0], "values")[2])
            uf = simpledialog.askstring(self.titulo, f"Sigla da UF de “{nome}” (ex.: PE; vazio tira a UF):",
                                        initialvalue=atual, parent=self)
            if uf is None:
                return False
        return self._executar(self.app.api.localidade_uf, nome, uf)

    def renomear(self):
        antigo = self._nome()
        if antigo is None:
            messagebox.showinfo(self.titulo, f"Escolha um {self.um} na lista.", parent=self)
            return False
        novo = simpledialog.askstring(self.titulo, f"Novo nome para “{antigo}”\n(se já existir, os dois viram um só):",
                                      initialvalue=antigo, parent=self)
        return bool(novo) and novo != antigo and self._executar(self.app.api.classificacao_renomear, self.tipo, antigo, novo)

    def excluir(self):
        nome = self._nome()
        if nome is None:
            return False
        if not messagebox.askyesno(self.titulo, f"Excluir “{nome}”?\nOs {self.quem} que usam esse {self.um} ficam sem {self.um}.", parent=self):
            return False
        return self._executar(self.app.api.classificacao_excluir, self.tipo, nome)


class DialogoCodigo(_Dialogo):
    AJUDA = "codigos"

    def __init__(self, pai, titulo: str, campos: list, inicial: dict):
        super().__init__(pai, titulo)
        self.vars = {}
        for n, (chave, rotulo, larg) in enumerate(campos):
            self.vars[chave], e = self.campo(0 if n < 2 else 2, n % 2, rotulo, str(inicial.get(chave, "") or ""), larg)
            if n == 0:
                e.focus_set()
        self.bind("<Return>", lambda _e: self.ok())

    def ok(self):
        self.resultado = {k: v.get().strip() for k, v in self.vars.items()}
        self.destroy()


class JanelaCodigos(Janela):
    """Bancos, Unidades federativas e NCM: código + nome (com busca; o NCM pode ter milhares)."""
    AJUDA = "codigos"
    MENU_REGISTRO = True  # botão direito: Primeiro/Anterior/Próximo/Último, Novo, Alterar, Excluir, Atualizar
    ATALHOS_TELA = [("Ctrl + Insert", "Novo"), ("F2 / duplo clique", "Alterar"), ("Delete", "Excluir")]
    CAMPOS = {"banco": [("codigo", "Código (3 dígitos)", 8), ("nome", "Nome do banco", 34)],
              "uf": [("codigo", "Sigla", 6), ("nome", "Nome", 26), ("ibge", "Código IBGE", 6), ("pais", "País", 16)],
              "ncm": [("codigo", "NCM (8 dígitos)", 12), ("nome", "Descrição", 50)]}
    TITULOS = {"banco": "Bancos", "uf": "Unidades federativas", "ncm": "NCM"}

    def __init__(self, app, tipo: str, escolher=None):
        self.tipo, self.escolher = tipo, escolher  # escolher(codigo): duplo clique/Enter devolve o código
        super().__init__(app, self.TITULOS[tipo], "720x520")
        self.barra([("＋ Novo", self.novo, "novo"), ("✎ Alterar (F2)", self.alterar, "alt"), None, ("Excluir", self.excluir, "exc")])
        self.var_busca = tk.StringVar()
        linha = ttk.Frame(self)
        linha.pack(fill="x", padx=12)
        ttk.Label(linha, text="Procurar (código ou parte do nome)").pack(side="left")
        ttk.Entry(linha, textvariable=self.var_busca, width=30).pack(side="left", padx=6)
        self.var_busca.trace_add("write", lambda *_: self.carregar())
        cols = [(c, r, 90 if c != "nome" else 320, "w", c == "nome") for c, r, _l in self.CAMPOS[tipo]]
        self.arvore = montar_grade(self, cols)
        self.arvore.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        self.bind("<Control-Insert>", lambda _e: (self.novo(), "break")[1])
        self.bind("<F2>", lambda _e: self.alterar())
        self.arvore.bind("<Delete>", lambda _e: self.excluir())
        self.arvore.bind("<Double-1>", lambda _e: self.alterar() if not self.escolher else self.usar())
        self.arvore.bind("<Return>", lambda _e: self.usar())
        self.carregar()

    def usar(self) -> bool:
        """Modo de escolha (ex.: NCM do produto): devolve o código selecionado e fecha."""
        sel = self.arvore.selection()
        if not self.escolher or not sel:
            return False
        self.escolher(sel[0])
        self.destroy()
        return True

    def carregar(self):
        self.arvore.delete(*self.arvore.get_children())
        try:
            self.itens = self.app.api.codigos(self.tipo, self.var_busca.get())
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return
        for i in self.itens:
            self.arvore.insert("", "end", iid=i["codigo"], values=[i.get(c, "") for c, _r, _l in self.CAMPOS[self.tipo]])

    def _editar(self, inicial: dict, antigo: str | None):
        dados = DialogoCodigo(self, self.title(), self.CAMPOS[self.tipo], inicial).esperar()
        if not dados:
            return None
        try:
            codigo = self.app.api.salvar_codigo(self.tipo, dados, antigo)
        except ErroApi as e:
            messagebox.showinfo(self.title(), str(e), parent=self)
            return None
        self.carregar()
        return codigo

    def novo(self):
        return self._editar({"pais": "Brasil"} if self.tipo == "uf" else {}, None)

    def alterar(self):
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo(self.title(), "Escolha um item na lista.", parent=self)
            return None
        return self._editar(next(i for i in self.itens if i["codigo"] == sel[0]), sel[0])

    def excluir(self):
        sel = self.arvore.selection()
        if sel and messagebox.askyesno(self.title(), f"Excluir {sel[0]}?", parent=self):
            try:
                self.app.api.excluir_codigo(self.tipo, sel[0])
            except ErroApi as e:
                messagebox.showinfo(self.title(), str(e), parent=self)
            self.carregar()
