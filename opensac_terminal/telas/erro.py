"""Janela que aparece quando acontece um erro inesperado com o programa já aberto."""
import tkinter as tk
from tkinter import filedialog, ttk

from opensac_terminal.erros import registrar, texto_relatorio
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import COR, Janela


class JanelaErro(Janela):
    """Mostra o que deu errado, onde e o código; permite copiar ou salvar o relatório."""
    ABRE_SEM_SERVIDOR = True
    AJUDA = "solucionador"

    def __init__(self, app, relatorio: dict):
        super().__init__(app, f"Erro {relatorio['codigo']}", "880x520")
        self.relatorio = relatorio
        registrar(relatorio)
        topo = ttk.Frame(self, style="Card.TFrame", padding=16)
        topo.pack(fill="x", padx=12, pady=(12, 6))
        ttk.Label(topo, text="Algo deu errado nesta tela", style="Titulo.TLabel",
                  background=COR["card"], foreground=COR["vermelho"]).pack(anchor="w")
        ttk.Label(topo, text="O que você estava fazendo não foi concluído. Os dados já salvos não foram afetados.\n"
                             "Copie o relatório e use no solucionador ou para pedir ajuda.",
                  style="Card.TLabel", justify="left").pack(anchor="w", pady=(4, 10))
        grade = ttk.Frame(topo, style="Plano.TFrame")
        grade.pack(fill="x")
        for n, (rotulo, valor) in enumerate((("Código", relatorio["codigo"]),
                                             ("Erro", f"{relatorio['tipo']}: {relatorio['mensagem']}"),
                                             ("Onde", relatorio["onde"]), ("Quando", relatorio["quando"]))):
            ttk.Label(grade, text=rotulo, style="CardSuave.TLabel").grid(row=n, column=0, sticky="nw", padx=(0, 12))
            ttk.Label(grade, text=valor, style="Card.TLabel", wraplength=580, justify="left").grid(
                row=n, column=1, sticky="w")
        botoes = ttk.Frame(self)
        botoes.pack(fill="x", padx=12, pady=(6, 12), side="bottom")
        ttk.Button(botoes, text="Copiar relatório", command=self.copiar).pack(side="left")
        ttk.Button(botoes, text="Salvar relatório…", command=self.salvar).pack(side="left", padx=8)
        ttk.Button(botoes, text="Abrir solucionador", command=self.abrir_solucionador).pack(side="left")
        ttk.Button(botoes, text="Pesquisar na internet", command=self.pesquisar).pack(side="left", padx=8)
        ttk.Button(botoes, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(botoes, text="❓", width=3, command=lambda: abrir_ajuda(self.app, topico="solucionador")).pack(side="right", padx=(0, 6))
        self.aviso = ttk.Label(self, style="Suave.TLabel")  # linha própria: não disputa espaço com os botões
        self.aviso.pack(side="bottom", anchor="e", padx=14)
        ttk.Label(self, text="Detalhes técnicos", style="Suave.TLabel").pack(anchor="w", padx=14)
        caixa = tk.Text(self, height=10, wrap="none", font=("Courier", 9), relief="solid", borderwidth=1)
        caixa.insert("1.0", relatorio["rastro"])
        caixa.config(state="disabled")
        caixa.pack(fill="both", expand=True, padx=12, pady=(2, 6))
        self.bind("<Escape>", lambda _e: self.destroy())

    def texto(self) -> str:
        return texto_relatorio(self.relatorio)

    def copiar(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.texto())
        self.aviso.config(text="Relatório copiado.")

    def salvar(self, caminho: str | None = None) -> str | None:
        caminho = caminho or filedialog.asksaveasfilename(
            parent=self, defaultextension=".txt", initialfile=f"erro-{self.relatorio['codigo']}.txt")
        if caminho:
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(self.texto())
            self.aviso.config(text="Relatório salvo.")
        return caminho or None

    def pesquisar(self) -> None:
        """Abre o navegador com uma busca só do tipo e da mensagem do erro (nenhum dado da loja vai junto)."""
        import webbrowser
        from urllib.parse import quote_plus
        webbrowser.open("https://www.google.com/search?q=" + quote_plus(f"python {self.relatorio['tipo']} {self.relatorio['mensagem']}"[:150]))

    def abrir_solucionador(self) -> None:
        if self.app.api is not None:
            self.app.solucionador()
        else:
            self.app.solucionar_conexao()
