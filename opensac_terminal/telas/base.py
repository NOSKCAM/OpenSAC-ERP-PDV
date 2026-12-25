"""Base visual do terminal: cores, estilo, configuração local e a janela padrão."""
import contextlib
import json
import os
import re
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import commondialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont

from opensac_terminal.cliente import ErroApi


def _cancelar_temporizadores_ao_fechar() -> None:
    """Janela fechada cancela os próprios `after`. Sem isto o Tk ainda os dispara, e o nome da função apagada pode já ser
    de OUTRA função (o nome é o endereço na memória): dava o erro interno "falta o argumento _e" e podia acionar a errada."""
    if getattr(tk.Misc, "_opensac_after", False):
        return
    agendar, destruir = tk.Misc.after, tk.Misc.destroy

    def after(self, ms, func=None, *args):
        ident = agendar(self, ms, func, *args)
        if func is not None:
            pendentes = self.__dict__.setdefault("_temporizadores", set())
            if len(pendentes) > 60:  # os que já rodaram saem da lista
                pendentes.intersection_update(self.tk.splitlist(self.tk.call("after", "info")))
            pendentes.add(ident)
        return ident

    def destroy(self):
        for ident in self.__dict__.pop("_temporizadores", ()):
            with contextlib.suppress(tk.TclError):
                self.tk.call("after", "cancel", ident)
        destruir(self)
    tk.Misc.after, tk.Misc.destroy, tk.Misc._opensac_after = after, destroy, True


_cancelar_temporizadores_ao_fechar()


def ligar_ficha_produto(grade, app, coluna: str = "codigo", duplo: bool = True) -> None:
    """Como no original: duplo clique num produto da lista abre o cadastro nele; o botão direito tem “Cadastro do produto”.
    duplo=False: só no botão direito (telas em que o duplo clique já edita a linha). coluna="#id": a linha é o id do produto."""
    def abrir(iid: str):
        from opensac_terminal.telas.registro import JanelaRegistro
        return JanelaRegistro(app, "produtos", abrir_em=(iid, "id") if coluna == "#id" else (str(grade.set(iid, coluna)), "codigo"))

    def clicou(e):
        if grade.identify_region(e.x, e.y) == "cell" and grade.identify_row(e.y) not in ("", "nova"):
            abrir(grade.identify_row(e.y))
            return "break"
        return None
    grade.ficha_produto = abrir
    if duplo:
        grade.bind("<Double-1>", clicou)


class EdicaoComAviso:
    """Cadastros (Produtos, Pessoas): Localizar, navegar, filtrar e fechar funcionam também com um registro aberto para
    edição. Nada mudado: sai da edição sozinho. Com algo digitado pergunta, como no original: “Deseja salvar as alterações?”"""

    def _editando_agora(self) -> bool:
        return bool(getattr(self, "novo_ativo", False) or getattr(self, "editando", False))

    def _retrato(self) -> tuple:
        campos = tuple((k, v.get().strip()) for k, v in self.vars.items())
        textos = [w for w in (*self.textos.values(), *self.entradas.values()) if isinstance(w, tk.Text)]
        painel = getattr(self, "painel_embalagens", None)
        return (campos, tuple(t.get("1.0", "end").strip() for t in textos), repr(getattr(self, "listas", "")),
                repr(painel.dados()) if painel is not None else "")

    def _marcar_retrato(self) -> None:
        self._retrato_inicial = self._retrato()

    def sair_da_edicao(self) -> bool:
        """True = pode seguir (não havia edição, nada mudou, salvou ou a pessoa não quis salvar)."""
        if not self._editando_agora():
            return True
        if self._retrato() != getattr(self, "_retrato_inicial", None):
            from tkinter import messagebox
            resposta = messagebox.askyesnocancel(self.title(), "Deseja salvar as alterações?", parent=self)
            if resposta is None:
                return False
            if resposta:
                return bool(self.salvar())
        self.cancelar()
        return True

    def fechar(self) -> bool:
        if not self.sair_da_edicao():
            return False
        self.destroy()
        return True

    def atualizar(self) -> None:
        if self.sair_da_edicao():
            self.carregar()


def abrir_arquivo(caminho: str) -> None:
    """Abre um arquivo no programa padrão do sistema (leitor de PDF, por exemplo)."""
    if sys.platform.startswith("win"):
        os.startfile(caminho)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", caminho],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def imprimir_arquivo(caminho: str) -> None:
    """Manda direto para a impressora padrão; sem impressão direta disponível, abre o arquivo."""
    import shutil
    if sys.platform.startswith("win"):
        os.startfile(caminho, "print")
    elif shutil.which("lp"):
        subprocess.Popen(["lp", caminho], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        abrir_arquivo(caminho)


ARQ_CONFIG = Path.home() / ".opensac_terminal.json"
ARQ_FUNDO_MENU = Path.home() / ".opensac_fundo_menu.png"
PASTA_ICONES_BARRA = Path(__file__).resolve().parents[1] / "assets" / "icones" / "barra"  # desenhos da barra de ferramentas  # imagem de fundo do menu inicial (só neste computador)

COR = {
    "fundo": "#f4f6f8", "card": "#ffffff", "borda": "#d8dee4", "texto": "#1f2328",
    "suave": "#656d76", "acento": "#16a34a", "acento_escuro": "#15803d", "hover": "#e8f5ec",
    "azul": "#2563eb", "vermelho": "#dc2626", "ambar": "#d97706", "roxo": "#7c3aed",
    "ciano": "#0891b2", "rosa": "#db2777", "cinza": "#475569",
    # tirados do logotipo: azul-petróleo escuro e o verde-menta do "SAC"
    "fundo_escuro": "#0e151d", "destaque": "#27d993", "verde_logo": "#1c9a6c", "cinza_logo": "#797c81",
}


# Temas: partem do logotipo (azul-petróleo + verde-menta). Os outros giram o matiz mantendo o mesmo contraste:
# análogo frio (oceano, menta-escuro), neutro (grafite, com âmbar de destaque) e violeta.
TEMAS = {
    "logo": ("OpenSAC (logotipo)", {}),
    "oceano": ("Oceano (azul)", {"fundo_escuro": "#0b1f3a", "destaque": "#38bdf8", "verde_logo": "#2563eb", "acento": "#2563eb",
                                 "acento_escuro": "#1d4ed8", "hover": "#e6efff", "fundo": "#f3f6fb"}),
    "petroleo": ("Petróleo (verde-azulado)", {"fundo_escuro": "#0f3d3a", "destaque": "#5eead4", "verde_logo": "#0f766e",
                                              "acento": "#0d9488", "acento_escuro": "#0f766e", "hover": "#e3f6f3", "fundo": "#f2f7f7"}),
    "grafite": ("Grafite (neutro com âmbar)", {"fundo_escuro": "#1f2933", "destaque": "#f59e0b", "verde_logo": "#475569",
                                               "acento": "#475569", "acento_escuro": "#334155", "hover": "#eceff3", "fundo": "#f4f5f7"}),
    "personalizado": ("Personalizado (você escolhe)", {}),
    # fundo quase preto, cartões grafite e o verde do logotipo (ideia do menu escuro)
    "escuro": ("Escuro (fundo preto)", {"fundo": "#10161b", "card": "#1a242c", "texto": "#e6edf3", "suave": "#9aa8b4",
                                        "hover": "#233541", "fundo_escuro": "#070b0f", "destaque": "#27d993",
                                        "verde_logo": "#1c9a6c", "acento": "#22c55e", "acento_escuro": "#16a34a",
                                        "azul": "#60a5fa", "vermelho": "#f87171", "ambar": "#fbbf24", "roxo": "#a78bfa",
                                        "ciano": "#22d3ee", "rosa": "#f472b6", "cinza": "#94a3b8"}),
    "violeta": ("Violeta", {"fundo_escuro": "#1e1b4b", "destaque": "#a78bfa", "verde_logo": "#6d28d9", "acento": "#7c3aed",
                            "acento_escuro": "#6d28d9", "hover": "#efe9fd", "fundo": "#f5f3fb"}),
}
# variações prontas: (nome, cor principal, cor do cabeçalho); as demais cores saem da principal
_PRONTOS = {
    "esmeralda": ("Esmeralda", "#059669", "#052e22"), "turquesa": ("Turquesa", "#0891b2", "#083344"),
    "indigo": ("Índigo", "#4f46e5", "#1e1b4b"), "rubi": ("Rubi (vermelho)", "#dc2626", "#2a0a0a"),
    "rosa": ("Rosa", "#db2777", "#3b0a24"), "laranja": ("Laranja", "#ea580c", "#2b1205"),
    "ambar": ("Âmbar (dourado)", "#d97706", "#2b1d05"), "cafe": ("Café", "#92400e", "#2a1608"),
    "ardosia": ("Ardósia (cinza-azulado)", "#475569", "#0f172a"), "lima": ("Lima", "#65a30d", "#1a2e05"),
}
FUNDOS = {"verde": ("Verde suave", "#e9f4ee"), "branco": ("Branco", "#ffffff"), "cinza": ("Cinza claro", "#f4f6f8")}
_COR_BASE = {}


def _misturar(cor: str, alvo: str, t: float) -> str:
    """Mistura duas cores #rrggbb: t=0 é a primeira, t=1 é a segunda."""
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (cor, alvo))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def cores_personalizadas(principal: str, cabecalho: str) -> dict:
    """Do par escolhido pelo usuário saem todas as outras cores (hover, destaque, tom escuro…)."""
    return {"verde_logo": principal, "acento": principal, "acento_escuro": _misturar(principal, "#000000", .22),
            "hover": _misturar(principal, "#ffffff", .88), "fundo_escuro": cabecalho,
            "destaque": _misturar(principal, "#ffffff", .5)}


def aplicar_tema(nome: str, fundo: str = "verde", cores: dict | None = None) -> str:
    """Troca as cores do COR (vale para tudo que for desenhado depois; o app lê na abertura)."""
    if not _COR_BASE:
        _COR_BASE.update(COR)
    if nome not in TEMAS:
        nome = "logo"
    COR.update(_COR_BASE)
    COR.update(TEMAS[nome][1])
    if nome == "personalizado" and cores:
        try:
            COR.update(cores_personalizadas(cores["principal"], cores["cabecalho"]))
        except (KeyError, ValueError):
            pass
    if "fundo" not in TEMAS[nome][1] and fundo in FUNDOS:  # temas com fundo próprio (oceano etc.) mantêm o deles
        COR["fundo"] = FUNDOS[fundo][1]
        COR["hover"] = COR["hover"] if nome != "logo" else _misturar(COR["acento"], "#ffffff", .88)
    elif fundo == "branco":
        COR["fundo"] = "#ffffff"
    # bordas bem visíveis (quadros, tabelas, campos): um tom do próprio cabeçalho, nada de cinza lavado
    if tema_escuro():  # no escuro a borda clareia o cartão (misturar com o cabeçalho sumiria)
        COR["borda"] = _misturar(COR["card"], "#ffffff", .16)
        COR["borda_campo"] = _misturar(COR["card"], "#ffffff", .3)
    else:
        COR["borda"] = _misturar(COR["fundo_escuro"], "#ffffff", .68)
        COR["borda_campo"] = _misturar(COR["fundo_escuro"], "#ffffff", .5)
    return nome


def tema_escuro() -> bool:
    """Fundo escuro? (letra clara). Vale para o tema "escuro" e para qualquer fundo que fique escuro."""
    r, g, b = (int(COR["fundo"][i:i + 2], 16) for i in (1, 3, 5))
    return (r * 299 + g * 587 + b * 114) / 1000 < 100


