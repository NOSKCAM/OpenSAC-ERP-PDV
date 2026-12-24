"""Consultar preços: digite parte do nome, código ou código de barras e veja preço, promoção e estoque."""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.busca import _sem_acento, filtrar_produtos
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    COR,
    Grade,
    Janela,
    brl,
    lembrar_campos,
    ligar_ficha_produto,
    montar_grade,
)

# critério de pesquisa -> campo do produto (None = código, barras, referência ou palavras da descrição)
CRITERIOS = {"Tudo (código, barras, nome)": None, "Código": "codigo", "Código de barras": "codigo_barras",
             "Referência": "referencia", "Descrição (contém)": "descricao", "Fabricante": "fabricante", "Grupo": "grupo"}
MOSTRAR = 500  # linhas desenhadas de cada vez (o resto vem aos poucos: a tela não trava)


class JanelaConsultaPrecos(Janela):
    AJUDA = "vendas"
    ATALHOS_TELA = [("Enter", "Localizar e ir para a lista"), ("F7", "Preço do produto marcado em todas as tabelas"), ("Esc", "Fechar")]

    def __init__(self, app, produtos: list[dict] | None = None):
        super().__init__(app, "Consultar preços", "760x460")
        try:
            self.produtos = produtos if produtos is not None else [p for p in app.api.produtos() if p.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror("Consultar preços", str(e))
            self.after(0, self.destroy)
            return
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12, pady=(22, 6))
        topo.columnconfigure(1, weight=1)
        ttk.Label(topo, text="Pesquisar por").grid(row=0, column=0, sticky="w")
        ttk.Label(topo, text="Conteúdo (vazio + Localizar = todos os ativos)").grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.cb_criterio = ttk.Combobox(topo, values=list(CRITERIOS), state="readonly", width=22)
        self.cb_criterio.current(0)
        self.cb_criterio.grid(row=1, column=0, sticky="w")
        self.var = tk.StringVar()
        self.entrada = ttk.Entry(topo, textvariable=self.var)
        self.entrada.grid(row=1, column=1, sticky="ew", padx=(8, 0))
        ttk.Button(topo, text="🔍 Localizar", command=self.localizar).grid(row=1, column=2, padx=(8, 0))
        cols = ("codigo", "descricao", "un", "preco", "normal", "estoque")
        self.arvore = Grade(self, columns=cols, show="headings", selectmode="browse")
        for col, texto, larg, anc in zip(cols, ("Código", "Descrição", "Un.", "Preço", "Preço normal", "Estoque"),
                                         (90, 280, 50, 100, 100, 90), ("w", "w", "center", "e", "e", "e")):
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "descricao")
        self.arvore.tag_configure("promo", foreground=COR.get("promo", "#c2410c"))  # promoção em outra cor (manual)
        self.arvore.pack(fill="both", expand=True, padx=12, pady=(0, 4))
        self.rotulo = ttk.Label(self, text="", style="Suave.TLabel")
        self.rotulo.pack(anchor="w", padx=12, pady=(0, 10))
        lembrar_campos(self, "consulta_precos", {"criterio": self.cb_criterio, "texto": self.var})  # como no original
        self.var.trace_add("write", lambda *_: self.buscar())
        for tecla, passo in (("<Up>", -1), ("<Down>", 1), ("<Prior>", -10), ("<Next>", 10)):
            self.entrada.bind(tecla, lambda _e, p=passo: self.andar(p))  # as setas andam na lista sem sair do campo
        self.cb_criterio.bind("<<ComboboxSelected>>", lambda _e: self.buscar())
        self.entrada.bind("<Return>", lambda _e: (self.localizar(), self.arvore.focus_set()))
        self.bind("<Escape>", lambda _e: self.destroy())
        ligar_ficha_produto(self.arvore, app)
        # teclas do original: F5 outros preços, F6 últimas vendas, F7 últimas compras
        self.bind("<F5>", lambda _e: self.tabelas_do_marcado())
        self.bind("<F6>", lambda _e: self.consulta("vendas"))
        self.bind("<F7>", lambda _e: self.consulta("compras"))
        self.entrada.focus_set()
        if self.var.get():
            self.entrada.select_range(0, "end")
            self.buscar()

    def andar(self, passo: int):
        linhas = self.arvore.get_children("")
        if linhas:
            sel = self.arvore.selection()
            novo = min(max(linhas.index(sel[0]) + passo, 0), len(linhas) - 1) if sel else 0
            self.arvore.selection_set(linhas[novo])
            self.arvore.focus(linhas[novo])
            self.arvore.see(linhas[novo])
        return "break"

    def _marcado(self) -> dict | None:
        sel = self.arvore.selection() or self.arvore.get_children()[:1]
        codigo = str(self.arvore.set(sel[0], "codigo")) if sel else ""
        return next((p for p in self.produtos if str(p["codigo"]) == codigo), None) if sel else None

    def consulta(self, tipo: str):
        """F6 / F7: últimas vendas / últimas compras do produto marcado."""
        from opensac_terminal.telas.consultas_produto import JanelaConsultaProduto
        produto = self._marcado()
        return JanelaConsultaProduto(self.app, tipo, produto) if produto else None

    def tabelas_do_marcado(self):
        """F5: o preço do produto marcado na lista em todas as tabelas de preço."""
        produto = self._marcado()
        return precos_nas_tabelas(self, self.app, produto) if produto else None

    def buscar(self, todos: bool = False):
        """Enquanto digita: o critério escolhido. Texto vazio só lista tudo pelo botão Localizar (como no original)."""
        texto = self.var.get().strip()
        criterio = CRITERIOS.get(self.cb_criterio.get())
        if not texto:
            achados = [p for p in self.produtos if p.get("ativo", 1)] if todos else []
            achados.sort(key=lambda p: str(p["descricao"]).lower())
        elif criterio is None:
            achados = filtrar_produtos(self.produtos, texto, limite=MOSTRAR)
        else:
            alvo = _sem_acento(texto)
            achados = [p for p in self.produtos if alvo in _sem_acento(p.get(criterio) or "")]
        self.mostrar(achados)
        return len(achados)

    def localizar(self):
        return self.buscar(todos=True)

    def mostrar(self, achados: list[dict]):
        """Preço do dia no lugar do preço (promoção vigente e menor aparece em outra cor, com o normal ao lado).
        Mostra todos: as primeiras linhas na hora e o resto aos poucos, sem travar a tela."""
        self.arvore.delete(*self.arvore.get_children())
        self._geracao = getattr(self, "_geracao", 0) + 1
        self._desenhar(achados, 0, self._geracao)
        self.rotulo.config(text=f"{len(achados)} produto(s)" if achados or self.var.get().strip() else "")

    def _desenhar(self, achados: list[dict], inicio: int, geracao: int) -> None:
        if geracao != self._geracao or not self.winfo_exists():
            return  # nova pesquisa: para de desenhar a anterior
        for p in achados[inicio:inicio + MOSTRAR]:
            hoje = p.get("preco_vigente", p["preco"])
            promo = hoje < p["preco"] - 0.004
            self.arvore.insert("", "end", tags=("promo",) if promo else (), values=(
                p["codigo"], p["descricao"], p.get("unidade", ""), brl(hoje), brl(p["preco"]) if promo else "",
                f"{p.get('estoque', 0):g}"))
        if inicio + MOSTRAR < len(achados):
            self.after(15, self._desenhar, achados, inicio + MOSTRAR, geracao)

