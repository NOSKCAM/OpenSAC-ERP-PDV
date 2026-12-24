"""Cadastro > Cartões e bandeiras: taxa da maquininha e prazo de cada bandeira (Visa, Master, Elo…).

Só vale quando “Taxa e prazo por bandeira” está ligado em Configurações gerais > Pagamento e Pix; desligado,
o programa continua usando a taxa e o prazo gerais de lá. Não muda o preço cobrado do cliente.
"""
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.bancario import _Formulario
from opensac_terminal.telas.base import Janela, montar_grade, quadro


def _pct(valor) -> str:
    return f"{float(valor or 0):.2f}".replace(".", ",")


class JanelaBandeiras(Janela):
    AJUDA = "bandeiras"
    ATALHOS_TELA = [("Ctrl + Insert", "Nova bandeira"), ("Enter / duplo clique", "Alterar"), ("Delete", "Excluir")]

    def __init__(self, app):
        super().__init__(app, "Cartões e bandeiras", "900x460")
        self.bandeiras: list[dict] = []
        self.barra([("＋ Nova", self.nova, "nova"), ("✎ Alterar", self.alterar, "alt"), None, ("Excluir", self.excluir, "exc"),
                    None, ("Administradoras…", self.administradoras, "adm")])
        self.aviso = ttk.Label(self, text="", style="Suave.TLabel", wraplength=860, justify="left")
        self.aviso.pack(side="bottom", fill="x", padx=14, pady=(0, 10))
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(6, 4))
        self.grade = montar_grade(c, [("nome", "Bandeira", 170, "w", True), ("taxa_debito", "Taxa débito %", 100, "e", False),
                                      ("dias_debito", "Dias débito", 85, "e", False), ("taxa_credito", "Taxa crédito %", 105, "e", False),
                                      ("dias_credito", "Dias crédito", 90, "e", False), ("vendas", "Vendas", 70, "e", False),
                                      ("ativo", "Ativa", 60, "center", False)])
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<Double-1>", lambda _e: self.alterar())
        self.grade.bind("<Return>", lambda _e: self.alterar())
        self.grade.bind("<Delete>", lambda _e: self.excluir())
        self.bind("<Control-Insert>", lambda _e: (self.nova(), "break")[1])
        self.carregar()

    def administradoras(self):
        return JanelaAdministradoras(self.app)

    def carregar(self):
        self.grade.delete(*self.grade.get_children())
        try:
            resp = self.app.api.bandeiras()
        except ErroApi as e:
            messagebox.showerror("Cartões e bandeiras", str(e), parent=self)
            return
        self.bandeiras = resp["bandeiras"]
        for b in self.bandeiras:
            self.grade.insert("", "end", iid=str(b["id"]), values=(
                b["nome"], _pct(b["taxa_debito"]), b["dias_debito"], _pct(b["taxa_credito"]), b["dias_credito"], b["vendas"],
                "Sim" if b["ativo"] else "Não"))
        self.aviso.config(text="Ligado: a taxa e o prazo da bandeira escolhida na venda valem nos Cartões e Pix."
                          if resp["por_bandeira"] else
                          "Desligado: vale a taxa geral. Para usar estas, marque “Taxa e prazo por bandeira” em "
                          "Configurações gerais > Pagamento e Pix.")

    def _form(self, b: dict | None, respostas: dict | None = None) -> bool:
        if respostas is None:
            b = b or {}
            f = _Formulario(self, "Bandeira", [
                ("nome", "Bandeira (ex.: Visa)", b.get("nome", ""), None),
                ("taxa_debito", "Taxa no débito (%)", _pct(b.get("taxa_debito")), None),
                ("dias_debito", "Dias até cair o débito", str(b.get("dias_debito", 1 if not b else 0)), None),
                ("taxa_credito", "Taxa no crédito (%)", _pct(b.get("taxa_credito")), None),
                ("dias_credito", "Dias até cair o crédito", str(b.get("dias_credito", 30 if not b else 0)), None),
                ("ativo", "Ativa", "Sim" if b.get("ativo", 1) else "Não", ["Sim", "Não"])])
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return False
        dados = {**respostas, "ativo": 1 if respostas.get("ativo", "Sim") == "Sim" else 0}
        if b and b.get("id"):
            dados["id"] = b["id"]
        try:
            self.app.api.salvar_bandeira(dados)
        except ErroApi as e:
            messagebox.showinfo("Bandeira", str(e), parent=self)
            return False
        self.carregar()
        return True

    def _escolhida(self) -> dict | None:
        sel = self.grade.selection()
        return next((b for b in self.bandeiras if str(b["id"]) == sel[0]), None) if sel else None

    def nova(self, respostas: dict | None = None) -> bool:
        return self._form(None, respostas)

    def alterar(self, respostas: dict | None = None) -> bool:
        b = self._escolhida()
        return b is not None and self._form(b, respostas)

    def excluir(self, confirmar: bool = True) -> bool:
        b = self._escolhida()
        if b is None or (confirmar and not messagebox.askyesno("Excluir", f"Excluir a bandeira {b['nome']}?", parent=self)):
            return False
        try:
            self.app.api.excluir_bandeira(b["id"])
        except ErroApi as e:
            messagebox.showinfo("Excluir", str(e), parent=self)
            return False
        self.carregar()
        return True


