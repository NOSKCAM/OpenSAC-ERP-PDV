"""Ferramentas comuns de toda tabela (Grade): ordenar por até 3 campos, filtro personalizado, mostrar todos,
contar registros e exportar para arquivo texto (CSV).

Abre com o botão direito na tabela ou Shift+F10 / tecla Menu. Trabalha só com as linhas que a tela já carregou
(nada novo é buscado no servidor): o filtro apenas esconde linhas (Treeview.detach) e “Mostrar todos” as devolve.
Tabelas cujos itens são guardados pela posição da linha (venda, compra, estoque: `ordenavel = False`) ficam só
com Contar e Exportar, para não trocar a ordem dos itens.
"""
import csv
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from opensac_terminal.filtro_lista import COMPARACOES, passa, valor_comparavel


# ---------- cadastros: o mesmo Filtro/Ordenar sobre os registros da janela ----------
class ConjuntoRegistros:
    """Faz um cadastro (uma ficha por vez, com navegação) parecer uma tabela para as janelas Ordenar e Filtro.
    A janela precisa ter `filtro_registros`, `ordem_registros`, `filtrar()` (que aplica os dois) e `rotulo_pos`."""
    ordenavel = True

    def __init__(self, janela, campos: list[tuple[str, str]]):
        self.janela, self.campos = janela, dict(campos)

    def _colunas(self):
        return list(self.campos)

    def heading(self, coluna, _opcao="text"):
        return self.campos[coluna]

    def winfo_toplevel(self):
        return self.janela

    def linhas(self) -> list[dict]:
        """Registros da janela como estão (com filtro e ordem), para o Assistente de relatórios."""
        return [{c: "" if r.get(c) is None else str(r.get(c)) for c in self.campos} for r in self.janela.registros]

    @property
    def _filtro(self):
        return self.janela.filtro_registros

    @property
    def _ordem_multi(self):
        return self.janela.ordem_registros

    def aplicar(self, filtro=..., ordem=...) -> tuple[int, int]:
        if filtro is not ...:
            self.janela.filtro_registros = filtro
        if ordem is not ...:
            self.janela.ordem_registros = ordem
        self.janela.pos = 0
        self.janela.filtrar()
        return len(self.janela.registros), len(self.janela.todos)


# ---------- operações na tabela ----------
def _titulos(grade) -> dict:
    return {c: (grade.heading(c, "text") or c) for c in grade._colunas()}


def _linha(grade, iid) -> dict:
    cols = tuple(grade.tk.splitlist(grade.cget("columns"))) if isinstance(grade.cget("columns"), str) else tuple(grade.cget("columns"))
    vals = grade.item(iid, "values")
    return {c: (vals[n] if n < len(vals) else "") for n, c in enumerate(cols)}


def todas_linhas(grade) -> list:
    """Visíveis + escondidas pelo filtro, na ordem atual."""
    return list(grade.get_children("")) + [i for i in getattr(grade, "_ocultas", []) if grade.exists(i)]


def ordenar(grade, chaves: list[tuple[str, bool]]) -> None:
    """chaves: [(coluna, decrescente)], a primeira manda; as outras desempatam."""
    if isinstance(grade, ConjuntoRegistros):
        grade.aplicar(ordem=chaves)
        return
    linhas = list(grade.get_children(""))
    for coluna, desc in reversed([k for k in chaves if k[0]]):
        linhas.sort(key=lambda i, c=coluna: valor_comparavel(_linha(grade, i).get(c, "")), reverse=desc)
    for n, iid in enumerate(linhas):
        grade.move(iid, "", n)
        tags = [t for t in grade.item(iid, "tags") if t not in ("par", "impar")] + ["par" if n % 2 else "impar"]
        grade.item(iid, tags=tags)
    grade._ordem_multi = chaves


