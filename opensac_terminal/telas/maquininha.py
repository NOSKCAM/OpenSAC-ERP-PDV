"""Maquininha pela internet (TEF), como no original: Cadastro > Maquininhas, a espera do pagamento na venda e a lista do que
passou por ela. Desligada de fábrica: sem um serviço contratado (SmartTEF ou TEFPos), nada disto aparece na venda."""
import queue
import threading
import tkinter as tk
from datetime import date, timedelta
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.bancario import _Formulario, _iso, _tela
from opensac_terminal.telas.base import Janela, brl, montar_grade, quadro

SITUACOES = {"enviando": "Enviando", "aguardando": "Aguardando", "aprovado": "Aprovado", "negado": "Negado", "cancelado": "Cancelado",
             "estornando": "Estornando", "estornado": "Estornado", "incerto": "Conferir na maquininha"}
FORMAS = {"credito": "Crédito", "debito": "Débito", "pix": "Pix"}
A_CADA = 2000  # de quanto em quanto tempo pergunta ao serviço, em milésimos de segundo


class EsperaMaquininha(tk.Toplevel):
    """“Aguardando pagamento…”: fala com o servidor numa linha à parte, para a tela não travar. `resultado` = pagamento ou None."""

    def __init__(self, mestre, api, pedido, titulo: str, finais: tuple):
        super().__init__(mestre)
        self.api, self.finais, self.resultado, self.pagamento = api, finais, None, None
        self.title(titulo)
        self.transient(mestre)
        self.resizable(False, False)
        c = ttk.Frame(self, padding=20)
        c.pack(fill="both", expand=True)
        self.rotulo = ttk.Label(c, text="Enviando para a maquininha…", width=52, wraplength=380, justify="center", anchor="center")
        self.rotulo.pack(pady=(0, 10))
        self.barra = ttk.Progressbar(c, mode="indeterminate", length=320)
        self.barra.pack(pady=(0, 12))
        self.barra.start(20)
        self.bt = ttk.Button(c, text="Cancelar", command=self.desistir)
        self.bt.pack()
        self.protocol("WM_DELETE_WINDOW", self.desistir)
        self.bind("<Escape>", lambda _e: self.desistir())
        self.respostas: queue.Queue = queue.Queue()
        self.desistindo = False
        self.falhas = 0
        self._pedir(pedido)
        self.after(100, self._olhar)

    def _pedir(self, funcao) -> None:
        def trabalho():
            try:
                self.respostas.put((funcao(), None))
            except ErroApi as e:
                self.respostas.put((None, str(e)))
        threading.Thread(target=trabalho, daemon=True).start()

    def _olhar(self) -> None:
        if not self.winfo_exists():
            return
        try:
            pagamento, erro = self.respostas.get_nowait()
        except queue.Empty:
            self.after(100, self._olhar)
            return
        if erro is not None:
            self.falhas += 1
            if self.pagamento is None:  # nem chegou a mandar (ou não se sabe): quem decide é a pessoa
                messagebox.showerror(self.title(), erro, parent=self)
                self.destroy()
                return
            self.rotulo.config(text=f"{erro}\nTentando de novo…")
            if self.falhas >= 5 and messagebox.askyesno(self.title(), f"{erro}\n\nParar de esperar? O pagamento fica em Movimentação > "
                                                        "Pagamentos na maquininha, para conferir depois.", parent=self):
                self.destroy()
                return
            self.desistindo = False
            self.after(A_CADA, self._perguntar)
            return
        self.falhas, self.pagamento = 0, pagamento
        if pagamento["situacao"] in self.finais:
            self.resultado = pagamento
            self.destroy()
            return
        self.rotulo.config(text="Cancelando…" if self.desistindo else f"Aguardando pagamento…\n{brl(pagamento['valor'])} em {pagamento.get('terminal') or 'maquininha'}")
        self.after(A_CADA, self._perguntar)

    def _perguntar(self) -> None:
        if not self.winfo_exists():
            return
        pid = self.pagamento["id"]
        self._pedir((lambda: self.api.tef_cancelar(pid)) if self.desistindo else (lambda: self.api.tef_pagamento(pid)))
        self.after(100, self._olhar)

    def desistir(self) -> None:
        """Pede o cancelamento e espera a resposta: se o cliente acabou de pagar, o pagamento vale."""
        self.desistindo = True
        self.bt.configure(state="disabled")
        self.rotulo.config(text="Cancelando…")

    def esperar(self) -> dict | None:
        self.grab_set()
        self.wait_window(self)
        return self.resultado


def _comprovante(p: dict) -> dict:
    return {"tef_id": p["id"], "comprovante": str(p["nsu"] or "")[:20], "autorizacao": str(p["autorizacao"] or "")[:128]}


