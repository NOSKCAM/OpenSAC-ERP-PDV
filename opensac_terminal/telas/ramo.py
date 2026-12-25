"""Ramo da loja: os campos de cada comércio (placa, tamanho, mesa…). Sem ramo escolhido, nada disto aparece nas outras telas."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.bancario import _iso, _tela
from opensac_terminal.telas.base import COR, Janela, Rolavel, montar_grade, quadro
from opensac_terminal.telas.contas import _Dialogo

ONDE = {"venda": "Na venda", "produto": "No produto", "cliente": "No cliente"}
TIPOS = {"texto": "Texto", "numero": "Número", "data": "Data", "sim_nao": "Sim ou não", "lista": "Lista para escolher"}


def ramo_da_loja(app) -> dict:
    """O que está valendo. Sem permissão, sem rede ou com o servidor antigo: como se não houvesse ramo."""
    try:
        return app.api.ramo()
    except (ErroApi, OSError):
        return {"ramo": "", "nome": "", "servicos": False, "campos": []}


def campos_de(ramo: dict, onde: str) -> list[dict]:
    return [c for c in ramo["campos"] if c["onde"] == onde and c.get("ativo", 1)]


class DialogoCampos(_Dialogo):
    """Preenche os campos do ramo. `resultado` = {id do campo: valor}; `servico` só no produto."""

    def __init__(self, pai, titulo: str, campos: list[dict], valores: dict, servico: bool | None = None):
        super().__init__(pai, titulo)
        self.campos, self.vars = campos, {}
        self.var_servico = tk.BooleanVar(self, value=bool(servico))
        linha, primeiro = 0, None
        if servico is not None:
            primeiro = ttk.Checkbutton(self.c, text="É um serviço (vende sem ter estoque)", variable=self.var_servico)
            primeiro.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            linha = 1
        for c in campos:
            valor = str(valores.get(str(c["id"]), "") or "")
            var = self.vars[c["id"]] = tk.StringVar(self, value=("Sim" if valor else "Não") if c["tipo"] == "sim_nao" else _tela(valor) if c["tipo"] == "data" and valor else valor)
            ttk.Label(self.c, text=c["nome"] + (" (dd/mm/aaaa)" if c["tipo"] == "data" else ""), style="CardSuave.TLabel").grid(row=linha, column=0, sticky="w", padx=(0, 10), pady=3)
            if c["tipo"] in ("lista", "sim_nao"):
                opcoes = ["Não", "Sim"] if c["tipo"] == "sim_nao" else [""] + c["opcoes"].split(";")
                e = ttk.Combobox(self.c, textvariable=var, values=opcoes + ([valor] if valor and c["tipo"] == "lista" and valor not in opcoes else []), state="readonly", width=32)
            else:
                e = ttk.Entry(self.c, textvariable=var, width=34)
            e.grid(row=linha, column=1, sticky="ew", pady=3)
            primeiro = primeiro or e
            linha += 1
        self.bind("<Return>", lambda _e: self.ok())
        if primeiro:
            primeiro.focus_set()

    def ok(self):
        valores = {}
        for c in self.campos:
            v = self.vars[c["id"]].get().strip()
            if c["tipo"] == "sim_nao":
                v = "1" if v == "Sim" else ""
            elif c["tipo"] == "data" and v:
                try:
                    v = _iso(v)
                except ValueError:
                    messagebox.showinfo(c["nome"], "Data inválida (use dd/mm/aaaa).", parent=self)
                    return
            valores[str(c["id"])] = v
        self.resultado = valores
        self.destroy()


def editar_campos(mestre, app, ramo: dict, onde: str, dono: int, titulo: str, servico: bool | None = None) -> bool:
    """Abre os campos de um registro já gravado e grava na hora."""
    try:
        valores = app.api.ramo_valores(onde, dono)
        d = DialogoCampos(mestre, titulo, campos_de(ramo, onde), valores, servico)
        if d.esperar() is None:
            return False
        app.api.ramo_gravar(onde, dono, d.resultado)
        if servico is not None and d.var_servico.get() != bool(servico):
            app.api.atualizar("produtos", dono, {"servico": int(d.var_servico.get())})
    except ErroApi as e:
        messagebox.showerror(titulo, str(e), parent=mestre)
        return False
    return True


class DialogoEscolherRamo(_Dialogo):
    """O que o ramo traz, tudo marcado: a pessoa tira o que não usa. `resultado` = corpo de POST /api/ramo."""

    def __init__(self, pai, ramo: dict):
        super().__init__(pai, ramo["nome"])
        self.ramo, self.marcas = ramo, []
        self.var_nome = tk.StringVar(self)
        if ramo["codigo"] == "outro":
            ttk.Label(self.c, text="Nome do ramo (floricultura, papelaria…)", style="CardSuave.TLabel").pack(anchor="w")
            e = ttk.Entry(self.c, textvariable=self.var_nome, width=40)
            e.pack(anchor="w", pady=(0, 8))
            e.focus_set()
        else:
            ttk.Label(self.c, text="Desmarque o que não usa.", style="CardSuave.TLabel").pack(anchor="w", pady=(0, 6))
            area = Rolavel(self.c)
            area.pack(fill="both", expand=True)
            area.tela.configure(width=400, height=380, background=COR["card"])
            area.corpo.configure(style="Plano.TFrame")
            grupos = [("Campos: " + t.lower(), "campos", [([c["onde"], c["nome"]], c["nome"]) for c in ramo["campos"] if c["onde"] == o]) for o, t in ONDE.items()]
            grupos += [("Grupos de produto", "grupos", [(g, g) for g in ramo["grupos"]]), ("Unidades", "unidades", [(u, u) for u in ramo["unidades"]])]
            for titulo, chave, itens in grupos:
                if itens:
                    ttk.Label(area.corpo, text=titulo, style="CardSuave.TLabel").pack(anchor="w", pady=(8, 2))
                for valor, texto in itens:
                    var = tk.BooleanVar(self, value=True)
                    self.marcas.append((chave, valor, var))
                    ttk.Checkbutton(area.corpo, text=texto, variable=var).pack(anchor="w", padx=(10, 0))

    def ok(self):
        self.resultado = {"ramo": self.ramo["codigo"], "nome": self.var_nome.get().strip(),
                          **{k: [v for ch, v, var in self.marcas if ch == k and var.get()] for k in ("campos", "grupos", "unidades")}}
        self.destroy()


class DialogoCampo(_Dialogo):
    """Campo novo ou alterado: nome, onde aparece e o que se escreve nele."""

    def __init__(self, pai, campo: dict | None):
        super().__init__(pai, campo["nome"] if campo else "Novo campo")
        self.id = campo["id"] if campo else None
        v = campo or {"onde": "venda", "tipo": "texto", "impresso": 1, "ativo": 1}
        self.var_nome, e = self.campo(0, 0, "Nome (placa, tamanho, mesa…)", v.get("nome", ""), 38)
        self.var_onde, self.var_tipo = tk.StringVar(self, value=ONDE[v["onde"]]), tk.StringVar(self, value=TIPOS[v["tipo"]])
        for n, (rotulo, var, valores) in enumerate((("Onde aparece", self.var_onde, ONDE), ("O que se escreve", self.var_tipo, TIPOS))):
            ttk.Label(self.c, text=rotulo, style="CardSuave.TLabel").grid(row=2 + 2 * n, column=0, sticky="w")
            cb = ttk.Combobox(self.c, textvariable=var, values=list(valores.values()), state="readonly", width=36)
            cb.grid(row=3 + 2 * n, column=0, sticky="ew", pady=(0, 8), padx=(0, 10))
            cb.bind("<<ComboboxSelected>>", lambda _e: self._ver())
        self.var_opcoes, self.entrada_opcoes = self.campo(6, 0, "Opções da lista, separadas por ponto e vírgula", v.get("opcoes") or "", 38)
        self.var_impresso, self.var_ativo = tk.BooleanVar(self, value=bool(v["impresso"])), tk.BooleanVar(self, value=bool(v["ativo"]))
        self.ck = ttk.Checkbutton(self.c, text="Sai impresso no pedido", variable=self.var_impresso)
        self.ck.grid(row=8, column=0, sticky="w")
        ttk.Checkbutton(self.c, text="Aparece nas telas", variable=self.var_ativo).grid(row=9, column=0, sticky="w")
        self._ver()
        e.focus_set()

    def _ver(self):
        self.entrada_opcoes.config(state="normal" if self.var_tipo.get() == TIPOS["lista"] else "disabled")
        self.ck.state(["disabled" if self.var_onde.get() == ONDE["cliente"] else "!disabled"])

    def ok(self):
        chave = {r: k for k, r in (*ONDE.items(), *TIPOS.items())}
        onde = chave[self.var_onde.get()]
        self.resultado = {"id": self.id, "nome": self.var_nome.get().strip(), "onde": onde, "tipo": chave[self.var_tipo.get()], "opcoes": self.var_opcoes.get(),
                          "impresso": self.var_impresso.get() and onde != "cliente", "ativo": self.var_ativo.get()}
        self.destroy()


class JanelaRamo(Janela):
    """Ferramentas > Ramo da loja."""
    AJUDA = "ramo"
    ATALHOS_TELA = [("Ctrl + Insert", "Novo campo"), ("Enter / duplo clique", "Alterar o campo"), ("Delete", "Excluir o campo")]

    def __init__(self, app):
        super().__init__(app, "Ramo da loja", "900x600")
        # sem permissão a leitura é recusada e a tela fica vazia: os botões continuam respondendo (o servidor explica o que falta)
        self.dados, self.abertos = {"ramo": "", "nome": "", "ramos": [], "campos": [], "pedidos": [], "unidades": []}, []
        self.barra([("＋ Novo campo", self.novo, "nova"), ("✎ Alterar", self.alterar, "alterar"), ("🗑 Excluir", self.excluir, "excluir"), None,
                    ("Novo grupo de produtos…", self.novo_grupo, "nova"), ("Nova unidade…", self.nova_unidade, "nova"), None, ("⟳ Atualizar", self.carregar, "atualizar")])
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 4))
        ttk.Label(c, text="Ramo", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.var_ramo = tk.StringVar(self)
        self.cb = ttk.Combobox(c, textvariable=self.var_ramo, state="readonly", width=38)
        self.cb.grid(row=1, column=0, padx=(0, 8))
        ttk.Button(c, text="✔ Usar este ramo…", style="Primario.TButton", command=self.escolher).grid(row=1, column=1)
        self.situacao = ttk.Label(c, style="CardSuave.TLabel")
        self.situacao.grid(row=1, column=2, sticky="w", padx=(14, 0))
        q, c = quadro(self, "O que faltou no ramo")
        q.pack(side="bottom", fill="x", padx=12, pady=(4, 12))
        ttk.Label(c, text="O que não der para adicionar aqui, conte em suas palavras. Fica anotado para mandar a quem cuida do OpenSAC.", style="CardSuave.TLabel").pack(anchor="w")
        self.lista = tk.Listbox(c, height=3, activestyle="none")
        self.lista.pack(fill="x", pady=4)
        for texto, fn in (("Pedir o que falta…", self.pedir), ("Marcar como resolvido", self.resolvido), ("Copiar os pedidos", self.copiar)):
            ttk.Button(c, text=texto, command=fn).pack(side="left", padx=(0, 6))
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=4)
        self.grade = montar_grade(c, [("onde", "Onde", 110, "w", False), ("nome", "Campo", 230, "w", True), ("tipo", "O que se escreve", 150, "w", False),
                                      ("opcoes", "Opções", 180, "w", True), ("impresso", "Impresso", 75, "center", False), ("ativo", "Nas telas", 75, "center", False)])
        self.grade.pack(fill="both", expand=True)
        for evento in ("<Double-1>", "<Return>"):
            self.grade.bind(evento, lambda _e: self.alterar())
        self.grade.bind("<Delete>", lambda _e: self.excluir())
        self.bind("<Control-Insert>", lambda _e: (self.novo(), "break")[1])
        self.carregar()

    def _fazer(self, funcao, *args) -> bool:
        try:
            funcao(*args)
        except ErroApi as e:
            messagebox.showinfo("Ramo da loja", str(e), parent=self)
            return False
        self.carregar()
        return True

    def carregar(self) -> None:
        try:
            self.dados = d = self.app.api.ramo(tudo=True)
        except ErroApi as e:
            messagebox.showerror("Ramo da loja", str(e), parent=self)
            return
        self.cb["values"] = ["Nenhum (como de fábrica)"] + [r["nome"] for r in d["ramos"]]
        self.cb.current(next((n for n, r in enumerate(d["ramos"], 1) if r["codigo"] == d["ramo"]), 0))
        self.situacao.config(text=f"Em uso: {d['nome']}" if d["ramo"] else "Nenhum ramo em uso: as telas ficam como sempre.")
        self.grade.delete(*self.grade.get_children())
        for c in d["campos"]:
            self.grade.insert("", "end", iid=str(c["id"]), values=(ONDE[c["onde"]], c["nome"], TIPOS[c["tipo"]], c["opcoes"] or "", "Sim" if c["impresso"] else "Não", "Sim" if c["ativo"] else "Não"))
        self.abertos = [p for p in d["pedidos"] if not p["feito"]]
        self.lista.delete(0, "end")
        for p in self.abertos:
            self.lista.insert("end", f"{_tela(p['quando'][:10])}  {p['texto']}")

    def escolher(self) -> bool:
        n = self.cb.current()
        if n < 0:
            return False
        if n == 0:
            return (not self.dados["ramo"] or messagebox.askyesno("Ramo da loja", "Ficar sem ramo? Os campos dele somem das telas. O que já foi preenchido "
                    "continua guardado.", parent=self)) and self._fazer(self.app.api.ramo_escolher, {"ramo": ""})
        corpo = DialogoEscolherRamo(self, self.dados["ramos"][n - 1]).esperar()
        return corpo is not None and self._fazer(self.app.api.ramo_escolher, corpo)

    def _marcado(self) -> dict | None:
        sel = self.grade.selection()
        return next((c for c in self.dados["campos"] if sel and str(c["id"]) == sel[0]), None)

    def _ficha(self, campo: dict | None) -> bool:
        corpo = DialogoCampo(self, campo).esperar()
        return corpo is not None and self._fazer(self.app.api.ramo_salvar_campo, corpo)

    def novo(self) -> bool:
        return self._ficha(None)

    def alterar(self) -> bool:
        c = self._marcado()
        return c is not None and self._ficha(c)

    def excluir(self) -> bool:
        c = self._marcado()
        return c is not None and messagebox.askyesno("Excluir", f"Excluir o campo {c['nome']}?", parent=self) and self._fazer(self.app.api.ramo_excluir_campo, c["id"])

    def novo_grupo(self) -> bool:
        nome = (simpledialog.askstring("Novo grupo", "Nome do grupo de produtos:", parent=self) or "").strip()
        return bool(nome) and self._fazer(self.app.api.classificacao_nova, "grupo", nome)

    def nova_unidade(self) -> bool:
        sigla = (simpledialog.askstring("Nova unidade", f"Unidades de hoje: {', '.join(self.dados['unidades'])}\n\nSigla da nova (até 6 letras ou números):", parent=self) or "").strip()
        return bool(sigla) and self._fazer(self.app.api.nova_unidade, sigla)

    def pedir(self) -> bool:
        texto = (simpledialog.askstring("Pedir o que falta", "O que falta para a sua loja?", parent=self) or "").strip()
        return bool(texto) and self._fazer(self.app.api.ramo_pedir, texto)

    def resolvido(self) -> bool:
        sel = self.lista.curselection()
        return bool(sel) and self._fazer(self.app.api.ramo_pedido_feito, self.abertos[sel[0]]["id"])

    def copiar(self) -> bool:
        if not self.abertos:
            return False
        self.clipboard_clear()
        self.clipboard_append(f"OpenSAC, pedidos da loja ({self.dados['nome'] or 'sem ramo'}):\n" + "\n".join("- " + p["texto"] for p in self.abertos))
        messagebox.showinfo("Ramo da loja", "Pedidos copiados. É só colar no WhatsApp ou no e-mail.", parent=self)
        return True
