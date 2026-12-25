"""Trabalhar com o servidor desligado: a última cópia do banco neste computador e o que foi feito nela."""
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_core.servicos import numero_visivel
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import COR, Janela, montar_grade, quadro

TITULO = "Trabalhar com o servidor desligado"
SITUACOES = {"esperando": "esperando", "recusada": "conferir"}


def _quando(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]} {iso[11:16]}" if iso else ""


def texto_do_resultado(r: dict) -> str:
    n = len(r["entraram"])
    linhas = [f"{n} {'operação feita' if n == 1 else 'operações feitas'} com o servidor desligado já {'entrou' if n == 1 else 'entraram'} nele."] if n else []
    vendas = [v for e in r["entraram"] for v in e["vendas"]]
    if vendas:
        linhas.append("Vendas: nº " + ", ".join(numero_visivel(v) for v in vendas[:20]) + ("…" if len(vendas) > 20 else ""))
    linhas += [f"• {a}" for a in r["avisos"][:10]]
    if r["recusadas"]:
        linhas.append(f"{r['recusadas']} para conferir: o servidor mudou a mesma coisa. Veja em Ferramentas > {TITULO}.")
    return "\n".join(linhas)


class JanelaCopia(Janela):
    ABRE_SEM_SERVIDOR = True
    AJUDA = "copia"
    ATALHOS_TELA = [("F5", "Atualizar a cópia agora")]

    def __init__(self, app):
        super().__init__(app, TITULO, "880x600")
        self.copia = app.copia
        self.barra([("💾 Salvar", self.salvar, "salvar"), ("⟳ Atualizar agora (F5)", self.atualizar, "atualizar"), None,
                    ("🖥 Computadores com cópia", self.ver_computadores, "computador")])
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 6))
        self.var_ativa = tk.BooleanVar(value=self.copia.ativa)
        ttk.Checkbutton(c, text="Ligar: guardar neste computador a última cópia do banco, para trabalhar com o servidor desligado",
                        variable=self.var_ativa, style="Card.TCheckbutton").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.var_minutos = tk.StringVar(value=str(self.copia.dados.get("minutos") or 5))
        ttk.Label(c, text="Atualizar a cópia a cada (minutos)", style="CardSuave.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8))
        ttk.Spinbox(c, from_=1, to=120, textvariable=self.var_minutos, width=6).grid(row=1, column=1, sticky="w")
        self.situacao = ttk.Label(self, text="", font=(app.familia, 11, "bold"), wraplength=830, justify="left")
        self.situacao.pack(anchor="w", padx=16, pady=(4, 2))
        ttk.Label(self, text="A cópia tem os dados da loja inteira e fica guardada neste computador: ligue só num computador de confiança. "
                  "O que for feito com o servidor desligado entra nele sozinho quando ele voltar.",
                  style="Suave.TLabel", wraplength=830, justify="left").pack(anchor="w", padx=16, pady=(0, 8))
        baixo = ttk.Frame(self)
        baixo.pack(side="bottom", fill="x", padx=12, pady=8)
        for texto, comando in (("Mandar assim mesmo", lambda: self.mandar(True)), ("Tentar de novo", self.mandar), ("Descartar", self.descartar)):
            ttk.Button(baixo, text=texto, command=comando).pack(side="right", padx=(8, 0))
        self.grade = montar_grade(self, [("quando", "Feita em", 100, "w", False), ("quem", "Usuário", 90, "w", False), ("oque", "O que foi feito", 250, "w", True),
                                         ("situacao", "Situação", 100, "w", False), ("motivo", "Detalhe", 290, "w", True)])
        self.grade.pack(fill="both", expand=True, padx=12)
        self.bind("<F5>", lambda _e: self.atualizar())
        self._andamento = None
        self.mostrar()
        self._acompanhar()

    def _acompanhar(self) -> None:
        if self.winfo_exists():
            n = self.copia.esperando()
            if n != self._mostradas:  # vendeu com esta tela aberta, ou entrou no servidor
                self.mostrar()
            self._situacao()
            self.after(2000, self._acompanhar)

    def _situacao(self) -> None:
        c = self.copia
        n = c.esperando()
        espera = f"\n{n} esperando para entrar no servidor." if n else ""
        if c.url:
            texto, cor = f"Você está na cópia de {c.de}. O servidor está desligado.{espera}", COR["acento_escuro"]
        elif not c.ativa:
            texto, cor = "Desligado.", ""
        elif self._andamento is not None:
            texto, cor = f"Trazendo a cópia… {self._andamento}%", COR["acento_escuro"]
        elif not c.pronta:
            texto, cor = f"Ligado. A primeira cópia ainda não chegou. {c.erro}", COR["acento_escuro"]
        else:
            texto, cor = f"Ligado. Última cópia: {c.de}.{espera}" + (f"\n{c.erro}" if c.erro else ""), COR["acento_escuro"]
        self.situacao.config(text=texto, foreground=cor)

    def mostrar(self) -> None:
        self._mostradas = self.copia.esperando()
        self.grade.delete(*self.grade.get_children())
        for o in self.copia.lista():
            self.grade.insert("", "end", iid=o["id"], values=(_quando(o["quando"]), o["login"], o["resumo"], SITUACOES[o["situacao"]], o["motivo"]))
        for i, o in enumerate(self.copia.entradas()):
            detalhe = "; ".join([*(f"venda nº {numero_visivel(v)}" for v in o["vendas"]), *o["avisos"]])
            self.grade.insert("", "end", iid=f"ok{i}", values=(_quando(o["quando"]), o["login"], o["resumo"], "entrou", detalhe))
        self._situacao()

    def salvar(self) -> bool:
        try:
            if self.app.copia.url:
                raise ErroApi("agora você está na cópia: volte ao servidor para mudar isto")
            if not self.var_ativa.get():
                if self.copia.ativa:
                    if not messagebox.askyesno(TITULO, "Desligar e apagar a cópia deste computador?\n\nOs dados do servidor não mudam.", parent=self):
                        return False
                    self.copia.desligar(self.app.api)
                self.mostrar()
                return True
            if self.app.modo == "servidor":
                raise ErroApi("este computador já é o servidor: ligue isto no outro computador (o terminal)")
            if not self.var_minutos.get().strip().isdigit() or not 1 <= int(self.var_minutos.get()) <= 120:
                raise ErroApi("a atualização é de 1 a 120 minutos")
            self.copia.ligar(self.app.api, int(self.var_minutos.get()))
        except ErroApi as e:
            messagebox.showerror(TITULO, str(e), parent=self)
            return False
        self.app.vigiar_copia()
        self.atualizar()
        return True

    def atualizar(self) -> None:
        if not self.copia.ativa:
            messagebox.showinfo(TITULO, "Marque Ligar e clique em Salvar.", parent=self)
            return
        if self._andamento is not None:
            return
        self._andamento, resultado = 0, {}

        def trazer():
            try:
                if self.copia.esperando():
                    resultado["entrou"] = self.copia.enviar()
                self.copia.atualizar(lambda p: setattr(self, "_andamento", p))
            except Exception as e:  # noqa: BLE001 - mostrado na tela
                resultado["erro"] = str(e)
            resultado["fim"] = True
        threading.Thread(target=trazer, daemon=True).start()
        self._esperar(resultado)

    def _esperar(self, resultado: dict) -> None:
        if not self.winfo_exists():
            return
        if not resultado.get("fim"):
            self._situacao()
            self.after(200, self._esperar, resultado)
            return
        self._andamento = None
        self.mostrar()
        if resultado.get("erro"):
            messagebox.showerror(TITULO, resultado["erro"], parent=self)

    def _marcada(self) -> dict | None:
        ids = self.grade.selection()
        o = next((x for x in self.copia.fila() if ids and x["id"] == ids[0]), None)
        if o is None or o["situacao"] != "recusada":
            messagebox.showinfo(TITULO, "Escolha na lista uma que esteja para conferir.", parent=self)
            return None
        return o

    def mandar(self, forcar: bool = False) -> None:
        o = self._marcada()
        if not o or forcar and not messagebox.askyesno("Mandar assim mesmo", f"{o['resumo']}\n\n{o['motivo']}\n\nVale o que foi feito aqui, por cima do "
                                                       "que está no servidor?", parent=self):
            return
        try:
            self.copia.tentar_de_novo(o["id"], forcar)
        except ErroApi as e:
            messagebox.showerror(TITULO, str(e), parent=self)
        self.mostrar()

    def descartar(self) -> None:
        o = self._marcada()
        if o and messagebox.askyesno("Descartar", f"{o['resumo']}\n\nDescartar? Vale o que está no servidor, e isto não entra nele.", parent=self):
            self.copia.descartar(o["id"])
            self.mostrar()

    def ver_computadores(self) -> tk.Toplevel | None:
        """Quais computadores têm a cópia; tirar a autorização apaga a cópia de lá na próxima ligação."""
        try:
            lista = self.app.api.copia_terminais()
        except ErroApi as e:
            messagebox.showerror(TITULO, str(e), parent=self)
            return None
        j = Janela(self.app, "Computadores com a cópia do banco", "640x320")
        ttk.Label(j, text="Perdeu ou vendeu um computador? Tire a autorização dele: a cópia não atualiza mais e é apagada se ele tentar falar com o servidor.",
                  style="Suave.TLabel", wraplength=600, justify="left").pack(anchor="w", padx=16, pady=(10, 4))
        g = j.grade = montar_grade(j, [("nome", "Computador", 180, "w", True), ("por", "Ligado por", 110, "w", False), ("copia", "Última cópia", 120, "w", False),
                                       ("recebido", "Última entrega", 120, "w", False)])
        ttk.Button(j, text="Tirar a autorização", command=lambda: self._tirar(j)).pack(side="bottom", anchor="e", padx=12, pady=8)
        g.pack(fill="both", expand=True, padx=12)
        for t in lista:
            g.insert("", "end", iid=str(t["id"]), values=(t["nome"], t["criado_por"], _quando(t["copia_em"]), _quando(t["recebido_em"])))
        return j

    def _tirar(self, j) -> None:
        if j.grade.selection() and messagebox.askyesno("Tirar a autorização", "Tirar a autorização deste computador?", parent=j):
            try:
                self.app.api.copia_cancelar(int(j.grade.selection()[0]))
                j.grade.delete(j.grade.selection()[0])
            except ErroApi as e:
                messagebox.showerror("Tirar a autorização", str(e), parent=j)
