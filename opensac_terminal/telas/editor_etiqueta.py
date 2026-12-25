"""Editor de etiquetas: arraste nome, preço e código de barras sobre a etiqueta. Salva o layout no servidor."""
from __future__ import annotations

import copy
import tempfile
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from opensac_core import codigo_barras as CB
from opensac_core import cupom as CU
from opensac_core import etiquetas as E
from opensac_core import layout_documentos as LD
from opensac_core.dinheiro import num_txt
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import (
    COR,
    Janela,
    Rolavel,
    imprimir_arquivo,
    para_numero,
    quadro,
)

AMOSTRA = {"descricao": "Caderno 96 folhas", "codigo": "Cód. 1234", "preco": "R$ 12,50 / UN", "unidade": "UN",
           "codigo_barras": "7891000100103", "nome": "Maria da Silva", "endereco": "Rua das Flores 120",
           "bairro": "Centro", "cidade": "Recife/PE", "cep": "CEP 50000-000", "codigo_puro": "1234", "preco_puro": "R$ 12,50",
           "referencia": "REF-10", "complemento": "Capa dura", "localizacao": "A-3", "data": "01/01/2027", "titulo": "Sua loja",
           "localidade": "Recife", "uf": "PE", "cep_puro": "50000-000", "pais": "Brasil"}
AMOSTRA_CUPOM = CU.DADOS_AMOSTRA
NOVO = {"largura_mm": 63, "altura_mm": 33, "tipo": "produtos", "campos": []}
PASSO = 0.5  # mm: tudo encaixa de meio em meio milímetro


