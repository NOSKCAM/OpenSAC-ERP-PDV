"""Relatórios: escolhe o relatório e o período; mostra na tela, salva em CSV ou imprime em PDF."""
import os
import tempfile
import tkinter as tk
from datetime import date, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Grade, Janela, abrir_arquivo, imprimir_arquivo
from opensac_terminal.telas.registro import _data_banco, _data_tela


def _zebrar(grade) -> None:
    """Configurações locais > Relatórios > Pré-visualização zebrada: desligada, as linhas ficam todas da mesma cor."""
    from opensac_terminal.opcoes_locais import opcao
    from opensac_terminal.telas.base import COR
    if not opcao("rel_zebrada"):
        grade.tag_configure("par", background=COR["card"])


def formatar(valor, tipo: str) -> str:
    if valor is None:
        return ""
    if tipo == "brl":
        return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if tipo == "data":
        return _data_tela(valor)
    return f"{valor:g}" if tipo == "num" else str(valor)


FORMAS = [("dinheiro", "Dinheiro"), ("pix", "PIX"), ("debito", "Cartão de débito"), ("credito", "Cartão de crédito"),
          ("cheque", "Cheque à vista"), ("cheque_pre", "Cheque pré-datado"), ("crediario", "Crediário")]
AGRUPAR = {"Por mês": "mes", "Por semana": "semana", "Por dia": "dia"}
# relatórios de vendas com filtros (Principal / Clientes / Produtos) e "agrupar por"
AGRUPAR_VENDAS = {"Data": "data", "Mês": "mes", "Produto": "produto", "Fabricante": "fabricante", "Grupo de produtos": "grupo",
                  "Vendedor": "vendedor", "Grupo de clientes": "grupo_clientes", "Cliente": "cliente",
                  "Localidade": "localidade", "UF": "uf", "País": "pais"}
AGRUPAR_COMISSAO = {"Vendedor": "vendedor", "Produto": "produto", "Venda": "venda"}
TODOS = "(todos)"
COLUNAS_CURTAS = {"codigo": 90, "unidade": 55}
ATALHOS_PERIODO = ["Hoje", "Esta semana", "Este mês", "Mês passado", "Últimos 30 dias", "Este ano"]


def periodo_do_atalho(nome: str, hoje: date | None = None) -> tuple[date, date]:
    hoje = hoje or date.today()
    if nome == "Hoje":
        return hoje, hoje
    if nome == "Esta semana":
        return hoje - timedelta(days=hoje.weekday()), hoje
    if nome == "Mês passado":
        fim = hoje.replace(day=1) - timedelta(days=1)
        return fim.replace(day=1), fim
    if nome == "Últimos 30 dias":
        return hoje - timedelta(days=29), hoje
    if nome == "Este ano":
        return hoje.replace(month=1, day=1), hoje
    return hoje.replace(day=1), hoje


def texto_totais(rel: dict) -> str:
    """Linha de totais: valores em R$, porcentagens com %, contagens e quantidades só o número."""
    cols = {c["chave"]: c for c in rel["colunas"]}

    def um(k, v):
        col = cols.get(k, {"rotulo": k.capitalize(), "tipo": "num"})
        if "%" in col["rotulo"]:
            return f"{col['rotulo'].replace(' %', '')}: {formatar(v, 'brl')} %"
        if col["tipo"] == "num":
            return f"{col['rotulo']}: {formatar(v, 'num')}"
        return f"{col['rotulo']}: R$ {formatar(v, 'brl')}"
    return "   ".join(um(k, v) for k, v in rel["totais"].items())


