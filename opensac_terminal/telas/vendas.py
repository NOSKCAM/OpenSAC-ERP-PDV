"""Venda, orçamento, busca de produto e vendas realizadas."""
import tempfile
import time
import tkinter as tk
import uuid
from datetime import date
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from opensac_core.dinheiro import arredondar, num_txt, repartir_desconto
from opensac_core.servicos import numero_visivel
from opensac_terminal.busca import filtrar_produtos, preferencias
from opensac_terminal.cliente import ErroApi
from opensac_terminal.leitor import DetectorLeitor
from opensac_terminal.opcoes_locais import (
    colunas_extras,
    detalhes_produto,
    opcao,
    valor_coluna,
)
from opensac_terminal.telas.base import (
    CASAS,
    COR,
    Grade,
    Janela,
    abrir_arquivo,
    brl,
    brl_preco,
    digitar_em_maiusculas,
    emoldurar,
    ler_config,
    ligar_ficha_produto,
    montar_grade,
    para_numero,
    quadro,
)
from opensac_terminal.telas.consulta_precos import precos_nas_tabelas
from opensac_terminal.telas.filtro_movimento import FiltroMovimento, MostrarMais
from opensac_terminal.telas.lista_sugestoes import (
    LARGURA,
    ListaSugestoes,
    linha_produto,
)
from opensac_terminal.telas.localizar import localizar_produto
from opensac_terminal.telas.pessoas import JanelaPessoas


def _numero(venda: dict) -> str:
    """Número para mostrar (na mão dupla com o Tecnobyte o orçamento e a venda esperando têm outro número por dentro)."""
    return str(venda.get("numero") or venda["id"])


class JanelaVendas(Janela):
    """Vendas realizadas: mostra a situação de cada uma e permite estornar (Shift+F2)."""
    AJUDA = "vendas"
    ATALHOS_TELA = [("Shift + F2", "Estornar a venda selecionada"), ("F5", "Pedido em PDF")]


    def __init__(self, app):
        super().__init__(app, "Vendas realizadas", "780x460")
        self.barra([("⟳ Atualizar", self.carregar, "atualizar"), None, ("Estornar venda (Shift+F2)", self.estornar, "estornar"),
                    None, ("🖨 Pedido em PDF (F5)", self.imprimir, "pdf"), None,
                    ("↩ Devolver itens", self.devolver, "devolver")])
        self.bind("<F5>", lambda _e: (self.imprimir(), "break")[1])
        corpo = ttk.Frame(self, style="Card.TFrame", padding=6)
        corpo.pack(fill="both", expand=True, padx=12, pady=6)
        cols = ("id", "data", "cliente", "total", "situacao")
        self.arvore = Grade(corpo, columns=cols, show="headings", selectmode="browse")
        for col, cab, larg in zip(cols, ("Venda", "Data", "Cliente", "Total", "Situação"), (70, 100, 300, 110, 120)):
            self.arvore.heading(col, text=cab)
            self.arvore.column(col, width=larg, anchor="w")
        self.arvore.tag_configure("estornada", foreground="#9ca3af")
        self.arvore.tag_configure("orçamento", foreground="#d97706")
        self.arvore.tag_configure("concluída", foreground="#16a34a")
        self.arvore.pack(fill="both", expand=True)
        self.rotulo = MostrarMais(self, self.carregar)
        self.rotulo.pack(fill="x", padx=16, pady=(0, 10))
        self.bind("<Shift-F2>", lambda _e: (self.estornar(), "break")[1])
        self.carregar()

    def carregar(self):
        try:
            dados = self.app.api.vendas(**self.rotulo.da_consulta({}))
        except ErroApi as e:
            self.rotulo.config(text=str(e))
            return
        self.arvore.delete(*self.arvore.get_children())
        for v in dados:
            self.arvore.insert("", "end", iid=str(v["id"]), tags=(v["situacao"],),
                               values=(_numero(v), "/".join(reversed(str(v["data"])[:10].split("-"))), v["cliente"], brl(v["total"]),
                                       v["situacao"].capitalize()))
        self.rotulo.mostrar(len(dados))

    def estornar(self) -> bool:
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo("Estornar", "Escolha uma venda na lista.")
            return False
        situacao = self.arvore.item(sel[0], "tags")[0]
        if situacao == "estornada":
            messagebox.showinfo("Estornar", f"A venda {sel[0]} já foi estornada.")
            return False
        if situacao == "orçamento":
            messagebox.showinfo("Estornar", "Orçamento não foi concluído: não há o que estornar.")
            return False
        if not messagebox.askyesno("Estornar venda", f"Estornar a venda {sel[0]}?\nO estoque volta e as parcelas a receber são excluídas."):
            return False
        try:
            feito = self.app.api.estornar_venda(int(sel[0]))
        except ErroApi as e:
            messagebox.showerror("Estornar", str(e))
            return False
        self._maquininha(feito)
        self.carregar()
        return True


    def _maquininha(self, feito) -> None:
        if (feito or {}).get("maquininha"):
            from opensac_terminal.telas.maquininha import oferecer_estorno
            oferecer_estorno(self, self.app.api, feito)

    def devolver(self):
        from opensac_terminal.telas.devolucao import (
            JanelaDevolucao,  # evita importação circular
        )
        sel = self.arvore.selection()
        return JanelaDevolucao(self.app, int(sel[0]) if sel else None)

    def imprimir(self, destino: str | None = None, abrir: bool = True) -> str | None:
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo("Pedido em PDF", "Escolha uma venda na lista.")
            return None
        return self.app.salvar_pdf(int(sel[0]), destino, abrir)

class CampoBusca(ttk.Frame):
    """Campo com sugestões enquanto digita: setas movem, Enter escolhe, Esc fecha, clique também escolhe."""

    def __init__(self, mestre, janela, buscar, rotulo, ao_escolher, largura=44, listar_tudo=None, ao_enter_sem_lista=None):
        super().__init__(mestre, style="Plano.TFrame")
        self.ao_enter_sem_lista = ao_enter_sem_lista  # Enter com produto já escolhido e lista fechada
        self.digitado = ""   # o que foi digitado antes de escolher (leitor de código de barras digita o código)
        self.via_enter = False
        self.janela, self.buscar, self.rotulo, self.ao_escolher = janela, buscar, rotulo, ao_escolher
        self.listar_tudo = listar_tudo
        self.escolhido = None
        self.ao_subir_fechada = None  # ↑ sem lista aberta (ex.: voltar para a lista de itens)
        self.texto_escolhido = None   # texto que fica no campo depois de escolher (padrão: o mesmo da lista)
        self.tab_avanca = False       # True: Tab escolhe e passa para o próximo campo (não lança o item)
        self.ao_codigo_inexistente = None  # Tab com texto que não acha nada
        self.ao_texto_livre = None  # chamado com o texto quando Enter não tem lista nem produto (etiqueta de balança)
        self.sugestoes: list = []
        self.modo_busca = None  # None = código e descrição juntos (usar_lista_produtos lê a opção do computador)
        self._rico = None
        self.destaque = None  # texto -> parte que vira negrito (PDV tira o “3*” da quantidade)
        self._programatico = False
        self.var = tk.StringVar()
        self.entrada = ttk.Entry(self, textvariable=self.var, width=largura)
        self.entrada.pack(fill="x")
        self.lista = tk.Listbox(janela, height=1, activestyle="none", exportselection=False, relief="solid",
                                borderwidth=1, highlightthickness=0, background=COR["card"],
                                selectbackground=COR["acento"], selectforeground="white")
        self.var.trace_add("write", lambda *_: self._digitou())
        for tecla, fn in (("<Down>", lambda: self.mover(1)), ("<Up>", lambda: self.mover(-1)),
                          ("<Escape>", self.fechar)):
            self.entrada.bind(tecla, lambda _e, f=fn: (f(), "break")[1])  # "break": a tecla não vai para o campo
        for tecla in ("<Return>", "<KP_Enter>"):
            self.entrada.bind(tecla, lambda _e: (self.enter(), "break")[1])
        self.entrada.bind("<Tab>", self.tab)
        self.ao_localizar = None  # Alt+↓: tela de pesquisa (como no original); sem ela, lista todos aqui
        self.entrada.bind("<Alt-Down>", lambda _e: (self.ao_localizar() if self.ao_localizar else self.atualizar(tudo=True), "break")[1])
        self.entrada.bind("<Control-Down>", lambda _e: (self.atualizar(tudo=True), "break")[1])  # lista todos aqui mesmo
        self.ao_f7 = None  # F7 com a lista aberta: preço do produto marcado em todas as tabelas (manual)
        self.entrada.bind("<F7>", self._f7)
        self._fechar_id = None
        self.entrada.bind("<FocusOut>", lambda _e: self._fechar_depois())
        self.lista.bind("<ButtonRelease-1>", lambda e: self.confirmar(self.lista.nearest(e.y)))

    def _fechar_depois(self):
        """Saiu do campo: fecha a lista daqui a pouco (dá tempo do clique na lista ser lido). Cancela um fechamento
        já agendado: com dois agendados, só o último era cancelado e o outro fechava a lista recém-aberta."""
        self._cancelar_fechar()
        self._fechar_id = self.after(150, self._fechar_agendado)

    def _fechar_agendado(self):
        self._fechar_id = None
        self.fechar()

    def _cancelar_fechar(self):
        # sem isto, um fechamento agendado por uma saída anterior fechava a lista que acabou de abrir
        if self._fechar_id is not None:
            self.after_cancel(self._fechar_id)
            self._fechar_id = None

    def _digitou(self):
        if self._programatico:
            return
        self.escolhido = None  # mexeu no texto: a escolha anterior deixa de valer
        self.atualizar()

    def _definir_texto(self, texto: str):
        self._programatico = True
        self.var.set(texto)
        self._programatico = False

    def usar_lista_produtos(self, cfg: dict | None = None, preco_de=None, produtos=None):
        """Campo de produto: Alt+↓ abre a pesquisa (como no original); procura conforme Configurações locais >
        Produtos e, com a opção “lista em colunas” ligada, mostra código | descrição | preço | estoque."""
        self.modo_busca = opcao("prod_busca_modo", cfg)
        if produtos is not None:
            self.ao_localizar = lambda: localizar_produto(self.janela, produtos(), self.escolher_item, preco_de)
        if not opcao("prod_busca_colunas", cfg):
            return
        self.lista.destroy()
        cab = ("Código", "Descrição", "Custo" if preco_de else "Preço") + (("Estoque",) if opcao("prod_loc_estoque", cfg) else ())
        self.lista = ListaSugestoes(self.janela, cab)
        self.lista.bind("<ButtonRelease-1>", lambda e: self.confirmar(self.lista.nearest(e.y)))
        self._rico = (cfg, preco_de)

    def _buscar(self, texto: str, todos: bool = False):
        with preferencias(modo=self.modo_busca, limite=300 if todos else None):
            return self.buscar(texto)

    def atualizar(self, tudo: bool = False):
        texto = self.var.get()
        self.sugestoes = self.listar_tudo() if tudo and self.listar_tudo and not texto.strip() \
            else self._buscar(texto, todos=tudo)
        if not self.sugestoes:
            return self.fechar()
        self._cancelar_fechar()
        self.lista.delete(0, "end")
        largura = max(min(max(self.entrada.winfo_width(), LARGURA if self._rico else 380), self.janela.winfo_width() - 8), 300)
        if self._rico:
            _cod, largura_desc = self.lista.colunas(largura, [p.get("codigo", "") for p in self.sugestoes])
            for item in self.sugestoes:
                self.lista.insert("end", linha_produto(item, self.destaque(texto) if self.destaque else texto, self._rico[0], largura_desc, self.lista.fonte,
                                                       self._rico[1]))
        else:
            for item in self.sugestoes:
                self.lista.insert("end", self.rotulo(item))
        sobra = getattr(self.sugestoes, "total", 0) - len(self.sugestoes)
        if sobra > 0 and self._rico:
            self.lista.insert("end", [(f"+{sobra} produto{'s' if sobra > 1 else ''}… (seta ↓ ou Ctrl+↓ mostra todos)", ("info",))])
        self.lista.config(height=min(self.lista.size(), 15))
        self.lista.selection_set(0)  # o primeiro já vem marcado: Enter direto escolhe ele
        self.update_idletasks()
        x = self.entrada.winfo_rootx() - self.janela.winfo_rootx()
        y = self.entrada.winfo_rooty() - self.janela.winfo_rooty() + self.entrada.winfo_height()
        self.lista.place(x=max(4, min(x, self.janela.winfo_width() - largura - 4)), y=y, width=largura)
        self.lista.lift()

    def aberta(self) -> bool:
        return bool(self.lista.winfo_ismapped())

    def _f7(self, _e=None):
        """Lista aberta e produto marcado: mostra os preços dele nas tabelas. Senão o F7 segue para a janela."""
        sel = self.lista.curselection()
        if not (self.ao_f7 and self.aberta() and sel and sel[0] < len(self.sugestoes)):
            return None
        self.ao_f7(self.sugestoes[sel[0]])
        return "break"

    def mover(self, passo: int):
        if not self.aberta():
            if passo < 0 and self.ao_subir_fechada:
                return self.ao_subir_fechada()
            return self.atualizar()
        atual = (self.lista.curselection() or (0,))[0]
        if passo > 0 and atual + passo >= len(self.sugestoes) and getattr(self.sugestoes, "total", 0) > len(self.sugestoes):
            self.atualizar(tudo=True)  # passou do último: traz os outros e a lista vai rolando
        novo = max(0, min(atual + passo, len(self.sugestoes) - 1))
        self.lista.selection_clear(0, "end")
        self.lista.selection_set(novo)
        self.lista.see(novo)

    def enter(self):
        if self.aberta():
            self.via_enter = True
            self.confirmar()
            self.via_enter = False
        elif self.escolhido is not None and self.ao_enter_sem_lista:
            self.ao_enter_sem_lista()
        elif self.ao_texto_livre:
            self.ao_texto_livre(self.var.get().strip())

    def tab(self, _evento):
        if self.tab_avanca:
            return self._tab_avancando()
        return self._tab_lancando()

    def _tab_avancando(self):
        """Linha de digitação da lista: Tab escolhe a sugestão marcada e vai para o próximo campo; texto que não acha
        produto avisa e fica aqui; campo vazio deixa o Tab seguir (dá para digitar a quantidade antes)."""
        if self.aberta():
            self.confirmar()
            return "break"
        texto = self.var.get().strip()
        if self.escolhido is None and texto:
            sugestoes = self._buscar(texto)
            exato = [p for p in sugestoes if texto.lower() in
                     {str(p.get(k) or "").lower() for k in ("codigo", "codigo_barras", "referencia")}]
            if exato:  # código completo: escolhe e segue
                self.digitado = texto
                self._definir_texto(self._texto_do(exato[0]))
                self.escolhido = exato[0]
                self.ao_escolher(exato[0])
            elif sugestoes:  # parte do nome: mostra a lista para escolher
                self.atualizar()
            elif self.ao_codigo_inexistente:
                self.ao_codigo_inexistente(texto)
            return "break"
        return None  # escolhido ou vazio: segue para o próximo campo

    def completar(self) -> bool | None:
        """Código digitado e ainda não escolhido (sem Tab nem Enter): escolhe agora. None = campo vazio; False = o texto
        não é um código completo."""
        texto = self.var.get().strip()
        if self.escolhido is not None:
            return True
        if not texto:
            return None
        exato = [p for p in self._buscar(texto) if texto.lower() in
                 {str(p.get(k) or "").lower() for k in ("codigo", "codigo_barras", "referencia")}]
        if not exato:
            return False
        self.fechar()
        self.digitado = texto
        self._definir_texto(self._texto_do(exato[0]))
        self.escolhido = exato[0]
        self.ao_escolher(exato[0])
        return True

    def _texto_do(self, item) -> str:
        return self.texto_escolhido(item) if self.texto_escolhido else self.rotulo(item)

    def _tab_lancando(self, _evento=None):
        """Tab neste campo faz o mesmo que Enter: escolhe a sugestão (código exato adiciona direto) ou, com o
        produto já escolhido, adiciona o item. Sem produto, o Tab segue normal para o próximo campo."""
        if self.aberta():
            self.via_enter = True
            self.confirmar()
            self.via_enter = False
            return "break"
        if self.escolhido is not None and self.ao_enter_sem_lista:
            self.ao_enter_sem_lista()
            return "break"
        return None

    def confirmar(self, indice: int | None = None):
        if not self.aberta() or not self.sugestoes:
            return
        if indice is None:
            indice = (self.lista.curselection() or (0,))[0]
        if indice >= len(self.sugestoes):  # clicou na linha “+N produtos”: lista todos
            return self.atualizar(tudo=True)
        item = self.sugestoes[indice]
        self.digitado = self.var.get().strip()
        self.fechar()
        self._definir_texto(self._texto_do(item))
        self.escolhido = item
        self.ao_escolher(item)

    def escolher_item(self, item):
        """Escolha vinda de fora (tela de pesquisa): como se tivesse escolhido na lista."""
        self.fechar()
        self.digitado = self.var.get().strip()
        self._definir_texto(self._texto_do(item))
        self.escolhido = item
        self.ao_escolher(item)
        self.after(30, self.focar)

    def limpar(self):
        self.fechar()
        self._definir_texto("")
        self.escolhido = None

    def fechar(self):
        self.lista.place_forget()

    def focar(self):
        self.entrada.focus_set()
        self.entrada.selection_range(0, "end")



def lancar_digitado(janela, campo: CampoBusca, titulo: str) -> bool:
    """Concluir ou guardar com um produto digitado e ainda não lançado: lança antes, para nenhum item ficar de fora.
    False = não deu para lançar (o motivo já foi mostrado): não conclui."""
    pronto = campo.completar()
    if pronto:
        antes = len(janela.itens)
        janela.adicionar()
        return len(janela.itens) > antes
    if pronto is False:
        texto = campo.var.get().strip()
        antes = len(janela.itens)
        if campo.ao_texto_livre and campo.ao_texto_livre(texto):  # etiqueta de balança (não achando, ela mesma avisa)
            return len(janela.itens) > antes
        messagebox.showinfo(titulo, f"“{texto}” ainda não foi lançado. Escolha o produto na lista ou apague o que digitou.", parent=janela)
        campo.focar()
        if campo.var.get().strip():
            campo.atualizar()
        return False
    return True


class CampoTexto(tk.Text):
    """Caixa de texto de várias linhas ligada a uma StringVar, com o jeito de um Entry (icursor, state, instate)."""

    def __init__(self, mestre, variavel: tk.StringVar, linhas: int = 2, **kw):
        super().__init__(mestre, height=linhas, wrap="word", undo=True, relief="solid", borderwidth=1,
                         highlightthickness=1, highlightcolor=COR["acento"], highlightbackground=COR["borda"],
                         background=COR["card"], foreground=COR["texto"], insertbackground=COR["texto"],
                         font=tkfont.nametofont("TkDefaultFont"), padx=4, pady=2, **kw)
        self.var, self._mudando, self._somente_leitura = variavel, False, False
        variavel.trace_add("write", lambda *_: self._da_variavel())
        self.bind("<<Modified>>", lambda _e: self._para_variavel())
        self.bind("<Tab>", lambda _e: (self.tk_focusNext().focus_set(), "break")[1])
        self.bind("<Shift-Tab>", lambda _e: (self.tk_focusPrev().focus_set(), "break")[1])

    def _da_variavel(self):
        if self._mudando or self.get("1.0", "end-1c") == self.var.get():
            return
        self._mudando = True
        estado = self.cget("state")
        super().configure(state="normal")
        super().delete("1.0", "end")
        super().insert("1.0", self.var.get())
        super().configure(state=estado)
        self._mudando = False

    def _para_variavel(self):
        self.edit_modified(False)
        if not self._mudando:
            self._mudando = True
            self.var.set(self.get("1.0", "end-1c"))
            self._mudando = False

    def insert(self, indice, texto, *tags):
        super().insert(indice, texto, *tags)
        self._para_variavel()

    def delete(self, inicio, fim=None):
        super().delete(inicio, fim)
        self._para_variavel()

    def icursor(self, indice):
        self.mark_set("insert", "end-1c" if indice == "end" else indice)

    def state(self, estados):
        if "readonly" in estados or "disabled" in estados:
            self._somente_leitura = True
            super().configure(state="disabled", background=COR["fundo"])
        elif "!readonly" in estados or "!disabled" in estados:
            self._somente_leitura = False
            super().configure(state="normal", background=COR["card"])

    def instate(self, estados) -> bool:
        return all(self._somente_leitura == (e in ("readonly", "disabled")) for e in estados if not e.startswith("!"))


def _pode_liberar(_app) -> bool:
    """Oferecer liberar o crédito bloqueado (limite ou atraso): quem tem a permissão libera; os outros pedem autorização."""
    return True  # sem a permissão, o servidor pede a “Autorização requerida” (outro usuário libera só esta vez)


def faltas_de_estoque(itens) -> list[str]:
    """Produtos dos itens (produto, quantidade, desconto, embalagem) que o estoque de hoje não cobre."""
    pedido: dict[int, list] = {}
    for produto, qtd, _desconto, embalagem in itens:
        fator = next((e["fator"] for e in produto.get("embalagens", []) if e["nome"] == embalagem), 1)
        pedido.setdefault(produto["id"], [produto, 0.0])[1] += qtd * fator
    return [f"{p['descricao']}: tem {num_txt(p['estoque'])}, precisa de {num_txt(q)}" for p, q in pedido.values() if not p.get("servico") and round(q - p["estoque"], 3) > 0]