ATALHOS = [
    ("Em qualquer tela", [("F12 ou Ctrl + Alt + C", "Calculadora"), ("Ctrl + Alt + J", "Janelas abertas"), ("Ctrl + Alt + G", "Abrir a gaveta")]),
    ("Cadastros (menu Registro)", [
        ("Ctrl + Home / Page Up / Page Down / End", "Primeiro / anterior / próximo / último"),
        ("Ctrl + Insert", "Novo"), ("Ctrl + S", "Salvar"), ("Ctrl + Backspace", "Cancelar")]),
    ("Produtos", [("F5", "Alterar estoque (correção manual)"), ("Shift + Ctrl + Insert", "Clonar produto")]),
    ("Venda", [("F2", "Forma de pagamento e concluir"), ("Ctrl + Delete", "Remover o item selecionado"), ("F3", "Cadastrar cliente novo sem sair da venda"), ("Alt + Seta para baixo", "Abrir a pesquisa de produtos"),
               ("Seta para baixo / cima", "Escolher na lista de sugestões"), ("Enter", "Confirmar produto / adicionar item"),
               ("Esc", "Fechar a lista de sugestões"), ("Ctrl + L", "Localizar venda"),
               ("Ctrl + Page Up / Page Down", "Venda anterior / próxima"), ("Ctrl + Insert", "Nova venda"), ("F4", "Vendas pendentes"),
               ("Shift + F2", "Estornar a venda aberta")]),
    ("Vendas realizadas", [("Shift + F2", "Estornar a venda selecionada"), ("F5", "Pedido em PDF")]),
]


def ler_config() -> dict:
    try:
        return json.loads(ARQ_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def salvar_config(servidor: str | None = None, **outras) -> None:
    """Guarda preferências deste computador (servidor, tema) sem apagar as que não foram mencionadas."""
    dados = ler_config()
    if servidor is not None:
        dados["servidor"] = servidor
    dados.update(outras)
    try:
        ARQ_CONFIG.write_text(json.dumps(dados), encoding="utf-8")
    except OSError:
        pass  # sem permissão de escrita não impede o uso


def avisar_ao_fechar(janela, retrato, salvar=None) -> None:
    """Tela em que se digitam itens: fechar com algo novo nunca perde calado. `retrato()` devolve o conteúdo da tela.
    Com `salvar`: Sim grava, Não descarta, Cancelar fica. Sem ele (não dá para guardar pela metade): pergunta se descarta."""
    janela.marcar_salvo = lambda: setattr(janela, "_salvo", retrato())
    janela.mudou = lambda: retrato() != janela._salvo

    def pode_sair() -> bool:
        if not janela.mudou():
            return True
        if salvar is None:
            return bool(messagebox.askyesno(janela.title(), "Os itens digitados ainda não foram concluídos.\n\nFechar e descartar?",
                                            default="no", parent=janela))
        resposta = messagebox.askyesnocancel(janela.title(), "Deseja salvar as alterações?", parent=janela)
        return bool(salvar()) if resposta else resposta is False

    def fechar() -> bool:
        if not pode_sair():
            return False
        if hasattr(janela, "descartar_rascunho"):
            janela.descartar_rascunho()
        if janela.winfo_exists():  # gravar pode já ter fechado a tela
            janela.destroy()
        return True
    janela.pode_sair, janela.fechar = pode_sair, fechar
    janela.protocol("WM_DELETE_WINDOW", fechar)
    janela.marcar_salvo()


def lembrar_campos(janela, chave: str, variaveis: dict) -> None:
    """Como no original: a tela abre com o que foi usado da última vez (filtro de busca, dados do recibo…)."""
    guardado = ler_config().get(chave) or {}
    for nome, var in variaveis.items():
        if guardado.get(nome):
            var.set(guardado[nome])

    janela.ao_sair = lambda: salvar_config(**{chave: {nome: var.get() for nome, var in variaveis.items()}})


def _guardar_da_janela(janela, **dados) -> None:
    """Tamanho da janela e largura/ordem das colunas ficam neste computador, uma entrada por tela."""
    if ler_config().get("lembrar_janelas", True) and hasattr(janela, "nome_da_tela"):
        todas = ler_config().get("janelas") or {}
        salvar_config(janelas={**todas, janela.nome_da_tela(): {**todas.get(janela.nome_da_tela(), {}), **dados}})


def _guardado_da_janela(janela) -> dict:
    cfg = ler_config()
    if not cfg.get("lembrar_janelas", True) or not hasattr(janela, "nome_da_tela"):
        return {}
    return (cfg.get("janelas") or {}).get(janela.nome_da_tela()) or {}


CASAS = {"preco": 2, "custo": 4}  # casas decimais do preço unitário (Configurações); totais ficam sempre com 2


def ler_casas(valores: dict) -> None:
    """Casas decimais de Configurações gerais (preferências ou configurações vindas do servidor)."""
    for chave in ("preco", "custo", "desconto"):
        if str(valores.get(f"casas_{chave}") or "").isdigit():
            CASAS[chave] = int(valores[f"casas_{chave}"])


def _enxuto(n: float, casas: int) -> str:
    """Até `casas` decimais, sem zeros à toa depois da segunda: 6,3333 · 5,00."""
    texto = f"{n:.{casas}f}"
    while casas > 2 and texto.endswith("0"):
        texto, casas = texto[:-1], casas - 1
    return texto.replace(".", ",")


def autoajustar(entrada, casas=2) -> None:
    """Ao sair do campo, completa as casas: 0,7 → 0,70 (dinheiro) ou 0,700 (peso). casas="preco" segue as Configurações.
    Texto que não é número fica como está (a validação ao salvar avisa)."""
    def ajustar(_e=None):
        texto = entrada.get().strip()
        if not texto or str(entrada.cget("state")) in ("disabled", "readonly") or "readonly" in entrada.state():
            return
        try:
            n = para_numero(texto)
        except ValueError:
            return
        c = CASAS.get(casas, 2) if isinstance(casas, str) else casas
        novo = _enxuto(n, c) if casas == "custo" else f"{n:.{c}f}".replace(".", ",")
        if novo != texto:
            entrada.delete(0, "end")
            entrada.insert(0, novo)
    entrada.bind("<FocusOut>", ajustar, add="+")
    entrada.autoajuste = ajustar


def brl_custo(valor) -> str:
    """Preço de custo com até as casas escolhidas (de fábrica 4, como no original)."""
    return brl_preco(valor, "custo")


def brl_preco(valor, qual: str = "preco") -> str:
    """Preço unitário com as casas escolhidas (2 a 4): 0,125 por grama aparece certo; 2,50 não ganha zeros à toa."""
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    casas = CASAS[qual]
    texto = f"{n:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    while casas > 2 and texto.endswith("0"):
        texto, casas = texto[:-1], casas - 1
    return "R$ " + texto


def brl(valor) -> str:
    try:
        return "R$ " + f"{float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return str(valor)


def para_numero(texto: str) -> float:
    limpo = str(texto or 0).strip() or "0"
    try:
        valor = float(limpo.replace(".", "").replace(",", ".") if "," in limpo else limpo)
    except ValueError:
        valor = float("nan")
    if not -1e12 < valor < 1e12:  # também recusa “nan” e “inf”, que o Python aceita como número
        raise ValueError(f"isto não é um número: {limpo[:30]}")
    return valor


def escolher_fonte(raiz) -> str:
    disponiveis = set(tkfont.families(raiz))
    for nome in ("Segoe UI", "Noto Sans", "DejaVu Sans", "Helvetica"):
        if nome in disponiveis:
            return nome
    return tkfont.nametofont("TkDefaultFont").actual("family")


def _hex(cor: str) -> tuple[int, int, int]:
    return int(cor[1:3], 16), int(cor[3:5], 16), int(cor[5:7], 16)


def _misturar(a: str, b: str, t: float) -> str:
    ra, ga, ba = _hex(a)
    rb, gb, bb = _hex(b)
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


for _k, (_nome, _p, _c) in _PRONTOS.items():
    TEMAS[_k] = (_nome, cores_personalizadas(_p, _c))


MIOLO = 160  # tamanho do meio liso da moldura (ver imagem_arredondada)


def imagem_arredondada(raiz, fundo: str, borda: str, fora: str, raio: int = 8, espessura: float = 1.0) -> tk.PhotoImage:
    """Retângulo de cantos arredondados (com suavização), usado como moldura esticável dos estilos.

    Desenhado em código, pixel a pixel: não depende de arquivo de imagem nem de biblioteca externa.
    O miolo é grande (MIOLO px) de propósito: o ttk preenche o meio repetindo a imagem, e com um miolo de 2 px
    um quadro grande virava dezenas de milhares de desenhos (lentíssimo no Windows). Com 160 px são poucos.
    Só os cantos são calculados; o miolo repete a linha/coluna do meio.
    """
    lado = raio * 2 + 2
    linhas = []
    for y in range(lado):
        linha = []
        for x in range(lado):
            # distância até a borda do retângulo arredondado (negativa = dentro)
            cx = min(max(x + 0.5, raio), lado - raio)
            cy = min(max(y + 0.5, raio), lado - raio)
            d = ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) ** 0.5 - (raio - 0.5)
            if d > 0.5:
                cor = fora
            elif d > -0.5:            # aresta externa: mistura moldura com o lado de fora
                cor = _misturar(borda, fora, d + 0.5)
            elif d > -0.5 - espessura:  # a própria moldura
                cor = borda
            elif d > -1.5 - espessura:  # aresta interna: moldura com o fundo
                cor = _misturar(fundo, borda, d + 1.5 + espessura)
            else:
                cor = fundo
            linha.append(cor)
        linhas.append("{" + " ".join(linha[:raio + 1] + [linha[raio]] * MIOLO + linha[raio + 1:]) + "}")
    linhas = linhas[:raio + 1] + [linhas[raio]] * MIOLO + linhas[raio + 1:]
    img = tk.PhotoImage(master=raiz, width=lado + MIOLO, height=lado + MIOLO)
    img.put(" ".join(linhas))
    return img


