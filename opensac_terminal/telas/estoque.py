"""Perdas, consumo interno e doações."""
import tkinter as tk
import uuid
from datetime import date
from tkinter import messagebox, ttk

from opensac_core.servicos import MOTIVOS_PERDA, TIPOS_BAIXA
from opensac_terminal.busca import filtrar_produtos
from opensac_terminal.cliente import ErroApi
from opensac_terminal.opcoes_locais import detalhes_produto
from opensac_terminal.telas.base import (
    Grade,
    Janela,
    avisar_ao_fechar,
    brl,
    brl_custo,
    digitar_em_maiusculas,
    ligar_ficha_produto,
    montar_grade,
    para_numero,
)
from opensac_terminal.telas.filtro_movimento import FiltroMovimento
from opensac_terminal.telas.registro import _data_banco, _data_tela
from opensac_terminal.telas.vendas import CampoBusca, RascunhoVenda, lancar_digitado


class JanelaBaixa(RascunhoVenda, Janela):
    """Perda, consumo interno ou doação: tira produtos do estoque sem venda. F2 conclui."""
    AJUDA = "estoque"

    TITULO = {"perda": "Registro de perda", "consumo": "Consumo interno", "doacao": "Doação"}

    def __init__(self, app, tipo: str):
        super().__init__(app, self.TITULO[tipo], "1000x540")
        self.tipo = tipo
        self.itens: list[tuple[dict, float]] = []
        self.chave = uuid.uuid4().hex
        self.concluida: int | None = None
        try:
            self.produtos = [p for p in app.api.produtos() if p.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror(self.TITULO[tipo], str(e))
            self.after(0, self.destroy)
            return
        cab = ttk.Frame(self, style="Card.TFrame", padding=12)
        cab.pack(fill="x", padx=12, pady=(12, 6))
        self.var_motivo, self.var_dest, self.var_obs = tk.StringVar(), tk.StringVar(), tk.StringVar()
        digitar_em_maiusculas(self, [self.var_dest, self.var_obs])
        self.var_data = tk.StringVar(value=date.today().strftime("%d/%m/%Y"))
        ttk.Label(cab, text="Data", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Entry(cab, textvariable=self.var_data, width=11).grid(row=1, column=0, sticky="w", padx=(0, 20))
        if tipo == "perda":
            ttk.Label(cab, text="Motivo", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w")
            self.cb_motivo = ttk.Combobox(cab, textvariable=self.var_motivo, values=MOTIVOS_PERDA, state="readonly", width=20)
            self.cb_motivo.grid(row=1, column=1, sticky="w", padx=(0, 20))
        if tipo == "doacao":
            ttk.Label(cab, text="Donatário (quem recebe)", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w")
            ttk.Entry(cab, textvariable=self.var_dest, width=30).grid(row=1, column=1, sticky="w", padx=(0, 20))
        ttk.Label(cab, text="Observações", style="CardSuave.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Entry(cab, textvariable=self.var_obs, width=34).grid(row=1, column=2, sticky="w")

        add = ttk.Frame(self, style="Card.TFrame", padding=12)
        add.pack(fill="x", padx=12, pady=6)
        ttk.Label(add, text="Produto", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.campo_produto = CampoBusca(
            add, self, lambda t: filtrar_produtos(self.produtos, t),
            lambda p: f"{p['codigo']} · {p['descricao']}{detalhes_produto(p)}",
            lambda p: self.entrada_qtd.focus_set() or self.entrada_qtd.selection_range(0, "end"),
            listar_tudo=lambda: sorted(self.produtos, key=lambda p: p["descricao"].lower())[:8])
        self.campo_produto.usar_lista_produtos(produtos=lambda: self.produtos)
        self.campo_produto.grid(row=1, column=0, sticky="w", padx=(0, 12))
        ttk.Label(add, text="Quantidade", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w")
        self.var_qtd = tk.StringVar(value="1")
        self.entrada_qtd = ttk.Entry(add, textvariable=self.var_qtd, width=8)
        self.entrada_qtd.grid(row=1, column=1, sticky="w", padx=(0, 12))
        self.entrada_qtd.bind("<Return>", lambda _e: self.adicionar())
        ttk.Button(add, text="＋ Adicionar item", command=self.adicionar).grid(row=1, column=2)
        ttk.Button(add, text="Remover item", command=self.remover).grid(row=1, column=3, padx=8)

        corpo = ttk.Frame(self, style="Card.TFrame", padding=6)
        corpo.pack(fill="both", expand=True, padx=12, pady=6)
        cols = ("codigo", "produto", "unidade", "quantidade", "custo_un", "venda_un", "custo", "venda")
        self.arvore = Grade(corpo, columns=cols, show="headings", selectmode="browse", height=6)
        self.arvore.ordenavel = False  # os itens são guardados pela posição da linha
        for col, cab_t, larg in zip(cols, ("Código", "Produto", "Un.", "Qtd", "Preço custo", "Preço venda", "Total custo", "Total venda"),
                                    (80, 300, 50, 60, 100, 100, 110, 110)):
            self.arvore.heading(col, text=cab_t, anchor="w")
            self.arvore.column(col, width=larg, anchor="w", stretch=col == "produto")
        self.arvore.pack(fill="both", expand=True)
        ligar_ficha_produto(self.arvore, app)
        rodape = ttk.Frame(self, style="Card.TFrame", padding=12)
        rodape.pack(fill="x", padx=12, pady=(6, 12))
        self.rotulo_total = ttk.Label(rodape, text="Itens: 0   ·   Total custo: R$ 0,00   ·   Total venda: R$ 0,00", style="Card.TLabel")
        self.rotulo_total.pack(side="left")
        ttk.Button(rodape, text="✕ Cancelar", command=lambda: self.fechar()).pack(side="right")
        ttk.Button(rodape, text="✓ Concluir", style="Primario.TButton", command=self.concluir).pack(side="right", padx=8)
        self.bind("<F2>", lambda _e: (self.concluir(), "break")[1])
        avisar_ao_fechar(self, lambda: [(p["id"], q) for p, q in self.itens])  # o estoque só muda ao concluir: não há meio registro
        self.ligar_rascunho(tipo)
        self.after(100, self.campo_produto.focar)

    RASC_NOME = "saída de estoque"

    def _dados_rascunho(self) -> dict:
        return {"itens": [{"id": p["id"], "q": q} for p, q in self.itens], "chave": self.chave,
                "campos": [v.get() for v in (self.var_motivo, self.var_dest, self.var_obs)],
                "total": sum(p["preco"] * q for p, q in self.itens)}

    def _item_do_rascunho(self, prod: dict, i: dict) -> tuple:
        return prod, i["q"]

    def restaurar_rascunho(self, itens, dados):
        self.itens, self.chave = itens, dados.get("chave") or self.chave
        for var, texto in zip((self.var_motivo, self.var_dest, self.var_obs), dados.get("campos") or ()):
            var.set(texto)
        self._redesenhar()

    def adicionar(self):
        produto = self.campo_produto.escolhido
        if produto is None:
            messagebox.showinfo(self.TITULO[self.tipo], "Escolha um produto na lista de sugestões.")
            return
        try:
            qtd = para_numero(self.var_qtd.get())
            if qtd <= 0:
                raise ValueError
        except ValueError:
            messagebox.showinfo(self.TITULO[self.tipo], "Quantidade inválida.")
            return
        self.itens.append((produto, qtd))
        self._redesenhar()
        self.campo_produto.limpar()
        self.var_qtd.set("1")
        self.campo_produto.focar()

    def remover(self):
        sel = self.arvore.selection()
        if sel:
            del self.itens[self.arvore.index(sel[0])]
            self._redesenhar()

    def _redesenhar(self):
        self.agendar_rascunho()
        self.arvore.delete(*self.arvore.get_children())
        custo = venda = 0.0
        for produto, qtd in self.itens:
            c, v = produto.get("custo", 0) * qtd, produto["preco"] * qtd
            custo, venda = custo + c, venda + v
            self.arvore.insert("", "end", values=(produto["codigo"], produto["descricao"], produto.get("unidade") or "UN", f"{qtd:g}",
                                                  brl_custo(produto.get("custo", 0)), brl(produto["preco"]), brl(c), brl(v)))
        self.rotulo_total.config(text=f"Itens: {len(self.itens)}   ·   Total custo: {brl(custo)}   ·   Total venda: {brl(venda)}")

    def concluir(self) -> bool:
        if self.concluida:
            messagebox.showinfo(self.TITULO[self.tipo], f"Este registro já foi concluído (nº {self.concluida}).")
            return False
        if not lancar_digitado(self, self.campo_produto, self.TITULO[self.tipo]):
            return False
        if not self.itens:
            messagebox.showinfo(self.TITULO[self.tipo], "Adicione ao menos um item.")
            return False
        try:
            data = _data_banco(self.var_data.get())
        except ValueError as e:
            messagebox.showinfo(self.TITULO[self.tipo], str(e))
            return False
        try:
            self.concluida = self.app.api.registrar_baixa(
                self.tipo, [(p["id"], q) for p, q in self.itens], motivo=self.var_motivo.get(),
                destinatario=self.var_dest.get(), observacoes=self.var_obs.get().strip(), chave=self.chave, data=data)
        except ErroApi as e:
            messagebox.showerror(self.TITULO[self.tipo], f"Não foi possível registrar: {e}")
            return False
        self.descartar_rascunho()
        messagebox.showinfo(self.TITULO[self.tipo], f"Registro {self.concluida} concluído. O estoque foi atualizado.")
        self.destroy()
        return True


class JanelaVerBaixa(Janela):
    """Uma perda, consumo ou doação já registrada: itens, totais e observação."""
    AJUDA = "estoque"

    def __init__(self, app, b: dict):
        super().__init__(app, f"{TIPOS_BAIXA[b['tipo']]} nº {b['id']} ({b['situacao']})", "860x420")
        self.baixa = b
        topo = ttk.Frame(self, style="Card.TFrame", padding=12)
        topo.pack(fill="x", padx=12, pady=(12, 6))
        quem = b["motivo"] or b["destinatario"] or ""
        ttk.Label(topo, text=f"Data {_data_tela(b['data'])}" + (f"   ·   {quem}" if quem else ""), style="Card.TLabel").pack(anchor="w")
        linha = ttk.Frame(topo, style="Plano.TFrame")
        linha.pack(fill="x", pady=(8, 0))
        ttk.Label(linha, text="Observações", style="Card.TLabel").pack(side="left")
        self.var_obs = tk.StringVar(value=b["observacoes"] or "")
        digitar_em_maiusculas(self, [self.var_obs])
        ttk.Entry(linha, textvariable=self.var_obs).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(linha, text="Salvar observação", command=self.salvar_obs).pack(side="left")
        self.arvore = montar_grade(self, [
            ("codigo", "Código", 80, "w", False), ("descricao", "Produto", 280, "w", True), ("un", "Un.", 50, "center", False),
            ("qtd", "Qtd", 70, "e", False), ("custo", "Total custo", 110, "e", False), ("venda", "Total venda", 110, "e", False)])
        self.arvore.pack(fill="both", expand=True, padx=12, pady=6)
        ligar_ficha_produto(self.arvore, app)
        for i in b["itens"]:
            self.arvore.insert("", "end", values=(i["codigo"], i["descricao"], i["unidade"] or "UN", f"{i['quantidade']:g}",
                                                  brl(i["total_custo"]), brl(i["total_venda"])))
        ttk.Label(self, style="Suave.TLabel", text=f"Total custo {brl(sum(i['total_custo'] for i in b['itens']))}   ·   "
                  f"Total venda {brl(sum(i['total_venda'] for i in b['itens']))}").pack(anchor="w", padx=16, pady=(0, 10))
        self.bind("<Escape>", lambda _e: self.destroy())

    def salvar_obs(self) -> bool:
        try:
            self.app.api.observacoes_da_baixa(self.baixa["id"], self.var_obs.get().strip())
        except ErroApi as e:
            messagebox.showerror("Observações", str(e), parent=self)
            return False
        messagebox.showinfo("Observações", "Observação salva.", parent=self)
        return True


class JanelaBaixas(Janela):
    """Perdas, consumo interno e doações já registrados; permite estornar (devolve ao estoque)."""
    AJUDA = "estoque"

    def __init__(self, app):
        super().__init__(app, "Baixas de estoque", "1040x500")
        _q, self.botoes = self.barra([("Nova perda", lambda: JanelaBaixa(app, "perda"), "perda"),
                                      ("Consumo interno", lambda: JanelaBaixa(app, "consumo"), "consumo"),
                                      ("Nova doação", lambda: JanelaBaixa(app, "doacao"), "doacao"), None,
                                      ("Estornar", self.estornar, "estornar"), ("⟳ Atualizar", self.carregar, "atualizar"), None,
                                      ("Relatórios ▾", self.menu_relatorios, "relatorios")])
        corpo = ttk.Frame(self, style="Card.TFrame", padding=6)
        corpo.pack(fill="both", expand=True, padx=12, pady=6)
        self.filtro = FiltroMovimento(corpo, [("", "Nº, motivo ou donatário"), ("produto", "Produto")], self.carregar, "Card.TLabel")
        self.filtro.pack(fill="x", pady=(2, 8))
        ttk.Label(self.filtro, text="Tipo", style="Card.TLabel").pack(side="left", padx=(12, 6))
        self.cb_tipo = ttk.Combobox(self.filtro, state="readonly", width=16, values=["Todos", *TIPOS_BAIXA.values()])
        self.cb_tipo.current(0)
        self.cb_tipo.pack(side="left")
        self.cb_tipo.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        cols = ("id", "tipo", "data", "detalhe", "custo", "venda", "situacao")
        self.arvore = Grade(corpo, columns=cols, show="headings", selectmode="browse")
        for col, cab, larg in zip(cols, ("Nº", "Tipo", "Data", "Motivo / donatário", "No custo", "No preço", "Situação"),
                                  (50, 120, 90, 190, 100, 100, 100)):
            self.arvore.heading(col, text=cab, anchor="w")
            self.arvore.column(col, width=larg, anchor="w")
        self.arvore.tag_configure("estornada", foreground="#9ca3af")
        self.arvore.pack(fill="both", expand=True)
        self.arvore.bind("<Double-1>", lambda _e: self.ver())
        self.arvore.bind("<Return>", lambda _e: self.ver())
        self.rotulo = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.rotulo.pack(fill="x", padx=16, pady=(0, 10))
        self.carregar()

    def ver(self):
        """Duplo clique ou Enter: os itens do registro e a observação, que pode ser corrigida mesmo depois de concluído."""
        esc = self._escolhida()
        if not esc:
            return None
        try:
            return JanelaVerBaixa(self.app, self.app.api.baixa(esc[0]))
        except ErroApi as e:
            messagebox.showerror("Outras saídas", str(e), parent=self)
            return None

    def carregar(self):
        consulta = self.filtro.consulta()
        if consulta is None:
            return
        try:
            dados = self.app.api.baixas(tipo=next((k for k, r in TIPOS_BAIXA.items() if r == self.cb_tipo.get()), ""), **consulta)
        except ErroApi as e:
            self.rotulo.config(text=str(e))
            return
        self.arvore.delete(*self.arvore.get_children())
        for b in dados:
            self.arvore.insert("", "end", iid=str(b["id"]), tags=(b["situacao"],), values=(
                b["id"], TIPOS_BAIXA[b["tipo"]], _data_tela(b["data"]), b["motivo"] or b["destinatario"] or "",
                brl(b["total_custo"]), brl(b["total_venda"]), b["situacao"].capitalize()))
        self.rotulo.config(text=f"{len(dados)} registro(s)")

    def estornar(self) -> bool:
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo("Estornar", "Escolha um registro na lista.")
            return False
        if self.arvore.item(sel[0], "tags")[0] == "estornada":
            messagebox.showinfo("Estornar", f"O registro {sel[0]} já foi estornado.")
            return False
        if not messagebox.askyesno("Estornar", f"Estornar o registro {sel[0]}? Os produtos voltam ao estoque."):
            return False
        try:
            self.app.api.estornar_baixa(int(sel[0]))
        except ErroApi as e:
            messagebox.showerror("Estornar", str(e))
            return False
        self.carregar()
        return True

    # relatórios de cada tela no original (Perdas, Consumo interno, Doações), juntos aqui num menu só
    RELATORIOS = [("Perdas", [("Extrato", "perdas_extrato"), ("Total por motivo", "perdas_por_motivo"),
                              ("Total por produto", "perdas_por_produto")]),
                  ("Consumo interno", [("Extrato", "consumo_extrato"), ("Total por produto", "consumo_por_produto")]),
                  ("Doações", [("Extrato", "doacoes_extrato"), ("Total por produto", "doacoes_por_produto")])]

    def _escolhida(self) -> tuple[int, str] | None:
        sel = self.arvore.selection()
        return (int(sel[0]), self.arvore.set(sel[0], "tipo")) if sel else None

    def menu_relatorios(self):
        menu = tk.Menu(self, tearoff=0)
        esc = self._escolhida()
        menu.add_command(label="Esta movimentação (guia)", command=self.guia_doacao, state="normal" if esc else "disabled")
        for grupo, itens in self.RELATORIOS:
            menu.add_separator()
            for rotulo, nome in itens:
                menu.add_command(label=f"{grupo}: {rotulo}", command=lambda n=nome: self.abrir_relatorio(n))
        botao = getattr(self, "botoes", {}).get("relatorios")
        x, y = (botao.winfo_rootx(), botao.winfo_rooty() + botao.winfo_height()) if botao else self.winfo_pointerxy()
        menu.tk_popup(x, y)
        return menu

    def guia_doacao(self):
        esc = self._escolhida()
        if not esc:
            messagebox.showinfo("Esta movimentação", "Selecione um registro na lista.", parent=self)
            return None
        from opensac_terminal.telas.relatorios import JanelaRelatorioDaVenda
        return JanelaRelatorioDaVenda(self.app, "guia_doacao", esc[0], campo="baixa_id")

    def abrir_relatorio(self, nome: str):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        return JanelaRelatorios(self.app, nome)
