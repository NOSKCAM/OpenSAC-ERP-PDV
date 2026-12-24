"""Promoções: aplica desconto em um grupo, fabricante ou produtos de uma vez e mostra o que está valendo."""
from datetime import date, timedelta
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Janela,
    brl,
    ligar_ficha_produto,
    montar_grade,
    para_numero,
)
from opensac_terminal.telas.contas import _Dialogo
from opensac_terminal.telas.registro import _data_banco, _data_tela


class JanelaPromocoes(Janela):
    AJUDA = "promocoes"
    ATALHOS_TELA = [("Enter", "Aplicar a promoção"), ("Delete", "Encerrar a promoção marcada"),
                    ("F2", "Nova promoção de um produto (desconto % ↔ preço)"), ("Duplo clique", "Alterar a promoção marcada")]

    def __init__(self, app):
        super().__init__(app, "Promoções", "1100x560")
        try:
            grupos = [""] + [c["nome"] for c in app.api.classificacoes("grupo")]
            fabricantes = [""] + [c["nome"] for c in app.api.classificacoes("fabricante")]
            self.tabelas = opcoes_de_tabela(app)
        except ErroApi as e:
            messagebox.showerror("Promoções", str(e))
            self.after(0, self.destroy)
            return
        caixa = ttk.LabelFrame(self, text="Nova promoção", padding=8)
        caixa.pack(fill="x", padx=12, pady=(22, 6))
        self.cb_grupo = self._campo(caixa, "Grupo", grupos, 0)
        self.cb_fab = self._campo(caixa, "Fabricante", fabricantes, 2)
        self.cb_tabela = self._campo(caixa, "Tabela de preço", list(self.tabelas), 0, linha=2)
        ttk.Label(caixa, text="Desconto (%)").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.var_desc = ttk.Entry(caixa, width=8)
        self.var_desc.grid(row=1, column=1, sticky="w", padx=6, pady=(6, 0))
        self.var_desc.insert(0, "10")
        ttk.Label(caixa, text="De").grid(row=1, column=2, sticky="e", pady=(6, 0))
        self.var_ini = ttk.Entry(caixa, width=12)
        self.var_ini.grid(row=1, column=3, sticky="w", padx=6, pady=(6, 0))
        self.var_ini.insert(0, _data_tela(date.today().isoformat()))
        ttk.Label(caixa, text="até").grid(row=1, column=4, sticky="e", pady=(6, 0))
        self.var_fim = ttk.Entry(caixa, width=12)
        self.var_fim.grid(row=1, column=5, sticky="w", padx=6, pady=(6, 0))
        self.var_fim.insert(0, _data_tela((date.today() + timedelta(days=7)).isoformat()))
        ttk.Button(caixa, text="Aplicar promoção", command=self.aplicar).grid(row=1, column=6, padx=(12, 0), pady=(6, 0))
        ttk.Button(caixa, text="Encerrar do filtro", command=self.encerrar_filtro).grid(row=0, column=6, padx=(12, 0))
        ttk.Button(caixa, text="Promoção de um produto… (F2)", command=self.promocao_produto).grid(row=0, column=4, columnspan=2, sticky="e", padx=(12, 0))
        linha = ttk.Frame(self)
        linha.pack(fill="x", padx=12)
        ttk.Label(linha, text="Mostrar").pack(side="left")
        self.cb_mostrar = ttk.Combobox(linha, state="readonly", width=12, values=["Todas", "Atuais", "Futuras", "Vencidas"])
        self.cb_mostrar.current(0)
        self.cb_mostrar.pack(side="left", padx=6)
        self.cb_mostrar.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        for cb in (self.cb_grupo, self.cb_fab):  # o grupo e o fabricante escolhidos também filtram a lista
            cb.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        ttk.Label(linha, text="O grupo e o fabricante escolhidos acima também filtram a lista.", style="Suave.TLabel").pack(side="left", padx=6)
        self.arvore = montar_grade(self, [
            ("codigo", "Código", 80, "w", False), ("descricao", "Descrição", 250, "w", True), ("tabela", "Tabela de preço", 110, "w", False),
            ("preco", "Preço", 90, "e", False), ("desconto", "Desconto %", 85, "e", False),
            ("promo", "Promoção", 90, "e", False), ("ini", "Início", 90, "center", False), ("fim", "Fim", 90, "center", False),
            ("situacao", "Situação", 90, "center", False)])
        self.arvore.pack(fill="both", expand=True, padx=12, pady=6)
        self.rotulo = ttk.Label(self, text="", style="Suave.TLabel")
        self.rotulo.pack(anchor="w", padx=12, pady=(0, 10))
        self.arvore.bind("<Delete>", lambda _e: self.encerrar_marcado())
        self.arvore.bind("<Double-1>", lambda _e: self.alterar_marcada())
        ligar_ficha_produto(self.arvore, app, duplo=False)  # aqui o duplo clique já edita; cadastro no botão direito
        self.bind("<F2>", lambda _e: self.promocao_produto())
        self.carregar()

    def _campo(self, pai, texto, valores, coluna, linha=0):
        ttk.Label(pai, text=texto).grid(row=linha, column=coluna, sticky="w", pady=(6, 0) if linha else 0)
        cb = ttk.Combobox(pai, values=valores, width=18, state="readonly")
        cb.grid(row=linha, column=coluna + 1, sticky="w", padx=6, pady=(6, 0) if linha else 0)
        cb.current(0)
        return cb

    def carregar(self):
        self.arvore.delete(*self.arvore.get_children())
        try:
            promos = self.app.api.promocoes()
        except ErroApi as e:
            messagebox.showerror("Promoções", str(e), parent=self)
            return
        situacao = {"Atuais": "vigente", "Futuras": "futura", "Vencidas": "vencida"}.get(self.cb_mostrar.get())
        promos = [p for p in promos if (not situacao or p["situacao"] == situacao) and (not self.cb_grupo.get() or p["grupo"] == self.cb_grupo.get())
                  and (not self.cb_fab.get() or p["fabricante"] == self.cb_fab.get())]
        self.promos = {str(p["promocao_id"]): p for p in promos}
        for iid, p in self.promos.items():
            self.arvore.insert("", "end", iid=iid, values=(
                p["codigo"], p["descricao"], p["tabela"], brl(p["preco"]), f"{p['desconto']:.2f}".replace(".", ","), brl(p["preco_promocao"]), _data_tela(p["promocao_inicio"]),
                _data_tela(p["promocao_fim"]), p["situacao"].capitalize()))
        self.rotulo.config(text=f"{len(promos)} promoção(ões)" if promos else "Nenhum produto em promoção.")

    def _dados(self):
        desconto = para_numero(self.var_desc.get())
        return desconto, _data_banco(self.var_ini.get()), _data_banco(self.var_fim.get())

    def aplicar(self) -> bool:
        try:
            desconto, ini, fim = self._dados()
            n = self.app.api.promocao_aplicar(desconto, ini, fim, self.cb_grupo.get(), self.cb_fab.get(),
                                               tabela_id=self.tabelas[self.cb_tabela.get()])
        except (ErroApi, ValueError) as e:
            messagebox.showinfo("Promoções", str(e) if isinstance(e, ErroApi) else "Confira o desconto e as datas (dd/mm/aaaa).", parent=self)
            return False
        self.carregar()
        messagebox.showinfo("Promoções", f"Promoção aplicada em {n} produto(s).", parent=self)
        return True

    def encerrar_filtro(self) -> bool:
        if not (self.cb_grupo.get() or self.cb_fab.get()):
            messagebox.showinfo("Promoções", "Escolha um grupo ou um fabricante.", parent=self)
            return False
        return self._encerrar(grupo=self.cb_grupo.get(), fabricante=self.cb_fab.get(), tabela_id=self.tabelas[self.cb_tabela.get()] or 0)

    def encerrar_marcado(self) -> bool:
        sel = self.arvore.selection()
        return bool(sel) and self._encerrar(promocao_ids=[int(sel[0])])

    def _encerrar(self, **filtro) -> bool:
        try:
            self.app.api.promocao_encerrar(**filtro)
        except ErroApi as e:
            messagebox.showinfo("Promoções", str(e), parent=self)
            return False
        self.carregar()
        return True

    def alterar_marcada(self, responder=None):
        sel = self.arvore.selection()
        return self.promocao_produto(responder, self.promos.get(sel[0])) if sel else None

    def promocao_produto(self, responder=None, promo: dict | None = None):
        """Promoção nova (do produto marcado na lista ou de outro) ou, com `promo`, alterar essa. `responder(dlg)` preenche (testes)."""
        sel = self.arvore.selection()
        codigo = str(self.arvore.item(sel[0], "values")[0]) if sel else ""
        dlg = DialogoPromocaoProduto(self, self.app, codigo, self.tabelas, promo)
        if responder:
            responder(dlg)
        elif dlg.winfo_exists():
            dlg.esperar()
        if dlg.resultado:
            self.cb_grupo.set("")  # sem filtro, para a promoção nova aparecer na lista
            self.cb_fab.set("")
            self.cb_mostrar.current(0)
            self.carregar()
        return dlg.resultado