def importar_orcamento(tela, v: dict, itens) -> int | None:
    """Como no original: avisa o que não tem estoque e pergunta se o orçamento some depois de importado.
    Devolve o nº que esta venda vai concluir (None = o orçamento continua aberto)."""
    faltas = faltas_de_estoque(itens)
    if faltas:
        messagebox.showwarning("Estoque insuficiente", "Sem estoque para:\n" + "\n".join(faltas[:15])
                               + ("\n…" if len(faltas) > 15 else ""), parent=tela)
    if v.get("situacao") == "orçamento" and not messagebox.askyesno(
            "Importar orçamento", f"Deseja excluir o orçamento {_numero(v)} após a importação?\n\n"
            "Sim: ele sai da lista quando a venda for concluída.\nNão: ele continua aberto para usar de novo.", parent=tela):
        return None
    return v["id"]


def acrescimos_de(v: dict) -> dict:
    return {c: v[c] for c in ("frete", "seguro", "despesas") if v.get(c)}


def itens_guardados(v: dict, produtos: list[dict], tabela: dict | None = None) -> list[tuple]:
    """Itens de um orçamento/venda gravado, para a tela de venda, com o preço combinado lá (como no original): só
    fica marcado como preço próprio o que é diferente do cadastro de hoje. Produto inativo ou excluído fica de fora."""
    por_id = {p["id"]: p for p in produtos}
    itens = []
    for i in v["itens"]:
        p = por_id.get(i["produto_id"])
        if p is None:
            continue
        p = {k: x for k, x in p.items() if k != "preco_manual"}
        if i.get("preco") is not None and abs(preco_linha(p, i.get("embalagem"), tabela) - i["preco"]) >= 0.005:
            p["preco_manual"] = round(i["preco"], 6)
        itens.append((p, i["quantidade"], i["desconto"], i.get("embalagem")))
    return itens


def confirmar_precos(tela, itens, tabela: dict | None = None, perguntar=None) -> bool:
    """Ao concluir, como no original: lista os itens com preço diferente do de tabela e pergunta se continua. Só aparece
    para quem não tem a permissão de confirmar, ou com “Sempre exibir aviso” em Configurações locais > Vendas."""
    perms = getattr(tela.app, "permissoes", set())
    if ("*" in perms or "vendas:preco-diferente" in perms) and not opcao("ven_aviso_preco"):
        return True
    linhas = []
    for p, _q, _d, emb in itens:
        limpo = {k: x for k, x in p.items() if k != "preco_manual"}
        venda, cadastro = preco_linha(p, emb, tabela), preco_linha(limpo, emb, tabela)
        if abs(venda - cadastro) >= 0.005:
            linhas.append(f"• {p['codigo']} · {p['descricao']}: venda {brl_preco(venda)}, tabela {brl_preco(cadastro)}")
    if not linhas:
        return True
    return bool((perguntar or messagebox.askyesno)(
        "Preço diferente", "O preço de venda está diferente do preço de tabela:\n\n" + "\n".join(linhas[:12])
        + ("\n…" if len(linhas) > 12 else "") + "\n\nContinuar mesmo assim?", parent=tela))


def confirmar_estoque_minimo(tela, itens, perguntar=None) -> bool:
    """Ao concluir, como no original: lista os produtos que esta venda deixa abaixo do estoque mínimo e pergunta se continua."""
    if not opcao("ven_aviso_minimo"):
        return True
    saida: dict = {}
    for p, q, _d, emb in itens:
        fator = next((e["fator"] for e in p.get("embalagens", []) if e["nome"] == emb), 1)
        saida.setdefault(p["id"], [p, 0.0])[1] += q * fator
    linhas = [f"• {p['codigo']} · {p['descricao']}: fica {num_txt(p['estoque'] - q)}, mínimo {num_txt(p['estoque_minimo'])}".replace(".", ",")
              for p, q in saida.values() if (p.get("estoque_minimo") or 0) > 0 and p.get("estoque") is not None and not p.get("servico")
              and p["estoque"] > p["estoque_minimo"] > p["estoque"] - q]  # o que já estava no mínimo avisou ao entrar na venda
    if not linhas:
        return True
    return bool((perguntar or messagebox.askyesno)(
        "Estoque mínimo", "Produto(s) que ficam com estoque abaixo do mínimo:\n\n" + "\n".join(linhas[:12])
        + ("\n…" if len(linhas) > 12 else "") + "\n\nContinuar mesmo assim?", parent=tela))


def aviso_do_cliente(tela, cliente) -> None:
    """Configurações gerais > Vendas: mostra o aviso do cadastro do cliente também ao concluir (de fábrica desligado)."""
    if cliente and (getattr(tela.app, "prefs", None) or {}).get("venda_aviso_cliente_concluir") == "1":
        try:
            avisos = tela.app.api.avisos_venda(cliente["id"], [])
        except ErroApi:
            return
        if avisos:
            messagebox.showwarning("Aviso sobre o cliente", "\n".join(avisos), parent=tela)


def preco_linha(produto: dict, embalagem: str | None, tabela: dict | None = None) -> float:
    """Preço de uma unidade do item: da unidade (vigente) ou da embalagem escolhida (preço próprio ou fator × unidade).

    Com tabela de preço ({produto_id: preço da unidade}) ela manda, como no servidor."""
    if produto.get("preco_manual") is not None:  # preço mudado na venda (Configurações gerais > Vendas)
        return produto["preco_manual"]
    unitario = produto.get("preco_vigente", produto["preco"])
    emb = next((e for e in produto.get("embalagens", []) if e["nome"] == embalagem), None)
    if tabela is not None:
        unitario = tabela.get(produto["id"], unitario)
        return arredondar(unitario * emb["fator"], 2) if emb else unitario
    if emb is None:
        return unitario
    return emb["preco"] if emb["preco"] > 0 else arredondar(unitario * emb["fator"], 2)


def ler_desconto(texto: str, bruto: float) -> float:
    """'2,50' é desconto em reais; '10%' é percentual sobre o total da linha."""
    texto = (texto or "").strip()
    if not texto:
        return 0.0
    if texto.endswith("%"):
        pct = round(para_numero(texto[:-1]), CASAS.get("desconto", 2))  # casas do desconto (Configurações gerais > Geral)
        return arredondar(bruto * pct / 100, 2)
    return round(para_numero(texto), 2)


def desconto_do_item(texto: str, bruto: float) -> float:
    """Coluna Desconto da venda: como no original, o número digitado é a porcentagem (15 = 15%); “R$ 2,50” vale em reais.
    Com “Desconto do item em R$” (Configurações locais), número puro é em reais e só “15%” é porcentagem."""
    texto = (texto or "").strip()
    if texto.upper().startswith("R$"):
        return ler_desconto(texto[2:], bruto)
    return ler_desconto(texto if not texto or texto.endswith("%") or opcao("ven_desconto_reais") else texto + "%", bruto)


def mostrar_desconto(desconto: float, bruto: float) -> str:
    if not desconto:
        return ""
    if opcao("ven_desconto_reais") or not bruto:
        return brl(desconto)
    return f"{desconto / bruto * 100:.{CASAS.get('desconto', 2)}f}%".replace(".", ",")


class JanelaLocalizarVenda(Janela):
    """Localizar venda: por número, cliente, vendedor, produto ou forma de pagamento, e período. Duplo clique (ou Enter) abre a venda."""
    AJUDA = "vendas"

    def __init__(self, janela_venda):
        super().__init__(janela_venda.app, "Localizar venda", "980x520")
        self.transient(janela_venda)
        self.janela_venda = janela_venda
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(12, 6))
        self.filtro = FiltroMovimento(c, [("", "Nº da venda ou cliente"), ("vendedor", "Vendedor"), ("produto", "Produto"),
                                          ("forma", "Forma de pagamento")], self.buscar, "Card.TLabel")
        self.filtro.pack(fill="x")
        self.var_texto, self.var_de, self.var_ate = self.filtro.var_texto, self.filtro.var_de, self.filtro.var_ate
        self.rotulo = MostrarMais(self, self.buscar)
        self.rotulo.pack(side="bottom", anchor="w", padx=16, pady=(0, 10))
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        cols = ("id", "data", "cliente", "vendedor", "forma", "total", "situacao")
        self.arvore = Grade(c, columns=cols, show="headings", selectmode="browse", height=10)
        for col, cab, larg, anc in zip(cols, ("Venda", "Data", "Cliente", "Vendedor", "Pagamento", "Total", "Situação"),
                                       (60, 130, 200, 110, 110, 90, 90), "wwwwwew"):
            self.arvore.heading(col, text=cab, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "cliente")
        self.arvore.pack(fill="both", expand=True)
        self.arvore.bind("<Double-1>", lambda _e: self.abrir())
        self.arvore.bind("<Return>", lambda _e: self.abrir())
        self.buscar()

    def buscar(self) -> int:
        consulta = self.filtro.consulta()
        if consulta is None:
            return 0
        try:
            vendas = self.app.api.vendas(**self.rotulo.da_consulta(consulta))
        except ErroApi as e:
            messagebox.showerror("Localizar", str(e), parent=self)
            return 0
        self.arvore.delete(*self.arvore.get_children())
        for v in vendas:
            self.arvore.insert("", "end", iid=str(v["id"]), values=(
                _numero(v), f'{v["data"]} {v.get("hora", "")[:5]}'.strip(), v["cliente"] or "consumidor", v.get("vendedor", ""), v.get("forma", ""),
                brl(v["total"]), v["situacao"]))
        self.rotulo.mostrar(len(vendas))
        if vendas:
            self.arvore.selection_set(str(vendas[0]["id"]))
            self.arvore.focus(str(vendas[0]["id"]))
        return len(vendas)

    def abrir(self):
        sel = self.arvore.selection()
        if sel:
            self.janela_venda.mostrar_venda(int(sel[0]))
            self.destroy()


class JanelaPendentes(Janela):
    """Ao abrir "Vendas": lista as vendas não concluídas. Setas + Enter abrem uma; a primeira linha é a venda em branco."""
    AJUDA = "vendas"
    ATALHOS_TELA = [("↑ ↓", "Escolher"), ("Enter / duplo clique", "Abrir"), ("Esc", "Cancelar")]

    def __init__(self, app, pendentes: list[dict]):
        super().__init__(app, "Vendas pendentes", "620x360")
        self.transient(app)
        self.escolha: int | None | bool = False  # False = fechou sem escolher; None = em branco; número = venda
        ttk.Label(self, text="Há vendas não concluídas. Escolha uma ou comece uma venda em branco.",
                  style="Suave.TLabel").pack(anchor="w", padx=12, pady=(12, 6))
        cols = ("id", "data", "cliente", "total")
        self.arvore = Grade(self, columns=cols, show="headings", selectmode="browse")
        for col, texto, larg, anc in zip(cols, ("Nº", "Data", "Cliente", "Total"), (70, 105, 300, 110), "wwwe"):
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "cliente")
        self.arvore.insert("", "end", iid="novo", values=("＋", "", "Venda em branco", ""))
        for v in pendentes:
            data = "/".join(reversed(v["data"].split("-")))
            self.arvore.insert("", "end", iid=str(v["id"]), values=(_numero(v), data, v["cliente"] or "consumidor", brl(v["total"])))
        self.arvore.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.arvore.selection_set(str(pendentes[0]["id"]))  # a mais recente já vem marcada
        self.arvore.focus(str(pendentes[0]["id"]))
        self.arvore.focus_set()
        self.arvore.bind("<Return>", lambda _e: self.confirmar())
        self.arvore.bind("<Double-1>", lambda _e: self.confirmar())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()

    def confirmar(self):
        sel = self.arvore.selection()
        if sel:
            self.escolha = None if sel[0] == "novo" else int(sel[0])
            self.destroy()


class JanelaEmAberto(Janela):
    """Orçamentos e vendas não concluídas: abrir na venda (vira venda ao finalizar), imprimir ou descartar."""
    AJUDA = "vendas"
    ATALHOS_TELA = [("Enter / duplo clique", "Abrir na venda"), ("Delete", "Descartar")]

    def __init__(self, janela_venda):
        super().__init__(janela_venda.app, "Vendas não concluídas e orçamentos", "700x420")
        self.venda = janela_venda
        self.transient(janela_venda)
        self.barra([("↗ Abrir na venda", self.abrir, "abrir"), ("🖨 Imprimir", self.imprimir, "imprimir"),
                    ("🗑 Descartar", self.descartar, "descartar")])
        cols = ("id", "data", "tipo", "cliente", "localidade", "total")
        self.arvore = Grade(self, columns=cols, show="headings", selectmode="browse")
        if not opcao("ven_abertas_localidade"):
            self.arvore.configure(displaycolumns=[c for c in cols if c != "localidade"])
        for col, texto, larg, anc in zip(cols, ("Nº", "Data", "Tipo", "Cliente", "Localidade", "Total"),
                                         (60, 90, 110, 280, 140, 110), "wwwwwe"):
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "cliente")
        self.arvore.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.arvore.bind("<Double-1>", lambda _e: self.abrir())
        self.arvore.bind("<Return>", lambda _e: self.abrir())
        self.arvore.bind("<Delete>", lambda _e: self.descartar())
        self.carregar()

    def carregar(self):
        self.arvore.delete(*self.arvore.get_children())
        try:
            self.registros = self.app.api.vendas(abertas=True)
        except ErroApi as e:
            messagebox.showerror("Em aberto", str(e), parent=self)
            return
        for v in self.registros:
            data = "/".join(reversed(v["data"].split("-")))
            self.arvore.insert("", "end", iid=str(v["id"]), values=(_numero(v), data, v["situacao"], v["cliente"] or "consumidor",
                                                                    v.get("localidade") or "",
                                                                    brl(v["total"])))
        if self.registros:
            self.arvore.selection_set(str(self.registros[0]["id"]))
            self.arvore.focus_set()

    def _escolhida(self) -> int | None:
        sel = self.arvore.selection()
        return int(sel[0]) if sel else None

    def abrir(self) -> bool:
        venda_id = self._escolhida()
        if venda_id is None or not self.venda.retomar(venda_id):
            return False
        self.destroy()
        return True

    def imprimir(self):
        if self._escolhida():
            self.app.imprimir_venda(self._escolhida())

    def descartar(self) -> bool:
        venda_id = self._escolhida()
        if venda_id is None or not messagebox.askyesno("Descartar", f"Descartar o nº {numero_visivel(venda_id)}? Não dá para desfazer.", parent=self):
            return False
        try:
            self.app.api.descartar_orcamento(venda_id)
        except ErroApi as e:
            messagebox.showerror("Descartar", str(e), parent=self)
            return False
        self.carregar()
        return True


def _dialogo_observacoes(mestre, atual: str, concluida: bool, titulo: str = "Observações da venda") -> str | None:
    """Caixa de texto grande; devolve o texto confirmado ou None se cancelou."""
    j = tk.Toplevel(mestre)
    emoldurar(j)
    j.title(titulo)
    j.geometry("560x320")
    j.transient(mestre)
    j.configure(background=COR["fundo"])
    aviso = "Já concluída: só a observação pode mudar, e ela é gravada ao confirmar." if concluida else \
        "Escreva à vontade. Ctrl+Enter confirma."
    ttk.Label(j, text=aviso, style="Suave.TLabel").pack(anchor="w", padx=12, pady=(10, 4))
    caixa = tk.Text(j, wrap="word", height=10, font=("TkDefaultFont", 11))
    caixa.pack(fill="both", expand=True, padx=12)
    caixa.insert("1.0", atual)
    resultado: list = [None]

    def ok(_e=None):
        resultado[0] = caixa.get("1.0", "end").strip()
        j.destroy()
        return "break"

    barra = ttk.Frame(j)
    barra.pack(fill="x", padx=12, pady=10)
    ttk.Button(barra, text="✓ Confirmar", style="Primario.TButton", command=ok).pack(side="right")
    ttk.Button(barra, text="✕ Cancelar", command=j.destroy).pack(side="right", padx=6)
    j.bind("<Control-Return>", ok)
    j.bind("<Escape>", lambda _e: j.destroy())
    caixa.focus_set()
    j.grab_set()
    mestre.wait_window(j)
    return resultado[0]


def _preco_base(produto: dict) -> float:
    return round(float(produto.get("preco_vigente", produto.get("preco")) or 0), 4)


def perguntar_saida(mestre, numero=None, orcamento: bool = False) -> str | None:
    """Venda com itens na tela e a pessoa vai sair: "guardar" (fica pendente, F4), "descartar" ou None (voltar)."""
    j = tk.Toplevel(mestre)
    emoldurar(j)
    j.title("Orçamento não guardado" if orcamento else "Venda não concluída")
    j.transient(mestre)
    j.configure(background=COR["fundo"])
    if orcamento:
        texto, guardar, descartar = "Este orçamento ainda não foi guardado.", "💾 Guardar orçamento", "Descartar os itens"
    elif numero:
        texto = (f"A venda pendente nº {numero} foi alterada.\nSe descartar, só as mudanças de agora se perdem: "
                 "ela continua pendente como estava.")
        guardar, descartar = "💾 Deixar pendente com as mudanças", "Descartar as mudanças"
    else:
        texto = "Esta venda tem itens e não foi concluída.\nPendente, ela fica guardada para terminar depois (F4)."
        guardar, descartar = "💾 Deixar pendente", "Descartar os itens"
    ttk.Label(j, text=texto, justify="left").pack(anchor="w", padx=18, pady=(16, 12))
    resultado: list = [None]

    def escolher(valor):
        resultado[0] = valor
        j.destroy()

    barra = ttk.Frame(j)
    barra.pack(fill="x", padx=18, pady=(0, 16))
    primeiro = None
    for rotulo, valor, estilo in ((guardar, "guardar", "Primario.TButton"), (descartar, "descartar", "TButton"),
                                  ("Voltar", None, "TButton")):
        b = ttk.Button(barra, text=rotulo, style=estilo, command=lambda v=valor: escolher(v))
        b.bind("<Return>", lambda _e, v=valor: escolher(v))
        b.pack(side="left", padx=(0, 8))
        primeiro = primeiro or b
    j.bind("<Escape>", lambda _e: escolher(None))
    primeiro.focus_set()
    j.grab_set()
    mestre.wait_window(j)
    return resultado[0]


