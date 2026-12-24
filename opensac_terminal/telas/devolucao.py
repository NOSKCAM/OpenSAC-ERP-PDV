"""Devolução de produto: acha as vendas recentes que têm o produto e devolve da venda certa."""
import tkinter as tk
import uuid
from datetime import date, datetime
from tkinter import messagebox, ttk

from opensac_terminal.busca import filtrar_produtos
from opensac_terminal.cliente import ErroApi
from opensac_terminal.opcoes_locais import colunas_extras, opcao, valor_coluna
from opensac_terminal.telas.base import (
    Grade,
    Janela,
    brl,
    digitar_em_maiusculas,
    ligar_ficha_produto,
    montar_grade,
    para_numero,
    quadro,
)
from opensac_terminal.telas.filtro_movimento import FiltroMovimento, MostrarMais
from opensac_terminal.telas.registro import _data_tela
from opensac_terminal.telas.vendas import CampoBusca

MOTIVOS = ("Defeito", "Troca", "Desistência", "Produto errado", "Outro")


def _tabela(mestre, colunas, altura=5):
    """Treeview com rolagem. colunas: (chave, título, largura, âncora, estica)."""
    arvore = Grade(mestre, columns=[c[0] for c in colunas], show="headings", selectmode="browse", height=altura)
    for chave, titulo, largura, ancora, estica in colunas:
        arvore.heading(chave, text=titulo, anchor=ancora)
        arvore.column(chave, width=largura, minwidth=50, anchor=ancora, stretch=estica)
    rolagem = ttk.Scrollbar(mestre, orient="vertical", command=arvore.yview)
    arvore.configure(yscrollcommand=rolagem.set)
    arvore.pack(side="left", fill="both", expand=True)
    rolagem.pack(side="right", fill="y")
    return arvore


def caixa_da_devolucao(app) -> int | None:
    """Caixa aberto deste computador: o dinheiro devolvido sai dele (Configurações locais > Caixa desliga)."""
    from opensac_terminal.telas.caixa import numero_do_caixa
    if not opcao("caixa_devolucao"):
        return None
    try:
        info = app.api.caixa_aberto(numero_do_caixa())
    except ErroApi:
        return None
    return (info.get("caixa") or {}).get("id")


def resumo_da_devolucao(r: dict) -> str:
    partes = [f"Devolução registrada: {brl(r['valor'])}."]
    if r["abatido"]:
        partes.append(f"{brl(r['abatido'])} abatido das parcelas em aberto.")
    if r["a_devolver"]:
        partes.append(f"Devolver {brl(r['a_devolver'])} ao cliente"
                      + (" (saída registrada no caixa)." if r.get("saiu_do_caixa") else "."))
    return "\n".join(partes)


