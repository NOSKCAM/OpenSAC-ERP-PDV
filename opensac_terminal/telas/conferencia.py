"""Conferência de mercadoria, como no original: bipa os produtos de uma compra ou venda, fica gravada e se conclui ou estorna.
Não altera estoque nem o documento."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Janela,
    botoes_ok_cancelar,
    ligar_ficha_produto,
    montar_grade,
)


def _dia(iso: str | None) -> str:
    d = str(iso or "")
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}{d[10:16]}" if len(d) >= 10 else ""


def _qtd(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",")


class _Nova(tk.Toplevel):
    """1 - Compra ou 2 - Venda (igual ao original) e o número."""

    def __init__(self, pai):
        super().__init__(pai)
        self.title("Nova conferência")
        self.transient(pai)
        self.resizable(False, False)
        self.resultado = None
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        self.tipo = tk.StringVar(value="compra")
        for n, (chave, rotulo) in enumerate((("compra", "1 - Compra"), ("venda", "2 - Venda"))):
            ttk.Radiobutton(corpo, text=rotulo, value=chave, variable=self.tipo).grid(row=n, column=0, columnspan=2, sticky="w", pady=2)
            self.bind(f"<Alt-Key-{n + 1}>", lambda _e, c=chave: self.tipo.set(c))
        ttk.Label(corpo, text="Número").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.numero = ttk.Entry(corpo, width=14)
        self.numero.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=(8, 0))
        self.numero.bind("<Up>", lambda _e: self.tipo.set("compra"))
        self.numero.bind("<Down>", lambda _e: self.tipo.set("venda"))
        pe = ttk.Frame(corpo)
        pe.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        botoes_ok_cancelar(pe, self.ok, self.destroy)
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.numero.focus_set()

    def ok(self):
        if self.numero.get().strip().isdigit():
            self.resultado = (self.tipo.get(), int(self.numero.get()))
            self.destroy()
        else:
            self.numero.focus_set()


class _Localizar(tk.Toplevel):
    def __init__(self, tela):
        super().__init__(tela)
        self.title("Localizar conferência")
        self.transient(tela)
        self.geometry("760x380")
        self.tela = tela
        self.grade = montar_grade(self, [("id", "Código", 70, "e", False), ("data", "Emissão", 95, "center", False), ("doc", "Documento", 130, "w", False),
                                         ("situacao", "Situação", 100, "center", False), ("dif", "Diferenças", 90, "e", False), ("obs", "Observações", 220, "w", True)])
        self.grade.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        for c in tela.lista:
            doc = f"Venda {c['venda_id']}" if c["venda_id"] else f"Compra {c['compra_id']}"
            self.grade.insert("", "end", iid=str(c["id"]), values=(c["id"], _dia(c["data"]), doc, "Concluída" if c["situacao"] == "concluida" else "Aberta",
                                                                  c["diferencas"] or "", c["observacoes"]))
        pe = ttk.Frame(self, padding=(12, 0, 12, 12))
        pe.pack(fill="x")
        botoes_ok_cancelar(pe, self.ok, self.destroy)
        self.grade.bind("<Double-1>", lambda _e: self.ok())
        self.grade.bind("<Return>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        if tela.lista:
            self.grade.selection_set(str(tela.lista[0]["id"]))
            self.grade.focus(str(tela.lista[0]["id"]))
        self.grade.focus_set()

    def ok(self):
        sel = self.grade.selection()
        if sel:
            self.destroy()
            self.tela.abrir(int(sel[0]))


class JanelaConferencia(Janela):
    AJUDA = "conferencia"
    LOCALIZAR = ("localizar",)
    ATALHOS_TELA = [("Ctrl + Insert", "Nova conferência"), ("Enter", "Contar o código lido (+1)"), ("F2", "Concluir"), ("Shift + F2", "Estornar"),
                    ("Ctrl + L", "Localizar"), ("Ctrl + PgUp / PgDn", "Anterior / próxima"), ("Ctrl + Delete", "Excluir a conferência aberta")]

    def __init__(self, app):
        super().__init__(app, "Conferência de mercadoria", "1000x600")
        self.lista: list[dict] = []
        self.atual: dict | None = None
        _q, self.botoes = self.barra([
            ("＋ Nova", self.nova, "novo"), ("🗑 Excluir", self.excluir, "excluir"), None,
            ("◀ Anterior", lambda: self.andar(1), "anterior"), ("▶ Próxima", lambda: self.andar(-1), "proximo"), ("🔍 Localizar", self.localizar, "localizar"), None,
            ("✓ Concluir (F2)", self.concluir, "concluir"), ("↶ Estornar", self.estornar, "estornar"), ("⟲ Reiniciar contagem", self.reiniciar, "reiniciar")])
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12, pady=(4, 2))
        self.campos = {}
        for n, (chave, rotulo, largura) in enumerate((("id", "Código", 8), ("data", "Data emissão", 12), ("situacao", "Situação", 12),
                                                      ("fim", "Data e hora conclusão", 18), ("usuario", "Usuário", 14), ("doc", "Documento", 40))):
            ttk.Label(topo, text=rotulo, style="Suave.TLabel").grid(row=0, column=n, sticky="w", padx=(0, 8))
            self.campos[chave] = tk.StringVar()
            ttk.Entry(topo, textvariable=self.campos[chave], width=largura, state="readonly", takefocus=0).grid(row=1, column=n, sticky="ew", padx=(0, 8))
        topo.columnconfigure(5, weight=1)
        linha = ttk.Frame(self)
        linha.pack(fill="x", padx=12, pady=(6, 2))
        ttk.Label(linha, text="Código de barras (GTIN)").pack(side="left")
        self.var_cod = tk.StringVar()
        self.entrada = ttk.Entry(linha, textvariable=self.var_cod, width=22)
        self.entrada.pack(side="left", padx=(6, 10))
        self.entrada.bind("<Return>", lambda _e: self.bipar())
        self.var_qtd = tk.StringVar()
        if (getattr(app, "prefs", None) or {}).get("conferencia_quantidade") == "1":  # Configurações gerais > Produtos
            ttk.Label(linha, text="Quantidade").pack(side="left")
            self.entrada_qtd = ttk.Entry(linha, textvariable=self.var_qtd, width=9, justify="right")
            self.entrada_qtd.pack(side="left", padx=(6, 10))
            self.entrada_qtd.bind("<Return>", lambda _e: self.bipar() or self.entrada.focus_set())
        self.ultimo = ttk.Label(linha, style="Suave.TLabel")
        self.ultimo.pack(side="left", fill="x", expand=True)
        ttk.Button(linha, text="Observações…", command=self.observar).pack(side="right")
        pe = ttk.Frame(self)
        pe.pack(side="bottom", fill="x", padx=12, pady=(0, 10))
        for cor, texto in (("#2e7d32", "Conferido"), ("#c62828", "Passou")):
            tk.Label(pe, background=cor, width=2).pack(side="left")
            ttk.Label(pe, text=texto, style="Suave.TLabel").pack(side="left", padx=(4, 14))
        ttk.Label(pe, text="Sem cor: falta", style="Suave.TLabel").pack(side="left")
        self.rotulo = ttk.Label(pe, style="Suave.TLabel")
        self.rotulo.pack(side="right")
        self.arvore = montar_grade(self, [
            ("codigo", "Código", 110, "w", False), ("gtin", "GTIN", 120, "w", False), ("descricao", "Descrição", 300, "w", True), ("unidade", "Unidade", 65, "center", False),
            ("esperado", "Quantidade origem", 125, "e", False), ("lido", "Quantidade conferida", 140, "e", False)])
        self.arvore.tag_configure("ok", background="#2e7d32", foreground="#ffffff")
        self.arvore.tag_configure("sobra", background="#c62828", foreground="#ffffff")
        self.arvore.pack(fill="both", expand=True, padx=12, pady=6)
        ligar_ficha_produto(self.arvore, app)
        for tecla, acao in (("<Control-Insert>", self.nova), ("<F2>", self.concluir), ("<Shift-F2>", self.estornar), ("<Control-Delete>", self.excluir),
                            ("<Control-Prior>", lambda: self.andar(1)), ("<Control-Next>", lambda: self.andar(-1))):
            self.bind(tecla, lambda _e, a=acao: (a(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self._listar()
        self.desenhar()

    # ---------- registros ----------
    def _tentar(self, acao, *args, **kw):
        """Chama o servidor; o erro vira aviso. Devolve (deu certo, resposta)."""
        try:
            return True, acao(*args, **kw)
        except ErroApi as e:
            messagebox.showinfo("Conferência de mercadoria", str(e), parent=self)
            return False, None

    def _listar(self) -> None:
        ok, lista = self._tentar(self.app.api.conferencias)
        self.lista = lista if ok else []

    def abrir(self, numero: int) -> bool:
        ok, dados = self._tentar(self.app.api.conferencia, numero)
        if ok:
            self.atual = dados
            self.ultimo.config(text="")
            self.desenhar()
            self.entrada.focus_set()
        return ok

    def nova(self, tipo: str | None = None, numero: int | None = None) -> bool:
        if tipo is None:
            f = _Nova(self)
            self.wait_window(f)
            if not f.resultado:
                return False
            tipo, numero = f.resultado
        ok, cid = self._tentar(self.app.api.conferencia_nova, tipo, numero)
        if ok:
            self._listar()
        return ok and self.abrir(cid)

    def andar(self, passo: int) -> bool:
        ids = [c["id"] for c in self.lista]  # da mais nova para a mais antiga
        if not ids:
            return False
        n = ids.index(self.atual["id"]) + passo if self.atual and self.atual["id"] in ids else 0
        return 0 <= n < len(ids) and self.abrir(ids[n])

    def localizar(self):
        self._listar()
        return _Localizar(self)

    def _acao(self, acao: str, pergunta: str = "", confirmar: bool = True, **dados) -> bool:
        if self.atual is None:
            messagebox.showinfo("Conferência de mercadoria", "Abra ou crie uma conferência primeiro.", parent=self)
            return False
        if pergunta and confirmar and not messagebox.askyesno("Conferência de mercadoria", pergunta, parent=self):
            return False
        ok, _r = self._tentar(self.app.api.conferencia_acao, self.atual["id"], acao, **dados)
        if ok:
            self._listar()
            if acao == "excluir":
                self.atual = None
                self.desenhar()
            else:
                self.abrir(self.atual["id"])
        return ok

    def concluir(self, confirmar: bool = True) -> bool:
        return self._acao("concluir", "Concluir esta conferência de mercadoria?", confirmar)

    def estornar(self, confirmar: bool = True) -> bool:
        return self._acao("estornar", "Estornar esta conferência de mercadoria?", confirmar)

    def reiniciar(self, confirmar: bool = True) -> bool:
        return self._acao("reiniciar", "A quantidade conferida de todos os itens será zerada, deseja confirmar?", confirmar)

    def excluir(self, confirmar: bool = True) -> bool:
        return self._acao("excluir", "Excluir esta conferência?", confirmar)

    def observar(self, texto: str | None = None) -> bool:
        if self.atual is None:
            return self._acao("observar")
        if texto is None:
            texto = simpledialog.askstring("Observações", "Observações da conferência:", initialvalue=self.atual.get("observacoes") or "", parent=self)
        return texto is not None and self._acao("observar", texto=texto)

    # ---------- contagem ----------
    def bipar(self) -> bool:
        cod = self.var_cod.get().strip()
        if not cod:
            return False
        if self.atual is None:
            return self._acao("contar")
        ok, item = self._tentar(self.app.api.conferencia_acao, self.atual["id"], "contar", codigo=cod, quantidade=self.var_qtd.get().strip() or None)
        if ok:
            self.var_qtd.set("")
        self.var_cod.set("")
        self.entrada.focus_set()
        if ok:
            next(i for i in self.atual["itens"] if i["produto_id"] == item["produto_id"])["conferida"] = item["conferida"]
            self.ultimo.config(text=f"{item['codigo']}  {item['descricao']}")
            self.desenhar(item["produto_id"])
        return ok

    def desenhar(self, marcar: int | None = None) -> None:
        a = self.atual
        doc = a["documento"] if a else {}
        texto = "" if a is None else " · ".join(x for x in (f"Venda {a['venda_id']}" if a["venda_id"] else f"Compra {a['compra_id']}", _dia(doc["data"][:10]),
                                                          doc["vendedor"], doc["parte"]) if x)
        valores = {"id": a["id"], "data": _dia(a["data"]), "situacao": "CONCLUÍDA" if a["situacao"] == "concluida" else "ABERTA",
                   "fim": _dia(a["concluida_em"]), "usuario": (a["usuario"] or "") if a["concluida_em"] else "", "doc": texto} if a else {}
        for chave, var in self.campos.items():
            var.set(valores.get(chave, ""))
        aberta = bool(a) and a["situacao"] == "aberta"
        for nome, pode in (("excluir", aberta), ("concluir", aberta), ("reiniciar", aberta), ("estornar", bool(a) and not aberta)):
            self.botoes[nome].state(["!disabled"] if pode else ["disabled"])
        self.entrada.state(["!disabled"] if aberta else ["disabled"])
        self.arvore.delete(*self.arvore.get_children())
        diferentes = 0
        for i in (a["itens"] if a else []):
            dif = round(i["conferida"] - i["origem"], 4)
            diferentes += dif != 0
            self.arvore.insert("", "end", iid=str(i["produto_id"]), tags=("ok",) if dif == 0 else ("sobra",) if dif > 0 else (), values=(
                i["codigo"], i["codigo_barras"], i["descricao"], i["unidade"], _qtd(i["origem"]), _qtd(i["conferida"])))
        if marcar is not None:
            self.arvore.see(str(marcar))
        self.rotulo.config(text="Use ＋ Nova para começar." if a is None else "Tudo conferido ✔" if not diferentes else f"{diferentes} item(ns) com diferença")