def cobrar_na_maquininha(mestre, api, forma: str, valor: float, parcelas: int = 1, cliente_id: int | None = None) -> dict | None:
    """Devolve o que vai junto com o cartão da venda, ou None se não foi pago."""
    valor = round(valor, 2)
    try:
        solto = api.tef_solto(forma, valor)
        terminais = [t for t in api.tef()["terminais"] if t["ativo"]]
    except ErroApi as e:
        messagebox.showerror("Maquininha", str(e), parent=mestre)
        return None
    if solto and messagebox.askyesno("Maquininha", f"Às {solto['criado_em'][11:16]} já foi aprovado um pagamento de {brl(valor)} em "
                                     f"{FORMAS[forma]} que não ficou em nenhuma venda.\n\nÉ deste cliente? (Sim: usa esse e não cobra de novo)",
                                     parent=mestre):
        return _comprovante(solto)
    if not terminais:
        messagebox.showinfo("Maquininha", "Nenhuma maquininha ativa. Cadastre em Cadastro > Maquininhas.", parent=mestre)
        return None
    campos = []
    if len(terminais) > 1:
        nomes = [f"{t['id']} · {t['nome']}" for t in terminais]
        campos.append(("terminal", "Maquininha", nomes[0], nomes))
    if forma == "credito" and parcelas > 1:
        campos.append(("juros", "Juros do parcelado", "Da loja", ["Da loja", "Do cliente"]))
    escolha = {}
    if campos:
        f = _Formulario(mestre, "Maquininha", campos)
        mestre.wait_window(f)
        if not f.resultado:
            return None
        escolha = f.resultado
    terminal = int(escolha["terminal"].split(" · ")[0]) if "terminal" in escolha else terminais[0]["id"]
    p = EsperaMaquininha(mestre, api, lambda: api.tef_cobrar(forma, valor, parcelas, terminal, escolha.get("juros") == "Do cliente", cliente_id),
                         f"Maquininha: {FORMAS[forma]}", ("aprovado", "negado", "cancelado", "estornado", "incerto")).esperar()
    if p is None:
        return None
    if p["situacao"] != "aprovado":
        messagebox.showwarning("Maquininha", {"negado": "Pagamento negado. ", "cancelado": "Pagamento cancelado. "}.get(p["situacao"], "Pagamento não aprovado. ")
                               + (p["motivo"] or ""), parent=mestre)
        return None
    return _comprovante(p)


def estornar_na_maquininha(mestre, api, pagamento_id: int) -> bool:
    try:  # fora da linha à parte: pode abrir a janela de “Autorização requerida”
        api.tef_estornar(pagamento_id)
    except ErroApi as e:
        messagebox.showerror("Estorno na maquininha", str(e), parent=mestre)
        return False
    p = EsperaMaquininha(mestre, api, lambda: api.tef_pagamento(pagamento_id), "Estorno na maquininha", ("estornado", "aprovado", "negado")).esperar()
    if p is None:
        return False
    if p["situacao"] != "estornado":
        messagebox.showwarning("Estorno na maquininha", "O estorno não foi feito. " + (p["motivo"] or ""), parent=mestre)
        return False
    messagebox.showinfo("Estorno na maquininha", f"{brl(p['valor'])} devolvido ao cartão do cliente.", parent=mestre)
    return True


def oferecer_estorno(mestre, api, resposta) -> None:
    """Depois de estornar a venda: se ela foi paga na maquininha, oferece devolver o dinheiro lá também."""
    for p in (resposta or {}).get("maquininha") or []:
        if messagebox.askyesno("Maquininha", f"Esta venda teve {brl(p['valor'])} em {FORMAS[p['forma']]} na maquininha.\n\n"
                               "Devolver esse valor ao cliente agora? (Não: dá para fazer depois em Pagamentos na maquininha)", parent=mestre):
            estornar_na_maquininha(mestre, api, p["id"])