def filtrar(grade, condicoes: list[dict], modo: str = "E") -> tuple[int, int]:
    """Esconde as linhas que não passam. Devolve (visíveis, total)."""
    if isinstance(grade, ConjuntoRegistros):
        return grade.aplicar(filtro=(condicoes, modo) if condicoes else None)
    mostrar_todos(grade, manter_filtro=True)
    ocultas = []
    for iid in list(grade.get_children("")):
        if not passa(_linha(grade, iid), condicoes, modo):
            ocultas.append((grade.index(iid), iid))
    for _pos, iid in ocultas:
        grade.detach(iid)
    grade._ocultas = [i for _p, i in ocultas]
    grade._posicoes_ocultas = {i: p for p, i in ocultas}
    grade._filtro = (condicoes, modo) if condicoes else None
    return len(grade.get_children("")), len(grade.get_children("")) + len(ocultas)


def mostrar_todos(grade, manter_filtro: bool = False) -> int:
    if isinstance(grade, ConjuntoRegistros):
        return grade.aplicar(filtro=None)[0]
    pos = getattr(grade, "_posicoes_ocultas", {})
    for iid in sorted(getattr(grade, "_ocultas", []), key=lambda i: pos.get(i, 0)):
        if grade.exists(iid):
            grade.reattach(iid, "", pos.get(iid, "end"))
    grade._ocultas, grade._posicoes_ocultas = [], {}
    if not manter_filtro:
        grade._filtro = None
    return len(grade.get_children(""))


def exportar_csv(grade, caminho: str, colunas: list[str] | None = None) -> int:
    """Linhas visíveis (as filtradas) no formato que o Excel abre (; e UTF-8 com BOM). Devolve quantas linhas."""
    titulos = _titulos(grade)
    colunas = colunas or list(titulos)
    linhas = [i for i in grade.get_children("") if i != "nova"]  # "nova" = linha de digitação da venda
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([titulos.get(c, c) for c in colunas])
        for iid in linhas:
            d = _linha(grade, iid)
            # célula começando com = + - @ vira texto no Excel (evita fórmula maliciosa)
            w.writerow([("'" + v) if (v := str(d.get(c, ""))) and v[0] in "=+-@" and not re.fullmatch(r"-[\d.,]+", v) else v
                        for c in colunas])
    return len(linhas)


# ---------- janelas ----------
class _Dialogo(tk.Toplevel):
    def __init__(self, grade, titulo: str):
        super().__init__(grade.winfo_toplevel())
        self.grade = grade
        self.title(titulo)
        self.transient(grade.winfo_toplevel())
        self.resizable(False, False)
        self.corpo = ttk.Frame(self, padding=12)
        self.corpo.pack(fill="both", expand=True)
        self.titulos = _titulos(grade)
        self.por_titulo = {t: c for c, t in self.titulos.items()}
        self.bind("<Escape>", lambda _e: self.destroy())

    def rodape(self, ok_texto: str, ok):
        r = ttk.Frame(self.corpo)
        r.grid(row=99, column=0, columnspan=6, sticky="e", pady=(12, 0))
        ttk.Button(r, text=ok_texto, style="Primario.TButton", command=ok).pack(side="left", padx=(0, 8))
        ttk.Button(r, text="Cancelar", command=self.destroy).pack(side="left")
        self.bind("<Return>", lambda _e: ok())


class DialogoOrdenar(_Dialogo):
    def __init__(self, grade):
        super().__init__(grade, "Ordenar")
        opcoes = [""] + list(self.titulos.values())
        atuais = getattr(grade, "_ordem_multi", [])
        self.campos = []
        for n, rotulo in enumerate(("Ordenar por", "Depois por", "Depois por")):
            ttk.Label(self.corpo, text=rotulo).grid(row=n, column=0, sticky="w", pady=3)
            var = tk.StringVar(value=self.titulos.get(atuais[n][0], "") if n < len(atuais) else "")
            cb = ttk.Combobox(self.corpo, textvariable=var, values=opcoes, state="readonly", width=24)
            cb.grid(row=n, column=1, padx=6)
            desc = tk.BooleanVar(value=atuais[n][1] if n < len(atuais) else False)
            ttk.Checkbutton(self.corpo, text="decrescente", variable=desc).grid(row=n, column=2, sticky="w")
            self.campos.append((var, desc))
            if n == 0:
                cb.focus_set()
        self.rodape("Ordenar", self.ok)

    def ok(self):
        chaves = [(self.por_titulo[v.get()], d.get()) for v, d in self.campos if v.get()]
        if chaves:
            ordenar(self.grade, chaves)
        self.destroy()


