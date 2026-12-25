"""Consultas e relatórios do cadastro de Produtos (como no manual do original): Últimas vendas, Últimas compras,
Movimentação de estoque, Alteração manual de estoque, e as opções da Tabela de preços e do Estoque."""
import tkinter as tk
from calendar import monthrange
from datetime import date, timedelta
from tkinter import messagebox, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, montar_grade
from opensac_terminal.telas.contas import _Dialogo
from opensac_terminal.telas.filtro_movimento import MostrarMais

CONSULTAS = {
    "vendas": ("Últimas vendas", [("data", "Data", 90, "w", False), ("venda", "Venda", 70, "e", False),
                                  ("cliente", "Cliente", 220, "w", True), ("vendedor", "Vendedor", 130, "w", False),
                                  ("quantidade", "Quantidade", 90, "e", False), ("preco_unitario", "Preço unit.", 100, "e", False)]),
    "compras": ("Últimas compras", [("data", "Data", 90, "w", False), ("compra", "Compra", 70, "e", False),
                                    ("fornecedor", "Fornecedor", 220, "w", True), ("documento", "Documento", 100, "w", False),
                                    ("quantidade", "Quantidade", 90, "e", False), ("custo_unitario", "Custo unit.", 100, "e", False)]),
    "movimentacao": ("Movimentação de estoque", [("data", "Data", 90, "w", False), ("tipo", "Tipo", 170, "w", True),
                                                 ("documento", "Documento", 90, "e", False), ("entrada", "Entrada", 90, "e", False),
                                                 ("saida", "Saída", 90, "e", False)]),
    "manual": ("Alteração manual de estoque", [("quando", "Quando", 140, "w", False), ("codigo", "Código", 80, "w", False),
                                               ("descricao", "Descrição", 200, "w", True), ("antes", "Antes", 70, "e", False),
                                               ("depois", "Depois", 70, "e", False), ("diferenca", "Diferença", 80, "e", False),
                                               ("usuario", "Usuário", 90, "w", False), ("motivo", "Motivo", 160, "w", False)]),
}


def _texto(valor) -> str:
    if isinstance(valor, float):
        return f"{num_txt(valor)}"
    return "" if valor is None else str(valor)


class JanelaConsultaProduto(Janela):
    """Lista só leitura de uma das consultas do produto (produto_id None = todos, na alteração manual)."""
    AJUDA = "consultas_produto"

    def __init__(self, app, tipo: str, produto: dict | None = None):
        titulo, colunas = CONSULTAS[tipo]
        nome = f" — {produto.get('codigo', '')} {produto.get('descricao', '')}" if produto else " — todos os produtos"
        super().__init__(app, titulo + nome, "900x480")
        self.tipo, self.produto, self.colunas = tipo, produto, colunas
        self.arvore = montar_grade(self, colunas)
        self.arvore.pack(fill="both", expand=True, padx=12, pady=12)
        if tipo == "vendas":
            self.arvore.bind("<Double-1>", lambda _e: self.abrir_venda())
            self.arvore.bind("<Return>", lambda _e: self.abrir_venda())
        self.rodape = MostrarMais(self, self.carregar, "TLabel")
        self.rodape.pack(anchor="w", padx=12, pady=(0, 10))
        self.carregar()

    def abrir_venda(self):
        """Duplo clique ou Enter numa das últimas vendas: abre aquela venda, como no original."""
        sel = self.arvore.selection()
        if not sel:
            return None
        from opensac_terminal.telas.vendas import JanelaVenda
        j = JanelaVenda(self.app)
        j.mostrar_venda(int(self.arvore.set(sel[0], "venda")))
        return j

    def carregar(self) -> None:
        self.arvore.delete(*self.arvore.get_children())
        try:
            self.linhas = self.app.api.produto_consulta(self.tipo, (self.produto or {}).get("id"), **self.rodape.da_consulta({}))
        except ErroApi as e:
            self.linhas = []
            messagebox.showerror(self.title(), str(e), parent=self)
            return
        for linha in self.linhas:
            self.arvore.insert("", "end", values=[_texto(linha.get(c[0])) for c in self.colunas])
        self.rodape.mostrar(len(self.linhas))


