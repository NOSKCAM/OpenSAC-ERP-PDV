"""Listas de pedido para fornecedores: monta a lista e abre o WhatsApp com o texto pronto."""
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal.busca import filtrar_produtos
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, avisar_ao_fechar, para_numero, quadro
from opensac_terminal.telas.devolucao import _tabela
from opensac_terminal.telas.vendas import CampoBusca

UNIDADES_PADRAO = "UN,CX,FD,SC,PCT,KG,L,DZ,M"
SEM_FORNECEDOR = "(nenhum)"


class JanelaListas(Janela):
    AJUDA = "listas"
    def __init__(self, app):
        super().__init__(app, "Listas de pedido", "1180x740")
        self.minsize(980, 640)
        self.produtos = app.api.produtos()
        self.fornecedores = app.api.fornecedores()
        unidades = getattr(app, "prefs", {}).get("lista_unidades") or UNIDADES_PADRAO
        self.unidades = [u for u in unidades.split(",") if u]
        self.lista_id: int | None = None
        self.itens: list[dict] = []
        self.contatos: list[dict] = []
        self.empresa = ""
        self._automatico = ""  # o último cabeçalho feito sozinho: se o do campo é diferente, a pessoa mudou

        lado = ttk.Frame(self, style="Plano.TFrame")
        lado.pack(side="left", fill="y", padx=(12, 6), pady=12)
        q, c = quadro(lado, "Listas salvas")
        q.pack(fill="both", expand=True)
        self.arvore_listas = _tabela(c, [("nome", "Nome", 160, "w", True), ("itens", "Itens", 45, "e", False),
                                         ("situacao", "Situação", 80, "w", False), ("quando", "Alterada", 105, "w", False)], altura=12)
        self.arvore_listas.tag_configure("enviada", foreground="#6b7280")
        self.arvore_listas.tag_configure("aberta", foreground="#15803d")
        self.arvore_listas.bind("<<TreeviewSelect>>", lambda _e: self.lista_escolhida())
        botoes = ttk.Frame(lado, style="Plano.TFrame")
        botoes.pack(fill="x", pady=(6, 0))
        ttk.Button(botoes, text="+ Nova lista", command=self.nova).pack(side="left")
        ttk.Button(botoes, text="Excluir", command=self.excluir).pack(side="right")

        direita = ttk.Frame(self, style="Plano.TFrame")
        direita.pack(side="left", fill="both", expand=True, padx=(6, 12), pady=12)
        self._cabecalho(direita)
        self._adicionar(direita)
        q, c = quadro(direita, None)
        q.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(c, text="Remover item", command=self.remover_item).pack(side="left")
        ttk.Button(c, text="Fechar", command=lambda: self.fechar()).pack(side="right")
        ttk.Button(c, text="Enviar pelo WhatsApp", style="Primario.TButton",
                   command=self.enviar_whatsapp).pack(side="right", padx=8)
        ttk.Button(c, text="Copiar texto", command=self.copiar_texto).pack(side="right")
        ttk.Button(c, text="Salvar", command=self.salvar).pack(side="right", padx=8)
        q, c = quadro(direita, "Itens da lista")
        q.pack(fill="both", expand=True, pady=6)
        self.arvore_itens = _tabela(c, [("qtd", "Qtd", 70, "e", False), ("un", "Un.", 60, "w", False),
                                        ("desc", "Descrição", 360, "w", True), ("tipo", "", 130, "w", False)], altura=6)
        self.arvore_itens.bind("<Delete>", lambda _e: self.remover_item())
        self.arvore_itens.bind("<Double-1>", self.mudar_item)

        self.recarregar()
        self._ler_contatos()
        self._por_cabecalho()
        avisar_ao_fechar(self, self._retrato, lambda: self.salvar(avisar=False))
        self.after(100, self.entrada_nome.focus_set)

    def _retrato(self) -> tuple:
        return (self.var_nome.get().strip(), self.var_telefone.get().strip(), self.var_fornecedor.get() or SEM_FORNECEDOR,
                self.var_contato.get().strip(), self._cabecalho_mudado(), self.campo_item.var.get().strip(), [(i.get("produto_id"), i["descricao"], i["quantidade"], i["unidade"]) for i in self.itens])

    def _cabecalho(self, mestre):
        q, c = quadro(mestre, "Lista")
        q.pack(fill="x", pady=(0, 6))
        c.columnconfigure(1, weight=1)
        self.var_nome, self.var_fornecedor, self.var_telefone = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(c, text="Nome", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.entrada_nome = ttk.Entry(c, textvariable=self.var_nome)
        self.entrada_nome.grid(row=0, column=1, columnspan=3, sticky="ew", padx=(8, 0), pady=(0, 6))
        ttk.Label(c, text="Fornecedor", style="Card.TLabel").grid(row=1, column=0, sticky="w")
        nomes = [SEM_FORNECEDOR] + [f["nome"] for f in self.fornecedores]
        self.cb_fornecedor = ttk.Combobox(c, textvariable=self.var_fornecedor, values=nomes, state="readonly")
        self.cb_fornecedor.grid(row=1, column=1, sticky="ew", padx=(8, 16))
        self.cb_fornecedor.bind("<<ComboboxSelected>>", lambda _e: self.fornecedor_escolhido())
        ttk.Label(c, text="WhatsApp", style="Card.TLabel").grid(row=1, column=2, sticky="w")
        ttk.Entry(c, textvariable=self.var_telefone, width=18).grid(row=1, column=3, padx=(8, 0))
        ttk.Label(c, text="Contato", style="Card.TLabel").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.var_contato = tk.StringVar()
        self.cb_contato = ttk.Combobox(c, textvariable=self.var_contato)
        self.cb_contato.grid(row=2, column=1, sticky="ew", padx=(8, 16), pady=(6, 0))
        self.cb_contato.bind("<<ComboboxSelected>>", lambda _e: self.contato_escolhido())
        ttk.Label(c, text="Sem WhatsApp, usa o do fornecedor.", style="CardSuave.TLabel").grid(row=2, column=2, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(c, text="Cabeçalho", style="Card.TLabel").grid(row=3, column=0, sticky="nw", pady=(6, 0))
        self.texto_cabecalho = tk.Text(c, height=3, width=30, wrap="word", relief="solid", borderwidth=1, font=(self.app.familia, 10))
        self.texto_cabecalho.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(8, 8), pady=(6, 0))
        for tecla, para in (("<Tab>", "tk_focusNext"), ("<Shift-Tab>", "tk_focusPrev")):
            self.texto_cabecalho.bind(tecla, lambda e, p=para: (getattr(e.widget, p)().focus_set(), "break")[1])
        ttk.Button(c, text="↺ Automático", command=lambda: self._por_cabecalho("", sempre=True)).grid(row=3, column=3, sticky="ne", pady=(6, 0))
        for v in (self.var_nome, self.var_contato):
            v.trace_add("write", lambda *_: self._por_cabecalho())
        # situação e datas: criada, alterada e enviada (com hora)
        self.rotulo_datas = ttk.Label(c, text="", style="Card.TLabel", wraplength=560, justify="left")
        self.rotulo_datas.grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.botao_enviada = ttk.Button(c, text="✔ Marcar como enviada", command=self.alternar_enviada)
        self.botao_enviada.grid(row=4, column=3, sticky="e", pady=(8, 0))
        self.lista_atual: dict = {}

    def _adicionar(self, mestre):
        q, c = quadro(mestre, "Adicionar item (produto cadastrado ou texto livre)")
        q.pack(fill="x", pady=6)
        c.columnconfigure(0, weight=1)
        self.campo_item = CampoBusca(c, self, lambda t: filtrar_produtos(self.produtos, t),
                                     lambda p: f"{p['codigo']} · {p['descricao']}", lambda _p: self.entrada_qtd.focus_set(),
                                     largura=30)
        self.campo_item.grid(row=0, column=0, sticky="ew")
        self.campo_item.usar_lista_produtos(produtos=lambda: self.produtos)
        self.campo_item.entrada.bind("<Return>", self._enter_item, add=True)
        self.var_qtd, self.var_unidade = tk.StringVar(value="1"), tk.StringVar(value=self.unidades[0])
        self.entrada_qtd = ttk.Entry(c, textvariable=self.var_qtd, width=7)
        self.entrada_qtd.grid(row=0, column=1, padx=(12, 6))
        self.entrada_qtd.bind("<Return>", lambda _e: self.adicionar())
        ttk.Combobox(c, textvariable=self.var_unidade, values=self.unidades, width=6).grid(row=0, column=2)
        ttk.Button(c, text="+ Adicionar", style="Primario.TButton", command=self.adicionar).grid(row=0, column=3, padx=(8, 0))

    def _enter_item(self, _e):
        if not self.campo_item.aberta():  # sem sugestão: é item livre, vai para a quantidade
            self.entrada_qtd.focus_set()

    # ---------- dados ----------

    def recarregar(self):
        try:
            listas = self.app.api.listas()
        except ErroApi as e:
            messagebox.showerror("Listas", str(e), parent=self)
            return
        self.arvore_listas.delete(*self.arvore_listas.get_children())
        for lista in listas:
            enviada = bool(lista.get("enviada"))
            self.arvore_listas.insert("", "end", iid=str(lista["id"]), tags=("enviada" if enviada else "aberta",),
                                      values=(lista["nome"], lista["itens"], "Enviada" if enviada else "Não enviada",
                                              data_hora(lista.get("alterada") or lista.get("criada"))))

    def nova(self):
        if self.pode_sair():
            self._limpar()

    def _limpar(self):
        self.lista_id, self.itens = None, []
        self.var_nome.set("")
        self.var_telefone.set("")
        self.cb_fornecedor.set(SEM_FORNECEDOR)
        self._ler_contatos()
        self.var_contato.set("")
        self._por_cabecalho("", sempre=True)
        self.lista_atual = {}
        self._mostrar_datas()
        self.arvore_listas.selection_remove(*self.arvore_listas.selection())
        self.campo_item.limpar()
        self._mostrar_itens()
        self.marcar_salvo()
        self.entrada_nome.focus_set()

    def lista_escolhida(self):
        sel = self.arvore_listas.selection()
        if not sel or int(sel[0]) == self.lista_id:
            return
        if not self.pode_sair():
            atual = str(self.lista_id)  # a lista aberta continua marcada
            self.arvore_listas.selection_set(atual) if self.lista_id else self.arvore_listas.selection_remove(*sel)
            return
        if self.arvore_listas.exists(sel[0]) and self.arvore_listas.selection() != sel[:1]:  # salvar recarrega a lista da esquerda e muda a marcação
            self.arvore_listas.selection_set(sel[0])
        try:
            lista = self.app.api.lista(int(sel[0]))
        except ErroApi as e:
            # volta a marcação para a que está aberta: deixar marcada a que não abriu chamava esta função de novo, e o aviso não acabava mais
            atual = str(self.lista_id or "")
            self.arvore_listas.selection_set(atual) if atual and self.arvore_listas.exists(atual) else self.arvore_listas.selection_remove(*sel)
            messagebox.showerror("Listas", str(e), parent=self)
            return
        self.lista_id, self.itens = lista["id"], lista["itens"]
        self.var_nome.set(lista["nome"])
        self.var_telefone.set(lista.get("telefone") or "")
        self.cb_fornecedor.set(lista.get("fornecedor") or SEM_FORNECEDOR)
        self._ler_contatos()
        self.var_contato.set(lista.get("contato") or "")
        self._por_cabecalho(lista.get("cabecalho") or "", sempre=True)
        self.lista_atual = lista
        self.campo_item.limpar()
        self._mostrar_datas()
        self._mostrar_itens()
        self.marcar_salvo()

    def fornecedor_escolhido(self):
        """Outro fornecedor: outro contato, outro telefone e outro cabeçalho."""
        f = self._fornecedor()
        self._ler_contatos()
        unico = self.contatos[0] if len(self.contatos) == 1 else {}
        self.var_contato.set(unico.get("nome", ""))
        self.var_telefone.set(unico.get("telefone") or (f and (f.get("celular") or f.get("telefone"))) or "")
        nome = self.var_nome.get().strip()
        if f and (not nome or nome.startswith("Lista para ")):
            self.var_nome.set(f"Lista para {f['nome']}"[:80])
        self._por_cabecalho()

    def contato_escolhido(self):
        c = next((c for c in self.contatos if c["nome"] == self.var_contato.get()), None)
        if c and c["telefone"]:
            self.var_telefone.set(c["telefone"])

    def _ler_contatos(self):
        f = self._fornecedor()
        try:
            r = self.app.api.contatos_da_lista(f["id"] if f else None)
        except ErroApi:  # sem isso a lista funciona igual: só não sugere
            r = {}
        self.contatos, self.empresa = r.get("contatos") or [], r.get("empresa") or ""
        self.cb_contato.config(values=[c["nome"] for c in self.contatos])

    def _cabecalho_automatico(self) -> str:
        f, contato = self._fornecedor(), " ".join(self.var_contato.get().split())
        linhas = [f"*Lista para {f['nome']}*" if f else f"*Lista: {self.var_nome.get().strip()}*" if self.var_nome.get().strip() else "*Lista*"]
        return "\n".join(linhas + ([f"Contato: {contato}"] if contato else []) + ([f"De: {self.empresa}"] if self.empresa else []))

    def _cabecalho_mudado(self) -> str:
        """O cabeçalho escrito pela pessoa; vazio quando é o automático."""
        texto = self.texto_cabecalho.get("1.0", "end").strip()
        return "" if texto == self._automatico else texto

    def _por_cabecalho(self, texto: str = "", sempre: bool = False):
        """Refaz o automático. O que a pessoa escreveu só sai com `sempre`."""
        if not sempre:
            texto = self._cabecalho_mudado()
        self._automatico = self._cabecalho_automatico().strip()
        if sempre or not texto:
            self.texto_cabecalho.delete("1.0", "end")
            self.texto_cabecalho.insert("1.0", texto or self._automatico)

    def _fornecedor(self) -> dict | None:
        return next((f for f in self.fornecedores if f["nome"] == self.var_fornecedor.get()), None)

    def adicionar(self) -> bool:
        produto = self.campo_item.escolhido
        descricao = produto["descricao"] if produto else self.campo_item.var.get().strip()
        try:
            quantidade = para_numero(self.var_qtd.get())
        except ValueError:
            quantidade = 0
        if not descricao or quantidade <= 0:
            messagebox.showinfo("Listas", "Digite o item e uma quantidade maior que zero.", parent=self)
            return False
        unidade = (self.var_unidade.get().strip() or "UN").upper()
        self.itens.append({"produto_id": produto["id"] if produto else None, "descricao": descricao,
                           "quantidade": quantidade, "unidade": unidade})
        self._mostrar_itens()
        self.campo_item.limpar()
        self.var_qtd.set("1")
        self.campo_item.focar()
        return True

    def mudar_item(self, _e=None):
        """Dois cliques: o item volta para os campos de cima, para trocar a quantidade ou a unidade."""
        sel = self.arvore_itens.selection()
        if not sel or (self.campo_item.var.get().strip() and not self.adicionar()):
            return
        item = self.itens.pop(int(sel[0]))
        self._mostrar_itens()
        produto = next((p for p in self.produtos if p["id"] == item.get("produto_id")), None)
        self.campo_item.escolher_item(produto) if produto else self.campo_item.var.set(item["descricao"])
        self.var_qtd.set(f"{num_txt(item['quantidade'])}".replace(".", ","))
        self.var_unidade.set(item["unidade"])
        self.entrada_qtd.focus_set()

    def remover_item(self):
        for iid in sorted(self.arvore_itens.selection(), key=int, reverse=True):
            del self.itens[int(iid)]
        self._mostrar_itens()

    def _mostrar_itens(self):
        self.arvore_itens.delete(*self.arvore_itens.get_children())
        for n, i in enumerate(self.itens):
            tipo = "cadastrado" if i.get("produto_id") else "não cadastrado"
            self.arvore_itens.insert("", "end", iid=str(n), values=(f"{num_txt(i['quantidade'])}".replace(".", ","),
                                                                     i["unidade"], i["descricao"], tipo))

    def salvar(self, avisar: bool = True) -> bool:
        if self.campo_item.var.get().strip() and not self.adicionar():  # item digitado e ainda não adicionado: entra junto
            return False
        f = self._fornecedor()
        dados = {"id": self.lista_id, "nome": self.var_nome.get(), "fornecedor_id": f["id"] if f else None,
                 "telefone": self.var_telefone.get(), "contato": self.var_contato.get(), "cabecalho": self._cabecalho_mudado(),
                 "observacoes": self.lista_atual.get("observacoes"), "itens": self.itens}
        try:
            self.lista_id = self.app.api.salvar_lista(dados)["id"]
        except ErroApi as e:
            messagebox.showerror("Listas", str(e), parent=self)
            return False
        self.recarregar()
        self.arvore_listas.selection_set(str(self.lista_id))
        self._reler_atual()
        self.marcar_salvo()
        if avisar:
            messagebox.showinfo("Listas", "Lista salva.", parent=self)
        return True

    def excluir(self):
        sel = self.arvore_listas.selection()
        if not sel or not messagebox.askyesno("Listas", "Excluir a lista escolhida?", parent=self):
            return
        try:
            self.app.api.excluir_lista(int(sel[0]))
        except ErroApi as e:
            messagebox.showerror("Listas", str(e), parent=self)
            return
        self._limpar()
        self.recarregar()

    def _whatsapp(self) -> dict | None:
        if not self.salvar(avisar=False):
            return None
        try:
            return self.app.api.whatsapp_lista(self.lista_id)
        except ErroApi as e:
            messagebox.showerror("Listas", str(e), parent=self)
            return None

    def copiar_texto(self) -> str | None:
        w = self._whatsapp()
        if w:
            self.clipboard_clear()
            self.clipboard_append(w["texto"])
            messagebox.showinfo("Listas", "Texto copiado. É só colar onde quiser.", parent=self)
        return w and w["texto"]

    def enviar_whatsapp(self, abrir=webbrowser.open) -> str | None:
        """Salva, monta o link e abre o navegador; o envio de verdade é confirmado pela pessoa no WhatsApp."""
        w = self._whatsapp()
        if w:
            abrir(w["link"])
            if not self.lista_atual.get("enviada") and messagebox.askyesno(
                    "Listas", "Marcar a lista como enviada (com a data e a hora de agora)?\n"
                    "Os próximos produtos a repor deste fornecedor vão para uma lista nova.", parent=self):
                self.alternar_enviada()
        return w and w["link"]

    def _reler_atual(self):
        if self.lista_id is None:
            return
        try:
            self.lista_atual = self.app.api.lista(self.lista_id)
        except ErroApi:
            return
        self._mostrar_datas()

    def _mostrar_datas(self):
        l = self.lista_atual
        if not l:
            self.rotulo_datas.config(text="Lista nova (ainda não salva).")
            self.botao_enviada.state(["disabled"])
            return
        partes = [f"Criada em {data_hora(l.get('criada'))}"]
        if l.get("alterada"):
            partes.append(f"alterada em {data_hora(l['alterada'])}")
        partes.append(f"ENVIADA em {data_hora(l.get('enviada_em'))}" if l.get("enviada") else "NÃO ENVIADA")
        self.rotulo_datas.config(text="  ·  ".join(partes), foreground="#6b7280" if l.get("enviada") else "#15803d")
        self.botao_enviada.state(["!disabled"])
        self.botao_enviada.config(text="↺ Marcar como não enviada" if l.get("enviada") else "✔ Marcar como enviada")

    def alternar_enviada(self) -> bool:
        if self.lista_id is None:
            return False
        try:
            self.app.api.marcar_lista_enviada(self.lista_id, not self.lista_atual.get("enviada"))
        except ErroApi as e:
            messagebox.showerror("Listas", str(e), parent=self)
            return False
        self._reler_atual()
        self.recarregar()
        self.arvore_listas.selection_set(str(self.lista_id))
        return True


def data_hora(valor) -> str:
    """'2026-12-22 14:05:09' (ou só a data) → '22/12/2026 14:05'."""
    if not valor:
        return ""
    data, _, hora = str(valor).partition(" ")
    a, m, d = (data.split("-") + ["", "", ""])[:3]
    return f"{d}/{m}/{a}" + (f" {hora[:5]}" if hora else "")
