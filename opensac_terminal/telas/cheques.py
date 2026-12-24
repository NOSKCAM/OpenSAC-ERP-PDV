"""Cheques recebidos: carteira, depósito, compensação e devolução."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Grade, Janela, brl, para_numero
from opensac_terminal.telas.registro import _data_banco, _data_tela

FILTROS = {"Todos": "", "Em carteira": "carteira", "Depositados": "depositado", "Compensados": "compensado",
           "Devolvidos": "devolvido"}


class JanelaCheque(Janela):
    """Cadastro de um cheque. Ligar a uma conta a receber faz a compensação baixar essa conta."""
    AJUDA = "cheques"
    ATALHOS_TELA = [("Enter", "Salvar"), ("Esc", "Cancelar")]

    def __init__(self, app):
        super().__init__(app, "Novo cheque", "480x640")
        self.salvo: int | None = None
        try:
            self.clientes = [c for c in app.api.clientes() if c.get("ativo", 1)]
        except ErroApi:
            self.clientes = []
        self.titulos: list[dict] = []
        self.vars = {k: tk.StringVar() for k in ("emitente", "documento", "banco", "agencia", "conta", "numero", "valor",
                                                  "emissao", "bom_para", "venda_id")}
        hoje = _data_tela(__import__("datetime").date.today().isoformat())
        self.vars["bom_para"].set(hoje)
        self.vars["emissao"].set(hoje)
        suave = dict(style="Suave.TLabel")
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)
        campos = (("emitente", "Emitente (nome)"), ("documento", "CPF/CNPJ do emitente"), ("banco", "Banco"), ("agencia", "Agência"),
                  ("conta", "Conta"), ("numero", "Nº do cheque"), ("valor", "Valor"), ("emissao", "Emissão (dd/mm/aaaa)"),
                  ("bom_para", "Bom para (dd/mm/aaaa)"), ("venda_id", "Venda nº (opcional)"))
        for linha, (chave, rotulo) in enumerate(campos):
            ttk.Label(corpo, text=rotulo, **suave).grid(row=linha, column=0, sticky="w", pady=3, padx=(0, 10))
            ttk.Entry(corpo, textvariable=self.vars[chave]).grid(row=linha, column=1, sticky="ew")
        n = len(campos)
        ttk.Label(corpo, text="Cliente (opcional)", **suave).grid(row=n, column=0, sticky="w", pady=3)
        self.cb_cliente = ttk.Combobox(corpo, state="readonly", values=["— nenhum —"] + [f"{c['id']} · {c['nome']}" for c in self.clientes])
        self.cb_cliente.current(0)
        self.cb_cliente.grid(row=n, column=1, sticky="ew")
        self.cb_cliente.bind("<<ComboboxSelected>>", lambda _e: self._contas())
        ttk.Label(corpo, text="Conta a receber ligada", **suave).grid(row=n + 1, column=0, sticky="w", pady=3)
        self.cb_titulo = ttk.Combobox(corpo, state="disabled", values=[])
        self.cb_titulo.grid(row=n + 1, column=1, sticky="ew")
        self.aviso = ttk.Label(corpo, text="Ao compensar, a conta ligada é baixada com o valor do cheque.", style="Suave.TLabel",
                               wraplength=400)
        self.aviso.grid(row=n + 2, column=0, columnspan=2, sticky="w", pady=8)
        linha = ttk.Frame(corpo)
        linha.grid(row=n + 3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(linha, text="Salvar", style="Primario.TButton", command=self.salvar).pack(side="left")
        ttk.Button(linha, text="Cancelar", command=self.destroy).pack(side="right")
        self.bind("<Return>", lambda _e: self.salvar())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _contas(self):
        i = self.cb_cliente.current()
        self.titulos = []
        if i > 0:
            try:
                self.titulos = self.app.api.contas_da_parte(self.clientes[i - 1]["id"])
            except ErroApi:
                pass
        self.cb_titulo.config(values=["— nenhuma —"] + [f"{t['documento'] or t['id']} · vence {_data_tela(t['vencimento'])} · {brl(t['valor'] - t['pago'])}"
                                                      for t in self.titulos], state="readonly" if self.titulos else "disabled")
        self.cb_titulo.current(0)

    def salvar(self) -> bool:
        i, t = self.cb_cliente.current(), self.cb_titulo.current()
        try:
            venda = self.vars["venda_id"].get().strip()
            if venda and not venda.isdigit():
                raise ValueError("número da venda inválido")
            self.salvo = self.app.api.criar_cheque(
                **{k: v.get().strip() for k, v in self.vars.items() if k not in ("valor", "bom_para", "emissao", "venda_id")},
                valor=para_numero(self.vars["valor"].get() or "0"), bom_para=_data_banco(self.vars["bom_para"].get()),
                emissao=_data_banco(self.vars["emissao"].get()) or None, venda_id=int(venda) if venda else None,
                cliente_id=self.clientes[i - 1]["id"] if i > 0 else None, titulo_id=self.titulos[t - 1]["id"] if t > 0 else None)
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Cheque", str(e), parent=self)
            return False
        self.destroy()
        return True


class JanelaCheques(Janela):
    AJUDA = "cheques"
    ATALHOS_TELA = [("Ctrl + Insert", "Novo cheque"), ("F2", "Baixar"), ("Shift + F2", "Estornar a baixa"), ("Enter", "Avançar a situação (carteira → depositado → baixado)")]

    def __init__(self, app):
        super().__init__(app, "Cheques recebidos", "1180x520")
        self.consulta: dict = {}  # filtros da consulta em uso (menu Consultas)
        _q, self.botoes = self.barra([
            ("＋ Novo cheque", self.novo, "novo"), None, ("Depositar", lambda: self.mudar("depositado"), "dep"),
            ("✓ Baixar", self.baixar, "comp"), ("↶ Estornar baixa", self.estornar_baixa, "estb"),
            ("Devolvido", lambda: self.mudar("devolvido"), "dev"), ("↺ Voltar p/ carteira", lambda: self.mudar("carteira"), "cart"), None,
            ("Excluir", self.excluir, "exc"), None, ("Consultas ▾", self.menu_consultas, "consultas"),
            ("Relatório", self.relatorio, "relatorio")])
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12)
        ttk.Label(topo, text="Mostrar").pack(side="left")
        self.cb_filtro = ttk.Combobox(topo, state="readonly", values=list(FILTROS), width=14)
        self.cb_filtro.current(1)
        self.cb_filtro.pack(side="left", padx=8)
        self.cb_filtro.bind("<<ComboboxSelected>>", lambda _e: self.mostrar_todos(self.cb_filtro.get()))
        self.rotulo_consulta = ttk.Label(topo, text="", style="Suave.TLabel")
        self.rotulo_consulta.pack(side="left", padx=8)
        self.rotulo_soma = ttk.Label(topo, text="", style="Suave.TLabel")
        self.rotulo_soma.pack(side="right")
        cols = ("id", "emissao", "bom_para", "numero", "banco", "emitente", "documento", "cliente", "venda", "valor", "situacao", "baixa")
        self.arvore = Grade(self, columns=cols, show="headings", selectmode="browse")
        for col, texto, larg, anc in zip(cols, ("Nº", "Emissão", "Bom para", "Cheque", "Banco", "Emitente", "CPF/CNPJ", "Cliente", "Venda",
                                                "Valor", "Situação", "Baixa"),
                                         (45, 85, 85, 75, 55, 170, 120, 150, 55, 95, 95, 85), "wwwwwwwwweww"):
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col in ("emitente", "cliente"))
        self.arvore.pack(fill="both", expand=True, padx=12, pady=8)
        self.bind("<Control-Insert>", lambda _e: (self.novo(), "break")[1])
        self.bind("<F2>", lambda _e: self.baixar())
        self.bind("<Shift-F2>", lambda _e: self.estornar_baixa())
        self.arvore.bind("<Return>", lambda _e: self.avancar())
        self.carregar()

    def carregar(self):
        self.arvore.delete(*self.arvore.get_children())
        try:
            registros = self.app.api.cheques(**self.consulta) if self.consulta else self.app.api.cheques(FILTROS[self.cb_filtro.get()])
        except ErroApi as e:
            messagebox.showerror("Cheques", str(e), parent=self)
            return
        for c in registros:
            self.arvore.insert("", "end", iid=str(c["id"]), values=(
                c["id"], _data_tela(c["emissao"]), _data_tela(c["bom_para"]), c["numero"], c["banco"], c["emitente"],
                c.get("documento") or "", c["cliente"], c.get("venda_id") or "", brl(c["valor"]), c["situacao"],
                _data_tela(c.get("data_baixa") or "")))
        self.rotulo_soma.config(text=f"{len(registros)} cheque(s) · {brl(sum(c['valor'] for c in registros))}")

    def _escolhido(self) -> int | None:
        sel = self.arvore.selection()
        return int(sel[0]) if sel else None

    def novo(self):
        j = JanelaCheque(self.app)
        j.transient(self)
        self.wait_window(j)
        self.carregar()
        return j.salvo

    def mudar(self, situacao: str, data: str = "") -> bool:
        cid = self._escolhido()
        if cid is None:
            return False
        try:
            self.app.api.situacao_cheque(cid, situacao, data)
        except ErroApi as e:
            messagebox.showerror("Cheque", str(e), parent=self)
            return False
        self.carregar()
        return True

    def avancar(self) -> bool:
        cid = self._escolhido()
        if cid is None:
            return False
        atual = self.arvore.set(str(cid), "situacao")
        proxima = {"carteira": "depositado", "depositado": "compensado"}.get(atual)
        return bool(proxima) and self.mudar(proxima)

    def excluir(self) -> bool:
        cid = self._escolhido()
        if cid is None or not messagebox.askyesno("Excluir", f"Excluir o cheque {cid}?", parent=self):
            return False
        try:
            self.app.api.excluir_cheque(cid)
        except ErroApi as e:
            messagebox.showerror("Cheque", str(e), parent=self)
            return False
        self.carregar()
        return True

    # ---- Opções do original: Baixar e Estornar baixa
    def baixar(self) -> bool:
        """Baixa (compensação) com a data escolhida; já vem a de hoje."""
        if self._escolhido() is None:
            messagebox.showinfo("Baixar", "Escolha um cheque na lista.", parent=self)
            return False
        hoje = _data_tela(__import__("datetime").date.today().isoformat())
        texto = simpledialog.askstring("Baixar cheque", "Data da baixa (compensação):", initialvalue=hoje, parent=self)
        if texto is None:
            return False
        try:
            data = _data_banco(texto) or None
        except ValueError as e:
            messagebox.showinfo("Baixar", str(e), parent=self)
            return False
        return self.mudar("compensado", data or "")

    def estornar_baixa(self) -> bool:
        cid = self._escolhido()
        if cid is None or self.arvore.set(str(cid), "situacao") != "compensado":
            messagebox.showinfo("Estornar baixa", "Escolha um cheque baixado (compensado).", parent=self)
            return False
        if not messagebox.askyesno("Estornar baixa", f"Estornar a baixa do cheque {cid}? Ele volta para a carteira.", parent=self):
            return False
        return self.mudar("carteira")

    # ---- menu Consultas do original
    def menu_consultas(self):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Cheques pendentes", command=self.pendentes)
        menu.add_command(label="Cheques pendentes até…", command=self.pendentes_ate)
        menu.add_command(label="Consulta personalizada…", command=self.personalizada)
        menu.add_separator()
        menu.add_command(label="Mostrar todos", command=lambda: self.mostrar_todos("Todos"))
        botao = getattr(self, "botoes", {}).get("consultas")
        x, y = (botao.winfo_rootx(), botao.winfo_rooty() + botao.winfo_height()) if botao else self.winfo_pointerxy()
        menu.tk_popup(x, y)
        return menu

    def _consultar(self, filtros: dict, texto: str):
        self.consulta = filtros
        self.rotulo_consulta.config(text=f"Consulta: {texto}")
        self.carregar()

    def mostrar_todos(self, filtro: str = "Todos"):
        self.consulta = {}
        self.cb_filtro.set(filtro)
        self.rotulo_consulta.config(text="")
        self.carregar()

    def pendentes(self):
        self._consultar({"situacao": "pendentes"}, "pendentes (em carteira ou depositados)")

    def pendentes_ate(self, data: str | None = None) -> bool:
        if data is None:
            hoje = _data_tela(__import__("datetime").date.today().isoformat())
            data = simpledialog.askstring("Cheques pendentes até", "Bom para até (dd/mm/aaaa):", initialvalue=hoje, parent=self)
            if data is None:
                return False
        try:
            iso = _data_banco(data)
        except ValueError as e:
            messagebox.showinfo("Cheques pendentes até", str(e), parent=self)
            return False
        self._consultar({"pendentes_ate": iso}, f"pendentes até {data}")
        return True

    def personalizada(self, filtros: dict | None = None):
        """Consulta personalizada: texto (emitente, CPF/CNPJ, nº, banco, cliente), período do bom para, valor e situação."""
        if filtros is None:
            d = DialogoConsultaCheques(self)
            self.wait_window(d)
            filtros = d.resultado
        if filtros is None:
            return False
        self._consultar(filtros, "personalizada")
        return True

    def relatorio(self):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        return JanelaRelatorios(self.app, "cheques_periodo")


class DialogoConsultaCheques(tk.Toplevel):
    """Campos da consulta personalizada de cheques."""

    def __init__(self, pai):
        super().__init__(pai)
        self.title("Consulta personalizada")
        self.transient(pai)
        self.resultado: dict | None = None
        self.vars = {k: tk.StringVar() for k in ("texto", "de", "ate", "valor_min", "valor_max")}
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)
        rotulos = (("texto", "Emitente, CPF/CNPJ, nº, banco ou cliente"), ("de", "Bom para de (dd/mm/aaaa)"),
                   ("ate", "Bom para até (dd/mm/aaaa)"), ("valor_min", "Valor de"), ("valor_max", "Valor até"))
        for i, (k, r) in enumerate(rotulos):
            ttk.Label(corpo, text=r, style="Suave.TLabel").grid(row=i, column=0, sticky="w", pady=3, padx=(0, 10))
            ttk.Entry(corpo, textvariable=self.vars[k], width=28).grid(row=i, column=1, sticky="ew")
        ttk.Label(corpo, text="Situação", style="Suave.TLabel").grid(row=len(rotulos), column=0, sticky="w", pady=3)
        self.cb = ttk.Combobox(corpo, state="readonly", values=["Todas", "Pendentes"] + list(FILTROS)[1:], width=26)
        self.cb.current(0)
        self.cb.grid(row=len(rotulos), column=1, sticky="ew")
        linha = ttk.Frame(corpo)
        linha.grid(row=len(rotulos) + 1, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(linha, text="Consultar", style="Primario.TButton", command=self.ok).pack(side="left")
        ttk.Button(linha, text="Cancelar", command=self.destroy).pack(side="right")
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())

    def ok(self) -> bool:
        try:
            f = {"texto": self.vars["texto"].get().strip(), "de": _data_banco(self.vars["de"].get()),
                 "ate": _data_banco(self.vars["ate"].get())}
            for k in ("valor_min", "valor_max"):
                f[k] = para_numero(self.vars[k].get()) if self.vars[k].get().strip() else ""
        except ValueError as e:
            messagebox.showinfo("Consulta", str(e), parent=self)
            return False
        sit = self.cb.get()
        f["situacao"] = {"Todas": "", "Pendentes": "pendentes"}.get(sit, FILTROS.get(sit, ""))
        self.resultado = {k: v for k, v in f.items() if v not in ("", None)}
        self.destroy()
        return True