RELATORIOS = {"tabela_precos": "Tabela de preços", "estoque": "Estoque",
              "estoque_sintetico": "Estoque sintético", "estoque_analitico": "Estoque analítico"}
AGRUPAR = {"Não agrupar": "", "Por grupo": "grupo", "Por fabricante": "fabricante"}


class DialogoRelatorioProdutos(_Dialogo):
    """Opções antes do relatório: agrupar, grupo, fabricante; na tabela de preços até 5 tabelas e o
    estoque; no estoque sintético a base (custo ou venda). Devolve (nome do relatório, extra)."""
    MAX_TABELAS = 5  # como no original; “sem limite” em Configurações gerais > Relatórios

    def __init__(self, janela, app, nome: str):
        super().__init__(janela, RELATORIOS[nome])
        self.nome = nome
        ttk.Label(self.c, text="Agrupar", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.cb_agrupar = ttk.Combobox(self.c, values=list(AGRUPAR), state="readonly", width=16)
        self.cb_agrupar.set("Não agrupar")
        self.cb_agrupar.grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=(0, 8))
        self.var_grupo, _e = self.campo(0, 1, "Só do grupo", largura=16)
        self.var_fabricante, _e = self.campo(0, 2, "Só do fabricante", largura=16)
        self.vars_tabela: dict[int, tk.BooleanVar] = {}
        self.var_estoque = tk.BooleanVar(value=False)
        self.cb_base = None
        if nome == "tabela_precos":
            self._opcoes_tabela(app)
        elif nome == "estoque_sintetico":
            ttk.Label(self.c, text="Valor do estoque a preço de", style="CardSuave.TLabel").grid(row=2, column=0, columnspan=2, sticky="w")
            self.cb_base = ttk.Combobox(self.c, values=("Custo", "Venda"), state="readonly", width=16)
            self.cb_base.set("Custo")
            self.cb_base.grid(row=3, column=0, sticky="w", pady=(0, 8))

    def _opcoes_tabela(self, app) -> None:
        try:
            if app.api.preferencias().get("relatorio_tabelas_sem_limite") == "1":
                self.MAX_TABELAS = 1000
        except ErroApi:
            pass
        try:
            tabelas = app.api.tabelas_preco(so_ativas=True)
        except ErroApi:
            tabelas = []
        ttk.Label(self.c, text=f"Tabelas de preço ao lado ({'quantas quiser' if self.MAX_TABELAS > 5 else 'até 5'}; nenhuma = só o preço de venda)",
                  style="CardSuave.TLabel").grid(row=2, column=0, columnspan=3, sticky="w")
        caixas = ttk.Frame(self.c, style="Card.TFrame")
        caixas.grid(row=3, column=0, columnspan=3, sticky="w", pady=(0, 6))
        for i, t in enumerate(tabelas):
            var = tk.BooleanVar(value=False)
            self.vars_tabela[t["id"]] = var
            ttk.Checkbutton(caixas, text=t["nome"], variable=var).grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 12))
        ttk.Checkbutton(self.c, text="Mostrar o estoque", variable=self.var_estoque).grid(row=4, column=0, columnspan=3, sticky="w")

    def ok(self):
        tabelas = [str(i) for i, v in self.vars_tabela.items() if v.get()]
        if len(tabelas) > self.MAX_TABELAS:
            messagebox.showwarning(self.title(), f"Escolha no máximo {self.MAX_TABELAS} tabelas de preço.", parent=self)
            return
        extra = {"agrupar": AGRUPAR[self.cb_agrupar.get()], "grupo": self.var_grupo.get().strip(),
                 "fabricante": self.var_fabricante.get().strip(), "tabelas": ",".join(tabelas),
                 "estoque": "1" if self.var_estoque.get() else ""}
        nome = self.nome
        if nome == "estoque":  # "Estoque" do menu: o sintético a preço de custo
            nome = "estoque_sintetico"
        elif self.cb_base is not None:
            extra["base"] = "venda" if self.cb_base.get() == "Venda" else ""
        self.resultado = (nome, extra)
        self.destroy()