class JanelaMaquininhas(Janela):
    """Cadastro > Maquininhas: escolhe o serviço, guarda as chaves no PC do servidor e lista as maquininhas da loja."""
    AJUDA = "maquininha"
    ATALHOS_TELA = [("Ctrl + Insert", "Nova maquininha"), ("Enter / duplo clique", "Alterar"), ("F5", "Buscar no serviço")]

    def __init__(self, app):
        super().__init__(app, "Maquininhas pela internet", "920x520")
        self.dados: dict = {}
        self.barra([("💾 Salvar serviço e chaves", self.salvar, "salvar"), None, ("＋ Nova", self.nova, "nova"), ("✎ Alterar", self.alterar, "alt"), None, ("⟳ Buscar no serviço (F5)", self.buscar, "atualizar"),
                    None, ("Pagamentos…", lambda: JanelaPagamentosMaquininha(app), "lista")])
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 4))
        ttk.Label(c, text="Serviço", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.var_servico = tk.StringVar()
        self.cb = ttk.Combobox(c, textvariable=self.var_servico, state="readonly", width=24)
        self.cb.grid(row=1, column=0, sticky="w", padx=(0, 10))
        self.cb.bind("<<ComboboxSelected>>", lambda _e: self._mostrar_chaves())
        self.quadro_chaves = ttk.Frame(c, style="Plano.TFrame")
        self.quadro_chaves.grid(row=0, column=1, rowspan=2, sticky="w")
        ttk.Label(self, text="Precisa de contrato com o serviço, que é pago à parte e passa as chaves. Elas ficam só no computador do servidor. "
                  "Maquininha comum, sem esse serviço, continua como sempre: passe o cartão nela e registre a venda aqui.",
                  style="Suave.TLabel", wraplength=880, justify="left").pack(side="bottom", fill="x", padx=14, pady=(0, 10))
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(4, 6))
        self.grade = montar_grade(c, [("nome", "Nome", 260, "w", True), ("serial", "Número de série", 220, "w", True), ("ativo", "Ativa", 60, "center", False)])
        self.grade.pack(fill="both", expand=True)
        for evento in ("<Double-1>", "<Return>"):
            self.grade.bind(evento, lambda _e: self.alterar())
        self.bind("<Control-Insert>", lambda _e: (self.nova(), "break")[1])
        self.bind("<F5>", lambda _e: self.buscar())
        self.vars: dict[str, tk.StringVar] = {}
        self.carregar()

    def carregar(self) -> None:
        try:
            self.dados = self.app.api.tef()
        except ErroApi as e:
            messagebox.showerror("Maquininhas", str(e), parent=self)
            return
        self.cb["values"] = list(self.dados["integradores"].values())
        self.var_servico.set(self.dados["integradores"][self.dados["integrador"]])
        self._mostrar_chaves()
        self._listar()

    def _listar(self) -> None:
        self.grade.delete(*self.grade.get_children())
        for t in self.dados["terminais"]:
            self.grade.insert("", "end", iid=str(t["id"]), values=(t["nome"], t["serial"], "Sim" if t["ativo"] else "Não"))

    def _servico(self) -> str:
        return next((k for k, v in self.dados.get("integradores", {}).items() if v == self.var_servico.get()), "")

    def _mostrar_chaves(self) -> None:
        for w in self.quadro_chaves.winfo_children():
            w.destroy()
        self.vars = {}
        for n, ch in enumerate(self.dados.get("chaves", {}).get(self._servico(), [])):
            ttk.Label(self.quadro_chaves, text=ch["rotulo"] + (" (guardada)" if ch["preenchida"] else ""), style="CardSuave.TLabel").grid(row=0, column=n, sticky="w")
            self.vars[ch["campo"]] = tk.StringVar()
            ttk.Entry(self.quadro_chaves, textvariable=self.vars[ch["campo"]], show="•", width=26).grid(row=1, column=n, sticky="w", padx=(0, 8))

    def salvar(self) -> bool:
        try:
            self.dados = self.app.api.tef_configurar(self._servico(), {k: v.get() for k, v in self.vars.items()})
        except ErroApi as e:
            messagebox.showinfo("Maquininhas", str(e), parent=self)
            return False
        self._mostrar_chaves()
        messagebox.showinfo("Maquininhas", "Maquininha pela internet desligada." if not self.dados["integrador"] else
                            "Ligada. Na venda, o cartão passa a ser cobrado direto na maquininha.", parent=self)
        return True

    def buscar(self) -> None:
        try:
            self.dados["terminais"] = self.app.api.tef_buscar_terminais()
        except ErroApi as e:
            messagebox.showinfo("Maquininhas", str(e), parent=self)
            return
        self._listar()

    def _form(self, t: dict | None) -> bool:
        t = t or {}
        f = _Formulario(self, "Maquininha", [("nome", "Nome (ex.: Balcão)", t.get("nome", ""), None), ("serial", "Número de série", t.get("serial", ""), None),
                                             ("ativo", "Ativa", "Sim" if t.get("ativo", 1) else "Não", ["Sim", "Não"])])
        self.wait_window(f)
        if not f.resultado:
            return False
        try:
            self.app.api.tef_salvar_terminal(f.resultado["nome"], f.resultado["serial"], f.resultado["ativo"] == "Sim", t.get("id"))
        except ErroApi as e:
            messagebox.showinfo("Maquininhas", str(e), parent=self)
            return False
        self.carregar()
        return True

    def nova(self) -> bool:
        return self._form(None)

    def alterar(self) -> bool:
        sel = self.grade.selection()
        t = next((t for t in self.dados.get("terminais", []) if sel and str(t["id"]) == sel[0]), None)
        return t is not None and self._form(t)


