"""Tela do OpenSAC Portátil: pedidos no notebook, sem servidor (ver dados.py)."""
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from opensac_core.dinheiro import arredondar, num_txt
from opensac_terminal.busca import filtrar_pessoas, filtrar_produtos
from opensac_terminal.opcoes_locais import opcao
from opensac_terminal.telas.base import (
    COR,
    abrir_arquivo,
    aplicar_estilo,
    brl,
    em_portugues,
    ligar_teclado,
    manter_janela_na_frente,
    montar_grade,
    para_numero,
    quadro,
    salvar_config,
)
from opensac_terminal.telas.contas import _Dialogo, _iso_ou_vazio
from opensac_vendedor.dados import Base, ErroVendedor

NOME = "OpenSAC Portátil"
NA_LISTA = 200  # quantos clientes/produtos a lista mostra de uma vez; digitar parte do nome acha os outros
# as facilidades do OpenSAC que servem aqui: as mesmas chaves do programa principal, guardadas neste computador.
# Vêm desligadas e não mudam nada nos dados: são só jeito de pesquisar e digitar.
FACILIDADES = [("prod_busca_colunas", "Produto: lista com preço e estoque abre sozinha ao digitar"),
               ("pes_busca_lista", "Cliente: lista abre sozinha ao digitar o nome, CPF/CNPJ ou telefone"),
               ("enter_avanca", "Teclado: Enter passa para o próximo campo")]
_CAMPOS_CLIENTE = [("nome", "Nome", 30), ("documento", "CPF/CNPJ", 18), ("telefone", "Telefone", 14), ("celular", "Celular", 14),
                   ("email", "E-mail", 26), ("logradouro", "Endereço", 30), ("numero", "Nº", 6), ("bairro", "Bairro", 18),
                   ("localidade", "Cidade", 18), ("uf", "UF", 4), ("cep", "CEP", 10)]


def _data_br(iso: str) -> str:
    return "/".join(reversed(str(iso)[:10].split("-")))


def _num_br(n: float, casas: int | None = None) -> str:
    return (f"{num_txt(n)}" if casas is None else f"{n:.{casas}f}").replace(".", ",")


def _ajuda(mestre, topico: str = "portatil"):
    from opensac_terminal.telas.ajuda import abrir_ajuda
    return abrir_ajuda(mestre, topico=topico, categoria=NOME)


class Sugestoes(tk.Listbox):
    """Lista que abre embaixo do campo enquanto digita: setas movem, Enter ou clique escolhe, Esc fecha."""

    def __init__(self, cb: ttk.Combobox, buscar, rotulo, escolher):
        """buscar(texto) -> itens; rotulo(item) -> linha mostrada; escolher(item) recebe o escolhido."""
        self.janela = cb.winfo_toplevel()
        super().__init__(self.janela, activestyle="none", exportselection=False, relief="solid", borderwidth=1, highlightthickness=0,
                         background=COR["card"], selectbackground=COR["acento"], selectforeground="white")
        self.cb, self.buscar, self.rotulo, self.escolher, self.itens = cb, buscar, rotulo, escolher, []
        cb.bind("<KeyRelease>", self._tecla, add="+")
        for tecla, fn in (("<Down>", lambda: self._mover(1)), ("<Up>", lambda: self._mover(-1)), ("<Return>", self.confirmar),
                          ("<KP_Enter>", self.confirmar), ("<Escape>", self.fechar)):
            cb.bind(tecla, lambda _e, f=fn: self._se_aberta(f))
        cb.bind("<Tab>", lambda _e: (self._se_aberta(self.confirmar), None)[1])  # escolhe e segue para o próximo campo
        cb.bind("<FocusOut>", lambda _e: self.after(150, self.fechar), add="+")
        self.bind("<ButtonRelease-1>", lambda e: self.confirmar(self.nearest(e.y)))

    def _se_aberta(self, f):
        if not self.winfo_ismapped():
            return None  # fechada: a tecla faz o de sempre
        f()
        return "break"

    def _tecla(self, e):
        if len(e.char) == 1 and e.char.isprintable() or e.keysym in ("BackSpace", "Delete"):
            self.mostrar()

    def mostrar(self):
        texto = self.cb.get().strip()
        self.itens = self.buscar(texto) if texto else []
        if not self.itens:
            self.fechar()
            return
        self.delete(0, "end")
        self.insert("end", *(self.rotulo(x) for x in self.itens))
        self.config(height=len(self.itens))
        self.selection_set(0)
        self.place(x=self.cb.winfo_rootx() - self.janela.winfo_rootx(), width=max(self.cb.winfo_width(), 560),
                   y=self.cb.winfo_rooty() - self.janela.winfo_rooty() + self.cb.winfo_height())
        self.lift()

    def _mover(self, passo: int):
        novo = max(0, min((self.curselection() or (0,))[0] + passo, len(self.itens) - 1))
        self.selection_clear(0, "end")
        self.selection_set(novo)
        self.see(novo)

    def confirmar(self, indice: int | None = None):
        item = self.itens[(self.curselection() or (0,))[0] if indice is None else indice]
        self.fechar()
        self.escolher(item)

    def fechar(self):
        self.place_forget()


