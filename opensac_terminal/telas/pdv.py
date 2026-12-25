"""PDV: frente de caixa rápida, toda no teclado. Mesma venda e mesma API da janela de Vendas (sem nota fiscal por
enquanto: `emitir_documento_fiscal` é o ponto onde a NFC-e entra depois).

Troca com Vendas: "Abrir vendas" leva os itens, o cliente e o vendedor para a janela de Vendas e fecha o PDV;
lá, "Abrir PDV" faz o caminho de volta."""
import tkinter as tk
import uuid
from tkinter import font as tkfont
from tkinter import messagebox, simpledialog, ttk

from opensac_core.dinheiro import arredondar, num_txt, repartir_desconto
from opensac_core.servicos import numero_visivel
from opensac_terminal.busca import filtrar_produtos
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    COR,
    Janela,
    brl,
    brl_preco,
    ligar_ficha_produto,
    montar_grade,
    para_numero,
)
from opensac_terminal.telas.caixa import caixa_atual, garantir_caixa, numero_do_caixa
from opensac_terminal.telas.vendas import (
    AtualizaCadastros,
    CampoBusca,
    EdicaoItens,
    RascunhoVenda,
    _pode_liberar,
    acrescimos_de,
    aviso_do_cliente,
    confirmar_estoque_minimo,
    confirmar_precos,
    importar_orcamento,
    itens_guardados,
    ler_desconto,
    preco_linha,
)


def separar_quantidade(texto: str) -> tuple[float | None, str]:
    """'3*7891234' → (3, '7891234'); sem '*' → (None, texto). Quantidade inválida volta None."""
    if "*" not in texto:
        return None, texto.strip()
    qtd, resto = texto.split("*", 1)
    try:
        numero = para_numero(qtd)
    except (ValueError, TypeError):
        return None, resto.strip()
    return (numero if numero > 0 else None), resto.strip()


def emitir_documento_fiscal(app, venda: dict) -> None:
    """Ponto da NFC-e: hoje o PDV não emite nota (só o cupom não fiscal da venda)."""
    return None


