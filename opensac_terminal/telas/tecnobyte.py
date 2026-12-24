"""Tecnobyte ao vivo: o app do celular consulta o Tecnobyte em uso e o caixa daqui soma as vendas de lá. Só leitura."""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import COR, Janela, quadro

A_CADA_MS = 3000  # enquanto a janela está aberta, mostra o andamento da cópia


class JanelaTecnobyte(Janela):
    AJUDA = "tecnobyte"
    ATALHOS_TELA = [("F5", "Atualizar agora")]

    def __init__(self, app):
        super().__init__(app, "Tecnobyte ao vivo", "820x470")
        self.barra([("💾 Salvar", self.salvar, "salvar"), ("🔌 Testar ligação", self.testar, "testar"), None,
                    ("⟳ Atualizar agora (F5)", self.atualizar, "atualizar"), ("↺ Refazer a cópia", self.refazer, "refazer")])
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 6))
        c.columnconfigure(1, weight=1)
        self.var_ativo = tk.BooleanVar()
        ttk.Checkbutton(c, text="Ligar: o app consulta o Tecnobyte e o caixa soma as vendas de lá", variable=self.var_ativo,
                        style="Card.TCheckbutton").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.vars = {k: tk.StringVar() for k in ("banco", "servidor", "porta", "minutos", "senha")}
        for linha, coluna, rotulo, campo, largura in ((1, 0, "Banco do Tecnobyte", "banco", 60), (2, 0, "Computador dele", "servidor", 24),
                                                      (2, 2, "Porta", "porta", 8), (3, 0, "Senha do banco", "senha", 24),
                                                      (3, 2, "Atualizar a cada (minutos)", "minutos", 8)):
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").grid(row=linha, column=coluna, sticky="w", padx=(0, 8), pady=4)
            e = ttk.Entry(c, textvariable=self.vars[campo], width=largura, show="•" if campo == "senha" else "")
            e.grid(row=linha, column=coluna + 1, columnspan=3 if campo == "banco" else 1, sticky="ew" if campo == "banco" else "w",
                   padx=(0, 16), pady=4)
        self.dica_senha = ttk.Label(c, text="", style="CardSuave.TLabel")
        self.dica_senha.grid(row=4, column=1, columnspan=3, sticky="w")
        self.situacao = ttk.Label(self, text="", font=(app.familia, 11, "bold"), wraplength=780, justify="left")
        self.situacao.pack(anchor="w", padx=16, pady=(4, 4))
        ttk.Label(self, text="No Tecnobyte o OpenSAC só lê: ele não grava, não altera e não apaga nada lá. O banco é o caminho do arquivo no "
                  "computador do Tecnobyte (ex.: C:\\Tecnobyte\\SAC_Plus\\dados.fdb). Senha em branco: usa a padrão do Tecnobyte.\n"
                  "Com isto ligado o app só consulta (vendas, produtos, clientes, contas e relatórios). Caixa, sangria, usuários e "
                  "configurações continuam no OpenSAC. Os programas dos computadores não mudam.",
                  style="Suave.TLabel", wraplength=780, justify="left").pack(anchor="w", padx=16, pady=(0, 10))
        self.bind("<F5>", lambda _e: self.atualizar())
        self.carregar()

    def carregar(self) -> None:
        try:
            d = self.app.api.tecnobyte()
        except ErroApi as e:
            messagebox.showerror("Tecnobyte ao vivo", str(e), parent=self)
            return
        self.var_ativo.set(d["ativo"])
        for k in ("banco", "servidor", "porta", "minutos"):
            self.vars[k].set(str(d[k]))
        if d["sugestoes"]:
            self.vars["banco"].set(d["sugestoes"][0])
        self._mostrar(d)
        self.after(A_CADA_MS, self._acompanhar)

    def _acompanhar(self) -> None:
        if not self.winfo_exists():
            return
        try:
            self._mostrar(self.app.api.tecnobyte())
        except ErroApi:
            pass
        self.after(A_CADA_MS, self._acompanhar)

    def _mostrar(self, d: dict) -> None:
        self.dica_senha.config(text="Senha própria guardada neste servidor." if d["senha_guardada"] else "")
        quando = d.get("atualizado_em")
        lido = f"Última leitura: {quando[8:10]}/{quando[5:7]} às {quando[11:16]}." if quando else ""
        if not d["ativo"]:
            texto, cor = "Desligado.", ""
        elif d.get("erro"):
            texto, cor = f"Sem ligação com o Tecnobyte: {d['erro']} {lido}", COR["vermelho"]
        elif d.get("fase") == "preparando" or not d["pronta"]:
            texto, cor = f"Preparando a primeira cópia (pode demorar; pode fechar esta janela)… {d.get('progresso') or ''}", COR["acento_escuro"]
        else:
            texto, cor = f"Ligado. {lido}", COR["acento_escuro"]
        self.situacao.config(text=texto, foreground=cor)

    def _dados(self) -> dict:
        return {"ativo": self.var_ativo.get(), **{k: v.get().strip() for k, v in self.vars.items()}}

    def salvar(self) -> bool:
        try:
            d = self.app.api.tecnobyte_salvar(self._dados())
        except ErroApi as e:
            messagebox.showerror("Tecnobyte ao vivo", str(e), parent=self)
            return False
        self.vars["senha"].set("")
        self._mostrar(d)
        return True

    def testar(self) -> dict | None:
        try:
            r = self.app.api.tecnobyte_testar(self._dados())
        except ErroApi as e:
            messagebox.showerror("Testar ligação", str(e), parent=self)
            return None
        messagebox.showinfo("Testar ligação", f"Ligação certa!\n\nProdutos: {r['produtos']}\nPessoas: {r['pessoas']}\n"
                            f"Última venda: nº {r['ultima_venda']}", parent=self)
        return r

    def atualizar(self, refazer: bool = False) -> None:
        try:
            self.app.api.tecnobyte_atualizar(refazer)
        except ErroApi as e:
            messagebox.showerror("Tecnobyte ao vivo", str(e), parent=self)

    def refazer(self) -> None:
        if messagebox.askyesno("Refazer a cópia", "Ler o banco do Tecnobyte inteiro de novo? Até terminar, o app usa a cópia de agora.", parent=self):
            self.atualizar(refazer=True)
