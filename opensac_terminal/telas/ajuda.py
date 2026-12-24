"""Central de ajuda: tópicos pesquisáveis com imagens marcadas (1, 2, 3…) e a legenda de cada marca."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from opensac_terminal.ajuda import TOPICOS, buscar

PASTA = Path(__file__).resolve().parent.parent / "assets" / "ajuda"
VERMELHO = "#d32f2f"


class JanelaAjuda(tk.Toplevel):
    def __init__(self, mestre, tema: dict | None = None, topico: str | None = None, categoria: str | None = None):
        super().__init__(mestre)
        self.topicos = [t for t in TOPICOS if t["cat"] == categoria] if categoria else TOPICOS
        cor = {"fundo": "#f4f8f4", "card": "#ffffff", "texto": "#1f2a1f", "suave": "#5f6f5f", "destaque": "#1b7f4c"}
        cor.update(tema or {})
        self.cor = cor
        self.title(f"Como usar o {categoria}" if categoria else "Central de ajuda")
        self.geometry("1100x700")
        self.minsize(760, 480)
        self.configure(background=cor["fundo"])
        self._fotos: list[tk.PhotoImage] = []
        self._lista: list[dict] = []
        self.var_busca = tk.StringVar()

        topo = ttk.Frame(self, padding=(10, 10, 10, 4))
        topo.pack(fill="x")
        ttk.Label(topo, text="Pesquisar:").pack(side="left")
        self.entrada = ttk.Entry(topo, textvariable=self.var_busca)
        self.entrada.pack(side="left", fill="x", expand=True, padx=6)
        self.var_busca.trace_add("write", lambda *_: self.filtrar())
        self.bind("<Escape>", lambda _e: self.destroy())

        corpo = ttk.Panedwindow(self, orient="horizontal")
        corpo.pack(fill="both", expand=True, padx=10, pady=8)
        esq = ttk.Frame(corpo)
        self.arvore = ttk.Treeview(esq, show="tree", selectmode="browse", height=20)
        self.arvore.column("#0", width=self._largura_titulos(), stretch=False)  # títulos inteiros, sem cortar
        rol_v = ttk.Scrollbar(esq, orient="vertical", command=self.arvore.yview)
        rol_h = ttk.Scrollbar(esq, orient="horizontal", command=self.arvore.xview)
        self.arvore.configure(yscrollcommand=rol_v.set, xscrollcommand=rol_h.set)
        rol_h.pack(side="bottom", fill="x")
        rol_v.pack(side="right", fill="y")
        self.arvore.pack(fill="both", expand=True)
        self.arvore.bind("<<TreeviewSelect>>", lambda _e: self.mostrar_selecionado())
        corpo.add(esq, weight=1)
        dir_ = ttk.Frame(corpo)
        self.texto = tk.Text(dir_, wrap="word", background=cor["card"], foreground=cor["texto"], relief="flat",
                             font=("TkDefaultFont", 10),
                             padx=14, pady=10, highlightthickness=1, highlightbackground="#cfd8cf", cursor="arrow")
        rol = ttk.Scrollbar(dir_, command=self.texto.yview)
        self.texto.configure(yscrollcommand=rol.set)
        rol.pack(side="right", fill="y")
        self.texto.pack(fill="both", expand=True)
        corpo.add(dir_, weight=4)
        self.texto.tag_configure("titulo", font=("TkDefaultFont", 15, "bold"), foreground=cor["destaque"], spacing3=8)
        self.texto.tag_configure("h", font=("TkDefaultFont", 11, "bold"), spacing1=10, spacing3=3)
        self.texto.tag_configure("p", spacing3=6, lmargin1=0, lmargin2=0)
        self.texto.tag_configure("item", lmargin1=14, lmargin2=28, spacing3=3)
        self.texto.tag_configure("dica", background="#fff8dc", lmargin1=8, lmargin2=8, spacing1=6, spacing3=6)
        self.texto.tag_configure("legenda", lmargin1=14, lmargin2=34, spacing3=2)
        self.texto.tag_configure("vazio", foreground=cor["suave"])
        self.texto.tag_configure("link", foreground="#1565c0", underline=True, lmargin1=14, spacing3=4)
        self.texto.tag_bind("link", "<Enter>", lambda _e: self.texto.configure(cursor="hand2"))
        self.texto.tag_bind("link", "<Leave>", lambda _e: self.texto.configure(cursor="arrow"))
        self._links: dict[str, str] = {}
        self.filtrar(topico)
        self.entrada.focus_set()

    def _largura_titulos(self) -> int:
        """Largura que cabe o maior título de tópico (com o recuo da categoria), entre 300 e 520."""
        from tkinter import font as tkfont
        fonte = tkfont.nametofont("TkDefaultFont")
        maior = max((fonte.measure(t["titulo"]) for t in self.topicos), default=260)
        return max(300, min(maior + 50, 520))

    def filtrar(self, escolher: str | None = None):
        self._lista = buscar(self.var_busca.get(), self.topicos)
        self.arvore.delete(*self.arvore.get_children())
        cats: dict[str, str] = {}
        for t in self._lista:
            if t["cat"] not in cats:
                cats[t["cat"]] = self.arvore.insert("", "end", text=t["cat"], open=True)
            self.arvore.insert(cats[t["cat"]], "end", iid=t["id"], text=t["titulo"])
        alvo = escolher if escolher and any(t["id"] == escolher for t in self._lista) else (self._lista[0]["id"] if self._lista else None)
        if alvo:
            self.arvore.selection_set(alvo)
            self.arvore.see(alvo)
        else:
            self._escrever_vazio()

    def _escrever_vazio(self):
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("end", "Nada encontrado. Tente outra palavra (ex.: porta, pix, papel, backup).", "vazio")
        self.texto.configure(state="disabled")

    def mostrar_selecionado(self):
        sel = self.arvore.selection()
        topico = next((t for t in self._lista if sel and t["id"] == sel[0]), None)
        if topico:
            self.mostrar(topico)

    def mostrar(self, t: dict):
        tx = self.texto
        tx.configure(state="normal")
        tx.delete("1.0", "end")
        self._fotos.clear()
        tx.insert("end", t["titulo"] + "\n", "titulo")
        for b in t["blocos"]:
            tipo = b[0]
            if tipo == "p":
                tx.insert("end", b[1] + "\n", "p")
            elif tipo == "h":
                tx.insert("end", b[1] + "\n", "h")
            elif tipo == "l":
                for item in b[1]:
                    tx.insert("end", "•  " + item + "\n", "item")
            elif tipo == "dica":
                tx.insert("end", "💡 " + b[1] + "\n", "dica")
            elif tipo == "link":  # ("link", texto, endereço): abre o site ou a tela de configuração do Windows
                marca = f"link{len(self._links)}"
                self._links[marca] = b[2]
                tx.insert("end", "🔗 " + b[1] + "\n", ("link", marca))
                tx.tag_bind(marca, "<Button-1>", lambda _e, alvo=b[2]: abrir_link(alvo, self))
            elif tipo == "img":
                self._imagem(b)
        tx.configure(state="disabled")
        tx.yview_moveto(0)

    def _imagem(self, bloco):
        _, nome, largura_orig, marcas, legendas = bloco
        caminho = PASTA / f"{nome}.png"
        if not caminho.exists():
            return
        foto = tk.PhotoImage(file=str(caminho), master=self)
        self._fotos.append(foto)
        escala = foto.width() / largura_orig
        c = tk.Canvas(self.texto, width=foto.width(), height=foto.height(), highlightthickness=1,
                      highlightbackground="#9aa59a", background="white")
        c.create_image(0, 0, image=foto, anchor="nw")
        for n, (x, y, w, h) in enumerate(marcas, start=1):
            x, y, w, h = x * escala, y * escala, w * escala, h * escala
            c.create_rectangle(x, y, x + w, y + h, outline=VERMELHO, width=2)
            cx, cy = max(x - 2, 11), max(y - 2, 11)
            c.create_oval(cx - 10, cy - 10, cx + 10, cy + 10, fill=VERMELHO, outline="white", width=1)
            c.create_text(cx, cy, text=str(n), fill="white", font=("TkDefaultFont", 9, "bold"))
        self.texto.insert("end", "\n")
        self.texto.window_create("end", window=c)
        self.texto.insert("end", "\n")
        for n, leg in enumerate(legendas, start=1):
            self.texto.insert("end", f"{n}.  {leg}\n", "legenda")
        self.texto.insert("end", "\n")


def abrir_link(alvo: str, janela=None) -> bool:
    """Abre um site no navegador ou uma tela do Windows (windowsdefender:, ms-settings:, firewall.cpl)."""
    import os
    import subprocess
    import sys
    import webbrowser
    try:
        if alvo.endswith(".cpl"):
            subprocess.Popen(["control", alvo])  # noqa: S603, S607 - painel de controle do próprio Windows
        elif sys.platform == "win32":
            os.startfile(alvo)  # noqa: S606 - endereço fixo do tópico de ajuda
        else:
            webbrowser.open(alvo)
    except OSError as e:
        from tkinter import messagebox
        messagebox.showerror("Abrir", f"Não consegui abrir {alvo}: {e}", parent=janela)
        return False
    return True


def abrir_ajuda(mestre, tema: dict | None = None, topico: str | None = None, categoria: str | None = None):
    """Abre (ou traz para a frente) a central de ajuda; `topico` escolhe de início o tópico daquela tela.
    `categoria`: só os tópicos dela (o manual do OpenSAC Portátil, dentro do próprio programa)."""
    atual = getattr(mestre, "_janela_ajuda", None)
    if atual is not None and atual.winfo_exists():
        atual.lift()
        if topico:
            atual.var_busca.set("")
            atual.filtrar(topico)
        return atual
    mestre._janela_ajuda = JanelaAjuda(mestre, tema, topico, categoria)
    return mestre._janela_ajuda