class DialogoFacilidades(_Dialogo):
    AJUDA = "portatil_facilidades"

    def __init__(self, pai):
        super().__init__(pai, "Facilidades")
        self.pai = pai
        self.marcas = {k: tk.BooleanVar(self, value=bool(opcao(k))) for k, _r in FACILIDADES}
        ttk.Label(self.c, text="Marque o que quiser usar. É só o jeito de pesquisar e digitar neste notebook:\nnão muda nada nos dados nem nos pedidos.",
                  style="CardSuave.TLabel").pack(anchor="w", pady=(0, 8))
        for k, rotulo in FACILIDADES:
            ttk.Checkbutton(self.c, text=rotulo, variable=self.marcas[k]).pack(anchor="w", pady=3)
        self.bind("<F1>", lambda _e: _ajuda(pai, self.AJUDA))

    def ok(self):
        self.resultado = {k: v.get() for k, v in self.marcas.items()}
        salvar_config(**self.resultado)
        self.destroy()


class DialogoCliente(_Dialogo):
    AJUDA = "portatil_clientes"

    def __init__(self, pai, base: Base):
        super().__init__(pai, "Cliente novo")
        self.base, self.vars = base, {}
        for n, (k, rotulo, larg) in enumerate(_CAMPOS_CLIENTE):
            self.vars[k], e = self.campo((n // 3) * 2, n % 3, rotulo, largura=larg)
            if n == 0:
                e.focus_set()
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<F1>", lambda _e: _ajuda(pai, self.AJUDA))

    def ok(self):
        try:
            self.resultado = self.base.novo_cliente({k: v.get() for k, v in self.vars.items()})
        except ErroVendedor as e:  # a janela fica aberta: nada do que foi digitado se perde
            messagebox.showinfo("Cliente novo", str(e), parent=self)
            return
        self.destroy()


class DialogoPedido(_Dialogo):
    """Pedido: cliente, itens (produto, quantidade, preço se liberado, desconto %), condições e observações."""
    AJUDA = "portatil_pedidos"

    def __init__(self, pai, base: Base, pedido: dict | None = None):
        super().__init__(pai, f"Alterar o pedido {pedido['numero']}" if pedido else "Novo pedido")
        self.base, self.pedido, self.itens, self.linhas = base, pedido, [], []
        self.tabelas = base.tabelas()
        livre = base.pode("preco_menor") or base.pode("preco_maior")
        maximo = "" if base.pode("preco_menor") else f" (máx. {_num_br(float(base.opcoes.get('desconto_max') or 0))})"
        self._listar_clientes()
        ttk.Label(self.c, text="Cliente (digite parte do nome)", style="CardSuave.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        self.cb_cliente = ttk.Combobox(self.c, width=46)
        self.cb_cliente.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8), padx=(0, 6))
        self.b_cliente = ttk.Button(self.c, text="＋ Cliente novo", command=self.cliente_novo)
        self.b_cliente.grid(row=1, column=2, sticky="w", pady=(0, 8))
        self.var_data, _ = self.campo(0, 3, "Data", date.today().strftime("%d/%m/%Y"), 11, so_leitura=not base.opcoes.get("alterar_data"))
        self.cb_tabela = None
        if self.tabelas:
            ttk.Label(self.c, text="Tabela de preço", style="CardSuave.TLabel").grid(row=0, column=4, sticky="w")
            self.cb_tabela = ttk.Combobox(self.c, state="readonly", width=18, values=["Preço normal"] + [t["nome"] for t in self.tabelas])
            self.cb_tabela.current(0)
            self.cb_tabela.grid(row=1, column=4, sticky="w", pady=(0, 8))
            self.cb_tabela.bind("<<ComboboxSelected>>", lambda _e: self.trocar_tabela())
        ttk.Label(self.c, text="Produto (digite parte do nome ou o código)", style="CardSuave.TLabel").grid(row=2, column=0, columnspan=2, sticky="w")
        self.cb_prod = ttk.Combobox(self.c, width=46)
        self.cb_prod.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 2), padx=(0, 6))
        self.var_qtd, e_qtd = self.campo(2, 2, "Quantidade", "1", 8)
        self.var_preco, e_preco = self.campo(2, 3, "Preço", "", 11, so_leitura=not livre)
        self.var_desc, e_desc = self.campo(2, 4, f"Desconto %{maximo}", "0", 8)
        self.info = ttk.Label(self.c, text="", style="CardSuave.TLabel")
        self.info.grid(row=4, column=0, columnspan=3, sticky="w")
        botoes = ttk.Frame(self.c, style="Plano.TFrame")
        botoes.grid(row=4, column=3, columnspan=2, sticky="e")
        ttk.Button(botoes, text="＋ Adicionar", command=self.adicionar).pack(side="left", padx=(0, 4))
        ttk.Button(botoes, text="Tirar item", command=self.tirar).pack(side="left")
        self.grade = montar_grade(self.c, [("qtd", "Qtd", 60, "e", False), ("desc", "Produto", 300, "w", True),
                                           ("preco", "Preço", 90, "e", False), ("desconto", "Desconto", 90, "e", False),
                                           ("total", "Total", 100, "e", False)], height=7)
        self.grade.grid(row=5, column=0, columnspan=5, sticky="nsew", pady=6)
        self.rotulo_total = ttk.Label(self.c, text="", style="Quadro.TLabel")
        self.rotulo_total.grid(row=6, column=0, columnspan=5, sticky="e")
        self.var_cond, _ = self.campo(7, 0, "Condições de pagamento", "", 30, span=2)
        self.var_obs, _ = self.campo(7, 2, "Observações", "", 30, span=3)
        self.c.columnconfigure(0, weight=1)
        self.c.rowconfigure(5, weight=1)
        self.cb_cliente.bind("<KeyRelease>", lambda _e: self._filtrar(self.cb_cliente, self.clientes))
        self.cb_prod.bind("<KeyRelease>", lambda _e: self._filtrar(self.cb_prod, self.produtos))
        self.cb_prod.bind("<<ComboboxSelected>>", lambda _e: self._preco_do_escolhido())
        self.cb_prod.bind("<FocusOut>", lambda _e: self._preco_do_escolhido())
        e_desc.bind("<Return>", lambda _e: self.adicionar())
        for e in (e_qtd, e_preco):  # com “Enter passa para o próximo campo”, só o último campo adiciona
            if not opcao("enter_avanca"):
                e.bind("<Return>", lambda _e: self.adicionar())
        self.lista_cliente = self.lista_produto = None
        if opcao("pes_busca_lista"):
            self.lista_cliente = Sugestoes(self.cb_cliente, lambda t: filtrar_pessoas(list(self.clientes.values()), t), self._linha_cliente,
                                           lambda c: self.cb_cliente.set(self._nome_na_lista(self.clientes, c)))
        if opcao("prod_busca_colunas"):
            self.lista_produto = Sugestoes(self.cb_prod, lambda t: filtrar_produtos(list(self.produtos.values()), t), self._linha_produto,
                                           self._produto_da_lista)
        self.grade.bind("<Delete>", lambda _e: self.tirar())
        self.bind("<F2>", lambda _e: self.ok())
        self.bind("<F1>", lambda _e: _ajuda(pai, self.AJUDA))
        self._filtrar(self.cb_cliente, self.clientes)
        self._carregar_produtos()
        if pedido:
            self._abrir(pedido)
        self._redesenhar()
        self.cb_cliente.focus_set()

    # ---------- listas ----------
    @staticmethod
    def _nome_na_lista(mapa: dict, item: dict) -> str:
        return next(n for n, x in mapa.items() if x is item)

    @staticmethod
    def _linha_cliente(c: dict) -> str:
        return "  ·  ".join(str(x) for x in (c.get("id") or "novo", c["nome"], c.get("documento"), c.get("celular") or c.get("telefone")) if x)

    @staticmethod
    def _linha_produto(p: dict) -> str:
        saldo = "serviço" if p.get("servico") else f"estoque {_num_br(p.get('estoque') or 0)}"
        return f"{p['codigo']}  ·  {p['descricao']}  ·  {brl(p['preco'])}  ·  {saldo}"

    def _produto_da_lista(self, p: dict):
        self.cb_prod.set(self._nome_na_lista(self.produtos, p))
        self._preco_do_escolhido()

    def _listar_clientes(self):
        self.clientes = {(f"novo · {c['nome']}" if c.get("novo") else f"{c['id']} · {c['nome']}"): c for c in self.base.clientes()}

    def _carregar_produtos(self):
        self.produtos = {f"{p['codigo']} · {p['descricao']}": p for p in self.base.produtos(self._tabela_id())}
        self._filtrar(self.cb_prod, self.produtos)

    @staticmethod
    def _filtrar(cb, mapa: dict):
        palavras = [] if cb.get() in mapa else cb.get().lower().split()
        achados = []
        for nome in mapa:
            if all(p in nome.lower() for p in palavras):
                achados.append(nome)
                if len(achados) == NA_LISTA:
                    break
        cb["values"] = achados

    @staticmethod
    def _achar(cb, mapa: dict) -> dict | None:
        """O escolhido na lista, o código digitado, ou o único que sobrou da busca."""
        t = cb.get().strip()
        if not t or t in mapa:
            return mapa.get(t)
        for nome, x in mapa.items():
            if nome.split(" · ")[0].lower() == t.lower() and not nome.startswith("novo"):
                return x
        achados = [nome for nome in mapa if all(p in nome.lower() for p in t.lower().split())]
        return mapa[achados[0]] if len(achados) == 1 else None

    def _tabela_id(self) -> int | None:
        i = self.cb_tabela.current() if self.cb_tabela is not None else 0
        return self.tabelas[i - 1]["id"] if i > 0 else None

    def _produto(self) -> dict | None:
        return self._achar(self.cb_prod, self.produtos)

    def _preco_do_escolhido(self):
        p = self._produto()
        if p is None:
            self._mostrado = None
            self.info.config(text="")
            return
        if getattr(self, "_mostrado", None) != p["id"]:  # voltar para o mesmo produto não apaga o preço digitado
            self._mostrado = p["id"]
            self.var_preco.set(_num_br(p["preco"], 2))
        partes = ["Serviço" if p.get("servico") else f"Estoque: {_num_br(p.get('estoque') or 0)} {p.get('unidade') or ''}".strip()]
        if p.get("custo") is not None:
            partes.append(f"Custo: {brl(p['custo'])}")
        if p.get("sem_desconto"):
            partes.append("Em promoção: sem desconto")
        self.info.config(text=" · ".join(partes))

    def cliente_novo(self):
        c = DialogoCliente(self, self.base).esperar()
        self.grab_set()
        if c:
            self._listar_clientes()
            self.cb_cliente.set(next((n for n, x in self.clientes.items() if x.get("ref") == c["ref"]), ""))
        return c

    # ---------- itens ----------
    def _abrir(self, pedido: dict):
        dono = next((n for n, c in self.clientes.items() if (c.get("ref") and c["ref"] == pedido.get("cliente_ref"))
                     or (c.get("id") is not None and c["id"] == pedido.get("cliente_id"))), "")
        self.cb_cliente.set(dono)
        self.var_data.set(_data_br(pedido["data"]))
        self.var_cond.set(pedido.get("condicoes") or "")
        self.var_obs.set(pedido.get("observacoes") or "")
        ids = [t["id"] for t in self.tabelas]
        if pedido.get("tabela_id") in ids:
            self.cb_tabela.current(ids.index(pedido["tabela_id"]) + 1)
            self._carregar_produtos()
        por_id = {p["id"]: p for p in self.produtos.values()}
        sairam = []
        for i in pedido["itens"]:
            p = por_id.get(i["produto_id"])
            if p is None:
                sairam.append(i["descricao"])
                continue
            bruto = i["preco"] * i["quantidade"]
            pct = i.get("desconto_pct", round(i["desconto"] / bruto * 100, 2) if bruto else 0)
            self.itens.append({"produto_id": p["id"], "quantidade": i["quantidade"], "desconto_pct": pct,
                               "preco": i["preco"] if abs(i["preco"] - p["preco"]) >= 0.005 and
                               self.base.pode("preco_menor" if i["preco"] < p["preco"] else "preco_maior") else None})
        if sairam:
            messagebox.showwarning("Pedido", "Não vieram mais no arquivo do escritório e saíram do pedido: " + ", ".join(sairam), parent=self)

    def trocar_tabela(self):
        """Os itens com o preço de lista mudam para o preço da tabela; o preço digitado à mão fica."""
        antes = self.cb_prod.get()
        self._carregar_produtos()
        self.cb_prod.set(antes)
        self._mostrado = None
        self._preco_do_escolhido()
        self._redesenhar()

    def adicionar(self) -> bool:
        p = self._produto()
        if p is None:
            messagebox.showinfo("Pedido", "Escolha o produto na lista.", parent=self)
            self.cb_prod.focus_set()
            return False
        try:
            preco = para_numero(self.var_preco.get()) if self.var_preco.get().strip() else p["preco"]
            item = {"produto_id": p["id"], "quantidade": para_numero(self.var_qtd.get()), "desconto_pct": para_numero(self.var_desc.get() or "0"),
                    "preco": preco if abs(preco - p["preco"]) >= 0.005 else None}
            self.base.linha(p, item)
        except ErroVendedor as e:
            messagebox.showinfo("Pedido", str(e), parent=self)
            return False
        except ValueError:
            messagebox.showinfo("Pedido", "Use números (ex.: 2 ou 1,5).", parent=self)
            return False
        self.itens.append(item)
        self._redesenhar()
        self.cb_prod.set("")
        self._filtrar(self.cb_prod, self.produtos)
        self._preco_do_escolhido()
        self.var_preco.set("")
        self.var_qtd.set("1")
        self.var_desc.set("0")
        self.cb_prod.focus_set()
        return True

    def tirar(self):
        for pos in sorted((self.grade.index(i) for i in self.grade.selection()), reverse=True):
            del self.itens[pos]
        self._redesenhar()

    def _redesenhar(self):
        por_id, total = {p["id"]: p for p in self.produtos.values()}, 0.0
        self.grade.delete(*self.grade.get_children())
        for i in self.itens:
            p = por_id[i["produto_id"]]
            try:
                x = self.base.linha(p, i)
            except ErroVendedor:  # a regra mudou depois do pedido feito: mostra o valor cheio; ao gravar, o aviso explica
                x = {"preco": p["preco"], "desconto": 0, "total": arredondar(p["preco"] * i["quantidade"])}
            total += x["total"]
            self.grade.insert("", "end", values=(_num_br(i["quantidade"]), p["descricao"], brl(x["preco"]),
                                                 brl(x["desconto"]) if x["desconto"] else "", brl(x["total"])))
        self.rotulo_total.config(text=f"Total: {brl(total)}")

    def ok(self):
        if self.cb_prod.get().strip() and self._produto() and not self.adicionar():
            return  # produto escolhido e ainda não adicionado entra junto; se estiver errado, o aviso já apareceu
        cliente = self._achar(self.cb_cliente, self.clientes)
        if cliente is None and self.cb_cliente.get().strip():
            messagebox.showinfo("Pedido", "Escolha o cliente na lista (ou deixe em branco para consumidor).", parent=self)
            self.cb_cliente.focus_set()
            return
        try:
            data = _iso_ou_vazio(self.var_data.get()) or None
        except ValueError:
            messagebox.showinfo("Pedido", "Data inválida (use DD/MM/AAAA).", parent=self)
            return
        try:
            self.resultado = self.base.novo_pedido(cliente, self.itens, self.var_cond.get(), self.var_obs.get(), data, self._tabela_id(),
                                                   self.pedido["numero"] if self.pedido else None)
        except (ErroVendedor, OSError) as e:
            messagebox.showinfo("Pedido", str(e), parent=self)
            return
        self.destroy()