class DialogoFiltro(_Dialogo):
    LINHAS = 4

    def __init__(self, grade):
        super().__init__(grade, "Filtro personalizado")
        atual = getattr(grade, "_filtro", None) or ([], "E")
        ttk.Label(self.corpo, text="Mostrar só as linhas em que:").grid(row=0, column=0, columnspan=5, sticky="w")
        self.linhas = []
        for n in range(self.LINHAS):
            c = atual[0][n] if n < len(atual[0]) else {}
            nao = tk.BooleanVar(value=bool(c.get("nao")))
            col = tk.StringVar(value=self.titulos.get(c.get("coluna"), ""))
            comp = tk.StringVar(value=c.get("comparacao", "contém"))
            val = tk.StringVar(value=c.get("valor", ""))
            r = n + 1
            cb = ttk.Combobox(self.corpo, textvariable=col, values=[""] + list(self.titulos.values()), state="readonly", width=18)
            cb.grid(row=r, column=0, pady=3)
            ttk.Checkbutton(self.corpo, text="NÃO", variable=nao).grid(row=r, column=1, padx=4)
            ttk.Combobox(self.corpo, textvariable=comp, values=COMPARACOES, state="readonly", width=15).grid(row=r, column=2, padx=4)
            ttk.Entry(self.corpo, textvariable=val, width=20).grid(row=r, column=3)
            self.linhas.append((col, nao, comp, val))
            if n == 0:
                cb.focus_set()
        self.modo = tk.StringVar(value=atual[1])
        m = ttk.Frame(self.corpo)
        m.grid(row=self.LINHAS + 1, column=0, columnspan=5, sticky="w", pady=(8, 0))
        ttk.Radiobutton(m, text="Todas as condições (E)", value="E", variable=self.modo).pack(side="left")
        ttk.Radiobutton(m, text="Qualquer uma (OU)", value="OU", variable=self.modo).pack(side="left", padx=12)
        self.rodape("Filtrar", self.ok)

    def condicoes(self) -> list[dict]:
        return [{"coluna": self.por_titulo[col.get()], "nao": nao.get(), "comparacao": comp.get(), "valor": val.get()}
                for col, nao, comp, val in self.linhas if col.get()]

    def ok(self):
        vis, total = filtrar(self.grade, self.condicoes(), self.modo.get())
        avisar(self.grade, f"Filtro: {vis} de {total} registro(s).")
        self.destroy()


class DialogoFiltrarPor(_Dialogo):
    """Filtrar por grupo, fabricante, localidade… (Ferramentas do original): escolhe um da lista e mostra só os registros dele."""

    def __init__(self, grade, titulo: str, opcoes: list[str], coluna: str, condicao=None):
        super().__init__(grade, titulo)
        self.coluna, self.condicao = coluna, condicao or (lambda v: {"comparacao": "igual a", "valor": v})
        self.valor = tk.StringVar()
        ttk.Label(self.corpo, text="Mostrar só:").grid(row=0, column=0, sticky="w")
        cb = ttk.Combobox(self.corpo, textvariable=self.valor, values=opcoes, state="readonly", width=32)
        cb.grid(row=1, column=0, sticky="ew", pady=4)
        cb.focus_set()
        self.rodape("Filtrar", self.ok)

    def ok(self):
        if self.valor.get():
            vis, total = filtrar(self.grade, [{"coluna": self.coluna, **self.condicao(self.valor.get())}])
            avisar(self.grade, f"Filtro: {vis} de {total} registro(s).")
        self.destroy()


