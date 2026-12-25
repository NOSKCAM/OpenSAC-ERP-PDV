"""Tecnobyte ao vivo: o app do celular consulta o Tecnobyte em uso e o caixa daqui soma as vendas de lá.
Mão dupla (opção): o que se faz no OpenSAC é gravado no Tecnobyte, com a mesma sequência de números."""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import COR, Janela, brl, montar_grade, quadro

A_CADA_MS = 3000  # enquanto a janela está aberta, mostra o andamento da cópia


NOMES = {"vendas": "vendas e orçamentos", "produtos": "produtos", "pessoas": "pessoas", "titulos": "contas avulsas", "compras": "compras"}
SITUACOES = {"esperando": "esperando", "recolhida": "entrando", "enviada": "entrou", "recusada": "recusada"}


class JanelaTecnobyte(Janela):
    AJUDA = "tecnobyte"
    ATALHOS_TELA = [("F5", "Atualizar agora")]

    def __init__(self, app):
        super().__init__(app, "Tecnobyte ao vivo", "860x620")
        self.dados: dict = {}
        self.barra([("💾 Salvar", self.salvar, "salvar"), ("🔌 Testar ligação", self.testar, "testar"), None,
                    ("⟳ Atualizar agora (F5)", self.atualizar, "atualizar"), ("↺ Refazer a cópia", self.refazer, "refazer"),
                    None, ("🕓 Vendas esperando", self.ver_esperando, "relogio")])
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 6))
        c.columnconfigure(1, weight=1)
        self.var_ativo = tk.BooleanVar()
        ttk.Checkbutton(c, text="Ligar: o app consulta o Tecnobyte e o caixa soma as vendas de lá", variable=self.var_ativo,
                        style="Card.TCheckbutton").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.vars = {k: tk.StringVar() for k in ("banco", "servidor", "porta", "minutos", "senha")}
        for linha, coluna, rotulo, campo, largura in ((1, 0, "Banco do Tecnobyte", "banco", 60), (2, 0, "Computador dele", "servidor", 24),
                                                      (2, 2, "Porta", "porta", 8), (3, 0, "Senha do banco", "senha", 24),
                                                      (3, 2, "Conferência a cada (min.)", "minutos", 8)):
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").grid(row=linha, column=coluna, sticky="w", padx=(0, 8), pady=4)
            e = ttk.Entry(c, textvariable=self.vars[campo], width=largura, show="•" if campo == "senha" else "")
            e.grid(row=linha, column=coluna + 1, columnspan=3 if campo == "banco" else 1, sticky="ew" if campo == "banco" else "w",
                   padx=(0, 16), pady=4)
        self.dica_senha = ttk.Label(c, text="", style="CardSuave.TLabel")
        self.dica_senha.grid(row=4, column=1, columnspan=3, sticky="w")
        self.var_na_hora = tk.BooleanVar(value=True)
        ttk.Checkbutton(c, text="Trazer na hora tudo o que mudar lá (confere a cada 5 segundos; só lê quando alguém mexeu)",
                        variable=self.var_na_hora, style="Card.TCheckbutton").grid(row=6, column=0, columnspan=4, sticky="w", pady=(2, 0))
        self.var_bandeja = tk.BooleanVar()
        ttk.Checkbutton(c, text="Mostrar o ícone do servidor perto do relógio do Windows (dá para fechar o OpenSAC: a leitura continua)",
                        variable=self.var_bandeja, style="Card.TCheckbutton").grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.var_mao_dupla = tk.BooleanVar()
        ttk.Checkbutton(c, text="Mão dupla: gravar no Tecnobyte o que for feito no OpenSAC (PC e celular), com a mesma sequência de números",
                        variable=self.var_mao_dupla, style="Card.TCheckbutton").grid(row=7, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.situacao = ttk.Label(self, text="", font=(app.familia, 11, "bold"), wraplength=780, justify="left")
        self.situacao.pack(anchor="w", padx=16, pady=(4, 4))
        ttk.Label(self, text="O banco é o caminho do arquivo no computador do Tecnobyte (ex.: C:\\Tecnobyte\\SAC_Plus\\dados.fdb). Senha em "
                  "branco: usa a padrão do Tecnobyte.\n"
                  "Sem a mão dupla: o OpenSAC só lê o Tecnobyte, o app só consulta e os programas dos computadores não mudam.\n"
                  "Com a mão dupla: o OpenSAC inteiro (PC e celular) passa a usar os dados do Tecnobyte, e o que mudar em um aparece no outro. "
                  "Antes de começar, um backup dos dois é guardado.",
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
        self.var_na_hora.set(bool(d.get("na_hora", True)))
        self.var_mao_dupla.set(bool(d.get("mao_dupla")))
        self.var_bandeja.set(bool(d.get("bandeja")))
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
            texto, cor = f"Ligado{', mão dupla' if d.get('mao_dupla') else ''}. {lido}", COR["acento_escuro"]
        self.dados = d
        if n := sum(v["situacao"] != "enviada" for v in d.get("esperando", ())):
            texto += f"\nVendas esperando para entrar no Tecnobyte: {n} (veja em Vendas esperando)."
        if d.get("mao_dupla") and d.get("guardado_la"):
            texto += f"\nBackup do Tecnobyte de antes: {d['guardado_la']}"
        self.situacao.config(text=texto, foreground=cor)

    def _dados(self) -> dict:
        return {"ativo": self.var_ativo.get(), "na_hora": self.var_na_hora.get(), "bandeja": self.var_bandeja.get(),
                "mao_dupla": self.var_mao_dupla.get(),
                **{k: v.get().strip() for k, v in self.vars.items()}}

    def _confirmar_mao_dupla(self) -> bool:
        """Só na hora de ligar ou desligar: explica o que muda."""
        antes, agora = bool(self.dados.get("mao_dupla")), self.var_ativo.get() and self.var_mao_dupla.get()
        if antes == agora:
            return True
        if not agora:
            return messagebox.askyesno("Desligar a mão dupla", "O OpenSAC fica com os dados de agora e para de gravar no Tecnobyte. Daqui para a "
                                       "frente cada programa segue sozinho, com a sua própria numeração.\n\nDesligar?", parent=self)
        so_aqui = self.app.api.tecnobyte(contar=True).get("so_da_loja") or {}
        aviso = ("\n\nAtenção: isto só existe no OpenSAC e não vai para o Tecnobyte (fica no backup guardado): "
                 + ", ".join(f"{n} {NOMES[k]}" for k, n in so_aqui.items()) + ".") if so_aqui else ""
        return messagebox.askyesno("Ligar a mão dupla", "O OpenSAC passa a gravar no banco do Tecnobyte, com ele em uso, e a usar os dados e a "
                                   "numeração dele.\n\nAntes de começar, é feito um backup do Tecnobyte (na pasta do banco dele) e outro do OpenSAC. "
                                   f"A preparação pode demorar; espere terminar para vender por aqui.{aviso}\n\nLigar?", parent=self)

    def ver_esperando(self) -> tk.Toplevel:
        """Vendas feitas com o Tecnobyte desligado: as que esperam, as recusadas (com o motivo) e as que entraram há pouco."""
        j = Janela(self.app, "Vendas esperando o Tecnobyte", "760x360")
        ttk.Label(j, text="Com o computador do Tecnobyte desligado a venda fica guardada aqui e entra lá sozinha quando ele voltar. "
                  "Se o Tecnobyte recusar uma, corrija o motivo e clique em Mandar de novo.", style="Suave.TLabel", wraplength=720,
                  justify="left").pack(anchor="w", padx=16, pady=(10, 4))
        g = j.grade = montar_grade(j, [("quando", "Feita em", 130, "w", False), ("total", "Total", 90, "e", False), ("situacao", "Situação", 90, "w", False),
                                       ("numero", "Nº no Tecnobyte", 120, "w", False), ("erro", "Motivo", 280, "w", True)])
        g.pack(fill="both", expand=True, padx=12)
        for i, v in enumerate(self.dados.get("esperando", ())):
            q = v["quando"] or ""
            numero = v["numero"] - 900_000_000 if (v["numero"] or 0) > 900_000_000 else v["numero"]
            g.insert("", "end", iid=str(i), values=(f"{q[8:10]}/{q[5:7]}/{q[:4]} {q[11:16]}", brl(v["total"]), SITUACOES.get(v["situacao"], v["situacao"]),
                                                    numero or "", v["erro"] or ""))
        ttk.Button(j, text="Mandar de novo", command=lambda: (self.atualizar(), j.destroy())).pack(side="right", padx=12, pady=8)
        ttk.Button(j, text="Descartar", command=lambda: self._descartar(j)).pack(side="right", pady=8)
        return j

    def _descartar(self, j) -> None:
        marcada = j.grade.selection()
        v = self.dados["esperando"][int(marcada[0])] if marcada else None
        if not v or v["situacao"] != "recusada":
            messagebox.showinfo("Descartar", "Escolha na lista uma venda recusada.", parent=j)
        elif messagebox.askyesno("Descartar", f"Descartar a venda de {brl(v['total'])}? Ela não entra no Tecnobyte nem fica no OpenSAC.", parent=j):
            try:
                self._mostrar(self.app.api.tecnobyte_descartar(v["id"]))
                j.grade.delete(marcada[0])
            except ErroApi as e:
                messagebox.showerror("Descartar", str(e), parent=j)

    def salvar(self) -> bool:
        try:
            if not self._confirmar_mao_dupla():
                return False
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
