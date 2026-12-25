"""Cartões sem plano: vendas no cartão em que ninguém escolheu a bandeira. Escolhe para várias de uma vez e refaz as contas."""
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, brl, montar_grade, quadro
from opensac_terminal.telas.registro import _data_tela

NOME_FORMA = {"credito": "Crédito", "debito": "Débito"}


class JanelaCartoesSemPlano(Janela):
    AJUDA = "cartoes_sem_plano"
    ATALHOS_TELA = [("Ctrl / Shift + clique", "Escolher vários"), ("F2", "Gerar contas"), ("Esc", "Fechar")]

    def __init__(self, app, ao_mudar=lambda: None):
        super().__init__(app, "Cartões sem plano", "900x560")
        self.ao_mudar, self.linhas = ao_mudar, {}
        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(4, 12))
        self.rotulo = ttk.Label(rodape, text="", style="Suave.TLabel")
        self.rotulo.pack(side="left")
        ttk.Button(rodape, text="✕ Fechar", command=self.destroy).pack(side="right")
        self.bt_gerar = ttk.Button(rodape, text="✔ Gerar contas (F2)", style="Primario.TButton", command=self.gerar)
        self.bt_gerar.pack(side="right", padx=6)
        q, c = quadro(self, "Plano do cartão")
        q.pack(side="bottom", fill="x", padx=12, pady=4)
        ttk.Label(c, text="Bandeira", style="Card.TLabel").pack(side="left")
        self.cb_bandeira = ttk.Combobox(c, state="readonly", width=18)
        self.cb_bandeira.pack(side="left", padx=(6, 14))
        ttk.Label(c, text="Administradora", style="Card.TLabel").pack(side="left")
        self.cb_adm = ttk.Combobox(c, state="readonly", width=18)
        self.cb_adm.pack(side="left", padx=(6, 14))
        ttk.Button(c, text="Cadastrar plano…", command=self.cadastrar).pack(side="left")
        ttk.Label(self, text="Escolha juntos só pagamentos do mesmo tipo e com o mesmo número de parcelas.",
                  style="Suave.TLabel").pack(anchor="w", padx=14, pady=(8, 0))
        self.grade = montar_grade(self, [
            ("venda", "Venda", 70, "e", False), ("data", "Data", 95, "center", False), ("cliente", "Cliente", 220, "w", True),
            ("forma", "Tipo", 80, "w", False), ("parcelas", "Parcelas", 75, "center", False), ("total", "Valor", 100, "e", False),
            ("comprovante", "Comprovante", 110, "w", False)], selectmode="extended")
        self.grade.pack(fill="both", expand=True, padx=12, pady=6)
        self.grade.bind("<<TreeviewSelect>>", lambda _e: self._somar())
        self.bind("<F2>", lambda _e: self.gerar())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bandeiras, self.administradoras, self.linhas = {}, {}, {}  # sem permissão ou sem servidor: a tela fica vazia
        self.carregar()

    def carregar(self) -> None:
        try:
            linhas, planos = self.app.api.cartoes_sem_plano(), self.app.api.bandeiras()
        except ErroApi as e:
            messagebox.showerror("Cartões sem plano", str(e), parent=self)
            return
        self.bandeiras = {b["nome"]: b["id"] for b in planos["bandeiras"] if b["ativo"]}
        self.administradoras = {a["nome"]: a["id"] for a in planos["administradoras"] if a["ativo"]}
        for cb, nomes in ((self.cb_bandeira, list(self.bandeiras)), (self.cb_adm, ["", *self.administradoras])):
            escolhido = cb.get()
            cb["values"] = nomes
            cb.set(escolhido if escolhido in nomes else nomes[0] if len(nomes) == 1 else "")
        self.linhas = {str(i): l for i, l in enumerate(linhas)}
        self.grade.delete(*self.grade.get_children())
        for i, l in self.linhas.items():
            self.grade.insert("", "end", iid=i, values=(l["venda_id"], _data_tela(l["data"]), l["cliente"], NOME_FORMA[l["forma"]],
                                                        l["parcelas"], brl(l["total"]), l["comprovante"]))
        self._somar()

    def _escolhidos(self) -> list[dict]:
        return [self.linhas[i] for i in self.grade.selection()]

    def _somar(self) -> None:
        e = self._escolhidos()
        self.rotulo.config(text=f"Quantidade: {len(e)}  ·  Total: {brl(sum(l['total'] for l in e))}  ·  {len(self.linhas)} sem plano")

    def cadastrar(self):
        from opensac_terminal.telas.bandeiras import JanelaBandeiras
        j = JanelaBandeiras(self.app)
        j.bind("<Destroy>", lambda e: e.widget is j and self.winfo_exists() and self.after_idle(self.carregar), add="+")
        return j

    def gerar(self) -> bool:
        escolhidos, bandeira = self._escolhidos(), self.bandeiras.get(self.cb_bandeira.get())
        if not escolhidos or not bandeira:
            messagebox.showinfo("Cartões sem plano", "Escolha os pagamentos na lista." if not escolhidos else
                                "Escolha a bandeira. Se ela não existe, use “Cadastrar plano…”.", parent=self)
            return False
        try:
            n = self.app.api.resolver_cartoes_sem_plano([{"venda_id": l["venda_id"], "pagamento_id": l["pagamento_id"]} for l in escolhidos],
                                                        bandeira, self.administradoras.get(self.cb_adm.get()))
        except ErroApi as e:
            messagebox.showerror("Cartões sem plano", str(e), parent=self)
            return False
        self.carregar()
        self.ao_mudar()
        messagebox.showinfo("Cartões sem plano", f"Contas refeitas de {n} pagamento(s).", parent=self)
        return True