MESES = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro")


def filtrar_por(janela, conjunto, titulo: str, coluna: str):
    """Abre o DialogoFiltrarPor com os valores que existem nos registros (aniversário: os meses)."""
    if not janela.sair_da_edicao():
        return None
    if coluna == "data_nascimento":
        return DialogoFiltrarPor(conjunto, titulo, list(MESES), coluna,
                                 lambda m: {"comparacao": "contém", "valor": f"/{MESES.index(m) + 1:02d}/"})
    opcoes = sorted({str(r.get(coluna)).strip() for r in janela.todos if str(r.get(coluna) or "").strip()}, key=str.casefold)
    return DialogoFiltrarPor(conjunto, titulo, opcoes, coluna)


def avisar(grade, texto: str) -> None:
    """Mensagem na barra da janela quando ela tem uma (rotulo/rotulo_pos), senão numa caixinha."""
    janela = grade.winfo_toplevel()
    for nome in ("rotulo_status", "rotulo_pos", "rotulo"):
        r = getattr(janela, nome, None)
        if isinstance(r, (ttk.Label, tk.Label)) and r.winfo_exists():
            r.config(text=texto)
            return
    messagebox.showinfo("Lista", texto, parent=janela)


def contar(grade) -> tuple[int, int]:
    vis = len(grade.get_children(""))
    total = vis + len([i for i in getattr(grade, "_ocultas", []) if grade.exists(i)])
    messagebox.showinfo("Contar registros", f"{vis} registro(s) na lista" + (f" (de {total}, com filtro)" if total != vis else "") + ".",
                        parent=grade.winfo_toplevel())
    return vis, total


def exportar(grade, colunas: list[str] | None = None) -> str | None:
    """Exportar dados: marca os campos (colunas) e grava o arquivo texto (manual: Seleção de campos)."""
    if colunas is None:
        from opensac_terminal.telas import exportar as dialogo
        titulos = _titulos(grade)
        resultado = dialogo.perguntar(grade.winfo_toplevel(), grade.winfo_toplevel().title(), list(titulos.items()),
                                      com_padrao=False, quantos=len([i for i in grade.get_children("") if i != "nova"]))
        if not resultado:
            return None
        colunas = [c for c, _r in resultado[1]]
    caminho = filedialog.asksaveasfilename(parent=grade.winfo_toplevel(), title="Exportar lista para arquivo texto",
                                           defaultextension=".csv", filetypes=[("Arquivo texto (CSV, abre no Excel)", "*.csv")])
    if not caminho:
        return None
    try:
        n = exportar_csv(grade, caminho, colunas)
    except OSError as e:
        messagebox.showerror("Exportar", f"Não consegui gravar o arquivo: {e}", parent=grade.winfo_toplevel())
        return None
    avisar(grade, f"{n} linha(s) exportada(s) para {caminho}")
    return caminho


def _visiveis(grade) -> list[dict]:
    if hasattr(grade, "linhas"):  # cadastro (ConjuntoRegistros)
        return grade.linhas()
    return [_linha(grade, i) for i in grade.get_children("") if i != "nova"]


def relatorio_da_lista(grade, colunas: list[str], titulo: str = "") -> dict:
    """Assistente de relatórios: as linhas visíveis (já filtradas e ordenadas) só com as colunas marcadas."""
    titulos = _titulos(grade)
    linhas = _visiveis(grade)
    return {"titulo": titulo or grade.winfo_toplevel().title(), "subtitulo": "Lista da tela (filtro e ordem atuais)",
            "colunas": [{"chave": c, "rotulo": titulos.get(c, c), "tipo": "texto"} for c in colunas],
            "linhas": [{c: d.get(c, "") for c in colunas} for d in linhas], "totais": {}}