class JanelaRelatorioDaVenda(Janela):
    """Relatório de um registro só (Lucro bruto desta venda, Esta compra): mostra, imprime (PDF) e fecha."""
    AJUDA = "relatorios"

    def __init__(self, app, nome: str, registro_id: int, campo: str = "venda_id"):
        super().__init__(app, "Relatório", "980x480")
        self.nome, self.registro_id, self.campo = nome, registro_id, campo
        try:
            self.rel = app.api.relatorio(nome, **{campo: registro_id})
        except ErroApi as e:
            messagebox.showerror("Relatório", str(e))
            self.after(0, self.destroy)
            return
        rel = self.rel
        self.title(rel["titulo"])
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", side="bottom", padx=12, pady=(4, 10))
        ttk.Button(rodape, text="🖨 Imprimir", command=self.imprimir).pack(side="left")
        ttk.Button(rodape, text="✕ Fechar", command=self.destroy).pack(side="right")
        ttk.Label(self, text=rel["titulo"], font=(app.familia, 12, "bold")).pack(anchor="w", padx=14, pady=(12, 0))
        ttk.Label(self, text=rel["subtitulo"], style="Suave.TLabel", wraplength=940).pack(anchor="w", padx=14, pady=(0, 6))
        self.rotulo_total = ttk.Label(self, text=texto_totais(rel), font=(app.familia, 11, "bold"), anchor="e")
        self.rotulo_total.pack(fill="x", side="bottom", padx=14)
        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True, padx=12)
        cols = [(c["chave"], c["rotulo"], 260 if c["tipo"] == "texto" and c["chave"] == "descricao" else 80 if c["tipo"] == "texto" else 90,
                 "w" if c["tipo"] == "texto" else "e", c["chave"] == "descricao") for c in rel["colunas"]]
        from opensac_terminal.telas.base import montar_grade
        self.grade = montar_grade(corpo, cols)
        _zebrar(self.grade)
        self.grade.pack(fill="both", expand=True)
        for l in rel["linhas"]:
            self.grade.insert("", "end", values=[formatar(l[c["chave"]], c["tipo"]) for c in rel["colunas"]])
        self.bind("<Control-p>", lambda _e: (self.imprimir(), "break")[1])

    def imprimir(self) -> str | None:
        try:
            dados = self.app.api.relatorio_arquivo(self.nome, "pdf", **{self.campo: self.registro_id})
        except ErroApi as e:
            messagebox.showerror("Relatório", str(e), parent=self)
            return None
        caminho = os.path.join(tempfile.gettempdir(), f"opensac-{self.nome}-{self.registro_id}.pdf")
        Path(caminho).write_bytes(dados)
        try:
            imprimir_arquivo(caminho)
        except OSError:
            abrir_arquivo(caminho)
        return caminho