class RascunhoVenda:
    """A venda em andamento vai para o servidor a cada mudança (Vendas e PDV). Se o programa fechar sem querer,
    ao abrir de novo ele oferece continuar. Fechar pelo X perguntando (guardar/descartar), concluir ou trocar
    Vendas↔PDV apagam o rascunho. Compra e outras saídas usam o mesmo (cada tela diz como guarda os itens dela)."""
    ESPERA_MS = 700
    RASC_NOME = "venda"
    extras: dict | None = None  # campos do ramo da loja desta venda (None = ninguém abriu a janela)
    botao_ramo = None
    _continuando: int | None = None  # venda pendente reaberta (guardar de novo grava por cima, com o mesmo número)
    acrescimos: dict = {}            # frete, seguro e despesas: o PDV digita (Ctrl+E); a pendente reaberta traz os dela
    _guardada: dict | None = None    # como a venda estava quando foi reaberta ou guardada: igual, sai sem perguntar

    def _foto(self) -> dict:
        d = self._dados_rascunho()
        return {k: d[k] for k in ("itens", "cliente_id", "vendedor_id", "obs", "extras", "acrescimos", "total")}

    def resolver_itens(self) -> bool:
        """Vai sair com itens na tela (fechar, abrir outra venda, sair do programa): deixa pendente, descarta ou volta.
        True = pode seguir. A pendente reaberta e não alterada segue pendente sem perguntar nada."""
        if not self.itens or getattr(self, "vendo", None) is not None or self._foto() == self._guardada:
            return True
        r = perguntar_saida(self, numero_visivel(self._continuando) if self._continuando else None, getattr(self, "orcamento", False))
        return r == "descartar" or (r == "guardar" and self.gravar_pendente() is not None)

    def pode_sair(self) -> bool:
        if not self.resolver_itens():
            return False
        self.descartar_rascunho()
        return True

    def _ficou_guardada(self, resp: dict) -> dict:
        """Gravou: se a tela continuar aberta, guardar ou concluir depois mexe nesta mesma venda (nunca cria outra)."""
        if not getattr(self, "orcamento", False):
            self._continuando = self.origem = self.precos_de = resp["id"]
        self.chave = uuid.uuid4().hex
        self._guardada = self._foto()
        self.descartar_rascunho()
        return resp

    def _botao_do_ramo(self, mestre):
        """“Dados do ramo” (placa, mesa…): só existe se a loja escolheu um ramo com campos na venda."""
        from opensac_terminal.telas.ramo import campos_de, ramo_da_loja
        self.ramo = ramo_da_loja(self.app)
        if campos_de(self.ramo, "venda"):
            self.botao_ramo = ttk.Button(mestre, command=self.dados_do_ramo)
            self._mostrar_ramo()
        return self.botao_ramo

    def _mostrar_ramo(self):
        if self.botao_ramo is not None:
            from opensac_terminal.telas.ramo import campos_de
            campos = campos_de(self.ramo, "venda")
            cheios = [str(v) for v in (self.extras or {}).values() if v and v != "1"]
            texto = ", ".join(cheios or [c["nome"] for c in campos[:2]])
            self.botao_ramo.config(text=("✔ " if cheios else "") + (texto if len(texto) <= 30 else texto[:29] + "…") + ("" if cheios else "…"))

    def dados_do_ramo(self) -> bool:
        """Venda em andamento: guarda aqui e grava ao concluir. Venda já feita (Vendas): grava na hora."""
        from opensac_terminal.telas.ramo import DialogoCampos, campos_de, editar_campos
        titulo = self.ramo["nome"] or "Dados da venda"
        if getattr(self, "vendo", None) is not None:
            return editar_campos(self, self.app, self.ramo, "venda", self.vendo["id"], f"{titulo}: venda {self.vendo['id']}")
        valores, veio_de = self.extras, getattr(self, "origem", None) or getattr(self, "_continuando", None)
        if valores is None and veio_de:
            try:
                valores = self.app.api.ramo_valores("venda", veio_de)
            except ErroApi:
                valores = None
        novos = DialogoCampos(self, titulo, campos_de(self.ramo, "venda"), valores or {}).esperar()
        if novos is None:
            return False
        self.extras = novos
        self._mostrar_ramo()
        self.agendar_rascunho()
        return True

    def ligar_rascunho(self, tela: str):
        self._rasc_tela, self._rasc_id, self._rasc_agenda = tela, uuid.uuid4().hex, None
        self.after(400, self.oferecer_rascunho)

    def _dados_rascunho(self) -> dict:
        cliente = self._cliente_escolhido() if hasattr(self, "_cliente_escolhido") else getattr(self, "cliente", None)
        return {"itens": [{"id": p["id"], "q": q, "d": d, "e": e, "pm": p.get("preco_manual")} for p, q, d, e in self.itens],
                "cliente_id": cliente["id"] if cliente else None, "vendedor_id": self._vendedor_id(),
                "precos_de": getattr(self, "precos_de", None), "extras": self.extras,
                "origem": getattr(self, "origem", None), "continuando": self._continuando, "acrescimos": dict(self.acrescimos),
                "obs": self.var_obs.get().strip() if hasattr(self, "var_obs") else getattr(self, "obs", ""),
                "total": arredondar(sum(arredondar(preco_linha(p, e, getattr(self, "precos_tabela", None)) * q) - d for p, q, d, e in self.itens), 2)}

    def agendar_rascunho(self):
        """Chamado a cada mudança dos itens: espera um instante (várias leituras seguidas viram um envio só)."""
        if not hasattr(self, "_rasc_id") or getattr(self, "vendo", None) is not None:
            return
        if self._rasc_agenda:
            self.after_cancel(self._rasc_agenda)
        self._rasc_agenda = self.after(self.ESPERA_MS, self.enviar_rascunho)

    def enviar_rascunho(self, esperar: bool = False):
        """Manda a cópia ao servidor numa linha separada (a tela não trava se a rede estiver lenta)."""
        import threading
        self._rasc_agenda = None
        if not hasattr(self, "_rasc_id") or not self.winfo_exists():
            return
        api, rid, tela = self.app.api, self._rasc_id, self._rasc_tela
        dados = self._dados_rascunho() if self.itens else None

        def enviar():
            try:
                api.salvar_rascunho(rid, tela, dados) if dados else api.apagar_rascunho(rid)
            except (ErroApi, OSError):
                pass  # sem rede agora: o próximo item tenta de novo
        t = threading.Thread(target=enviar, daemon=True)
        t.start()
        if esperar:
            t.join(5)

    def descartar_rascunho(self):
        """A pessoa decidiu o que fazer com a venda (concluiu, guardou, descartou): o rascunho some."""
        if not hasattr(self, "_rasc_id"):
            return
        if self._rasc_agenda:
            self.after_cancel(self._rasc_agenda)
            self._rasc_agenda = None
        try:
            self.app.api.apagar_rascunho(self._rasc_id)
        except (ErroApi, OSError):
            pass

    def oferecer_rascunho(self, responder=None) -> bool:
        """Ao abrir: há venda que ficou sem terminar (programa fechou sem querer)? Pergunta se continua."""
        if not self.winfo_exists() or self.itens or getattr(self, "vendo", None) is not None:
            return False
        try:
            lista = self.app.api.rascunhos(self._rasc_tela)
        except (ErroApi, OSError):
            return False
        abertos = {getattr(w, "_rasc_id", None) for w in self.app.winfo_children()}
        lista = [r for r in lista if r["id"] not in abertos and r["dados"].get("itens")]
        if not lista:
            return False
        r = lista[0]
        d = r["dados"]
        quando = r["atualizado"][8:10] + "/" + r["atualizado"][5:7] + " às " + r["atualizado"][11:16]
        nome = self.RASC_NOME
        pergunta = (f"Há uma {nome} que não foi terminada ({len(d['itens'])} item(ns), {brl(d.get('total') or 0)}), "
                    f"de {quando}. O programa pode ter fechado sem querer.\n\nContinuar essa {nome}?\n"
                    "(Não = descartar ela)")
        if not (responder or messagebox.askyesno)(f"{nome.capitalize()} não terminada", pergunta, parent=self):
            try:
                self.app.api.apagar_rascunho(r["id"])
            except (ErroApi, OSError):
                pass
            return False
        self._rasc_id = r["id"]  # continua gravando no mesmo rascunho
        por_id = {p["id"]: p for p in self.produtos}
        itens = [self._item_do_rascunho(dict(por_id[i["id"]]), i) for i in d["itens"] if i["id"] in por_id]
        faltou = len(d["itens"]) - len(itens)
        self.restaurar_rascunho(itens, d)
        if faltou:
            messagebox.showinfo(f"{nome.capitalize()} não terminada", f"{faltou} item(ns) não voltaram: o produto foi inativado ou excluído.",
                                parent=self)
        return True

    def _item_do_rascunho(self, prod: dict, i: dict):
        if i.get("pm") is not None:
            prod["preco_manual"] = i["pm"]
        return prod, i["q"], i["d"], i["e"]

    def restaurar_rascunho(self, itens, dados):
        self.itens = itens
        self.precos_de = dados.get("precos_de")
        self.origem, self._continuando = dados.get("origem"), dados.get("continuando")  # sem isto, a pendente reaberta virava outra venda
        self.acrescimos = dados.get("acrescimos") or {}
        self.extras = dados.get("extras")
        self._mostrar_ramo()
        if dados.get("vendedor_id"):
            v = next((x for x in self.vendedores if x["id"] == dados["vendedor_id"]), None)
            if v and hasattr(self, "escolher_pessoa"):
                self.escolher_pessoa("vendedor", v)
            elif v and hasattr(self, "_escolher_vendedor"):
                self._escolher_vendedor(v["id"])
        if dados.get("cliente_id"):
            c = next((x for x in self.clientes if x["id"] == dados["cliente_id"]), None)
            if c and hasattr(self, "escolher_pessoa"):
                self.escolher_pessoa("cliente", c)
            elif c:
                self.cliente = c
        if dados.get("obs") and hasattr(self, "var_obs"):
            self.var_obs.set(dados["obs"])
        elif dados.get("obs"):
            self.obs = dados["obs"]
        self._redesenhar()


class AtualizaCadastros:
    """Vendas e PDV: produto, cliente e vendedor cadastrados/alterados em outra janela (ou outro computador) aparecem
    sem fechar a tela. Preço de item que já está na venda NÃO muda sozinho: pergunta se quer o preço novo."""
    INTERVALO_FOCO = 60  # ao voltar para a janela, relê no máximo a cada 60 s (o que mudou em outro computador)

    def ligar_atualizacao(self):
        self._lido_em = time.monotonic()
        self.bind("<FocusIn>", lambda e: self._voltou(e), add="+")

    def _voltou(self, e):
        if e.widget is self and time.monotonic() - getattr(self, "_lido_em", 0) > self.INTERVALO_FOCO:
            self.cadastros_mudaram()

    def cadastros_mudaram(self) -> bool:
        if not self.winfo_exists():
            return False
        api = self.app.api
        try:
            clientes = [c for c in api.clientes() if c.get("ativo", 1)]
            produtos = [p for p in api.produtos() if p.get("ativo", 1)]
            vendedores = [x for x in api.vendedores() if x.get("ativo", 1)]
        except ErroApi:
            return False
        self._lido_em = time.monotonic()
        self.clientes, self.produtos, self.vendedores = clientes, produtos, vendedores
        for nome, valores in (("cb_cliente", ["Consumidor final"] + [f"{c['id']} · {c['nome']}" for c in clientes]),
                              ("cb_vendedor", [f"{x['id']} · {x['nome']}" for x in vendedores])):
            campo = getattr(self, nome, None)
            if campo is None:
                continue
            escolhido = campo.get()  # a pessoa escolhida continua a mesma
            if hasattr(campo, "configure_valores"):
                campo.configure_valores(valores)
            else:
                campo["values"] = valores
            if escolhido in valores:
                campo.set(escolhido)
        self.conferir_precos_mudados()
        return True

    def conferir_precos_mudados(self, perguntar=None) -> int:
        """Itens desta venda cujo produto mudou de preço: pergunta uma vez se atualiza. Devolve quantos atualizou."""
        if getattr(self, "vendo", None) is not None or not self.itens:
            return 0
        atuais = {p["id"]: p for p in self.produtos}
        mudaram = [(p, atuais[p["id"]]) for p, *_r in self.itens
                   if p.get("id") in atuais and p.get("preco_manual") is None and _preco_base(atuais[p["id"]]) != _preco_base(p)]
        chave = tuple(sorted((novo["id"], _preco_base(novo)) for _v, novo in mudaram))
        if not mudaram or chave == getattr(self, "_precos_perguntados", None):
            return 0
        self._precos_perguntados = chave  # “Não” não pergunta de novo pelo mesmo preço
        linhas = "\n".join(f"• {novo['descricao']}: {brl_preco(_preco_base(velho))} → {brl_preco(_preco_base(novo))}"
                            for velho, novo in mudaram[:10]) + ("\n…" if len(mudaram) > 10 else "")
        if not (perguntar or messagebox.askyesno)(
                "Preço mudou", f"O preço de {len(mudaram)} produto(s) desta venda mudou no cadastro:\n\n{linhas}\n\n"
                "Atualizar a venda para os preços novos?\n(Não = deixa os preços como estão.)", parent=self):
            return 0
        ids = {novo["id"] for _v, novo in mudaram}
        self.itens = [((atuais[p["id"]] if p.get("id") in ids else p), *r) for p, *r in self.itens]
        self._redesenhar()
        return len(ids)


class EdicaoItens:
    """Itens editáveis na própria tabela, todo pelo teclado (Vendas e PDV).

    Linha marcada: → / ← abrem a caixa de edição da 1ª / última coluna editável; Enter abre a Qtd.
    Dentro da caixa: Tab / Shift+Tab (ou → no fim do texto / ← no começo) passam para a coluna seguinte / anterior;
    ↑ / ↓ vão para a mesma coluna da linha de cima / de baixo (↓ na última volta para a digitação de produto);
    Enter confirma, Esc desiste. Quem usa define: arvore, itens, EDITAVEIS [(coluna, campo)], precos_tabela,
    _produto_do_codigo, _unidade, _redesenhar, _pode_editar() e _foco_digitacao()."""

    EDITAVEIS: list[tuple[str, str]] = []

    def _ligar_edicao(self):
        a = self.arvore
        a.bind("<Right>", lambda _e: (self.editar_celula(0), "break")[1])
        a.bind("<Left>", lambda _e: (self.editar_celula(len(self.EDITAVEIS) - 1), "break")[1])
        a.bind("<Return>", lambda _e: (self.editar_item("quantidade"), "break")[1])

    def editar_item(self, campo: str | None) -> bool:
        nomes = [c for _col, c in self.EDITAVEIS]
        return bool(campo in nomes and self.editar_celula(nomes.index(campo)))

    def _linhas_itens(self) -> list[str]:
        return [i for i in self.arvore.get_children() if i != "nova"]

    def _valor_celula(self, indice: int, campo: str) -> str:
        produto, qtd, desconto, emb = self.itens[indice]
        return {"codigo": str(produto.get("codigo") or ""), "unidade": emb or self._unidade(produto),
                "quantidade": f"{num_txt(qtd)}".replace(".", ","),
                "desconto": mostrar_desconto(desconto, arredondar(preco_linha(produto, emb, self.precos_tabela) * qtd, 2)).removeprefix("R$ "),
                "preco": f"{preco_linha(produto, emb, self.precos_tabela):.{CASAS['preco']}f}".replace(".", ",")}[campo]

    def editar_celula(self, pos: int, indice: int | None = None) -> bool:
        linhas = self._linhas_itens()
        if indice is None:
            sel = [x for x in self.arvore.selection() if x != "nova"]
            if not sel:
                return False
            indice = linhas.index(sel[0])
        if not self._pode_editar() or not 0 <= indice < len(self.itens) or not 0 <= pos < len(self.EDITAVEIS):
            return False
        coluna, campo = self.EDITAVEIS[pos]
        iid = linhas[indice]
        self.arvore.selection_set(iid)
        self.arvore.see(iid)
        self.arvore.update_idletasks()
        caixa = self.arvore.bbox(iid, coluna)
        if not caixa:
            return False
        x, y, w, h = caixa
        produto = self.itens[indice][0]
        if campo == "unidade":
            nomes = [self._unidade(produto)] + [e["nome"] for e in produto.get("embalagens", [])]
            caixa_w = ttk.Combobox(self.arvore, values=nomes, state="readonly")
            caixa_w.set(self._valor_celula(indice, campo))
        else:
            caixa_w = ttk.Entry(self.arvore, justify="left" if campo == "codigo" else "right")
            caixa_w.insert(0, self._valor_celula(indice, campo))
            caixa_w.select_range(0, "end")
        caixa_w.place(x=x, y=y, width=max(w, 70), height=h)
        caixa_w.focus_set()
        pronto = []

        def fechar(aplicar: bool, ir_pos: int | None = None, ir_linha: int | None = None):
            if pronto:
                return "break"
            pronto.append(1)
            texto = caixa_w.get()
            caixa_w.destroy()
            self._editor = None
            certo = not aplicar or texto == self._valor_celula(indice, campo) or self.aplicar_edicao(indice, campo, texto)
            self._edicao_certa = certo is not False
            if ir_linha is not None and ir_linha >= len(self.itens):
                self._foco_digitacao()
            elif ir_pos is not None or ir_linha is not None:
                destino = indice if ir_linha is None else max(ir_linha, 0)
                self.after_idle(lambda: self.editar_celula(pos if ir_pos is None else ir_pos, destino))
            else:
                filhos = self._linhas_itens()
                if indice < len(filhos):
                    self.arvore.selection_set(filhos[indice])
                    self.arvore.focus(filhos[indice])
                self.arvore.focus_set()
            return "break"

        self._editor = fechar

        def no_fim() -> bool:
            return isinstance(caixa_w, ttk.Combobox) or (caixa_w.index("insert") >= len(caixa_w.get())
                                                          and not caixa_w.selection_present())

        def no_comeco() -> bool:
            return isinstance(caixa_w, ttk.Combobox) or (caixa_w.index("insert") == 0 and not caixa_w.selection_present())
        ultimo = len(self.EDITAVEIS) - 1
        caixa_w.bind("<Return>", lambda _e: fechar(True))
        caixa_w.bind("<KP_Enter>", lambda _e: fechar(True))
        caixa_w.bind("<Escape>", lambda _e: fechar(False))
        caixa_w.bind("<Tab>", lambda _e: fechar(True, ir_pos=pos + 1) if pos < ultimo else fechar(True, ir_linha=indice + 1))
        caixa_w.bind("<Shift-Tab>", lambda _e: fechar(True, ir_pos=pos - 1) if pos > 0 else fechar(True))
        caixa_w.bind("<ISO_Left_Tab>", lambda _e: fechar(True, ir_pos=pos - 1) if pos > 0 else fechar(True))
        caixa_w.bind("<Right>", lambda _e: (fechar(True, ir_pos=pos + 1) if pos < ultimo and no_fim() else None))
        caixa_w.bind("<Left>", lambda _e: (fechar(True, ir_pos=pos - 1) if pos > 0 and no_comeco() else None))
        caixa_w.bind("<Up>", lambda _e: fechar(True, ir_linha=indice - 1) if indice > 0 else "break")
        caixa_w.bind("<Down>", lambda _e: fechar(True, ir_linha=indice + 1))
        if isinstance(caixa_w, ttk.Combobox):
            caixa_w.bind("<Alt-Down>", lambda _e: (caixa_w.tk.call("ttk::combobox::Post", caixa_w), "break")[1])
            caixa_w.bind("<<ComboboxSelected>>", lambda _e: fechar(True))
        caixa_w.bind("<FocusOut>", lambda _e: None if pronto else (caixa_w.after(10, lambda: (
            not pronto and caixa_w.winfo_exists() and caixa_w.focus_get() is not caixa_w) and fechar(True))))
        return True

    _editor = None
    _edicao_certa = True

    def terminar_edicao(self) -> bool:
        """F2 com uma célula aberta (ex.: mudando a quantidade): vale o que foi digitado. False = valor inválido."""
        if self._editor is None:
            return True
        self._edicao_certa = True
        self._editor(True)
        return self._edicao_certa

    def aplicar_edicao(self, indice: int, campo: str, texto: str) -> bool:
        produto, qtd, desconto, emb = self.itens[indice]
        try:
            if campo == "codigo":
                novo = self._produto_do_codigo(texto) if texto.strip() else None
                if novo is None:
                    raise ValueError(f"O código {texto.strip()} não está cadastrado.")
                if novo is not produto:
                    produto, desconto, emb = novo, 0.0, None
            elif campo == "quantidade":
                qtd = para_numero(texto)
                if qtd <= 0:
                    raise ValueError("Quantidade inválida.")
            elif campo == "unidade":
                emb = texto if texto and texto != self._unidade(produto) else None
                produto = {k: v for k, v in produto.items() if k != "preco_manual"}  # outra unidade: volta o preço dela
            elif campo == "preco":
                novo_preco = para_numero(texto)
                if novo_preco < 0:
                    raise ValueError("Preço inválido.")
                produto = {**produto, "preco_manual": round(novo_preco, 6)}
            bruto = arredondar(preco_linha(produto, emb, self.precos_tabela) * qtd, 2)
            if campo == "desconto":
                desconto = desconto_do_item(texto, bruto)
            if desconto < 0 or desconto > bruto:
                raise ValueError(f"O desconto não pode passar de {brl(bruto)} (valor da linha).")
        except ValueError as e:
            messagebox.showinfo("Item", str(e) or "Valor inválido.", parent=self)
            return False
        self.itens[indice] = (produto, qtd, desconto, emb)
        self._redesenhar()
        filhos = self._linhas_itens()
        if indice < len(filhos):
            self.arvore.selection_set(filhos[indice])
        return True