class JanelaAdministradoras(Janela):
    """Quem opera a maquininha (Cielo, Stone, PagSeguro…). É a primeira pergunta do pagamento via cartão, como no original."""
    AJUDA = "bandeiras"
    ATALHOS_TELA = [("Ctrl + Insert", "Nova administradora"), ("Enter / duplo clique", "Alterar"), ("Delete", "Excluir")]

    def __init__(self, app):
        super().__init__(app, "Administradoras de cartões", "620x380")
        self.registros: list[dict] = []
        self.barra([("＋ Nova", self.nova, "nova"), ("✎ Alterar", self.alterar, "alt"), None, ("Excluir", self.excluir, "exc")])
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        self.grade = montar_grade(c, [("nome", "Administradora", 300, "w", True), ("vendas", "Vendas", 80, "e", False),
                                      ("ativo", "Ativa", 70, "center", False)])
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<Double-1>", lambda _e: self.alterar())
        self.grade.bind("<Return>", lambda _e: self.alterar())
        self.grade.bind("<Delete>", lambda _e: self.excluir())
        self.bind("<Control-Insert>", lambda _e: (self.nova(), "break")[1])
        self.carregar()

    def carregar(self):
        self.grade.delete(*self.grade.get_children())
        try:
            self.registros = self.app.api.bandeiras()["administradoras"]
        except ErroApi as e:
            messagebox.showerror("Administradoras de cartões", str(e), parent=self)
            return
        for a in self.registros:
            self.grade.insert("", "end", iid=str(a["id"]), values=(a["nome"], a["vendas"], "Sim" if a["ativo"] else "Não"))

    def _form(self, a: dict, respostas: dict | None) -> bool:
        if respostas is None:
            f = _Formulario(self, "Administradora", [("nome", "Nome (ex.: Cielo, Stone)", a.get("nome", ""), None),
                                                     ("ativo", "Ativa", "Sim" if a.get("ativo", 1) else "Não", ["Sim", "Não"])])
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return False
        try:
            self.app.api.salvar_administradora({**({"id": a["id"]} if a else {}), "nome": respostas.get("nome", ""),
                                                "ativo": 1 if respostas.get("ativo", "Sim") == "Sim" else 0})
        except ErroApi as e:
            messagebox.showinfo("Administradora", str(e), parent=self)
            return False
        self.carregar()
        return True

    def _escolhida(self) -> dict | None:
        sel = self.grade.selection()
        return next((a for a in self.registros if str(a["id"]) == sel[0]), None) if sel else None

    def nova(self, respostas: dict | None = None) -> bool:
        return self._form({}, respostas)

    def alterar(self, respostas: dict | None = None) -> bool:
        a = self._escolhida()
        return a is not None and self._form(a, respostas)

    def excluir(self, confirmar: bool = True) -> bool:
        a = self._escolhida()
        if a is None or (confirmar and not messagebox.askyesno("Excluir", f"Excluir a administradora {a['nome']}?", parent=self)):
            return False
        try:
            self.app.api.excluir_administradora(a["id"])
        except ErroApi as e:
            messagebox.showinfo("Excluir", str(e), parent=self)
            return False
        self.carregar()
        return True
