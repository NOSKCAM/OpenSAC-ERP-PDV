"""Lembretes: ao entrar, mostra contas vencidas ou vencendo hoje e aniversariantes do dia (como no original)."""
from datetime import date
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    COR,
    Janela,
    brl,
    ler_config,
    montar_grade,
    para_numero,
    quadro,
)

# chave da configuração local (este computador) -> rótulo na página Lembretes
OPCOES = {"lembrar_receber": "Lembrar o vencimento de contas a receber",
          "lembrar_pagar": "Lembrar o vencimento de contas a pagar",
          "lembrar_aniversarios": "Lembrar os aniversariantes do dia"}


def ativos() -> dict:
    cfg = ler_config()
    return {k: bool(cfg.get(k, True)) for k in OPCOES}


def _data(iso: str) -> str:
    partes = (iso or "").split("-")
    return "/".join(reversed(partes)) if len(partes) == 3 else (iso or "")


def tem_lembretes(dados: dict) -> bool:
    return any(dados.get(k) for k in ("receber", "pagar", "aniversarios"))


class JanelaLembretes(Janela):
    """Atualizar, Detalhes (abre a conta marcada) e Configurar (Configuração local > Lembretes)."""
    AJUDA = "lembretes"

    def __init__(self, app, dados: dict | None = None):
        super().__init__(app, "Lembretes", "760x460")
        self.dados = {"receber": [], "pagar": [], "aniversarios": []}
        self.barra([("🔄 Atualizar", self.atualizar, "atualizar"), ("ℹ Detalhes (Enter)", self.detalhes, "detalhes"),
                    ("🛠 Configurar", self.configurar, "configurar")])
        self.abas = ttk.Notebook(self)
        self.abas.pack(fill="both", expand=True, padx=12, pady=(6, 0))
        self.grades, self.paginas = {}, {}
        for chave, titulo in (("receber", "Contas a receber"), ("pagar", "Contas a pagar")):
            pagina = ttk.Frame(self.abas, style="Card.TFrame", padding=6)
            grade = montar_grade(pagina, [("nome", "Nome", 260, "w", True), ("vencimento", "Vencimento", 110, "center", False),
                                          ("atraso", "Atraso", 70, "center", False), ("sem", "Sem juro", 100, "e", False),
                                          ("com", "Com juro", 100, "e", False)])
            grade.tag_configure("hoje", foreground=COR["azul"])
            grade.tag_configure("atraso", foreground=COR["vermelho"])
            rolagem = ttk.Scrollbar(pagina, orient="vertical", command=grade.yview)
            grade.configure(yscrollcommand=rolagem.set)
            grade.pack(side="left", fill="both", expand=True)
            rolagem.pack(side="right", fill="y")
            grade.bind("<Double-1>", lambda _e: self.detalhes())
            grade.bind("<Return>", lambda _e: self.detalhes())
            self.grades[chave], self.paginas[chave] = grade, (pagina, titulo)
        pagina = ttk.Frame(self.abas, style="Card.TFrame", padding=6)
        grade = montar_grade(pagina, [("nome", "Nome", 300, "w", True), ("usual", "Nome usual", 200, "w", True),
                                      ("nascimento", "Nascimento", 110, "center", False)])
        grade.pack(fill="both", expand=True)
        self.grades["aniversarios"], self.paginas["aniversarios"] = grade, (pagina, "Aniversariantes")

        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(8, 12), before=self.abas)  # totais sempre à vista
        self.totais = {}
        for chave, rotulo in (("com", "Total com juros"), ("juro", "Total de juros"), ("sem", "Total sem juros")):
            caixa = ttk.Frame(rodape)
            caixa.pack(side="right", padx=(10, 0))
            ttk.Label(caixa, text=rotulo, style="Suave.TLabel").pack(anchor="w")
            self.totais[chave] = ttk.Label(caixa, text=brl(0), style="Caixa.TLabel", anchor="e", width=14,
                                           font=(app.familia, 10, "bold"))
            self.totais[chave].pack()
        self.abas.bind("<<NotebookTabChanged>>", lambda _e: self._somar())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<F5>", lambda _e: self.atualizar())
        if dados is None:
            self.atualizar()
        else:
            self.mostrar(dados)

    # ---------- dados ----------
    def atualizar(self) -> bool:
        a = ativos()
        try:
            dados = self.app.api.lembretes(a["lembrar_receber"], a["lembrar_pagar"], a["lembrar_aniversarios"])
        except ErroApi as e:
            messagebox.showerror("Lembretes", str(e), parent=self)
            return False
        self.mostrar(dados)
        return True

    def mostrar(self, dados: dict) -> None:
        self.dados = dados
        hoje = dados.get("data") or date.today().isoformat()
        for chave in ("receber", "pagar"):
            grade = self.grades[chave]
            grade.delete(*grade.get_children())
            for t in dados.get(chave, []):
                tag = "hoje" if t["vencimento"] >= hoje else "atraso"
                grade.insert("", "end", iid=str(t["id"]), tags=(tag,),
                             values=(t["nome"], _data(t["vencimento"]), t["dias_atraso"], brl(t["sem_juro"]).replace("R$ ", ""),
                                     brl(t["com_juro"]).replace("R$ ", "")))
        grade = self.grades["aniversarios"]
        grade.delete(*grade.get_children())
        for p in dados.get("aniversarios", []):
            grade.insert("", "end", values=(p["nome"], p.get("nome_usual") or "", _data(p.get("data_nascimento"))))
        # só aparecem as abas com o que lembrar (a de receber sempre, como no original)
        atual = self.abas.select()
        for chave, (pagina, titulo) in self.paginas.items():
            if str(pagina) in self.abas.tabs():
                self.abas.forget(pagina)
            if chave == "receber" or dados.get(chave):
                self.abas.add(pagina, text=f"  {titulo}  ")
        if atual in self.abas.tabs():
            self.abas.select(atual)
        self._somar()
        primeira = self.grades["receber"].get_children()
        if primeira and not self.grades["receber"].selection():
            self.grades["receber"].selection_set(primeira[0])
            self.grades["receber"].focus(primeira[0])

    def _aba(self) -> str:
        atual = self.abas.select()
        return next((k for k, (p, _t) in self.paginas.items() if str(p) == atual), "receber")

    def _somar(self) -> None:
        contas = self.dados.get(self._aba(), []) if self._aba() != "aniversarios" else []
        sem = round(sum(t["sem_juro"] for t in contas), 2)
        juro = round(sum(t["juro"] for t in contas), 2)
        for chave, valor in (("sem", sem), ("juro", juro), ("com", round(sem + juro, 2))):
            self.totais[chave].config(text=brl(valor).replace("R$ ", ""))

    def selecionada(self) -> dict | None:
        aba = self._aba()
        if aba == "aniversarios":
            return None
        sel = self.grades[aba].selection()
        return next((t for t in self.dados.get(aba, []) if sel and str(t["id"]) == sel[0]), None)

    # ---------- botões ----------
    def detalhes(self):
        conta = self.selecionada()
        if conta is None:
            messagebox.showinfo("Detalhes", "Marque uma conta na lista.", parent=self)
            return None
        return JanelaConta(self.app, conta, "pagar" if self._aba() == "pagar" else "receber", ao_receber=self.atualizar)

    def configurar(self):
        from opensac_terminal.telas.config_local import JanelaConfigLocal
        return JanelaConfigLocal(self.app, pagina="Lembretes")