def abrir_relatorio(janela, app, nome: str, extra: dict | None = None) -> bool:
    """Pergunta as opções (ou usa `extra` dado) e abre o relatório na janela de Relatórios."""
    escolha = (nome if nome != "estoque" else "estoque_sintetico", extra) if extra is not None \
        else DialogoRelatorioProdutos(janela, app, nome).esperar()
    if not escolha:
        return False
    from opensac_terminal.telas.relatorios import JanelaRelatorios
    JanelaRelatorios(app, abrir=escolha[0], extra=escolha[1]).gerar()  # já abre com o relatório pronto
    return True


class _DialogoFiltro(_Dialogo):
    """Diálogo com as listas Só do grupo / Só do fabricante."""

    def filtro_grupo_fabricante(self, app, linha: int) -> None:
        try:
            grupos = [""] + [c["nome"] for c in app.api.classificacoes("grupo")]
            fabricantes = [""] + [c["nome"] for c in app.api.classificacoes("fabricante")]
        except ErroApi:
            grupos = fabricantes = [""]
        self.cb_grupo = self._combo(linha, 0, "Só do grupo", grupos)
        self.cb_fab = self._combo(linha, 1, "Só do fabricante", fabricantes)

    def _combo(self, linha, coluna, rotulo, valores):
        ttk.Label(self.c, text=rotulo, style="CardSuave.TLabel").grid(row=linha, column=coluna, sticky="w")
        cb = ttk.Combobox(self.c, values=valores, state="readonly", width=18)
        cb.current(0)
        cb.grid(row=linha + 1, column=coluna, sticky="ew", padx=(0, 10), pady=(0, 8))
        return cb


