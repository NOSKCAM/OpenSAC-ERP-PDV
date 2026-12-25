"""Localizar cliente / vendedor (botão … ao lado do campo, como no original).

Escolhe o campo (nome, nome usual, CPF/CNPJ, inscrições, identidade, telefones, e-mail) e o jeito de comparar
(começa com, igual a, termina com, contém, contém as partes). Duplo clique ou Enter escolhe.
"""
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal.cliente import ErroApi
from opensac_terminal.opcoes_locais import opcao
from opensac_terminal.telas.base import (
    Janela,
    lembrar_campos,
    ler_config,
    montar_grade,
    quadro,
)
from opensac_terminal.telas.registro import OPERADOR_PADRAO, OPERADORES, corresponde

CAMPOS = [("nome", "Nome"), ("nome_usual", "Nome usual"), ("documento", "CPF / CNPJ"), ("ie", "Inscrição estadual"),
          ("im", "Inscrição municipal"), ("ie", "Identidade (RG)"), ("telefones", "Telefones"), ("emails", "E-mail"),
          ("localidade", "Localidade")]
OPCIONAIS = [("nome_usual", "Nome usual", 150), ("documento", "CPF / CNPJ", 140), ("ie", "Inscr. estadual", 120),
             ("im", "Inscr. municipal", 120), ("telefones", "Telefones", 140), ("emails", "E-mail", 160),
             ("localidade", "Localidade", 140), ("endereco", "Logradouro e nº", 180), ("complemento", "Complemento", 110),
             ("bairro", "Bairro", 120), ("cep", "CEP", 85), ("uf", "UF", 40), ("pais", "País", 90), ("vinculado", "Vendedor vinculado", 150), ("funcao", "Função", 150), ("ativo", "Ativo", 50)]
def _valor_pessoa(p: dict, chave: str) -> str:
    if chave == "ativo":
        return "sim" if p.get("ativo", 1) else "não"
    return p.get(chave) or ""


def _com_rolagem(grade, mestre) -> None:
    """Barra vertical e horizontal: com todos os campos do original marcados, as colunas não cabem na janela."""
    grade.rolavel = True
    vertical = ttk.Scrollbar(mestre, orient="vertical", command=grade.yview)
    horizontal = ttk.Scrollbar(mestre, orient="horizontal", command=grade.xview)
    grade.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    horizontal.pack(side="bottom", fill="x")
    vertical.pack(side="right", fill="y")
    grade.pack(side="left", fill="both", expand=True)


def ordem_da_pesquisa(valor) -> tuple:
    """Como no original: o resultado vem na ordem do campo pesquisado, e código é número (0001, 01, 1, 1.5, 002, 10)."""
    t = str(valor if valor is not None else "").strip()
    try:
        return (0, float(t), "") if t and set(t) <= set("0123456789.-") else (1, 0.0, t.casefold())
    except ValueError:
        return (1, 0.0, t.casefold())


LOTE = 300  # desenha 300 linhas de cada vez (sem travar a digitação); o resto vem logo em seguida, todas aparecem