def assistente_relatorios(grade, colunas: list[str] | None = None, abrir=None) -> str | None:
    """Marca os campos e imprime (PDF) a lista como está na tela: listagem simples, sem agrupamento (como no original)."""
    import tempfile

    from opensac_core.relatorios_gerais import para_pdf
    janela = grade.winfo_toplevel()
    if colunas is None:
        from opensac_terminal.telas import exportar as dialogo
        resultado = dialogo.perguntar(janela, f"Assistente de relatórios · {janela.title()}", list(_titulos(grade).items()),
                                      com_padrao=False, quantos=len(_visiveis(grade)))
        if not resultado:
            return None
        colunas = [c for c, _r in resultado[1]]
    app = getattr(janela, "app", None)
    empresa = (getattr(app, "prefs", None) or {}).get("empresa_nome") or "OpenSAC"
    try:
        dados = para_pdf(relatorio_da_lista(grade, colunas), empresa)
        with tempfile.NamedTemporaryFile("wb", suffix=".pdf", prefix="opensac_lista_", delete=False) as f:
            f.write(dados)
    except OSError as e:
        messagebox.showerror("Assistente de relatórios", f"Não consegui gerar o relatório: {e}", parent=janela)
        return None
    if abrir is None:
        from opensac_terminal.telas.base import abrir_arquivo as abrir
    abrir(f.name)
    return f.name


def _menu_registro(m: tk.Menu, grade) -> None:
    """Menu Registro das telas em lista (manual: Primeiro, Anterior, Próximo, Último, Novo, Alterar, Excluir, Atualizar)."""
    janela = grade.winfo_toplevel()
    for rotulo, onde, tecla in (("Primeiro", "primeiro", "Ctrl+Home"), ("Anterior", "anterior", "Ctrl+PgUp"),
                                ("Próximo", "proximo", "Ctrl+PgDn"), ("Último", "ultimo", "Ctrl+End")):
        m.add_command(label=rotulo, accelerator=tecla, command=lambda o=onde: grade.navegar(o))
    m.add_separator()
    for rotulo, nomes in (("Novo", ("novo", "nova")), ("Alterar", ("alterar", "editar", "renomear")), ("Excluir", ("excluir",)),
                          ("Atualizar", ("carregar", "atualizar"))):
        acao = next((getattr(janela, n) for n in nomes if callable(getattr(janela, n, None))), None)
        if acao:
            m.add_command(label=rotulo, command=acao)
    m.add_separator()


def menu_ferramentas(grade, x: int | None = None, y: int | None = None) -> tk.Menu:
    """Menu do botão direito / Shift+F10 de qualquer tabela."""
    m = tk.Menu(grade, tearoff=0)
    if getattr(grade, "_registro", lambda: False)():
        _menu_registro(m, grade)
    linha = (grade.selection() or ("",))[0]
    if getattr(grade, "ficha_produto", None) and linha not in ("", "nova"):
        m.add_command(label="Cadastro do produto", command=lambda: grade.ficha_produto(linha))
        m.add_separator()
    if grade.ordenavel:
        m.add_command(label="Ordenar (até 3 campos)…", command=lambda: DialogoOrdenar(grade))
        m.add_command(label="Filtro personalizado…", command=lambda: DialogoFiltro(grade))
        m.add_command(label="Mostrar todos (tirar o filtro)", command=lambda: avisar(grade, f"{mostrar_todos(grade)} registro(s)."),
                      state="normal" if getattr(grade, "_ocultas", []) or getattr(grade, "_filtro", None) else "disabled")
        m.add_separator()
    if hasattr(grade, "restaurar_colunas_padrao"):
        m.add_command(label="Restaurar colunas", command=grade.restaurar_colunas_padrao)
    m.add_command(label="Contar registros", command=lambda: contar(grade))
    m.add_command(label="Assistente de relatórios (imprimir a lista)…", command=lambda: assistente_relatorios(grade))
    m.add_command(label="Exportar para arquivo texto (CSV)…", command=lambda: exportar(grade))
    if x is None:
        x, y = grade.winfo_rootx() + 40, grade.winfo_rooty() + 40
    m.tk_popup(x, y)
    return m
