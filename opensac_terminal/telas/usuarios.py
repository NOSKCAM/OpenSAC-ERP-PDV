"""Usuários e permissões: quem entra no sistema, o que cada um pode mexer e o limite de desconto."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, Rolavel, montar_grade
from opensac_terminal.telas.contas import _Dialogo

DE_LA = "\0tecnobyte:"  # linha da grade que é usuário só do Tecnobyte


class DialogoCopiarPermissoes(_Dialogo):
    """Escolhe o usuário que serve de modelo."""

    def __init__(self, pai, logins: list[str]):
        super().__init__(pai, "Copiar permissões")
        ttk.Label(self.c, text="Usar as mesmas permissões de", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.cb = ttk.Combobox(self.c, values=logins, state="readonly", width=26)
        self.cb.current(0)
        self.cb.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.cb.focus_set()

    def ok(self):
        self.resultado = self.cb.get()
        self.destroy()


class JanelaUsuarios(Janela):
    AJUDA = "usuarios"
    MENU_REGISTRO = True  # botão direito: Primeiro/Anterior/Próximo/Último, Novo, Alterar, Excluir, Atualizar

    def __init__(self, app):
        super().__init__(app, "Usuários e permissões", "1160x720")
        self.minsize(980, 600)
        self.dados: dict = {"usuarios": [], "catalogo": [], "papeis": []}
        self.atual: dict | None = None      # usuário aberto na direita (None = novo)
        self.novo_ativo = False
        self.var_login, self.var_nome, self.var_papel = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.var_desc, self.var_ativo, self.var_senha = tk.StringVar(), tk.BooleanVar(value=True), tk.StringVar()
        self.checks: dict[str, tk.BooleanVar] = {}
        self.botoes_check: list[ttk.Checkbutton] = []
        _q, self.botoes = self.barra([("＋ Novo usuário", self.novo, "novo"), ("✓ Salvar", self.salvar, "salvar"),
                                      ("✕ Cancelar", self.cancelar, "cancelar"), None,
                                      ("⧉ Copiar permissões…", self.copiar_permissoes, "copiar"),
                                      ("🔑 Nova senha", self.nova_senha, "senha"), ("🗑 Excluir", self.excluir, "excluir"),
                                      ("⟳ Atualizar", self.carregar, "atualizar")])
        corpo = ttk.PanedWindow(self, orient="horizontal")  # a divisória entre a lista e a ficha pode ser arrastada
        corpo.pack(fill="both", expand=True, padx=12, pady=6)
        esq = ttk.Frame(corpo, width=380)
        corpo.add(esq, weight=0)
        self.grade = montar_grade(esq, [("login", "Usuário", 110, "w", False), ("nome", "Nome", 150, "w", True),
                                        ("papel", "Papel", 100, "w", False), ("situacao", "Situação", 80, "w", False)])
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<<TreeviewSelect>>", lambda _e: self.escolher())
        dir_ = ttk.Frame(corpo, padding=(10, 0, 0, 0))
        corpo.add(dir_, weight=1)
        dir_.rowconfigure(2, weight=1)
        dir_.columnconfigure(0, weight=1)
        ficha = ttk.Frame(dir_)
        ficha.grid(row=0, column=0, sticky="ew")
        for col, (rotulo, var, largura) in enumerate((("Usuário (login)", self.var_login, 16), ("Nome", self.var_nome, 26))):
            celula = ttk.Frame(ficha)
            celula.grid(row=0, column=col, columnspan=1 if col == 0 else 2, sticky="ew", padx=3)
            ttk.Label(celula, text=rotulo, style="Suave.TLabel").pack(anchor="w")
            e = ttk.Entry(celula, textvariable=var, width=largura)
            e.pack(fill="x")
            if col == 0:
                self.entrada_login = e
        celula = ttk.Frame(ficha)
        celula.grid(row=1, column=0, columnspan=2, sticky="w", padx=3, pady=(6, 0))
        ttk.Label(celula, text="Papel", style="Suave.TLabel").pack(anchor="w")
        self.cb_papel = ttk.Combobox(celula, textvariable=self.var_papel, state="readonly", width=26)
        self.cb_papel.pack()
        self.cb_papel.bind("<<ComboboxSelected>>", lambda _e: self.papel_mudou())
        celula = ttk.Frame(ficha)
        celula.grid(row=1, column=2, sticky="w", padx=3, pady=(6, 0))
        ttk.Label(celula, text="Desconto máximo (%)", style="Suave.TLabel").pack(anchor="w")
        self.e_desc = ttk.Entry(celula, textvariable=self.var_desc, width=10)
        self.e_desc.pack()
        celula = ttk.Frame(ficha)
        celula.grid(row=2, column=0, columnspan=3, sticky="w", padx=3, pady=(6, 0))
        ttk.Label(celula, text="É este vendedor (já vem escolhido na venda)", style="Suave.TLabel").pack(anchor="w")
        try:
            self.vendedores = {f"{v['id']} · {v['nome']}": v["id"] for v in app.api.vendedores() if v.get("ativo", 1)}
        except ErroApi:
            self.vendedores = {}
        self.cb_vendedor = ttk.Combobox(celula, values=["(nenhum)", *self.vendedores], state="readonly", width=36)
        self.cb_vendedor.pack()
        self.cb_ativo = ttk.Checkbutton(ficha, text="Ativo", variable=self.var_ativo)
        self.cb_ativo.grid(row=0, column=3, sticky="w", padx=10, pady=(16, 0))
        ficha.columnconfigure(1, weight=1)
        self.rotulo_senha = ttk.Label(dir_, text="", style="Suave.TLabel")
        self.rotulo_senha.grid(row=1, column=0, sticky="w", pady=(6, 2))
        self.rolavel = Rolavel(dir_)
        self.rolavel.grid(row=2, column=0, sticky="nsew")
        self.aviso = ttk.Label(self, style="Suave.TLabel", anchor="w", wraplength=1000)
        self.aviso.pack(fill="x", padx=16, pady=(0, 8))
        self.carregar()

    # ---------- dados ----------
    def carregar(self):
        try:
            self.dados = self.app.api.usuarios()
        except ErroApi as e:
            self.aviso.config(text=str(e))
            return
        self.novo_ativo = False
        self.cb_papel.config(values=[p["nome"] for p in self.dados["papeis"]])
        self._montar_checks()
        self.grade.delete(*self.grade.get_children())
        for u in self.dados["usuarios"]:
            self.grade.insert("", "end", iid=u["login"], values=(u["login"], u["nome"], self._nome_papel(u["papel"]),
                                                                   "Ativo" if u["ativo"] else "Desativado"))
        for nome in self.dados.get("do_tecnobyte") or []:  # Tecnobyte ao vivo: existe lá e ainda não entra aqui
            self.grade.insert("", "end", iid=DE_LA + nome, values=(nome, nome, "Tecnobyte", "Sem acesso"))
        if self.dados["usuarios"]:
            self.grade.selection_set(self.dados["usuarios"][0]["login"])
        self.escolher()

    def _nome_papel(self, papel):
        return next((p["nome"].split(" (")[0] for p in self.dados["papeis"] if p["papel"] == papel), papel)

    def _papel_pela_tela(self):
        return next((p for p in self.dados["papeis"] if p["nome"] == self.var_papel.get()), None)

    def _montar_checks(self):
        for w in self.rolavel.corpo.winfo_children():
            w.destroy()
        self.checks.clear()
        self.botoes_check.clear()
        c = self.rolavel.corpo
        c.columnconfigure((0, 1), weight=1, uniform="a")
        self._quadros = []
        for area in self.dados["catalogo"]:
            quadro = ttk.LabelFrame(c, text=area["area"], padding=8)
            self._quadros.append(quadro)
            for item in area["itens"]:
                v = tk.BooleanVar()
                self.checks[item["permissao"]] = v
                b = ttk.Checkbutton(quadro, text=item["rotulo"], variable=v)
                b.pack(anchor="w", pady=1)
                self.botoes_check.append(b)
        self._colunas_grupos = 0
        self.rolavel.bind("<Configure>", lambda _e: self._arrumar_grupos(), add="+")
        self.after_idle(self._arrumar_grupos)

    def _arrumar_grupos(self):
        """Duas colunas de grupos quando cabem inteiras; senão uma só (nenhuma permissão fica com o texto cortado)."""
        if not getattr(self, "_quadros", None):
            return
        self.update_idletasks()
        maior = max(q.winfo_reqwidth() for q in self._quadros)
        colunas = 2 if self.rolavel.winfo_width() >= 2 * maior + 40 else 1
        if colunas == self._colunas_grupos:
            return
        self._colunas_grupos = colunas
        c = self.rolavel.corpo
        c.columnconfigure(1, weight=1 if colunas == 2 else 0, uniform="a" if colunas == 2 else "")
        for n, q in enumerate(self._quadros):
            q.grid(row=n // colunas, column=n % colunas, sticky="nsew", padx=4, pady=4)

    # ---------- mostrar ----------
    def escolher(self):
        sel = self.grade.selection()
        if self.novo_ativo:
            return
        if sel and sel[0].startswith(DE_LA):  # começa um usuário novo com o nome de lá: falta só a senha
            nome = sel[0][len(DE_LA):]
            self.novo()
            self.var_login.set("".join(nome.split()))
            self.var_nome.set(nome)
            return
        self.atual = next((u for u in self.dados["usuarios"] if sel and u["login"] == sel[0]), None)
        self._mostrar()

    def _mostrar(self):
        u = self.atual or {}
        criando = self.novo_ativo
        self.var_login.set(u.get("login", ""))
        self.var_nome.set(u.get("nome", ""))
        self.var_papel.set(next((p["nome"] for p in self.dados["papeis"] if p["papel"] == u.get("papel", "vendedor")), ""))
        self.var_desc.set("" if u.get("desconto_max") is None else f"{num_txt(u['desconto_max'])}".replace(".", ","))
        self.var_ativo.set(u.get("ativo", True))
        self.cb_vendedor.set(next((r for r, i in self.vendedores.items() if i == u.get("vendedor_id")), "(nenhum)"))
        marcadas = set(u.get("permissoes", [])) if not criando else set(self._papel_pela_tela()["permissoes"])
        for perm, v in self.checks.items():
            v.set(perm in marcadas)
        self.rotulo_senha.config(text="Senha inicial (mínimo 10 caracteres):" if criando else "")
        self._estado()

    def _estado(self):
        editavel = self.novo_ativo or self.atual is not None
        admin = (self._papel_pela_tela() or {}).get("papel") == "admin"
        self.entrada_login.state(["!disabled"] if self.novo_ativo else ["disabled"])
        for w in (self.e_desc, self.cb_ativo):
            w.state(["!disabled"] if editavel else ["disabled"])
        for cb in (self.cb_papel, self.cb_vendedor):
            cb.state(["!disabled", "readonly"] if editavel else ["disabled"])
        for b in self.botoes_check:
            b.state(["!disabled"] if editavel and not admin else ["disabled"])
        self.botoes["salvar"].state(["!disabled"] if editavel else ["disabled"])
        self.botoes["copiar"].state(["!disabled"] if editavel else ["disabled"])
        self.botoes["cancelar"].state(["!disabled"] if self.novo_ativo else ["disabled"])
        for nome in ("senha", "excluir"):
            self.botoes[nome].state(["!disabled"] if self.atual and not self.novo_ativo else ["disabled"])
        if admin:
            self.aviso.config(text="Administrador faz tudo no sistema; as permissões não se aplicam.")
        elif editavel:
            self.aviso.config(text="Marque o que a pessoa pode fazer. Ao mudar o papel, as marcas voltam ao padrão dele. "
                                   "O limite de desconto nunca passa do limite geral das Configurações. Vale no próximo login.")
        else:
            self.aviso.config(text="")

    def papel_mudou(self):
        p = self._papel_pela_tela()
        if p:
            for perm, v in self.checks.items():
                v.set(perm in set(p["permissoes"]))
        self._estado()

    # ---------- ações ----------
    def copiar_permissoes(self, de: str | None = None) -> bool:
        """Põe na tela o papel, as permissões e o desconto máximo de outro usuário; só vale depois de Salvar."""
        outros = [u["login"] for u in self.dados["usuarios"] if self.novo_ativo or u is not self.atual]
        if de is None:
            de = DialogoCopiarPermissoes(self, outros).esperar() if outros else None
        modelo = next((u for u in self.dados["usuarios"] if u["login"] == de), None)
        if modelo is None:
            return False
        self.var_papel.set(next(p["nome"] for p in self.dados["papeis"] if p["papel"] == modelo["papel"]))
        for perm, v in self.checks.items():
            v.set(perm in modelo["permissoes"])
        self.var_desc.set("" if modelo.get("desconto_max") is None else f"{num_txt(modelo['desconto_max'])}".replace(".", ","))
        self._estado()
        self.aviso.config(text=f"Permissões de {de} copiadas. Clique em Salvar para valer.")
        return True

    def novo(self):
        if not self.dados["papeis"]:  # a lista não veio (servidor fora do ar)
            self.carregar()
            if not self.dados["papeis"]:
                return
        self.novo_ativo, self.atual = True, None
        self.grade.selection_remove(*self.grade.selection())
        self.var_papel.set(next((p["nome"] for p in self.dados["papeis"] if p["papel"] == "vendedor"), ""))
        self._mostrar()
        self.entrada_login.focus_set()
        self._campo_senha(True)

    def _campo_senha(self, mostrar: bool):
        if mostrar:
            self.entrada_senha = ttk.Entry(self.rolavel.master, textvariable=self.var_senha, show="•", width=30)
            self.entrada_senha.grid(row=1, column=0, sticky="e", pady=(6, 2))
        elif hasattr(self, "entrada_senha"):
            self.entrada_senha.destroy()
            del self.entrada_senha
        self.var_senha.set("")

    def cancelar(self):
        self.novo_ativo = False
        self._campo_senha(False)
        self.escolher()

    def _extras_negadas(self, papel: dict):
        base = set(papel["permissoes"])
        marcadas = {p for p, v in self.checks.items() if v.get()}
        return sorted(marcadas - base), sorted(base - marcadas)

    def salvar(self):
        papel = self._papel_pela_tela()
        if papel is None:
            return
        extras, negadas = self._extras_negadas(papel) if papel["papel"] != "admin" else ([], [])
        dados = {"nome": self.var_nome.get().strip(), "papel": papel["papel"], "extras": extras, "negadas": negadas,
                 "desconto_max": self.var_desc.get().strip().replace(",", "."), "ativo": self.var_ativo.get(),
                 "vendedor_id": self.vendedores.get(self.cb_vendedor.get())}
        try:
            if self.novo_ativo:
                self.app.api.criar_usuario({**dados, "login": self.var_login.get().strip(), "senha": self.var_senha.get()})
                login = self.var_login.get().strip()
            else:
                login = self.atual["login"]
                self.app.api.atualizar_usuario(login, dados)
        except ErroApi as e:
            messagebox.showerror("Usuários", f"Não foi possível salvar: {e}", parent=self)
            return
        self._campo_senha(False)
        self.carregar()
        if login in self.grade.get_children():
            self.grade.selection_set(login)
            self.escolher()
        self.aviso.config(text=f"Salvo. {login} vai usar as novas permissões no próximo login.")

    def nova_senha(self):
        if not self.atual:
            return
        nova = simpledialog.askstring("Nova senha", f"Nova senha para {self.atual['login']} (mínimo 10 caracteres):",
                                      show="•", parent=self)
        if not nova:
            return
        try:
            self.app.api.senha_do_usuario(self.atual["login"], nova)
        except ErroApi as e:
            messagebox.showerror("Nova senha", str(e), parent=self)
            return
        messagebox.showinfo("Nova senha", "Senha trocada. A pessoa precisa entrar de novo.", parent=self)

    def excluir(self):
        if not self.atual:
            return
        login = self.atual["login"]
        if not messagebox.askyesno("Excluir", f"Excluir o usuário {login}?\nO histórico de ações dele continua guardado.", parent=self):
            return
        try:
            self.app.api.excluir_usuario(login)
        except ErroApi as e:
            messagebox.showerror("Excluir", str(e), parent=self)
            return
        self.carregar()
