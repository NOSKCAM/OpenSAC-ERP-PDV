"""Importar produtos ou pessoas de arquivo texto (Ferramentas dos cadastros), com conferência antes de gravar."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, montar_grade

TITULOS = {"produtos": "Importar produtos de arquivo texto", "pessoas": "Importar pessoas de arquivo texto"}
_LARGURAS = {"descricao": 240, "nome": 220, "logradouro": 180, "codigo_barras": 120, "documento": 130, "email": 160}


def ler_arquivo(caminho: str) -> str:
    """Texto do arquivo em UTF-8, UTF-16 (Excel, “texto Unicode”) ou no padrão antigo do Windows."""
    dados = Path(caminho).read_bytes()
    if dados[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return dados.decode("utf-16", errors="replace")
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


class JanelaImportarTexto(Janela):
    AJUDA = "ferramentas_lista"

    def __init__(self, tela, tipo: str):
        super().__init__(tela.app, TITULOS[tipo], "980x580")
        self.minsize(760, 440)
        self.tela, self.tipo, self.texto = tela, tipo, ""
        topo = ttk.Frame(self, padding=(14, 12, 14, 4))
        topo.pack(fill="x")
        ttk.Button(topo, text="📂 Selecionar arquivo…", style="Primario.TButton", command=self.escolher).pack(side="left")
        self.var_atualizar = tk.BooleanVar(value=False)
        ttk.Checkbutton(topo, text="Atualizar os que já existem", variable=self.var_atualizar).pack(side="left", padx=16)
        self.rotulo = ttk.Label(self, style="Suave.TLabel", wraplength=720, justify="left",
                                text="Arquivo .txt ou .csv com uma linha por cadastro. As colunas podem estar na ordem do original ou "
                                     "ter os nomes na primeira linha.")
        self.rotulo.pack(fill="x", padx=14)
        rodape = ttk.Frame(self, padding=12)
        rodape.pack(fill="x", side="bottom")
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        self.botao = ttk.Button(rodape, text="✔ Importar", style="Primario.TButton", command=self.importar)
        self.botao.pack(side="right", padx=8)
        self.botao.state(["disabled"])
        self.area = ttk.Frame(self)
        self.area.pack(fill="both", expand=True, padx=12, pady=6)
        self.grade = None

    def escolher(self, caminho: str | None = None) -> int:
        caminho = caminho or filedialog.askopenfilename(parent=self, title=self.title(),
                                                        filetypes=[("Texto ou CSV", "*.txt *.csv"), ("Todos", "*.*")])
        if not caminho:
            return 0
        try:
            self.texto = ler_arquivo(caminho)
            r = self.app.api.importar_texto(self.tipo, self.texto)
        except (ErroApi, OSError, UnicodeDecodeError) as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return 0
        self._mostrar(r)
        return r["total"]

    def _mostrar(self, r: dict) -> None:
        for w in self.area.winfo_children():
            w.destroy()
        usadas = [c for c in r["colunas"] if any(c["campo"] in l for l in r["linhas"])]
        self.grade = montar_grade(self.area, [("_situacao", "Situação", 80, "w", False)] + [
            (c["campo"], c["rotulo"], _LARGURAS.get(c["campo"], 95), "w", False) for c in usadas])
        self.grade.tag_configure("novo", foreground="#1b7f3b")
        self.grade.pack(fill="both", expand=True)
        for l in r["linhas"]:
            self.grade.insert("", "end", tags=("novo",) if l["_situacao"] == "novo" else (),
                              values=[l["_situacao"], *(l.get(c["campo"], "") for c in usadas)])
        limite = f" Mostrando os {len(r['linhas'])} primeiros." if r["total"] > len(r["linhas"]) else ""
        self.rotulo.config(text=f"{r['total']} registro(s): {r['novos']} novo(s) e {r['total'] - r['novos']} que já existe(m).{limite}")
        self.botao.state(["!disabled"])

    def importar(self, confirmar: bool = True) -> dict | None:
        if not self.texto:
            return None
        if confirmar and not messagebox.askyesno(self.title(), "Importar os registros deste arquivo?\nFaça um backup antes se o arquivo for grande.",
                                                 parent=self):
            return None
        try:
            r = self.app.api.importar_texto(self.tipo, self.texto, gravar=True, atualizar=self.var_atualizar.get())
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return None
        self.tela.carregar()
        texto = f"{r['criados']} novo(s), {r['atualizados']} atualizado(s), {r['pulados']} já existia(m) e não mudou."
        if r["erros"]:
            texto += f"\n\n{len(r['erros'])} com erro:\n" + "\n".join(r["erros"][:10])
        messagebox.showinfo(self.title(), texto, parent=self)
        self.destroy()
        return r
