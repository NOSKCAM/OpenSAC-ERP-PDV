"""Inventário de estoque: abre uma contagem, anota o que tem na prateleira (leitor de barras soma 1 a cada bip) e ajusta."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Janela,
    ligar_ficha_produto,
    montar_grade,
    para_numero,
)
from opensac_terminal.telas.consultas_produto import _DialogoFiltro
from opensac_terminal.telas.registro import _data_tela


def _qtd(v) -> str:
    return "" if v is None else f"{num_txt(v)}".replace(".", ",")


NOME_SITUACAO = {"aberto": "Aberto", "concluido": "Concluído", "cancelado": "Cancelado"}


class DialogoNovoInventario(_DialogoFiltro):
    """Total (tudo em branco) ou parcial: só de um grupo e/ou fabricante, como no original."""

    def __init__(self, janela, app):
        super().__init__(janela, "Novo inventário")
        self.var_nome, ent = self.campo(0, 0, "Nome da contagem (ex.: Balanço de dezembro)", largura=40, span=2)
        self.filtro_grupo_fabricante(app, 2)
        ttk.Label(self.c, text="Grupo e fabricante em branco = todos os produtos ativos.",
                  style="CardSuave.TLabel").grid(row=4, column=0, columnspan=2, sticky="w")
        ent.focus_set()

    def ok(self):
        self.resultado = (self.var_nome.get().strip(), self.cb_grupo.get(), self.cb_fab.get())
        self.destroy()


class JanelaInventario(Janela):
    AJUDA = "inventario"
    ATALHOS_TELA = [("Enter", "Contar o item marcado"), ("F2", "Concluir inventário"), ("Shift + F2", "Estornar o inventário"), ("Esc", "Fechar")]

    def __init__(self, app):
        super().__init__(app, "Inventário de estoque", "1000x600")
        self.lista: list[dict] = []
        self.inv: dict | None = None
        self.barra([("＋ Novo inventário", self.novo, "novo"), ("✓ Concluir (F2)", self.concluir, "ok"),
                    ("↶ Estornar (Shift+F2)", self.estornar, "estornar"), None,
                    ("Cancelar inventário", self.cancelar, "canc")])
        qual = ttk.Frame(self)
        qual.pack(fill="x", padx=12, pady=(0, 4))
        ttk.Label(qual, text="Inventário").pack(side="left")
        self.cb_inv = ttk.Combobox(qual, state="readonly", width=70)
        self.cb_inv.pack(side="left", padx=6)
        self.cb_inv.bind("<<ComboboxSelected>>", lambda _e: self.escolher(self.cb_inv.current()))
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12, pady=(0, 4))
        ttk.Label(topo, text="Ler código de barras / código").pack(side="left")
        self.var_cod = tk.StringVar()
        self.entrada = ttk.Entry(topo, textvariable=self.var_cod, width=26)
        self.entrada.pack(side="left", padx=6)
        self.entrada.bind("<Return>", lambda _e: self.bipar())
        ttk.Label(topo, text="Filtrar").pack(side="left", padx=(12, 0))
        self.var_busca = tk.StringVar()
        ttk.Entry(topo, textvariable=self.var_busca, width=20).pack(side="left", padx=6)
        self.var_dif = tk.BooleanVar()
        ttk.Checkbutton(topo, text="Só diferenças", variable=self.var_dif, command=self.carregar).pack(side="left", padx=6)
        self.var_busca.trace_add("write", lambda *_: self.after(250, self.carregar))
        self.arvore = montar_grade(self, [
            ("codigo", "Código", 90, "w", False), ("descricao", "Descrição", 300, "w", True), ("un", "Un.", 50, "center", False),
            ("esperado", "No sistema", 100, "e", False), ("contado", "Contado", 100, "e", False), ("dif", "Diferença", 100, "e", False)])
        self.arvore.pack(fill="both", expand=True, padx=12, pady=6)
        self.arvore.bind("<Return>", lambda _e: self.contar_marcado())
        self.arvore.bind("<Delete>", lambda _e: self.limpar_contagem())  # como no original: Delete tira a contagem do produto
        self.arvore.bind("<Double-1>", lambda _e: self.contar_marcado())
        ligar_ficha_produto(self.arvore, app, duplo=False)  # aqui o duplo clique já edita; cadastro no botão direito
        self.rotulo = ttk.Label(self, text="", style="Suave.TLabel")
        self.rotulo.pack(anchor="w", padx=12, pady=(0, 10))
        self.bind("<F2>", lambda _e: self.concluir())
        self.bind("<Shift-F2>", lambda _e: self.estornar())
        self.abrir_existente()

    # ---------- dados ----------
    def abrir_existente(self, id_: int | None = None):
        """Lista todos (o mais novo primeiro) e mostra o pedido; sem pedido, o aberto mais novo."""
        try:
            self.lista = self.app.api.inventarios()
        except ErroApi as e:
            messagebox.showerror("Inventário", str(e), parent=self)
            return
        self.cb_inv.config(values=[f"{i['id']} · {i['descricao']} · {_data_tela(i['data'])} · {NOME_SITUACAO[i['situacao']]}"
                                   for i in self.lista])
        pos = next((n for n, i in enumerate(self.lista) if (i["id"] == id_ if id_ else i["situacao"] == "aberto")), None)
        if pos is None:
            self.cb_inv.set("")
            self.inv = None
            self.carregar()
        else:
            self.cb_inv.current(pos)
            self.escolher(pos)

    def escolher(self, pos: int):
        self.inv = self.lista[pos]
        self.carregar()

    def _aberto(self) -> bool:
        """Só o inventário aberto pode ser contado, concluído ou cancelado."""
        if self.inv and self.inv["situacao"] == "aberto":
            return True
        messagebox.showinfo("Inventário", "Este inventário já foi encerrado. Para corrigir a contagem, estorne antes (Shift+F2)."
                            if self.inv else "Nenhum inventário aberto: clique em ＋ Novo inventário.", parent=self)
        return False

    def carregar(self, todos: bool = False):
        self.arvore.delete(*self.arvore.get_children())
        if not self.inv:
            self.rotulo.config(text="Nenhum inventário aberto. Clique em “＋ Novo inventário”.")
            return
        try:
            dados = self.app.api.inventario(self.inv["id"], self.var_dif.get(), self.var_busca.get(), 0 if todos else 2000)
        except ErroApi as e:
            messagebox.showerror("Inventário", str(e), parent=self)
            return
        for r in dados["linhas"]:
            dif = "" if r["contado"] is None else _qtd(r["contado"] - r["esperado"])
            self.arvore.insert("", "end", iid=str(r["produto_id"]),
                               values=(r["codigo"], r["descricao"], r.get("unidade") or "", _qtd(r["esperado"]), _qtd(r["contado"]), dif))
        mostrando = len(dados["linhas"])
        falta = dados["total_linhas"] > mostrando
        extra = f" (mostrando os {mostrando} primeiros.  ▼ Clique aqui para mostrar todos)" if falta else ""
        self.rotulo.bind("<Button-1>", lambda _e: self.carregar(todos=True) if falta else None)
        self.rotulo.config(text=f"{NOME_SITUACAO[dados['situacao']]} · data {_data_tela(dados['data'])} · {dados['total_linhas']} produto(s){extra}"
                                + (f" · {dados['resumo']}" if dados.get("resumo") else ""))

    def _contar(self, produto_id: int, valor, somar: bool = False) -> bool:
        try:
            self.app.api.inventario_contar(self.inv["id"], produto_id, valor, somar)
        except ErroApi as e:
            messagebox.showinfo("Inventário", str(e), parent=self)
            return False
        return True

    # ---------- ações ----------
    def novo(self, dados: tuple | None = None):
        dados = dados or DialogoNovoInventario(self, self.app).esperar()
        if dados is None:
            return False
        try:
            novo = self.app.api.inventario_abrir(*dados)
        except ErroApi as e:
            messagebox.showinfo("Inventário", str(e), parent=self)
            return False
        self.abrir_existente(novo)
        return True

    def bipar(self):
        """Leitor de barras: cada leitura soma 1 à contagem do produto."""
        codigo = self.var_cod.get().strip()
        if not codigo or not self._aberto():
            return False
        achado = None
        for iid in self.arvore.get_children():
            if self.arvore.item(iid, "values")[0] == codigo:
                achado = iid
        if achado is None:
            try:
                for p in self.app.api.produtos():
                    if codigo in (str(p.get("codigo_barras") or ""), str(p["codigo"])):
                        achado = str(p["id"])
                        break
            except ErroApi:
                pass
        self.var_cod.set("")
        if achado is None or not self._contar(int(achado), 1, True):
            messagebox.showinfo("Inventário", "Produto não encontrado neste inventário.", parent=self)
            return False
        self.carregar()
        if self.arvore.exists(achado):
            self.arvore.selection_set(achado)
            self.arvore.see(achado)
        return True

    def limpar_contagem(self) -> bool:
        sel = self.arvore.selection()
        if not sel or not self._aberto() or not messagebox.askyesno(
                "Inventário", f"Tirar a contagem de {self.arvore.set(sel[0], 'descricao')}?", parent=self):
            return False
        if self._contar(int(sel[0]), None):
            self.carregar()
            return True
        return False

    def contar_marcado(self):
        sel = self.arvore.selection()
        if not sel or not self._aberto():
            return False
        nome = self.arvore.item(sel[0], "values")[1]
        txt = simpledialog.askstring("Contar", f"Quantidade contada de {nome}\n(deixe vazio para limpar a contagem):", parent=self)
        if txt is None:
            return False
        try:
            valor = para_numero(txt) if txt.strip() else None
        except ValueError:
            messagebox.showinfo("Contar", "Digite um número.", parent=self)
            return False
        ok = self._contar(int(sel[0]), valor)
        self.carregar()
        return ok

    def concluir(self):
        if not self._aberto():
            return False
        if self.var_cod.get().strip() and not self.bipar():  # código digitado sem Enter: conta antes de concluir
            return False
        zerar = False
        if messagebox.askyesno("Concluir inventário", "Produtos que não foram contados ficam como estão.\n"
                               "Quer tratar os não contados como estoque ZERO?", parent=self):
            zerar = True
        if not messagebox.askyesno("Concluir inventário", "Ajustar o estoque conforme a contagem?", parent=self):
            return False
        try:
            r = self.app.api.inventario_concluir(self.inv["id"], zerar)
        except ErroApi as e:
            messagebox.showinfo("Inventário", str(e), parent=self)
            return False
        messagebox.showinfo("Inventário concluído", r["resumo"], parent=self)
        self.abrir_existente(self.inv["id"])
        return True

    def estornar(self):
        """Desfaz a conclusão: o estoque volta (as vendas de depois ficam) e o inventário abre de novo para corrigir."""
        if not self.inv or self.inv["situacao"] != "concluido":
            messagebox.showinfo("Estornar", "Escolha na lista um inventário concluído.", parent=self)
            return False
        if not messagebox.askyesno("Estornar inventário", f"Estornar “{self.inv['descricao']}”?\nO ajuste de estoque é desfeito e o "
                                   "inventário volta a ficar aberto, com a contagem.", parent=self):
            return False
        try:
            self.app.api.inventario_estornar(self.inv["id"])
        except ErroApi as e:
            messagebox.showinfo("Estornar", str(e), parent=self)
            return False
        self.abrir_existente(self.inv["id"])
        return True

    def cancelar(self):
        if not self._aberto() or not messagebox.askyesno("Cancelar", "Cancelar o inventário? O estoque não é alterado.", parent=self):
            return False
        try:
            self.app.api.inventario_cancelar(self.inv["id"])
        except ErroApi as e:
            messagebox.showinfo("Inventário", str(e), parent=self)
            return False
        self.abrir_existente()
        return True