class JanelaVendedor(tk.Tk):
    AJUDA = "portatil"

    def __init__(self, base: Base | None = None):
        super().__init__()
        aplicar_estilo(self)
        manter_janela_na_frente(self)  # avisos por cima da janela em uso e em português
        ligar_teclado(self)  # setas entre campos e Enter avança (se ligado), como no programa principal
        self.title(NOME)
        self.geometry("1200x600")
        self.minsize(1190, 420)
        self.base = base or Base()
        barra = ttk.Frame(self)
        barra.pack(fill="x", padx=12, pady=(12, 6))
        self.b_ajuda = ttk.Button(barra, text="❓ Como usar", style="Primario.TButton", command=self.ajuda)
        self.b_ajuda.pack(side="right")  # antes dos outros: em janela estreita é o último a ser cortado
        for texto, cmd in (("⇩ Receber dados", self.receber), ("＋ Novo pedido", self.novo_pedido), ("✎ Alterar", self.alterar),
                           ("🗑 Excluir", self.excluir), ("＋ Cliente", self.novo_cliente), ("⇪ Enviar pedidos", self.gerar),
                           ("Limpar enviados", self.limpar), ("⚙ Facilidades", self.facilidades)):
            ttk.Button(barra, text=texto, command=cmd).pack(side="left", padx=(0, 4))
        self.rodape = ttk.Label(self, text="", style="Suave.TLabel")
        self.rodape.pack(side="bottom", anchor="w", padx=12, pady=(0, 10))
        q, c = quadro(self, "Pedidos")
        q.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.grade = montar_grade(c, [("numero", "Pedido", 70, "e", False), ("data", "Data", 95, "center", False),
                                      ("cliente", "Cliente", 300, "w", True), ("total", "Total", 110, "e", False),
                                      ("situacao", "Situação", 120, "w", False)])
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<Double-1>", lambda _e: self.alterar())
        self.grade.bind("<Return>", lambda _e: self.alterar())
        self.grade.bind("<Delete>", lambda _e: self.excluir())
        self.bind("<F1>", lambda _e: self.ajuda())
        self.carregar()
        if self.base.aviso:
            self.after(300, lambda: messagebox.showwarning(NOME, self.base.aviso, parent=self))

    def report_callback_exception(self, tipo, erro, _tb):
        """Erro que ninguém previu: avisa em vez de o botão simplesmente não fazer nada."""
        messagebox.showerror(NOME, f"Não deu certo: {em_portugues(erro) or tipo.__name__}", parent=self)

    def ajuda(self, topico: str | None = None):
        return _ajuda(self, topico or self.AJUDA)

    def facilidades(self):
        return DialogoFacilidades(self).esperar()

    def entrar(self, perguntar=None) -> bool:
        """Senha do vendedor, se o escritório definiu uma."""
        while self.base.precisa_senha():
            senha = (perguntar or (lambda: simpledialog.askstring(NOME, "Senha:", show="•", parent=self)))()
            if senha is None:
                return False
            if self.base.conferir_senha(senha):
                return True
            messagebox.showinfo(NOME, "Senha errada.", parent=self)
        return True

    def carregar(self):
        self.grade.delete(*self.grade.get_children())
        for p in reversed(self.base.trabalho["pedidos"]):  # o último feito em cima
            self.grade.insert("", "end", iid=str(p["numero"]), values=(
                p["numero"], _data_br(p["data"]), p.get("cliente_nome") or "consumidor", brl(p["total"]),
                "enviado" if p.get("enviado") else "a enviar"))
        d = self.base.dados
        if not d:
            self.rodape.config(text="Comece em “Receber dados”: escolha o arquivo (.osv) que o escritório mandou. Dúvidas? “Como usar”.")
            return
        validade = ("DADOS VENCIDOS: peça um arquivo novo" if self.base.vencido()
                    else f"valem até {_data_br(d['vence_em'])}" if d.get("vence_em") else "sem vencimento")
        self.rodape.config(text=f"Vendedor: {d['vendedor']['nome']} · dados de {_data_br(d['gerado_em'])} ({validade}) · "
                                f"{len(d['clientes'])} clientes, {len(d['produtos'])} produtos · {len(self.base.pendentes())} pedido(s) a enviar")

    def receber(self, caminho: str | None = None):
        caminho = caminho or filedialog.askopenfilename(parent=self, title="Arquivo do escritório",
                                                       filetypes=[("Dados do escritório", "*.osv"), ("Todos", "*.*")])
        if not caminho:
            return None
        try:
            r = self.base.receber(Path(caminho).read_bytes())
        except (ErroVendedor, OSError) as e:
            messagebox.showerror("Receber dados", str(e), parent=self)
            return None
        self.carregar()
        messagebox.showinfo("Receber dados", f"Pronto: {len(r['clientes'])} clientes e {len(r['produtos'])} produtos.", parent=self)
        return r

    def _pronto(self) -> bool:
        if not self.base.dados:
            messagebox.showinfo(NOME, "Receba primeiro o arquivo do escritório.", parent=self)
        return bool(self.base.dados)

    def _escolhido(self) -> dict | None:
        sel = self.grade.selection()
        if not sel:
            messagebox.showinfo(NOME, "Escolha um pedido na lista.", parent=self)
        return self.base.pedido(int(sel[0])) if sel else None

    def novo_pedido(self):
        if not self._pronto():
            return None
        if aviso := self.base.vencido():
            messagebox.showwarning("Novo pedido", aviso[0].upper() + aviso[1:] + ".", parent=self)
            return None
        r = DialogoPedido(self, self.base).esperar()
        self.carregar()
        return r

    def alterar(self):
        p = self._escolhido()
        if p is None:
            return None
        if p.get("enviado"):
            itens = "\n".join(f"{_num_br(i['quantidade'])} × {i['descricao']}: {brl(i['total'])}" for i in p["itens"][:20])
            messagebox.showinfo(f"Pedido {p['numero']}", f"{p.get('cliente_nome') or 'consumidor'} · {_data_br(p['data'])}\n\n{itens}\n\n"
                                f"Total: {brl(p['total'])}\n\nJá foi enviado: só o escritório pode alterar.", parent=self)
            return None
        r = DialogoPedido(self, self.base, p).esperar()
        self.carregar()
        return r

    def novo_cliente(self):
        if not self._pronto():
            return None
        if not self.base.opcoes.get("cadastrar_clientes"):
            messagebox.showinfo("Cliente novo", "O escritório não liberou o cadastro de clientes para você.", parent=self)
            return None
        r = DialogoCliente(self, self.base).esperar()
        self.carregar()
        return r

    def excluir(self):
        p = self._escolhido()
        if p and messagebox.askyesno("Excluir", f"Excluir o pedido {p['numero']}?", parent=self):
            try:
                self.base.excluir_pedido(p["numero"])
            except ErroVendedor as e:
                messagebox.showinfo("Excluir", str(e), parent=self)
            self.carregar()

    def gerar(self, pasta: str | None = None):
        pasta = pasta or filedialog.askdirectory(parent=self, title="Onde salvar o arquivo de pedidos")
        if not pasta:
            return None
        try:
            arq = self.base.gerar_volta(Path(pasta))
        except (ErroVendedor, OSError) as e:
            messagebox.showinfo("Enviar pedidos", str(e), parent=self)
            return None
        self.carregar()
        messagebox.showinfo("Enviar pedidos", f"Arquivo gerado:\n{arq}\n\nMande para o escritório (WhatsApp, e-mail, pen-drive ou rede).", parent=self)
        abrir_arquivo(str(arq.parent))
        return arq

    def limpar(self):
        if messagebox.askyesno("Limpar", "Tirar da lista os pedidos já enviados?\nFaça isso só depois que o escritório "
                                         "confirmar que recebeu.", parent=self):
            self.base.limpar_enviados()
            self.carregar()


def main():
    janela = JanelaVendedor()
    if not janela.entrar():
        janela.destroy()
        return
    janela.mainloop()
