"""Primeiros passos: as perguntas de uma vez só da loja nova. São as mesmas do app (opensac_core/primeiros_passos.py)."""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, quadro
from opensac_terminal.telas.ramo import DialogoEscolherRamo


class JanelaPrimeirosPassos(Janela):
    """Abre sozinha enquanto a loja não responder; depois fica em Ferramentas > Primeiros passos.
    Fechar no X não perde nada: na próxima entrada volta com o que já foi respondido."""
    AJUDA = "primeiros_passos"
    ATALHOS_TELA = [("Enter", "Continuar"), ("Esc", "Fechar e responder depois")]

    def __init__(self, app, ao_fechar=None):
        super().__init__(app, "Primeiros passos", "620x590")
        self.minsize(580, 560)
        self.ao_fechar, self.trocou_senha = ao_fechar, False
        self.dados = app.api.primeiros_passos()
        self.etapas = [self._empresa, self._ramo, self._uso] + ([self._senha] if self.dados["senha_de_fabrica"] else [])
        self.n, self.vars = 0, {}
        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        self.botao = ttk.Button(rodape, text="Continuar", style="Primario.TButton", command=self.continuar)
        self.botao.pack(side="right")
        ttk.Button(rodape, text="Pular esta parte", command=self.pular).pack(side="right", padx=8)
        self.botao_voltar = ttk.Button(rodape, text="Voltar", command=self.voltar)
        self.botao_voltar.pack(side="left")
        self.area = ttk.Frame(self)
        self.area.pack(fill="both", expand=True, padx=12, pady=(18, 8))
        self.bind("<Return>", lambda e: None if isinstance(e.widget, ttk.Button) else (self.continuar(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self.mostrar()

    def mostrar(self) -> None:
        for w in self.area.winfo_children():
            w.destroy()
        self.vars, self.gravar_etapa = {}, None
        self.etapas[self.n]()
        self.botao_voltar.state(["disabled" if self.n == 0 else "!disabled"])
        self.botao.config(text="Concluir" if self.n == len(self.etapas) - 1 else "Continuar")

    def _quadro(self, titulo: str, texto: str):
        q, c = quadro(self.area, f"Passo {self.n + 1} de {len(self.etapas)}: {titulo}")
        q.pack(fill="both", expand=True)
        ttk.Label(c, text=texto, style="CardSuave.TLabel", wraplength=540, justify="left").pack(anchor="w", pady=(0, 8))
        return c

    def _campo(self, c, chave: str, rotulo: str, valor: str = "", segredo: bool = False):
        ttk.Label(c, text=rotulo, style="CardSuave.TLabel").pack(anchor="w")
        self.vars[chave] = tk.StringVar(self, value=valor)
        e = ttk.Entry(c, textvariable=self.vars[chave], show="•" if segredo else "")
        e.pack(fill="x", pady=(0, 6))
        return e

    # ---------- as etapas ----------
    def _empresa(self) -> None:
        c = self._quadro("dados da loja", "Estes dados saem no pedido e no cupom. Preencha o que quiser: nada é obrigatório e dá para mudar depois.")
        campos = [self._campo(c, k, r, self.dados["valores"].get(k, "")) for k, r, _t in self.dados["empresa"]]
        campos[0].focus_set()
        self.gravar_etapa = self._gravar_vars

    def _ramo(self) -> None:
        c = self._quadro("ramo da loja", "Cada ramo já traz os campos, grupos e unidades dele (placa na oficina, tamanho na loja de roupa…). "
                         "Sem ramo, o programa fica igual ao original.")
        self.ramos = self.app.api.ramo(tudo=True)
        self.lista = tk.Listbox(c, activestyle="none", exportselection=False, height=12)
        self.lista.pack(fill="both", expand=True)
        for nome in ["Sem ramo (igual ao original)"] + [r["nome"] for r in self.ramos["ramos"]]:
            self.lista.insert("end", nome)
        atual = next((n for n, r in enumerate(self.ramos["ramos"], 1) if r["codigo"] == self.ramos["ramo"]), 0)
        self.lista.selection_set(atual)
        self.lista.activate(atual)
        self.lista.see(atual)
        self.lista.bind("<Double-1>", lambda _e: self.after_idle(self.continuar))
        self.lista.focus_set()
        self.gravar_etapa = self._gravar_ramo

    def _uso(self) -> None:
        c = self._quadro("como você quer trabalhar", "Já vem marcado do jeito mais usado. Na dúvida, deixe como está.")
        self.escolhas = {}
        for chave, rotulo, opcoes in self.dados["uso"]:
            valor = self.dados["valores"][chave]
            if opcoes:
                nomes = {t: v for v, t in opcoes}
                self.escolhas[chave] = nomes
                ttk.Label(c, text=rotulo, style="CardSuave.TLabel").pack(anchor="w")
                self.vars[chave] = tk.StringVar(self, value=next((t for t, v in nomes.items() if v == valor), ""))
                ttk.Combobox(c, textvariable=self.vars[chave], values=list(nomes), state="readonly", width=32).pack(anchor="w", pady=(0, 10))
            else:
                self.vars[chave] = tk.BooleanVar(self, value=valor == "1")
                ttk.Checkbutton(c, text=rotulo, variable=self.vars[chave]).pack(anchor="w", pady=3)
        self.botao.focus_set()
        self.gravar_etapa = self._gravar_vars

    def _senha(self) -> None:
        c = self._quadro("a sua senha", f"Hoje a senha é a de fábrica (12345), que todo mundo conhece. Anote a nova: o usuário continua sendo {self.app.usuario}.")
        self._campo(c, "nova", "Senha nova (10 letras ou mais)", segredo=True).focus_set()
        self._campo(c, "repete", "Repita a senha", segredo=True)
        self.gravar_etapa = self._gravar_senha

    # ---------- gravar ----------
    def _gravar_vars(self) -> bool:
        dados = {}
        for k, var in self.vars.items():
            v = var.get()
            dados[k] = ("1" if v else "0") if isinstance(v, bool) else self.escolhas[k][v] if k in getattr(self, "escolhas", {}) else v.strip()
        self.dados["valores"] = self.app.api.primeiros_passos_gravar(dados)["valores"]
        return True

    def _gravar_ramo(self) -> bool:
        sel = self.lista.curselection()
        n = sel[0] if sel else 0
        if n == 0:
            if self.ramos["ramo"]:
                self.app.api.ramo_escolher({"ramo": ""})
            return True
        if self.ramos["ramos"][n - 1]["codigo"] == self.ramos["ramo"]:
            return True  # voltou e deixou o mesmo: não repõe o que a pessoa desmarcou
        corpo = DialogoEscolherRamo(self, self.ramos["ramos"][n - 1]).esperar()
        if corpo is None:
            return False
        self.app.api.ramo_escolher(corpo)
        return True

    def _gravar_senha(self) -> bool:
        nova = self.vars["nova"].get()
        if nova != self.vars["repete"].get():
            messagebox.showinfo("Primeiros passos", "As duas senhas estão diferentes.", parent=self)
            return False
        self.app.api.trocar_senha("12345", nova)
        self.app.api.entrar(self.app.usuario, nova)  # trocar a senha encerra as entradas abertas
        self.trocou_senha = True
        return True

    # ---------- andar ----------
    def continuar(self) -> bool:
        if self.gravar_etapa is None:  # já terminou: clique repetido no botão
            return False
        try:
            if not self.gravar_etapa():
                return False
        except ErroApi as e:
            messagebox.showinfo("Primeiros passos", str(e), parent=self)
            return False
        return self.pular()

    def pular(self) -> bool:
        if self.n < len(self.etapas) - 1:
            self.n += 1
            self.mostrar()
            return True
        return self.concluir()

    def voltar(self) -> None:
        if self.n:
            self.n -= 1
            self.mostrar()

    def concluir(self) -> bool:
        try:
            self.app.api.primeiros_passos_gravar({}, fim=True)
            self.app.prefs = self.app.api.preferencias()  # o que foi escolhido já vale nas telas, sem entrar de novo
        except ErroApi as e:
            messagebox.showinfo("Primeiros passos", str(e), parent=self)
            return False
        self.app.mostrar_empresa()
        self.destroy()
        return True

    def destroy(self) -> None:
        continuar, self.ao_fechar = self.ao_fechar, None
        trocou = self.trocou_senha
        super().destroy()
        if continuar:
            continuar(trocou)