class JanelaConta(Janela):
    """Ficha de uma conta (a receber ou a pagar): os dados em caixinhas, só leitura, e o botão de receber/pagar."""
    AJUDA = "contas"

    def __init__(self, app, conta: dict, tipo: str = "receber", ao_receber=None):
        super().__init__(app, "Contas a receber" if tipo == "receber" else "Contas a pagar", "800x480")
        self.conta, self.tipo, self.ao_receber = conta, tipo, ao_receber
        acao = "Receber" if tipo == "receber" else "Pagar"
        self.barra([(f"✔ {acao} (F2)", self.receber, "receber"), ("✕ Fechar", self.destroy, "fechar")])
        self.bind("<F2>", lambda _e: self.receber())
        self.bind("<Escape>", lambda _e: self.destroy())

        def caixa(mestre, linha, coluna, rotulo, valor, largura=12, span=1, negrito=False, ancora="w"):
            ttk.Label(mestre, text=rotulo, style="CardSuave.TLabel").grid(row=linha, column=coluna, columnspan=span,
                                                                         sticky="w", padx=(0, 10))
            ttk.Label(mestre, text=valor, style="Caixa.TLabel", width=largura, anchor=ancora,
                      font=(app.familia, 10, "bold") if negrito else None).grid(
                row=linha + 1, column=coluna, columnspan=span, sticky="ew", padx=(0, 10), pady=(0, 6))

        q, c = quadro(self)
        q.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        c.columnconfigure(2, weight=1)
        caixa(c, 0, 0, "Código", conta["id"], 9, ancora="center")
        caixa(c, 0, 1, "Cliente" if tipo == "receber" else "Fornecedor", conta["parte"], 9, ancora="center")
        caixa(c, 0, 2, " ", conta["nome"], 30, span=3, negrito=True)
        caixa(c, 2, 0, "Nome usual", conta.get("nome_usual") or conta["nome"], 30, span=5, negrito=True)
        caixa(c, 4, 0, "Origem", "Venda" if conta.get("origem_id") else "Avulsa", 9)
        caixa(c, 4, 1, "Venda", conta.get("origem_id") or "", 9, ancora="e")
        caixa(c, 4, 2, "Documento", conta.get("documento") or "", 16, span=3)
        caixa(c, 6, 0, "Parcela", conta["parcela"], 9, ancora="e")
        caixa(c, 6, 1, "Emissão", _data(conta.get("emissao")), 11, ancora="center")
        caixa(c, 6, 2, "Vencimento", _data(conta["vencimento"]), 11, ancora="center", negrito=True)
        caixa(c, 6, 3, "Valor", brl(conta["sem_juro"]), 14, ancora="e", negrito=True)
        caixa(c, 6, 4, "Juro (ao mês)", f"{conta.get('juro_mensal') or 0:.2f}%".replace(".", ","), 10, ancora="e")
        caixa(c, 8, 0, "Observações", conta.get("observacao") or "", 30, span=5)
        caixa(c, 10, 0, "Dias de atraso", conta["dias_atraso"], 9, ancora="center")
        caixa(c, 10, 1, "Juro até hoje", brl(conta["juro"]), 11, ancora="e")
        caixa(c, 10, 2, "Total a receber hoje" if tipo == "receber" else "Total a pagar hoje", brl(conta["com_juro"]),
              14, ancora="e", negrito=True)

    def receber(self) -> bool:
        """Recebe (ou paga) com os juros do dia. Valor menor: pergunta se gera conta com o restante."""
        acao = "Receber" if self.tipo == "receber" else "Pagar"
        texto = self.app.perguntar(acao, f"Valor ({brl(self.conta['com_juro'])} com os juros de hoje):")
        if not texto:
            return False
        try:
            valor = para_numero(texto)
        except ValueError:
            messagebox.showerror(acao, "Valor inválido.", parent=self)
            return False
        restante = None
        if valor < self.conta["com_juro"] - 0.005:
            sim = messagebox.askyesnocancel(acao, "O valor é menor que o total.\n\nSim: gera uma nova conta com o restante.\n"
                                           "Não: dá a diferença como desconto.", parent=self)
            if sim is None:
                return False
            restante = "restante" if sim else "desconto"
        elif valor > self.conta["com_juro"] + 0.005:
            if not messagebox.askyesno(acao, f"O valor é maior que o total ({brl(self.conta['com_juro'])}).\n\n"
                                       "A diferença será considerada como juro. Continuar?", parent=self):
                return False
            restante = "juro"
        try:
            self.app.api.receber_titulo(self.conta["id"], valor, restante)
        except ErroApi as e:
            messagebox.showerror(acao, str(e), parent=self)
            return False
        messagebox.showinfo(acao, "Registrado.", parent=self)
        if self.ao_receber:
            self.ao_receber()
        self.destroy()
        return True


def abrir_ao_entrar(app) -> "JanelaLembretes | None":
    """Chamado logo depois do login: abre a janela só se houver o que lembrar (e se o usuário pode ver contas)."""
    a = ativos()
    if not any(a.values()) or not getattr(app, "api", None):
        return None
    try:
        dados = app.api.lembretes(a["lembrar_receber"], a["lembrar_pagar"], a["lembrar_aniversarios"])
    except ErroApi:
        return None  # sem permissão de ver contas: não lembra nada
    return JanelaLembretes(app, dados) if tem_lembretes(dados) else None