class DialogoSugestaoCompra(_DialogoFiltro):
    """Produtos > Consultas > Sugestão de compra: dias a suprir, período das vendas, colunas a mostrar e grupo/fabricante."""
    EXIBIR = (("gtin", "GTIN"), ("referencia", "Referência"), ("fabricante", "Fabricante"), ("grupo", "Grupo"),
              ("compras", "Compras no período"), ("vendas", "Vendas no período"), ("zeradas", "Sugestões zeradas"))
    MESES = ("", "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro")

    def __init__(self, janela, app):
        super().__init__(janela, "Sugestão de compra")
        hoje = date.today()
        self.var_dias, e = self.campo(0, 0, "Sugerir compra para (dias)", "30", 8)
        self.cb_mes = self._combo(2, 0, "Mês", self.MESES)
        self.var_ano, _e = self.campo(2, 1, "Ano", str(hoje.year), 6)
        self.var_de, _e = self.campo(4, 0, "Data inicial", (hoje - timedelta(days=30)).strftime("%d/%m/%Y"), 11)
        self.var_ate, _e = self.campo(4, 1, "Data final", hoje.strftime("%d/%m/%Y"), 11)
        self.cb_mes.bind("<<ComboboxSelected>>", lambda _e: self.mes_inteiro())
        self.filtro_grupo_fabricante(app, 6)
        ttk.Label(self.c, text="Exibir", style="CardSuave.TLabel").grid(row=8, column=0, sticky="w")
        self.vars_exibir = {}
        for n, (chave, nome) in enumerate(self.EXIBIR):
            self.vars_exibir[chave] = tk.BooleanVar(value=False)
            ttk.Checkbutton(self.c, text=nome, variable=self.vars_exibir[chave]).grid(row=9 + n // 2, column=n % 2, sticky="w", padx=(0, 10))
        e.focus_set()
        e.selection_range(0, "end")

    def mes_inteiro(self) -> None:
        """Escolher o mês preenche as duas datas."""
        mes, ano = self.cb_mes.current(), self.var_ano.get().strip()
        if mes > 0 and ano.isdigit() and len(ano) == 4:
            self.var_de.set(f"01/{mes:02d}/{ano}")
            self.var_ate.set(f"{monthrange(int(ano), mes)[1]:02d}/{mes:02d}/{ano}")

    def ok(self):
        if not self.var_dias.get().strip().isdigit() or not 1 <= int(self.var_dias.get()) <= 999:
            messagebox.showwarning(self.title(), "Diga para quantos dias comprar (1 a 999).", parent=self)
            return
        self.resultado = {"dias": self.var_dias.get().strip(), "de": self.var_de.get(), "ate": self.var_ate.get(),
                          "grupo": self.cb_grupo.get(), "fabricante": self.cb_fab.get(),
                          "exibir": ",".join(k for k, v in self.vars_exibir.items() if v.get() and k != "zeradas"),
                          "zeradas": "1" if self.vars_exibir["zeradas"].get() else ""}
        self.destroy()


def sugestao_compra(janela, app, escolha: dict | None = None):
    """Pergunta as opções (ou usa `escolha`) e mostra a sugestão; “Filtrar novamente” pergunta de novo. Devolve a janela."""
    escolha = escolha or DialogoSugestaoCompra(janela, app).esperar()
    if not escolha:
        return None
    from opensac_terminal.telas.relatorios import JanelaRelatorios
    jan = JanelaRelatorios(app, abrir="sugestao_compra", extra={k: v for k, v in escolha.items() if k not in ("de", "ate")}, titulo="Sugestão de compra")
    jan.var_de.set(escolha["de"])
    jan.var_ate.set(escolha["ate"])

    def de_novo():
        nova = DialogoSugestaoCompra(jan, app).esperar()
        if nova:
            jan.var_de.set(nova["de"])
            jan.var_ate.set(nova["ate"])
            jan.extra_fixo = {k: v for k, v in nova.items() if v and k not in ("de", "ate")}
            jan.gerar()
    jan.botao_extra("Filtrar novamente", de_novo)
    jan.gerar()
    return jan


class DialogoZerarEstoque(_DialogoFiltro):
    """Produtos > Opções > Zerar estoque: por grupo e/ou fabricante, ou todos, com a caixinha de confirmação do original."""

    def __init__(self, janela, app):
        super().__init__(janela, "Zerar estoque")
        self.app = app
        self.filtro_grupo_fabricante(app, 0)
        self.var_tudo, self.var_certeza = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        ttk.Checkbutton(self.c, text="Todos os produtos", variable=self.var_tudo).grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(self.c, text="Sim, quero deixar o estoque desses produtos em zero",
                        variable=self.var_certeza).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(self.c, text="Faça um backup antes. Cada produto fica na consulta Alteração manual de estoque.",
                  style="CardSuave.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def ok(self):
        if not self.var_certeza.get():
            messagebox.showinfo(self.title(), "Marque a caixinha de confirmação para continuar.", parent=self)
            return
        try:
            self.resultado = self.app.api.zerar_estoque(self.cb_grupo.get(), self.cb_fab.get(), self.var_tudo.get())
        except ErroApi as e:
            messagebox.showinfo(self.title(), str(e), parent=self)
            return
        self.destroy()


class DialogoLote(_DialogoFiltro):
    """Produtos > Opções > Alterar preços / Alterar comissão: vários produtos de uma vez (filtro vazio = todos)."""
    ALVOS = {"Preço de venda": "venda", "Preço de custo": "custo", "Custo e venda": "ambos"}

    MARGENS = {"Margem (sobre a venda)": "margem", "Markup (sobre o custo)": "markup"}
    TITULOS = {"precos": "Alterar preços", "margem": "Alterar margem", "comissao": "Alterar comissão"}

    def __init__(self, janela, app, acao: str):
        super().__init__(janela, self.TITULOS[acao])
        self.alvos = self.MARGENS if acao == "margem" else self.ALVOS
        self.app, self.acao, self.cb_alvo, self.var_contem = app, acao, None, None
        rotulo = {"precos": "Reajuste (%) — negativo baixa", "margem": "Nova margem (%)", "comissao": "Nova comissão (%)"}[acao]
        self.var_valor, ent = self.campo(0, 0, rotulo, largura=14)
        ent.focus_set()
        if acao != "comissao":
            ttk.Label(self.c, text="Alterar" if acao == "precos" else "Tipo de margem", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w")
            self.cb_alvo = ttk.Combobox(self.c, values=list(self.alvos), state="readonly", width=24)
            self.cb_alvo.current(0)
            self.cb_alvo.grid(row=1, column=1, sticky="ew", padx=(0, 10), pady=(0, 8))
        self.filtro_grupo_fabricante(app, 2)
        if acao == "comissao":
            self.var_contem, _e = self.campo(4, 0, "Código ou descrição contém", largura=20, span=2)
        if acao == "margem":
            self.exemplo = ttk.Label(self.c, style="CardSuave.TLabel")
            self.exemplo.grid(row=5, column=0, columnspan=2, sticky="w")
            self.var_valor.trace_add("write", lambda *_a: self._mostrar_exemplo())
            self.cb_alvo.bind("<<ComboboxSelected>>", lambda _e: self._mostrar_exemplo())
            self._mostrar_exemplo()
        ttk.Label(self.c, text="Filtro em branco = todos os produtos. Vendas já feitas não mudam.",
                  style="CardSuave.TLabel").grid(row=6, column=0, columnspan=2, sticky="w")

    def _mostrar_exemplo(self) -> None:
        """Como no original: um exemplo com custo 100 antes de confirmar."""
        try:
            pct = float(self.var_valor.get().replace(",", "."))
            preco = 10000 / (100 - pct) if self.alvos[self.cb_alvo.get()] == "margem" else 100 + pct
            texto = f"Exemplo: custo R$ 100,00 → venda R$ {preco:,.2f}".replace(",", "x").replace(".", ",").replace("x", ".") if preco > 0 else ""
        except (ValueError, ZeroDivisionError):
            texto = ""
        self.exemplo.config(text=texto or "Muda o preço de venda a partir do custo. Produto sem custo não muda.")

    def _descricao(self, valor: float) -> str:
        filtro = " e ".join(x for x in (f"grupo {self.cb_grupo.get()}" if self.cb_grupo.get() else "",
                                        f"fabricante {self.cb_fab.get()}" if self.cb_fab.get() else "") if x)
        quais = f"dos produtos do {filtro}" if filtro else "de TODOS os produtos"
        if self.acao == "precos":
            return f"Reajustar em {num_txt(valor)}% o {self.cb_alvo.get().lower()} {quais}?"
        if self.acao == "margem":
            return f"Refazer o preço de venda {quais} com {self.alvos[self.cb_alvo.get()]} de {num_txt(valor)}%?"
        return f"Pôr comissão de {num_txt(valor)}% {quais}" + (f" com “{self.var_contem.get().strip()}”" if self.var_contem.get().strip() else "") + "?"

    def ok(self, confirmar=None):
        try:
            valor = float(self.var_valor.get().replace(",", "."))
        except ValueError:
            messagebox.showinfo(self.title(), "Informe o percentual.", parent=self)
            return
        perguntar = confirmar or (lambda texto: messagebox.askyesno(
            self.title(), texto + "\n\nNão dá para desfazer: o recomendado é fazer um backup antes. Continuar?", parent=self))
        if not perguntar(self._descricao(valor)):
            return
        try:
            n = self.app.api.produtos_em_lote(self.acao, valor, self.alvos[self.cb_alvo.get()] if self.cb_alvo else "",
                                              self.cb_grupo.get(), self.cb_fab.get(),
                                              self.var_contem.get().strip() if self.var_contem else "")
        except ErroApi as e:
            messagebox.showinfo(self.title(), str(e), parent=self)
            return
        self.resultado = n
        self.destroy()


class JanelaDesativarProdutos(Janela):
    """Produtos > Opções > Assistente para desativar produtos: sem estoque e sem movimentação há um tempo."""
    AJUDA = "consultas_produto"
    FILTROS = {"Sem movimentação recente": "recente", "Nunca tiveram movimentação": "nunca",
               "Sem movimentação recente, mas com antiga": "antiga"}

    def __init__(self, app, ao_concluir=None):
        super().__init__(app, "Desativar produtos", "820x540")
        self.minsize(760, 440)
        self.ao_concluir = ao_concluir
        ttk.Label(self, style="Suave.TLabel", wraplength=780, justify="left",
                  text="Lista os produtos ativos sem estoque e parados. Cuidado com os cadastrados há pouco tempo. Para voltar um "
                       "produto, mude Ativo para Sim no cadastro dele.").pack(fill="x", padx=14, pady=(26, 4))
        topo = ttk.Frame(self, padding=(14, 0))
        topo.pack(fill="x")
        self.cb = ttk.Combobox(topo, values=list(self.FILTROS), state="readonly", width=40)
        self.cb.current(0)
        self.cb.pack(side="left")
        ttk.Label(topo, text="Recente = últimos", style="Suave.TLabel").pack(side="left", padx=(12, 4))
        self.var_dias = tk.StringVar(value="365")
        ttk.Entry(topo, textvariable=self.var_dias, width=6, justify="right").pack(side="left")
        ttk.Label(topo, text="dias", style="Suave.TLabel").pack(side="left", padx=4)
        ttk.Button(topo, text="🔍 Procurar", style="Primario.TButton", command=self.procurar).pack(side="left", padx=8)
        rodape = ttk.Frame(self, padding=(12, 0, 12, 12))
        rodape.pack(fill="x", side="bottom")
        self.rotulo = ttk.Label(self, style="Suave.TLabel", text="Clique em Procurar.")
        self.rotulo.pack(anchor="w", padx=14, side="bottom")
        self.grade = montar_grade(self, [("codigo", "Código", 90, "w", False), ("descricao", "Produto", 360, "w", True),
                                         ("estoque", "Estoque", 80, "e", False), ("ultima", "Última movimentação", 150, "center", False)],
                                  selectmode="extended")
        self.grade.pack(fill="both", expand=True, padx=12, pady=6)
        ttk.Button(rodape, text="Marcar todos", command=lambda: self.grade.selection_set(self.grade.get_children())).pack(side="left")
        ttk.Button(rodape, text="Nenhum", command=lambda: self.grade.selection_set(())).pack(side="left", padx=6)
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="⊘ Desativar os marcados", style="Primario.TButton", command=self.desativar).pack(side="right", padx=8)

    MOSTRAR = 2000  # linhas na tela de cada vez (computador fraco)

    def procurar(self) -> int:
        try:
            achados = self.app.api.produtos_parados(self.FILTROS[self.cb.get()], int(self.var_dias.get() or 0))
        except (ErroApi, ValueError) as e:
            messagebox.showinfo(self.title(), str(e) if isinstance(e, ErroApi) else "Informe a quantidade de dias.", parent=self)
            return 0
        self.grade.delete(*self.grade.get_children())
        for p in achados[:self.MOSTRAR]:
            dia = "/".join(reversed(p["ultima"].split("-"))) if p["ultima"] else "nunca"
            self.grade.insert("", "end", iid=str(p["id"]), values=(p["codigo"], p["descricao"], f"{num_txt(p['estoque'])}".replace(".", ","), dia))
        self.rotulo.config(text=f"{len(achados)} produto(s)" + (f"; mostrando os {self.MOSTRAR} primeiros" if len(achados) > self.MOSTRAR else "")
                           + ". Marque com Ctrl+clique ou Shift+clique.")
        return len(achados)

    def desativar(self) -> int:
        ids = [int(i) for i in self.grade.selection()]
        if not ids or not messagebox.askyesno(self.title(), f"Desativar {len(ids)} produto(s)? Eles deixam de aparecer nas vendas.", parent=self):
            return 0
        try:
            n = self.app.api.desativar_produtos(ids)
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return 0
        self.procurar()
        if hasattr(self.app, "cadastros_mudaram"):
            self.app.cadastros_mudaram()
        if self.ao_concluir:
            self.ao_concluir()
        return n