class JanelaDevolucao(Janela):
    AJUDA = "devolucao"
    def __init__(self, app, venda_id: int | None = None):
        super().__init__(app, "Devolução de produto", "940x710")
        self.minsize(760, 690)
        try:
            self.produtos = app.api.produtos()
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e))
            self.after(0, self.destroy)
            return
        self.venda_id: int | None = None
        self.itens: list[dict] = []

        q, c = quadro(self, "1. Qual produto voltou?")
        q.pack(fill="x", padx=12, pady=(12, 6))
        c.columnconfigure(0, weight=1)
        self.campo_produto = CampoBusca(
            c, self, lambda t: filtrar_produtos(self.produtos, t),
            lambda p: f"{p['codigo']} · {p['descricao']}", self.produto_escolhido, largura=20)
        self.campo_produto.grid(row=0, column=0, sticky="ew")
        self.campo_produto.usar_lista_produtos(produtos=lambda: self.produtos)
        ttk.Label(c, text="ou nº da venda", style="CardSuave.TLabel").grid(row=0, column=1, padx=(16, 6))
        self.var_venda = tk.StringVar()
        entrada = ttk.Entry(c, textvariable=self.var_venda, width=10)
        entrada.grid(row=0, column=2)
        entrada.bind("<Return>", lambda _e: self.abrir_numero())
        ttk.Button(c, text="Abrir", command=self.abrir_numero).grid(row=0, column=3, padx=(6, 0))

        q, c = quadro(self, "2. Vendas mais recentes com esse produto")
        q.pack(fill="both", expand=True, padx=12, pady=6)
        self.arvore_vendas = _tabela(c, [("venda", "Venda", 70, "w", False), ("data", "Data", 100, "w", False),
                                         ("cliente", "Cliente", 280, "w", True), ("vendida", "Vendida", 80, "e", False),
                                         ("pode", "Pode devolver", 125, "e", False)], altura=4)
        self.arvore_vendas.bind("<<TreeviewSelect>>", lambda _e: self.venda_escolhida())

        q, c = quadro(self, "3. Itens da venda")
        q.pack(fill="both", expand=True, padx=12, pady=6)
        self.titulo_itens = ttk.Label(c, text="Escolha uma venda acima.", style="CardSuave.TLabel")
        self.titulo_itens.pack(anchor="w", pady=(0, 4))
        quadro_itens = ttk.Frame(c, style="Plano.TFrame")
        quadro_itens.pack(fill="both", expand=True)
        self.extras = colunas_extras("dev")  # Configurações locais > Devoluções > Exibir na tela
        self.arvore_itens = _tabela(quadro_itens, [
            ("produto", "Produto", 300, "w", True), ("vendida", "Vendida", 80, "e", False),
            ("devolvida", "Já voltou", 80, "e", False), ("pode", "Pode devolver", 125, "e", False),
            ("preco", "Preço", 100, "e", False)]
            + [("x_" + c, r, larg, anc, False) for c, r, larg, anc in self.extras], altura=4)
        ligar_ficha_produto(self.arvore_itens, app, "#id")

        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 12))
        self.var_data = tk.StringVar(value=date.today().strftime("%d/%m/%Y"))
        ttk.Label(c, text="Data", style="Card.TLabel").pack(side="left")
        self.entrada_data = ttk.Entry(c, textvariable=self.var_data, width=11)
        self.entrada_data.pack(side="left", padx=(6, 16))
        # como no original: precisa da opção ligada em Configurações e da permissão
        if (getattr(app, "prefs", None) or {}).get("devolucao_alterar_data") != "1" or \
                not {"*", "vendas:devolver-data"} & set(getattr(app, "permissoes", None) or ()):
            self.entrada_data.state(["readonly"])
        ttk.Label(c, text="Quantidade", style="Card.TLabel").pack(side="left")
        self.var_qtd = tk.StringVar(value="1")
        ttk.Entry(c, textvariable=self.var_qtd, width=6).pack(side="left", padx=(6, 16))
        ttk.Label(c, text="Motivo", style="Card.TLabel").pack(side="left")
        self.var_motivo = tk.StringVar(value=MOTIVOS[0])
        digitar_em_maiusculas(self, [self.var_motivo])
        ttk.Combobox(c, textvariable=self.var_motivo, values=MOTIVOS, width=16).pack(side="left", padx=6)
        ttk.Button(c, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(c, text="↩ Devolver item", style="Primario.TButton", command=self.devolver).pack(side="right", padx=(8, 8))
        ttk.Button(c, text="Guardar", command=self.guardar).pack(side="right")
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Label(c, text="Guardar deixa a devolução em aberto: nada muda no estoque nem nas contas até concluir.",
                  style="CardSuave.TLabel").pack(side="left")
        ttk.Button(c, text="Devoluções abertas (F4)", command=self.ver_abertas).pack(side="right")
        ttk.Button(c, text="Devoluções feitas (F3)", command=self.ver_feitas).pack(side="right", padx=6)
        self.bind("<F3>", lambda _e: self.ver_feitas())
        self.bind("<F4>", lambda _e: self.ver_abertas())
        if venda_id:
            self.carregar_venda(venda_id)
        else:
            self.after(100, self.campo_produto.focar)
            if opcao("dev_nao_concluidas"):  # como no original: ao abrir, mostra as que ficaram sem concluir
                self.after(200, self.avisar_nao_concluidas)

    def avisar_nao_concluidas(self):
        try:
            abertas = self.winfo_exists() and self.app.api.devolucoes_abertas()
        except ErroApi:
            abertas = []
        return self.ver_abertas() if abertas else None

    def produto_escolhido(self, produto: dict):
        try:
            vendas = self.app.api.vendas_do_produto(produto["id"])
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e), parent=self)
            return
        self.arvore_vendas.delete(*self.arvore_vendas.get_children())
        for v in vendas:
            self.arvore_vendas.insert("", "end", iid=str(v["venda_id"]), values=(
                v["venda_id"], v["data"], v["cliente"] or "consumidor", f"{v['vendida']:g}", f"{v['disponivel']:g}"))
        if not vendas:
            self.titulo_itens.config(text="Nenhuma venda recente com esse produto para devolver.")

    def venda_escolhida(self):
        sel = self.arvore_vendas.selection()
        if sel:
            self.carregar_venda(int(sel[0]))

    def abrir_numero(self):
        try:
            self.carregar_venda(int(self.var_venda.get()))
        except ValueError:
            messagebox.showinfo("Devolução", "Digite o número da venda.", parent=self)

    def carregar_venda(self, venda_id: int) -> bool:
        try:
            self.itens = self.app.api.itens_devolviveis(venda_id)
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e), parent=self)
            return False
        self.venda_id = venda_id
        self.titulo_itens.config(text=f"Venda {venda_id}: escolha o item, a quantidade e clique em Devolver.")
        self.arvore_itens.delete(*self.arvore_itens.get_children())
        escolhido = self.campo_produto.escolhido
        por_id = {p["id"]: p for p in self.produtos}
        for item in self.itens:
            iid = str(item["produto_id"])
            self.arvore_itens.insert("", "end", iid=iid, values=(
                f"{item['codigo']} · {item['descricao']}", f"{item['vendida']:g}", f"{item['devolvida']:g}",
                f"{item['disponivel']:g}", brl(item["preco"]),
                *(valor_coluna(por_id.get(item["produto_id"], {}), c[0], brl) for c in self.extras)))
            if escolhido and escolhido["id"] == item["produto_id"]:
                self.arvore_itens.selection_set(iid)
        if not self.arvore_itens.selection() and self.itens:
            self.arvore_itens.selection_set(str(self.itens[0]["produto_id"]))
        return True

    def _item_e_quantidade(self) -> tuple[dict, float] | None:
        sel = self.arvore_itens.selection()
        if self.venda_id is None or not sel:
            messagebox.showinfo("Devolução", "Escolha a venda e o item a devolver.", parent=self)
            return None
        item = next(i for i in self.itens if str(i["produto_id"]) == sel[0])
        try:
            qtd = para_numero(self.var_qtd.get())
        except ValueError:
            qtd = 0
        if qtd <= 0:
            messagebox.showinfo("Devolução", "Quantidade inválida.", parent=self)
            return None
        return item, qtd

    def guardar(self) -> dict | None:
        """Põe o item na devolução em aberto desta venda, para concluir depois."""
        escolha = self._item_e_quantidade()
        if escolha is None:
            return None
        item, qtd = escolha
        try:
            r = self.app.api.guardar_devolucao(self.venda_id, [(item["produto_id"], qtd)], self.var_motivo.get())
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e), parent=self)
            return None
        messagebox.showinfo("Devolução", f"Guardado: {qtd:g} × {item['descricao']}.\nPara terminar, abra Devoluções abertas (F4) e conclua.",
                            parent=self)
        return r

    def ver_feitas(self):
        return JanelaDevolucoesFeitas(self.app)

    def ver_abertas(self):
        return JanelaDevolucoesAbertas(self.app, self)

    def devolver(self) -> dict | None:
        escolha = self._item_e_quantidade()
        if escolha is None:
            return None
        item, qtd = escolha
        try:
            data = datetime.strptime(self.var_data.get().strip(), "%d/%m/%Y").date().isoformat()
        except ValueError:
            messagebox.showinfo("Devolução", "Data inválida (use DD/MM/AAAA).", parent=self)
            return None
        if not messagebox.askyesno("Devolução", f"Devolver {qtd:g} × {item['descricao']} da venda {self.venda_id}?\n"
                                   f"Valor: {brl(qtd * item['preco'])}. O produto volta ao estoque.", parent=self):
            return None
        try:
            r = self.app.api.devolver(self.venda_id, [(item["produto_id"], qtd)], self.var_motivo.get(), uuid.uuid4().hex,
                                      caixa_da_devolucao(self.app), data)
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e), parent=self)
            return None
        messagebox.showinfo("Devolução", resumo_da_devolucao(r), parent=self)
        self.carregar_venda(self.venda_id)
        return r