class JanelaPDV(RascunhoVenda, AtualizaCadastros, EdicaoItens, Janela):
    AJUDA = "pdv"
    EDITAVEIS = [("#2", "codigo"), ("#4", "quantidade"), ("#6", "desconto")]
    LOCALIZAR = ("abrir_vendas",)  # Ctrl+L: localizar venda
    ATALHOS_TELA = [("Enter", "Lançar o produto (3*código = 3 unidades)"), ("F2", "Concluir (pagamento)"),
                    ("F3", "Cliente"), ("F4", "Vendedor"), ("F5", "Buscar produto (lista)"), ("F6", "Excluir o item"),
                    ("F7", "Quantidade do item"), ("F8", "Desconto no total"), ("F9", "Cancelar a venda"),
                    ("F10", "Caixa"), ("F11", "Abrir vendas"), ("Ctrl + D", "Desconto no item"), ("Ctrl + T", "Tabela de preço"),
                    ("Ctrl + E", "Frete, seguro e despesas"),
                    ("Ctrl + O", "Importar orçamento / venda guardada"), ("Ctrl + Z", "Desfazer a última venda")]

    def __init__(self, app, itens=None, cliente_id: int | None = None, vendedor_id: int | None = None):
        super().__init__(app, "PDV", "1100x700")
        self.itens: list[tuple[dict, float, float, str | None]] = []
        self.acrescimos: dict[str, float] = {}  # frete, seguro e despesas (Ctrl+E)
        self.chave = uuid.uuid4().hex
        self.tabela: dict | None = None
        self.precos_tabela = None
        self.origem: int | None = None  # orçamento / venda guardada que esta venda conclui
        self.obs = ""  # observação da pendente ou do orçamento importado
        self.precos_de: int | None = None  # de onde vieram os itens: os preços combinados lá valem aqui
        self.ultima: dict | None = None
        self.cliente: dict | None = None
        self.clientes = [c for c in app.api.clientes() if c.get("ativo", 1)]
        self.produtos = [p for p in app.api.produtos() if p.get("ativo", 1)]
        self.vendedores = [v for v in app.api.vendedores() if v.get("ativo", 1)]
        self.ligar_atualizacao()
        if not itens:  # veio de Vendas com itens: não oferece outra venda por cima
            self.ligar_rascunho("pdv")
        else:
            self._rasc_tela, self._rasc_id, self._rasc_agenda = "pdv", uuid.uuid4().hex, None
        self.fonte = tkfont.nametofont("TkDefaultFont").actual("family")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self._topo()
        self._entrada()
        self._corpo()
        self._rodape()
        for tecla, fn in (("<F2>", self.concluir), ("<F3>", self.escolher_cliente), ("<F4>", self.cb_vendedor.focus_set),
                          ("<F5>", self.buscar_produto), ("<F6>", self.excluir_item), ("<F7>", self.mudar_quantidade),
                          ("<F8>", self.desconto_no_total), ("<F9>", self.cancelar), ("<F10>", self.abrir_caixa),
                          ("<F11>", self.abrir_vendas), ("<Control-d>", self.desconto_no_item), ("<Control-t>", self.escolher_tabela),
                          ("<Control-o>", self.importar), ("<Control-z>", self.desfazer_ultima),
                          ("<Control-e>", self.frete_despesas)):
            self.bind(tecla, lambda _e, f=fn: (f(), "break")[1])
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        proprio = getattr(app, "vendedor_do_usuario", None)  # quem está logado, se for vendedor
        travado = bool(proprio) and not {"*", "vendas:alterar-vendedor"} & set(getattr(app, "permissoes", ()))
        self._vendedor_fixo = proprio if travado else None
        if vendedor_id and not travado:
            self._escolher_vendedor(vendedor_id)
        elif proprio:
            self._escolher_vendedor(proprio)
        elif len(self.vendedores) == 1:
            self.cb_vendedor.current(0)
        if travado:
            for w in (self.cb_vendedor, self.cb_vendedor.botao):
                w.state(["disabled"])
        if cliente_id:
            self.cliente = next((c for c in self.clientes if c["id"] == cliente_id), None)
        self.itens = list(itens or [])
        self._redesenhar()
        self._mostrar_caixa()
        self.after(100, self.campo.focar)

    # ---------- montagem ----------
    def _topo(self):
        topo = tk.Frame(self, background=COR["fundo_escuro"], padx=12, pady=8)
        topo.grid(row=0, column=0, sticky="ew")
        topo.columnconfigure(1, weight=1)
        tk.Label(topo, text="PDV", background=COR["fundo_escuro"], foreground=COR["destaque"],
                 font=(self.fonte, 16, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 16))
        self.rotulo_caixa = tk.Label(topo, background=COR["fundo_escuro"], foreground="white", cursor="hand2")
        self.rotulo_caixa.grid(row=0, column=1, sticky="w")
        self.rotulo_caixa.bind("<Button-1>", lambda _e: self.abrir_caixa())
        ttk.Button(topo, text="💰 Caixa (F10)", command=self.abrir_caixa).grid(row=0, column=2, padx=4)
        ttk.Button(topo, text="🧾 Abrir vendas (F11)", command=self.abrir_vendas).grid(row=0, column=3, padx=(4, 60))

    def _entrada(self):
        q = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        q.grid(row=1, column=0, sticky="ew", padx=12, pady=(10, 4))
        q.columnconfigure(0, weight=1)
        ttk.Label(q, text="Código, código de barras ou nome  ·  3*código lança 3 unidades", style="CardSuave.TLabel"
                  ).grid(row=0, column=0, sticky="w")
        self.campo = CampoBusca(q, self, lambda t: filtrar_produtos(self.produtos, separar_quantidade(t)[1]),
                                lambda p: f"{p['codigo']} · {p['descricao']} ({brl_preco(p.get('preco_vigente', p['preco']))})",
                                self._produto_escolhido, largura=40,
                                listar_tudo=lambda: sorted(self.produtos, key=lambda p: p["descricao"].lower())[:8])
        self.campo.entrada.configure(font=(self.fonte, 16))
        self.campo.usar_lista_produtos(produtos=lambda: self.produtos)
        self.campo.destaque = lambda t: separar_quantidade(t)[1]
        self.campo.grid(row=1, column=0, sticky="ew")
        self.campo.ao_texto_livre = self._texto_livre
        self.campo.ao_subir_fechada = self._subir_para_itens
        self.rotulo_item = ttk.Label(q, text="", style="Card.TLabel", font=(self.fonte, 13))
        self.rotulo_item.grid(row=2, column=0, sticky="w", pady=(6, 0))

    def _corpo(self):
        corpo = ttk.Frame(self)
        corpo.grid(row=2, column=0, sticky="nsew", padx=12, pady=4)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(0, weight=1)
        self.grade = montar_grade(corpo, [("n", "Nº", 40, "center", False), ("codigo", "Código", 90, "w", False),
                                          ("descricao", "Descrição", 300, "w", True), ("qtd", "Qtd", 70, "e", False),
                                          ("preco", "Preço", 90, "e", False), ("desc", "Desconto", 80, "e", False),
                                          ("total", "Total", 100, "e", False)])
        self.grade.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(corpo, orient="vertical", command=self.grade.yview)
        barra.grid(row=0, column=1, sticky="ns")
        self.grade.configure(yscrollcommand=barra.set)
        self.grade.bind("<Delete>", lambda _e: self.excluir_item())
        self.arvore = self.grade  # nome usado pela edição na tabela (igual Vendas)
        self._ligar_edicao()
        ligar_ficha_produto(self.grade, self.app)  # duplo clique no item: cadastro do produto
        self.grade.bind("<Down>", lambda _e: self._descer_da_lista())

        lado = ttk.Frame(corpo, style="Card.TFrame", padding=12)
        lado.grid(row=0, column=2, sticky="nsew", padx=(10, 0))
        lado.columnconfigure(0, weight=1)
        # como em Vendas: digita o código e Enter (Alt+↓ ou … localiza pelo nome); nada de mouse
        from opensac_terminal.telas.localizar import CampoCodigoPessoa
        ttk.Label(lado, text="Vendedor (F4 · código + Enter)", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.cb_vendedor = CampoCodigoPessoa(lado, [f"{v['id']} · {v['nome']}" for v in self.vendedores],
                                             lambda: self.localizar_pessoa("vendedor"), "Localizar vendedor", largura_nome=16)
        self.cb_vendedor.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.cb_vendedor.usar_lista(lambda: self.vendedores)
        self.cb_vendedor.bind("<<ComboboxSelected>>", lambda _e: self.campo.focar())
        ttk.Label(lado, text="Cliente (F3 · código + Enter)", style="CardSuave.TLabel").grid(row=2, column=0, sticky="w")
        self.cb_cliente = CampoCodigoPessoa(lado, ["Consumidor final"] + [f"{c['id']} · {c['nome']}" for c in self.clientes],
                                            lambda: self.localizar_pessoa("cliente"), "Localizar cliente",
                                            vazio="Consumidor final", largura_nome=16)
        self.cb_cliente.grid(row=3, column=0, sticky="ew", pady=(0, 14))
        self.cb_cliente.usar_lista(lambda: self.clientes)
        self.cb_cliente.current(0)
        self.cb_cliente.bind("<<ComboboxSelected>>", lambda _e: self._cliente_do_campo())
        self.rotulos = {}
        for i, (chave, texto) in enumerate((("itens", "Itens"), ("subtotal", "Subtotal"), ("desconto", "Desconto"),
                                            ("acrescimos", "Frete e despesas"))):
            ttk.Label(lado, text=texto, style="CardSuave.TLabel").grid(row=4 + 2 * i, column=0, sticky="w")
            self.rotulos[chave] = ttk.Label(lado, text="", style="Card.TLabel", font=(self.fonte, 12))
            self.rotulos[chave].grid(row=5 + 2 * i, column=0, sticky="e")
        ttk.Label(lado, text="TOTAL", style="CardSuave.TLabel").grid(row=12, column=0, sticky="w", pady=(12, 0))
        self.rotulo_total = tk.Label(lado, text="", background=COR["card"], foreground=COR["acento_escuro"],
                                     font=(self.fonte, 26, "bold"))
        self.rotulo_total.grid(row=13, column=0, sticky="e")
        self.rotulo_ultima = ttk.Label(lado, text="", style="CardSuave.TLabel", wraplength=220)
        self.rotulo_ultima.grid(row=14, column=0, sticky="w", pady=(16, 0))

    def _rodape(self):
        rod = ttk.Frame(self, style="Card.TFrame", padding=6)
        rod.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 10))
        for texto, fn in (("F2 Concluir", self.concluir), ("F3 Cliente", self.escolher_cliente), ("F5 Buscar", self.buscar_produto),
                          ("F6 Excluir item", self.excluir_item), ("F7 Quantidade", self.mudar_quantidade),
                          ("F8 Desconto", self.desconto_no_total), ("F9 Cancelar", self.cancelar)):
            ttk.Button(rod, text=texto, command=fn).pack(side="left", padx=3)
        mais = ttk.Menubutton(rod, text="Mais opções")
        menu = tk.Menu(mais, tearoff=False)
        for texto, fn in (("Desconto no item\tCtrl+D", self.desconto_no_item), ("Tabela de preço\tCtrl+T", self.escolher_tabela),
                          ("Importar orçamento / venda guardada\tCtrl+O", self.importar),
                          ("Frete, seguro e despesas\tCtrl+E", self.frete_despesas),
                          ("Desfazer a última venda\tCtrl+Z", self.desfazer_ultima)):
            menu.add_command(label=texto, command=fn)
        mais["menu"] = menu
        mais.pack(side="left", padx=3)
        if botao := self._botao_do_ramo(rod):
            botao.pack(side="left", padx=3)

    # ---------- itens ----------
    def _escolher_vendedor(self, vendedor_id: int):
        i = next((n for n, v in enumerate(self.vendedores) if v["id"] == vendedor_id), None)
        if i is not None:
            self.cb_vendedor.current(i)

    def _vendedor_do_cliente(self) -> None:
        if self.cliente and self.cliente.get("vendedor_vinculado"):
            self._escolher_vendedor(self.cliente["vendedor_vinculado"])

    def _vendedor_id(self) -> int | None:
        i = self.cb_vendedor.current()
        return self.vendedores[i]["id"] if i >= 0 else None

    def _sem_vendedor(self) -> bool:
        if self._vendedor_id():
            return False
        messagebox.showinfo("PDV", "Escolha o vendedor (F4) antes de lançar os produtos." if self.vendedores else
                            "Não há vendedor cadastrado. Cadastre ao menos um em Cadastros > Vendedores.", parent=self)
        self.cb_vendedor.focus_set()
        return True

    def _produto_do_codigo(self, codigo: str) -> dict | None:
        codigo = codigo.strip().lower()
        for chave in ("codigo_barras", "codigo", "referencia"):
            achado = next((p for p in self.produtos if str(p.get(chave) or "").strip().lower() == codigo), None)
            if achado:
                return achado
        return None

    # ---------- edição na tabela pelo teclado ----------
    def _unidade(self, produto: dict) -> str:
        return (produto.get("unidade") or "UN").upper()

    def _pode_editar(self) -> bool:
        return True

    def _foco_digitacao(self):
        self.grade.selection_remove(self.grade.selection())
        self.campo.focar()

    def _subir_para_itens(self):
        if self.itens:
            ultimo = str(len(self.itens) - 1)
            self.grade.focus_set()
            self.grade.selection_set(ultimo)
            self.grade.focus(ultimo)
            self.grade.see(ultimo)

    def _descer_da_lista(self):
        sel = self.grade.selection()
        if sel and int(sel[0]) == len(self.itens) - 1:
            self._foco_digitacao()
            return "break"
        return None

    def _produto_escolhido(self, produto: dict):
        qtd, _ = separar_quantidade(self.campo.digitado)
        self.lancar(produto, qtd or 1)

    def _texto_livre(self, texto: str):
        qtd, codigo = separar_quantidade(texto)
        produto = self._produto_do_codigo(codigo) if codigo else None
        if produto is None:
            self.bell()
            if codigo:
                messagebox.showinfo("PDV", f"O código {codigo} não está cadastrado.", parent=self)
            return
        self.lancar(produto, qtd or 1)

    def lancar(self, produto: dict, qtd: float = 1) -> bool:
        if self._sem_vendedor():
            return False
        self.itens.append((produto, qtd, 0.0, None))
        preco = preco_linha(produto, None, self.precos_tabela)
        self.rotulo_item.config(text=f"{produto['descricao']}   {num_txt(qtd)} × {brl_preco(preco)} = {brl(arredondar(preco * qtd, 2))}")
        self.campo.limpar()
        self._redesenhar()
        self.campo.focar()
        return True

    def _linha(self, item) -> float:
        produto, qtd, desconto, emb = item
        return arredondar(preco_linha(produto, emb, self.precos_tabela) * qtd, 2) - desconto

    def total(self) -> float:
        """Total dos itens (base do desconto no total)."""
        return round(sum(self._linha(i) for i in self.itens), 2)

    def a_pagar(self) -> float:
        """Total da venda: itens + frete, seguro e despesas."""
        return round(self.total() + sum(self.acrescimos.values()), 2)

    def frete_despesas(self, valores: dict | None = None) -> dict | None:
        """Ctrl+E: frete, seguro e outras despesas (somam ao total da venda)."""
        if valores is None:
            from opensac_terminal.telas.contas import DialogoAcrescimos
            valores = DialogoAcrescimos(self, self.acrescimos).esperar()
        if valores is not None:
            self.acrescimos = {k: v for k, v in valores.items() if v}
            self._redesenhar()
        self.campo.focar()
        return valores

    def _redesenhar(self):
        self.agendar_rascunho()
        self.grade.delete(*self.grade.get_children())
        for n, (produto, qtd, desconto, emb) in enumerate(self.itens):
            self.grade.insert("", "end", iid=str(n), values=(
                n + 1, produto["codigo"], produto["descricao"], f"{num_txt(qtd)}", brl_preco(preco_linha(produto, emb, self.precos_tabela)),
                brl(desconto) if desconto else "", brl(self._linha((produto, qtd, desconto, emb)))))
        if self.itens:
            self.grade.see(str(len(self.itens) - 1))
        descontos = round(sum(i[2] for i in self.itens), 2)
        self.rotulos["itens"].config(text=str(len(self.itens)))
        self.rotulos["subtotal"].config(text=brl(round(self.total() + descontos, 2)))
        self.rotulos["desconto"].config(text=brl(descontos))
        self.rotulos["acrescimos"].config(text=brl(sum(self.acrescimos.values())))
        self.rotulo_total.config(text=brl(self.a_pagar()))
        ids = [c["id"] for c in self.clientes]
        self.cb_cliente.current(ids.index(self.cliente["id"]) + 1 if self.cliente and self.cliente["id"] in ids else 0)

    def _indice_selecionado(self) -> int | None:
        sel = self.grade.selection()
        if sel:
            return int(sel[0])
        return len(self.itens) - 1 if self.itens else None

    def excluir_item(self):
        i = self._indice_selecionado()
        if i is None:
            return
        produto = self.itens[i][0]
        if messagebox.askyesno("Excluir item", f"Excluir o item {i + 1} ({produto['descricao']})?", parent=self):
            del self.itens[i]
            self._redesenhar()
        self.campo.focar()

    def mudar_quantidade(self):
        """F7: abre a Qtd do item marcado (ou do último) na própria tabela."""
        i = self._indice_selecionado()
        if i is not None:
            self.editar_celula(1, i)

    def desconto_no_total(self):
        """Desconto (R$ ou %) sobre o total, repartido entre os itens na proporção do valor de cada um."""
        total = self.total()
        if not self.itens or total <= 0:
            return
        texto = simpledialog.askstring("Desconto no total", "Desconto no total (ex.: 5 ou 5%):", parent=self)
        try:
            desconto = ler_desconto(texto or "", total)
        except (ValueError, TypeError):
            desconto = -1
        if not 0 < desconto < total:
            if texto:
                messagebox.showinfo("Desconto", "O desconto precisa ser maior que zero e menor que o total.", parent=self)
            return
        partes = repartir_desconto([self._linha(i) for i in self.itens], desconto)
        self.itens = [(p, q, round(d + parte, 2), e) for (p, q, d, e), parte in zip(self.itens, partes)]
        self._redesenhar()
        self.campo.focar()

    def desconto_no_item(self):
        i = self._indice_selecionado()
        if i is None:
            return
        produto, qtd, _desc, emb = self.itens[i]
        bruto = arredondar(preco_linha(produto, emb, self.precos_tabela) * qtd, 2)
        texto = simpledialog.askstring("Desconto no item", f"{produto['descricao']} ({brl(bruto)})\nDesconto (ex.: 2,50 ou 10%):",
                                       parent=self)
        if texto is None:
            return
        try:
            desconto = ler_desconto(texto, bruto)
        except (ValueError, TypeError):
            desconto = -1
        if not 0 <= desconto <= bruto:
            messagebox.showinfo("Desconto", f"Desconto inválido: use reais ou percentual, até {brl(bruto)}.", parent=self)
            return
        self.itens[i] = (produto, qtd, desconto, emb)
        self._redesenhar()
        self.campo.focar()

    # usados pelo escolher_tabela da janela de Vendas (mesma lista de tabelas)
    def _so_na_nova(self) -> bool:
        return True

    def escolher_tabela(self):
        from opensac_terminal.telas.vendas import JanelaVenda
        return JanelaVenda.escolher_tabela(self)

    def usar_tabela(self, tabela: dict | None) -> bool:
        if tabela is None:
            self.tabela = self.precos_tabela = None
        else:
            try:
                dados = self.app.api.tabela_preco(tabela["id"])
            except ErroApi as e:
                messagebox.showerror("Tabela de preço", str(e), parent=self)
                return False
            self.tabela = tabela
            self.precos_tabela = {p["produto_id"]: p["preco"] for p in dados["produtos"]}
        self._redesenhar()
        return True

    def importar(self, numero: int | None = None) -> bool:
        """Traz um orçamento ou venda guardada (não concluída); ao concluir ele vira esta venda."""
        if numero is None:
            numero = simpledialog.askinteger("Importar", "Número do orçamento ou da venda guardada:", parent=self)
        if not numero:
            return False
        if not self.resolver_itens():
            return False
        try:
            v = self.app.api.venda(numero)
        except ErroApi as e:
            messagebox.showerror("Importar", str(e), parent=self)
            return False
        if v.get("situacao") not in ("orçamento", "não concluída"):
            messagebox.showinfo("Importar", f"O nº {numero} não é orçamento nem venda guardada.", parent=self)
            return False
        self.itens, self.precos_de = itens_guardados(v, self.produtos, self.precos_tabela), v["id"]
        self.cliente = next((c for c in self.clientes if c["id"] == v.get("cliente_id")), None)
        if v.get("vendedor_id"):
            self._escolher_vendedor(v["vendedor_id"])
        self.origem, self.chave = importar_orcamento(self, v, self.itens), uuid.uuid4().hex
        self._continuando = v["id"] if v["situacao"] == "não concluída" else None
        self.extras, self.obs, self.acrescimos = None, v.get("observacoes") or "", acrescimos_de(v)
        self._mostrar_ramo()
        self.rotulo_item.config(text=f"Importado o nº {numero}")
        self._guardada = self._foto() if self._continuando else None
        self._redesenhar()
        return True

    def desfazer_ultima(self) -> bool:
        if not self.ultima:
            messagebox.showinfo("Desfazer", "Nenhuma venda concluída neste PDV ainda.", parent=self)
            return False
        n = self.ultima["id"]
        if not messagebox.askyesno("Desfazer venda", f"Desfazer a venda {n}? O estoque volta e as parcelas são excluídas.", parent=self):
            return False
        if not self.app.desfazer_venda(n):
            return False
        self.ultima = None
        self.rotulo_ultima.config(text=f"Venda {n} desfeita")
        return True

    def buscar_produto(self):
        self.campo.focar()
        self.campo.atualizar(tudo=True)

    def escolher_cliente(self):
        """F3: cursor no código do cliente (digita e Enter; Alt+↓ procura pelo nome)."""
        self.cb_cliente.focus_set()

    def _cliente_do_campo(self):
        i = self.cb_cliente.current()
        self.cliente = self.clientes[i - 1] if i > 0 else None
        self._vendedor_do_cliente()
        self.campo.focar()

    def localizar_pessoa(self, papel: str):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        lista = self.vendedores if papel == "vendedor" else self.clientes

        def escolhido(pessoa):
            achada = next((x for x in lista if x["id"] == pessoa["id"]), None)
            if achada is None:
                messagebox.showinfo("Localizar", f"{pessoa['nome']} não está ativo para venda.", parent=self)
                return False
            if papel == "vendedor":
                self._escolher_vendedor(achada["id"])
            else:
                self.cliente = achada
                self._vendedor_do_cliente()
                self._redesenhar()
            self.campo.focar()
            return True
        return JanelaLocalizarPessoa(self.app, papel, escolhido)

    def cancelar(self):
        if self.itens and not messagebox.askyesno("Cancelar venda", "Cancelar a venda em andamento? Os itens saem da tela." + (
                f"\n\nA venda nº {numero_visivel(self._continuando)} continua pendente como estava." if self._continuando else ""), parent=self):
            return
        self._nova()

    def _nova(self):
        self.itens, self.cliente, self.chave, self.origem, self.extras = [], None, uuid.uuid4().hex, None, None
        self._mostrar_ramo()
        self.precos_de = self._continuando = self._guardada = None
        self.obs = ""
        self.acrescimos = {}
        if self._vendedor_fixo:  # a venda anterior pode ter saído no nome do vendedor do cliente
            self._escolher_vendedor(self._vendedor_fixo)
        self.rotulo_item.config(text="")
        self._redesenhar()
        self.campo.focar()

    def gravar_pendente(self, nota: str = "") -> dict | None:
        """Grava a venda como não concluída. Pendente reaberta: por cima dela, com o mesmo número."""
        try:
            resp = self.app.api.vender(self.cliente["id"] if self.cliente else None,
                                       [(p["id"], q, d, e, p.get("preco_manual")) for p, q, d, e in self.itens],
                                       orcamento=True, pendente=True, precos_de=self.precos_de, extras=self.extras,
                                       origem_id=self._continuando, vendedor_id=self._vendedor_id(),
                                       observacoes=" · ".join(x for x in (self.obs, nota) if x), chave=self.chave,
                                       tabela_id=self.tabela["id"] if self.tabela else None, acrescimos=self.acrescimos or None)
        except ErroApi as e:
            messagebox.showerror("PDV", str(e), parent=self)
            return None
        return self._ficou_guardada(resp)

    def ficar_pendente(self, pagamento: dict) -> bool:
        """Como no original: a venda fica pendente (não concluída), com o informado anotado; a próxima já começa."""
        partes = pagamento.get("partes") or []
        nota = ("Pendente: informado " + " + ".join(f"{p['rotulo']} {brl(p['valor'])}" for p in partes)
                + f"; resto {brl(pagamento.get('resto', 0))}")
        resp = self.gravar_pendente(nota)
        if resp is None:
            return False
        self.rotulo_ultima.config(text=f"Venda {resp.get('numero', resp['id'])} ficou PENDENTE · resto {brl(pagamento.get('resto', 0))}")
        messagebox.showinfo("Venda pendente", f"A venda ficou pendente (nº {resp.get('numero', resp['id'])}).\n{nota}.\n\n"
                            "Para concluir depois: Ctrl+O (importar venda guardada). O valor informado não entrou no caixa.",
                            parent=self)
        self._nova()
        return True

    # ---------- caixa ----------
    def _mostrar_caixa(self):
        caixa = caixa_atual(self.app)
        estado = f"aberto desde {str(caixa.get('aberto_em', ''))[11:16]}" if caixa else "FECHADO (clique para abrir)"
        self.rotulo_caixa.config(text=f"Caixa {numero_do_caixa()}: {estado}   ·   Operador: {self.app.usuario}")

    def abrir_caixa(self):
        from opensac_terminal.telas.caixa import JanelaCaixa
        j = JanelaCaixa(self.app)
        j.bind("<Destroy>", lambda e: self._mostrar_caixa() if e.widget is j and self.winfo_exists() else None, add="+")
        return j

    # ---------- concluir ----------
    def concluir(self) -> bool:
        if not self.terminar_edicao():
            return False
        digitado = self.campo.var.get().strip()
        if digitado:  # código digitado e ainda não lançado: entra antes de receber
            antes = len(self.itens)
            self.campo.fechar()
            self._texto_livre(digitado)
            if len(self.itens) == antes:
                return False
        if not self.itens:
            messagebox.showinfo("PDV", "Lance ao menos um produto.", parent=self)
            return False
        if self._sem_vendedor() or not confirmar_precos(self, self.itens, self.precos_tabela) \
                or not confirmar_estoque_minimo(self, self.itens):
            return False
        aviso_do_cliente(self, self.cliente)
        pode, caixa_id = garantir_caixa(self.app, self)
        self._mostrar_caixa()
        if not pode:
            return False
        try:
            config = self.app.api.configuracoes()
        except ErroApi:
            config = {}
        from opensac_terminal.telas.pagamento_original import janela_pagamento
        j = janela_pagamento(self.app, self.a_pagar(), self.cliente, config, "dinheiro")
        j.transient(self)
        self.wait_window(j)
        pagamento = j.resultado
        if pagamento is None:
            self.campo.focar()
            return False
        if pagamento.get("pendente"):  # pagou menos e não quis outra forma: fica pendente e começa a próxima
            return self.ficar_pendente(pagamento)
        pedido = dict(parcelas=pagamento.get("parcelas", 1), chave=self.chave, vendedor_id=self._vendedor_id(),
                      forma=pagamento.get("forma"), recebido=pagamento.get("recebido"), taxa_pct=pagamento.get("taxa_pct", 0),
                      bandeira_id=pagamento.get("bandeira_id"), pagamentos=pagamento.get("pagamentos"), caixa_id=caixa_id,
                      cartao=pagamento.get("cartao"), plano=pagamento.get("plano"), juro=pagamento.get("juro"),
                      origem_id=self.origem, tabela_id=self.tabela["id"] if self.tabela else None,
                      acrescimos=self.acrescimos or None, precos_de=self.precos_de, extras=self.extras,
                      observacoes=self.obs)
        itens = [(p["id"], q, d, e, p.get("preco_manual")) for p, q, d, e in self.itens]
        if pagamento.get("cliente") and not self.cliente:  # crediário: cliente escolhido na janela do parcelamento
            self.cliente = pagamento["cliente"]
        cliente_id = self.cliente["id"] if self.cliente else None
        try:
            try:
                resp = self.app.api.vender(cliente_id, itens, **pedido)
            except ErroApi as e:
                if ("limite de crédito" in str(e) or "crédito de " in str(e)) and _pode_liberar(self.app) and messagebox.askyesno(
                        "Limite de crédito", f"{e}\n\nLiberar esta venda mesmo assim?", parent=self):
                    resp = self.app.api.vender(cliente_id, itens, liberar_credito=True, **pedido)
                else:
                    raise
        except (ErroApi, ValueError) as e:
            messagebox.showerror("PDV", f"Não foi possível registrar: {e}", parent=self)
            return False
        if resp.get("aviso"):  # Tecnobyte desligado: a venda espera por ele
            messagebox.showinfo("PDV", resp["aviso"], parent=self)
        emitir_documento_fiscal(self.app, resp)
        self.app.perguntar_reposicao([i[0] for i in itens], parent=self)  # zerou / estoque mínimo: lista de pedido
        if self.app.preferencia("pdv_imprimir_ao_concluir"):
            self.app.imprimir_venda(resp["id"])
        troco = resp.get("troco") or 0
        self.rotulo_ultima.config(text=f"Última: venda {resp.get('numero', resp['id'])} · {brl(resp['total'])}" + (f" · troco {brl(troco)}" if troco > 0 else ""))
        self.descartar_rascunho()
        self._rasc_id = uuid.uuid4().hex  # a próxima venda é outro rascunho
        self._nova()
        self.ultima = resp
        return True

    # ---------- troca com Vendas ----------
    def abrir_vendas(self):
        from opensac_terminal.telas.vendas import JanelaVenda
        itens, cliente, vendedor = list(self.itens), self.cliente, self._vendedor_id()
        self.descartar_rascunho()  # a tela de Vendas grava o dela
        self.destroy()
        j = JanelaVenda(self.app, vendedor_id=vendedor)
        if itens or cliente:
            j.receber_do_pdv(itens, cliente)
            j.origem, j.precos_de, j.extras, j._continuando = self.origem, self.precos_de, self.extras, self._continuando
            j._guardada, j.acrescimos = self._guardada, dict(self.acrescimos)
            j.var_obs.set(self.obs)
            if self.tabela:
                j.usar_tabela(self.tabela)
            j._redesenhar()
            j._mostrar_ramo()
        return j

    def fechar(self):
        if self.pode_sair():
            self.destroy()