def _caber(fonte: tkfont.Font, texto: str, largura: float, altura: float) -> str:
    """Quebra o texto na largura da caixa e corta o que passar da altura (a prévia nunca vaza da caixinha)."""
    linhas: list[str] = []
    for par in str(texto).split("\n"):
        atual = ""
        for palavra in par.split(" "):
            teste = (atual + " " + palavra).strip()
            if fonte.measure(teste) <= largura or not atual:
                atual = teste
            else:
                linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    cabem = max(1, int(altura // max(1, fonte.metrics("linespace"))))
    if len(linhas) > cabem:
        linhas = linhas[:cabem]
        linhas[-1] = linhas[-1][:-1] + "…"
    return "\n".join(linhas)


class JanelaEditorEtiqueta(Janela):
    AJUDA = "editor"
    def __init__(self, app, nome: str | None = None, ao_salvar=None):
        super().__init__(app, "Editor de layout (etiquetas, cupom, carnê, promissória e recibo)", "1300x860")
        self.minsize(1200, 780)
        self.ao_salvar = ao_salvar
        self.todos = {}
        self.layout = copy.deepcopy(NOVO)
        self.nome = ""
        self.sel: int | None = None
        self.modo = None
        self.var_layout = tk.StringVar()
        self.var_larg, self.var_alt = tk.StringVar(), tk.StringVar()
        self.var_tipo = tk.StringVar(value="produtos")
        self.vars = {k: tk.StringVar() for k in ("x", "y", "w", "h", "corpo", "texto")}
        self.var_campo = tk.StringVar()
        self.var_neg = tk.BooleanVar()

        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12, pady=(12, 0))
        ttk.Label(topo, text="Layout", style="Suave.TLabel").pack(side="left")
        self.cb = ttk.Combobox(topo, textvariable=self.var_layout, state="readonly", width=32)
        self.cb.pack(side="left", padx=6)
        self.cb.bind("<<ComboboxSelected>>", lambda _e: self.abrir(self.var_layout.get()))
        for texto, cmd in (("Novo", self.novo), ("Salvar", self.salvar), ("Salvar como…", self.salvar_como),
                           ("Excluir", self.excluir), ("Gerar PDF de teste", self.testar),
                           ("❓ Ajuda", lambda: abrir_ajuda(self.app, topico="editor"))):
            ttk.Button(topo, text=texto, command=cmd).pack(side="left", padx=3)
        pedidos = ttk.Frame(self)
        pedidos.pack(fill="x", padx=12, pady=(6, 0))
        ttk.Label(pedidos, text="Cupom, carnê, promissória e recibo:", style="Suave.TLabel").pack(side="left")
        for texto, cmd in (("Usar este layout", self.usar_nos_pedidos), ("Voltar ao modelo padrão", self.pedido_padrao)):
            ttk.Button(pedidos, text=texto, command=cmd).pack(side="left", padx=3)
        meio = ttk.Frame(self)
        meio.pack(fill="both", expand=True, padx=12, pady=8)
        self.tela = tk.Canvas(meio, background="#d9dee3", highlightthickness=0, width=620, height=520)
        self.tela.pack(side="left", fill="both", expand=True)
        rolagem = Rolavel(meio, so_quando_precisa=True)  # monitor baixo: o painel da direita rola, nada fica cortado
        rolagem.pack(side="left", fill="y", padx=(10, 0))
        lado = rolagem.corpo
        lado.bind("<Configure>", lambda _e: rolagem.tela.configure(width=lado.winfo_reqwidth()), add="+")

        q, c = quadro(lado, "Etiqueta")
        q.pack(fill="x")
        ttk.Label(c, text="Para", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        cb_tipo = ttk.Combobox(c, textvariable=self.var_tipo, state="readonly", width=10, values=["produtos", "clientes", "cupom", *LD.DOCUMENTOS])
        cb_tipo.grid(row=0, column=1, columnspan=3, sticky="w")
        cb_tipo.bind("<<ComboboxSelected>>", lambda _e: self._tipo_mudou())
        for n, (rot, var) in enumerate((("Largura (mm)", self.var_larg), ("Altura (mm)", self.var_alt))):
            ttk.Label(c, text=rot, style="CardSuave.TLabel").grid(row=1, column=n * 2, sticky="w", pady=(6, 0))
            ttk.Entry(c, textvariable=var, width=6).grid(row=2, column=n * 2, sticky="w", padx=(0, 8))
            var.trace_add("write", lambda *_: self._tamanho_mudou())

        q, c = quadro(lado, "Adicionar")
        q.pack(fill="x", pady=8)
        self.paleta = ttk.Frame(c, style="Plano.TFrame")
        self.paleta.pack(fill="x")

        q, c = quadro(lado, "Item selecionado")
        q.pack(fill="x")
        self.painel = c
        for n, (rot, chave) in enumerate((("Esquerda (mm)", "x"), ("Topo (mm)", "y"), ("Largura (mm)", "w"),
                                          ("Altura (mm)", "h"), ("Tamanho da letra", "corpo"))):
            ttk.Label(c, text=rot, style="CardSuave.TLabel").grid(row=n // 2 * 2, column=n % 2 * 2, sticky="w", pady=(4, 0))
            ttk.Entry(c, textvariable=self.vars[chave], width=7).grid(row=n // 2 * 2 + 1, column=n % 2 * 2, sticky="w", padx=(0, 8))
            self.vars[chave].trace_add("write", lambda *_: self._aplicar_painel())
        self.cb_campo = ttk.Combobox(c, textvariable=self.var_campo, state="readonly", width=26)
        self.cb_campo.grid(row=6, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.cb_campo.bind("<<ComboboxSelected>>", lambda _e: self._aplicar_painel())
        self.entrada_texto = ttk.Entry(c, textvariable=self.vars["texto"], width=28)
        self.vars["texto"].trace_add("write", lambda *_: self._aplicar_painel())
        self.var_alinha = tk.StringVar()
        self.cb_alinha = ttk.Combobox(c, textvariable=self.var_alinha, state="readonly", width=12, values=["esquerda", "centro", "direita"])
        self.cb_alinha.bind("<<ComboboxSelected>>", lambda _e: self._aplicar_painel())
        ttk.Checkbutton(c, text="Letra em negrito", variable=self.var_neg, command=self._aplicar_painel).grid(
            row=8, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.cb_alinha.grid(row=9, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(c, text="Remover item", command=self.remover).grid(row=9, column=2, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(lado, text="Arraste os itens com o mouse; puxe o quadradinho do canto para mudar o tamanho. "
                  "Ajuste fino: setas movem, Shift+setas mudam o tamanho.",
                  style="Suave.TLabel", wraplength=620).pack(anchor="w", pady=8)

        self.tela.bind("<Button-1>", self._clicar)
        self.tela.bind("<B1-Motion>", self._arrastar)
        self.tela.bind("<ButtonRelease-1>", lambda _e: setattr(self, "modo", None))
        self.bind("<Delete>", lambda _e: self.remover())
        for tecla, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.tela.bind(f"<{tecla}>", lambda _e, a=dx, b=dy: self.empurrar(a, b))
            self.tela.bind(f"<Shift-{tecla}>", lambda _e, a=dx, b=dy: self.empurrar(a, b, tamanho=True))
        self.tela.bind("<Configure>", lambda _e: self.desenhar())
        self._recarregar()
        self._montar_paleta()
        self.abrir("Produto com código de barras")

    # ---------- layouts guardados ----------
    def _recarregar(self):
        try:
            self.todos = self.app.api.layouts()
        except ErroApi as e:
            messagebox.showerror("Editor", str(e), parent=self)
            self.todos = {n: {**l, "pronto": True} for n, l in E.LAYOUTS_PRONTOS.items()}
        self.cb.config(values=list(self.todos))

    def abrir(self, nome: str):
        self.nome = nome
        self.var_layout.set(nome)
        self.layout = copy.deepcopy({k: v for k, v in self.todos[nome].items() if k != "pronto"})
        self.sel = None
        self._pos_carga()

    def novo(self):
        self.nome = ""
        self.var_layout.set("")
        self.layout = copy.deepcopy(NOVO)
        self.sel = None
        self._pos_carga()

    def _pos_carga(self):
        self.var_tipo.set(self.layout.get("tipo", "produtos"))
        larg, alt = f"{num_txt(self.layout['largura_mm'])}", f"{num_txt(self.layout['altura_mm'])}"  # lidos antes: mudar a largura
        self.var_larg.set(larg)                                                   # chama _tamanho_mudou com a altura antiga
        self.var_alt.set(alt)
        self._montar_paleta()
        self.desenhar()
        self._preencher_painel()

    def salvar(self) -> bool:
        if not self.nome or self.todos.get(self.nome, {}).get("pronto", True):
            return self.salvar_como()
        return self._gravar(self.nome)

    def salvar_como(self) -> bool:
        nome = simpledialog.askstring("Salvar layout", "Nome do layout:", parent=self)
        return bool(nome) and self._gravar(nome.strip())

    def _gravar(self, nome: str) -> bool:
        try:
            self.app.api.salvar_layout(nome, self.layout)
        except ErroApi as e:
            messagebox.showerror("Editor", str(e), parent=self)
            return False
        self._recarregar()
        self.nome = nome
        self.var_layout.set(nome)
        if self.ao_salvar:
            self.ao_salvar()
        return True

    def excluir(self):
        if not self.nome or self.todos.get(self.nome, {}).get("pronto", True):
            messagebox.showinfo("Editor", "Layouts prontos não se apagam. Use “Salvar como…” para fazer o seu.", parent=self)
            return
        if messagebox.askyesno("Excluir", f"Apagar o layout “{self.nome}”?", parent=self):
            try:
                self.app.api.excluir_layout(self.nome)
            except ErroApi as e:
                messagebox.showerror("Editor", str(e), parent=self)
                return
            self._recarregar()
            self.novo()
            if self.ao_salvar:
                self.ao_salvar()

    def _documento(self) -> tuple[str, str] | None:
        """(chave da configuração, nome do documento) do tipo aberto, ou None para etiquetas."""
        tipo = self.var_tipo.get()
        if tipo == "cupom":
            return "pedido_layout", "os pedidos"
        if tipo in LD.DOCUMENTOS:
            return f"{tipo}_layout", {"carne": "os carnês", "promissoria": "as promissórias", "recibo": "os recibos"}[tipo]
        return None

    def usar_nos_pedidos(self):
        doc = self._documento()
        if doc is None:
            messagebox.showinfo("Editor", "Etiquetas se escolhem na tela Etiquetas. Aqui “Usar este layout” vale para cupom, "
                                "carnê, promissória e recibo: abra um deles na lista, ajuste e salve com outro nome.", parent=self)
            return
        if not self.nome or self.todos.get(self.nome, {}).get("pronto", True):
            if not self.salvar_como():
                return
        self._definir_pedido(doc[0], self.nome, f"Pronto! {doc[1].capitalize()} passam a sair com o layout “{self.nome}”.")

    def pedido_padrao(self):
        doc = self._documento() or ("pedido_layout", "os pedidos")
        self._definir_pedido(doc[0], "", f"{doc[1].capitalize()} voltaram ao modelo padrão do OpenSAC.")

    def _definir_pedido(self, chave: str, nome: str, aviso: str):
        try:
            self.app.api.salvar_configuracoes({chave: nome})
        except ErroApi as e:
            messagebox.showerror("Editor", str(e), parent=self)
            return
        messagebox.showinfo("Editor", aviso, parent=self)

    def testar(self):
        if self._documento():
            try:
                pdf = self.app.api.pdf_teste_cupom(self.layout)
            except ErroApi as e:
                messagebox.showerror("Editor", str(e), parent=self)
                return
            arq = Path(tempfile.mkdtemp(prefix="opensac-")) / f"teste-{self.var_tipo.get()}.pdf"
            arq.write_bytes(pdf)
            imprimir_arquivo(arq)
            return
        try:
            E.validar_layout(self.layout)
            pdf = E.etiquetas_layout_pdf([AMOSTRA] * 6, self.layout, 3, 8, 8, 2, 1, True) if self.layout["largura_mm"] <= 66 \
                else E.etiquetas_layout_pdf([AMOSTRA] * 2, self.layout, 1, 1, 0, 0, 1, True, papel="et_100x50") \
                if self.layout["largura_mm"] <= 100 and self.layout["altura_mm"] <= 50 else None
        except E.ErroEtiqueta as e:
            messagebox.showerror("Editor", str(e), parent=self)
            return
        if pdf is None:
            messagebox.showinfo("Editor", "O teste cabe etiquetas de até 66 × 33 mm na folha A4 ou 100 × 50 mm de rolo. "
                                "Para este tamanho, use a tela Etiquetas.", parent=self)
            return
        arq = Path(tempfile.mkdtemp(prefix="opensac-")) / "teste-etiqueta.pdf"
        arq.write_bytes(pdf)
        imprimir_arquivo(arq)

    # ---------- itens ----------
    def _campos_disponiveis(self) -> dict:
        if self.var_tipo.get() == "cupom":
            return CU.CAMPOS_CUPOM
        if self.var_tipo.get() in LD.DOCUMENTOS:
            return LD.DOCUMENTOS[self.var_tipo.get()]["campos"]
        return E.CAMPOS_CLIENTE if self.var_tipo.get() == "clientes" else E.CAMPOS_PRODUTO

    def _montar_paleta(self):
        for w in self.paleta.winfo_children():
            w.destroy()
        itens = [(rot, ("campo", chave)) for chave, rot in self._campos_disponiveis().items() if chave != "codigo_barras"]
        if self.var_tipo.get() == "cupom":
            itens += [("Lista de itens", ("itens", "")), ("Logo da empresa", ("logo", "")), ("Linha (separador)", ("linha", ""))]
        if self.var_tipo.get() in LD.DOCUMENTOS:
            itens += [("Logo da empresa", ("logo", "")), ("Linha (separador)", ("linha", ""))]
        if self.var_tipo.get() == "carne":
            itens.append(("Código de barras (desenho)", ("barras", "codigo")))
        if self.var_tipo.get() == "produtos":
            itens.append(("Código de barras (desenho)", ("barras", "codigo_barras")))
        itens.append(("Texto livre", ("texto", "")))
        cols = 3 if len(itens) > 8 and max(len(r) for r, _c in itens) <= 20 else 2  # nome comprido: 2 colunas, nada cortado
        for n, (rot, (tipo, campo)) in enumerate(itens):
            ttk.Button(self.paleta, text="+ " + rot, command=lambda t=tipo, c=campo: self.adicionar(t, c)).grid(
                row=n // cols, column=n % cols, sticky="ew", padx=2, pady=1)

    def _tipo_mudou(self):
        self.layout["tipo"] = self.var_tipo.get()
        self._montar_paleta()

    def _tamanho_mudou(self):
        try:
            larg, alt = float(self.var_larg.get().replace(",", ".")), float(self.var_alt.get().replace(",", "."))
        except ValueError:
            return
        tipo = self.var_tipo.get()
        limites = (40, 120, 40, 600) if tipo == "cupom" else (30, 300, 20, 300) if tipo in LD.DOCUMENTOS else (15, 300, 8, 300)
        if limites[0] <= larg <= limites[1] and limites[2] <= alt <= limites[3]:
            self.layout["largura_mm"], self.layout["altura_mm"] = larg, alt
            self.desenhar()

    def adicionar(self, tipo: str, campo: str):
        item = {"tipo": tipo, "x": 2, "y": 2, "w": min(40, self.layout["largura_mm"] - 4), "h": 8, "corpo": 10}
        if self._documento() and tipo in ("campo", "texto"):
            item.update(w=min(self.layout["largura_mm"] - 4, 120), h=6)
        if tipo == "itens":
            if any(c["tipo"] == "itens" for c in self.layout["campos"]):
                messagebox.showinfo("Editor", "O cupom já tem a lista de itens.", parent=self)
                return
            item.update(h=30, corpo=9)
        elif tipo == "logo":
            if any(c["tipo"] == "logo" for c in self.layout["campos"]):
                messagebox.showinfo("Editor", "O cupom já tem a logo.", parent=self)
                return
            item.update(w=20, h=20)
        elif tipo == "linha":
            item.update(w=self.layout["largura_mm"] - 4, h=1)
        elif tipo == "barras":
            item.update(campo=campo, h=10)
        elif tipo == "campo":
            item["campo"] = campo
        else:
            item["texto"] = "Texto"
        self.layout["campos"].append(item)
        self.sel = len(self.layout["campos"]) - 1
        self.desenhar()
        self._preencher_painel()

    def remover(self):
        if self.sel is not None:
            del self.layout["campos"][self.sel]
            self.sel = None
            self.desenhar()
            self._preencher_painel()

    def _preencher_painel(self):
        self._trava = True
        item = self.layout["campos"][self.sel] if self.sel is not None else None
        for chave in ("x", "y", "w", "h", "corpo"):
            self.vars[chave].set(f"{num_txt(item.get(chave, ''))}" if item and item.get(chave) != "" else "")
        self.var_neg.set(bool(item and item.get("negrito")))
        self.entrada_texto.grid_remove()
        self.cb_campo.grid_remove()
        self.var_alinha.set({"centro": "centro", "dir": "direita"}.get(item.get("alinha") if item else "", "esquerda"))
        if item and item["tipo"] == "texto":
            self.vars["texto"].set(item.get("texto", ""))
            self.entrada_texto.grid(row=7, column=0, columnspan=4, sticky="w", pady=(8, 0))
        elif item and item["tipo"] in ("campo", "barras"):
            nomes = self._campos_disponiveis()
            self.cb_campo.config(values=list(nomes.values()))
            self.var_campo.set(nomes.get(item.get("campo"), ""))
            self.cb_campo.grid()
        self._trava = False

    def _aplicar_painel(self):
        if getattr(self, "_trava", False) or self.sel is None:
            return
        item = self.layout["campos"][self.sel]
        try:
            for chave in ("x", "y", "w", "h", "corpo"):
                if self.vars[chave].get().strip():
                    item[chave] = max(-2000.0, min(2000.0, para_numero(self.vars[chave].get())))  # em milímetros: além disso é digitação errada
        except ValueError:
            return
        item["negrito"] = self.var_neg.get()
        if item["tipo"] in ("campo", "texto"):
            item["alinha"] = {"centro": "centro", "direita": "dir"}.get(self.var_alinha.get(), "esq")
        if item["tipo"] == "texto":
            item["texto"] = self.vars["texto"].get()
        elif item["tipo"] in ("campo", "barras") and self.var_campo.get():
            item["campo"] = next((k for k, v in self._campos_disponiveis().items() if v == self.var_campo.get()), item["campo"])
        self.desenhar()

    def _amostra(self) -> dict:
        tipo = self.layout.get("tipo")
        return AMOSTRA_CUPOM if tipo == "cupom" else LD.AMOSTRAS.get(tipo, AMOSTRA)

    # ---------- desenho e mouse ----------
    def _escala(self) -> float:
        return max(2.0, min(10.0, (self.tela.winfo_width() - 40) / self.layout["largura_mm"],
                            (self.tela.winfo_height() - 40) / self.layout["altura_mm"]))

    def desenhar(self):
        t = self.tela
        t.delete("all")
        esc = self._escala()
        ox = oy = 20
        t.create_rectangle(ox, oy, ox + self.layout["largura_mm"] * esc, oy + self.layout["altura_mm"] * esc, fill="#ffffff", outline="#8a949e")
        for n, c in enumerate(self.layout["campos"]):
            x0, y0 = ox + c["x"] * esc, oy + c["y"] * esc
            x1, y1 = x0 + c["w"] * esc, y0 + c["h"] * esc
            marcado = n == self.sel
            t.create_rectangle(x0, y0, x1, y1, outline=COR["verde_logo"] if marcado else "#c4cbd3", dash=None if marcado else (3, 3))
            if c["tipo"] == "linha":
                t.create_line(x0, y0, *((x1, y0) if c["w"] >= c["h"] else (x0, y1)), fill="#000")
                continue
            if c["tipo"] == "logo":
                t.create_text((x0 + x1) / 2, (y0 + y1) / 2, text="LOGO", fill="#8a949e")
                continue
            if c["tipo"] == "itens":
                px = max(6, round(float(c.get("corpo", 9)) * esc * 25.4 / 72))
                linhas = [f"{i['codigo']} {i['descricao']}\n{i['qtd']} x {i['preco']}" + " " * 6 + f"{i['total']:.2f}"
                          for i in AMOSTRA_CUPOM["itens"]]
                t.create_text(x0 + 1, y0, text="\n".join(linhas), anchor="nw", width=max(10, x1 - x0), font=("Courier", -px))
                if marcado:
                    t.create_rectangle(x1 - 7, y1 - 7, x1 + 1, y1 + 1, fill=COR["verde_logo"], outline="")
                continue
            if c["tipo"] == "barras":
                try:
                    mod = CB.modulos_para(self._amostra().get(c["campo"], "123"))
                except ValueError:
                    continue
                mw = (x1 - x0) / (len(mod) + 20)
                for ini, larg in CB.barras(mod):
                    t.create_rectangle(x0 + (ini + 10) * mw, y0, x0 + (ini + 10 + larg) * mw, y1, fill="#000", outline="")
            else:
                fonte = self._amostra()
                texto = c.get("texto", "") if c["tipo"] == "texto" else fonte.get(c.get("campo"), "")
                px = max(6, round(float(c.get("corpo", 9)) * esc * 25.4 / 72))
                ancora, ax = {"centro": ("n", (x0 + x1) / 2), "dir": ("ne", x1)}.get(c.get("alinha"), ("nw", x0 + 1))
                fnt = tkfont.Font(family="Helvetica", size=-px, weight="bold" if c.get("negrito") else "normal")
                texto = _caber(fnt, texto, max(10, x1 - x0 - 2), y1 - y0 + px * 0.3) if self._documento() else texto
                t.create_text(ax, y0, text=texto, anchor=ancora, width=max(10, x1 - x0), justify={"n": "center", "ne": "right"}.get(ancora, "left"),
                              font=("Helvetica", -px, "bold" if c.get("negrito") else "normal"))
            if marcado:
                t.create_rectangle(x1 - 7, y1 - 7, x1 + 1, y1 + 1, fill=COR["verde_logo"], outline="")

    def _item_em(self, px: float, py: float) -> int | None:
        esc = self._escala()
        for n in reversed(range(len(self.layout["campos"]))):
            c = self.layout["campos"][n]
            folga = 4 if min(c["w"], c["h"]) * esc < 8 else 0  # linha fina: aceita o clique um pouco ao lado
            if (20 + c["x"] * esc - folga <= px <= 20 + (c["x"] + c["w"]) * esc + folga
                    and 20 + c["y"] * esc - folga <= py <= 20 + (c["y"] + c["h"]) * esc + folga):
                return n
        return None

    def _clicar(self, e):
        esc = self._escala()
        if self.sel is not None:  # puxou o quadradinho do canto?
            c = self.layout["campos"][self.sel]
            fx, fy = 20 + (c["x"] + c["w"]) * esc, 20 + (c["y"] + c["h"]) * esc
            if abs(e.x - fx) <= 8 and abs(e.y - fy) <= 8:
                self.modo = "tamanho"
                return
        self.sel = self._item_em(e.x, e.y)
        self.modo = "mover" if self.sel is not None else None
        self.tela.focus_set()  # para as setas do teclado moverem o item
        if self.sel is not None:
            c = self.layout["campos"][self.sel]
            self.dx, self.dy = e.x - (20 + c["x"] * esc), e.y - (20 + c["y"] * esc)
        self.desenhar()
        self._preencher_painel()

    def empurrar(self, dx: int, dy: int, tamanho: bool = False) -> str:
        """Setas movem o item escolhido meio milímetro; Shift+setas mudam o tamanho (ajuste fino, sem o mouse)."""
        if self.sel is None:
            return "break"
        c = self.layout["campos"][self.sel]
        L, A = self.layout["largura_mm"], self.layout["altura_mm"]
        if tamanho:
            c["w"] = min(max(PASSO, c["w"] + dx * PASSO), L - c["x"])
            c["h"] = min(max(PASSO, c["h"] + dy * PASSO), A - c["y"])
        else:
            c["x"] = min(max(0, c["x"] + dx * PASSO), L - c["w"])
            c["y"] = min(max(0, c["y"] + dy * PASSO), A - c["h"])
        self.desenhar()
        self._preencher_painel()
        return "break"

    def _arrastar(self, e):
        if self.sel is None or not self.modo:
            return
        esc = self._escala()
        c = self.layout["campos"][self.sel]
        L, A = self.layout["largura_mm"], self.layout["altura_mm"]
        snap = lambda v: round(v / PASSO) * PASSO  # noqa: E731
        if self.modo == "mover":
            c["x"] = min(max(0, snap((e.x - self.dx - 20) / esc)), L - c["w"])
            c["y"] = min(max(0, snap((e.y - self.dy - 20) / esc)), A - c["h"])
        else:
            fina = c["tipo"] == "linha"  # linha: puxar só muda o comprimento (a espessura fica)
            if not fina or c["w"] >= c["h"]:
                c["w"] = min(max(3, snap((e.x - 20) / esc - c["x"])), L - c["x"])
            if not fina or c["h"] > c["w"]:
                c["h"] = min(max(2 if not fina else 3, snap((e.y - 20) / esc - c["y"])), A - c["y"])
        self.desenhar()
        self._preencher_painel()