class JanelaDevolucoesFeitas(Janela):
    """Devoluções já concluídas, com os filtros do original. Duplo clique abre a venda, onde se estorna ou cancela."""
    AJUDA = "devolucao"

    def __init__(self, app):
        super().__init__(app, "Devoluções feitas", "1120x480")
        self.filtro = FiltroMovimento(self, [("", "Nº ou cliente"), ("venda", "Nº da venda"), ("vendedor", "Vendedor"), ("produto", "Produto")], self.carregar)
        self.filtro.pack(fill="x", padx=12, pady=(22, 6))
        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(0, 10))
        ttk.Button(rodape, text="🖨 Extrato da devolução", command=self.extrato).pack(side="left")
        ttk.Button(rodape, text="Produtos devolvidos…", command=self.produtos_devolvidos).pack(side="left", padx=6)
        self.rotulo = MostrarMais(rodape, self.carregar)
        self.rotulo.pack(side="left", padx=6)
        self.grade = montar_grade(self, [
            ("id", "Nº", 50, "e", False), ("data", "Data", 90, "center", False), ("venda", "Venda", 75, "e", False), ("cliente", "Cliente", 170, "w", True),
            ("vendedor", "Vendedor", 110, "w", False), ("itens", "Itens", 230, "w", True), ("valor", "Valor", 90, "e", False),
            ("motivo", "Motivo", 120, "w", False), ("situacao", "Situação", 90, "center", False)])
        self.grade.pack(fill="both", expand=True, padx=12, pady=6)
        self.grade.bind("<Double-1>", lambda _e: self.abrir_venda())
        self.grade.bind("<Return>", lambda _e: self.abrir_venda())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.carregar()

    def carregar(self) -> int:
        consulta = self.filtro.consulta()
        if consulta is None:
            return 0
        try:
            linhas = self.app.api.devolucoes(**self.rotulo.da_consulta(consulta))
        except ErroApi as e:
            messagebox.showerror("Devoluções", str(e), parent=self)
            return 0
        self.grade.delete(*self.grade.get_children())
        for d in linhas:
            self.grade.insert("", "end", iid=str(d["id"]), values=(d["id"], _data_tela(d["data"]), d["venda_id"], d["cliente"] or "consumidor", d["vendedor"],
                                                                  d["itens"] or "", brl(d["valor"]), d["motivo"], d["situacao"].capitalize()))
        self.rotulo.mostrar(len(linhas), "   ·   duplo clique abre a venda")
        return len(linhas)

    def extrato(self):
        sel = self.grade.selection()
        if not sel:
            messagebox.showinfo("Extrato", "Selecione uma devolução na lista.", parent=self)
            return None
        from opensac_terminal.telas.relatorios import JanelaRelatorioDaVenda
        return JanelaRelatorioDaVenda(self.app, "extrato_devolucao", int(sel[0]), campo="devolucao_id")

    def produtos_devolvidos(self):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        return JanelaRelatorios(self.app, "produtos_devolvidos")

    def abrir_venda(self):
        sel = self.grade.selection()
        if not sel:
            return None
        from opensac_terminal.telas.vendas import JanelaVenda
        j = JanelaVenda(self.app)
        j.mostrar_venda(int(self.grade.set(sel[0], "venda")))
        return j