class JanelaVenda(RascunhoVenda, AtualizaCadastros, EdicaoItens, Janela):
    """Tela de vendas: cabeçalho (código, data, vendedor, cliente com endereço), itens e totalização.

    A barra no topo navega pelas vendas já feitas (primeira/anterior/próxima/última), localiza e estorna.
    Ver uma venda antiga não perde a venda em andamento: "Nova venda" volta para ela.
    """
    AJUDA = "vendas"
    ATALHOS_TELA = [("F2", "Forma de pagamento e concluir"), ("Enter", "Adicionar o item"), ("Tab", "Próximo campo"),
                    ("Ctrl + Delete", "Remover o item selecionado"), ("Enter", "Editar Qtd do item"), ("Duplo clique", "Abrir o cadastro do produto"),
                    ("F3", "Cadastrar cliente novo"),
                    ("Ctrl + L", "Localizar venda"), ("Shift + F2", "Estornar a venda aberta"),
                    ("Ctrl + G", "Guardar (não concluída)"), ("F4", "Vendas pendentes"), ("F7", "Tabela de preço"), ("Ctrl + PgUp / PgDn", "Venda anterior / próxima"), ("Ctrl + Insert", "Nova venda"),
                    ("Alt + ↓", "Listar todos os produtos (no campo Observações: abre a janela de texto)")]


    def __init__(self, app, orcamento: bool = False, vendedor_id: int | None = None, anterior: dict | None = None):
        super().__init__(app, "Orçamento" if orcamento else "Vendas", "1060x720")
        self.anterior = anterior  # venda que acabou de ser concluída (para desfazer ou reimprimir daqui)
        self.orcamento = orcamento
        self.pref = "orc" if orcamento else "ven"  # prefixo das Configurações locais (Orçamentos / Vendas)
        self.cfg_local = ler_config()
        self.colunas_extras = colunas_extras(self.pref, self.cfg_local)
        self.itens: list[tuple[dict, float, float, str | None]] = []  # (produto, quantidade, desconto em R$, embalagem)
        self.chave = uuid.uuid4().hex  # evita venda duplicada em clique duplo/reenvio
        self.concluida: int | None = None  # número da venda depois de concluída
        self.tabela: dict | None = None  # tabela de preço escolhida (None = preço normal)
        self.precos_tabela: dict | None = None
        self.origem: int | None = None  # orçamento / venda não concluída que esta venda está concluindo
        self.precos_de: int | None = None  # de onde vieram os itens: os preços combinados lá valem aqui
        self._continuando: int | None = None  # venda pendente reaberta (guardar de novo grava por cima, com o mesmo número)
        self.vendo: dict | None = None  # venda antiga aberta pela navegação/Localizar
        for tecla, fn in (("<F2>", self.finalizar), ("<F3>", self.novo_cliente), ("<Control-l>", self.localizar),
                          ("<Shift-F2>", self.estornar), ("<Control-Prior>", lambda: self.navegar("anterior")),
                          ("<Control-Shift-Insert>", self.clonar), ("<Control-Return>", self.alterar), ("<Control-s>", self.guardar),
                          ("<Control-f>", self.localizar), ("<Control-p>", self.abrir_relatorios),
                          ("<Control-Next>", lambda: self.navegar("proxima")), ("<Control-Insert>", self.nova), ("<Control-g>", self.guardar), ("<F4>", self.pendentes), ("<F7>", self.escolher_tabela),
                          ("<F6>", self.excluir_por_barras), ("<F8>", self.desconto_no_total), ("<F9>", self.cadastro_cliente),
                          ("<F10>", self.cadastro_vendedor), ("<F11>", self.consultar_precos),
                          ("<F5>", lambda: self.relatorio_pedido("a4")), ("<Control-F5>", lambda: self.relatorio_pedido("meia")),
                          ("<Shift-F5>", lambda: self.relatorio_pedido("bobina80")), ("<Control-Shift-F5>", self.relatorio_html)):
            self.bind(tecla, lambda _e, f=fn: (f(), "break")[1])
        # estas teclas também editam texto dentro de um campo: lá dentro valem para o campo, fora valem para a venda
        for tecla, fn in (("<Control-Home>", lambda: self.navegar("primeira")), ("<Control-End>", lambda: self.navegar("ultima")),
                          ("<Control-Delete>", self.excluir), ("<Control-BackSpace>", self.cancelar_edicao)):
            self.bind(tecla, lambda e, f=fn: None if isinstance(e.widget, (tk.Entry, ttk.Entry, tk.Text)) else (f(), "break")[1])
        self.clientes = [c for c in app.api.clientes() if c.get("ativo", 1)]
        self.produtos = [p for p in app.api.produtos() if p.get("ativo", 1)]
        try:
            self.vendedores = [v for v in app.api.vendedores() if v.get("ativo", 1)]
        except ErroApi:
            self.vendedores = []
        self.ligar_atualizacao()
        self.ligar_rascunho("orcamento" if orcamento else "vendas")

        self.minsize(860, 560)
        self.fonte = tkfont.nametofont("TkDefaultFont").actual("family")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)
        self._barra_navegacao()
        if anterior:
            self._faixa_anterior(anterior)
        self._cabecalho(vendedor_id)
        # como no original, o produto se digita na própria lista de itens; o painel separado é opção
        self.painel_adicionar = bool(opcao("ven_painel_adicionar", self.cfg_local))
        if self.painel_adicionar:
            self._adicionar_produto()
            self._tabela_itens()
        else:
            self._tabela_itens()
            self._adicionar_produto()
        self._rodape()
        self._montar_menu()
        self._redesenhar()  # já mostra a linha de digitação na lista
        self._ouvir_leitor()
        self._travar_vendedor()
        self._numero_proximo()
        self._foco_inicial()  # o cursor já nasce no lugar certo (a tela agora abre antes dos 100 ms)
        self.after(100, self._foco_inicial)

    # ---------- montagem ----------

    def _foco_inicial(self):
        if self.cb_vendedor.current() < 0:
            self.cb_vendedor.focus_set()
        else:
            self.campo_produto.focar()

    def _barra_navegacao(self):
        # mesmos botões do original, só desenho; o nome aparece ao passar o mouse (condição: quando fica ativo)
        itens = [("⏮ Primeira venda (Ctrl+Home)", lambda: self.navegar("primeira"), "primeira", "navegar"),
                 ("◀ Venda anterior (Ctrl+PgUp)", lambda: self.navegar("anterior"), "anterior", "navegar"),
                 ("▶ Próxima venda (Ctrl+PgDn)", lambda: self.navegar("proxima"), "proxima", "vendo"),
                 ("⏭ Última venda (Ctrl+End)", lambda: self.navegar("ultima"), "ultima", "navegar"), None,
                 ("＋ Inserir: nova venda (Ctrl+Insert)", self.nova, "nova", "vendo"),
                 ("－ Excluir (Ctrl+Del)", self.excluir, "excluir", "excluivel"),
                 ("✎ Editar: alterar a venda (Ctrl+Enter)", self.alterar, "alterar", "vendo"),
                 ("✔ Salvar: guardar sem concluir (Ctrl+S)", self.guardar, "salvar", "nova_com_itens"),
                 ("✖ Cancelar: limpar a venda em andamento (Ctrl+BkSp)", self.cancelar_edicao, "cancelar", "nova_com_itens"),
                 ("⟳ Atualizar", self.atualizar, "atualizar", None), None,
                 ("🔍 Localizar (Ctrl+L)", self.localizar, "localizar", None),
                 ("⏷ Filtrar: por data, cliente ou nº (Ctrl+F)", self.localizar, "filtrar", None),
                 ("⇅ Ordenar os itens", self.ordenar, "ordenar", "tem_itens"), None,
                 ("✔ Concluir venda (F2)", self.finalizar, "concluir", "nova_com_itens"),
                 ("↩ Estornar o fechamento (Shift+F2)", self.estornar, "estornar", "concluida"), None,
                 ("📄 Pedido para ver na tela (F5; Ctrl+F5 meia folha; Shift+F5 bobina)", lambda: self.relatorio_pedido("a4"), "html", "vendo"),
                 ("🖨 Imprimir: impressora, bobina, A4 ou PDF", self.imprimir, "imprimir", "vendo")]
        self._condicoes_barra = {i[2]: i[3] for i in itens if i}
        barra, self.botoes = self.barra([i[:3] if i else None for i in itens], imagens=True)
        barra.pack_forget()
        barra.grid(row=0, column=0, sticky="ew", padx=12, pady=(18, 0))
        self._estados_barra()
        for b in self.botoes.values():
            b.configure(takefocus=0)  # Tab percorre só os campos da venda

    def _cabecalho(self, vendedor_id):
        q, cab = quadro(self, None)  # sem título: o nome da janela já aparece na barra do Windows
        q.grid(row=2, column=0, sticky="ew", padx=12, pady=(6, 4))
        cab.columnconfigure(3, weight=1)
        suave = dict(style="CardSuave.TLabel")
        caixa = dict(style="Caixa.TLabel", anchor="center")
        for col, texto in ((0, "Código"), (1, "Data emissão"), (2, "Vendedor"), (4, "Tabela"), (5, "Situação")):
            ttk.Label(cab, text=texto, **suave).grid(row=0, column=col, sticky="w", padx=(10 if col else 0, 0))
        # como no original: o Cliente fica numa linha só dele, com o nome até o fim
        ttk.Label(cab, text="Cliente · F3 novo", **suave).grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.rotulo_codigo = ttk.Label(cab, text="—", width=6, font=(self.fonte, 11, "bold"), **caixa)
        self.rotulo_codigo.grid(row=1, column=0, sticky="w")
        self.var_data = tk.StringVar(value=date.today().strftime("%d/%m/%Y"))
        if self._pode("venda_alterar_data", "vendas:alterar-data") and not self.orcamento:  # Configurações gerais > Vendas
            self.rotulo_data = ttk.Entry(cab, textvariable=self.var_data, width=11)
        else:
            self.rotulo_data = ttk.Label(cab, textvariable=self.var_data, width=10, **caixa)
        self.rotulo_data.grid(row=1, column=1, sticky="w", padx=(10, 0))
        from opensac_terminal.telas.localizar import CampoCodigoPessoa
        self.cb_vendedor = CampoCodigoPessoa(cab, [f"{v['id']} · {v['nome']}" for v in self.vendedores],
                                             lambda: self.localizar_pessoa("vendedor"), "Localizar vendedor",
                                             largura_nome=16)  # nome inteiro (ex.: "Vera Vendedora")
        self.cb_vendedor.grid(row=1, column=2, columnspan=2, sticky="ew", padx=(10, 0))
        self.cb_vendedor.usar_lista(lambda: self.vendedores, self.cfg_local)
        self.botao_loc_vendedor = self.cb_vendedor.botao
        ids_vendedores = [v["id"] for v in self.vendedores]
        if self._vendedor_travado() or vendedor_id not in ids_vendedores:
            vendedor_id = getattr(self.app, "vendedor_do_usuario", None)  # quem está logado, se for vendedor
        if vendedor_id in ids_vendedores:  # nova venda em sequência: mantém o vendedor do caixa
            self.cb_vendedor.current(ids_vendedores.index(vendedor_id))
        self.cb_cliente = CampoCodigoPessoa(cab, ["Consumidor final"] + [f"{c['id']} · {c['nome']}" for c in self.clientes],
                                            lambda: self.localizar_pessoa("cliente"), "Localizar cliente", vazio="Consumidor final",
                                            largura_nome=12)
        self.cb_cliente.grid(row=3, column=0, columnspan=6, sticky="ew")
        self.cb_cliente.usar_lista(lambda: self.clientes, self.cfg_local)
        self.botao_loc_cliente = self.cb_cliente.botao
        self.cb_cliente.bind("<<ComboboxSelected>>", lambda _e: self._cliente_mudou())
        self.cb_cliente.current(0)
        self.rotulo_tabela = ttk.Label(cab, text="PADRÃO", width=-10, **caixa)
        self.rotulo_tabela.grid(row=1, column=4, sticky="w", padx=(10, 0))
        self.situacao_colorida = bool(opcao("vis_situacao_colorida", self.cfg_local))
        if self.situacao_colorida:
            self.rotulo_situacao = tk.Label(cab, text="ABERTA", font=(self.fonte, 10, "bold"), foreground="white", padx=10, pady=2)
        else:  # como no original: caixinha com o texto colorido
            self.rotulo_situacao = ttk.Label(cab, text="ABERTA", width=-10, font=(self.fonte, 10, "bold"), **caixa)
        self.rotulo_situacao.grid(row=1, column=5, sticky="w", padx=(10, 0))
        self._situacao("aberta")
        ttk.Label(cab, text="Observações (Alt+↓ abre a janela de texto)", **suave).grid(row=4, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.var_obs = tk.StringVar()
        digitar_em_maiusculas(self, [self.var_obs])
        caixa = ttk.Frame(cab, style="Plano.TFrame")
        caixa.grid(row=5, column=0, columnspan=6, sticky="ew")  # vai até o fim do bloco, como no original
        caixa.columnconfigure(0, weight=1)
        if opcao("vis_obs_linhas", self.cfg_local):
            self.entrada_obs = CampoTexto(caixa, self.var_obs, linhas=2)
        else:  # como no original: uma linha só
            self.entrada_obs = ttk.Entry(caixa, textvariable=self.var_obs)
        self.entrada_obs.grid(row=0, column=0, sticky="ew")
        self.botao_obs = ttk.Button(caixa, text="…", width=2, style="Mini.TButton", command=self.abrir_observacoes, takefocus=0)
        self.botao_obs.grid(row=0, column=1, padx=(4, 0), sticky="n")
        if botao := self._botao_do_ramo(caixa):
            botao.grid(row=0, column=2, padx=(6, 0), sticky="n")
        self.entrada_obs.bind("<Alt-Down>", lambda _e: (self.abrir_observacoes(), "break")[1])

    def _adicionar_produto(self):
        if self.painel_adicionar:
            q, add = quadro(self, "Adicionar produto")
            q.grid(row=3, column=0, sticky="ew", padx=12, pady=4)
        else:  # como no original: a última linha da própria lista de itens é a linha de digitação
            return self._linha_na_lista()
        add.columnconfigure(0, weight=1)
        suave = dict(style="CardSuave.TLabel")
        ttk.Label(add, text="Produto (código, código de barras ou nome)", **suave).grid(row=0, column=0, sticky="w")
        ttk.Label(add, text="Quantidade", **suave).grid(row=0, column=1, sticky="w")
        ttk.Label(add, text="Vender em", **suave).grid(row=0, column=2, sticky="w")
        ttk.Label(add, text="Desconto (R$ ou %)", **suave).grid(row=0, column=3, sticky="w")
        self.campo_produto = CampoBusca(
            add, self, lambda t: filtrar_produtos(self._vendaveis(), t),
            lambda p: f"{p['codigo']} · {p['descricao']} ({brl_preco(p.get('preco_vigente', p['preco']))}/{p.get('unidade') or 'UN'}){detalhes_produto(p, self.cfg_local)}",
            self._produto_escolhido, largura=20, ao_enter_sem_lista=self.adicionar,
            listar_tudo=lambda: sorted(self._vendaveis(), key=lambda p: p["descricao"].lower())[:8])
        self.campo_produto.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        self.campo_produto.usar_lista_produtos(self.cfg_local, produtos=self._vendaveis)
        self.campo_produto.ao_texto_livre = self._etiqueta_balanca
        self.campo_produto.ao_f7 = lambda p: precos_nas_tabelas(self, self.app, p)
        self.var_qtd, self.var_desc = tk.StringVar(value="1"), tk.StringVar()
        self.entrada_qtd = ttk.Entry(add, textvariable=self.var_qtd, width=8)
        self.entrada_qtd.grid(row=1, column=1, sticky="w", padx=(0, 12))
        self.entrada_qtd.bind("<Return>", lambda e: self.adicionar())
        self.var_emb = tk.StringVar()
        self.cb_emb = ttk.Combobox(add, textvariable=self.var_emb, state="disabled", width=9, values=[])
        self.cb_emb.grid(row=1, column=2, sticky="w", padx=(0, 12))
        entrada_desc = self.entrada_desc = ttk.Entry(add, textvariable=self.var_desc, width=10)
        entrada_desc.grid(row=1, column=3, sticky="w", padx=(0, 12))
        entrada_desc.bind("<Return>", lambda e: self.adicionar())

    def _campo_produto(self, mestre, largura: int = 20) -> CampoBusca:
        campo = CampoBusca(
            mestre, self, lambda t: filtrar_produtos(self._vendaveis(), t),
            lambda p: f"{p['codigo']} · {p['descricao']} ({brl_preco(p.get('preco_vigente', p['preco']))}/{p.get('unidade') or 'UN'}){detalhes_produto(p, self.cfg_local)}",
            self._produto_escolhido, largura=largura, ao_enter_sem_lista=self.adicionar,
            listar_tudo=lambda: sorted(self._vendaveis(), key=lambda p: p["descricao"].lower())[:8])
        campo.usar_lista_produtos(self.cfg_local, produtos=self._vendaveis)
        campo.ao_texto_livre = self._etiqueta_balanca
        campo.ao_subir_fechada = self._subir_para_itens
        return campo

    def _linha_na_lista(self):
        """Linha de digitação dentro da tabela, na última linha: Código (busca), Un., Qtd e Desconto ficam embaixo
        das colunas de mesmo nome; Preço e Total mostram o produto escolhido. Acompanha largura e rolagem das colunas."""
        linha = self.linha_entrada = tk.Frame(self.arvore, background=COR["hover"])
        self.campo_produto = self._campo_produto(linha, largura=10)
        self.campo_produto.texto_escolhido = lambda p: str(p["codigo"])  # no campo fica só o código; o nome vai ao lado
        self.campo_produto.tab_avanca = True
        self.campo_produto.ao_codigo_inexistente = self._codigo_inexistente
        self.rotulo_desc_linha = tk.Label(linha, background=COR["hover"], foreground=COR["texto"], anchor="w", padx=4)
        self.var_qtd, self.var_desc, self.var_emb = tk.StringVar(value="1"), tk.StringVar(), tk.StringVar()
        self.cb_emb = ttk.Combobox(linha, textvariable=self.var_emb, state="disabled", width=4, values=[])
        self.entrada_qtd = ttk.Entry(linha, textvariable=self.var_qtd, width=4, justify="right")
        self.entrada_desc = ttk.Entry(linha, textvariable=self.var_desc, width=4, justify="right")
        self.rotulo_preco_linha = tk.Label(linha, background=COR["hover"], foreground=COR["suave"], anchor="e")
        self.rotulo_total_linha = tk.Label(linha, background=COR["hover"], foreground=COR["suave"], anchor="e")
        for w in (self.entrada_qtd, self.entrada_desc):
            w.bind("<Return>", lambda _e: (self.adicionar(), "break")[1])
        # Tab no Desconto lança o item e volta para o Código da próxima linha
        self.entrada_desc.bind("<Tab>", lambda _e: (self.adicionar(), "break")[1])
        # colunas da tabela → widget embaixo dela (Código+Descrição juntas: o campo de busca)
        for campo in (self.campo_produto.entrada, self.entrada_qtd, self.entrada_desc):
            campo.configure(style="Linha.TEntry")  # campo baixo, da altura da linha: o comum é mais alto e saía cortado
        self.cb_emb.configure(style="Linha.TCombobox")
        self._celulas = [(("codigo",), self.campo_produto), (("descricao",), self.rotulo_desc_linha), (("unidade",), self.cb_emb),
                         (("quantidade",), self.entrada_qtd), (("preco",), self.rotulo_preco_linha),
                         (("desconto",), self.entrada_desc), (("total",), self.rotulo_total_linha)]
        self.arvore.ao_mudar_colunas = self._posicionar_linha
        for evento in ("<Configure>", "<ButtonRelease-1>", "<MouseWheel>", "<Button-4>", "<Button-5>", "<KeyRelease>"):
            self.arvore.bind(evento, lambda _e: self.after_idle(self._posicionar_linha), add="+")
        self.var_qtd.trace_add("write", lambda *_: self._previa_linha())
        self.var_desc.trace_add("write", lambda *_: self._previa_linha())
        self.var_emb.trace_add("write", lambda *_: self._previa_linha())

    def _codigo_inexistente(self, texto: str):
        self.bell()
        messagebox.showinfo("Venda", f"O produto {texto} não existe (não está cadastrado ou está inativo).", parent=self)
        self.campo_produto.entrada.select_range(0, "end")

    def _posicionar_linha(self):
        """Põe os campos de digitação sobre a linha vazia do fim da tabela (some se ela rolar para fora da vista)."""
        if self.painel_adicionar or not self.linha_entrada.winfo_exists():
            return
        caixa = self.arvore.bbox("nova") if self.arvore.exists("nova") else ""
        if not caixa:
            self.linha_entrada.place_forget()
            return
        _x, y, _w, h = caixa
        altura = max(h, tkfont.nametofont("TkDefaultFont").metrics("linespace") + 8)  # a mesma da linha da grade
        y = max(min(y, self.arvore.winfo_height() - altura - 1), 0)  # grade cheia: os campos cabem inteiros, nunca cortados embaixo
        self.linha_entrada.place(x=0, y=y, relwidth=1, height=altura)
        for colunas, w in self._celulas:
            celula = self.arvore.bbox("nova", colunas[0])  # caixa real da célula: acompanha largura, rolagem e colunas ocultas
            if not celula:
                w.place_forget()
                continue
            cx, _cy, cw, _ch = celula
            w.place(x=cx + 1, y=1, width=max(cw - 2, 20), height=altura - 2)
        self.linha_entrada.lift()

    def _previa_linha(self):
        """Preço e total do produto escolhido, antes de lançar."""
        if self.painel_adicionar or not hasattr(self, "rotulo_preco_linha"):
            return
        produto = self.campo_produto.escolhido
        self.rotulo_desc_linha.config(text=produto["descricao"] if produto else "")
        if produto is None:
            self.rotulo_preco_linha.config(text="")
            self.rotulo_total_linha.config(text="")
            return
        preco = preco_linha(produto, self._embalagem(produto), self.precos_tabela)
        try:
            qtd = para_numero(self.var_qtd.get() or "0")
            bruto = arredondar(preco * qtd, 2)
            total = bruto - desconto_do_item(self.var_desc.get(), bruto)
        except (ValueError, TypeError):
            total = None
        self.rotulo_preco_linha.config(text=brl_preco(preco))
        self.rotulo_total_linha.config(text=brl(total) if total is not None else "")

    def _tabela_itens(self):
        q, fundo = quadro(self, None)
        q.grid(row=4, column=0, sticky="nsew", padx=12, pady=4)
        legenda = ttk.Frame(fundo, style="Plano.TFrame")
        legenda.pack(side="bottom", fill="x", pady=(4, 0))  # embaixo da lista, sempre visível
        tk.Label(legenda, background=COR["vermelho"], width=1, height=1, font=(self.fonte, 6)).pack(side="left")
        ttk.Label(legenda, text="Produtos devolvidos integralmente", style="CardSuave.TLabel").pack(side="left", padx=(4, 0))
        self.abas_itens = ttk.Notebook(fundo, takefocus=0)  # como no original: Produtos | Cliente
        self.abas_itens.pack(fill="both", expand=True)
        corpo = ttk.Frame(self.abas_itens, style="Plano.TFrame", padding=(0, 4, 0, 0))
        self.abas_itens.add(corpo, text="Produtos")
        self._aba_cliente()
        extras = [("x_" + c, rot, larg, anc) for c, rot, larg, anc in self.colunas_extras]  # Configurações locais > Exibir na tela
        cols = ("codigo", "descricao", "unidade", "quantidade", "devolvidos", "preco", "desconto", "total") + tuple(c for c, *_r in extras)
        self.arvore = Grade(corpo, columns=cols, show="headings", selectmode="browse", height=5)
        self.arvore.ordenavel = False  # os itens são guardados pela posição da linha
        self.arvore.tag_configure("devolvido", foreground=COR["vermelho"])  # item (ou parte dele) que voltou
        for col, cab_t, larg, ancora in zip(cols, ("Código", "Descrição", "Un.", "Qtd", "Devolvidos", "Preço venda", "Desconto",
                                                   "Total") + tuple(r for _c, r, *_x in extras),
                                            (80, 250, 70, 70, 80, 115, 90, 100) + tuple(x[2] for x in extras),
                                            "wwwe" "eeee" + "".join(x[3] for x in extras)):
            self.arvore.heading(col, text=cab_t, anchor=ancora)
            self.arvore.column(col, width=larg, minwidth=45, anchor=ancora, stretch=col == "descricao")
        rolagem = ttk.Scrollbar(corpo, orient="vertical", command=self.arvore.yview)
        self.arvore.configure(yscrollcommand=rolagem.set)
        self.arvore.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")
        self.arvore.bind("<Delete>", lambda _e: self.remover())
        self.bind("<Control-Delete>", lambda _e: (self.remover(), "break")[1])
        self.botao_remover = tk.Label(q, text="✕ remover item (Ctrl+Del)", background=COR["vermelho"], foreground="white",
                                      padx=8, pady=2, cursor="hand2")
        self.botao_remover.bind("<Button-1>", lambda _e: self.remover())
        self.arvore.bind("<<TreeviewSelect>>", lambda _e: self._marcar_selecao())
        self.arvore.bind("<Down>", lambda _e: self._descer_para_nova())
        ligar_ficha_produto(self.arvore, self.app, duplo=False)  # botão direito > Cadastro do produto
        self.arvore.bind("<Double-1>", self._editar_clique)
        self._ligar_edicao()
        if self._pode("venda_alterar_preco", "vendas:alterar-preco"):  # coluna Preço editável (Enter / setas)
            self.EDITAVEIS = [("#1", "codigo"), ("#3", "unidade"), ("#4", "quantidade"), ("#6", "preco"), ("#7", "desconto")]
        self.bind("<Control-i>", lambda _e: (self.fiscal_item(), "break")[1])

    def fiscal_item(self) -> bool:
        """Ctrl+I: comissão e ST/ICMS do item marcado (Configurações gerais > Vendas + permissão), como no original."""
        comissao = self._pode("venda_alterar_comissao", "vendas:alterar-comissao")
        impostos = self._pode("venda_alterar_st_icms", "vendas:alterar-impostos")
        sel = [x for x in self.arvore.selection() if x != "nova"]
        if not (comissao or impostos) or not sel or not self._pode_editar():
            return False
        indice = self._linhas_itens().index(sel[0])
        produto, qtd, desconto, emb = self.itens[indice]
        from opensac_terminal.telas.contas import DialogoFiscalItem
        novo = DialogoFiscalItem(self, produto, comissao, impostos).esperar()
        if novo is None:
            return False
        self.itens[indice] = ({**produto, "fiscal": novo}, qtd, desconto, emb)
        self._redesenhar()
        return True

    def _vendedor_travado(self) -> bool:
        """Sem a permissão de escolher o vendedor, a venda sai no nome de quem está logado (ou do vendedor do cliente)."""
        perms = getattr(self.app, "permissoes", set())
        return bool(getattr(self.app, "vendedor_do_usuario", None)) and not {"*", "vendas:alterar-vendedor"} & set(perms)

    def _travar_vendedor(self) -> None:
        if self._vendedor_travado():
            for w in (self.cb_vendedor, self.botao_loc_vendedor):
                w.state(["disabled"])

    def _vendedor_padrao(self) -> None:
        ids = [v["id"] for v in self.vendedores]
        proprio = getattr(self.app, "vendedor_do_usuario", None)
        self.cb_vendedor.current(ids.index(proprio)) if proprio in ids else self.cb_vendedor.set("")

    def _pode(self, opcao_geral: str, permissao: str | None = None) -> bool:
        """Opção das Configurações gerais ligada (e, se pedida, a permissão do usuário)."""
        ligada = (getattr(self.app, "prefs", None) or {}).get(opcao_geral) == "1"
        perms = getattr(self.app, "permissoes", set())
        return ligada and (permissao is None or "*" in perms or permissao in perms)

    def _rodape(self):
        """Totais à esquerda e, à direita, Finalizar / Fechar / Abrir PDV um em cima do outro.
        A forma de pagamento é escolhida no F2."""
        q, rodape = quadro(self, None, padding=10)
        q.grid(row=5, column=0, sticky="ew", padx=12, pady=(6, 6))
        rodape.columnconfigure(0, weight=1)
        esquerda = ttk.Frame(rodape, style="Plano.TFrame")
        esquerda.grid(row=0, column=0, sticky="nsew")
        esquerda.columnconfigure(1, weight=1)
        self.cartoes: dict[str, tk.Label] | None = None
        if opcao("vis_cartoes_totais", self.cfg_local):
            self._montar_cartoes(esquerda)
        else:  # como no original: só o total em destaque
            self.rotulo_total = ttk.Label(esquerda, text="Total: R$ 0,00", style="Card.TLabel", font=(self.fonte, 15, "bold"))
            self.rotulo_total.grid(row=0, column=0, columnspan=2, sticky="w")
        self.rotulo_qtd = ttk.Label(esquerda, text="0 itens", style="CardSuave.TLabel")
        self.rotulo_qtd.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.rotulo_troco = ttk.Label(esquerda, text="", style="Card.TLabel")  # forma/avisos ao ver uma venda feita
        self.rotulo_troco.grid(row=1, column=1, sticky="w", padx=14, pady=(4, 0))
        acoes = self.acoes_rodape = ttk.Frame(rodape, style="Plano.TFrame")  # um em cima do outro, mesma largura
        acoes.grid(row=0, column=1, sticky="ne", padx=(12, 0))
        self.botao_finalizar = ttk.Button(acoes, text="✓ Finalizar", style="Primario.TButton", command=self.finalizar,
                                          takefocus=0)
        self.botao_finalizar.grid(row=0, column=0, sticky="ew")
        ttk.Button(acoes, text="✕ Fechar", command=self.fechar, takefocus=0).grid(row=1, column=0, sticky="ew", pady=(4, 0))
        from opensac_terminal.telas.caixa import caixa_atual, numero_do_caixa
        cx = None if self.orcamento else caixa_atual(self.app)
        self._texto_caixa = ("Orçamento (sem caixa)" if self.orcamento else
                             f"Caixa {numero_do_caixa()}: {'aberto' if cx else 'fechado'}")
        if opcao("vis_barra_status", self.cfg_local):
            self.rotulo_status = tk.Label(self, anchor="w", background=COR["fundo_escuro"], foreground="white",
                                          font=(self.fonte, 8), padx=10, pady=2)
            self.rotulo_status.grid(row=6, column=0, sticky="ew")
        if not self.orcamento:  # troca para o PDV levando a venda em andamento
            ttk.Button(acoes, text="🛒 Abrir PDV", style="Barra.TButton", command=self.abrir_pdv, takefocus=0
                       ).grid(row=2, column=0, sticky="ew", pady=(4, 0))
        if self.cartoes:  # janela estreita: os cartões quebram em mais linhas (nenhum fica escondido nem empurra os botões)
            esquerda.bind("<Configure>", lambda e: self._encaixar_cartoes(e.width), add="+")
        self.protocol("WM_DELETE_WINDOW", self.fechar)

    def _encaixar_cartoes(self, largura: int) -> None:
        caixas = [self.cartoes[c].master for c in ("subtotal", "desconto", "total", "pagamentos", "resto", "troco", "devolvido")]
        por_linha, x = 0, 0
        for c in caixas:
            x += c.winfo_reqwidth() + 6
            if x > largura and por_linha:
                break
            por_linha += 1
        por_linha = max(1, por_linha)
        if por_linha < len(caixas):  # divide por igual: 4 + 3 em vez de 6 + 1
            linhas = -(-len(caixas) // por_linha)
            por_linha = -(-len(caixas) // linhas)
        if por_linha == getattr(self, "_cartoes_por_linha", len(caixas)) and hasattr(self, "_cartoes_por_linha"):
            return
        self._cartoes_por_linha = por_linha
        for n, c in enumerate(caixas):
            c.grid_configure(row=n // por_linha, column=n % por_linha, pady=(0, 6) if n // por_linha else 0, sticky="nsew")

    def abrir_pdv(self):
        """Fecha esta janela e abre o PDV com os itens, o cliente e o vendedor da venda em andamento."""
        from opensac_terminal.telas.pdv import JanelaPDV
        nova = self.vendo is None and not self.concluida
        itens = list(self.itens) if nova else []
        cliente = self._cliente_escolhido() if nova else None
        vendedor = self._vendedor_id()
        self.descartar_rascunho()  # o PDV grava o dele
        self.destroy()
        j = JanelaPDV(self.app, itens, cliente["id"] if cliente else None, vendedor)
        if nova:
            j.origem, j.precos_de, j.extras, j._continuando = self.origem, self.precos_de, self.extras, self._continuando
            j._guardada, j.acrescimos = self._guardada, dict(self.acrescimos)
            if self.tabela:
                j.usar_tabela(self.tabela)
            j.obs = self.var_obs.get().strip()
            j._redesenhar()
            j._mostrar_ramo()
        return j

    def receber_do_pdv(self, itens: list, cliente: dict | None):
        """Venda em andamento que veio do PDV (botão Abrir vendas)."""
        if cliente:
            self.escolher_pessoa("cliente", cliente)
        self.itens = list(itens)
        self._redesenhar()

    def _faixa_anterior(self, resp: dict):
        """Faixa verde: a venda anterior foi concluída; dá para desfazer ou reimprimir sem sair daqui."""
        faixa = tk.Frame(self, background=COR["hover"], padx=12, pady=6)
        faixa.grid(row=1, column=0, sticky="ew", padx=12, pady=(8, 0))
        self.faixa = faixa
        troco = f" · troco {brl(resp['troco'])}" if resp.get("troco") else ""
        self.rotulo_anterior = tk.Label(faixa, text=f"✔ Venda {_numero(resp)} concluída · {brl(resp['total'])}{troco}",
                                        background=COR["hover"], foreground=COR["acento_escuro"])
        self.rotulo_anterior.pack(side="left")
        ttk.Button(faixa, text="↶ Desfazer", style="Barra.TButton", command=self.desfazer_anterior).pack(side="right")
        ttk.Button(faixa, text="🖨 Reimprimir", style="Barra.TButton",
                   command=lambda: self.app.imprimir_venda(resp["id"])).pack(side="right", padx=6)

    def desfazer_anterior(self) -> bool:
        resp = self.anterior
        if not resp or not messagebox.askyesno(
                "Desfazer venda", f"Desfazer a venda {_numero(resp)}? O estoque volta e as parcelas são excluídas.", parent=self):
            return False
        if not self.app.desfazer_venda(resp["id"]):
            return False
        self.rotulo_anterior.config(text=f"↶ Venda {_numero(resp)} desfeita", foreground=COR["vermelho"])
        for w in self.faixa.winfo_children():
            if isinstance(w, ttk.Button):
                w.destroy()
        self.anterior = None
        return True

    # ---------- venda em andamento ----------

    def _so_na_nova(self) -> bool:
        if self.vendo is None:
            return True
        messagebox.showinfo("Venda", f"Você está vendo a venda {self.vendo['id']}. Clique em “＋ Nova venda” para "
                            "voltar à venda em andamento.", parent=self)
        return False

    def _produto_escolhido(self, produto: dict):
        """Código, código de barras ou referência digitado por inteiro + Enter (leitor!) adiciona na hora, qtd 1."""
        campo = self.campo_produto
        digitado = campo.digitado.lower()
        self._preparar_embalagens(produto)
        exato = digitado and digitado in {str(produto.get(k) or "").lower() for k in ("codigo", "codigo_barras", "referencia")}
        if campo.via_enter and exato and self.var_qtd.get().strip() in ("", "1"):
            self.adicionar()
            return
        if not self.painel_adicionar and str(self.cb_emb.cget("state")) == "readonly":
            self.cb_emb.focus_set()  # tem embalagens: passa pela Un. antes da Qtd
            return
        self.entrada_qtd.focus_set()
        self.entrada_qtd.selection_range(0, "end")

    def _unidade(self, produto: dict) -> str:
        return (produto.get("unidade") or "UN").upper()

    def _preparar_embalagens(self, produto: dict | None):
        """Mostra as embalagens do produto escolhido; a venda padrão dele aparece marcada (volta a ela a cada item)."""
        if produto is None:
            self.var_emb.set("")
            self.cb_emb.config(values=[], state="disabled")
            return
        nomes = [self._unidade(produto)] + [e["nome"] for e in produto.get("embalagens", [])]
        self.cb_emb.config(values=nomes, state="readonly" if len(nomes) > 1 else "disabled")
        self.var_emb.set(produto.get("venda_padrao") or nomes[0])

    def _embalagem(self, produto: dict) -> str | None:
        escolhida = self.var_emb.get()
        return escolhida if escolhida and escolhida != self._unidade(produto) else None

    def _sem_vendedor(self) -> bool:
        """Como no original: sem vendedor não se adiciona produto nem se conclui a venda."""
        if not self.vendedores:
            messagebox.showinfo("Vendedor", "Não há vendedor cadastrado. Cadastre ao menos um em Cadastros > Vendedores "
                                "antes de vender.", parent=self)
            return True
        if self.cb_vendedor.current() < 0:
            messagebox.showinfo("Vendedor", "Escolha o vendedor antes de lançar os produtos.", parent=self)
            self.cb_vendedor.focus_set()
            return True
        return False

    # ---------- leitor de código de barras em qualquer campo ----------
    def _ouvir_leitor(self):
        """Põe um "ouvinte" na frente dos eventos de teclado de todos os campos da tela. Ele só compara o horário da
        tecla com o da anterior (um leitor digita o código inteiro em milissegundos), então não pesa."""
        self._detector = DetectorLeitor()
        self._indice_leitor: tuple | None = None
        self._tag_leitor = f"LeitorVenda{id(self)}"
        self.bind_class(self._tag_leitor, "<Key>", self._tecla_leitor)
        for enter in ("<Return>", "<KP_Enter>"):
            self.bind_class(self._tag_leitor, enter, self._enter_leitor)
        self._marcar_campos(self)
        self.after(600, lambda: self._marcar_campos(self))  # campos criados depois (lista de sugestões, etc.)

    def _marcar_campos(self, widget):
        if not widget.winfo_exists():
            return
        tags = widget.bindtags()
        if self._tag_leitor not in tags:
            widget.bindtags((self._tag_leitor, *tags))
        for filho in widget.winfo_children():
            if not isinstance(filho, tk.Toplevel):
                self._marcar_campos(filho)

    def _leitor_ligado(self) -> bool:
        return (self.app.configs or {}).get("venda_leitor_automatico", "1") == "1" and not self.vendo

    def _tecla_leitor(self, evento):
        if self._leitor_ligado():
            self._detector.tecla(evento.char, time.monotonic())

    def _enter_leitor(self, evento):
        if not self._leitor_ligado():
            return None
        codigo = self._detector.enter(time.monotonic())
        if codigo is None:
            return None  # Enter normal: segue o caminho de sempre
        self.leitura(codigo, evento.widget)
        return "break"  # o Enter da leitura não faz mais nada (nem no campo onde o cursor estava)

    @staticmethod
    def _apagar_digitado(widget, codigo: str):
        """Tira do campo o texto que o leitor acabou de digitar (ele foi parar onde o cursor estava)."""
        n = len(codigo)
        try:
            if isinstance(widget, tk.Text):
                widget.delete(f"insert-{n}c", "insert")
            elif isinstance(widget, (tk.Entry, ttk.Entry, ttk.Spinbox)) and "readonly" not in str(widget.cget("state")):
                fim = widget.index("insert")
                widget.delete(max(0, fim - n), fim)
        except tk.TclError:
            pass

    def _produto_do_codigo(self, codigo: str) -> dict | None:
        if self._indice_leitor is None or self._indice_leitor[0] is not self.produtos:
            indice: dict[str, dict] = {}
            for chave in ("referencia", "codigo", "codigo_barras"):  # o código de barras vence se houver conflito
                for p in self.produtos:
                    valor = str(p.get(chave) or "").strip().lower()
                    if valor:
                        indice[valor] = p
            self._indice_leitor = (self.produtos, indice)
        return self._indice_leitor[1].get(codigo.strip().lower())

    def leitura(self, codigo: str, onde=None) -> bool:
        """Código lido: tira o texto do campo, acha o produto e lança na venda (qtd 1) sem mexer no campo atual."""
        onde = onde or self.focus_get()
        no_produto = onde is not None and str(onde).startswith((str(self.campo_produto), str(self.entrada_qtd)))
        self._apagar_digitado(onde, codigo)
        self.campo_produto.limpar()
        if self._etiqueta_balanca(codigo):  # etiqueta de balança traz o peso/valor junto
            return True
        produto = self._produto_do_codigo(codigo)
        if produto is None:
            self.bell()
            messagebox.showinfo("Leitor de código de barras", f"O código {codigo} não está cadastrado.", parent=self)
            return False
        quantidade = self.var_qtd.get() if no_produto else "1"
        self.campo_produto.escolhido = produto
        self._preparar_embalagens(produto)
        self.var_qtd.set(quantidade if quantidade.strip() else "1")
        ok = self.adicionar()
        if onde is not None and not no_produto and onde.winfo_exists():
            onde.focus_set()  # o cursor volta para onde a pessoa estava (cliente, observações…)
        return ok

    # ---------- menu da tela de vendas ----------
    def _montar_menu(self):
        """Menu como o do original: Registro, Ferramentas, Opções, Consultas e Relatórios. O que não se aplica fica apagado."""
        menu = tk.Menu(self)
        estrutura = [
            ("Registro", [("Primeiro\tCtrl+Home", lambda: self.navegar("primeira"), "navegar"),
                          ("Anterior\tCtrl+PgUp", lambda: self.navegar("anterior"), "navegar"),
                          ("Próximo\tCtrl+PgDn", lambda: self.navegar("proxima"), "vendo"),
                          ("Último\tCtrl+End", lambda: self.navegar("ultima"), "navegar"), None,
                          ("Novo\tCtrl+Ins", self.nova, "vendo"), ("Clonar\tShift+Ctrl+Ins", self.clonar, "vendo"),
                          ("Excluir\tCtrl+Del", self.excluir, "excluivel"), ("Alterar\tCtrl+Enter", self.alterar, "vendo"), None,
                          ("Salvar (guardar sem concluir)\tCtrl+S", self.guardar, "nova_com_itens"),
                          ("Cancelar (limpar a venda em andamento)\tCtrl+BkSp", self.cancelar_edicao, "nova_com_itens"), None,
                          ("Atualizar", self.atualizar, None), None, ("Fechar", self.fechar, None)]),
            ("Ferramentas", [("Localizar\tCtrl+L", self.localizar, None), None,
                             ("Filtro personalizado (por data, cliente, nº)\tCtrl+F", self.localizar, None),
                             ("Mostrar todos os registros", self.mostrar_todas, None), None,
                             ("Contar registros", self.contar_registros, None),
                             ("Assistente de relatórios\tCtrl+P", self.abrir_relatorios, None), None,
                             ("Exportar dados (itens da venda em planilha CSV)", self.exportar_dados, "tem_itens")]),
            ("Opções", ([("Gravar orçamento\tF2", self.finalizar, "nova_com_itens"), None] if self.orcamento else
                        [("Concluir\tF2", self.finalizar, "nova_com_itens"), ("Estornar (reabrir para corrigir)\tShift+F2", self.estornar, "concluida"),
                         ("Cancelar venda", self.cancelar_venda, "concluida"),
                         ("Desfazer cancelamento", self.desfazer_cancelamento, "estornada"), None,
                         ("Importar orçamento", self.em_aberto, "nova")]) +  # orçamento: só as opções do original
                       [("Excluir item por código de barras\tF6", self.excluir_por_barras, "nova_com_itens"),
                        ("Trocar tabela de preços\tF7", self.escolher_tabela, "nova"), ("Aplicar desconto no total\tF8", self.desconto_no_total, "nova_com_itens"),
                        ("Aplicar preços atuais", self.aplicar_precos_atuais, "nova_com_itens")]),
            ("Consultas", [("Consultar preços\tF11", self.consultar_precos, None), ("Vendas guardadas\tF4", self.pendentes, None),
                           ("Vendas importadas (OpenSAC Portátil)", self.importadas, None),
                           ("Cadastro do cliente\tF9", self.cadastro_cliente, None), ("Cadastro do vendedor\tF10", self.cadastro_vendedor, None),
                           ("Contas do cliente", self.contas_do_cliente, None),
                           ("Formas de pagamento desta venda", self.formas_de_pagamento, "vendo"),
                           ("Devoluções desta venda", self.devolucoes_da_venda, "vendo")]),
            ("Relatórios", [("Pedido (folha)\tF5", lambda: self.relatorio_pedido("a4"), "vendo"),
                            ("Pedido em papel razão (meia folha)\tCtrl+F5", lambda: self.relatorio_pedido("meia"), "vendo"),
                            ("Pedido em bobina 80 mm\tShift+F5", lambda: self.relatorio_pedido("bobina80"), "vendo"),
                            ("Pedido em bobina 58 mm", lambda: self.relatorio_pedido("bobina58"), "vendo"),
                            ("Pedido sem os valores (não financeiro)", lambda: self.relatorio_pedido("a4", sem_valores=True), "vendo"),
                            ("Pedido em HTML (navegador)\tShift+Ctrl+F5", self.relatorio_html, "vendo"),
                            ("Pedidos diversos…", lambda: self.vendas_em_lote("pedidos"), None), None,
                            ("Promissórias", lambda: self.formulario("promissoria"), "vendo"), ("Duplicatas", lambda: self.formulario("duplicata"), "vendo"),
                            ("Carnê", lambda: self.formulario("carne"), "vendo"), ("Boletos", self.boletos, "vendo"),
                            ("Romaneio de carga e entrega…", lambda: self.vendas_em_lote("romaneio"), None), None,
                            ("Lucro bruto e comissão desta venda", self.lucro_desta_venda, "vendo"), None,
                            ("Listagens e totais de vendas…", self.abrir_relatorios, None),
                            ("Recebimentos por forma de pagamento…", lambda: self.abrir_relatorios("recebimentos"), None)]),
        ]
        self.menus = {}
        for nome, itens in estrutura:
            sub = tk.Menu(menu, tearoff=0)
            condicoes = []
            for item in itens:
                if item is None:
                    sub.add_separator()
                    continue
                sub.add_command(label=item[0].replace("\t", "      "), command=item[1])
                condicoes.append((sub.index("end"), item[2]))
            sub.configure(postcommand=lambda m=sub, c=condicoes: self._estados_menu(m, c))
            menu.add_cascade(label=nome, menu=sub)
            self.menus[nome] = sub
        self.config(menu=menu)

    def _condicao(self, nome: str | None) -> bool:
        v = self.vendo
        situacao = v["situacao"] if v else None
        return {None: True, "navegar": True, "vendo": v is not None, "nova": v is None,
                "nova_com_itens": v is None and bool(self.itens), "tem_itens": bool(v["itens"] if v else self.itens),
                "concluida": situacao == "concluída", "estornada": situacao == "estornada",
                "excluivel": situacao in ("orçamento", "não concluída") or (v is None and bool(self.itens))}.get(nome, True)

    def _estados_barra(self) -> None:
        """Cada desenho da barra fica apagado quando não serve agora (mesmas regras do menu)."""
        for nome, condicao in getattr(self, "_condicoes_barra", {}).items():
            if nome in self.botoes:
                self.botoes[nome].state(["!disabled"] if self._condicao(condicao) else ["disabled"])

    def ordenar(self, chave: str | None = None) -> bool:
        """Ordena os itens por código ou descrição (pergunta num menu quando não vem a escolha)."""
        if chave is None:
            m = tk.Menu(self, tearoff=0)
            for rotulo, k in (("Ordenar por código", "codigo"), ("Ordenar por descrição", "descricao")):
                m.add_command(label=rotulo, command=lambda k=k: self.ordenar(k))
            b = self.botoes["ordenar"]
            m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
            return False
        if self.vendo is not None:
            col = 0 if chave == "codigo" else 1
            linhas = sorted(self.arvore.get_children(), key=lambda i: str(self.arvore.item(i, "values")[col]).lower())
            for n, iid in enumerate(linhas):
                self.arvore.move(iid, "", n)
            return True
        self.itens.sort(key=lambda it: str(it[0].get(chave) or "").lower())
        self._redesenhar()
        return True

    def _estados_menu(self, menu: tk.Menu, condicoes) -> None:
        for indice, nome in condicoes:
            menu.entryconfigure(indice, state="normal" if self._condicao(nome) else "disabled")

    # ---------- ações do menu (as que o original tem) ----------
    def clonar(self) -> bool:
        """Nova venda com os mesmos itens, cliente e vendedor da venda que está na tela (número novo)."""
        v = self.vendo
        if v is None:
            messagebox.showinfo("Clonar", "Abra uma venda (navegação ou Localizar) para copiar os itens dela.", parent=self)
            return False
        self.nova()
        self._carregar_na_nova(v, origem=None, aviso=f"Cópia da venda nº {_numero(v)}")
        if any(p.get("preco_manual") is not None for p, *_r in self.itens) and messagebox.askyesno(
                "Clonar", "Deseja aplicar os preços atuais?\n(Não = mantém os preços da venda copiada.)", parent=self):
            self.aplicar_precos_atuais()
        return True

    def excluir(self) -> bool:
        """Exclui orçamento/venda guardada aberta na tela, ou limpa a venda em andamento. Venda concluída não se exclui."""
        v = self.vendo
        if v is None:
            return self.cancelar_edicao()
        if v["situacao"] not in ("orçamento", "não concluída"):
            messagebox.showinfo("Excluir", "Venda concluída não se exclui (o número fica no histórico): use Opções › Cancelar venda.",
                                parent=self)
            return False
        if not messagebox.askyesno("Excluir", f"Excluir o nº {_numero(v)}? Não dá para desfazer.", parent=self):
            return False
        try:
            self.app.api.descartar_orcamento(v["id"])
        except ErroApi as e:
            messagebox.showerror("Excluir", str(e), parent=self)
            return False
        self.nova()
        return True

    def alterar(self) -> bool:
        """Venda guardada/orçamento: volta a editar. Venda concluída: só a observação muda (o resto, por Estornar)."""
        v = self.vendo
        if v is None:
            return False
        if v["situacao"] in ("orçamento", "não concluída"):
            self.nova()
            return self.retomar(v["id"])
        self.abrir_observacoes()
        return True

    def cancelar_edicao(self) -> bool:
        if self.vendo is not None or not self.itens:
            return False
        if not messagebox.askyesno("Cancelar", "Limpar todos os itens da venda em andamento?" + (
                f"\n\nA venda nº {numero_visivel(self._continuando)} continua pendente (F4) como estava." if self._continuando else ""), parent=self):
            return False
        self.itens = []
        self.origem = self.precos_de = self._continuando = self._guardada = self.extras = None
        self.acrescimos = {}
        self._mostrar_ramo()
        self.chave = uuid.uuid4().hex
        self._redesenhar()
        return True

    def atualizar(self) -> bool:
        """Relê produtos, clientes e vendedores do servidor (o que outro computador cadastrou aparece)."""
        try:
            self.clientes = [c for c in self.app.api.clientes() if c.get("ativo", 1)]
            self.produtos = [p for p in self.app.api.produtos() if p.get("ativo", 1)]
            self.vendedores = [x for x in self.app.api.vendedores() if x.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror("Atualizar", str(e), parent=self)
            return False
        self.cb_cliente["values"] = ["Consumidor final"] + [f"{c['id']} · {c['nome']}" for c in self.clientes]
        self.cb_vendedor["values"] = [f"{x['id']} · {x['nome']}" for x in self.vendedores]
        if self.vendo:
            self.mostrar_venda(self.vendo["id"])
        return True

    def mostrar_todas(self):
        return JanelaVendas(self.app)

    def contar_registros(self) -> dict | None:
        try:
            n = self.app.api.contar_vendas()
        except ErroApi as e:
            messagebox.showerror("Contar registros", str(e), parent=self)
            return None
        messagebox.showinfo("Contar registros", f"Total: {n['total']}\nConcluídas: {n['concluidas']}\nCanceladas/estornadas: "
                            f"{n['estornadas']}\nOrçamentos: {n['orcamentos']}\nGuardadas (não concluídas): {n['guardadas']}", parent=self)
        return n

    def exportar_dados(self, destino: str | None = None) -> str | None:
        """Itens da venda na tela (ou da venda em andamento) numa planilha CSV que o Excel abre."""
        import csv
        from tkinter import filedialog
        if self.vendo:
            linhas = [(i["codigo"], i["descricao"], i["unidade"] or "UN", i["quantidade"], i["preco"], i["desconto"], i["total"])
                      for i in self.vendo["itens"]]
            nome = f"venda-{self.vendo['id']}.csv"
        else:
            linhas = [(p["codigo"], p["descricao"], self._unidade(p), q, p["preco"], d, arredondar(p["preco"] * q - d, 2))
                      for p, q, d, _e in self.itens]
            nome = "venda-em-andamento.csv"
        if not linhas:
            return None
        destino = destino or filedialog.asksaveasfilename(parent=self, defaultextension=".csv", initialfile=nome)
        if not destino:
            return None
        with open(destino, "w", newline="", encoding="utf-8-sig") as arq:  # utf-8-sig: o Excel reconhece os acentos
            w = csv.writer(arq, delimiter=";")
            w.writerow(["Código", "Descrição", "Un.", "Quantidade", "Preço", "Desconto", "Total"])
            for linha in linhas:
                w.writerow([str(x).replace(".", ",") if isinstance(x, float) else x for x in linha])
        return destino

    def cancelar_venda(self) -> bool:
        """Cancela a venda concluída: o estoque volta e as parcelas a receber são excluídas (o número fica no histórico)."""
        v = self.vendo
        if v is None or v["situacao"] != "concluída":
            messagebox.showinfo("Cancelar venda", "Abra uma venda concluída (pela navegação ou Localizar).", parent=self)
            return False
        if not messagebox.askyesno("Cancelar venda", f"Cancelar a venda {_numero(v)}?\nO estoque volta e as parcelas a "
                                   "receber são excluídas.", parent=self):
            return False
        try:
            feito = self.app.api.estornar_venda(v["id"])
        except ErroApi as e:
            messagebox.showerror("Cancelar venda", str(e), parent=self)
            return False
        self._maquininha(feito)
        return self.mostrar_venda(v["id"])

    _maquininha = JanelaVendas._maquininha

    def desfazer_cancelamento(self) -> bool:
        """A venda cancelada volta como venda nova com os mesmos itens; ao concluir (F2) ela ganha número novo."""
        v = self.vendo
        if v is None or v["situacao"] != "estornada":
            return False
        self.nova()
        return self._carregar_na_nova(v, origem=None, aviso=f"Refazendo a venda cancelada nº {_numero(v)}: confira e conclua (F2)")

    def _venda_aberta(self) -> int | None:
        if self.vendo:
            return self.vendo["id"]
        messagebox.showinfo("Venda", "Abra uma venda já feita (Localizar, Anterior/Próxima) para usar esta opção.", parent=self)
        return None

    def relatorio_pedido(self, papel: str, sem_valores: bool = False):
        venda = self._venda_aberta()
        if venda:
            self.app.salvar_pdf(venda, papel=papel, prefixo=self.pref, sem_valores=sem_valores)

    def vendas_em_lote(self, tipo: str):
        """Pedidos diversos / Romaneio de carga e entrega: escolhe o período e os filtros e abre o PDF."""
        from opensac_terminal.telas.vendas_lote import DialogoVendasLote
        return DialogoVendasLote(self, self.app, tipo).esperar()

    def relatorio_html(self):
        """Shift+Ctrl+F5: pedido/orçamento em HTML no navegador (bom para mandar por e-mail)."""
        venda = self._venda_aberta()
        if not venda:
            return None
        try:
            dados = self.app.api.html_venda(venda)
        except ErroApi as e:
            messagebox.showinfo("Venda", str(e), parent=self)
            return None
        arq = Path(tempfile.gettempdir()) / f"opensac-pedido-{venda}.html"
        arq.write_bytes(dados)
        abrir_arquivo(str(arq))
        return arq

    def formulario(self, tipo: str):
        venda = self._venda_aberta()
        if not venda:
            return
        try:
            dados = self.app.api.pdf_formulario("carne", venda) if tipo == "carne" else self.app.api.pdf_formulario_da_venda(tipo, venda)
        except ErroApi as e:
            messagebox.showinfo("Venda", str(e), parent=self)
            return
        arq = Path(tempfile.gettempdir()) / f"opensac-{tipo}-{venda}.pdf"
        arq.write_bytes(dados)
        abrir_arquivo(str(arq))

    def boletos(self) -> bool:
        """Vendas > Relatórios > Boletos: um boleto para cada conta a receber em aberto da venda."""
        from opensac_terminal.telas.boletos import emitir_e_imprimir
        venda = self._venda_aberta()
        return bool(venda) and emitir_e_imprimir(self, self.app, [], venda_id=venda)

    def abrir_relatorios(self, nome: str = ""):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        JanelaRelatorios(self.app, nome)

    def consultar_precos(self):
        from opensac_terminal.telas.consulta_precos import JanelaConsultaPrecos
        JanelaConsultaPrecos(self.app, self.produtos)

    def _cadastro_da_pessoa(self, papel: str, filtro: str, combo, lista: list[dict]):
        """Abre o cadastro já na pessoa escolhida nesta venda (nenhuma escolhida: abre a lista)."""
        j = JanelaPessoas(self.app, filtro)
        texto = combo.get().partition("·")[0].strip()
        if texto.isdigit() and any(str(x["id"]) == texto for x in lista):
            j.ir_para_papel(papel, texto)
        return j

    def cadastro_cliente(self):
        """F9"""
        return self._cadastro_da_pessoa("cliente", "Clientes", self.cb_cliente, self.clientes)

    def cadastro_vendedor(self):
        """F10"""
        return self._cadastro_da_pessoa("vendedor", "Vendedores", self.cb_vendedor, self.vendedores)

    def formas_de_pagamento(self):
        """Consultas > Formas de pagamento: as partes do pagamento da venda aberta (dividida ou não)."""
        if not self.vendo:
            messagebox.showinfo("Formas de pagamento", "Abra uma venda concluída (navegação ou Localizar).", parent=self)
            return None
        partes = self.vendo.get("pagamentos") or []
        if not partes:
            messagebox.showinfo("Formas de pagamento", "Esta venda não tem forma de pagamento registrada.", parent=self)
            return None
        j = Janela(self.app, f"Formas de pagamento — venda {self.vendo['id']}", "1080x300")
        j.AJUDA = "pagamento"
        q, c = quadro(j)
        q.pack(fill="both", expand=True, padx=12, pady=(18, 12))
        g = montar_grade(c, [("forma", "Forma", 150, "w", True), ("parcelas", "Parcelas", 70, "center", False),
                             ("valor", "Valor", 100, "e", False), ("taxa", "Taxa", 80, "e", False),
                             ("recebido", "Entregue", 100, "e", False), ("troco", "Troco", 80, "e", False),
                             ("bandeira", "Bandeira", 90, "w", False), ("adm", "Administradora", 120, "w", False),
                             ("comprovante", "Nº comprovante", 115, "w", False), ("autorizacao", "Nº autorização", 115, "w", False),
                             ("cliente", "Em nome de", 150, "w", True)])
        g.pack(fill="both", expand=True)
        for p in partes:
            g.insert("", "end", values=(p["nome_forma"], p["parcelas"], brl(p["valor"] + p["taxa"]), brl(p["taxa"]) if p["taxa"] else "",
                                        brl(p["recebido"]) if p["forma"] == "dinheiro" else "",
                                        brl(p["troco"]) if p["troco"] else "", p.get("bandeira") or "", p.get("administradora") or "",
                                        p.get("comprovante") or "", p.get("autorizacao") or "", p.get("cliente") or ""))
        j.bind("<Escape>", lambda _e: j.destroy())
        return j

    def devolucoes_da_venda(self):
        """Consultas > Devoluções desta venda (ou clique no cartão Total devolvido): quando, quanto, caixa e itens."""
        devs = (self.vendo or {}).get("devolucoes") or []
        if not devs:
            messagebox.showinfo("Devoluções", "Esta venda não tem devolução.", parent=self)
            return None
        v = self.vendo
        valendo = [d for d in devs if not d["estornada"]]
        devolvido = round(sum(d["valor"] for d in valendo), 2)
        dinheiro = round(sum(d["a_devolver"] for d in valendo), 2)
        abatido = round(sum(d["abatido"] for d in valendo), 2)
        j = Janela(self.app, f"Devoluções — venda {_numero(v)}", "1080x380")
        j.AJUDA = "devolucao"
        j.barra([("↶ Estornar devolução (Shift+F2)", lambda: self.estornar_devolucao(j), "estornar"),
                 ("⊘ Cancelar", lambda: self.estornar_devolucao(j, cancelar=True), "cancelar"),
                 ("↷ Desfazer cancelamento", lambda: self.descancelar_devolucao(j), "refazer"), None,
                 ("📝 Observação", lambda: self.observacao_da_devolucao(j), "observacoes")])
        resumo = (f"Total da venda: {brl(v['total'])}   ·   Total devolvido: {brl(devolvido)}   ·   "
                  f"Abatido das parcelas: {brl(abatido)}   ·   Devolvido em dinheiro: {brl(dinheiro)}   ·   "
                  f"Fica valendo: {brl(round(v['total'] - devolvido, 2))}")
        ttk.Label(j, text=resumo, style="Suave.TLabel", wraplength=960).pack(anchor="w", padx=14, pady=(4, 4))
        q, c = quadro(j)
        q.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        g = montar_grade(c, [("data", "Data", 90, "center", False), ("itens", "Itens", 260, "w", True),
                             ("valor", "Valor", 90, "e", False), ("abatido", "Abatido", 90, "e", False),
                             ("dinheiro", "Em dinheiro", 95, "e", False), ("caixa", "Caixa", 60, "center", False),
                             ("usuario", "Usuário", 80, "w", False), ("situacao", "Situação", 85, "center", False),
                             ("motivo", "Motivo", 160, "w", True)])
        g.pack(fill="both", expand=True)
        j.grade_devolucoes = g
        j.bind("<Shift-F2>", lambda _e: self.estornar_devolucao(j))
        for d in devs:
            itens = ", ".join(f"{num_txt(i['quantidade'])} × {i['descricao']}" for i in d["itens"])
            g.insert("", "end", iid=str(d["id"]), values=("/".join(reversed(d["data"].split("-"))), itens, brl(d["valor"]), brl(d["abatido"]),
                                        brl(d["a_devolver"]), d.get("caixa_numero") or "—", d.get("usuario") or "",
                                        "Cancelada" if d.get("cancelada") else "Estornada" if d["estornada"] else "Concluída",
                                        d.get("motivo") or ""))
        j.bind("<Escape>", lambda _e: j.destroy())
        return j

    def observacao_da_devolucao(self, janela, texto: str | None = None) -> bool:
        """Devolução já feita: a observação (motivo) ainda pode ser corrigida, como no original."""
        g = janela.grade_devolucoes
        marcada = (g.selection() or g.get_children())[:1]
        if not marcada:
            return False
        if texto is None:
            texto = _dialogo_observacoes(janela, g.set(marcada[0], "motivo"), True, "Observação da devolução")
        if texto is None:
            return False
        try:
            self.app.api.observacoes_da_devolucao(int(marcada[0]), texto)
        except ErroApi as e:
            messagebox.showerror("Observação", str(e), parent=janela)
            return False
        g.set(marcada[0], "motivo", texto)
        for d in (self.vendo or {}).get("devolucoes") or []:
            if str(d["id"]) == marcada[0]:
                d["motivo"] = texto
        return True

    def descancelar_devolucao(self, janela) -> bool:
        """A devolução cancelada volta a valer, como no original."""
        from opensac_terminal.telas.devolucao import caixa_da_devolucao
        g = janela.grade_devolucoes
        marcada = (g.selection() or g.get_children())[:1]
        if not marcada or not messagebox.askyesno("Devolução", "Deseja desfazer o cancelamento?\nO produto volta ao estoque e o valor "
                                                  "sai de novo das parcelas ou do caixa.", parent=janela):
            return False
        try:
            self.app.api.desfazer_cancelamento_devolucao(int(marcada[0]), caixa_da_devolucao(self.app))
        except ErroApi as e:
            messagebox.showerror("Devolução", str(e), parent=janela)
            return False
        janela.destroy()
        self.mostrar_venda(self.vendo["id"])
        return True

    def estornar_devolucao(self, janela, cancelar: bool = False) -> bool:
        """Desfaz a devolução marcada (`cancelar`: fica como cancelada e dá para desfazer depois): o produto sai do estoque de novo, as parcelas voltam e o dinheiro entra no caixa."""
        from opensac_terminal.telas.devolucao import caixa_da_devolucao
        g = janela.grade_devolucoes
        marcada = (g.selection() or g.get_children())[:1]
        nome = "Cancelar" if cancelar else "Estornar"
        if not marcada or not messagebox.askyesno(f"{nome} devolução", f"{nome} esta devolução?\nO produto sai do estoque de novo, as "
                                                  "parcelas voltam ao que eram e o dinheiro devolvido entra no caixa aberto.",
                                                  parent=janela):
            return False
        try:
            self.app.api.estornar_devolucao(int(marcada[0]), caixa_da_devolucao(self.app), cancelar)
        except ErroApi as e:
            messagebox.showerror(f"{nome} devolução", str(e), parent=janela)
            return False
        janela.destroy()
        self.mostrar_venda(self.vendo["id"])
        return True

    def contas_do_cliente(self):
        """Abre as Contas do cliente da venda (receber, itens da venda, recibo, carnê…)."""
        from opensac_terminal.telas.contas import abrir_contas_da_parte
        cliente = self._cliente_escolhido()
        if not cliente:  # sem cliente na venda: localiza primeiro, como no original
            from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
            j = JanelaLocalizarPessoa(self.app, "cliente")
            self.wait_window(j)
            cliente = j.escolhido
            if not cliente:
                return None
        return abrir_contas_da_parte(self.app, "receber", cliente["id"], cliente["nome"])

    def excluir_por_barras(self):
        if not self._so_na_nova():
            return
        from tkinter import simpledialog
        codigo = simpledialog.askstring("Excluir item", "Leia ou digite o código de barras (ou o código) do item a excluir:", parent=self)
        if not codigo:
            return
        codigo = codigo.strip()
        for i in range(len(self.itens) - 1, -1, -1):
            p = self.itens[i][0]
            if codigo in (str(p.get("codigo_barras") or ""), str(p.get("codigo"))):
                del self.itens[i]
                self._redesenhar()
                return
        messagebox.showinfo("Excluir item", "Nenhum item da venda tem esse código.", parent=self)

    def desconto_no_total(self):
        """Desconto (R$ ou %) sobre o total, repartido entre os itens na proporção do valor de cada um."""
        if not self._so_na_nova() or not self.itens:
            return
        from tkinter import simpledialog
        txt = simpledialog.askstring("Desconto no total", "Desconto no total (ex.: 5 ou 5%):", parent=self)
        if not txt:
            return
        total = self.total()
        try:
            pct = txt.strip().endswith("%")
            valor = para_numero(txt.strip().rstrip("%"))
            desconto = arredondar(total * valor / 100, 2) if pct else valor
        except (ValueError, TypeError):
            messagebox.showinfo("Desconto", "Digite um número, como 5 ou 5%.", parent=self)
            return
        if not 0 < desconto < total:
            messagebox.showinfo("Desconto", "O desconto precisa ser maior que zero e menor que o total.", parent=self)
            return
        antes = list(self.itens)
        brutos = [arredondar(preco_linha(p, e, self.precos_tabela) * q, 2) - d for p, q, d, e in antes]
        for i, ((_p, _q, d, _e), parte) in enumerate(zip(antes, repartir_desconto(brutos, desconto))):
            if not self.aplicar_edicao(i, "desconto", f"R$ {d + parte:.2f}".replace(".", ",")):
                self.itens = antes  # algum item não aceitou (desconto máximo): volta tudo como estava
                self._redesenhar()
                return
        self._redesenhar()

    def aplicar_precos_atuais(self):
        """Venda guardada há tempo: troca os produtos pelos dados de hoje (preço e promoção)."""
        if not self._so_na_nova():
            return
        atuais = {p["id"]: p for p in self.app.api.produtos() if p.get("ativo", 1)}
        self.itens = [(atuais.get(p["id"], p), q, d, e) for p, q, d, e in self.itens]
        self.produtos = list(atuais.values()) or self.produtos
        self._redesenhar()

    def fechar(self):
        """Fecha a tela de vendas; se há itens ainda não guardados, pergunta: deixar pendente, descartar ou voltar."""
        if self.pode_sair() and self.winfo_exists():
            self.destroy()

    def _vendedor_id(self) -> int | None:
        i = self.cb_vendedor.current()
        return self.vendedores[i]["id"] if i >= 0 else None

    def _montar_cartoes(self, rodape):
        """Totais em cartões (Subtotal, Desconto, TOTAL em destaque, Recebimentos, Resto, Troco, Devolvido)."""
        cartoes = ttk.Frame(rodape, style="Plano.TFrame")
        cartoes.grid(row=0, column=0, columnspan=2, sticky="w")
        self.cartoes = {}
        for n, (chave, titulo) in enumerate((("subtotal", "Subtotal"), ("desconto", "Desconto"), ("total", "TOTAL"),
                                             ("pagamentos", "Pagamentos"), ("resto", "Resto"), ("troco", "Troco"),
                                             ("devolvido", "Total devolvido"))):
            destaque = chave == "total"
            fundo = COR["acento_escuro"] if destaque else COR["fundo"]
            texto = "white" if destaque else COR["texto"]
            c = tk.Frame(cartoes, background=fundo, padx=10, pady=3, highlightthickness=0 if destaque else 1,
                         highlightbackground=COR["borda"])
            c.grid(row=0, column=n, padx=(0, 6), sticky="ns")
            tk.Label(c, text=titulo, background=fundo, foreground="white" if destaque else COR["suave"],
                     font=(self.fonte, 8)).pack(anchor="w")
            self.cartoes[chave] = tk.Label(c, text="R$ 0,00", background=fundo, foreground=texto,
                                           font=(self.fonte, 15 if destaque else 10, "bold"))
            self.cartoes[chave].pack(anchor="e")
        for w in (self.cartoes["devolvido"], self.cartoes["devolvido"].master):  # clique: detalhes das devoluções
            w.bind("<Button-1>", lambda _e: self.devolucoes_da_venda() if (self.vendo or {}).get("devolucoes") else None)
        self.rotulo_total = self.cartoes["total"]

    def _cartoes(self, subtotal: float, desconto: float, total: float, pagamentos: float = 0, troco: float = 0,
                 devolvido: float = 0, resto: float = 0) -> None:
        for chave, valor in (("subtotal", subtotal), ("desconto", desconto), ("total", total), ("pagamentos", pagamentos),
                             ("resto", resto), ("troco", troco), ("devolvido", devolvido)):
            if self.cartoes:
                self.cartoes[chave].config(text=brl(valor))
        if self.cartoes:  # houve devolução: cartão em vermelho e clicável (abre os detalhes)
            self.cartoes["devolvido"].config(foreground=COR["vermelho"] if devolvido else COR["texto"],
                                             cursor="hand2" if devolvido else "")
        if not self.cartoes:
            self.rotulo_total.config(text=f"Total: {brl(total)}")
        self._status()

    def _status(self) -> None:
        """Barra de status: operador, caixa deste computador e o registro aberto."""
        if not hasattr(self, "rotulo_status"):
            return
        registro = f"Venda nº {_numero(self.vendo)}" if self.vendo else "Venda nova"
        self.rotulo_status.config(text=f"Operador: {self.app.usuario}   ·   {self._texto_caixa}   ·   {registro}"
                                       f"   ·   {self.rotulo_qtd.cget('text')}")

    def _situacao(self, situacao: str) -> None:
        """Caixinha Situação: vermelha enquanto aberta ou se desfeita, verde quando concluída (como no original)."""
        cor = {"concluída": COR["acento_escuro"], "orçamento": COR["azul"],
               "não concluída": COR["roxo"], "convertido": COR["cinza"]}.get(situacao, COR["vermelho"])
        if self.situacao_colorida:
            self.rotulo_situacao.config(text=situacao.upper(), background=cor)
        else:
            self.rotulo_situacao.config(text=situacao.upper(), foreground=cor)

    def _numero_proximo(self):
        """Mostra já o número que a venda vai receber (o servidor nunca repete nem reaproveita números)."""
        try:
            n = self.app.api.proximo_numero_venda()
        except ErroApi:
            n = None
        self.rotulo_codigo.config(text=str(n) if n else "—", width=6)

    def _etiqueta_balanca(self, texto: str) -> bool:
        """Etiqueta de balança (13 dígitos começando com 2): acha o produto e lança peso ou valor como quantidade."""
        from opensac_core.balanca import ler_etiqueta
        lida = ler_etiqueta(texto, (self.app.configs or {}).get("balanca_formato", "desligado"))
        if lida is None or any(p.get("codigo_barras") == texto for p in self.produtos):  # código interno da loja também começa com 2
            return False
        codigo, tipo, numero = lida
        produto = next((p for p in self.produtos if str(p["codigo"]).lstrip("0") == codigo), None)
        if produto is None:
            messagebox.showinfo("Venda", f"Etiqueta de balança: não achei o produto de código {codigo}.", parent=self)
            return True
        preco = preco_linha(produto, None, self.precos_tabela)
        qtd = numero if tipo == "peso" else (round(numero / preco, 3) if preco else 0)
        if qtd <= 0:
            return True
        self.campo_produto.escolhido = produto
        self._preparar_embalagens(produto)
        self.var_qtd.set(f"{num_txt(qtd)}".replace(".", ","))
        self.adicionar()
        self.var_qtd.set("1")
        return True

    def adicionar(self) -> bool:
        if not self._so_na_nova() or self._sem_vendedor():
            return False
        produto = self.campo_produto.escolhido
        if produto is None:
            messagebox.showinfo("Venda", "Escolha um produto na lista de sugestões.")
            return False
        try:
            qtd = para_numero(self.var_qtd.get())
            if qtd <= 0:
                raise ValueError
        except ValueError:
            messagebox.showinfo("Venda", "Quantidade inválida.")
            return False
        embalagem = self._embalagem(produto)
        bruto = arredondar(preco_linha(produto, embalagem, self.precos_tabela) * qtd, 2)
        try:
            desconto = desconto_do_item(self.var_desc.get(), bruto)
            if desconto < 0 or desconto > bruto:
                raise ValueError
        except ValueError:
            messagebox.showinfo("Venda", f"Desconto inválido: use reais (ex.: 2,50) ou percentual (ex.: 10%), "
                                f"até {brl(bruto)}.")
            return False
        self.itens.append((produto, qtd, desconto, embalagem))
        self._redesenhar()
        if (opcao(self.pref + "_aviso_minimo", self.cfg_local) and produto.get("estoque_minimo", 0) > 0
                and not produto.get("servico") and produto["estoque"] <= produto["estoque_minimo"]):
            messagebox.showwarning("Estoque baixo", f"{produto['descricao']}: estoque {num_txt(produto['estoque'])}, "
                                   f"mínimo {num_txt(produto['estoque_minimo'])}.")
        self.campo_produto.limpar()  # pronto para o próximo item
        self._preparar_embalagens(None)
        self.var_qtd.set("1")
        self.var_desc.set("")
        self.campo_produto.focar()
        return True

    EDITAVEIS = [("#1", "codigo"), ("#3", "unidade"), ("#4", "quantidade"), ("#7", "desconto")]

    def _editar_clique(self, evento):
        """Duplo clique, como no original: num item abre a ficha daquele produto; em área vazia abre o cadastro
        de produtos. Para mudar quantidade, unidade ou desconto na própria lista: Enter (ou F-teclas do F1)."""
        if self.arvore.identify_region(evento.x, evento.y) in ("heading", "separator"):
            return None  # duplo clique no título da coluna não é num produto
        linha = self.arvore.identify_row(evento.y)
        if linha == "nova":
            return self.campo_produto.focar()
        if linha:
            self.arvore.selection_set(linha)
        return self.abrir_produto(linha or None)

    def abrir_produto(self, linha: str | None = None):
        from opensac_terminal.telas.registro import JanelaRegistro
        # pelo código (a lista pode ter sido reordenada)
        return JanelaRegistro(self.app, "produtos", abrir_em=(str(self.arvore.set(linha, "codigo")), "codigo") if linha else None)

    def _pode_editar(self) -> bool:
        return self.vendo is None

    def _foco_digitacao(self):
        self.arvore.selection_remove(self.arvore.selection())
        self.campo_produto.focar()

    def _subir_para_itens(self):
        """↑ no campo de produto (sem lista aberta): vai para o último item da lista."""
        linhas = self._linhas_itens()
        if not linhas:
            return
        self.arvore.focus_set()
        self.arvore.selection_set(linhas[-1])
        self.arvore.focus(linhas[-1])
        self.arvore.see(linhas[-1])

    def _descer_para_nova(self):
        """Seta para baixo na última linha de item: vai para a linha de digitação."""
        sel = self.arvore.selection()
        filhos = self.arvore.get_children()
        if sel and len(filhos) > 1 and filhos[-1] == "nova" and sel[0] == filhos[-2]:
            self.arvore.selection_remove(sel)
            self.campo_produto.focar()
            return "break"
        return None

    def _marcar_selecao(self):
        """O ✕ só aparece com uma linha escolhida (e só na venda em andamento)."""
        if "nova" in self.arvore.selection():  # a linha de digitação não é um item
            self.arvore.selection_remove("nova")
            self.campo_produto.focar()
            return
        if self.arvore.selection() and self.vendo is None:
            self.botao_remover.place(relx=1.0, x=-14, y=6, anchor="ne")
        else:
            self.botao_remover.place_forget()

    def remover(self):
        sel = self.arvore.selection()
        if sel and self._so_na_nova():
            del self.itens[self.arvore.index(sel[0])]
            self._redesenhar()
            self._marcar_selecao()

    def a_pagar(self) -> float:
        return round(self.total() + sum(self.acrescimos.values()), 2)

    def total(self) -> float:
        return arredondar(sum(arredondar(preco_linha(p, e, self.precos_tabela) * q, 2) - d for p, q, d, e in self.itens), 2)

    def _comissao_visivel(self, tem: bool) -> None:
        """Coluna Comissão só aparece se algum item tiver comissão (sem comissão ela só ocupa espaço)."""
        if "x_comissao" not in self.arvore["columns"]:
            return
        todas = list(self.arvore["columns"])
        mostradas = [c for c in self.arvore._colunas() if c != "x_comissao"]
        if tem:
            mostradas = [c for c in todas if c in mostradas or c == "x_comissao"]
        self.arvore.configure(displaycolumns=mostradas)

    def _redesenhar(self):
        self.agendar_rascunho()
        self.arvore.delete(*self.arvore.get_children())
        for produto, qtd, desconto, embalagem in self.itens:
            preco = preco_linha(produto, embalagem, self.precos_tabela)
            linha = {**produto, "_unit_desconto": (arredondar(preco * qtd, 2) - desconto) / qtd} if self.colunas_extras else produto
            self.arvore.insert("", "end", values=(
                produto["codigo"], produto["descricao"], embalagem or self._unidade(produto), f"{num_txt(qtd)}", "",
                brl_preco(preco), mostrar_desconto(desconto, arredondar(preco * qtd, 2)), brl(arredondar(preco * qtd, 2) - desconto),
                *(valor_coluna(linha, c[0], brl) for c in self.colunas_extras)))
        self._comissao_visivel(any((p.get("fiscal") or {}).get("comissao", p.get("comissao")) for p, *_r in self.itens))
        if not self.painel_adicionar and self.vendo is None:  # linha vazia onde se digita o próximo produto
            self.arvore.insert("", "end", iid="nova", values=("",) * len(self.arvore["columns"]))
            self.arvore.see("nova")
        if not self.painel_adicionar:
            self.after_idle(self._posicionar_linha)
        descontos = round(sum(d for _p, _q, d, _e in self.itens), 2)
        frete = sum(self.acrescimos.values())
        self.rotulo_qtd.config(text=f"{len(self.itens)} {'item' if len(self.itens) == 1 else 'itens'}"
                               + (f" · frete e despesas {brl(frete)}" if frete else ""))
        self._cartoes(round(self.total() + descontos, 2), descontos, self.a_pagar())
        self._estados_barra()

    def _vendaveis(self) -> list[dict]:
        """Produtos da busca; com “Localizar somente produtos com estoque” ficam de fora os zerados."""
        if opcao(self.pref + "_so_com_estoque", self.cfg_local):
            return [p for p in self.produtos if p.get("servico") or (p.get("estoque") or 0) > 0]
        return self.produtos

    def localizar_pessoa(self, papel: str):
        """Botão … do vendedor/cliente: abre o Localizar com filtros (começa com, igual a, termina com…)."""
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        return JanelaLocalizarPessoa(self.app, papel, lambda p: self.escolher_pessoa(papel, p))

    def escolher_pessoa(self, papel: str, pessoa: dict) -> bool:
        combo, lista = (self.cb_vendedor, self.vendedores) if papel == "vendedor" else (self.cb_cliente, self.clientes)
        deslocamento = 0 if papel == "vendedor" else 1  # a lista de clientes começa com "Consumidor final"
        i = next((n for n, x in enumerate(lista) if x["id"] == pessoa["id"]), None)
        if i is None:
            messagebox.showinfo("Localizar", f"{pessoa['nome']} não está ativo para venda. Confira o cadastro.", parent=self)
            return False
        combo.current(i + deslocamento)
        if papel == "cliente":
            self._cliente_mudou()
        self.campo_produto.focar()
        return True

    def _cliente_escolhido(self):
        i = self.cb_cliente.current()
        return self.clientes[i - 1] if i > 0 else None

    CAMPOS_CLIENTE = (("nome_usual", "Nome usual", 0, 0, 3), ("telefone", "Telefone", 0, 3, 1),
                      ("logradouro", "Logradouro", 2, 0, 2), ("numero", "Número", 2, 2, 1), ("complemento", "Complemento", 2, 3, 1),
                      ("bairro", "Bairro", 4, 0, 1), ("localidade", "Localidade", 4, 1, 1), ("uf", "Unidade federativa", 4, 2, 1),
                      ("pais", "País", 4, 3, 1))

    def _aba_cliente(self):
        """Aba Cliente: endereço e telefone do cliente escolhido, só para ver (como no original)."""
        aba = ttk.Frame(self.abas_itens, style="Plano.TFrame", padding=(4, 6))
        self.abas_itens.add(aba, text="Cliente")
        for c in range(4):
            aba.columnconfigure(c, weight=1, uniform="cli")
        self.campos_cliente = {}
        for campo, rotulo, lin, col, span in self.CAMPOS_CLIENTE:
            ttk.Label(aba, text=rotulo, style="CardSuave.TLabel").grid(row=lin, column=col, columnspan=span, sticky="w",
                                                                         padx=(0 if col == 0 else 8, 0), pady=(4 if lin else 0, 0))
            caixa = ttk.Label(aba, text="", style="Caixa.TLabel", anchor="w")
            caixa.grid(row=lin + 1, column=col, columnspan=span, sticky="ew", padx=(0 if col == 0 else 8, 0))
            self.campos_cliente[campo] = caixa

    def _mostrar_cliente(self, cliente: dict | None):
        cliente = cliente or {}
        for campo, caixa in self.campos_cliente.items():
            valor = cliente.get(campo) or (cliente.get("celular") if campo == "telefone" else "")
            caixa.config(text=valor or "")

    def _cliente_mudou(self):
        cliente = self._cliente_escolhido()
        self._mostrar_cliente(cliente)
        ids = [v["id"] for v in self.vendedores]
        if cliente and cliente.get("vendedor_vinculado") in ids:  # como no original: o vendedor do cliente já vem
            self.cb_vendedor.current(ids.index(cliente["vendedor_vinculado"]))
        self._avisos()

    def _avisos(self):
        """Mostra o aviso do cliente e produtos no estoque mínimo, como o original faz ao selecionar."""
        cliente = self._cliente_escolhido()
        try:
            avisos = self.app.api.avisos_venda(cliente["id"] if cliente else None, [p["id"] for p, _q, _d, _e in self.itens])
        except ErroApi:
            return
        if avisos:
            messagebox.showwarning("Atenção", "\n".join(avisos))

    def _escolher_pagamento(self, cliente) -> dict | None:
        try:
            config = self.app.api.configuracoes()
        except ErroApi:
            config = {}
        from opensac_terminal.telas.pagamento_original import janela_pagamento
        j = janela_pagamento(self.app, self.a_pagar(), cliente, config, "crediario" if cliente else "dinheiro")
        j.transient(self)
        self.wait_window(j)
        return j.resultado

    def finalizar(self) -> bool:
        if not self._so_na_nova():
            return False
        if self.concluida:
            messagebox.showinfo("Venda", f"Esta venda já foi concluída (nº {numero_visivel(self.concluida)}).")
            return False
        if not self.terminar_edicao() or not lancar_digitado(self, self.campo_produto, "Venda"):
            return False
        if not self.itens:
            messagebox.showinfo("Venda", "Adicione ao menos um item.")
            return False
        if self._sem_vendedor():
            return False
        cliente = self._cliente_escolhido()
        if not self.orcamento:
            if not confirmar_precos(self, self.itens, self.precos_tabela) or not confirmar_estoque_minimo(self, self.itens):
                return False
            aviso_do_cliente(self, cliente)
        caixa_id = None
        if not self.orcamento:
            from opensac_terminal.telas.caixa import garantir_caixa
            pode, caixa_id = garantir_caixa(self.app, self)
            if not pode:
                return False
        pagamento = {} if self.orcamento else self._escolher_pagamento(cliente)
        if pagamento is None:
            return False
        if pagamento.get("pendente"):  # pagou menos e não quis outra forma: fica pendente e abre a próxima
            return self.ficar_pendente(pagamento)
        if pagamento.get("cliente") and cliente is None:  # crediário com cliente escolhido na janela do parcelamento
            cliente = pagamento["cliente"]
            if cliente["id"] in {c["id"] for c in self.clientes}:
                self.escolher_pessoa("cliente", cliente)
        pedido = dict(parcelas=pagamento.get("parcelas", 1), orcamento=self.orcamento, chave=self.chave,
                      vendedor_id=self._vendedor_id(), observacoes=self.var_obs.get().strip(),
                      forma=pagamento.get("forma"), recebido=pagamento.get("recebido"), taxa_pct=pagamento.get("taxa_pct", 0),
                      origem_id=self.origem, tabela_id=self.tabela["id"] if self.tabela else None,
                      bandeira_id=pagamento.get("bandeira_id"), pagamentos=pagamento.get("pagamentos"), caixa_id=caixa_id,
                      cartao=pagamento.get("cartao"), plano=pagamento.get("plano"), juro=pagamento.get("juro"),
                      precos_de=self.precos_de, extras=self.extras, acrescimos=self.acrescimos or None)
        itens = [(p["id"], q, d, e, p.get("preco_manual"), p.get("fiscal")) for p, q, d, e in self.itens]
        if isinstance(self.rotulo_data, ttk.Entry):
            try:
                pedido["data"] = JanelaLocalizarVenda._data_iso(self.var_data.get())
            except ValueError:
                messagebox.showinfo("Venda", "Data da venda inválida (use DD/MM/AAAA).", parent=self)
                return False
        if (not self.orcamento and pagamento.get("forma") in ("cheque", "cheque_pre")
                and self._pode("venda_dados_cheque")):  # Configurações gerais > Vendas: vai para Cheques recebidos
            from opensac_terminal.telas.contas import DialogoChequeVenda
            parc = pagamento.get("parcelas", 1) if pagamento.get("forma") == "cheque_pre" else 1
            cheque = DialogoChequeVenda(self, cliente["nome"] if cliente else "", parc).esperar()
            if cheque is None:
                return False
            pedido["cheque"] = cheque
        try:
            try:
                resp = self.app.api.vender(cliente["id"] if cliente else None, itens, **pedido)
            except ErroApi as e:
                # gerente/admin podem liberar a venda acima do limite de crédito, como no original
                if ("limite de crédito" in str(e) or "crédito de " in str(e)) and _pode_liberar(self.app) and messagebox.askyesno(
                        "Limite de crédito", f"{e}\n\nLiberar esta venda mesmo assim?"):
                    resp = self.app.api.vender(cliente["id"] if cliente else None, itens, liberar_credito=True, **pedido)
                else:
                    raise
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Venda", f"Não foi possível registrar: {e}")
            return False
        self.concluida = resp["id"]
        self.descartar_rascunho()
        produto_ids = [p["id"] for p, *_r in self.itens]
        self.destroy()
        if resp.get("aviso"):  # Tecnobyte desligado: a venda espera por ele
            messagebox.showinfo("Venda", resp["aviso"], parent=self.app)
        self.app.venda_concluida(resp, self.orcamento, pedido["vendedor_id"], produto_ids)
        return True

    def escolher_tabela(self):
        """F7: escolhe a tabela de preço (atacado, convênio…); os itens já lançados são repreçados."""
        if not self._so_na_nova():
            return None
        try:
            tabelas = self.app.api.tabelas_preco(so_ativas=True)
        except ErroApi as e:
            messagebox.showerror("Tabela de preço", str(e), parent=self)
            return None
        j = Janela(self.app, "Tabela de preço", "320x300")
        j.transient(self)
        j.ATALHOS_TELA = [("Enter", "Escolher"), ("Esc", "Cancelar")]
        lista = tk.Listbox(j, activestyle="none", exportselection=False, font=(self.fonte, 11), selectbackground=COR["verde_logo"],
                           selectforeground="white", relief="flat", highlightthickness=1)
        nomes = ["— preço normal —"] + [f"{t['nome']}  ({t['ajuste_pct']:+g}%)" for t in tabelas]
        for n in nomes:
            lista.insert("end", n)
        atual = next((i for i, t in enumerate(tabelas, 1) if self.tabela and t["id"] == self.tabela["id"]), 0)
        lista.selection_set(atual)
        lista.pack(fill="both", expand=True, padx=12, pady=12)
        lista.focus_set()

        def aplicar(_e=None):
            sel = lista.curselection()
            if sel:
                self.usar_tabela(tabelas[sel[0] - 1] if sel[0] else None)
            j.destroy()
        lista.bind("<Return>", aplicar)
        lista.bind("<Double-1>", aplicar)
        j.bind("<Escape>", lambda _e: j.destroy())
        return j

    def usar_tabela(self, tabela: dict | None) -> bool:
        if tabela is None:
            self.tabela = self.precos_tabela = None
        else:
            try:
                dados = self.app.api.tabela_preco(tabela["id"])
            except ErroApi as e:
                messagebox.showerror("Tabela de preço", str(e), parent=self)
                return False
            self.tabela = tabela
            self.precos_tabela = {p["produto_id"]: p["preco"] for p in dados["produtos"]}
        self.rotulo_tabela.config(text=(tabela["nome"] if tabela else "PADRÃO").upper())
        self._redesenhar()
        return True

    def pendentes(self):
        """F4: as mesmas vendas pendentes que aparecem ao abrir "Vendas"; escolher uma continua nela."""
        if not self._so_na_nova():
            return
        try:
            lista = [v for v in self.app.api.vendas(abertas=True) if v["situacao"] == "não concluída"]
        except ErroApi as e:
            messagebox.showerror("Vendas pendentes", str(e), parent=self)
            return
        if not lista:
            messagebox.showinfo("Vendas pendentes", "Não há vendas pendentes.", parent=self)
            return
        sel = JanelaPendentes(self.app, lista)
        self.app.wait_window(sel)
        if sel.escolha:
            self.retomar(sel.escolha)

    def importadas(self):
        """Consultas > Vendas importadas: pedidos do vendedor externo ainda não concluídos; escolher um abre para concluir."""
        if not self._so_na_nova():
            return
        try:
            lista = [v for v in self.app.api.vendas_importadas()
                     if v["pendente"] and not v["convertido_em"] and not v["estornada"]]
        except ErroApi as e:
            messagebox.showerror("Vendas importadas", str(e), parent=self)
            return
        if not lista:
            messagebox.showinfo("Vendas importadas", "Não há vendas importadas para concluir.\n"
                                "Todas (também as já concluídas): Ferramentas > OpenSAC Portátil.", parent=self)
            return
        sel = JanelaPendentes(self.app, lista)
        self.app.wait_window(sel)
        if sel.escolha:
            self.retomar(sel.escolha)

    def em_aberto(self):
        if self._so_na_nova():
            return JanelaEmAberto(self)

    def retomar(self, venda_id: int) -> bool:
        """Carrega um orçamento/venda não concluída na tela; ao finalizar ele vira venda (com os preços combinados)."""
        if not self.resolver_itens():
            return False
        try:
            v = self.app.api.venda(venda_id)
        except ErroApi as e:
            messagebox.showerror("Abrir", str(e), parent=self)
            return False
        self._carregar_na_nova(v, origem=None if self.orcamento else venda_id, aviso=f"Continuando o nº {_numero(v)}")
        self._continuando = venda_id if v["situacao"] == "não concluída" else None
        if not self.orcamento:
            self.origem = importar_orcamento(self, v, self.itens)
        self._guardada = self._foto() if self._continuando else None
        return True

    def _carregar_na_nova(self, v: dict, origem: int | None, aviso: str) -> bool:
        """Põe na venda em andamento os itens (com o preço de lá), cliente, vendedor e observação de `v`."""
        por_id = {p["id"]: p for p in self.produtos}
        faltam = [i["descricao"] for i in v["itens"] if i["produto_id"] not in por_id]
        if faltam:
            messagebox.showwarning("Abrir", "Produto(s) inativo(s) ou removido(s), ficaram de fora: " + ", ".join(faltam), parent=self)
        self.itens = itens_guardados(v, self.produtos, self.precos_tabela)
        self.precos_de, self._continuando, self._guardada = v["id"], None, None
        self.origem = origem
        self.extras, self.acrescimos = None, acrescimos_de(v)
        ids = [c["id"] for c in self.clientes]
        self.cb_cliente.current(ids.index(v["cliente_id"]) + 1 if v["cliente_id"] in ids else 0)
        self._mostrar_cliente(self._cliente_escolhido())
        ids_v = [x["id"] for x in self.vendedores]
        self.cb_vendedor.set("") if v["vendedor_id"] not in ids_v else self.cb_vendedor.current(ids_v.index(v["vendedor_id"]))
        self.var_obs.set(v["observacoes"] or "")
        self.chave = uuid.uuid4().hex
        self._redesenhar()
        self.rotulo_troco.config(text=aviso, foreground=COR["acento_escuro"])
        return True

    def ficar_pendente(self, pagamento: dict) -> bool:
        """Pagamento menor que o total e “Não” para outra forma: como no original, a venda fica pendente (não
        concluída) com o que foi informado anotado nas observações, e já abre a próxima venda."""
        partes = pagamento.get("partes") or []
        nota = ("Pendente: informado " + " + ".join(f"{p['rotulo']} {brl(p['valor'])}" for p in partes)
                + f"; resto {brl(pagamento.get('resto', 0))}")
        vendedor = self._vendedor_id()
        if not self.guardar(obs_extra=nota, aviso=False):
            return False
        messagebox.showinfo("Venda pendente", f"A venda ficou pendente (nº {numero_visivel(self.concluida)}).\n{nota}.\n\n"
                            "Para concluir depois: 📋 Em aberto (F4). O valor informado não entrou no caixa.", parent=self.app)
        JanelaVenda(self.app, self.orcamento, vendedor_id=vendedor)
        return True

    def guardar(self, obs_extra: str = "", aviso: bool = True) -> bool:
        """Grava a venda como não concluída (sem estoque nem contas) para terminar depois, e fecha a tela."""
        resp = self.gravar_pendente(obs_extra)
        if resp is None:
            return False
        self.concluida = resp["id"]
        if aviso:
            messagebox.showinfo("Guardar", f"Guardada com o nº {_numero(resp)}. Reabra em “📋 Em aberto”.", parent=self)
        self.destroy()
        return True

    def gravar_pendente(self, obs_extra: str = "") -> dict | None:
        if not self._so_na_nova() or not self.terminar_edicao() or not lancar_digitado(self, self.campo_produto, "Guardar"):
            return None
        if not self.itens:
            messagebox.showinfo("Guardar", "Adicione ao menos um item.", parent=self)
            return None
        cliente = self._cliente_escolhido()
        try:
            resp = self.app.api.vender(
                cliente["id"] if cliente else None,
                [(p["id"], q, d, e, p.get("preco_manual"), p.get("fiscal")) for p, q, d, e in self.itens], orcamento=True,
                pendente=not self.orcamento, vendedor_id=self._vendedor_id(),
                origem_id=None if self.orcamento else self._continuando,  # guardar de novo a mesma venda: mantém o número
                observacoes=" · ".join(x for x in (self.var_obs.get().strip(), obs_extra) if x), chave=self.chave,
                tabela_id=self.tabela["id"] if self.tabela else None, precos_de=self.precos_de, extras=self.extras,
                acrescimos=self.acrescimos or None)
        except ErroApi as e:
            messagebox.showerror("Guardar", str(e), parent=self)
            return None
        return self._ficou_guardada(resp)

    def novo_cliente(self):
        """F3: cadastra um cliente sem sair da venda e já o seleciona."""
        if not self._so_na_nova():
            return
        antes = {c["id"] for c in self.clientes}
        j = JanelaPessoas(self.app, "Clientes")
        j.transient(self)
        j.novo("cliente")
        if j.winfo_exists():
            self.wait_window(j)
        try:
            self.clientes = [c for c in self.app.api.clientes() if c.get("ativo", 1)]
        except ErroApi:
            return
        self.cb_cliente.config(values=["Consumidor final"] + [f"{c['id']} · {c['nome']}" for c in self.clientes])
        novos = [i for i, c in enumerate(self.clientes, start=1) if c["id"] not in antes]
        if novos:
            self.cb_cliente.current(novos[-1])
            self._cliente_mudou()

    # ---------- vendas já feitas: navegar, localizar, estornar ----------

    def navegar(self, direcao: str) -> int | None:
        atual = self.vendo["id"] if self.vendo else None
        if atual is None and direcao == "anterior":
            direcao = "ultima"  # da venda nova, "anterior" é a última feita
        try:
            venda_id = self.app.api.navegar_venda(atual, direcao)
        except ErroApi as e:
            messagebox.showerror("Venda", str(e), parent=self)
            return None
        if venda_id is None:
            if direcao == "proxima" and self.vendo:
                self.nova()  # depois da última vem a venda em andamento
            return None
        self.mostrar_venda(venda_id)
        return venda_id

    def localizar(self):
        return JanelaLocalizarVenda(self)

    def mostrar_venda(self, venda_id: int) -> bool:
        """Mostra uma venda já feita nos mesmos campos (só leitura)."""
        try:
            v = self.app.api.venda(venda_id)
        except ErroApi as e:
            messagebox.showerror("Venda", str(e), parent=self)
            return False
        self.vendo = v
        self.title(f"Venda {_numero(v)} ({v['situacao']})" + (f" · feita às {v['hora']}" if v.get("hora") else ""))
        self.rotulo_codigo.config(text=_numero(v), width=max(6, len(_numero(v))))
        self._situacao(v["situacao"])
        dia = v["data"].split("-")
        self.var_data.set("/".join(reversed(dia)) if len(dia) == 3 else v["data"])
        self.cb_vendedor.set(f"{v['vendedor_id']} · {v['vendedor']}" if v["vendedor_id"] else "")
        cliente = v["cliente"]
        self.cb_cliente.set(f"{v['cliente_id']} · {cliente['nome']}" if cliente else "Consumidor final")
        self._mostrar_cliente(cliente)
        self.var_obs.set(v["observacoes"] or "")
        self.arvore.delete(*self.arvore.get_children())
        marcar = opcao("vis_devolvidos", self.cfg_local)
        for i in v["itens"]:
            voltou = i.get("devolvida") or 0
            descricao = i["descricao"] + (f"  (devolvido {num_txt(voltou)})" if voltou and marcar else "")
            self.arvore.insert("", "end", values=(i["codigo"], descricao, i["unidade"] or "UN", f"{num_txt(i['quantidade'])}",
                                                  f"{num_txt(voltou)}" if voltou else "", brl_preco(i["preco"]), mostrar_desconto(i["desconto"], i["total"] + (i["desconto"] or 0)), brl(i["total"])),
                               tags=("devolvido",) if voltou and marcar else ())
        self._comissao_visivel(any(i.get("comissao") for i in v["itens"]))
        self.rotulo_qtd.config(text=f"{len(v['itens'])} {'item' if len(v['itens']) == 1 else 'itens'}")
        extra = [f"Pagamento: {v['forma']}"] if v["forma"] else []
        if len(v["parcelas"]) > 1:
            extra[-1:] = [f"{extra[-1]} em {len(v['parcelas'])}×"] if extra else []
        if v.get("taxa"):
            extra.append(f"taxa {brl(v['taxa'])}")
        if v["troco"]:
            extra.append(f"recebido {brl(v['recebido'])} · troco {brl(v['troco'])}")
        acrescimo = round(sum(v.get(c) or 0 for c in ("frete", "seguro", "despesas")), 2)
        if acrescimo:
            extra.append(f"Frete/seguro/despesas: {brl(acrescimo)}")
        if v["devolvido"]:
            extra.append(f"Devolvido: {brl(v['devolvido'])}")
        self.rotulo_troco.config(text=" · ".join(extra), foreground=COR["texto"])
        descontos = round(sum(i["desconto"] or 0 for i in v["itens"]), 2)
        pagos = v.get("pagamentos") or []
        concluida = v["situacao"] == "concluída"
        pago = round(sum(p.get("recebido") or p["valor"] for p in pagos), 2) if pagos else \
            (v.get("recebido") or (v["total"] if concluida else 0))  # pendente/orçamento: nada recebido ainda
        resto = max(round(v["total"] - pago + (v["troco"] or 0), 2), 0)  # recebido a menos que o total
        self._cartoes(round(v["total"] + descontos, 2), descontos, v["total"], pago, v["troco"] or 0, v["devolvido"] or 0,
                      resto)
        self._modo_consulta(True, estornavel=v["situacao"] == "concluída")
        if not self.painel_adicionar:
            self._posicionar_linha()
        return True

    def nova(self):
        """Volta para a venda em andamento (os itens já lançados continuam lá)."""
        if self.vendo is None:
            return
        self.vendo = None
        self.title("Orçamento" if self.orcamento else "Vendas")
        self.var_data.set(date.today().strftime("%d/%m/%Y"))
        self._situacao("aberta")
        self._vendedor_padrao()
        self.cb_cliente.current(0)
        self._numero_proximo()
        self._mostrar_cliente(None)
        self.var_obs.set("")
        self.rotulo_troco.config(text="")
        self._modo_consulta(False)
        self._redesenhar()
        self.campo_produto.focar()

    def _modo_consulta(self, consulta: bool, estornavel: bool = False):
        estado = ["disabled"] if consulta else ["!disabled"]
        for w in (self.cb_vendedor, self.cb_cliente, self.botao_finalizar, self.botao_loc_vendedor, self.botao_loc_cliente,
                  self.campo_produto.entrada, self.entrada_qtd, self.entrada_desc):
            w.state(estado)
        self._travar_vendedor()
        # venda concluída: o texto não se digita direto; só pelo "…" / Alt+↓, que grava na hora
        self.entrada_obs.state(["readonly"] if consulta else ["!readonly", "!disabled"])
        if consulta:
            self.botao_remover.place_forget()
            self.cb_emb.state(["disabled"])
        else:
            self._preparar_embalagens(self.campo_produto.escolhido)
        self._estados_barra()

    def abrir_observacoes(self):
        """Janela grande para escrever a observação. Em venda já concluída é o único jeito de mudá-la (grava ao confirmar)."""
        concluida = self.vendo is not None
        texto = _dialogo_observacoes(self, self.var_obs.get(), concluida)
        if texto is None:
            return
        texto = " / ".join(x.strip() for x in texto.splitlines() if x.strip())  # no campo, numa linha só
        if concluida:
            try:
                self.app.api.observacoes_da_venda(self.vendo["id"], texto)
            except ErroApi as e:
                messagebox.showerror("Observações", str(e), parent=self)
                return
            self.vendo["observacoes"] = texto
        self.var_obs.set(texto)

    def lucro_desta_venda(self):
        """Lucro bruto e comissão do vendedor nesta venda (ou orçamento), item por item."""
        if not self.vendo:
            messagebox.showinfo("Lucro bruto", "Abra uma venda já feita (ou um orçamento) para ver o lucro.", parent=self)
            return None
        from opensac_terminal.telas.relatorios import JanelaRelatorioDaVenda
        return JanelaRelatorioDaVenda(self.app, "lucro_venda", self.vendo["id"])

    def imprimir(self, papel: str | None = None):
        """🖨 abre um menu: impressora padrão (bobina ou folha, conforme as configurações), um papel escolhido ou PDF."""
        if not self.vendo:
            messagebox.showinfo("Imprimir", "Conclua a venda (F2) ou abra uma já feita para imprimir.", parent=self)
            return
        venda = self.vendo["id"]
        if papel is not None:
            return self.app.imprimir_venda(venda, papel, self.pref)
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Imprimir pedido (impressora padrão)", command=lambda: self.app.imprimir_venda(venda, "", self.pref))
        for chave, nome in (("a4", "folha A4"), ("meia", "papel razão (meia folha)"), ("bobina80", "bobina 80 mm"), ("bobina58", "bobina 58 mm")):
            menu.add_command(label=f"Imprimir pedido em {nome}", command=lambda c=chave: self.app.imprimir_venda(venda, c, self.pref))
        menu.add_separator()
        for rotulo, papel in (("Ver pedido (folha)      F5", "a4"), ("Ver pedido em papel razão      Ctrl+F5", "meia"),
                              ("Ver pedido em bobina      Shift+F5", "bobina80")):
            menu.add_command(label=rotulo, command=lambda c=papel: self.relatorio_pedido(c))
        menu.add_command(label="Ver pedido sem os valores (não financeiro)", command=lambda: self.relatorio_pedido("a4", sem_valores=True))
        menu.add_command(label="Ver pedido em HTML      Shift+Ctrl+F5", command=self.relatorio_html)
        menu.add_command(label="Salvar pedido em PDF…", command=self.salvar_pdf_como)
        menu.add_command(label="Enviar pedido por e-mail…", command=self.email_pedido)
        menu.add_separator()
        for rotulo, tipo in (("Promissórias", "promissoria"), ("Duplicatas", "duplicata"), ("Carnê", "carne")):
            menu.add_command(label=rotulo, command=lambda t=tipo: self.formulario(t))
        menu.add_command(label="Boletos", command=self.boletos)
        botao = getattr(self, "botoes", {}).get("imprimir")
        x, y = (botao.winfo_rootx(), botao.winfo_rooty() + botao.winfo_height()) if botao else self.winfo_pointerxy()
        menu.tk_popup(x, y)

    def email_pedido(self):
        """Pedido em PDF anexado num e-mail para o cliente da venda."""
        if not self.vendo:
            return None
        v = self.vendo
        arq = self.app.salvar_pdf(v["id"], abrir=False, prefixo=self.pref)
        if not arq:
            return None
        cliente = next((c for c in self.clientes if c["id"] == v.get("cliente_id")), None) if v.get("cliente_id") else None
        para = [(cliente["nome"], cliente["email"])] if cliente and cliente.get("email") else []
        empresa = (getattr(self.app, "prefs", None) or {}).get("empresa_nome", "")
        return self.app.enviar_email(para, f"Pedido nº {_numero(v)}" + (f" — {empresa}" if empresa else ""),
                                     "Olá,\n\nSegue em anexo o seu pedido.\n\nObrigado pela preferência!", [arq])

    def salvar_pdf_como(self):
        from tkinter import filedialog
        if not self.vendo:
            return None
        destino = filedialog.asksaveasfilename(parent=self, title="Salvar pedido em PDF", defaultextension=".pdf",
                                               initialfile=f"pedido-{self.vendo['id']}.pdf", filetypes=[("PDF", "*.pdf")])
        return self.app.salvar_pdf(self.vendo["id"], destino, abrir=True, prefixo=self.pref) if destino else None

    def estornar(self) -> bool:
        """Como no original: a venda concluída é desfeita e volta para a tela, com os mesmos itens, para corrigir.
        A antiga fica cancelada no histórico (estoque e parcelas voltam); ao concluir de novo ela ganha número novo."""
        v = self.vendo
        if v is None or v["situacao"] != "concluída":
            messagebox.showinfo("Estornar", "Abra uma venda concluída (pela navegação ou Localizar) para estornar.",
                                parent=self)
            return False
        if not messagebox.askyesno("Estornar venda", f"Estornar a venda {_numero(v)} para corrigir?\nEla fica cancelada (o estoque "
                                   "volta e as parcelas são excluídas) e os itens voltam para a tela; conclua de novo com F2.",
                                   parent=self):
            return False
        try:
            feito = self.app.api.estornar_venda(v["id"])
        except ErroApi as e:
            messagebox.showerror("Estornar", str(e), parent=self)
            return False
        self._maquininha(feito)
        v = self.app.api.venda(v["id"])
        self.nova()
        return self._carregar_na_nova(v, origem=None, aviso=f"Corrigindo a venda nº {_numero(v)} (estornada): confira e conclua (F2)")