class CampoCodigoPessoa(ttk.Frame):
    """Código (só se digita o número) + … (ou Alt+↓) + nome ao lado, que não se edita. Como no original.

    Responde como o Combobox que havia antes (current/get/set/state/values e <<ComboboxSelected>>), para o resto
    da tela de vendas seguir igual. Com `vazio` (ex.: "Consumidor final") a posição 0 é "sem pessoa".
    """

    def __init__(self, mestre, valores: list[str], ao_localizar, dica: str, vazio: str = "", largura_nome: int = 12):
        super().__init__(mestre, style="Plano.TFrame")
        self.vazio, self._valores, self._atual = vazio, [], -1
        self.var_codigo = tk.StringVar()
        self.entrada = ttk.Entry(self, textvariable=self.var_codigo, width=5, justify="right")
        self.entrada.pack(side="left")
        self.botao = ttk.Button(self, text="…", width=2, takefocus=0, style="Mini.TButton", command=ao_localizar)
        self.botao.pack(side="left", padx=(2, 4))
        from opensac_terminal.telas.base import Dica
        Dica(self.botao, f"{dica} (Alt+↓)")
        self.nome = ttk.Label(self, text="", style="Caixa.TLabel", anchor="w", width=largura_nome)
        self.nome.pack(side="left", fill="x", expand=True)
        self.entrada.bind("<Alt-Down>", lambda _e: (ao_localizar(), "break")[1])
        self.entrada.bind("<Return>", lambda _e: (self._lista_aberta() or self._codigo_valido()) and self.confirmar()
                          and self.entrada.tk_focusNext().focus_set() or "break")
        self.entrada.bind("<FocusOut>", lambda _e: self.confirmar(avisar=False))
        # como no original: código que não existe abre um aviso e o cursor só sai dali com um código certo (ou vazio)
        self.entrada.bind("<Tab>", lambda _e: None if self._codigo_valido() else "break", add="+")
        self.entrada.bind("<FocusOut>", lambda _e: self.after(200, self._conferir_ao_sair), add="+")
        self._avisando = False
        self.configure_valores(valores)

    def _codigo_inexistente(self) -> bool:
        codigo = self.var_codigo.get().strip()
        if not codigo.isdigit() or "disabled" in self.entrada.state() or "readonly" in self.entrada.state():
            return False
        return not any(v.partition(" · ")[0] == codigo for v in self._valores)

    def _codigo_valido(self) -> bool:
        if not self._codigo_inexistente():
            return True
        self._avisar_codigo()
        return False

    def _avisar_codigo(self) -> None:
        if self._avisando:
            return
        self._avisando = True
        try:
            from tkinter import messagebox
            messagebox.showerror("Código não encontrado",
                                 f"O código {self.var_codigo.get().strip()} não está cadastrado.\n"
                                 "Digite um código cadastrado ou clique em … (Alt+↓) para pesquisar.", parent=self)
        finally:
            self._avisando = False
        if self.winfo_exists():
            self.entrada.focus_set()
            self.entrada.select_range(0, "end")

    def _conferir_ao_sair(self) -> None:
        """Saiu com o mouse: se o código não existe, avisa e volta (menos indo para o … ou a lista de sugestões)."""
        if self._avisando or not self.winfo_exists() or not self._codigo_inexistente():
            return
        foco = self.focus_get()
        if foco is None or foco is self.entrada or foco is self.botao or foco.winfo_toplevel() is not self.winfo_toplevel():
            return  # foi para outra janela (ex.: o Localizar): não prende
        lista = getattr(self, "lista", None)
        if lista is not None and foco is lista:
            return
        self._avisar_codigo()

    # ----- jeito de Combobox -----
    def configure_valores(self, valores: list[str]) -> None:
        self._valores = list(valores)

    def __setitem__(self, chave, valor):
        if chave == "values":
            self.configure_valores(valor)
        else:
            super().__setitem__(chave, valor)

    def config(self, cnf=None, **kw):
        if "values" in kw:
            self.configure_valores(kw.pop("values"))
        return super().config(cnf, **kw) if (cnf or kw) else None

    configure = config

    def cget(self, chave):
        return tuple(self._valores) if chave == "values" else super().cget(chave)

    def current(self, i: int | None = None) -> int:
        if i is None:
            return self._atual
        self._modo_texto(False)
        self._atual = i
        texto = self._valores[i] if 0 <= i < len(self._valores) else ""
        codigo, _, nome = texto.partition(" · ")
        if self.vazio and i == 0:
            codigo, nome = "", self.vazio
        self.var_codigo.set(codigo)
        self.nome.config(text=nome)
        return i

    def get(self) -> str:
        return self._valores[self._atual] if 0 <= self._atual < len(self._valores) else ""

    def set(self, texto: str) -> None:
        if texto in self._valores:
            self.current(self._valores.index(texto))
            return
        self._atual = 0 if self.vazio and texto == self.vazio else -1
        codigo, _, nome = texto.partition(" · ")
        self.var_codigo.set("" if texto == self.vazio else codigo)
        self.nome.config(text=nome or texto)

    def state(self, estado=None):
        if estado is None:
            return self.entrada.state()
        self.entrada.state(estado)
        self.botao.state([e for e in estado if e.lstrip("!") == "disabled"] or (["disabled"] if "readonly" in estado else []))
        return None

    def focus_set(self):
        self.entrada.focus_set()
        self.entrada.select_range(0, "end")

    # ----- autocompletar (digita código, nome, CPF/CNPJ ou telefone e escolhe na lista) -----
    def usar_lista(self, dados, cfg: dict | None = None) -> None:
        """dados(): lista de dicts (id, nome, nome_usual, documento, telefone…). Desligado em Configurações locais >
        Pessoas, fica só o código + Enter como no original."""
        self.dados = None
        if not opcao("pes_busca_lista", cfg):
            return
        from opensac_terminal.telas.lista_sugestoes import ListaSugestoes
        self.dados, self.sugestoes = dados, []
        self.lista = ListaSugestoes(self.winfo_toplevel(), ("Código", "Nome", "CPF / CNPJ", "Telefone"))
        self.lista.bind("<ButtonRelease-1>", lambda e: self._escolher_da_lista(self.lista.nearest(e.y)))
        self.entrada.bind("<KeyRelease>", self._digitou, add="+")
        for tecla, passo in (("<Down>", 1), ("<Up>", -1)):
            self.entrada.bind(tecla, lambda _e, p=passo: self._mover(p))
        self.entrada.bind("<Control-Down>", lambda _e: (self._mostrar("", todos=True), "break")[1])
        self.entrada.bind("<Escape>", lambda _e: ("break" if self._fechar_lista() else None))
        self.entrada.bind("<FocusOut>", lambda _e: self.after(150, self._saiu), add="+")

    def _saiu(self):
        if self._fechar_lista():
            self.confirmar(avisar=False)  # nome digitado e não escolhido: volta ao que estava

    def _modo_texto(self, ligado: bool) -> None:
        """Digitando nome: o campo cresce por cima do nome (nada espremido) e alinha à esquerda; depois volta."""
        if ligado == getattr(self, "_texto_largo", False):
            return
        self._texto_largo = ligado
        if ligado:
            self.nome.pack_forget()
            self.botao.pack_forget()
            self.entrada.configure(justify="left")
            self.entrada.pack_configure(fill="x", expand=True)
            self.botao.pack(side="left", padx=(2, 4))
        else:
            self.entrada.configure(justify="right")
            self.entrada.pack_configure(fill="none", expand=False)
            self.nome.pack(side="left", fill="x", expand=True)

    def _lista_aberta(self) -> bool:
        return bool(getattr(self, "dados", None)) and self.lista.winfo_ismapped()

    def _fechar_lista(self) -> bool:
        aberta = self._lista_aberta()
        if aberta:
            self.lista.place_forget()
        if not any(c.isalpha() for c in self.var_codigo.get()):
            self._modo_texto(False)
        return aberta

    def _digitou(self, evento):
        if evento.keysym in ("Down", "Up", "Return", "KP_Enter", "Escape", "Tab", "ISO_Left_Tab") or evento.state & 0x8:
            return
        texto = self.var_codigo.get().strip()
        self._modo_texto(any(c.isalpha() for c in texto))
        if not texto:
            self._fechar_lista()
            return
        self._mostrar(texto)

    def _mostrar(self, texto: str, todos: bool = False):
        from opensac_terminal.busca import filtrar_pessoas
        from opensac_terminal.telas.lista_sugestoes import linha_pessoa
        self.sugestoes = filtrar_pessoas(self.dados(), texto, limite=300 if todos else None)
        if not self.sugestoes:
            self._fechar_lista()
            return
        top = self.winfo_toplevel()
        largura_max = max(min(max(self.winfo_width(), 560), top.winfo_width() - 8), 300)
        largura_nome, largura, mostrar = self.lista.colunas_pessoa(largura_max, self.sugestoes)
        self.lista.delete()
        for p in self.sugestoes:
            self.lista.insert("end", linha_pessoa(p, texto, largura_nome, self.lista.fonte, mostrar))
        sobra = self.sugestoes.total - len(self.sugestoes)
        if sobra > 0:
            self.lista.insert("end", [(f"+{sobra}… (seta ↓ ou Ctrl+↓ mostra todos)", ("info",))])
        self.lista.config(height=min(self.lista.size(), 15))
        self.lista.selection_set(0)
        x = self.entrada.winfo_rootx() - top.winfo_rootx()
        y = self.entrada.winfo_rooty() - top.winfo_rooty() + self.entrada.winfo_height()
        self.lista.place(x=max(4, min(x, top.winfo_width() - largura - 4)), y=y, width=largura)
        self.lista.lift()

    def _mover(self, passo: int):
        if not self._lista_aberta():
            return None
        atual = (self.lista.curselection() or (0,))[0]
        if passo > 0 and atual + passo >= len(self.sugestoes) and self.sugestoes.total > len(self.sugestoes):
            self._mostrar(self.var_codigo.get().strip(), todos=True)
        novo = max(0, min(atual + passo, len(self.sugestoes) - 1))
        self.lista.selection_set(novo)
        self.lista.see(novo)
        return "break"

    def _escolher_da_lista(self, indice: int | None = None) -> bool:
        if indice is None:
            indice = (self.lista.curselection() or (0,))[0]
        if indice >= len(self.sugestoes):
            self._mostrar(self.var_codigo.get().strip(), todos=True)
            return False
        pessoa = self.sugestoes[indice]
        self._fechar_lista()
        self.escolher_pessoa(pessoa)
        return True

    def escolher_pessoa(self, pessoa: dict) -> None:
        """Marca a pessoa (como se tivesse digitado o código) e avisa a tela."""
        self.var_codigo.set(str(pessoa["id"]))
        self.confirmar()

    # ----- código digitado -----
    def confirmar(self, avisar: bool = True) -> bool:
        """Acha o código digitado na lista; vazio volta ao “sem pessoa” (cliente) ou fica sem vendedor."""
        if self._lista_aberta():
            if avisar:  # Enter com a lista aberta escolhe a marcada
                return self._escolher_da_lista()
            return False  # saiu do campo: a lista fecha sozinha e o texto volta ao que estava
        codigo = self.var_codigo.get().strip()
        if "disabled" in self.entrada.state() or "readonly" in self.entrada.state():
            return True
        if codigo and not codigo.isdigit() and getattr(self, "dados", None):
            if self._atual >= 0:  # nome digitado e não escolhido: volta ao que estava
                self.current(self._atual)
            else:
                self.var_codigo.set("")
                self._modo_texto(False)
            return self._atual >= 0
        if not codigo:
            if self.vazio:
                self.current(0)
                self.event_generate("<<ComboboxSelected>>")
                return True
            self._atual = -1
            self.nome.config(text="")
            return False
        achou = next((n for n, v in enumerate(self._valores) if v.partition(" · ")[0] == codigo), None)
        if achou is None:
            self.nome.config(text="código não encontrado")
            self._atual = -1
            if avisar:
                self.entrada.select_range(0, "end")
            return False
        mudou = achou != self._atual
        self.current(achou)
        if mudou:
            self.event_generate("<<ComboboxSelected>>")
        return True