class JanelaRelatorios(Janela):
    AJUDA = "relatorios"
    ATALHOS_TELA = [("Enter", "Gerar o relatório"), ("Ctrl + P", "Imprimir (PDF)")]

    def __init__(self, app, abrir: str = "", extra: dict | None = None, titulo: str = "Relatórios"):
        super().__init__(app, titulo, "1260x720")
        self.extra_fixo = {k: v for k, v in (extra or {}).items() if v not in (None, "", False)}  # ex.: só de um cliente
        self.minsize(760, 440)
        try:
            self.catalogo = app.api.relatorios()
        except ErroApi as e:
            messagebox.showerror("Relatórios", str(e))
            self.after(0, self.destroy)
            return
        self.rel: dict | None = None
        topo = ttk.Frame(self, style="Card.TFrame", padding=8)
        topo.pack(fill="x", padx=12, pady=(14, 6))
        self._topo = topo
        ttk.Label(topo, text="Relatório", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(topo, text="De", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w", padx=12)
        ttk.Label(topo, text="Até", style="CardSuave.TLabel").grid(row=0, column=2, sticky="w")
        hoje = date.today()
        self.cb = ttk.Combobox(topo, state="readonly", width=36, values=[c["titulo"] for c in self.catalogo])
        nomes = [c["nome"] for c in self.catalogo]
        self.cb.current(nomes.index(abrir) if abrir in nomes else 0)
        self.cb.grid(row=1, column=0)
        self.cb.bind("<<ComboboxSelected>>", lambda _e: self._periodo_habilitado())
        self.var_de = tk.StringVar(value=hoje.replace(day=1).strftime("%d/%m/%Y"))
        self.var_ate = tk.StringVar(value=hoje.strftime("%d/%m/%Y"))
        self.e_de = ttk.Entry(topo, textvariable=self.var_de, width=11)
        self.e_de.grid(row=1, column=1, padx=12)
        self.e_ate = ttk.Entry(topo, textvariable=self.var_ate, width=11)
        self.e_ate.grid(row=1, column=2)
        ttk.Button(topo, text="Gerar", style="Primario.TButton", command=self.gerar).grid(row=1, column=3, padx=12)
        ttk.Button(topo, text="CSV", command=self.salvar_csv, takefocus=0).grid(row=1, column=4)
        ttk.Button(topo, text="🖨 Imprimir", command=self.imprimir, takefocus=0).grid(row=1, column=5, padx=(6, 0))
        ttk.Label(topo, text="Atalho de período", style="CardSuave.TLabel").grid(row=0, column=6, sticky="w", padx=(12, 0))
        self.cb_atalho = ttk.Combobox(topo, state="readonly", width=15, values=ATALHOS_PERIODO)
        self.cb_atalho.grid(row=1, column=6, padx=(12, 0))
        self.cb_atalho.bind("<<ComboboxSelected>>", lambda _e: self.atalho(self.cb_atalho.get()))
        # opções dos relatórios por forma de pagamento: quais formas e como agrupar
        self.opcoes = ttk.Frame(self, padding=(8, 4))
        self.vars_forma = {k: tk.BooleanVar(value=True) for k, _ in FORMAS}
        for k, nome in FORMAS:
            ttk.Checkbutton(self.opcoes, text=nome, variable=self.vars_forma[k]).pack(side="left", padx=4)
        self.cb_agrupar = ttk.Combobox(self.opcoes, state="readonly", width=11, values=list(AGRUPAR))
        self.cb_agrupar.current(0)
        self.cb_agrupar.pack(side="right")
        ttk.Label(self.opcoes, text="Agrupar", style="Suave.TLabel").pack(side="right", padx=6)
        self._montar_filtros()
        corpo = ttk.Frame(self, style="Card.TFrame", padding=6)
        self._corpo = corpo
        corpo.pack(fill="both", expand=True, padx=12, pady=6)
        self.arvore = Grade(corpo, show="headings", selectmode="browse")
        _zebrar(self.arvore)
        rolagem = ttk.Scrollbar(corpo, orient="vertical", command=self.arvore.yview)
        self.arvore.configure(yscrollcommand=rolagem.set)
        self.arvore.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")
        self.rotulo = ttk.Label(self, text="", style="Suave.TLabel", anchor="w")
        self.rotulo.pack(fill="x", padx=14, pady=(0, 2))
        self.rotulo_total = ttk.Label(self, text="", font=(app.familia, 11, "bold"), anchor="e", justify="right", wraplength=1200)
        self.rotulo_total.pack(fill="x", padx=14, pady=(0, 10))
        self.bind("<Return>", lambda _e: self.gerar())
        self.bind("<Control-p>", lambda _e: (self.imprimir(), "break")[1])
        self._periodo_habilitado()

    def botao_extra(self, texto: str, comando) -> None:
        """Um botão a mais na barra, para quem abre a janela com um relatório próprio."""
        ttk.Button(self._topo, text=texto, command=comando, takefocus=0).grid(row=2, column=0, sticky="w", pady=(6, 0))

    def _montar_filtros(self):
        """Filtros dos relatórios de vendas, nas 3 páginas do original: Principal, Clientes e Produtos."""
        self.filtros = ttk.Frame(self, padding=(8, 2))
        linha = self.linha_agrupar = ttk.Frame(self.filtros)
        linha.pack(fill="x")
        ttk.Label(linha, text="Agrupar por", style="Suave.TLabel").pack(side="left")
        self.cb_agrupar_vendas = ttk.Combobox(linha, state="readonly", width=18, values=list(AGRUPAR_VENDAS))
        self.cb_agrupar_vendas.current(1)
        self.cb_agrupar_vendas.pack(side="left", padx=6)
        abas = self.abas_filtro = ttk.Notebook(self.filtros)
        abas.pack(fill="x", pady=(4, 0))
        self.vars_filtro: dict[str, tk.StringVar] = {}
        self.cb_vendedor_f = self.cb_cliente_f = None

        def pagina(nome, campos):
            f = ttk.Frame(abas, padding=6)
            abas.add(f, text=nome)
            for n, (chave, rotulo, largura) in enumerate(campos):
                ttk.Label(f, text=rotulo, style="Suave.TLabel").grid(row=0, column=n, sticky="w", padx=(0, 10))
                var = self.vars_filtro.setdefault(chave, tk.StringVar(value=TODOS if chave.endswith("_id") else ""))
                if chave.endswith("_id"):
                    w = ttk.Combobox(f, textvariable=var, state="readonly", width=largura, values=[TODOS])
                    setattr(self, "cb_vendedor_f" if chave == "vendedor_id" else "cb_cliente_f", w)
                else:
                    w = ttk.Entry(f, textvariable=var, width=largura)
                w.grid(row=1, column=n, sticky="w", padx=(0, 10))
        pagina("Principal", [("vendedor_id", "Vendedor", 28)])
        pagina("Clientes", [("cliente_id", "Cliente", 30), ("grupo_clientes", "Grupo", 16), ("localidade", "Localidade", 18),
                            ("uf", "UF", 4), ("pais", "País", 12)])
        pagina("Produtos", [("produto", "Código do produto", 16), ("fabricante", "Fabricante", 18), ("grupo", "Grupo", 18)])
        self._pessoas_carregadas = False

    def _carregar_pessoas_filtro(self):
        """Vendedores e clientes só são buscados quando um relatório com filtros é escolhido."""
        if self._pessoas_carregadas:
            return
        self._pessoas_carregadas = True
        for papel, cb in (("vendedor", self.cb_vendedor_f), ("cliente", self.cb_cliente_f)):
            try:
                lista = self.app.api.localizar_pessoas(papel)
            except ErroApi:
                continue
            cb.configure(values=[TODOS] + [f"{p['id']} · {p['nome']}" for p in lista])

    def _filtros_escolhidos(self) -> dict:
        extra = {}
        for chave, var in self.vars_filtro.items():
            valor = var.get().strip()
            if not valor or valor == TODOS:
                continue
            extra[chave] = valor.split(" · ", 1)[0] if chave.endswith("_id") else valor
        return extra

    def _item(self) -> dict:
        return self.catalogo[self.cb.current()]

    def _periodo_habilitado(self):
        estado = ["!disabled"] if self._item()["periodo"] else ["disabled"]
        self.e_de.state(estado)
        self.e_ate.state(estado)
        self.cb_atalho.state(estado)
        if self._item().get("opcoes"):
            self.opcoes.pack(fill="x", padx=12, before=self._corpo)
            self.cb_agrupar.state(["!disabled"] if self._item()["nome"] == "recebimentos" else ["disabled"])
        else:
            self.opcoes.pack_forget()
        if self._item().get("filtros"):
            mapa = AGRUPAR_COMISSAO if self._item()["nome"] == "comissao" else AGRUPAR_VENDAS
            if self.cb_agrupar_vendas.get() not in mapa:
                self.cb_agrupar_vendas.set(next(iter(mapa)) if mapa is AGRUPAR_COMISSAO else "Mês")
            self.cb_agrupar_vendas.configure(values=list(mapa))
            if self._item().get("agrupar", True):
                self.linha_agrupar.pack(fill="x", before=self.abas_filtro)
            else:
                self.linha_agrupar.pack_forget()
            self.filtros.pack(fill="x", padx=12, before=self._corpo)
            self._carregar_pessoas_filtro()
        else:
            self.filtros.pack_forget()

    def atalho(self, nome: str) -> bool:
        de, ate = periodo_do_atalho(nome)
        self.var_de.set(de.strftime("%d/%m/%Y"))
        self.var_ate.set(ate.strftime("%d/%m/%Y"))
        return self.gerar()

    def _extra(self) -> dict:
        """Opções do relatório por forma de pagamento (vazio nos outros)."""
        if self._item().get("filtros"):
            mapa = AGRUPAR_COMISSAO if self._item()["nome"] == "comissao" else AGRUPAR_VENDAS
            agrupar = {"agrupar": mapa[self.cb_agrupar_vendas.get()]} if self._item().get("agrupar", True) else {}
            return {**self.extra_fixo, **agrupar, **self._filtros_escolhidos()}
        if not self._item().get("opcoes"):
            return dict(self.extra_fixo)
        marcadas = [k for k, v in self.vars_forma.items() if v.get()]
        return {"formas": ",".join(marcadas), "agrupar": AGRUPAR[self.cb_agrupar.get()]}

    def _datas(self) -> tuple[str, str]:
        return _data_banco(self.var_de.get()), _data_banco(self.var_ate.get())

    def gerar(self) -> bool:
        de, ate = self._datas()
        try:
            self.rel = self.app.api.relatorio(self._item()["nome"], de, ate, **self._extra())
        except ErroApi as e:
            messagebox.showerror("Relatórios", str(e), parent=self)
            return False
        rel = self.rel
        chaves = [c["chave"] for c in rel["colunas"]]
        self.arvore.delete(*self.arvore.get_children())
        self.arvore.configure(columns=chaves)
        for c in rel["colunas"]:
            anc = "w" if c["tipo"] == "texto" else "center" if c["tipo"] == "data" else "e"
            self.arvore.heading(c["chave"], text=c["rotulo"], anchor=anc)
            curta = c["chave"] in COLUNAS_CURTAS  # código e unidade não esticam: o espaço vai para o nome
            self.arvore.column(c["chave"], width=(100 if len(chaves) > 7 else 110) if c["tipo"] != "texto" else COLUNAS_CURTAS.get(c["chave"], 220),
                               minwidth=50 if curta else 70, anchor=anc, stretch=c["tipo"] == "texto" and not curta)
        for l in rel["linhas"]:
            self.arvore.insert("", "end", values=[formatar(l[c["chave"]], c["tipo"]) for c in rel["colunas"]])
        self.after(50, self.arvore._posicionar)
        mais = rel.get("total_linhas")
        self.rotulo.config(text=f"{rel['subtitulo']} · " + (f"mostrando as {len(rel['linhas'])} primeiras de {mais} linhas (totais, PDF e CSV são do relatório inteiro)"
                                                           if mais else f"{len(rel['linhas'])} linha(s)"))
        self.rotulo_total.config(text=texto_totais(rel))
        return True

    def _arquivo(self, formato: str) -> bytes | None:
        de, ate = self._datas()
        try:
            return self.app.api.relatorio_arquivo(self._item()["nome"], formato, de, ate, **self._extra())
        except ErroApi as e:
            messagebox.showerror("Relatórios", str(e), parent=self)
            return None

    def salvar_csv(self, destino: str | None = None) -> str | None:
        dados = self._arquivo("csv")
        if dados is None:
            return None
        destino = destino or filedialog.asksaveasfilename(parent=self, defaultextension=".csv", initialfile=f"{self._item()['nome']}.csv")
        if not destino:
            return None
        Path(destino).write_bytes(dados)
        messagebox.showinfo("Relatórios", f"Salvo em {destino}", parent=self)
        return destino

    def imprimir(self) -> str | None:
        dados = self._arquivo("pdf")
        if dados is None:
            return None
        caminho = os.path.join(tempfile.gettempdir(), f"opensac-relatorio-{self._item()['nome']}.pdf")
        Path(caminho).write_bytes(dados)
        try:
            imprimir_arquivo(caminho)
        except OSError:
            abrir_arquivo(caminho)
        return caminho