def precos_nas_tabelas(janela, app, produto: dict):
    """Janelinha com o preço do produto na tabela Padrão (preço normal) e em cada tabela de preço ativa."""
    try:
        det = app.api.detalhe_produto(produto["id"])
    except ErroApi as e:
        messagebox.showinfo("Preços nas tabelas", str(e), parent=janela)
        return None
    j = Janela(app, f"Preços nas tabelas · {produto.get('codigo', '')}", "560x300")
    j.transient(janela)
    j.ATALHOS_TELA = [("Esc", "Fechar")]
    ttk.Label(j, text=produto.get("descricao", ""), style="Suave.TLabel").pack(anchor="w", padx=12, pady=(22, 4))
    g = montar_grade(j, [("tabela", "Tabela", 200, "w", True), ("desconto", "Desconto %", 90, "e", False),
                         ("acrescimo", "Acréscimo %", 90, "e", False), ("preco", "Preço", 100, "e", False)])
    g.pack(fill="both", expand=True, padx=12, pady=(0, 12))
    j.grade = g
    pct = (lambda v: f"{v:.2f}".replace(".", ","))
    g.insert("", "end", values=("Padrão (preço normal)", pct(0), pct(0), brl(produto.get("preco_vigente", produto.get("preco", 0)))))
    for t in det.get("tabelas", []):
        g.insert("", "end", values=(t["nome"], pct(t["desconto"]), pct(t["acrescimo"]), brl(t["preco_promocao"] or t["preco_tabela"])))
    j.bind("<Escape>", lambda _e: j.destroy())
    j.focus_set()
    return j