def _molduras(raiz, st, familia) -> None:
    """Quadros e campos com cantos arredondados e borda visível."""
    novas = {
        "quadro": imagem_arredondada(raiz, COR["card"], COR["borda"], COR["fundo"], raio=10),
        "quadro_foco": imagem_arredondada(raiz, COR["card"], COR["acento"], COR["fundo"], raio=10, espessura=2.4),
        "campo": imagem_arredondada(raiz, COR["card"], COR.get("borda_campo", "#8d99a6"), COR["card"], raio=6),
        "campo_foco": imagem_arredondada(raiz, COR["card"], COR["acento"], COR["card"], raio=6, espessura=1.6),
        "campo_leitura": imagem_arredondada(raiz, COR["fundo"], COR["borda"], COR["card"], raio=6),
    }
    antigas = getattr(raiz, "_opensac_imagens", None)
    if antigas:  # tema trocado com o programa aberto: o Tk não recria elementos, então só repinta as imagens
        for chave, img in novas.items():
            antigas[chave].blank(); antigas[chave].tk.call(antigas[chave], "copy", img)
    imgs = raiz._opensac_imagens = antigas or novas
    existentes = set(st.element_names())

    def criar(nome, *args, **kw):
        if nome not in existentes:
            st.element_create(nome, *args, **kw)
    criar("Quadro.borda", "image", imgs["quadro"], ("focus", imgs["quadro_foco"]), border=10, sticky="nsew",
          width=22, height=22)  # tamanho mínimo de antes (a imagem é maior só para desenhar rápido)
    st.layout("Card.TFrame", [("Quadro.borda", {"sticky": "nsew"})])
    st.configure("Card.TFrame", background=COR["card"], borderwidth=0)
    criar("Campo.moldura", "image", imgs["campo"],
                      ("disabled", imgs["campo_leitura"]), ("readonly", "!focus", imgs["campo_leitura"]),
                      ("focus", imgs["campo_foco"]), border=6, sticky="nsew", width=14, height=14)
    st.layout("TEntry", [("Campo.moldura", {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
    criar("Escolha.moldura", "image", imgs["campo"], ("disabled", imgs["campo_leitura"]),
                      ("focus", imgs["campo_foco"]), border=6, sticky="nsew", width=14, height=14)
    st.layout("TCombobox", [("Escolha.moldura", {"sticky": "nsew", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [
            ("Combobox.textarea", {"sticky": "nsew"})]})]})])
    st.layout("TSpinbox", [("Escolha.moldura", {"sticky": "nsew", "children": [
        ("null", {"side": "right", "sticky": "ns", "children": [
            ("Spinbox.uparrow", {"side": "top", "sticky": "e"}),
            ("Spinbox.downarrow", {"side": "bottom", "sticky": "e"})]}),
        ("Spinbox.padding", {"sticky": "nsew", "children": [("Spinbox.textarea", {"sticky": "nsew"})]})]})])
    st.configure("TCombobox", arrowsize=13, arrowcolor=COR["suave"], background=COR["card"])
    st.configure("TSpinbox", arrowsize=10, arrowcolor=COR["suave"], background=COR["card"],
                 fieldbackground=COR["card"], padding=(8, 5))
    st.configure("TCheckbutton", background=COR["card"], indicatorbackground=COR["card"], indicatorforeground=COR["acento"])
    st.map("TCheckbutton", background=[("active", COR["card"])])
    st.configure("Quadro.TLabel", background=COR["card"], foreground=COR["verde_logo"], font=(familia, 10, "bold"))


class Grade(ttk.Treeview):
    """Tabela com linhas verticais entre as colunas, listras alternadas e colunas que o usuário pode arrastar.

    - Cada coluna se ajusta sozinha ao título e ao conteúdo (nunca corta o título; texto comprido ocupa mais).
    - A coluna "elástica" (stretch=True na criação) é a importante: fica com toda a sobra e a tabela cobre a largura.
    - Arrastar a borda do título muda a largura; a coluna mexida deixa de ser ajustada sozinha. A sobra passa
      para a coluna vizinha, então qualquer coluna pode ser arrastada para os dois lados.
    - O ajuste roda uma vez depois de um bloco de inserções (não a cada linha) e olha no máximo 300 linhas.
    """
    LINHAS_MEDIDAS = 300
    MARGEM = 4  # bordas da tabela: sem descontar, cada ajuste aumentava a tabela 4 px e ela crescia sem parar

    def __init__(self, mestre, **kw):
        super().__init__(mestre, **kw)
        self._divisorias: list[tk.Frame] = []
        self._manual: set[str] = set()
        self._declarada: dict[str, int] = {}
        self._arrastando: str | None = None
        self._ajuste_agendado = False
        self._topo_cache: int | None = None
        self.tag_configure("par", background=_misturar(COR["card"], COR["acento"], .06))
        self._tam = (0, 0)
        self._timer_pos = None
        self._pos_div: tuple = ()
        self.bind("<Configure>", self._mudou_tamanho, add="+")
        self.bind("<ButtonPress-1>", self._apertou, add="+")
        self.bind("<B1-Motion>", lambda _e: self.after_idle(self._posicionar) if self._arrastando else None, add="+")
        self.bind("<ButtonRelease-1>", self._soltou, add="+")
        for tecla in ("<Button-3>", "<Shift-F10>", "<Menu>", "<App>"):  # Ferramentas da lista (ordenar, filtrar, contar, exportar)
            try:
                self.bind(tecla, self._menu_ferramentas, add="+")
            except tk.TclError:  # <App> só existe no Windows
                pass
        for tecla, onde in (("<Control-Home>", "primeiro"), ("<Control-Prior>", "anterior"),
                            ("<Control-Next>", "proximo"), ("<Control-End>", "ultimo")):
            self.bind(tecla, lambda _e, o=onde: "break" if self._registro() and self.navegar(o) is not None else None, add="+")
        self._ocultas: list = []
        self._filtro = None
        self._marcando = False
        if str(self.cget("selectmode")) == "extended":  # como no original: Espaço marca e desmarca a linha
            self.tag_configure("cursor", background=_misturar(COR["card"], COR["ambar"], .35))
            self.bind("<space>", self._marcar_com_espaco)
            for tecla, passo in (("<Up>", -1), ("<Down>", 1)):
                self.bind(tecla, lambda _e, p=passo: self._andar_marcando(p))
            self.bind("<ButtonPress-1>", lambda _e: self._parar_de_marcar(), add="+")
        self.after_idle(self._restaurar_colunas)
        self.after(120, self.ajustar_colunas)

    # ---------- marcar várias com o teclado ----------
    def _marcar_com_espaco(self, _e=None):
        iid = self.focus() or next(iter(self.get_children("")), "")
        if not iid:
            return "break"
        if not self._marcando and self.selection() == (iid,):  # a linha onde a seta parou já conta como marcada
            self._marcando = True
        else:
            self._marcando = True
            self.selection_toggle(iid)
        self._cursor_em(iid)
        return "break"

    def _andar_marcando(self, passo: int):
        """Depois do primeiro Espaço, as setas andam sem desmarcar o que já foi marcado."""
        linhas = self.get_children("")
        if not self._marcando or not linhas:
            return None
        atual = linhas.index(self.focus()) if self.focus() in linhas else 0
        self._cursor_em(linhas[min(max(atual + passo, 0), len(linhas) - 1)])
        return "break"

    def _cursor_em(self, iid: str) -> None:
        self._tirar_cursor()
        self.focus(iid)
        self.see(iid)
        self.item(iid, tags=(*self.item(iid, "tags"), "cursor"))

    def _tirar_cursor(self) -> None:
        for i in self.tag_has("cursor"):
            self.item(i, tags=[t for t in self.item(i, "tags") if t != "cursor"])

    def _parar_de_marcar(self) -> None:
        if self._marcando:
            self._marcando = False
            self._tirar_cursor()

    # ---------- colunas e ordem guardadas ----------
    def _chave_grade(self) -> str:
        cols = self.cget("columns")
        return ",".join(self.tk.splitlist(cols) if isinstance(cols, str) else cols)

    def _restaurar_colunas(self) -> None:
        if not self.winfo_exists():
            return
        g = (_guardado_da_janela(self.winfo_toplevel()).get("grades") or {}).get(self._chave_grade()) or {}
        cols = self._colunas()
        for c in cols:
            self._declarada.setdefault(c, int(self.column(c, "width")))  # a de fábrica, para o “Restaurar colunas”
        for c, larg in (g.get("larguras") or {}).items():
            if c in cols and isinstance(larg, int) and 20 <= larg <= 2000:
                self.column(c, width=larg)
                self._manual.add(c)
        ordem = g.get("ordem")
        if self.ordenavel and isinstance(ordem, list) and len(ordem) == 2 and ordem[0] in cols:
            self._ordem_guardada = (ordem[0], bool(ordem[1]))

    def _guardar_colunas(self, **dados) -> None:
        jan = self.winfo_toplevel()
        grades = _guardado_da_janela(jan).get("grades") or {}
        chave = self._chave_grade()
        _guardar_da_janela(jan, grades={**grades, chave: {**grades.get(chave, {}), **dados}})

    def restaurar_colunas_padrao(self) -> None:
        """Botão direito > Restaurar colunas: esquece as larguras arrastadas e a ordem guardada."""
        self._guardar_colunas(larguras={}, ordem=None)
        self._manual.clear()
        self._ordem_guardada = None
        if self._declarada:
            for c, larg in self._declarada.items():
                self.column(c, width=larg)
        self.ajustar_colunas()

    def _registro(self) -> bool:
        """A janela é uma tela em lista com Menu Registro (MENU_REGISTRO = True): Primeiro/Anterior/Próximo/Último."""
        return bool(getattr(self.winfo_toplevel(), "MENU_REGISTRO", False))

    def navegar(self, onde: str):
        """Menu Registro sobre as linhas visíveis (com filtro e ordem): seleciona e mostra a linha. Devolve o iid."""
        linhas = [i for i in self.get_children("") if i != "nova"]
        if not linhas:
            return None
        atual = self.focus() if self.focus() in linhas else None
        pos = linhas.index(atual) if atual else -1
        alvo = {"primeiro": 0, "ultimo": len(linhas) - 1, "anterior": max(pos - 1, 0),
                "proximo": min(pos + 1, len(linhas) - 1)}[onde]
        iid = linhas[alvo]
        self.selection_set(iid)
        self.focus(iid)
        self.see(iid)
        return iid

    def _menu_ferramentas(self, e=None):
        from opensac_terminal.telas.ferramentas_lista import menu_ferramentas
        mouse = e is not None and getattr(e, "num", None) == 3
        if mouse and self.identify_row(e.y) and self.identify_row(e.y) not in self.selection():
            self.selection_set(self.identify_row(e.y))  # o menu vale para a linha clicada
        menu_ferramentas(self, e.x_root if mouse else None, e.y_root if mouse else None)
        return "break"

    # ---------- colunas ----------
    def _colunas(self) -> tuple:
        cols = self.cget("displaycolumns")
        cols = self.cget("columns") if cols in ("#all", ("#all",)) else cols
        return tuple(self.tk.splitlist(cols)) if isinstance(cols, str) else tuple(cols)  # o Tk devolve texto com 0 ou 1 coluna

    def _fontes(self):
        if not hasattr(self, "_fonte_celula"):
            st = ttk.Style(self)
            celula = st.lookup("Treeview", "font") or "TkDefaultFont"
            cab = st.lookup("Treeview.Heading", "font") or celula
            self._fonte_celula = tkfont.Font(root=self, font=celula)
            self._fonte_cab = tkfont.Font(root=self, font=cab)
            self._fonte_cab.configure(weight="bold")
        return self._fonte_celula, self._fonte_cab

    def ajustar_colunas(self):
        """Largura de cada coluna = o maior entre o título e o conteúdo (até um limite); depois a sobra é repartida."""
        self._ajuste_agendado = False
        if not self.winfo_exists():
            return
        if self._filtro and self.ordenavel:  # a tela recarregou: o filtro personalizado continua valendo
            from opensac_terminal.telas.ferramentas_lista import filtrar
            filtrar(self, *self._filtro)
        if getattr(self, "_ordem_guardada", None) and self._ordem_guardada[0] in self._colunas() and self.ordenavel and self.get_children("") \
                and ler_config().get("ordenar_cabecalho", False):
            if self.get_children("") != getattr(self, "_ordem_pronta", None):  # só quando a lista mudou
                self.ordenar_por(*self._ordem_guardada)
                self._ordem_pronta = self.get_children("")
        cols = self._colunas()
        celula, cab = self._fontes()
        linhas = self.get_children("")
        amostra = linhas[: self.LINHAS_MEDIDAS - 50] + linhas[-50:] if len(linhas) > self.LINHAS_MEDIDAS else linhas
        valores = [self.item(i, "values") for i in amostra]
        elastica = getattr(self, "_elastica", None)
        if elastica is None:
            elastica = next((c for c in cols if str(self.column(c, "stretch")) in ("1", "True", "true")), None)
        larguras, minimos = {}, {}
        for n, c in enumerate(cols):
            self._declarada.setdefault(c, int(self.column(c, "width")))
            titulo_w = cab.measure(str(self.heading(c, "text"))) + 30
            minimos[c] = titulo_w
            if c in self._manual:
                larguras[c] = int(self.column(c, "width"))
                continue
            # mede só os textos mais compridos (medir cada célula no Tk custava ~1 ms cada: 3 s numa lista grande)
            textos = sorted({str(v[n]) for v in valores if n < len(v)}, key=len, reverse=True)[:6]
            conteudo = max((celula.measure(t) for t in textos), default=0) + 22
            teto = 700 if c == elastica else max(self._declarada[c] * 2, 260)
            larguras[c] = max(titulo_w, min(conteudo, teto)) if valores else max(titulo_w, self._declarada[c])
        disponivel = self.winfo_width() - self.MARGEM
        if disponivel > 54 and not self.rolavel:  # não cabe: encolhe primeiro as colunas que mais passam do título
            while sum(larguras.values()) > disponivel:
                folgas = {c: larguras[c] - minimos[c] for c in cols if c not in self._manual and larguras[c] > minimos[c]}
                if not folgas:
                    break
                c = max(folgas, key=folgas.get)
                larguras[c] -= min(folgas[c], max(8, sum(larguras.values()) - disponivel))
        for c in cols:
            self._largura(c, larguras[c], min(minimos[c], larguras[c]))
        self._base = {c: int(larguras[c]) for c in cols}
        self._ult = dict(self._base)
        self._posicionar()

    def _mudou_tamanho(self, e):
        """Só reage quando o tamanho da tabela mudou de verdade. Mexer nas colunas também dispara <Configure>:
        sem esta trava o reposicionamento se repetia sem parar (dezenas de vezes por segundo, CPU lá em cima)."""
        if (e.width, e.height) == self._tam:
            return
        self._tam = (e.width, e.height)
        if self._timer_pos is not None:
            self.after_cancel(self._timer_pos)
        self._timer_pos = self.after(60, self._posicionar_uma_vez)

    def _posicionar_uma_vez(self):
        self._timer_pos = None
        self._encaixar()
        self._posicionar()

    rolavel = False  # tabela com barra horizontal: as colunas não encolhem; o que não cabe aparece rolando

    def _encaixar(self):
        """A janela mudou de tamanho: as colunas cabem na largura da tabela (nenhuma fica para fora). Encolhe
        primeiro as que passam da largura planejada, depois até o título; a sobra vai para a coluna elástica."""
        disponivel = self.winfo_width() - self.MARGEM
        cols = self._colunas()
        if disponivel <= 54 or not cols:
            return
        larg = {c: int(self.column(c, "width")) for c in cols}
        minimo = {c: min(int(self.column(c, "minwidth")) or 30, larg[c]) for c in cols}
        excesso = sum(larg.values()) - disponivel
        # 1º tira das colunas maiores que a largura planejada da tela (ex.: uma que ganhou a sobra de um arraste),
        # depois de todas até o título
        planejada = {c: max(minimo[c], min(larg[c], self._declarada.get(c, larg[c]))) for c in cols}
        for piso in () if self.rolavel else (planejada, minimo):
            while excesso > 0:
                folgas = {c: larg[c] - piso[c] for c in cols if larg[c] > piso[c]}
                if not folgas:
                    break
                c = max(folgas, key=folgas.get)
                tira = min(folgas[c], max(8, excesso))
                larg[c] -= tira
                excesso -= tira
        if excesso < 0:  # sobrou espaço: vai para a elástica (ou a última)
            elastica = getattr(self, "_elastica", None) or next(
                (c for c in cols if str(self.column(c, "stretch")) in ("1", "True", "true")), cols[-1])
            if elastica in larg:
                larg[elastica] -= excesso
        for c in cols:
            self._largura(c, larg[c])

    def _largura(self, coluna: str, largura: int, minimo: int | None = None):
        """Muda a largura só se for diferente (cada mudança custa um redesenho e pode gerar outro <Configure>)."""
        if int(self.column(coluna, "width")) != int(largura):
            self.column(coluna, width=int(largura))
        if minimo is not None and int(self.column(coluna, "minwidth")) != int(minimo):
            self.column(coluna, minwidth=int(minimo))

    def _agendar_ajuste(self):
        if not self._ajuste_agendado:
            self._ajuste_agendado = True
            self.after(80, self.ajustar_colunas)

    def _apertou(self, e):
        self._arrastando = None
        if self.identify_region(e.x, e.y) == "separator":
            col = self.identify_column(e.x)  # a coluna cuja borda direita está sendo arrastada
            cols = self._colunas()
            if col.startswith("#") and col[1:].isdigit() and 1 <= int(col[1:]) <= len(cols):
                self._arrastando = cols[int(col[1:]) - 1]

    ordenavel = True  # telas que guardam os itens pela posição da linha desligam (venda, compra, estoque…)

    def _soltou(self, e):
        c, self._arrastando = self._arrastando, None
        if c is None and self.ordenavel and self.identify_region(e.x, e.y) == "heading":
            self.after_idle(lambda col=self.identify_column(e.x): self._ordenar_clique(col))
        if c is not None:
            self._manual.add(c)
            self.after(60, lambda: self.winfo_exists() and self._guardar_colunas(
                larguras={x: int(self.column(x, "width")) for x in self._manual if x in self._colunas()}))
            if c == getattr(self, "_elastica", None):  # a sobra passa para a vizinha da direita (ou da esquerda)
                cols = self._colunas()
                i = cols.index(c)
                livres = [x for x in (cols[i + 1:] + tuple(reversed(cols[:i]))) if x not in self._manual]
                self._elastica = livres[0] if livres else None
        self.after(20, self._posicionar)

    def _ordenar_clique(self, col: str) -> None:
        """Configurações locais > Geral: “Ordenar dados ao clicar no cabeçalho”. Clicar de novo inverte."""
        cols = self._colunas()
        if not (col.startswith("#") and col[1:].isdigit() and 1 <= int(col[1:]) <= len(cols)):
            return
        nome = cols[int(col[1:]) - 1]
        if self.heading(nome, "command") or not ler_config().get("ordenar_cabecalho", False):
            return
        self.ordenar_por(nome, desc=getattr(self, "_ordem", None) == (nome, False))
        self._ordem_guardada = self._ordem
        self._guardar_colunas(ordem=list(self._ordem))

    def ordenar_por(self, coluna: str, desc: bool = False) -> None:
        def chave(iid):
            texto = str(self.set(iid, coluna))
            limpo = texto.replace("R$", "").replace("%", "").replace(".", "").replace(",", ".").strip()
            try:
                return (0, float(limpo), "")
            except ValueError:
                return (1, 0.0, texto.lower())
        linhas = sorted(self.get_children(""), key=chave, reverse=desc)
        for n, iid in enumerate(linhas):
            self.move(iid, "", n)
            tags = [t for t in self.item(iid, "tags") if t not in ("par", "impar")] + ["par" if n % 2 else "impar"]
            self.item(iid, tags=tags)
        self._ordem = (coluna, desc)

    # ---------- posição ----------
    def _topo(self) -> int:
        """Altura do cabeçalho: as divisórias começam abaixo dele para não atrapalhar o arrastar das bordas."""
        if self._topo_cache is None:
            for y in range(0, 80, 2):
                if self.identify_region(5, y) != "heading":
                    self._topo_cache = y
                    break
            else:
                self._topo_cache = 0
        return self._topo_cache

    def _divisoria_clicada(self, *_a):
        """Clique na linha divisória não faz nada (o arraste da coluna é pelo cabeçalho)."""
        return "break"

    def _posicionar(self, _e=None):
        if not self.winfo_exists():
            return
        cols = self._colunas()
        # a coluna "elástica" é ajustada aqui mesmo (o Tk atualiza a largura tarde e as linhas ficavam no lugar errado)
        for c in cols:
            if str(self.column(c, "stretch")) in ("1", "True", "true"):
                self._elastica = c
                self.column(c, stretch=False)
        elastica = getattr(self, "_elastica", None)
        if elastica not in cols and self.winfo_width() > 50:
            # sem coluna elástica: reparte a sobra entre todas, proporcionalmente, para a tabela cobrir a tela toda
            base, ult = getattr(self, "_base", {}), getattr(self, "_ult", {})
            for c in cols:
                atual = int(self.column(c, "width"))
                if ult.get(c) != atual or c not in base:
                    base[c] = atual
            soma = sum(base[c] for c in cols)
            if soma and self.winfo_width() - self.MARGEM > soma and not self._arrastando:
                fator = (self.winfo_width() - self.MARGEM) / soma
                for c in cols:
                    self._largura(c, base[c] * fator)
            self._base, self._ult = base, {c: int(self.column(c, "width")) for c in cols}
        if elastica in cols and self.winfo_width() > 50 and not (self._arrastando == elastica):
            resto = sum(int(self.column(c, "width")) for c in cols if c != elastica)
            self._largura(elastica, max(int(self.column(elastica, "minwidth")) or 60, self.winfo_width() - resto - self.MARGEM))
        while len(self._divisorias) < len(cols):
            f = tk.Frame(self, width=1, background=COR["borda"], cursor="arrow")
            f.bind("<Button-1>", self._divisoria_clicada)
            self._divisorias.append(f)
        topo, x, posicoes = self._topo(), 0, []
        for c in cols:
            x += int(self.column(c, "width"))
            posicoes.append(x)
        if (topo, tuple(posicoes)) == self._pos_div:  # nada mudou: não mexe nas divisórias
            return
        self._pos_div = (topo, tuple(posicoes))
        for i, f in enumerate(self._divisorias):
            if i >= len(cols):
                f.place_forget()
            else:
                f.place(x=posicoes[i] - 1, y=topo, width=1, relheight=1, height=-topo)
        if self.ao_mudar_colunas:  # campos postos sobre as células (linha de digitação da venda) acompanham as colunas
            self.after_idle(self.ao_mudar_colunas)

    ao_mudar_colunas = None

    def insert(self, parent, index, iid=None, **kw):
        if "tags" not in kw:
            kw["tags"] = ("par" if len(self.get_children(parent)) % 2 else "impar",)
        self._agendar_ajuste()
        return super().insert(parent, index, iid, **kw)

    def delete(self, *itens):
        self._agendar_ajuste()
        if self._ocultas and set(itens) >= set(self.get_children("")):  # a tela vai redesenhar tudo: some com as escondidas também
            vivas = [i for i in self._ocultas if self.exists(i) and i not in itens]
            self._ocultas, self._posicoes_ocultas = [], {}
            if vivas:
                super().delete(*vivas)
        return super().delete(*itens)


class Rolavel(ttk.Frame):
    """Área com barra de rolagem vertical (roda do mouse também). Ponha os widgets em `.corpo`."""

    def __init__(self, mestre, so_quando_precisa: bool = False, **kw):
        super().__init__(mestre, **kw)
        self.so_quando_precisa = so_quando_precisa  # True: a barra só aparece se o conteúdo não couber
        self.tela = tk.Canvas(self, highlightthickness=0, borderwidth=0, background=COR["fundo"])
        self.barra = ttk.Scrollbar(self, orient="vertical", command=self.tela.yview)
        self.tela.configure(yscrollcommand=self.barra.set)
        self.barra.pack(side="right", fill="y")
        self.tela.pack(side="left", fill="both", expand=True)
        self.corpo = ttk.Frame(self.tela, padding=(0, 0, 8, 0))
        self._id = self.tela.create_window((0, 0), window=self.corpo, anchor="nw")
        self.corpo.bind("<Configure>", self._corpo_mudou)
        self.tela.bind("<Configure>", self._tela_mudou)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.tela.bind_all(seq, self._roda, add="+")

    def _corpo_mudou(self, _e=None):
        self.tela.configure(scrollregion=self.tela.bbox("all"))
        self._barra_se_precisa()

    def _tela_mudou(self, e):
        self.tela.itemconfigure(self._id, width=e.width)
        self._barra_se_precisa()

    def _barra_se_precisa(self):
        if not self.so_quando_precisa:
            return
        cabe = self.corpo.winfo_reqheight() <= self.tela.winfo_height()
        if cabe and self.barra.winfo_ismapped():
            self.barra.pack_forget(); self.tela.yview_moveto(0)
        elif not cabe and not self.barra.winfo_ismapped():
            self.barra.pack(side="right", fill="y", before=self.tela)

    def _roda(self, e):
        try:
            if not str(e.widget).startswith(str(self)):
                return
        except Exception:
            return
        if self.corpo.winfo_height() <= self.tela.winfo_height():
            return
        passo = -1 if (e.num == 4 or getattr(e, "delta", 0) > 0) else 1
        self.tela.yview_scroll(passo * 2, "units")


class Dica:
    """Balãozinho com o nome do botão ao passar o mouse (a barra mostra só o ícone e economiza espaço)."""

    def __init__(self, widget, texto: str):
        self.widget, self.texto, self.janela, self.id = widget, texto, None, None
        widget.bind("<Enter>", self._agendar, add="+")
        widget.bind("<Leave>", self._sumir, add="+")
        widget.bind("<ButtonPress>", self._sumir, add="+")

    def _agendar(self, _e=None):
        self._sumir()
        self.id = self.widget.after(350, self._mostrar)

    def _mostrar(self):
        if self.janela is not None or not self.widget.winfo_exists():
            return
        self.janela = tk.Toplevel(self.widget)
        self.janela.wm_overrideredirect(True)
        tk.Label(self.janela, text=self.texto, background="#fff8c6", foreground="#222", relief="solid", borderwidth=1,
                 padx=6, pady=2).pack()
        self.janela.wm_geometry(f"+{self.widget.winfo_rootx()}+{self.widget.winfo_rooty() + self.widget.winfo_height() + 4}")

    def _sumir(self, _e=None):
        if self.id:
            self.widget.after_cancel(self.id)
            self.id = None
        if self.janela is not None:
            self.janela.destroy()
            self.janela = None


def quadro(mestre, titulo: str | None = None, padding=12):
    """Quadro com cantos arredondados e, se houver, um título pequeno em negrito no topo."""
    externo = ttk.Frame(mestre, style="Card.TFrame", padding=padding)
    if titulo:
        ttk.Label(externo, text=titulo, style="Quadro.TLabel").pack(anchor="w", pady=(0, 6))
    interno = ttk.Frame(externo, style="Plano.TFrame")
    interno.pack(fill="both", expand=True)
    return externo, interno


_SIMBOLOS = None


def sem_simbolos(texto):
    """Tira os símbolos coloridos (emoji) de um texto; o que sobrar vazio vira '·'."""
    if not isinstance(texto, str):
        return texto
    return _SIMBOLOS.sub("", texto).strip() or "·"


def desligar_simbolos() -> None:
    """Modo mais leve (OpenSAC Fix > Desempenho e aparência): botões e rótulos sem símbolos coloridos.
    No Windows, cada símbolo que a fonte não tem faz o Tk procurar em todas as fontes na 1ª vez."""
    global _SIMBOLOS
    if _SIMBOLOS is not None:
        return
    import re
    _SIMBOLOS = re.compile("[\U00010000-\U0010ffff\u2190-\u21ff\u2300-\u23ff\u2600-\u27bf\u2b00-\u2bff\ufe0f]")
    for classe in (ttk.Button, ttk.Label, ttk.Checkbutton, ttk.Radiobutton, ttk.Menubutton, tk.Label, tk.Button):
        ini, cfg = classe.__init__, classe.configure

        def novo_ini(self, *a, _ini=ini, **k):
            if "text" in k:
                k["text"] = sem_simbolos(k["text"])
            _ini(self, *a, **k)

        def novo_cfg(self, cnf=None, _cfg=cfg, **k):
            if "text" in k:
                k["text"] = sem_simbolos(k["text"])
            return _cfg(self, cnf, **k)
        classe.__init__, classe.configure, classe.config = novo_ini, novo_cfg, novo_cfg


def aplicar_estilo(raiz) -> str:
    cfg = ler_config()
    aplicar_tema(cfg.get("tema", "logo"), cfg.get("fundo", "verde"), cfg.get("cores"))
    familia = escolher_fonte(raiz)
    for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(nome).configure(family=familia, size=10)
    raiz.configure(background=COR["fundo"])
    st = ttk.Style(raiz)
    st.theme_use("clam")
    st.configure(".", background=COR["fundo"], foreground=COR["texto"], font=(familia, 10),
                 bordercolor=COR["borda"], lightcolor=COR["card"], darkcolor=COR["card"])
    st.configure("TFrame", background=COR["fundo"])
    st.configure("Card.TFrame", background=COR["card"], relief="solid", borderwidth=1)
    st.configure("Plano.TFrame", background=COR["card"], borderwidth=0)
    st.configure("TLabel", background=COR["fundo"])
    st.configure("Card.TLabel", background=COR["card"])
    st.configure("Suave.TLabel", foreground=COR["suave"])
    st.configure("Titulo.TLabel", font=(familia, 16, "bold"))
    st.configure("Erro.TLabel", foreground=COR["vermelho"])
    st.configure("TEntry", fieldbackground=COR["card"], padding=(8, 5), insertcolor=COR["texto"])
    # lista aberta do Combobox, caixas de texto e menus suspensos seguem o tema (no escuro ficariam brancos)
    for chave, valor in (("*TCombobox*Listbox.background", COR["card"]), ("*TCombobox*Listbox.foreground", COR["texto"]),
                         ("*TCombobox*Listbox.selectBackground", COR["verde_logo"]),
                         ("*TCombobox*Listbox.selectForeground", "white"),
                         ("*Text.background", COR["card"]), ("*Text.foreground", COR["texto"]),
                         ("*Text.insertBackground", COR["texto"]), ("*Listbox.background", COR["card"]),
                         ("*Listbox.foreground", COR["texto"])):
        raiz.option_add(chave, valor)
    st.map("TEntry", fieldbackground=[("readonly", COR["fundo"]), ("disabled", COR["fundo"])],
           foreground=[("readonly", COR["suave"])])
    st.configure("TCombobox", fieldbackground=COR["card"], padding=(8, 5), insertcolor=COR["texto"], arrowcolor=COR["texto"])
    st.configure("Linha.TEntry", padding=(4, 0))  # campos dentro de uma linha de grade
    st.configure("Linha.TCombobox", padding=(4, 0))
    st.map("TCombobox", fieldbackground=[("readonly", COR["card"])], foreground=[("readonly", COR["texto"])],
           selectbackground=[("readonly", COR["card"])], selectforeground=[("readonly", COR["texto"])])
    st.configure("CardSuave.TLabel", background=COR["card"], foreground=COR["suave"])
    # valor só de leitura dentro de uma caixinha (como o original): o número não fica "solto" na janela
    st.configure("Caixa.TLabel", background=COR["fundo"], foreground=COR["texto"], relief="solid", borderwidth=1,
                 bordercolor=COR["borda"], padding=(8, 4))
    borda_btn = COR.get("borda_campo", "#8d99a6")  # todo botão tem contorno visível, como os campos
    st.configure("TButton", background=COR["card"], padding=(12, 6), relief="solid", borderwidth=1, width=0,
                 bordercolor=borda_btn, lightcolor=COR["card"], darkcolor=COR["card"], focuscolor=COR["card"])
    st.map("TButton", background=[("active", COR["hover"])], bordercolor=[("active", COR["acento"]), ("disabled", COR["borda"])])
    st.configure("Primario.TButton", background=COR["fundo_escuro"], foreground=COR["destaque"],
                 bordercolor=COR["fundo_escuro"], font=(familia, 10, "bold"))
    st.map("Primario.TButton", background=[("active", "#1c2a3a"), ("disabled", COR["borda"])],
           foreground=[("disabled", COR["suave"])])
    # botão só com desenho (barra da Vendas): sem moldura, aparece ao passar o mouse, como no original
    st.configure("Icone.TButton", padding=(5, 4), background=COR["card"], borderwidth=1, bordercolor=COR["card"],
                 lightcolor=COR["card"], darkcolor=COR["card"], relief="flat")
    st.map("Icone.TButton", background=[("active", COR["hover"])], bordercolor=[("active", COR["acento"])])
    st.configure("Mini.TButton", padding=(1, 5))  # "…" colado ao lado de um campo
    st.configure("Barra.TButton", padding=(9, 5), background=COR["card"], borderwidth=1, bordercolor=borda_btn)
    st.map("Barra.TButton", background=[("active", COR["hover"])], foreground=[("disabled", COR["borda"])])
    st.configure("Treeview", background=COR["card"], fieldbackground=COR["card"], rowheight=28, borderwidth=0)
    st.configure("Treeview.Heading", background=COR["fundo_escuro"], foreground="white", font=(familia, 10, "bold"),
                 relief="flat", padding=(4, 5))
    st.map("Treeview.Heading", background=[("active", "#1c2a3a")])
    st.map("Treeview", background=[("selected", COR["verde_logo"])], foreground=[("selected", "white")])
    st.configure("TNotebook", background=COR["fundo"], borderwidth=0, tabmargins=(0, 0, 0, 0))
    st.configure("TNotebook.Tab", background=COR["fundo"], foreground=COR["suave"], padding=(14, 7),
                 bordercolor=COR["borda"], lightcolor=COR["fundo"])
    # aba escolhida: cor cheia, letra branca em negrito e um pouco maior; as outras ficam apagadas
    st.map("TNotebook.Tab", background=[("selected", COR["verde_logo"]), ("active", COR["hover"])],
           foreground=[("selected", "white")], lightcolor=[("selected", COR["verde_logo"])],
           bordercolor=[("selected", COR["verde_logo"])], padding=[("selected", (18, 10))],
           font=[("selected", (familia, 10, "bold"))])
    if ler_config().get("cantos_arredondados", True):  # OpenSAC Fix > Desempenho e aparência
        _molduras(raiz, st, familia)
    if not ler_config().get("simbolos_botoes", True):
        desligar_simbolos()
    return familia


def _caixa(c, f):
    c.create_polygon(f(.22, .38), f(.5, .25), f(.78, .38), f(.78, .68), f(.5, .8), f(.22, .68), **c.traco)
    c.create_line(f(.22, .38), f(.5, .5), f(.78, .38), **c.linha)
    c.create_line(f(.5, .5), f(.5, .8), **c.linha)


def _pessoa(c, f):
    c.create_oval(f(.38, .2), f(.62, .44), **c.cheio)
    c.create_arc(f(.24, .5), f(.76, .98), start=0, extent=180, **c.cheio)


def _caminhao(c, f):
    c.create_rectangle(f(.16, .34), f(.58, .64), **c.cheio)
    c.create_polygon(f(.6, .42), f(.74, .42), f(.84, .54), f(.84, .64), f(.6, .64), **c.cheio)
    for x in (.3, .72):
        c.create_oval(f(x - .07, .62), f(x + .07, .76), fill=c.cor, outline=c.branco, width=c.largura)


def _carrinho(c, f):
    c.create_line(f(.16, .28), f(.28, .28), f(.36, .62), f(.74, .62), **c.linha)
    c.create_polygon(f(.3, .36), f(.82, .36), f(.76, .54), f(.35, .54), **c.cheio)
    for x in (.4, .7):
        c.create_oval(f(x - .05, .68), f(x + .05, .78), **c.cheio)


def _documento(c, f):
    c.create_polygon(f(.3, .18), f(.6, .18), f(.72, .3), f(.72, .82), f(.3, .82), **c.traco)
    for y in (.42, .54, .66):
        c.create_line(f(.38, y), f(.64, y), **c.linha)


def _moeda(seta_baixo: bool):
    def desenhar(c, f):
        c.create_oval(f(.2, .3), f(.6, .7), **c.traco)
        c.create_text(*f(.4, .5), text="$", fill=c.branco, font=c.fonte_pequena)
        y1, y2 = (.28, .62) if seta_baixo else (.62, .28)
        c.create_line(f(.74, y1), f(.74, y2), arrow="last", arrowshape=c.ponta, **c.linha)
    return desenhar


def _alerta(c, f):
    c.create_polygon(f(.5, .18), f(.84, .78), f(.16, .78), **c.traco)
    c.create_line(f(.5, .38), f(.5, .58), **c.linha)
    c.create_oval(f(.47, .65), f(.53, .71), **c.cheio)


def _devolver(c, f):
    c.create_arc(f(.24, .26), f(.76, .78), start=-90, extent=230, style="arc", outline=c.branco, width=c.largura * 1.4)
    c.create_line(f(.42, .78), f(.28, .78), arrow="last", arrowshape=c.ponta, **c.linha)


def _lista(c, f):
    for y in (.32, .5, .68):
        c.create_line(f(.22, y), f(.3, y + .06), f(.38, y - .06), **c.linha)
        c.create_line(f(.46, y), f(.8, y), **c.linha)


def _trocar(c, f):
    c.create_line(f(.24, .38), f(.74, .38), arrow="last", arrowshape=c.ponta, **c.linha)
    c.create_line(f(.76, .62), f(.26, .62), arrow="last", arrowshape=c.ponta, **c.linha)


DESENHOS = {"produtos": _caixa, "clientes": _pessoa, "fornecedores": _caminhao, "venda": _carrinho,
            "orcamento": _documento, "receber": _moeda(True), "pagar": _moeda(False), "atraso": _alerta,
            "devolucao": _devolver, "listas": _lista, "trocar": _trocar}


class Icone(tk.Canvas):
    """Ícone redondo colorido com um desenho simples (ou uma letra), feito em código: sem arquivos de imagem."""

    def __init__(self, mestre, cor: str, glifo: str, tamanho: int = 56):
        super().__init__(mestre, width=tamanho, height=tamanho, highlightthickness=0, background=COR["card"])
        self.create_oval(3, 3, tamanho - 3, tamanho - 3, fill=cor, outline=cor)
        desenho = DESENHOS.get(glifo)
        familia = tkfont.nametofont("TkDefaultFont").actual("family")
        if desenho is None:
            self.create_text(tamanho / 2, tamanho / 2, text=glifo, fill="white", font=(familia, int(tamanho * 0.36), "bold"))
            return
        self.cor, self.branco, self.largura = cor, "white", max(2, tamanho // 22)
        self.linha = {"fill": "white", "width": self.largura, "capstyle": "round", "joinstyle": "round"}
        self.traco = {"fill": "", "outline": "white", "width": self.largura}
        self.cheio = {"fill": "white", "outline": "white"}
        self.ponta = (tamanho * .14, tamanho * .16, tamanho * .06)
        self.fonte_pequena = (familia, int(tamanho * 0.2), "bold")
        desenho(self, lambda x, y: (x * tamanho, y * tamanho))


# botões dos cadastros que usam o mesmo desenho dos botões de Vendas
_ICONE_DO_BOTAO = {"primeiro": "primeira", "proximo": "proxima", "ultimo": "ultima", "novo": "nova"}


def emoldurar(janela) -> None:
    """Borda fina em volta da janela, para ela não parecer solta por cima das outras."""
    with contextlib.suppress(tk.TclError):
        janela.configure(highlightthickness=1, highlightbackground=COR["suave"], highlightcolor=COR["suave"])


BARRA_TAREFAS = 48  # espaço da barra de tarefas do Windows (a tela útil é a tela menos ela)


def area_util(jan) -> tuple[int, int]:
    return jan.winfo_screenwidth(), jan.winfo_screenheight() - BARRA_TAREFAS


def centralizar(jan, largura: int | None = None, altura: int | None = None, sobre=None):
    """Põe a janela no meio da tela (ou da janela `sobre`), no tamanho pedido sem passar da tela útil.
    Nunca menor do que o conteúdo precisa, para nada ficar cortado."""
    jan._centralizado = True
    jan.update_idletasks()
    sw, sh = area_util(jan)
    w = max(largura or jan.winfo_width(), jan.winfo_reqwidth())
    h = max(altura or jan.winfo_height(), jan.winfo_reqheight())
    w, h = min(w, sw - 16), min(h, sh - 40)  # 40: barra de título
    if sobre is not None and sobre.winfo_ismapped():
        x = sobre.winfo_rootx() + (sobre.winfo_width() - w) // 2
        y = sobre.winfo_rooty() + (sobre.winfo_height() - h) // 2
    else:
        x, y = (sw - w) // 2, (sh - h - 30) // 2
    x, y = min(max(x, 0), max(sw - w - 8, 0)), min(max(y, 0), max(sh - h - 32, 0))
    jan.geometry(f"{w}x{h}+{x}+{y}")


def centralizar_dialogo(evento):
    """Ligado na classe Toplevel: toda caixinha que abre pela 1ª vez vai para o meio da janela que a abriu."""
    jan = evento.widget
    if not isinstance(jan, tk.Toplevel) or getattr(jan, "_centralizado", False) or jan.wm_overrideredirect():
        return
    jan._centralizado = True
    pai = jan.master.winfo_toplevel() if jan.master is not None else None
    jan.after_idle(lambda: jan.winfo_exists() and centralizar(jan, sobre=pai))


_CTRL_LETRA = re.compile(r"<Control-([a-z])>")


class _Montagem(type):
    """A tela só fica se montou inteira: com o servidor fora do ar, a janela pela metade some e o aviso aparece (ver App.aviso_simples)."""
    def __call__(cls, *args, **kw):
        janela = cls.__new__(cls)
        api = getattr(args[0], "api", None) if args else None
        antes = getattr(api, "quedas", 0)
        try:
            janela.__init__(*args, **kw)
            if getattr(api, "quedas", 0) > antes and not cls.ABRE_SEM_SERVIDOR:
                raise ErroApi("não foi possível abrir esta tela agora: o servidor não respondeu. Tente de novo quando ele voltar")
        except Exception:
            with contextlib.suppress(Exception):
                janela.destroy()
            raise
        return janela


class Janela(tk.Toplevel, metaclass=_Montagem):
    ABRE_SEM_SERVIDOR = False  # as que servem justamente para quando ele não responde trocam para True
    ATALHOS_TELA: list[tuple[str, str]] = []  # (tecla, o que faz) mostrado no ⌨ F1 de cada tela
    AJUDA = "geral"  # tópico da Central de ajuda aberto pelo ❓ desta tela (toda tela nova precisa ter o seu)

    def __init__(self, app, titulo: str, tamanho: str):
        super().__init__(app)
        self.app = app
        self.title(titulo)
        self.geometry(tamanho)
        self._centralizado = True
        self.withdraw()  # só aparece já no meio da tela e do tamanho certo (sem pular de lugar)
        self.after_idle(lambda: self._abrir_no_meio(tamanho))
        self.configure(background=COR["fundo"])
        emoldurar(self)
        # sem transient(): no Windows uma janela "filha" perde os botões de minimizar e maximizar
        self.resizable(True, True)
        self.after(250, self._minimo_automatico)
        # em PC lento isto roda depois de a pessoa já estar num campo: o foco fica nele, não volta para a janela
        self.after(30, lambda: (self.lift(), (self.focus_lastfor() or self).focus_force()))
        self.bind("<F1>", lambda _e: (self.mostrar_atalhos(), "break")[1])
        for tecla in ("<Control-l>", "<Control-L>"):  # Ctrl+L = localizar o que a tela mostra (telas próprias trocam)
            self.bind(tecla, lambda _e: (self.localizar_geral(), "break")[1])
        self._dica = tk.Label(self, text="⌨ F1", font=("TkDefaultFont", 8), foreground=COR["suave"],
                              background=COR["fundo"], cursor="hand2", padx=3)
        self._dica.bind("<Button-1>", lambda _e: self.mostrar_atalhos())
        self._dica.place(relx=1.0, x=-4, y=1, anchor="ne")
        self._dica_ajuda = tk.Label(self, text="❓ Ajuda", font=("TkDefaultFont", 8), foreground=COR["suave"],
                                    background=COR["fundo"], cursor="hand2", padx=3)
        self._dica_ajuda.bind("<Button-1>", lambda _e: self.abrir_ajuda_da_tela())
        self._dica_ajuda.place(relx=1.0, x=-52, y=1, anchor="ne")
        self.after(150, lambda: (self._dica.lift(), self._dica_ajuda.lift()))

    def bind(self, sequence=None, func=None, add=None):
        """Com o Caps Lock ligado o Tk manda a letra maiúscula: sem ligar as duas, Ctrl+S, Ctrl+O… não funcionavam."""
        achado = _CTRL_LETRA.fullmatch(sequence) if isinstance(sequence, str) and func is not None else None
        if achado:
            super().bind(f"<Control-{achado[1].upper()}>", func, add)
        return super().bind(sequence, func, add)

    LOCALIZAR = ("localizar", "procurar")  # o método da tela que o Ctrl+L chama, o primeiro que existir

    def localizar_geral(self):
        """Ctrl+L em qualquer janela: o localizar da tela; se não tiver, vai para o campo de busca (o 1º campo de texto)."""
        for nome in self.LOCALIZAR:
            metodo = getattr(self, nome, None)
            if callable(metodo):
                return metodo()
        pilha = list(self.winfo_children())
        while pilha:
            w = pilha.pop(0)
            if isinstance(w, (ttk.Entry, tk.Entry)) and w.winfo_ismapped() and str(w.cget("state")) not in ("disabled", "readonly"):
                w.focus_set()
                w.select_range(0, "end")
                return w
            pilha.extend(w.winfo_children())
        return None

    def _abrir_no_meio(self, tamanho: str):
        if not self.winfo_exists():
            return
        try:
            largura, altura = (int(v) for v in tamanho.split("+")[0].split("x"))
        except ValueError:
            largura = altura = None
        guardado = _guardado_da_janela(self)
        if largura and guardado.get("tamanho"):  # como no original: volta do tamanho em que foi deixada
            sw, sh = area_util(self)
            largura, altura = min(int(guardado["tamanho"][0]), sw - 16), min(int(guardado["tamanho"][1]), sh - 40)
        centralizar(self, largura, altura)
        self.deiconify()
        if guardado.get("cheia") and largura:
            try:
                self.state("zoomed")
            except tk.TclError:
                pass  # fora do Windows a janela cheia tem outro nome
        self.after(900, self._anotar_tamanho)
        self.after(150, self._cursor_no_primeiro_campo)

    def nome_da_tela(self) -> str:
        tipo = next((str(v) for v in (getattr(self, "chave_tela", None), getattr(self, "tipo", None)) if isinstance(v, str)), "")
        return f"{type(self).__name__}:{tipo}" if tipo else type(self).__name__

    def _anotar_tamanho(self) -> None:
        if self.winfo_exists():
            self._tamanho_ao_abrir = (self.state(), self.winfo_width(), self.winfo_height())

    def _guardar_tamanho(self) -> None:
        """Só guarda se a pessoa mudou o tamanho: quem nunca mexeu continua com o tamanho padrão da tela."""
        antes = getattr(self, "_tamanho_ao_abrir", None)
        try:
            agora = (self.state(), self.winfo_width(), self.winfo_height())
        except tk.TclError:
            return
        if antes is None or agora == antes or agora[0] not in ("normal", "zoomed"):
            return
        if agora[0] == "zoomed":
            _guardar_da_janela(self, cheia=True)
        else:
            _guardar_da_janela(self, cheia=False, tamanho=[agora[1], agora[2]])

    def destroy(self):
        self._guardar_tamanho()
        ao_sair, self.ao_sair = getattr(self, "ao_sair", None), None
        if ao_sair:
            with contextlib.suppress(tk.TclError):
                ao_sair()  # antes de destruir: os campos ainda existem
        super().destroy()

    def _cursor_no_primeiro_campo(self) -> None:
        """Como no original: a janela abre com o cursor no primeiro campo (ou na lista). Tela que já escolheu outro lugar manda."""
        try:
            if self.focus_get() is not self:
                return
        except (tk.TclError, KeyError):
            return
        w = self
        for _ in range(60):
            w = w.tk_focusNext()
            if w is None or w is self or w.winfo_toplevel() is not self:
                return
            if isinstance(w, (ttk.Entry, tk.Entry, ttk.Treeview)):
                w.focus_set()
                if not isinstance(w, (ttk.Combobox, ttk.Treeview)):
                    w.select_range(0, "end")
                return

    def _minimo_automatico(self):
        """Toda janela tem um tamanho mínimo: o que o conteúdo precisa (ou o que a tela definiu, se for maior),
        para não encolher até as coisas sumirem. Nunca maior que a tela."""
        if not self.winfo_exists():
            return
        mw, mh = self.minsize() or (1, 1)  # o mínimo que a tela já definiu vale, mas nunca abaixo do conteúdo
        self.update_idletasks()
        # não encolhe abaixo do que o conteúdo precisa (botões, campos e totais sempre à vista), nem passa da tela
        sw, sh = area_util(self)
        self.minsize(min(max(360, mw, self.winfo_reqwidth()), sw - 16), min(max(260, mh, self.winfo_reqheight()), sh - 40))

    def abrir_ajuda_da_tela(self):
        from opensac_terminal.telas.ajuda import abrir_ajuda
        abrir_ajuda(self.app, topico=self.AJUDA)

    def mostrar_atalhos(self):
        """Quadro pequeno e translúcido com as teclas desta tela; some ao clicar, Esc ou depois de alguns segundos."""
        if getattr(self, "_quadro_teclas", None) is not None and self._quadro_teclas.winfo_exists():
            self._quadro_teclas.destroy()
            return
        lista = list(self.ATALHOS_TELA) + [("F1", "Mostrar/ocultar esta lista"), ("F12", "Calculadora")]
        if not any(t.replace(" ", "").lower() == "ctrl+l" for t, _d in lista):
            lista.append(("Ctrl + L", "Localizar"))
        p = self._quadro_teclas = tk.Toplevel(self)
        p.overrideredirect(True)
        emoldurar(p)
        try:
            p.attributes("-alpha", 0.96)
        except tk.TclError:
            pass  # sem transparência no sistema: fica opaco
        quadro_ = tk.Frame(p, background=COR["card"], padx=12, pady=8, highlightthickness=1,
                           highlightbackground=COR["verde_logo"], highlightcolor=COR["verde_logo"])
        quadro_.pack()
        tk.Label(quadro_, text="Atalhos desta tela", background=COR["card"], foreground=COR["verde_logo"],
                 font=("TkDefaultFont", 9, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        for n, (tecla, texto) in enumerate(lista, start=1):
            tk.Label(quadro_, text=tecla, background=COR["card"], foreground=COR["verde_logo"],
                     font=("TkDefaultFont", 9, "bold")).grid(row=n, column=0, sticky="w", padx=(0, 12))
            tk.Label(quadro_, text=texto, background=COR["card"], foreground=COR["texto"],
                     font=("TkDefaultFont", 9)).grid(row=n, column=1, sticky="w")
        p.update_idletasks()
        x = self.winfo_rootx() + self.winfo_width() - p.winfo_reqwidth() - 8
        p.geometry(f"+{max(x, 0)}+{self.winfo_rooty() + 24}")
        for w in (p, quadro_, *quadro_.winfo_children()):
            w.bind("<Button-1>", lambda _e: p.destroy())
        self.bind("<Escape>", lambda _e: p.destroy() if p.winfo_exists() else None, add="+")
        p.after(12000, lambda: p.winfo_exists() and p.destroy())

    def barra(self, botoes, so_icone: bool = False, imagens: bool = False):
        """Barra de ferramentas plana. botoes: lista de (texto, comando, nome[, abreviação]) ou None para separador.
        so_icone: mostra o símbolo e a abreviação (ex.: "◀ ANT."); o texto inteiro aparece ao passar o mouse.
        imagens: só o desenho de assets/icones/barra/<nome>.png (apagado quando desabilitado), nome ao passar o mouse,
        como no original.
        Tudo fica numa linha só, no meio da altura da moldura; se faltar espaço, as abreviações somem (da direita para a esquerda)."""
        quadro = ttk.Frame(self, style="Card.TFrame", padding=5, height=42)  # o respiro deixa os cantos arredondados à mostra
        quadro.pack(fill="x", padx=12, pady=(18, 6))  # em cima fica o "Ajuda · F1", sem encostar na moldura
        criados, itens, textos = {}, [], {}
        for item in botoes:
            if item is None:
                itens.append(ttk.Separator(quadro, orient="vertical"))
                continue
            texto, comando, nome, *abrev = item
            arquivo = PASTA_ICONES_BARRA / f"{_ICONE_DO_BOTAO.get(nome, nome)}.png"
            if imagens and arquivo.exists():
                liga = tk.PhotoImage(file=str(arquivo), master=self)
                desliga = tk.PhotoImage(file=str(arquivo.with_name(arquivo.stem + "_off.png")), master=self)
                self._imagens_barra = getattr(self, "_imagens_barra", []) + [liga, desliga]  # o Tk apaga imagens sem dono
                b = ttk.Button(quadro, image=(liga, "disabled", desliga), command=comando, style="Icone.TButton", takefocus=0)
                Dica(b, texto.split(" ", 1)[1] if " " in texto else texto)
                itens.append(b)
                criados[nome] = b
                continue
            icone = texto.split(" ")[0]
            curto = f"{icone} {abrev[0]}" if abrev else icone
            b = ttk.Button(quadro, text=curto if so_icone else texto, command=comando, style="Barra.TButton")
            if so_icone:
                Dica(b, texto.split(" ", 1)[1] if " " in texto else texto)
                textos[b] = (curto, icone)
            itens.append(b)
            criados[nome] = b
        ultima = [0]

        def larguras():
            return [10 if isinstance(w, ttk.Separator) else w.winfo_reqwidth() + 4 for w in itens]

        def reflow(_e=None):
            """Uma linha, alinhada à esquerda e no meio da altura; só quebra linha se nem os símbolos sozinhos couberem (nenhum botão fica cortado)."""
            largura = quadro.winfo_width()
            if largura <= 1 or largura == ultima[0]:
                return
            ultima[0] = largura
            for b, (curto, _icone) in textos.items():
                b.configure(text=curto)
            for b in reversed([w for w in itens if w in textos]):
                quadro.update_idletasks()
                if sum(larguras()) <= largura - 10:
                    break
                b.configure(text=textos[b][1])
            quadro.update_idletasks()
            linhas, atual, x = [], [], 0
            for w, larg in zip(itens, larguras(), strict=True):
                if x + larg > largura - 10 and atual:
                    linhas.append(atual)
                    atual, x = [], 0
                if isinstance(w, ttk.Separator) and not atual:
                    w.place_forget()
                    continue  # separador no começo da linha não serve para nada
                atual.append((w, larg))
                x += larg
            linhas.append(atual)
            altura = max([w.winfo_reqheight() for w in itens if not isinstance(w, ttk.Separator)] or [30])
            passo, margem = altura + 4, 8  # margem: os botões ficam inteiros dentro da moldura arredondada, no meio da altura
            for n, linha in enumerate(linhas):
                x = 6
                for w, larg in linha:
                    sep = isinstance(w, ttk.Separator)
                    y = margem + n * passo
                    w.place(x=x + (4 if sep else 2), y=y + (5 if sep else 0), **({"height": altura - 10} if sep else {}))
                    x += larg
            quadro.configure(height=2 * margem + len(linhas) * passo - 4)

        quadro.bind("<Configure>", reflow)
        quadro.after_idle(reflow)
        return quadro, criados


_mostrar_original = commondialog.Dialog.show
_caixinha_original = simpledialog.Dialog.__init__


_DO_PYTHON = (  # mensagens que o próprio Python dá, em inglês, para valor digitado errado
    (re.compile(r"Invalid isoformat string: ['\"]?([^'\"]*)['\"]?"), "data inválida: {} (use DD/MM/AAAA)"),
    (re.compile(r"time data ['\"]?(.*?)['\"]? does not match format \S+( \S+)?"), "data ou hora inválida: {}"),
    (re.compile(r"could not convert string to float: ['\"]?([^'\"]*)['\"]?"), "isto não é um número: {}"),
    (re.compile(r"invalid literal for int\(\) with base 10: ['\"]?([^'\"]*)['\"]?"), "isto não é um número inteiro: {}"),
    (re.compile(r"(?:month|day|hour|minute|second|year) (?:must be in|is out of range)[^\n]*|day of month[^\n]*"), "esta data não existe"),
    (re.compile(r"not enough values to unpack[^\n]*|list index out of range"), "confira o que foi digitado"),
    (re.compile(r"['\"]?[\w-]+['\"]? codec can't (?:decode|encode)[^\n]*"), "o arquivo não é deste tipo ou está estragado"),
    (re.compile(r"Expecting (?:value|property name|',' delimiter|':' delimiter)[^\n]*|(?:Extra data|Unterminated string)[^\n]*"), "o arquivo não é deste tipo ou está estragado"),
)
_DO_SISTEMA = re.compile(r"\[(?:Errno|WinError) (-?\d+)\] ([^\n:]*)(?:: (['\"])(.*?)\3(?: -> (['\"]).*?\5)?)?")
_MOTIVOS = {  # número do erro (Linux e Windows) → explicação
    **dict.fromkeys((2, 3, 20), "o arquivo ou a pasta não existe"),
    **dict.fromkeys((5, 13, 32, 33), "sem permissão, ou está aberto em outro programa"),
    **dict.fromkeys((28, 112), "o disco está cheio"), **dict.fromkeys((36, 206), "o nome é comprido demais"),
    **dict.fromkeys((22, 123), "o nome do arquivo ou da pasta não é aceito"), **dict.fromkeys((17, 183), "já existe"),
    **dict.fromkeys((-2, -3, -5, 11001, 11004), "não achei este endereço: confira se está escrito certo e se há internet"),
    **dict.fromkeys((111, 1225, 10061), "o outro lado recusou a ligação: confira o endereço e a porta"),
    **dict.fromkeys((110, 10060), "demorou demais para responder"), **dict.fromkeys((101, 113, 10051, 10065), "sem rede"),
    21: "isto é uma pasta, não um arquivo"}


def _motivo_do_sistema(m) -> str:
    motivo = _MOTIVOS.get(int(m[1]), f"o sistema não deixou (erro {m[1]})")
    return motivo + (f": {m[4]}" if m[4] else "")


_SEM_FIM = re.compile(r"(\S{80})\S{40,}")  # texto enorme sem espaço (código colado no campo errado) fazia o aviso passar da tela


def em_portugues(texto) -> str:
    """Troca a mensagem em inglês do Python pela explicação em português; o resto do texto fica como está."""
    texto = _DO_SISTEMA.sub(_motivo_do_sistema, str(texto))
    for padrao, nosso in _DO_PYTHON:
        texto = padrao.sub(lambda m, n=nosso: n.format((m[1] or "(vazio)")[:40] if m.re.groups else ""), texto)
    return _SEM_FIM.sub(r"\1…", texto)


def janela_ativa(raiz, menos=None):
    """A janela em que a pessoa está mexendo: a usada por último que ainda está aberta (o menu inicial é a raiz)."""
    for jan in reversed(getattr(raiz, "_janelas_usadas", [])):
        if jan is not menos and jan.winfo_exists() and jan.winfo_viewable():
            return jan
    return raiz


def _dono(pedido, menos=None):
    """Sem dono, ou com o menu inicial como dono: vale a janela em uso. Outro dono fica como foi pedido."""
    if pedido is None:
        pedido = tk._default_root
    return janela_ativa(pedido, menos) if isinstance(pedido, tk.Tk) else pedido


def manter_janela_na_frente(raiz) -> None:
    """Aviso, pergunta ou caixinha sem dono (ou com o menu inicial como dono) fazia o Windows trazer o menu para a
    frente e esconder a tela aberta (Vendas, Produtos, Contas…). Aqui o dono passa a ser sempre a janela em uso."""
    raiz._janelas_usadas = []  # da mais antiga para a usada por último

    def usou(evento):
        try:
            jan = evento.widget.winfo_toplevel()
        except (AttributeError, tk.TclError):
            return
        raiz._janelas_usadas = [j for j in raiz._janelas_usadas if j is not jan and j.winfo_exists()] + [jan]
    raiz.bind_all("<FocusIn>", usou, add="+")

    def abriu(evento):  # tela que acabou de abrir já é a em uso, mesmo antes de o Windows dar o foco a ela
        if isinstance(evento.widget, tk.Toplevel) and not evento.widget.wm_overrideredirect():
            usou(evento)
    raiz.bind_all("<Map>", abriu, add="+")

    def mostrar(self, **opcoes):  # messagebox, filedialog e colorchooser passam todos por aqui
        self.options.update(opcoes)
        if self.options.get("message"):
            self.options["message"] = em_portugues(self.options["message"])
        dono = _dono(self.options.get("parent"))
        if dono is not None:
            self.options["parent"] = self.master = dono
        return _mostrar_original(self)

    def prender(self, master=None):
        return tk.Wm.wm_transient(self, master if master is None else _dono(master, self))

    def caixinha(self, parent, title=None):  # askstring e afins: ao fechar, o Tk devolve o foco ao dono
        _caixinha_original(self, _dono(parent), title)
    commondialog.Dialog.show = mostrar
    simpledialog.Dialog.__init__ = caixinha
    tk.Toplevel.transient = tk.Toplevel.wm_transient = prender


def ligar_teclado(raiz) -> None:
    """Teclado em todas as janelas, sem atrapalhar a digitação:
    - ↑ / ↓ numa caixa de texto de uma linha (ou num botão/caixa de marcar) vão para o campo anterior / seguinte
      (numa caixa de uma linha as setas para cima e para baixo não têm outro uso). Telas que usam ↑/↓ para outra coisa
      (sugestões de produto, Localizar, itens da venda) continuam mandando: a regra delas vem antes.
    - Enter numa caixa que não tem ação própria passa para o próximo campo (no original ele só confere e seleciona o campo).
    - Tab pula os campos que são só de leitura, como no original.
    - Clicar num campo seleciona tudo o que está nele, como no original: digitar troca o valor. O segundo clique põe o cursor.
    - Lista sem linha marcada: a primeira seta marca a primeira linha (antes o Tk não fazia nada)."""
    manter_janela_na_frente(raiz)

    def mover(evento, passo: int):
        w = evento.widget
        try:
            alvo = w.tk_focusNext() if passo > 0 else w.tk_focusPrev()
        except (tk.TclError, KeyError):
            return None
        if alvo is not None and alvo is not w:
            alvo.focus_set()
            if isinstance(alvo, (tk.Entry, ttk.Entry)) and not isinstance(alvo, ttk.Combobox):
                try:
                    alvo.select_range(0, "end")
                except tk.TclError:
                    pass
        return "break"

    # Campo só de leitura não prende o Tab (a caixa de escolha é "readonly" e continua no caminho)
    raiz.tk.eval("""proc ::ttk::takefocus {w} {
        expr {[$w instate !disabled] && [winfo viewable $w] && !([winfo class $w] eq "TEntry" && [$w instate readonly])}
    }""")
    clique = {"campo": None, "pronto": None}  # campo que está sendo clicado e campo que já foi selecionado nesta visita

    def apertou(evento):
        clique["campo"] = evento.widget

    def ganhou_foco(evento):
        if clique["campo"] is not evento.widget:  # chegou por Tab, Enter ou pelo programa: o clique seguinte só põe o cursor
            clique["pronto"] = evento.widget

    def perdeu_foco(evento):
        if clique["pronto"] is evento.widget:
            clique["pronto"] = None

    def soltou(evento):
        w, clique["campo"] = evento.widget, None
        if clique["pronto"] is w:
            return
        clique["pronto"] = w
        try:
            if not w.selection_present():  # arrastou para marcar um pedaço: respeita
                w.select_range(0, "end")
                w.icursor("end")
        except tk.TclError:
            pass
    for classe in ("TEntry", "Entry", "TSpinbox"):
        for ev, acao in (("<ButtonPress-1>", apertou), ("<FocusIn>", ganhou_foco), ("<FocusOut>", perdeu_foco), ("<ButtonRelease-1>", soltou)):
            raiz.bind_class(classe, ev, acao, add="+")

    for classe in ("TEntry", "Entry", "TCheckbutton", "TRadiobutton", "TButton", "Button", "Checkbutton", "Radiobutton"):
        raiz.bind_class(classe, "<Down>", lambda e: mover(e, 1), add="+")
        raiz.bind_class(classe, "<Up>", lambda e: mover(e, -1), add="+")

    def primeira_linha(evento):
        """Lista sem linha em foco: a seta (que o Tk ignoraria) marca a primeira linha."""
        g = evento.widget
        try:
            filhos = g.get_children()
            if filhos and not g.focus():
                g.focus(filhos[0])
                g.selection_set(filhos[0])
                g.see(filhos[0])
        except tk.TclError:
            pass
    for tecla in ("<Down>", "<Up>"):
        raiz.bind_class("Treeview", tecla, primeira_linha, add="+")

    def enter_avanca(evento):
        """Enter numa caixa sem ação própria vai para o próximo campo (só com a opção ligada). Se a caixa ou a janela já
        usam o Enter (pesquisar, OK, adicionar item), nada muda: a ação delas continua valendo."""
        w = evento.widget
        from opensac_terminal.opcoes_locais import opcao
        if not opcao("enter_avanca"):  # no original o Enter não muda de campo
            return None
        try:
            if w.bind("<Return>") or w.winfo_toplevel().bind("<Return>") or str(w.cget("state")) == "readonly" \
                    and not isinstance(w, ttk.Combobox):
                return None
        except tk.TclError:
            return None
        return mover(evento, 1)
    for classe in ("TEntry", "Entry", "TCombobox", "TSpinbox", "Spinbox"):
        raiz.bind_class(classe, "<Return>", enter_avanca, add="+")
        raiz.bind_class(classe, "<KP_Enter>", enter_avanca, add="+")


def editar_ao_digitar(ent, comecar) -> None:
    """Como no original: com o registro só aberto para ver, digitar num campo já começa a alteração, trocando o que estava nele.
    `comecar` libera o registro e diz se este campo pode ser mudado."""
    def tecla(evento):
        if "readonly" not in ent.state() or len(evento.char) != 1 or not evento.char.isprintable() or evento.state & 0x4:
            return
        if comecar():
            ent.focus_set()
            ent.select_range(0, "end")  # a própria tecla entra em seguida, no lugar do texto
    ent.bind("<KeyPress>", tecla, add="+")


def botoes_ok_cancelar(rodape, ok, cancelar, **margem) -> None:
    """OK e Cancelar no canto direito. O Tab passa primeiro no OK, como no original (a ordem do Tab é a de criação)."""
    b = ttk.Button(rodape, text="✖ Cancelar", command=cancelar)
    b.pack(side="right")
    ttk.Button(rodape, text="✔ OK", style="Primario.TButton", command=ok).pack(side="right", **(margem or {"padx": 8}))
    b.lift()


def montar_grade(mestre, colunas, **opcoes) -> "Grade":
    """Tabela pronta. colunas: lista de (id, título, largura, alinhamento 'w'|'e'|'center', elástica?). Preenche a largura toda."""
    ids = tuple(c[0] for c in colunas)
    grade = Grade(mestre, columns=ids, show="headings", selectmode=opcoes.pop("selectmode", "browse"), **opcoes)
    for cid, texto, larg, anc, elastica in colunas:
        grade.heading(cid, text=texto, anchor=anc)
        grade.column(cid, width=larg, anchor=anc, stretch=bool(elastica))
    return grade


def digitar_em_maiusculas(janela, variaveis) -> None:
    """Como no original: o que se digita nesses campos já aparece em maiúsculas (Configurações gerais > Geral desliga).
    Só mexe no campo que está com o cursor: mostrar um cadastro antigo não muda nada."""
    if (getattr(janela.app, "prefs", None) or {}).get("textos_maiusculos", "1") != "1":
        return

    def mudou(var):
        texto = var.get()
        if texto == texto.upper():
            return
        try:
            foco = janela.focus_get()
            if foco is not None and getattr(foco, "var", None) is var:  # caixa de várias linhas
                cursor = foco.index("insert")
                var.set(texto.upper())
                foco.mark_set("insert", cursor)
            elif foco is not None and str(foco.cget("textvariable")) == str(var):
                cursor = foco.index("insert")
                var.set(texto.upper())
                foco.icursor(cursor)
        except (tk.TclError, KeyError):  # o foco está noutra janela ou num campo sem variável
            return
    for var in variaveis:
        var.trace_add("write", lambda *_, v=var: mudou(v))
