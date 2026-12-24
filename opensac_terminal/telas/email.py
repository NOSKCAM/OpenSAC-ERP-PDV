"""Ferramentas > Enviar e-mail: destinatários, mensagem e anexos; envia um por um, com botão Parar."""
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from opensac_terminal import email_envio
from opensac_terminal.telas.base import Janela, ler_config, montar_grade, quadro


class JanelaEmail(Janela):
    AJUDA = "email"
    ATALHOS_TELA = [("Ctrl + Enter", "Enviar"), ("Esc", "Fechar")]

    def __init__(self, app, destinatarios: list[tuple[str, str]] | None = None, assunto: str = "", texto: str = "",
                 anexos: list[str] | None = None):
        super().__init__(app, "Enviar e-mail", "860x700")
        self.anexos: list[str] = list(anexos or [])
        self.parar = False
        self.enviando = False

        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        self.rotulo = ttk.Label(rodape, text="", style="Suave.TLabel")
        self.rotulo.pack(side="left")
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        self.botao_parar = ttk.Button(rodape, text="■ Parar", command=self.pedir_parada, state="disabled")
        self.botao_parar.pack(side="right", padx=8)
        self.botao_enviar = ttk.Button(rodape, text="✉ Enviar", style="Primario.TButton", command=self.enviar)
        self.botao_enviar.pack(side="right")

        q, c = quadro(self, "Destinatários")
        q.pack(fill="both", expand=True, padx=12, pady=(18, 6))
        barra = ttk.Frame(c, style="Plano.TFrame")
        barra.pack(fill="x", pady=(0, 6))
        for rotulo, fn in (("＋ Adicionar", self.adicionar), ("－ Remover", self.remover), ("✎ Alterar", self.alterar),
                           ("☑ Todos", lambda: self.marcar(True)), ("☐ Nenhum", lambda: self.marcar(False))):
            ttk.Button(barra, text=rotulo, command=fn).pack(side="left", padx=(0, 6))
        self.grade = montar_grade(c, [("enviar", "Enviar", 60, "center", False), ("nome", "Nome", 240, "w", False),
                                      ("email", "E-mail", 280, "w", True), ("situacao", "Situação", 150, "w", False)],
                                  height=7, selectmode="extended")
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<space>", lambda _e: (self.inverter(), "break")[1])
        self.grade.bind("<Double-1>", lambda _e: self.inverter())
        self.grade.bind("<Delete>", lambda _e: self.remover())
        for nome, email in destinatarios or []:
            self._inserir(nome, email)

        q, c = quadro(self, "Mensagem")
        q.pack(fill="both", expand=True, padx=12, pady=6)
        ttk.Label(c, text="Assunto", style="CardSuave.TLabel").pack(anchor="w")
        self.var_assunto = tk.StringVar(value=assunto)
        self.e_assunto = ttk.Entry(c, textvariable=self.var_assunto)
        self.e_assunto.pack(fill="x")
        linha = ttk.Frame(c, style="Plano.TFrame")
        linha.pack(side="bottom", fill="x", pady=(6, 0))  # antes do texto: o texto encolhe, os anexos não somem
        ttk.Label(linha, text="Anexos:", style="CardSuave.TLabel").pack(side="left")
        self.rotulo_anexos = ttk.Label(linha, text="", style="Card.TLabel")
        self.rotulo_anexos.pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(linha, text="📎 Anexar…", command=self.anexar).pack(side="left", padx=(0, 6))
        ttk.Button(linha, text="Tirar anexos", command=self.tirar_anexos).pack(side="left")
        ttk.Label(c, text="Texto", style="CardSuave.TLabel").pack(anchor="w", pady=(6, 0))
        self.texto = tk.Text(c, height=5, wrap="word", relief="solid", borderwidth=1, font=(app.familia, 11))
        self.texto.pack(fill="both", expand=True)
        self.texto.insert("1.0", texto)
        self._mostrar_anexos()
        self.bind("<Control-Return>", lambda _e: (self.enviar(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(80, (self.e_assunto if self.grade.get_children() else self.grade).focus_set)

    # ---------- destinatários ----------
    def _inserir(self, nome: str, email: str, marcado: bool = True):
        self.grade.insert("", "end", values=("☑" if marcado else "☐", nome, email,
                                             "" if email_envio.endereco_valido(email) else "e-mail inválido"))

    def adicionar(self) -> bool:
        email = simpledialog.askstring("Adicionar", "E-mail do destinatário:", parent=self)
        if not email or not email.strip():
            return False
        nome = simpledialog.askstring("Adicionar", "Nome (opcional):", parent=self) or ""
        self._inserir(nome.strip(), email.strip())
        return True

    def alterar(self) -> bool:
        sel = self.grade.selection()
        if not sel:
            return False
        v = self.grade.item(sel[0], "values")
        email = simpledialog.askstring("Alterar", "E-mail do destinatário:", parent=self, initialvalue=v[2])
        if not email or not email.strip():
            return False
        self.grade.item(sel[0], values=(v[0], v[1], email.strip(),
                                        "" if email_envio.endereco_valido(email.strip()) else "e-mail inválido"))
        return True

    def remover(self):
        self.grade.delete(*self.grade.selection())

    def marcar(self, sim: bool):
        for iid in self.grade.get_children():
            v = list(self.grade.item(iid, "values"))
            v[0] = "☑" if sim else "☐"
            self.grade.item(iid, values=v)

    def inverter(self):
        for iid in self.grade.selection():
            v = list(self.grade.item(iid, "values"))
            v[0] = "☐" if v[0] == "☑" else "☑"
            self.grade.item(iid, values=v)

    def escolhidos(self) -> list[tuple[str, str]]:
        """(iid, e-mail) dos marcados, sem repetir o mesmo e-mail."""
        vistos, lista = set(), []
        for iid in self.grade.get_children():
            v = self.grade.item(iid, "values")
            if v[0] == "☑" and v[2].lower() not in vistos:
                vistos.add(v[2].lower())
                lista.append((iid, v[2]))
        return lista

    # ---------- anexos ----------
    def anexar(self):
        for arq in filedialog.askopenfilenames(parent=self, title="Anexar arquivos") or ():
            if arq not in self.anexos:
                self.anexos.append(arq)
        self._mostrar_anexos()

    def tirar_anexos(self):
        self.anexos.clear()
        self._mostrar_anexos()

    def _mostrar_anexos(self):
        self.rotulo_anexos.config(text=", ".join(Path(a).name for a in self.anexos) or "nenhum")

    # ---------- envio ----------
    def pedir_parada(self):
        self.parar = True
        self.rotulo.config(text="Parando depois da mensagem atual…")

    def enviar(self, esperar: bool = False) -> bool:
        if self.enviando:
            return False
        lista = self.escolhidos()
        if not lista:
            messagebox.showinfo("Enviar e-mail", "Marque ao menos um destinatário.", parent=self)
            return False
        invalidos = [e for _i, e in lista if not email_envio.endereco_valido(e)]
        if invalidos:
            messagebox.showwarning("Enviar e-mail", "Corrija ou desmarque os e-mails inválidos:\n" + "\n".join(invalidos[:10]), parent=self)
            return False
        assunto = self.var_assunto.get().strip()
        if not assunto and not messagebox.askyesno("Enviar e-mail", "Enviar sem assunto?", parent=self):
            return False
        texto = self.texto.get("1.0", "end-1c")
        cfg = ler_config()
        por_email = {e.lower(): iid for iid, e in lista}
        self.enviando, self.parar = True, False
        self.botao_enviar.config(state="disabled")
        self.botao_parar.config(state="normal")
        self.rotulo.config(text=f"Enviando 0 de {len(lista)}…")
        contagem = {"n": 0}

        def marcar(para, erro):  # chamado na linha de envio: passa para a tela pelo after
            contagem["n"] += 1
            n = contagem["n"]
            self.after(0, lambda: self._situacao(por_email.get(para.lower()), erro, n, len(lista)))

        resultado: dict = {}

        def trabalho():
            try:
                resultado["ok"] = email_envio.enviar(cfg, [e for _i, e in lista], assunto, texto, self.anexos,
                                                     parar=lambda: self.parar, ao_enviar=marcar)
            except email_envio.ErroEmail as e:
                resultado["erro"] = str(e)
            if not esperar:
                self.after(0, lambda: self._fim(resultado))

        if esperar:  # testes: envia sem linha separada
            trabalho()
            self._fim(resultado)
            return "ok" in resultado
        threading.Thread(target=trabalho, daemon=True).start()
        return True

    def _situacao(self, iid, erro, n, total):
        if iid and self.grade.exists(iid):
            v = list(self.grade.item(iid, "values"))
            v[3] = f"erro: {erro}"[:60] if erro else "enviado"
            if not erro:
                v[0] = "☐"  # já foi: não manda de novo se clicar Enviar outra vez
            self.grade.item(iid, values=v)
        if self.enviando:  # depois do fim, o resumo final fica
            self.rotulo.config(text=f"Enviando {n} de {total}…")

    def _fim(self, resultado: dict):
        if not self.winfo_exists():
            return
        self.enviando = False
        self.botao_enviar.config(state="normal")
        self.botao_parar.config(state="disabled")
        if "erro" in resultado:
            self.rotulo.config(text="Nada enviado.")
            messagebox.showerror("Enviar e-mail", resultado["erro"], parent=self)
            return
        enviados, falhas = resultado["ok"]
        self.rotulo.config(text=f"{enviados} enviado(s)" + (f", {len(falhas)} com erro" if falhas else "")
                           + (" — parado a pedido" if self.parar else ""))
