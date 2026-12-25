"""Etiquetas: várias por folha A4, sem desperdiçar papel. Mostra a folha desenhada antes de imprimir."""
from __future__ import annotations

import math
import tempfile
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from opensac_core import etiqueta_lpr
from opensac_core import etiquetas as E
from opensac_core.dinheiro import num_txt
from opensac_core.papeis import PAPEIS as _CAT
from opensac_core.papeis import personalizado
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import (
    COR,
    Grade,
    Janela,
    emoldurar,
    imprimir_arquivo,
    ler_config,
    quadro,
    salvar_config,
)
from opensac_terminal.telas.editor_etiqueta import JanelaEditorEtiqueta

MODELOS = {"2 × 7 (grande)": (2, 7), "3 × 8": (3, 8), "3 × 10 (média)": (3, 10), "4 × 12 (pequena)": (4, 12),
           "1 × 1 (folha inteira)": (1, 1)}


PAPEIS_ET = {p["nome"]: k for k, p in _CAT.items() if k == "a4" or k.startswith("et_")}


class JanelaEtiquetas(Janela):
    AJUDA = "etiquetas"
    def __init__(self, app):
        super().__init__(app, "Etiquetas", "1120x880")
        self.minsize(1000, 820)
        pref = ler_config().get("etiquetas", {})
        self.var_tipo = tk.StringVar(value="Produtos")
        self.var_filtro = tk.StringVar()
        self.var_qtd = tk.StringVar(value="1")
        self.var_col = tk.StringVar(value=str(pref.get("colunas", 3)))
        self.var_lin = tk.StringVar(value=str(pref.get("linhas", 8)))
        self.var_margem = tk.StringVar(value=str(pref.get("margem", 8)))
        self.var_espaco = tk.StringVar(value=str(pref.get("espaco", 2)))
        self.var_comeco = tk.StringVar(value="1")
        self.var_borda = tk.BooleanVar(value=pref.get("borda", False))
        self.var_modelo = tk.StringVar()
        self.var_layout = tk.StringVar(value="Simples (só texto)")
        self.var_papel = tk.StringVar(value=_CAT["a4"]["nome"])
        self.medidas = {k: v for k, v in pref.get("medidas", {}).items() if k in E.MEDIDAS}  # folha comprada pronta
        self.folha_propria = pref.get("folha_propria", "")                                  # "LARGURAxALTURA" em mm
        self.layouts: dict = {}
        self.fila: list[tuple[str, int, str]] = []   # (id, quantidade, rótulo)
        self.todos: dict[str, list] = {}

        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        ttk.Button(rodape, text="Gerar PDF e imprimir", style="Primario.TButton", command=self.imprimir).pack(side="left")
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="❓ Ajuda", command=lambda: abrir_ajuda(self.app, topico="etiquetas")).pack(side="right", padx=6)
        self.rotulo_info = ttk.Label(rodape, style="Suave.TLabel")
        self.rotulo_info.pack(side="left", padx=14)

        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True, padx=12, pady=(12, 0))
        esq, dir_ = ttk.Frame(corpo), ttk.Frame(corpo)
        esq.pack(side="left", fill="both", expand=True, padx=(0, 8))
        dir_.pack(side="left", fill="y")

        q, c = quadro(esq, "1. O que imprimir")
        q.pack(fill="both", expand=True)
        linha_l = ttk.Frame(c, style="Plano.TFrame")
        linha_l.pack(fill="x", pady=(0, 6))
        ttk.Label(linha_l, text="Desenho da etiqueta", style="CardSuave.TLabel").pack(side="left")
        self.cb_layout = ttk.Combobox(linha_l, textvariable=self.var_layout, state="readonly", width=30)
        self.cb_layout.pack(side="left", padx=6)
        ttk.Button(linha_l, text="Editar desenhos…", command=lambda: JanelaEditorEtiqueta(
            self.app, None if self.var_layout.get().startswith("Simples") else self.var_layout.get(), self._carregar_layouts)).pack(side="left")
        ttk.Button(linha_l, text="Abrir do Tecnobyte…", command=self.abrir_lpr).pack(side="left", padx=6)
        linha = ttk.Frame(c, style="Plano.TFrame")
        linha.pack(fill="x")
        ttk.Combobox(linha, textvariable=self.var_tipo, state="readonly", width=10, values=["Produtos", "Clientes", "Fornecedores"]).pack(side="left")
        ttk.Entry(linha, textvariable=self.var_filtro).pack(side="left", fill="x", expand=True, padx=6)
        self.var_tipo.trace_add("write", lambda *_: self._carregar())
        self.var_filtro.trace_add("write", lambda *_: self._mostrar())
        self.lista = tk.Listbox(c, height=8, activestyle="none", exportselection=False, selectmode="extended",
                                relief="flat", highlightthickness=1, highlightbackground=COR["borda"])
        self.lista.pack(fill="both", expand=True, pady=6)
        self.lista.bind("<Double-Button-1>", lambda _e: self.adicionar())
        linha2 = ttk.Frame(c, style="Plano.TFrame")
        linha2.pack(fill="x")
        ttk.Label(linha2, text="Quantidade de cada", style="CardSuave.TLabel").pack(side="left")
        ttk.Spinbox(linha2, from_=1, to=999, textvariable=self.var_qtd, width=5).pack(side="left", padx=6)
        ttk.Button(linha2, text="Adicionar à folha ▼", command=self.adicionar).pack(side="left")
        varias = ttk.Menubutton(linha2, text="Adicionar várias")
        self.menu_varias = tk.Menu(varias, tearoff=0)
        for rotulo, comando in (("Todos da lista", self.adicionar_todos), ("Produtos de uma compra…", self.adicionar_compra),
                                ("Aniversariantes do mês…", self.adicionar_aniversariantes)):
            self.menu_varias.add_command(label=rotulo, command=comando)
        varias.configure(menu=self.menu_varias)
        varias.pack(side="left", padx=(6, 0))
        self.var_qtd_estoque = tk.BooleanVar(value=False)
        ttk.Checkbutton(linha2, text="Produto: quantidade = estoque", variable=self.var_qtd_estoque).pack(side="left", padx=8)
        self.arvore = Grade(c, columns=("qtd", "nome"), show="headings", height=6)
        self.arvore.heading("qtd", text="Qtd")
        self.arvore.heading("nome", text="Etiquetas na folha")
        self.arvore.column("qtd", width=50, anchor="e", stretch=False)
        self.arvore.column("nome", width=300)
        self.arvore.pack(fill="both", expand=True, pady=6)
        self.arvore.bind("<Delete>", lambda _e: self.remover())
        self.arvore.bind("<Double-1>", lambda _e: self.mudar_quantidade())
        linha3 = ttk.Frame(c, style="Plano.TFrame")
        linha3.pack(anchor="w")
        ttk.Button(linha3, text="Remover selecionada", command=self.remover).pack(side="left")
        ttk.Button(linha3, text="Excluir tudo", command=self.excluir_tudo).pack(side="left", padx=6)

        q, c = quadro(dir_, "2. Como é a folha")
        q.pack(fill="x")
        ttk.Label(c, text="Papel", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        cp = ttk.Combobox(c, textvariable=self.var_papel, state="readonly", width=34, values=list(PAPEIS_ET))
        cp.grid(row=1, column=0, columnspan=4, sticky="w")
        cp.bind("<<ComboboxSelected>>", lambda _e: self._papel())
        ttk.Button(c, text="Medidas exatas…", command=self.medidas_exatas).grid(row=7, column=1, columnspan=3, sticky="e")
        ttk.Label(c, text="Modelo de grade pronto (folha A4)", style="CardSuave.TLabel").grid(row=10, column=0, sticky="w", pady=(8, 0), columnspan=4)
        cb = ttk.Combobox(c, textvariable=self.var_modelo, state="readonly", width=22, values=list(MODELOS))
        cb.grid(row=11, column=0, columnspan=4, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda _e: self._modelo())
        campos = (("Colunas", self.var_col), ("Linhas", self.var_lin), ("Margem (mm)", self.var_margem),
                  ("Espaço (mm)", self.var_espaco))
        for n, (rot, var) in enumerate(campos):
            ttk.Label(c, text=rot, style="CardSuave.TLabel").grid(row=2 + n // 2 * 2, column=n % 2 * 2, sticky="w", pady=(8, 0))
            ttk.Spinbox(c, textvariable=var, from_=0, to=40, width=6, command=self.atualizar).grid(
                row=3 + n // 2 * 2, column=n % 2 * 2, sticky="w", padx=(0, 12))
            var.trace_add("write", lambda *_: self.atualizar())
        ttk.Label(c, text="Começar na etiqueta nº", style="CardSuave.TLabel").grid(row=6, column=0, sticky="w", pady=(8, 0), columnspan=2)
        ttk.Spinbox(c, textvariable=self.var_comeco, from_=1, to=300, width=6, command=self.atualizar).grid(row=7, column=0, sticky="w")
        self.var_comeco.trace_add("write", lambda *_: self.atualizar())
        ttk.Checkbutton(c, text="Desenhar a borda das etiquetas", variable=self.var_borda).grid(row=8, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Label(c, text="Usou parte da folha? Coloque o número da primeira etiqueta livre: nada se perde.",
                  style="CardSuave.TLabel", wraplength=300).grid(row=9, column=0, columnspan=4, sticky="w", pady=(4, 0))

        q, c = quadro(dir_, "Prévia da folha")
        q.pack(fill="both", expand=True, pady=(8, 0))
        self.tela = tk.Canvas(c, width=300, height=300, background="#ffffff", highlightthickness=1,
                              highlightbackground=COR["borda"])
        self.tela.pack()
        ttk.Button(c, text="🔍 Ver em tamanho real", command=self.escala_real).pack(pady=(6, 0))
        self._carregar_layouts()
        self._carregar()
        self.atualizar()

    def _carregar_layouts(self):
        try:
            self.layouts = {n: l for n, l in self.app.api.layouts().items() if l.get("tipo") in ("produtos", "clientes")}
        except ErroApi:
            self.layouts = {}
        self.cb_layout.config(values=["Simples (só texto)"] + list(self.layouts))
        if self.var_layout.get() not in self.cb_layout.cget("values"):
            self.var_layout.set("Simples (só texto)")

    def _chave_papel(self) -> str:
        return self.folha_propria or PAPEIS_ET[self.var_papel.get()]

    def medidas_exatas(self):
        JanelaMedidas(self)

    def abrir_lpr(self, caminho: str | None = None):
        """Modelo de etiqueta do Tecnobyte (.lpr): vira um desenho do OpenSAC e já acerta as medidas da folha."""
        caminho = caminho or filedialog.askopenfilename(parent=self, title="Modelo de etiqueta do Tecnobyte (fica na pasta Config do SAC)",
                                                        filetypes=[("Modelo de etiqueta", "*.lpr"), ("Todos", "*.*")])
        if not caminho:
            return
        try:
            m = etiqueta_lpr.ler(Path(caminho).read_bytes())
            nome = f"{m['nome']} (Tecnobyte)"[:60]
            self.app.api.salvar_layout(nome, m["layout"])
        except (OSError, ErroApi, E.ErroEtiqueta) as e:
            messagebox.showerror("Etiquetas", str(e), parent=self)
            return
        self._carregar_layouts()
        self.var_layout.set(nome)
        f = m["folha"]
        self.medidas = {k: f[k] for k in E.MEDIDAS}
        self.folha_propria = "" if f["papel"] == "a4" else f["papel"]
        self.var_papel.set(_CAT["a4"]["nome"])
        for var, chave in ((self.var_col, "colunas"), (self.var_lin, "linhas"), (self.var_margem, "margem"), (self.var_espaco, "espaco")):
            var.set(f"{num_txt(f[chave])}")
        self.atualizar()
        messagebox.showinfo("Etiquetas", f"Modelo aberto como “{nome}”, com a folha de {f['colunas']} × {f['linhas']}.\n"
                            "Teste antes em papel comum." + ("\n\n" + "\n".join(m["avisos"]) if m["avisos"] else ""), parent=self)

    def _papel(self):
        self.medidas, self.folha_propria = {}, ""
        chave = PAPEIS_ET[self.var_papel.get()]
        if chave != "a4":  # etiqueta de rolo: uma por vez, sem margem
            for var, valor in ((self.var_col, "1"), (self.var_lin, "1"), (self.var_margem, "0"), (self.var_espaco, "0"), (self.var_comeco, "1")):
                var.set(valor)
        self.atualizar()

    # ---------- lista de itens ----------
    def _carregar(self):
        tipo = self.var_tipo.get()
        try:
            dados = {"Produtos": self.app.api.produtos, "Clientes": self.app.api.clientes,
                     "Fornecedores": self.app.api.fornecedores}[tipo]()
        except ErroApi as e:
            messagebox.showerror("Etiquetas", str(e), parent=self)
            dados = []
        if tipo == "Produtos":
            self.todos = {str(p["id"]): [f"{p['codigo']} · {p['descricao']}", p] for p in dados}
        else:
            self.todos = {str(c["id"]): [c["nome"], c] for c in dados}
        self.fila.clear()
        self.arvore.delete(*self.arvore.get_children())
        self._mostrar()
        self.atualizar()

    def _mostrar(self):
        filtro = self.var_filtro.get().strip().lower()
        self.lista.delete(0, "end")
        self.ids_lista = [i for i, (rot, _d) in self.todos.items() if filtro in rot.lower()][:300]
        for i in self.ids_lista:
            self.lista.insert("end", self.todos[i][0])

    def adicionar(self):
        try:
            qtd = max(1, int(self.var_qtd.get()))
        except ValueError:
            qtd = 1
        do_estoque = self.var_qtd_estoque.get() and self.var_tipo.get() == "Produtos"
        for n in self.lista.curselection():
            i = self.ids_lista[n]
            q = max(1, int(self.todos[i][1].get("estoque") or 0)) if do_estoque else qtd
            self.fila.append((i, q, self.todos[i][0]))
            self.arvore.insert("", "end", values=(q, self.todos[i][0]))
        self.atualizar()

    def _por_na_folha(self, itens) -> int:
        """`itens`: (id, quantidade). Ignora o que não está no cadastro carregado."""
        n = 0
        for i, q in itens:
            if str(i) in self.todos:
                self.fila.append((str(i), q, self.todos[str(i)][0]))
                self.arvore.insert("", "end", values=(q, self.todos[str(i)][0]))
                n += 1
        self.atualizar()
        return n

    def adicionar_todos(self) -> int:
        """Todos os que a busca mostra (busca vazia = o cadastro inteiro), com a quantidade escolhida."""
        filtro = self.var_filtro.get().strip().lower()
        qtd = max(1, int(self.var_qtd.get())) if self.var_qtd.get().isdigit() else 1
        do_estoque = self.var_qtd_estoque.get() and self.var_tipo.get() == "Produtos"
        return self._por_na_folha([(i, max(1, int(d.get("estoque") or 0)) if do_estoque else qtd)
                                   for i, (rot, d) in self.todos.items() if filtro in rot.lower()])

    def adicionar_compra(self, compra_id: int | None = None) -> int:
        """Uma etiqueta por unidade comprada, como no original."""
        if compra_id is None:
            from tkinter import simpledialog
            compra_id = simpledialog.askinteger("Etiquetas", "Número da compra:", minvalue=1, parent=self)
        if not compra_id:
            return 0
        try:
            itens = self.app.api.compra(compra_id)["itens"]
        except ErroApi as e:
            messagebox.showerror("Etiquetas", str(e), parent=self)
            return 0
        if self.var_tipo.get() != "Produtos":
            self.var_tipo.set("Produtos")
        return self._por_na_folha([(i["produto_id"], max(1, math.ceil(i["quantidade"]))) for i in itens])

    def adicionar_aniversariantes(self, mes: int | None = None) -> int:
        if mes is None:
            from tkinter import simpledialog
            mes = simpledialog.askinteger("Etiquetas", "Aniversariantes do mês (1 a 12):", initialvalue=date.today().month, minvalue=1, maxvalue=12, parent=self)
        if not mes:
            return 0
        if self.var_tipo.get() != "Clientes":
            self.var_tipo.set("Clientes")
        try:
            completos = self.app.api.clientes(completo=True)
        except ErroApi as e:
            messagebox.showerror("Etiquetas", str(e), parent=self)
            return 0
        n = self._por_na_folha([(c["id"], 1) for c in completos if (c.get("data_nascimento") or "")[5:7] == f"{mes:02d}"])
        if not n:
            messagebox.showinfo("Etiquetas", "Nenhum cliente faz aniversário nesse mês.", parent=self)
        return n

    def excluir_tudo(self) -> None:
        self.fila.clear()
        self.arvore.delete(*self.arvore.get_children())
        self.atualizar()

    def mudar_quantidade(self, nova: int | None = None):
        """Duplo clique na etiqueta da folha: muda a quantidade dela."""
        sel = self.arvore.selection()
        if not sel:
            return
        pos = self.arvore.index(sel[0])
        i, q, rot = self.fila[pos]
        if nova is None:
            from tkinter import simpledialog
            nova = simpledialog.askinteger("Etiquetas", f"Quantidade de “{rot}”:", initialvalue=q, minvalue=1, parent=self)
        if nova:
            self.fila[pos] = (i, nova, rot)
            self.arvore.item(sel[0], values=(nova, rot))
            self.atualizar()

    def remover(self):
        for item in reversed(self.arvore.selection()):
            del self.fila[self.arvore.index(item)]
            self.arvore.delete(item)
        self.atualizar()

    def _modelo(self):
        self.medidas, self.folha_propria = {}, ""
        col, lin = MODELOS[self.var_modelo.get()]
        self.var_col.set(str(col))
        self.var_lin.set(str(lin))

    # ---------- folha ----------
    def _parametros(self):
        return (int(self.var_col.get()), int(self.var_lin.get()), float(self.var_margem.get().replace(",", ".")),
                float(self.var_espaco.get().replace(",", ".")), int(self.var_comeco.get()))

    def atualizar(self):
        self.tela.delete("all")
        try:
            col, lin, margem, espaco, comeco = self._parametros()
            g = E.grade(col, lin, margem, espaco, self._chave_papel(), self.medidas)
            if not 1 <= comeco <= col * lin:
                raise E.ErroEtiqueta(f"começar na etiqueta de 1 a {col * lin}")
        except (ValueError, E.ErroEtiqueta) as e:
            self.rotulo_info.config(text=str(e) if isinstance(e, E.ErroEtiqueta) else "Confira os números da folha.")
            return
        total = sum(q for _i, q, _r in self.fila)
        folhas = E.paginas_necessarias(max(total, 1), col, lin, comeco)
        self.rotulo_info.config(text=f"Cada etiqueta: {num_txt(g['largura_mm'])} × {num_txt(g['altura_mm'])} mm · {g['por_folha']} por folha · "
                                     f"{total} etiqueta(s) = {folhas} folha(s)")
        self._pintar(self.tela, min(300 / g["folha_larg_mm"], 298 / g["folha_alt_mm"]), comeco, g, total)

    def _rotulos(self) -> list[str]:
        """Um rótulo por etiqueta, na ordem em que serão impressas."""
        return [r for _i, q, r in self.fila for _ in range(q)]

    def _pintar(self, tela, esc: float, comeco: int, g, total: int, detalhe: bool = False):
        """Desenha a folha na tela (canvas) com `esc` pixels por mm; `detalhe` escreve o texto de cada etiqueta."""
        pw, ph = g["folha_larg_mm"], g["folha_alt_mm"]
        tela.create_rectangle(1, 1, pw * esc, ph * esc, outline=COR["borda"])
        rotulos = self._rotulos() if detalhe else []
        for p in range(g["por_folha"]):
            x0, y0 = (v * esc for v in E.canto(g, p))
            w, h = g["largura_mm"] * esc, g["altura_mm"] * esc
            usada = comeco - 1 <= p < comeco - 1 + total
            tela.create_rectangle(x0, y0, x0 + w, y0 + h, outline=COR["verde_logo"] if usada else "#c4cbd3",
                                  fill=COR["hover"] if usada else "#f4f4f4")
            tela.create_text(x0 + (10 if detalhe else w / 2), y0 + (8 if detalhe else h / 2), text=str(p + 1),
                             fill=COR["verde_logo"] if usada else "#9aa3ad", font=("Helvetica", 11 if not detalhe else 8, "bold"))
            if usada and detalhe:
                tela.create_text(x0 + w / 2, y0 + h / 2, text=rotulos[p - (comeco - 1)], width=w - 8, fill=COR["texto"],
                                 font=("Helvetica", 9))
        # lado certo da folha: seta e nome discretos na margem de cima
        tela.create_text(pw * esc / 2, 6, text="▲ topo da folha · frente (lado impresso)", fill="#b4bcc5",
                         font=("Helvetica", 7))

    def escala_real(self):
        """Abre a folha em tamanho real (96 dpi: 1 mm = 3,78 px), com rolagem, para conferir medidas e texto."""
        try:
            col, lin, margem, espaco, comeco = self._parametros()
            g = E.grade(col, lin, margem, espaco, self._chave_papel(), self.medidas)
        except (ValueError, E.ErroEtiqueta) as e:
            messagebox.showerror("Etiquetas", str(e) if isinstance(e, E.ErroEtiqueta) else "Confira os números da folha.", parent=self)
            return
        esc = 96 / 25.4
        pw, ph = g["folha_larg_mm"], g["folha_alt_mm"]
        jan = tk.Toplevel(self)
        emoldurar(jan)
        jan.title("Folha em tamanho real")
        jan.geometry(f"{min(int(pw * esc) + 40, 900)}x{min(int(ph * esc) + 40, 780)}")
        ttk.Label(jan, text="Tamanho real na tela (96 dpi): confira as medidas e a posição de cada etiqueta. Esc fecha.",
                  style="Suave.TLabel").pack(anchor="w", padx=10, pady=6)
        corpo = ttk.Frame(jan)
        corpo.pack(fill="both", expand=True)
        cv = tk.Canvas(corpo, background="#e6e9ec", highlightthickness=0, scrollregion=(0, 0, pw * esc + 20, ph * esc + 20))
        rv = ttk.Scrollbar(corpo, command=cv.yview)
        cv.configure(yscrollcommand=rv.set)
        rv.pack(side="right", fill="y")
        cv.pack(fill="both", expand=True)
        folha = tk.Canvas(cv, width=pw * esc + 2, height=ph * esc + 2, background="white", highlightthickness=0)
        cv.create_window(10, 10, window=folha, anchor="nw")
        total = sum(q for _i, q, _r in self.fila)
        self._pintar(folha, esc, comeco, g, total, detalhe=True)
        cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        folha.bind("<MouseWheel>", lambda e: cv.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        jan.bind("<Escape>", lambda _e: jan.destroy())
        self.janela_real = jan

    def imprimir(self):
        if not self.fila:
            messagebox.showinfo("Etiquetas", "Escolha o que imprimir e clique em “Adicionar à folha”.", parent=self)
            return
        try:
            col, lin, margem, espaco, comeco = self._parametros()
            dados = self.app.api.pdf_etiquetas(self.var_tipo.get().lower(),
                                               [(int(i), q) for i, q, _r in self.fila], col, lin, margem, espaco, comeco,
                                               self.var_borda.get(),
                                               "" if self.var_layout.get().startswith("Simples") else self.var_layout.get(),
                                               self._chave_papel(), self.medidas)
        except (ValueError, ErroApi) as e:
            messagebox.showerror("Etiquetas", str(e), parent=self)
            return
        salvar_config(etiquetas={"colunas": col, "linhas": lin, "margem": margem, "espaco": espaco, "borda": self.var_borda.get(),
                                "medidas": self.medidas, "folha_propria": self.folha_propria})
        arq = Path(tempfile.mkdtemp(prefix="opensac-")) / "etiquetas.pdf"
        arq.write_bytes(dados)
        imprimir_arquivo(arq)


class JanelaMedidas(Janela):
    """Folha de etiquetas comprada pronta: medidas da vertical e o tamanho exato (o original também separa)."""
    AJUDA = "etiquetas"
    CAMPOS = (("topo", "Margem de cima (mm)"), ("espaco_v", "Espaço entre as linhas (mm)"),
              ("larg_et", "Largura da etiqueta (mm)"), ("alt_et", "Altura da etiqueta (mm)"))

    def __init__(self, dona: JanelaEtiquetas):
        super().__init__(dona.app, "Medidas exatas da folha", "470x400")
        self.dona = dona
        self.minsize(440, 380)
        q, c = quadro(self, "Folha comprada pronta")
        q.pack(fill="both", expand=True, padx=12, pady=12)
        ttk.Label(c, text="Copie as medidas da embalagem. Campo vazio: o OpenSAC calcula sozinho, usando a margem e o espaço da tela anterior.",
                  style="CardSuave.TLabel", wraplength=400).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.vars = {k: tk.StringVar(value=f"{num_txt(dona.medidas[k])}" if k in dona.medidas else "") for k, _r in self.CAMPOS}
        self.var_folha = tk.StringVar(value=dona.folha_propria)
        linhas = [(rot, self.vars[k]) for k, rot in self.CAMPOS] + [("Outro tamanho de folha (ex.: 180x280)", self.var_folha)]
        for n, (rot, var) in enumerate(linhas, 1):
            ttk.Label(c, text=rot, style="Card.TLabel").grid(row=n, column=0, sticky="w", pady=4)
            ttk.Entry(c, textvariable=var, width=12).grid(row=n, column=1, sticky="w", padx=8)
        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        ttk.Button(rodape, text="OK", style="Primario.TButton", command=self.confirmar).pack(side="left")
        ttk.Button(rodape, text="Limpar", command=self.limpar).pack(side="left", padx=6)
        ttk.Button(rodape, text="Cancelar", command=self.destroy).pack(side="right")

    def limpar(self):
        for var in (*self.vars.values(), self.var_folha):
            var.set("")

    def confirmar(self):
        folha = self.var_folha.get().strip()
        try:
            medidas = {k: float(v.get().replace(",", ".")) for k, v in self.vars.items() if v.get().strip()}
            if folha and personalizado(folha) is None:
                raise ValueError
        except ValueError:
            messagebox.showerror("Etiquetas", "Use só números (em mm). A folha é largura x altura, por exemplo 180x280.", parent=self)
            return
        self.dona.medidas, self.dona.folha_propria = medidas, folha
        self.dona.atualizar()
        self.destroy()