class _LembraPesquisa:
    """Como no original: campo, tipo de busca e texto da última pesquisa voltam. O texto vem marcado: digitar troca ele."""

    def _lembrar_pesquisa(self, chave: str) -> None:
        lembrar_campos(self, chave, {"campo": self.var_campo, "operador": self.var_operador, "texto": self.var_texto})
        self.entrada.select_range(0, "end")


class JanelaLocalizarPessoa(_LembraPesquisa, Janela):
    AJUDA = "localizar"

    def __init__(self, app, papel: str = "cliente", ao_escolher=None, dados: list[dict] | None = None):
        titulo = {"cliente": "Localizar cliente", "vendedor": "Localizar vendedor"}.get(papel, "Localizar")
        super().__init__(app, titulo, "780x480")
        self.papel, self.ao_escolher, self.escolhido = papel, ao_escolher, None
        if dados is None:
            try:
                dados = app.api.localizar_pessoas(papel)
            except ErroApi as e:
                messagebox.showerror(titulo, str(e), parent=self)
                dados = []
        self.todos = dados
        q, c = quadro(self, "Localizar por")
        q.pack(fill="x", padx=12, pady=(18, 6))
        self.var_campo = tk.StringVar(value=CAMPOS[0][1])
        self.var_operador = tk.StringVar(value=OPERADOR_PADRAO)
        self.var_texto = tk.StringVar()
        ttk.Combobox(c, textvariable=self.var_campo, state="readonly", width=18,
                     values=[r for _k, r in CAMPOS]).pack(side="left")
        ttk.Combobox(c, textvariable=self.var_operador, state="readonly", width=16, values=OPERADORES).pack(side="left", padx=6)
        self.entrada = ttk.Entry(c, textvariable=self.var_texto)
        self.entrada.pack(side="left", fill="x", expand=True)
        ttk.Button(c, text="✔ Escolher", style="Primario.TButton", command=self.escolher).pack(side="left", padx=(6, 0))
        for v in (self.var_campo, self.var_operador, self.var_texto):
            v.trace_add("write", lambda *_a: self.filtrar())
        q, c = quadro(self)
        q.pack(fill="both", expand=True, padx=12, pady=6)
        cfg = ler_config()  # Configurações locais > Pessoas: campos opcionais ao localizar
        self.extras = [(k, r, larg) for k, r, larg in OPCIONAIS if opcao(f"pes_loc_{k}", cfg)]
        self.grade = montar_grade(c, [("id", "Código", 70, "center", False), ("nome", "Nome", 240, "w", True)]
                                  + [(k, r, larg, "w", False) for k, r, larg in self.extras])
        _com_rolagem(self.grade, c)
        self.rotulo = ttk.Label(self, style="Suave.TLabel")
        self.rotulo.pack(anchor="w", padx=14, pady=(0, 10))
        self.grade.bind("<Double-1>", lambda _e: self.escolher())
        self.grade.bind("<Return>", lambda _e: self.escolher())
        self.entrada.bind("<Return>", lambda _e: self.escolher())
        self.entrada.bind("<Down>", lambda _e: (self.grade.focus_set(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self._lembrar_pesquisa(f"localizar_{papel}")
        self.filtrar()
        self.after(60, self.entrada.focus_set)

    def filtrar(self) -> list[dict]:
        rotulo = self.var_campo.get()
        chave = next(k for k, r in CAMPOS if r == rotulo)
        termo, op = self.var_texto.get(), self.var_operador.get()
        achados = [p for p in self.todos if corresponde(p.get(chave), termo, op)]
        self.grade.delete(*self.grade.get_children())
        self._geracao = getattr(self, "_geracao", 0) + 1  # nova pesquisa cancela o desenho da anterior
        self._desenhar(achados, 0, self._geracao)
        filhos = self.grade.get_children()
        if filhos:
            self.grade.selection_set(filhos[0])
            self.grade.focus(filhos[0])
        self.rotulo.config(text=f"{len(achados)} encontrado(s)")
        return achados

    def _desenhar(self, achados: list[dict], inicio: int, geracao: int) -> None:
        if geracao != self._geracao or not self.winfo_exists():
            return
        for p in achados[inicio:inicio + LOTE]:
            self.grade.insert("", "end", iid=str(p["id"]),
                              values=(p["id"], p["nome"], *(_valor_pessoa(p, k) for k, _r, _l in self.extras)))
        if inicio + LOTE < len(achados):
            self.after(15, self._desenhar, achados, inicio + LOTE, geracao)

    def escolher(self) -> dict | None:
        sel = self.grade.selection()
        if not sel:
            return None
        self.escolhido = next(p for p in self.todos if str(p["id"]) == sel[0])
        if self.ao_escolher:
            self.ao_escolher(self.escolhido)
        self.destroy()
        return self.escolhido


class JanelaLocalizarRegistro(_LembraPesquisa, Janela):
    """Ferramentas > Localizar de qualquer cadastro (como no manual): campo, tipo de busca e texto;
    Enter ou a lupa lista o que bate; duplo clique ou Enter na lista abre aquele registro no cadastro."""
    AJUDA = "localizar"

    def __init__(self, app, titulo: str, registros: list[dict], campos: list[tuple[str, str]],
                 colunas: list[tuple[str, str, int]], ao_escolher, botao: str = "✔ Abrir"):
        super().__init__(app, titulo, "820x540")
        self.todos, self.campos, self.colunas, self.ao_escolher = registros, campos, colunas, ao_escolher
        self.achados: list[dict] = []
        q, c = quadro(self, "Localizar por")
        q.pack(fill="x", padx=12, pady=(18, 6))
        self.var_campo = tk.StringVar(value=campos[0][1])
        self.var_operador = tk.StringVar(value=OPERADOR_PADRAO)
        self.var_texto = tk.StringVar()
        ttk.Combobox(c, textvariable=self.var_campo, state="readonly", width=20,
                     values=[r for _k, r in campos]).pack(side="left")
        ttk.Combobox(c, textvariable=self.var_operador, state="readonly", width=16, values=OPERADORES).pack(side="left", padx=6)
        self.entrada = ttk.Entry(c, textvariable=self.var_texto)
        self.entrada.pack(side="left", fill="x", expand=True)
        ttk.Button(c, text="🔍 Localizar", command=self.filtrar).pack(side="left", padx=(6, 0))
        q, c = quadro(self)
        q.pack(fill="both", expand=True, padx=12, pady=6)
        self.grade = montar_grade(c, [(k, r, larg, "w", i == 1) for i, (k, r, larg) in enumerate(colunas)])
        _com_rolagem(self.grade, c)
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", padx=12, pady=(0, 10))
        self.rotulo = ttk.Label(rodape, style="Suave.TLabel")
        self.rotulo.pack(side="left", padx=2)
        ttk.Button(rodape, text="✕ Fechar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text=botao, style="Primario.TButton", command=self.escolher).pack(side="right", padx=6)
        self.grade.bind("<Double-1>", lambda _e: self.escolher())
        self.grade.bind("<Return>", lambda _e: self.escolher())
        self.entrada.bind("<Return>", lambda _e: (self.filtrar(), self.grade.focus_set()))
        self.entrada.bind("<Down>", lambda _e: (self.grade.focus_set(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self._lembrar_pesquisa(f"localizar_{titulo}")
        self.filtrar()
        self.after(60, self.entrada.focus_set)

    def filtrar(self) -> list[dict]:
        chave = next(k for k, r in self.campos if r == self.var_campo.get())
        termo, op = self.var_texto.get().strip(), self.var_operador.get()
        self.achados = sorted((r for r in self.todos if not termo or corresponde(r.get(chave), termo, op)),
                              key=lambda r: ordem_da_pesquisa(r.get(chave)))
        self.grade.delete(*self.grade.get_children())
        self._geracao = getattr(self, "_geracao", 0) + 1
        self._desenhar(0, self._geracao)
        filhos = self.grade.get_children()
        if filhos:
            self.grade.selection_set(filhos[0])
            self.grade.focus(filhos[0])
        self.rotulo.config(text=f"{len(self.achados)} encontrado(s)")
        return self.achados

    def _desenhar(self, inicio: int, geracao: int) -> None:
        """Desenha em lotes (todas as linhas aparecem, sem travar enquanto se digita)."""
        if geracao != self._geracao or not self.winfo_exists():
            return
        for i in range(inicio, min(inicio + LOTE, len(self.achados))):
            r = self.achados[i]
            self.grade.insert("", "end", iid=str(i), values=[r.get(k) if r.get(k) is not None else "" for k, _r, _l in self.colunas])
        if inicio + LOTE < len(self.achados):
            self.after(15, self._desenhar, inicio + LOTE, geracao)

    def escolher(self) -> dict | None:
        sel = self.grade.selection()
        if not sel:
            return None
        escolhido = self.achados[int(sel[0])]
        self.destroy()
        self.ao_escolher(escolhido)
        return escolhido


OPCIONAIS_PRODUTO = [("codigo_barras", "Código de barras", 120), ("referencia", "Referência", 100),
                     ("fabricante", "Fabricante", 120), ("grupo", "Grupo", 110), ("ncm", "NCM", 80),
                     ("localizacao", "Localização", 100), ("_custo", "Custo", 90), ("_comissao", "Comissão", 75),
                     ("_ativo", "Ativo", 50)]
CAMPOS_PRODUTO = [("descricao", "Descrição"), ("codigo", "Código"), ("codigo_barras", "Código de barras"),
                  ("referencia", "Referência"), ("fabricante", "Fabricante"), ("grupo", "Grupo"), ("unidade", "Unidade"),
                  ("ncm", "NCM"), ("localizacao", "Localização"), ("_estoque", "Estoque"), ("_preco", "Preço"), ("_comissao", "Comissão")]


def localizar_produto(janela, produtos: list[dict], ao_escolher, preco_de=None):
    """Alt+↓ / botão no campo de produto: a tela auxiliar de pesquisa do original (campo, tipo de busca e texto)."""
    from opensac_terminal.telas.base import brl_custo, brl_preco
    linhas = [{**p, "_preco": brl_preco(preco_de(p) if preco_de else p.get("preco_vigente", p.get("preco"))),
               "_estoque": f"{num_txt(p.get('estoque') or 0)}", "_original": p} for p in produtos]
    colunas = [("codigo", "Código", 90), ("descricao", "Descrição", 330), ("_preco", "Custo" if preco_de else "Preço", 100),
               ("_estoque", "Estoque", 80), ("unidade", "Un.", 50)]
    cfg = ler_config()  # Configurações locais > Produtos > campos opcionais ao localizar
    if not opcao("prod_loc_estoque", cfg):
        colunas = [c for c in colunas if c[0] != "_estoque"]
    colunas += [(k, r, larg) for k, r, larg in OPCIONAIS_PRODUTO if opcao(f"prod_loc_{k.lstrip('_')}", cfg)]
    for linha in linhas:
        linha["_custo"] = brl_custo(linha["custo"]) if linha.get("custo") is not None else ""
        linha["_comissao"] = f"{num_txt(linha['comissao'])}%" if linha.get("comissao") else ""
        linha["_ativo"] = "sim" if linha.get("ativo", 1) else "não"
    return JanelaLocalizarRegistro(janela.app, "Localizar produto", linhas, CAMPOS_PRODUTO, colunas,
                                   lambda r: ao_escolher(r["_original"]), botao="✔ Escolher")