class JanelaPagamentosMaquininha(Janela):
    """Movimentação > Pagamentos na maquininha: tudo que foi mandado para ela, com o que passou e não ficou em venda em vermelho."""
    AJUDA = "maquininha"
    ATALHOS_TELA = [("F5", "Atualizar"), ("Delete", "Estornar o marcado")]
    MOSTRAR = {"Todos": "", "Aprovados sem venda": "solto", "Aprovados": "aprovado", "Conferir na maquininha": "incerto", "Negados": "negado", "Estornados": "estornado"}

    def __init__(self, app):
        super().__init__(app, "Pagamentos na maquininha", "1320x540")
        self.linhas: list[dict] = []
        self.barra([("⟳ Atualizar (F5)", self.carregar, "atualizar"), ("? Conferir no serviço", self.conferir, "conferir"), None,
                    ("↶ Estornar (Delete)", self.estornar, "estornar")])
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 4))
        hoje = date.today()
        self.var_de, self.var_ate = tk.StringVar(value=_tela((hoje - timedelta(days=30)).isoformat())), tk.StringVar(value=_tela(hoje.isoformat()))
        self.var_mostrar = tk.StringVar(value="Todos")
        for texto, var, valores in (("De", self.var_de, None), ("até", self.var_ate, None), ("Mostrar", self.var_mostrar, list(self.MOSTRAR))):
            ttk.Label(c, text=texto, style="CardSuave.TLabel").pack(side="left", padx=(0, 4))
            w = ttk.Combobox(c, textvariable=var, values=valores, state="readonly", width=22) if valores else ttk.Entry(c, textvariable=var, width=11)
            w.pack(side="left", padx=(0, 12))
            w.bind("<<ComboboxSelected>>" if valores else "<Return>", lambda _e: self.carregar())
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.grade = montar_grade(c, [("data", "Data", 80, "center", False), ("hora", "Hora", 50, "center", False), ("terminal", "Maquininha", 120, "w", True), ("forma", "Forma", 75, "w", False),
                                      ("parc", "Parc.", 45, "center", False), ("valor", "Valor", 85, "e", False), ("sit", "Situação", 145, "w", False),
                                      ("venda", "Venda", 65, "e", False), ("bandeira", "Bandeira", 90, "w", False), ("nsu", "Comprovante", 95, "w", False),
                                      ("aut", "Autorização", 90, "w", False), ("motivo", "Motivo", 150, "w", True)])
        self.grade.tag_configure("solto", foreground="#c62828")
        self.grade.pack(fill="both", expand=True)
        self.bind("<F5>", lambda _e: self.carregar())
        self.grade.bind("<Delete>", lambda _e: self.estornar())
        self.carregar()

    def carregar(self) -> None:
        try:
            datas = [_iso(v.get()) if v.get().strip() else "" for v in (self.var_de, self.var_ate)]
        except ValueError:
            messagebox.showinfo("Pagamentos na maquininha", "Confira as datas (DD/MM/AAAA).", parent=self)
            return
        try:
            self.linhas = self.app.api.tef_pagamentos(*datas, self.MOSTRAR[self.var_mostrar.get()])
        except ErroApi as e:
            messagebox.showerror("Pagamentos na maquininha", str(e), parent=self)
            return
        self.grade.delete(*self.grade.get_children())
        for p in self.linhas:
            solto = p["situacao"] in ("aprovado", "incerto") and not p["venda_id"]
            self.grade.insert("", "end", iid=str(p["id"]), tags=("solto",) if solto else (), values=(
                _tela(p["criado_em"][:10]), p["criado_em"][11:16], p["terminal"], FORMAS[p["forma"]], p["parcelas"], brl(p["valor"]),
                SITUACOES[p["situacao"]], p["venda_id"] or "sem venda", p["bandeira"] or "", p["nsu"] or "", p["autorizacao"] or "", p["motivo"] or ""))

    def _marcado(self) -> dict | None:
        sel = self.grade.selection()
        p = next((p for p in self.linhas if sel and str(p["id"]) == sel[0]), None)
        if p is None:
            messagebox.showinfo("Pagamentos na maquininha", "Marque um pagamento na lista.", parent=self)
        return p

    def conferir(self) -> bool:
        p = self._marcado()
        if p is None:
            return False
        try:
            self.app.api.tef_pagamento(p["id"])
        except ErroApi as e:
            messagebox.showinfo("Pagamentos na maquininha", str(e), parent=self)
            return False
        self.carregar()
        return True

    def estornar(self) -> bool:
        p = self._marcado()
        if p is None or not messagebox.askyesno("Estornar", f"Devolver {brl(p['valor'])} ao cartão do cliente?", parent=self):
            return False
        feito = estornar_na_maquininha(self, self.app.api, p["id"])
        self.carregar()
        return feito
