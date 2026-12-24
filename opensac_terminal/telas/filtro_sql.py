"""Janela Filtro SQL (Ferramentas > Filtro SQL, só administrador): a condição vai para o servidor, que só lê."""
import tkinter as tk
from tkinter import ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import COR, Janela, emoldurar, montar_grade

EXEMPLOS = {"produtos": "estoque < estoque_minimo   ·   preco > 100 AND grupo = 'CASA'",
            "pessoas": "uf = 'PE' AND cliente = 1   ·   data_nascimento LIKE '%-12-%'"}


class DialogoFiltroSql(tk.Toplevel):
    """A janela do cadastro precisa ter `ids_sql`, `filtrar()` e `pos`; Ok aplica, Tirar volta tudo."""

    def __init__(self, janela, tela: str):
        super().__init__(janela)
        self.janela, self.tela = janela, tela
        self.title("Filtro SQL")
        self.transient(janela)
        self.configure(background=COR["fundo"])
        emoldurar(self)
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Mostrar só os registros em que (condição SQL, só leitura):").pack(anchor="w")
        self.texto = tk.Text(corpo, width=64, height=5, wrap="word", font=("TkFixedFont", 10))
        self.texto.pack(fill="both", expand=True, pady=6)
        self.texto.insert("1.0", getattr(janela, "expressao_sql", "") or "")
        ttk.Label(corpo, text=f"Exemplos: {EXEMPLOS.get(tela, '')}", style="Suave.TLabel").pack(anchor="w")
        self.aviso = ttk.Label(corpo, text="", foreground=COR.get("erro", "#b42318"), wraplength=520)
        self.aviso.pack(anchor="w", pady=(6, 0))
        botoes = ttk.Frame(corpo)
        botoes.pack(fill="x", pady=(8, 0))
        ttk.Button(botoes, text="✕ Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(botoes, text="Tirar o filtro", command=self.tirar).pack(side="right", padx=6)
        ttk.Button(botoes, text="✔ Ok", style="Primario.TButton", command=self.ok).pack(side="right")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Control-Return>", lambda _e: self.ok())
        self.after(60, self.texto.focus_set)

    def ok(self) -> bool:
        expressao = self.texto.get("1.0", "end").strip()
        try:
            ids = self.janela.app.api.filtro_sql(self.tela, expressao)
        except ErroApi as e:
            self.aviso.config(text=str(e))
            return False
        self.janela.ids_sql, self.janela.expressao_sql = set(ids), expressao
        self.janela.pos = 0
        self.janela.filtrar()
        self.destroy()
        return True

    def tirar(self):
        self.janela.ids_sql, self.janela.expressao_sql = None, ""
        self.janela.filtrar()
        self.destroy()


class JanelaConsultaSql(Janela):
    """Ferramentas > Consulta SQL (só administrador): cada :nome do SQL vira um campo para digitar; só lê."""
    AJUDA = "consulta_sql"
    ATALHOS_TELA = [("F5 / Ctrl+Enter", "Executar a consulta"), ("Esc", "Fechar")]
    EXEMPLO = "SELECT codigo, descricao, estoque FROM produtos\nWHERE estoque > :minimo\nORDER BY descricao"
    POR_VEZ = 1000

    def __init__(self, app):
        super().__init__(app, "Consulta SQL", "980x620")
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12, pady=(22, 4))
        self.texto = tk.Text(topo, width=70, height=7, wrap="word", font=("TkFixedFont", 10))
        self.texto.pack(side="left", fill="both", expand=True)
        self.texto.insert("1.0", self.EXEMPLO)
        self.quadro_param = ttk.LabelFrame(topo, text="Parâmetros", padding=6)
        self.quadro_param.pack(side="left", fill="y", padx=(8, 0))
        self.vars: dict[str, tk.StringVar] = {}
        barra = ttk.Frame(self)
        barra.pack(fill="x", padx=12, pady=4)
        ttk.Button(barra, text="▶ Executar (F5)", style="Primario.TButton", command=self.executar).pack(side="left")
        self.bt_mais = ttk.Button(barra, text="Mais linhas", command=lambda: self.executar(mais=True), state="disabled")
        self.bt_mais.pack(side="left", padx=6)
        self.aviso = ttk.Label(barra, text="Só leitura: nada é alterado por aqui.", style="Suave.TLabel")
        self.aviso.pack(side="left", padx=8)
        self.quadro_grade = ttk.Frame(self)
        self.quadro_grade.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        self.grade, self.limite = None, self.POR_VEZ
        self.texto.bind("<KeyRelease>", lambda _e: self.atualizar_parametros())
        for tecla in ("<F5>", "<Control-Return>"):
            self.bind(tecla, lambda _e: (self.executar(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self.atualizar_parametros()
        self.after(60, self.texto.focus_set)

    def atualizar_parametros(self):
        """Gera um campo para cada :parâmetro do SQL (guarda o que já foi digitado)."""
        from opensac_core.consulta_sql import parametros
        nomes = parametros(self.texto.get("1.0", "end"))
        if nomes == list(self.vars):
            return
        antigos = {k: v.get() for k, v in self.vars.items()}
        for w in self.quadro_param.winfo_children():
            w.destroy()
        self.vars = {}
        for n, nome in enumerate(nomes):
            ttk.Label(self.quadro_param, text=nome).grid(row=n, column=0, sticky="w", padx=(0, 6), pady=2)
            self.vars[nome] = tk.StringVar(value=antigos.get(nome, ""))
            ttk.Entry(self.quadro_param, textvariable=self.vars[nome], width=18).grid(row=n, column=1, pady=2)
        if not nomes:
            ttk.Label(self.quadro_param, text="Use :nome no SQL\npara pedir um valor.", style="Suave.TLabel").grid(row=0, column=0)

    def _valores(self) -> dict:
        """Número vira número (aceita vírgula); o resto vai como texto."""
        r = {}
        for nome, var in self.vars.items():
            texto = var.get().strip()
            try:
                r[nome] = float(texto.replace(",", ".")) if texto else texto
                if r[nome] == int(r[nome]) and "," not in texto and "." not in texto:
                    r[nome] = int(r[nome])
            except (ValueError, OverflowError):
                r[nome] = texto
        return r

    def executar(self, mais: bool = False):
        self.atualizar_parametros()
        self.limite = self.limite + self.POR_VEZ if mais else self.POR_VEZ
        try:
            r = self.app.api.consulta_sql(self.texto.get("1.0", "end"), self._valores(), self.limite)
        except ErroApi as e:
            self.aviso.config(text=str(e))
            return None
        if self.grade is not None:
            self.grade.destroy()
        cols = [(f"c{i}", nome, 120, "w", True) for i, nome in enumerate(r["colunas"])]
        self.grade = montar_grade(self.quadro_grade, cols)
        self.grade.pack(fill="both", expand=True)
        for linha in r["linhas"]:
            self.grade.insert("", "end", values=["" if v is None else v for v in linha])
        self.bt_mais.config(state="normal" if r["tem_mais"] else "disabled")
        self.aviso.config(text=f"{len(r['linhas'])} linha(s)" + (" — há mais: clique em Mais linhas" if r["tem_mais"] else ""))
        return r