def opcoes_de_tabela(app) -> dict[str, int | None]:
    """{nome: número} das tabelas de preço ativas. A primeira é o preço normal (a tabela PADRÃO, se houver)."""
    tabelas = app.api.tabelas_preco(so_ativas=True)
    padrao = min((t for t in tabelas if not t["ajuste_pct"]), key=lambda t: t["id"], default=None)
    return {padrao["nome"] if padrao else "Preço normal": None} | {t["nome"]: t["id"] for t in tabelas if t is not padrao}


class DialogoPromocaoProduto(_Dialogo):
    """Tabela de preço, código do produto, descrição, preço normal, desconto % ↔ preço promoção (um calcula o outro), de / até."""

    def __init__(self, pai, app, codigo: str = "", tabelas: dict | None = None, promo: dict | None = None):
        super().__init__(pai, "Alterar promoção" if promo else "Promoção de um produto")
        self.app, self.produto, self.promo = app, None, promo
        self.tabelas, self.precos = tabelas or opcoes_de_tabela(app), {}
        self.var_cod, e_cod = self.campo(0, 0, "Código do produto", codigo, 14)
        self.var_desc, _ = self.campo(0, 1, "Descrição", "", 34, span=3, so_leitura=True)
        self.var_normal, _ = self.campo(2, 0, "Preço normal", "", 12, so_leitura=True)
        self.var_pct, e_pct = self.campo(2, 1, "Desconto (%)", "", 10)
        self.var_promo, e_promo = self.campo(2, 2, "Preço promoção", "", 12)
        hoje = date.today()
        self.var_ini, _ = self.campo(4, 0, "Data inicial", _data_tela(hoje.isoformat()), 12)
        self.var_fim, _ = self.campo(4, 1, "Data final", _data_tela((hoje + timedelta(days=7)).isoformat()), 12)
        ttk.Label(self.c, text="Tabela de preço", style="CardSuave.TLabel").grid(row=4, column=2, sticky="w", padx=(0, 10))
        self.cb_tabela = ttk.Combobox(self.c, values=list(self.tabelas), state="readonly", width=16)
        self.cb_tabela.current(0)
        self.cb_tabela.grid(row=5, column=2, columnspan=2, sticky="ew", padx=(0, 10), pady=(0, 8))
        self.cb_tabela.bind("<<ComboboxSelected>>", lambda _e: self.mostrar_preco())
        if promo:
            self.cb_tabela.set(promo["tabela"] if promo["tabela"] in self.tabelas else next(iter(self.tabelas)))
            self.var_ini.set(_data_tela(promo["promocao_inicio"]) or self.var_ini.get())
            self.var_fim.set(_data_tela(promo["promocao_fim"]) or self.var_fim.get())
        e_cod.bind("<FocusOut>", lambda _e: self.buscar(), add="+")
        e_cod.bind("<Return>", lambda _e: self.buscar(), add="+")
        e_pct.bind("<KeyRelease>", lambda _e: self.calcular("pct"), add="+")
        e_promo.bind("<KeyRelease>", lambda _e: self.calcular("preco"), add="+")
        if codigo:
            self.buscar()
        if promo and self.produto:
            self.var_promo.set(f"{promo['preco_promocao']:.2f}".replace(".", ","))
            self.calcular("preco")
        (e_pct if codigo else e_cod).focus_set()

    def buscar(self) -> bool:
        cod = self.var_cod.get().strip().upper()
        try:
            achado = next((p for p in self.app.api.produtos() if str(p.get("codigo", "")).upper() == cod), None) if cod else None
        except ErroApi:
            achado = None
        self.produto = achado
        self.var_desc.set(achado["descricao"] if achado else ("produto não encontrado" if cod else ""))
        self.mostrar_preco()
        return achado is not None

    def normal(self) -> float:
        """Preço do produto na tabela escolhida, sem promoção."""
        if not self.produto:
            return 0.0
        tabela, chave = self.tabelas[self.cb_tabela.get()], self.produto["id"]
        if tabela is None:
            return float(self.produto["preco"] or 0)
        if chave not in self.precos:
            try:
                self.precos[chave] = {t["id"]: t["preco_tabela"] for t in self.app.api.detalhe_produto(chave)["tabelas"]}
            except ErroApi:
                return 0.0
        return float(self.precos[chave].get(tabela) or 0)

    def mostrar_preco(self) -> None:
        self.var_normal.set(brl(self.normal()).replace("R$", "").strip() if self.produto else "")
        self.calcular("pct" if self.var_pct.get().strip() else "preco")

    def calcular(self, origem: str):
        """Desconto % → preço promoção, ou preço promoção → desconto %."""
        normal = self.normal()
        try:
            if normal <= 0:
                return
            if origem == "pct":
                self.var_promo.set(f"{normal * (1 - para_numero(self.var_pct.get()) / 100):.2f}".replace(".", ","))
            else:
                self.var_pct.set(f"{(1 - para_numero(self.var_promo.get()) / normal) * 100:.2f}".replace(".", ","))
        except ValueError:
            pass

    def ok(self):
        if not self.produto and not self.buscar():
            messagebox.showinfo("Promoção", "Informe o código de um produto cadastrado.", parent=self)
            return
        try:
            self.resultado = self.app.api.promocao_produto(
                self.produto["id"], _data_banco(self.var_ini.get()), _data_banco(self.var_fim.get()),
                preco=para_numero(self.var_promo.get()) if self.var_promo.get().strip() else None,
                desconto=para_numero(self.var_pct.get()) if self.var_pct.get().strip() else None,
                tabela_id=self.tabelas[self.cb_tabela.get()], promocao_id=(self.promo or {}).get("promocao_id"))
        except (ErroApi, ValueError) as e:
            messagebox.showinfo("Promoção", str(e) if isinstance(e, ErroApi) else "Confira os valores e as datas (dd/mm/aaaa).",
                                parent=self)
            return
        self.destroy()
