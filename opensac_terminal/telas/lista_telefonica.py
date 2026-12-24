"""Lista telefônica (manual): telefones de clientes, fornecedores, vendedores, transportadores e avulsos.

Parte do nome (ou do número) + Enter ou Pesquisar lista os telefones; o botão Cadastro abre o cadastro de pessoas
para incluir, alterar ou excluir telefones avulsos (pessoa sem nenhum papel marcado, como no original)."""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.busca import _sem_acento
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, lembrar_campos, montar_grade

MOSTRAR = 300  # nunca desenha milhares de linhas


class JanelaListaTelefonica(Janela):
    AJUDA = "lista_telefonica"
    ATALHOS_TELA = [("Enter", "Pesquisar"), ("F2", "Cadastro (telefones avulsos)"), ("Esc", "Fechar")]

    def __init__(self, app):
        super().__init__(app, "Lista telefônica", "860x540")
        self.todos: list[dict] = []
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12, pady=(22, 6))
        ttk.Label(topo, text="Nome (ou parte) ou número").pack(side="left")
        self.var = tk.StringVar()
        self.entrada = ttk.Entry(topo, textvariable=self.var, width=30)
        self.entrada.pack(side="left", padx=6)
        ttk.Button(topo, text="🔍 Pesquisar", style="Primario.TButton", command=self.desenhar).pack(side="left")
        ttk.Button(topo, text="Cadastro…", command=self.cadastro).pack(side="left", padx=6)
        self.arvore = montar_grade(self, [("nome", "Nome", 260, "w", True), ("usual", "Nome usual", 140, "w", False),
                                          ("tipo", "Tipo", 130, "w", False), ("tel", "Telefones", 240, "w", True)])
        self.arvore.pack(fill="both", expand=True, padx=12, pady=6)
        self.arvore.bind("<Double-1>", lambda _e: self.cadastro(self._marcada()))
        self.arvore.bind("<Return>", lambda _e: self.cadastro(self._marcada()))
        self.rotulo = ttk.Label(self, text="", style="Suave.TLabel")
        self.rotulo.pack(anchor="w", padx=12, pady=(0, 10))
        self.entrada.bind("<Return>", lambda _e: self.desenhar())
        lembrar_campos(self, "lista_telefonica", {"texto": self.var})
        self.var.trace_add("write", lambda *_: self.desenhar())  # filtra enquanto digita (Enter/Pesquisar também)
        self.bind("<F2>", lambda _e: self.cadastro())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.entrada.focus_set()
        self.entrada.select_range(0, "end")
        self.carregar()

    def carregar(self) -> None:
        try:
            self.todos = self.app.api.lista_telefonica()
        except ErroApi as e:
            messagebox.showerror("Lista telefônica", str(e), parent=self)
            return
        for t in self.todos:
            t["_k"] = _sem_acento(f"{t['nome']} {t['nome_usual']} {t['telefones']} "
                                  + "".join(c for c in t["telefones"] if c.isdigit()))
        self.desenhar()

    def desenhar(self) -> list[dict]:
        chave = _sem_acento(self.var.get().strip())
        achados = [t for t in self.todos if chave in t["_k"]]
        self.arvore.delete(*self.arvore.get_children())
        for t in achados[:MOSTRAR]:
            self.arvore.insert("", "end", iid=str(t["pessoa_id"]), values=(t["nome"], t["nome_usual"], t["tipo"], t["telefones"]))
        self.rotulo.config(text=f"{len(achados)} contato(s)" + (f" — mostrando {MOSTRAR}, refine a busca" if len(achados) > MOSTRAR else ""))
        return achados

    def _marcada(self) -> int | None:
        sel = self.arvore.selection()
        return int(sel[0]) if sel else None

    def cadastro(self, pessoa_id: int | None = None):
        """Cadastro de pessoas: telefone avulso = pessoa sem papel marcado. Ao fechar, a lista se atualiza."""
        from opensac_terminal.telas.pessoas import JanelaPessoas
        janela = JanelaPessoas(self.app)
        if pessoa_id:
            janela._ir_para_pessoa({"id": pessoa_id})
        janela.bind("<Destroy>", lambda e: self.carregar() if e.widget is janela and self.winfo_exists() else None, add="+")
        return janela
