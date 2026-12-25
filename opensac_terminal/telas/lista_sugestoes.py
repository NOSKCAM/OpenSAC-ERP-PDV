"""Lista suspensa de sugestões de produto em colunas (código | descrição | preço | estoque), com o trecho digitado em
negrito, promoção colorida e sem estoque em cinza. Imita a Listbox (mesmos métodos que o CampoBusca usa)."""
import tkinter as tk
from tkinter import font as tkfont

from opensac_core.dinheiro import num_txt
from opensac_terminal.busca import trechos
from opensac_terminal.opcoes_locais import opcao
from opensac_terminal.telas.base import COR, _misturar, brl_preco

LARGURA = 600  # largura mínima da lista (px)


class ListaSugestoes(tk.Text):
    """Caixa com cabeçalho (Código, Descrição, Preço, Estoque), linhas listradas e a marcada na cor do tema."""

    def __init__(self, mestre, cabecalho=("Código", "Descrição", "Preço", "Estoque")):
        self.caixa = tk.Frame(mestre, background=COR["acento"], padx=1, pady=1)
        self.cab = tk.Text(self.caixa, height=1, wrap="none", cursor="arrow", relief="flat", borderwidth=0,
                           highlightthickness=0, background=COR["fundo_escuro"], foreground="white", padx=8,
                           pady=3, takefocus=0)
        self.cab.pack(fill="x")
        super().__init__(self.caixa, height=1, wrap="none", cursor="hand2", relief="flat", borderwidth=0,
                         highlightthickness=0, background=COR["card"], foreground=COR["texto"], padx=8, pady=0,
                         takefocus=0)
        tk.Text.pack(self, fill="both", expand=True)
        base = tkfont.nametofont("TkDefaultFont")
        self.fonte = base
        self.negrito = base.copy()
        self.negrito.configure(weight="bold")
        italico = base.copy()
        italico.configure(slant="italic")
        self.configure(font=base, spacing1=4, spacing3=4)
        self.cab.configure(font=self.negrito)
        self._cabecalho = cabecalho
        self.tag_configure("par", background=_misturar(COR["card"], COR["texto"], .045))
        self.tag_configure("b", font=self.negrito)
        self.tag_configure("promo", foreground=COR.get("promo", COR["ambar"]))
        self.tag_configure("zerado", foreground=_misturar(COR["card"], COR["texto"], .4))
        self.tag_configure("info", foreground=COR["suave"], font=italico)
        self.tag_configure("atraso", foreground=COR["vermelho"])
        self.tag_configure("marcada", background=COR["acento"], foreground="white")
        self.tag_raise("marcada")
        self._linhas = 0
        self._marcada: int | None = None
        self.configure(state="disabled")
        self.cab.configure(state="disabled")

    # --- a caixa (borda + cabeçalho) é que aparece e some ---
    def place(self, **kw):
        self.caixa.place(**kw)

    def place_forget(self):
        self.caixa.place_forget()

    def lift(self, *_a):
        self.caixa.lift()

    def winfo_ismapped(self):
        return self.caixa.winfo_ismapped()

    def config(self, cnf=None, **kw):
        if "height" in kw:  # altura = linhas de dados (o cabeçalho fica por cima)
            kw["height"] = max(int(kw["height"]), 1)
        return super().config(cnf, **kw)

    configure = config

    # --- mesmos métodos da Listbox que o CampoBusca usa ---
    def delete(self, _ini=None, _fim=None):
        super().configure(state="normal")
        super().delete("1.0", "end")
        super().configure(state="disabled")
        self._linhas, self._marcada = 0, None

    def insert(self, _onde, item):
        """item: texto simples ou lista de (texto, tags); "\t" separa as colunas. Cada linha termina com "\n" para
        a faixa da linha marcada/listrada ir de ponta a ponta."""
        super().configure(state="normal")
        listra = ("par",) if self._linhas % 2 and not (not isinstance(item, str) and item and "info" in item[0][1]) else ()
        for texto, tags in ([(item, ())] if isinstance(item, str) else item):
            super().insert("end", texto, tuple(tags) + listra)
        super().insert("end", "\n", listra)
        self._linhas += 1
        super().configure(state="disabled")

    def size(self) -> int:
        return self._linhas

    def curselection(self) -> tuple:
        return () if self._marcada is None else (self._marcada,)

    def selection_clear(self, _ini=None, _fim=None):
        self.tag_remove("marcada", "1.0", "end")
        self._marcada = None

    def selection_set(self, indice: int, _fim=None):
        self.selection_clear()
        if 0 <= indice < self._linhas:
            self.tag_add("marcada", f"{indice + 1}.0", f"{indice + 2}.0")
            self._marcada = indice

    def see(self, indice):
        super().see(f"{int(indice) + 1}.0")

    def nearest(self, y: int) -> int:
        return int(self.index(f"@0,{y}").split(".")[0]) - 1

    def colunas(self, largura: int, codigos=()):
        """Paradas de tabulação (iguais no cabeçalho): código, descrição, preço e estoque alinhados à direita."""
        m = self.fonte.measure
        cod = self._largura_codigo(largura, codigos)
        est = largura - 22
        preco = est - m("Estoque") - 22
        tem_estoque = len(self._cabecalho) > 3
        if not tem_estoque:
            preco = est
        inicio_preco = preco - m("R$ 0.000,00/UN") - 6
        self._tabs((cod, "left", preco, "right", est, "right"),
                   (cod, inicio_preco, *((preco + 10,) if tem_estoque else ())))
        return cod, inicio_preco - cod - 14

    def colunas_pessoa(self, largura_max: int, pessoas: list[dict]) -> tuple[int, int, list[str]]:
        """Código | Nome | CPF/CNPJ | Telefone, mas só com as colunas que alguém da lista preenche: se ninguém
        tem telefone, a coluna some e a lista fica mais estreita. Devolve (largura do nome, largura total, colunas)."""
        m = self.fonte.measure
        mostrar = [c for c in ("documento", "telefone") if any(_valor_pessoa(p, c) for p in pessoas)]
        cod = self._largura_codigo(largura_max, [p.get("id", "") for p in pessoas])
        extras = {"documento": m("00.000.000/0000-00") + 22, "telefone": m("(00) 00000-0000") + 22}
        fixo = 16 + cod + sum(extras[c] for c in mostrar)
        nome_ideal = max((m(str(p.get("nome") or "")) for p in pessoas), default=0) + 24
        largura = max(min(fixo + max(nome_ideal, 220), largura_max), min(LARGURA_PESSOA, largura_max))
        largura_nome = largura - fixo
        paradas, pos = [], cod + largura_nome
        for c in mostrar:
            paradas.append(pos)
            pos += extras[c]
        self._cabecalho = ("Código", "Nome", *({"documento": "CPF/CNPJ", "telefone": "Telefone"}[c] for c in mostrar))
        tabs = [cod, "left"]
        for x in paradas:
            tabs += [x, "left"]
        self._tabs(tuple(tabs), (cod, *paradas))
        return largura_nome - 14, largura, mostrar

    def _largura_codigo(self, largura: int, codigos) -> int:
        m = self.fonte.measure
        maior = max((m(str(c)) for c in codigos), default=0)
        return max(m("0") * 7, m(self._cabecalho[0]) + 14, min(maior + 16, largura // 3))

    def _tabs(self, tabs, divisas=()):
        tk.Text.configure(self, tabs=tabs)
        self.cab.configure(tabs=tabs, state="normal")
        self.cab.delete("1.0", "end")
        self.cab.insert("end", "\t".join(self._cabecalho))
        self.cab.configure(state="disabled")
        self._divisorias(divisas)

    def _divisorias(self, xs):
        """Linhas finas entre as colunas (cabeçalho e linhas), para a lista parecer uma grade."""
        for d in getattr(self, "_divs", []):
            d.destroy()
        cor = _misturar(COR["card"], COR["texto"], .3)
        self._divs = []
        for x in xs:
            d = tk.Frame(self.caixa, width=1, background=cor)
            d.place(x=x + 8 - 7, y=0, relheight=1)  # 8 = recuo do texto; 7 = metade do espaço entre colunas
            self._divs.append(d)


LARGURA_PESSOA = 380  # a lista de pessoas encolhe até aqui quando há poucas colunas


def _valor_pessoa(p: dict, coluna: str) -> str:
    if coluna == "documento":
        return str(p.get("documento") or "").strip()
    fone = p.get("celular") or p.get("telefone") or (p.get("telefones") or "").split(",")[0]
    return str(fone or "").strip()


def linha_produto(p: dict, texto: str, cfg: dict | None, largura_desc: int, fonte, preco_de=None) -> list:
    """Segmentos (texto, tags) de uma linha: código | descrição | preço | estoque (só isso, para caber e ler rápido)."""
    preco = preco_de(p) if preco_de else p.get("preco_vigente", p.get("preco"))
    promo = p.get("preco_vigente") is not None and p.get("preco") and p["preco_vigente"] < p["preco"] - 1e-9
    estoque = p.get("estoque")
    mostra_estoque = opcao("prod_loc_estoque", cfg)
    zerado = mostra_estoque and estoque is not None and estoque <= 0 and not p.get("servico")
    base = ("zerado",) if zerado else ()
    marca = trechos(p, texto)
    segs = []
    codigo = str(p["codigo"])
    c = marca["codigo"]
    if c:
        segs += [(codigo[:c[1]], base + ("b",)), (codigo[c[1]:], base)]
    else:
        segs.append((codigo, base))
    segs.append(("\t", ()))
    desc = _cortar(str(p["descricao"]), largura_desc, fonte)
    pos = 0
    for ini, fim in marca["descricao"]:
        if ini >= len(desc):
            break
        segs += [(desc[pos:ini], base), (desc[ini:fim], base + ("b",))]
        pos = fim
    segs.append((desc[pos:], base))
    segs.append(("\t", ()))
    segs.append((f"{brl_preco(preco)}/{p.get('unidade') or 'UN'}", ("promo",) if promo else base))
    if mostra_estoque:
        segs.append(("\tserviço" if p.get("servico") else f"\t{num_txt((estoque or 0))}", base))
    return segs


def _cortar(texto: str, largura: int, fonte) -> str:
    if fonte.measure(texto) <= largura:
        return texto
    while texto and fonte.measure(texto + "…") > largura:
        texto = texto[:-1]
    return texto + "…"


def linha_pessoa(p: dict, texto: str, largura_nome: int, fonte, mostrar=("documento", "telefone")) -> list:
    """Código | Nome (· nome usual) | e as colunas de `mostrar` (CPF/CNPJ, Telefone); conta vencida em vermelho."""
    from opensac_terminal.busca import _sem_acento
    base = ("atraso",) if p.get("atrasado") else ()
    termos = _sem_acento(texto).split()
    segs = []
    codigo = str(p.get("id", ""))
    if termos and codigo.startswith(termos[0]):
        segs += [(codigo[:len(termos[0])], base + ("b",)), (codigo[len(termos[0]):], base)]
    else:
        segs.append((codigo, base))
    segs.append(("\t", ()))
    nome = _cortar(str(p.get("nome") or ""), largura_nome, fonte)
    norm, feito, pos = _sem_acento(nome), 0, 0
    for palavra in norm.split():
        ini = norm.index(palavra, pos)
        pos = ini + len(palavra)
        maior = max((t for t in termos if palavra.startswith(t)), key=len, default="")
        if maior:
            segs += [(nome[feito:ini], base), (nome[ini:ini + len(maior)], base + ("b",))]
            feito = ini + len(maior)
    segs.append((nome[feito:], base))
    usual = p.get("nome_usual")
    sobra = largura_nome - fonte.measure(nome)
    if usual and usual != p.get("nome") and sobra > 50:
        segs.append((_cortar(f"  ({usual})", sobra, fonte), ("info",)))
    for coluna in mostrar:
        segs += [("\t", ()), (_valor_pessoa(p, coluna), base)]
    return segs