class JanelaDevolucoesAbertas(Janela):
    """Devoluções guardadas: concluir (F2) ou excluir."""
    AJUDA = "devolucao"

    def __init__(self, app, origem=None):
        super().__init__(app, "Devoluções abertas", "980x420")
        self.origem = origem
        self.linhas: list[dict] = []
        self.barra([("✔ Concluir (F2)", self.concluir, "concluir"), ("🗑 Excluir (Delete)", self.excluir, "excluir"), None,
                    ("⟳ Atualizar (F5)", self.carregar, "atualizar")])
        q, c = quadro(self)
        q.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        self.grade = montar_grade(c, [
            ("id", "Nº", 50, "e", False), ("data", "Data", 90, "center", False), ("venda", "Venda", 70, "e", False),
            ("cliente", "Cliente", 170, "w", True), ("vendedor", "Vendedor", 110, "w", False), ("itens", "Itens", 250, "w", True),
            ("valor", "Valor", 90, "e", False), ("motivo", "Motivo", 120, "w", True)])
        self.grade.pack(fill="both", expand=True)
        for tecla, acao in (("<F2>", self.concluir), ("<Delete>", self.excluir), ("<F5>", self.carregar), ("<Escape>", self.destroy)):
            self.bind(tecla, lambda _e, a=acao: a())
        self.carregar()

    def carregar(self) -> None:
        try:
            self.linhas = self.app.api.devolucoes_abertas()
        except ErroApi as e:
            messagebox.showerror("Devoluções abertas", str(e), parent=self)
            return
        self.grade.delete(*self.grade.get_children())
        for d in self.linhas:
            self.grade.insert("", "end", iid=str(d["id"]), values=(
                d["id"], "/".join(reversed(d["data"].split("-"))), d["venda_id"], d["cliente"] or "consumidor", d["vendedor"],
                ", ".join(f"{i['quantidade']:g} × {i['descricao']}" for i in d["itens"]), brl(d["valor"]), d["motivo"] or ""))
        if self.linhas:
            self.grade.selection_set(str(self.linhas[0]["id"]))
            self.grade.focus(str(self.linhas[0]["id"]))

    def _marcada(self) -> dict | None:
        sel = self.grade.selection()
        return next((d for d in self.linhas if sel and str(d["id"]) == sel[0]), None)

    def concluir(self) -> bool:
        d = self._marcada()
        if d is None or not messagebox.askyesno("Devolução", f"Concluir esta devolução?\nVenda {d['venda_id']}, {brl(d['valor'])}. "
                                                "O produto volta ao estoque.", parent=self):
            return False
        try:
            r = self.app.api.concluir_devolucao_aberta(d["id"], caixa_da_devolucao(self.app))
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e), parent=self)
            return False
        messagebox.showinfo("Devolução", resumo_da_devolucao(r), parent=self)
        self._mudou()
        return True

    def excluir(self) -> bool:
        d = self._marcada()
        if d is None or not messagebox.askyesno("Devolução", f"Excluir a devolução em aberto da venda {d['venda_id']}?", parent=self):
            return False
        try:
            self.app.api.excluir_devolucao_aberta(d["id"])
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e), parent=self)
            return False
        self._mudou()
        return True

    def _mudou(self) -> None:
        self.carregar()
        if self.origem is not None and self.origem.winfo_exists() and self.origem.venda_id:
            self.origem.carregar_venda(self.origem.venda_id)
