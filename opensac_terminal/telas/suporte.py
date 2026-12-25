"""Suporte técnico: ferramentas do Windows, informações do computador e testes de rede (para quem instala e dá manutenção)."""
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.parse import urlparse

from opensac_terminal import suporte as S
from opensac_terminal.telas.base import Grade, Janela


class JanelaSuporte(Janela):
    ABRE_SEM_SERVIDOR = True
    AJUDA = "suporte"

    def __init__(self, app):
        super().__init__(app, "Suporte técnico", "820x560")
        self.minsize(700, 460)
        ttk.Button(self, text="📖 Manual do OpenSAC", command=self._manual).pack(anchor="w", padx=12, pady=(24, 0))
        abas = ttk.Notebook(self)
        abas.pack(fill="both", expand=True, padx=12, pady=(8, 12))
        self._ferramentas(abas)
        self._informacoes(abas)
        self._rede(abas)

    def _manual(self):
        from opensac_terminal.manual import abrir_manual
        return abrir_manual()

    def _ferramentas(self, abas):
        f = ttk.Frame(abas, padding=12)
        abas.add(f, text="Ferramentas")
        ttk.Label(f, text="Atalhos para as ferramentas do Windows mais usadas em manutenção.", style="Suave.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        for n, (rotulo, cmd) in enumerate(S.FERRAMENTAS):
            ttk.Button(f, text=rotulo, command=lambda c=cmd: self._abrir(c)).grid(row=1 + n // 3, column=n % 3, sticky="ew", padx=3, pady=3)
        for c in range(3):
            f.columnconfigure(c, weight=1, uniform="b")

    def _abrir(self, comando: str):
        if not S.abrir_ferramenta(comando):
            messagebox.showinfo("Suporte", "Esta ferramenta é do Windows e só abre nele.", parent=self)

    def _informacoes(self, abas):
        f = ttk.Frame(abas, padding=8)
        abas.add(f, text="Informações")
        ttk.Button(f, text="⟳ Atualizar", command=self._preencher).pack(anchor="w", pady=(0, 6))
        self.grade = Grade(f, columns=("nome", "valor"), show="headings", selectmode="browse")
        self.grade.heading("nome", text="Nome", anchor="w")
        self.grade.heading("valor", text="Valor", anchor="w")
        self.grade.column("nome", width=220, anchor="w", stretch=False)
        self.grade.column("valor", width=400, anchor="w", stretch=True)
        self.grade.pack(fill="both", expand=True)
        self._preencher()

    def _preencher(self):
        self.grade.delete(*self.grade.get_children())
        for nome, valor in S.informacoes(f"{self.winfo_screenwidth()} x {self.winfo_screenheight()}"):
            self.grade.insert("", "end", values=(nome, valor))

    def _rede(self, abas):
        f = ttk.Frame(abas, padding=12)
        abas.add(f, text="Rede")
        servidor = urlparse(self.app.api.base_url) if self.app.api else None
        self.var_host = tk.StringVar(value=servidor.hostname if servidor and servidor.hostname else "127.0.0.1")
        self.var_porta = tk.StringVar(value=str(servidor.port) if servidor and servidor.port else "8080")
        linha = ttk.Frame(f)
        linha.pack(fill="x")
        ttk.Label(linha, text="Endereço (IP ou nome)").grid(row=0, column=0, sticky="w")
        ttk.Label(linha, text="Porta").grid(row=0, column=1, sticky="w", padx=(8, 0))
        ttk.Entry(linha, textvariable=self.var_host, width=28).grid(row=1, column=0, sticky="w")
        ttk.Entry(linha, textvariable=self.var_porta, width=7).grid(row=1, column=1, sticky="w", padx=(8, 0))
        ttk.Button(linha, text="Ping", command=self.fazer_ping).grid(row=1, column=2, padx=(12, 3))
        ttk.Button(linha, text="Ping na porta", command=self.fazer_ping_porta).grid(row=1, column=3, padx=3)
        ttk.Label(f, text=f"O IP deste computador é {S.ip_local()}. Para testar o servidor do OpenSAC, use o IP dele e a porta 8080.",
                  style="Suave.TLabel", wraplength=700).pack(anchor="w", pady=8)
        self.saida = tk.Text(f, height=16, state="disabled", relief="solid", borderwidth=1)
        self.saida.pack(fill="both", expand=True)

    def _escrever(self, linhas: list[str]):
        if not self.winfo_exists():
            return
        self.saida.config(state="normal")
        self.saida.insert("end", "\n".join(linhas) + "\n\n")
        self.saida.see("end")
        self.saida.config(state="disabled")

    def fazer_ping(self):
        self._escrever([f"Ping em {self.var_host.get().strip()}…"])
        host = self.var_host.get().strip()
        threading.Thread(target=lambda: self._depois(S.ping(host)), daemon=True).start()

    def fazer_ping_porta(self):
        host, porta = self.var_host.get().strip(), self.var_porta.get().strip()
        self._escrever([f"Testando a porta {porta} de {host}…"])
        threading.Thread(target=lambda: self._depois([S.ping_porta(host, porta)]), daemon=True).start()

    def _depois(self, linhas: list[str]):
        try:
            self.after(0, lambda: self._escrever(linhas))
        except (tk.TclError, RuntimeError):
            pass  # janela fechada antes do resultado
