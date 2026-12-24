"""Compras: entrada de mercadoria (com embalagens), contas a pagar e histórico com estorno."""
import os
import tempfile
import tkinter as tk
import uuid
from datetime import date
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from opensac_core.dinheiro import arredondar
from opensac_terminal.busca import filtrar_produtos
from opensac_terminal.cliente import ErroApi
from opensac_terminal.opcoes_locais import (
    colunas_extras,
    detalhes_produto,
    opcao,
    valor_coluna,
)
from opensac_terminal.telas.base import (
    Grade,
    Janela,
    abrir_arquivo,
    autoajustar,
    avisar_ao_fechar,
    brl,
    brl_custo,
    digitar_em_maiusculas,
    imprimir_arquivo,
    ligar_ficha_produto,
    para_numero,
    quadro,
)
from opensac_terminal.telas.filtro_movimento import FiltroMovimento, MostrarMais
from opensac_terminal.telas.registro import _data_banco, _data_tela
from opensac_terminal.telas.vendas import CampoBusca, RascunhoVenda, lancar_digitado


def _custo_embalagem(produto: dict, embalagem: str | None) -> float:
    """Sugestão de custo: custo do produto, ou do produto × quanto cabe na embalagem."""
    emb = next((e for e in produto.get("embalagens", []) if e["nome"] == embalagem), None)
    return round(produto.get("custo", 0) * (emb["fator"] if emb else 1), 4)


def _num(texto: str) -> float:
    return para_numero(texto) if str(texto).strip() else 0.0


def _rotulo_fornecedor(f: dict) -> str:
    """Código, razão social e o nome usual (fantasia), quando houver e for diferente."""
    usual = (f.get("nome_usual") or "").strip()
    extra = f" ({usual})" if usual and usual.upper() != (f.get("nome") or "").upper() else ""
    return f"{f['id']} · {f['nome']}{extra}"


class JanelaCompra(RascunhoVenda, Janela):
    """Nova compra, com os campos do original: nota, emissão, entrada, conversão, desconto, IPI, ST, ICMS, frete e outros."""
    AJUDA = "compras"
    ATALHOS_TELA = [("F2", "Concluir a compra (formas de pagamento)"), ("Ctrl + S", "Guardar sem concluir"),
                    ("Enter", "Adicionar o item"), ("Tab", "Próximo campo"),
                    ("Ctrl + Delete", "Remover o item selecionado"), ("Duplo clique no item", "Cadastro do produto"),
                    ("F4", "Compras não concluídas (lista de compras)"), ("F6", "Excluir item pelo código de barras"),
                    ("F7", "Transporte: modalidade do frete e transportadora"), ("F9", "Cadastro do fornecedor"), ("Alt + ↓", "Listar todos os produtos")]

    LOCALIZAR = ("localizar_compra",)

    def localizar_compra(self):
        """Ctrl+L: abre as compras realizadas para localizar uma compra."""
        return JanelaCompras(self.app)

    def __init__(self, app, compra: dict | None = None, copia: bool = False):
        super().__init__(app, "Compra", "1120x720")
        self.compra_id = compra["id"] if compra and not copia else None  # compra guardada (não concluída) aberta para terminar
        self.ja_pago = compra.get("pago", 0.0) if compra and not copia else 0.0
        self.transporte: dict | None = compra.get("transporte") if compra and not copia else None  # modalidade do frete
        self.itens: list[dict] = []  # produto, quantidade, preco, embalagem, conversao, desconto, ipi, st, icms
        self.chave = uuid.uuid4().hex
        self.minsize(960, 640)
        try:
            self.fornecedores = [f for f in app.api.fornecedores() if f.get("ativo", 1)]
            self.produtos = [p for p in app.api.produtos() if p.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror("Compra", str(e))
            self.after(0, self.destroy)
            return
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self._cabecalho()
        self._linha_de_item()
        self._grade_itens()
        self._totalizacao()
        self.bind("<F2>", lambda _e: (self.finalizar(), "break")[1])
        self.bind("<Control-s>", lambda _e: (self.guardar(), "break")[1])
        for tecla, acao in (("<F4>", self.localizar_compra), ("<F6>", self.excluir_por_codigo), ("<F9>", self.cadastro_fornecedor),
                            ("<F7>", self.abrir_transporte)):
            self.bind(tecla, lambda _e, a=acao: (a(), "break")[1])
        if compra:
            self._carregar(compra)
        avisar_ao_fechar(self, self._retrato, self.guardar)
        self.ligar_rascunho("compra")  # como no original: o que já foi digitado não se perde se o programa cair
        self.after(100, self.campo_produto.focar)

    RASC_NOME = "compra"

    def _campos_soltos(self) -> dict:
        return {"doc": self.var_doc, "obs": self.var_obs, "data": self.var_data, "emissao": self.var_emissao,
                "frete": self.var_frete, "outros": self.var_outros, "parcelas": self.var_parcelas}

    def _dados_rascunho(self) -> dict:
        i = self.cb_fornecedor.current()
        return {"itens": [{**{k: v for k, v in it.items() if k != "produto"}, "id": it["produto"]["id"]} for it in self.itens],
                "campos": {k: v.get() for k, v in self._campos_soltos().items()}, "compra_id": self.compra_id, "chave": self.chave,
                "fornecedor_id": self.fornecedores[i - 1]["id"] if i > 0 else None, "total": self.total()}

    def _item_do_rascunho(self, prod: dict, i: dict) -> dict:
        return {**{k: v for k, v in i.items() if k != "id"}, "produto": prod}

    def restaurar_rascunho(self, itens, dados):
        self.itens, self.chave = itens, dados.get("chave") or self.chave
        self.compra_id = dados.get("compra_id")
        if self.compra_id:
            self.title(f"Compra {self.compra_id} (não concluída)")
            self.var_codigo.set(str(self.compra_id))
        for k, var in self._campos_soltos().items():
            var.set((dados.get("campos") or {}).get(k, var.get()))
        ids = [f["id"] for f in self.fornecedores]
        self.cb_fornecedor.current(ids.index(dados["fornecedor_id"]) + 1 if dados.get("fornecedor_id") in ids else 0)
        self._mostrar_usual()
        self._redesenhar()

    def _retrato(self) -> tuple:
        campos = (self.var_doc, self.var_obs, self.var_data, self.var_emissao, self.var_frete, self.var_outros)
        itens = [(i["produto"]["id"], *(i[k] for k in ("quantidade", "preco", "embalagem", "desconto", "ipi", "st", "icms"))) for i in self.itens]
        # só o cabeçalho, sem item nenhum, não é compra: não há o que guardar
        return (itens, self.cb_fornecedor.current(), *(v.get().strip() for v in campos)) if itens or self.compra_id else ()

    def _carregar(self, c: dict):
        """Compra guardada: volta cabeçalho, itens e totais para a tela."""
        if self.compra_id:
            self.title(f"Compra {c['id']} (não concluída)")
        ids = [f["id"] for f in self.fornecedores]
        self.cb_fornecedor.current(ids.index(c["fornecedor_id"]) + 1 if c.get("fornecedor_id") in ids else 0)
        self._mostrar_usual()
        if self.compra_id:  # cópia: código novo, nº da nota em branco e datas de hoje
            self.var_codigo.set(str(c["id"]))
            self.var_doc.set(c.get("documento") or "")
            self.var_data.set(_data_tela(c["data"]))
            self.var_emissao.set(_data_tela(c["data_emissao"]) if c.get("data_emissao") else "")
        self.var_obs.set(c.get("observacoes") or "")
        for var, chave in ((self.var_frete, "frete"), (self.var_outros, "outros")):
            var.set(f"{c.get(chave) or 0:.2f}".replace(".", ",") if c.get(chave) else "")
        por_id = {p["id"]: p for p in self.produtos}
        for i in c["itens"]:
            produto = por_id.get(i["produto_id"]) or {"id": i["produto_id"], "codigo": i["codigo"], "descricao": i["descricao"],
                                                      "unidade": i["unidade"]}
            self.itens.append({"produto": produto, "quantidade": i["quantidade"], "preco": i["preco"], "embalagem": i["embalagem"],
                               "conversao": i["fator"], "desconto": i["desconto"] or 0, "ipi": i["ipi"] or 0, "st": i["st"] or "",
                               "icms": i["icms"] or 0})
        self._redesenhar()

    def _cabecalho(self):
        suave = dict(style="CardSuave.TLabel")
        q, cab = quadro(self, "Compra")
        q.grid(row=0, column=0, sticky="ew", padx=12, pady=(14, 6))
        # Mesma ordem do original (na tela e no Tab): código, nota, emissão, entrada, fornecedor e observações
        cab.columnconfigure(4, weight=1)
        for col, texto in enumerate(("Código", "Número nota", "Data emissão", "Data entrada", "Fornecedor", "Parcelas")):
            ttk.Label(cab, text=texto, **suave).grid(row=0, column=col, sticky="w", padx=(0 if col == 0 else 12, 0))
        hoje = date.today().strftime("%d/%m/%Y")
        self.var_doc, self.var_emissao, self.var_data = tk.StringVar(), tk.StringVar(value=hoje), tk.StringVar(value=hoje)
        self.var_parcelas, self.var_obs = tk.StringVar(value="1"), tk.StringVar()
        self.var_codigo, self.var_concluida, self.var_usual = tk.StringVar(value="nova"), tk.StringVar(value="Não"), tk.StringVar()
        digitar_em_maiusculas(self, [self.var_obs, self.var_doc])
        ttk.Entry(cab, textvariable=self.var_codigo, width=8, state="readonly").grid(row=1, column=0)
        for col, (var, larg) in enumerate(((self.var_doc, 14), (self.var_emissao, 11), (self.var_data, 11)), start=1):
            ttk.Entry(cab, textvariable=var, width=larg).grid(row=1, column=col, padx=(12, 0))
        self.cb_fornecedor = ttk.Combobox(cab, state="readonly", values=["— sem fornecedor —"] +
                                          [_rotulo_fornecedor(f) for f in self.fornecedores])
        self.cb_fornecedor.current(0)
        self.cb_fornecedor.grid(row=1, column=4, sticky="ew", padx=(12, 0))
        ttk.Spinbox(cab, from_=1, to=48, textvariable=self.var_parcelas, width=4).grid(row=1, column=5, padx=(12, 0))
        ttk.Label(cab, text="Observações", **suave).grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(cab, textvariable=self.var_obs).grid(row=3, column=0, columnspan=4, sticky="ew")
        for col, (texto, var, larg) in enumerate((("Nome usual", self.var_usual, 18), ("Concluída", self.var_concluida, 5)), start=4):  # só leitura
            ttk.Label(cab, text=texto, **suave).grid(row=2, column=col, sticky="w", padx=(12, 0), pady=(6, 0))
            ttk.Entry(cab, textvariable=var, width=larg, state="readonly").grid(row=3, column=col, padx=(12, 0), sticky="ew")
        self.cb_fornecedor.bind("<<ComboboxSelected>>", lambda _e: self._mostrar_usual(), add="+")

    def _mostrar_usual(self):
        """Nome usual (apelido/fantasia) do fornecedor escolhido, mostrado automaticamente."""
        i = self.cb_fornecedor.current()
        self.var_usual.set((self.fornecedores[i - 1].get("nome_usual") or "") if i > 0 else "")

    def _linha_de_item(self):
        suave = dict(style="CardSuave.TLabel")
        q, add = quadro(self, "Adicionar produto")
        q.grid(row=1, column=0, sticky="ew", padx=12, pady=6)
        add.columnconfigure(0, weight=1)
        titulos = ("Produto (código ou nome)", "Qtd", "Comprar em", "Conversão", "Preço", "Desconto R$", "IPI R$", "ST", "ICMS %")
        for col, texto in enumerate(titulos):
            ttk.Label(add, text=texto, **suave).grid(row=0, column=col, sticky="w", padx=(0, 8))
        self.campo_produto = CampoBusca(
            add, self, lambda t: filtrar_produtos(self.produtos, t),
            lambda p: f"{p['codigo']} · {p['descricao']} (custo {brl_custo(p.get('custo', 0))}/{p.get('unidade') or 'UN'}){detalhes_produto(p)}",
            self._produto_escolhido, largura=18, listar_tudo=lambda: sorted(self.produtos, key=lambda p: p["descricao"].lower())[:8],
            ao_enter_sem_lista=self.adicionar)
        self.campo_produto.usar_lista_produtos(preco_de=lambda p: p.get("custo", 0), produtos=lambda: self.produtos)
        self.campo_produto.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.var_qtd, self.var_custo, self.var_emb = tk.StringVar(value="1"), tk.StringVar(), tk.StringVar()
        self.var_conv, self.var_desc, self.var_ipi = tk.StringVar(value="1"), tk.StringVar(), tk.StringVar()
        self.var_st, self.var_icms = tk.StringVar(), tk.StringVar()
        self.entrada_qtd = ttk.Entry(add, textvariable=self.var_qtd, width=7)
        self.entrada_qtd.grid(row=1, column=1, padx=(0, 8))
        self.cb_emb = ttk.Combobox(add, textvariable=self.var_emb, state="disabled", width=8)
        self.cb_emb.grid(row=1, column=2, padx=(0, 8))
        self.cb_emb.bind("<<ComboboxSelected>>", lambda _e: self._sugerir_custo())
        self.entrada_conv = ttk.Entry(add, textvariable=self.var_conv, width=7)
        self.entrada_conv.grid(row=1, column=3, padx=(0, 8))
        self.entrada_custo = ttk.Entry(add, textvariable=self.var_custo, width=10)
        self.entrada_custo.grid(row=1, column=4, padx=(0, 8))
        autoajustar(self.entrada_custo, "preco")
        extras = [ttk.Entry(add, textvariable=v, width=w) for v, w in ((self.var_desc, 9), (self.var_ipi, 8), (self.var_st, 5), (self.var_icms, 6))]
        for w in (extras[0], extras[1], extras[3]):  # desconto, IPI e ICMS: 0,7 → 0,70
            autoajustar(w, 2)
        for col, w in enumerate(extras, start=5):
            w.grid(row=1, column=col, padx=(0, 8))
        for w in (self.entrada_qtd, self.entrada_conv, self.entrada_custo, *extras):
            w.bind("<Return>", lambda _e: self.adicionar())
        ttk.Label(add, text="Conversão: quantas unidades do produto vêm em cada uma comprada (caixa com 12 = 12). "
                  "O estoque entra sempre na unidade do produto.", **suave).grid(row=2, column=0, columnspan=9, sticky="w", pady=(4, 0))

    def _grade_itens(self):
        q, corpo = quadro(self, "Itens")
        q.grid(row=2, column=0, sticky="nsew", padx=12, pady=6)
        self.extras = colunas_extras("com")  # Configurações locais > Compras > Exibir na tela
        base = [("codigo", "Código", 80, "w"), ("descricao", "Descrição", 260, "w"), ("unidade", "Un.", 60, "w"),
                ("quantidade", "Qtd", 60, "e"), ("conversao", "Conv.", 55, "e"), ("custo", "Preço", 90, "e"),
                ("desconto", "Desconto", 80, "e"), ("ipi", "IPI", 70, "e"), ("st", "ST", 45, "w"), ("icms", "ICMS %", 60, "e"),
                ("total", "Total", 95, "e")]
        base += [("x_" + c[0], c[1], c[2], c[3]) for c in self.extras]
        self.arvore = Grade(corpo, columns=[c[0] for c in base], show="headings", selectmode="browse", height=5)
        self.arvore.ordenavel = False  # os itens são guardados pela posição da linha
        for col, texto, larg, anc in base:
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "descricao")
        self.arvore.pack(fill="both", expand=True)
        self.arvore.bind("<Delete>", lambda _e: self.remover())
        ligar_ficha_produto(self.arvore, self.app)  # duplo clique no item: cadastro do produto
        self.bind("<Control-Delete>", lambda _e: (self.remover(), "break")[1])

    def _totalizacao(self):
        q, rodape = quadro(self, "Totalização", padding=8)
        q.grid(row=3, column=0, sticky="ew", padx=12, pady=(6, 12))
        self.var_frete, self.var_outros = tk.StringVar(), tk.StringVar()
        self.rotulos_tot = {}
        for col, (chave, texto) in enumerate((("itens", "Itens"), ("produtos", "Total produtos"), ("desconto", "Valor desconto"),
                                               ("frete", "Valor frete"), ("outros", "Outros valores"), ("ipi", "Total IPI"))):
            ttk.Label(rodape, text=texto, style="CardSuave.TLabel").grid(row=0, column=col, sticky="w", padx=(0, 14))
            if chave in ("frete", "outros"):
                e = ttk.Entry(rodape, textvariable=self.var_frete if chave == "frete" else self.var_outros, width=10)
                e.grid(row=1, column=col, sticky="w", padx=(0, 14))
                autoajustar(e, 2)
                e.bind("<KeyRelease>", lambda _e: self._atualizar_totais())
            else:
                self.rotulos_tot[chave] = ttk.Label(rodape, text="0", style="Card.TLabel")
                self.rotulos_tot[chave].grid(row=1, column=col, sticky="w", padx=(0, 14))
        rodape.columnconfigure(6, weight=1)
        fim = ttk.Frame(rodape, style="Plano.TFrame")
        fim.grid(row=2, column=0, columnspan=7, sticky="ew", pady=(8, 0))
        ttk.Button(fim, text="✕ Fechar", command=lambda: self.fechar(), takefocus=0).pack(side="right")
        ttk.Button(fim, text="✓ Concluir (F2)", style="Primario.TButton", command=self.finalizar, takefocus=0).pack(side="right", padx=8)
        ttk.Button(fim, text="Guardar (Ctrl+S)", command=self.guardar, takefocus=0).pack(side="right")
        ttk.Button(fim, text="🚚 Transporte (F7)", command=self.abrir_transporte, takefocus=0).pack(side="left")
        self.rotulo_transporte = ttk.Label(fim, text="", style="CardSuave.TLabel")
        self.rotulo_transporte.pack(side="left", padx=8)
        self.rotulo_total = ttk.Label(fim, text="Total compra: R$ 0,00", style="Card.TLabel", font=(self.app.familia, 15, "bold"))
        self.rotulo_total.pack(side="right", padx=16)

    def _produto_escolhido(self, produto: dict):
        nomes = [(produto.get("unidade") or "UN").upper()] + [e["nome"] for e in produto.get("embalagens", [])]
        self.cb_emb.config(values=nomes, state="readonly" if len(nomes) > 1 else "disabled")
        self.var_emb.set(nomes[0])
        self._sugerir_custo()
        self.entrada_qtd.focus_set()
        self.entrada_qtd.selection_range(0, "end")

    def _embalagem(self, produto: dict) -> str | None:
        escolhida = self.var_emb.get()
        return escolhida if escolhida and escolhida != (produto.get("unidade") or "UN").upper() else None

    def _sugerir_custo(self):
        p = self.campo_produto.escolhido
        if p:
            emb_nome = self._embalagem(p)
            emb = next((e for e in p.get("embalagens", []) if e["nome"] == emb_nome), None)
            self.var_conv.set(f"{emb['fator']:g}" if emb else "1")
            self.entrada_conv.state(["disabled"] if emb else ["!disabled"])  # embalagem cadastrada já diz quanto cabe
            custo = _custo_embalagem(p, emb_nome)
            self.var_custo.set(f"{custo:.2f}".replace(".", ",") if custo else "")

    def adicionar(self) -> bool:
        produto = self.campo_produto.escolhido
        if produto is None:
            messagebox.showinfo("Compra", "Escolha um produto na lista de sugestões.", parent=self)
            return False
        try:
            item = {"produto": produto, "quantidade": para_numero(self.var_qtd.get()), "preco": _num(self.var_custo.get()),
                    "embalagem": self._embalagem(produto), "conversao": _num(self.var_conv.get()) or 1,
                    "desconto": _num(self.var_desc.get()), "ipi": _num(self.var_ipi.get()), "st": self.var_st.get().strip(),
                    "icms": _num(self.var_icms.get())}
            if item["quantidade"] <= 0 or min(item["preco"], item["desconto"], item["ipi"], item["icms"]) < 0 or item["conversao"] <= 0:
                raise ValueError
        except ValueError:
            messagebox.showinfo("Compra", "Quantidade, conversão, preço, desconto, IPI ou ICMS inválido.", parent=self)
            return False
        if item["desconto"] > arredondar(item["quantidade"] * item["preco"], 2):
            messagebox.showinfo("Compra", "O desconto é maior que o total do item.", parent=self)
            return False
        self.itens.append(item)
        self._redesenhar()
        self.campo_produto.limpar()
        self.cb_emb.config(values=[], state="disabled")
        self.entrada_conv.state(["!disabled"])
        for var, padrao in ((self.var_emb, ""), (self.var_qtd, "1"), (self.var_conv, "1"), (self.var_custo, ""),
                            (self.var_desc, ""), (self.var_ipi, ""), (self.var_st, ""), (self.var_icms, "")):
            var.set(padrao)
        self.campo_produto.focar()
        return True

    def remover(self):
        sel = self.arvore.selection()
        if sel:
            del self.itens[self.arvore.index(sel[0])]
            self._redesenhar()

    def excluir_por_codigo(self, codigo: str | None = None) -> bool:
        """F6, como no original: tira da compra o item do código de barras (ou código) informado."""
        if codigo is None:
            codigo = simpledialog.askstring("Excluir item", "Código de barras (ou código) do item:", parent=self)
        codigo = (codigo or "").strip().lower()
        if not codigo:
            return False
        i = next((n for n, it in enumerate(self.itens) if codigo in (
            str(it["produto"].get("codigo_barras") or "").lower(), str(it["produto"].get("codigo") or "").lower())), None)
        if i is None:
            messagebox.showinfo("Excluir item", f"Nenhum item desta compra tem o código {codigo}.", parent=self)
            return False
        del self.itens[i]
        self._redesenhar()
        return True

    def cadastro_fornecedor(self):
        """F9, como no original: abre a pessoa do fornecedor escolhido."""
        from opensac_terminal.telas.pessoas import JanelaPessoas
        i = self.cb_fornecedor.current()
        j = JanelaPessoas(self.app, "Fornecedores")
        if i > 0:
            j.ir_para_papel("fornecedor", self.fornecedores[i - 1]["id"])
        return j

    def totais(self) -> dict:
        produtos = arredondar(sum(arredondar(i["quantidade"] * i["preco"], 2) for i in self.itens), 2)
        desconto = round(sum(i["desconto"] for i in self.itens), 2)
        ipi = round(sum(i["ipi"] for i in self.itens), 2)
        try:
            frete, outros = _num(self.var_frete.get()), _num(self.var_outros.get())
        except ValueError:
            frete = outros = 0.0
        return {"itens": len(self.itens), "produtos": produtos, "desconto": desconto, "ipi": ipi,
                "total": round(produtos - desconto + (0 if (self.transporte or {}).get("a_parte") else frete + outros) + ipi, 2)}

    def total(self) -> float:
        return self.totais()["total"]

    def _atualizar_totais(self):
        t = self.totais()
        self.rotulos_tot["itens"].config(text=str(t["itens"]))
        for chave in ("produtos", "desconto", "ipi"):
            self.rotulos_tot[chave].config(text=brl(t[chave]))
        self.rotulo_total.config(text=f"Total compra: {brl(t['total'])}")
        tr = self.transporte or {}
        self.rotulo_transporte.config(text="" if not tr else "Frete pago à parte" + (" ✓" if tr["concluido"] else "") if tr["a_parte"]
                                      else "Frete dentro do total")

    def _redesenhar(self):
        self.agendar_rascunho()
        self.arvore.delete(*self.arvore.get_children())
        for i in self.itens:
            p = i["produto"]
            self.arvore.insert("", "end", values=(
                p["codigo"], p["descricao"], i["embalagem"] or (p.get("unidade") or "UN"), f"{i['quantidade']:g}",
                f"{i['conversao']:g}", brl(i["preco"]), brl(i["desconto"]) if i["desconto"] else "", brl(i["ipi"]) if i["ipi"] else "",
                i["st"], f"{i['icms']:g}" if i["icms"] else "", brl(arredondar(i["quantidade"] * i["preco"] - i["desconto"], 2)),
                *(valor_coluna(p, x[0], brl) for x in self.extras)))
        self._atualizar_totais()

    def _gravar(self, concluir: bool = False, pagamentos: list | None = None, caixa_id: int | None = None) -> dict | None:
        """Manda a compra ao servidor (guardada ou concluída). Depois da 1ª gravação, as seguintes regravam a mesma."""
        if not self.itens:
            messagebox.showinfo("Compra", "Adicione ao menos um item.", parent=self)
            return None
        i = self.cb_fornecedor.current()
        try:
            frete, outros = _num(self.var_frete.get()), _num(self.var_outros.get())
            itens = [{"produto_id": it["produto"]["id"], "quantidade": it["quantidade"], "custo": it["preco"],
                      "embalagem": it["embalagem"], "conversao": it["conversao"], "desconto": it["desconto"], "ipi": it["ipi"],
                      "st": it["st"], "icms": it["icms"]} for it in self.itens]
            resp = self.app.api.comprar(
                self.fornecedores[i - 1]["id"] if i > 0 else None, itens,
                data=_data_banco(self.var_data.get()) or None, parcelas=int(self.var_parcelas.get() or 1),
                documento=self.var_doc.get().strip(), observacoes=self.var_obs.get().strip(), chave=self.chave,
                data_emissao=_data_banco(self.var_emissao.get()) or None, frete=frete, outros=outros,
                concluir=concluir, pagamentos=pagamentos, caixa_id=caixa_id, compra_id=self.compra_id)
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Compra", f"Não foi possível gravar: {e}", parent=self)
            return None
        self.compra_id = resp["id"]
        self.var_codigo.set(str(resp["id"]))
        self.marcar_salvo()
        self.descartar_rascunho()  # já está gravada de verdade
        return resp

    def abrir_transporte(self):
        """F7: modalidade do frete, transportadora e pagamento à parte. A compra é gravada antes (fica não concluída)."""
        resp = self._gravar(concluir=False)
        if resp is None:
            return None
        from opensac_terminal.telas.transporte_compra import JanelaTransporteCompra
        try:
            return JanelaTransporteCompra(self.app, self.app.api.compra(resp["id"]), self._transporte_mudou)
        except ErroApi as e:
            messagebox.showerror("Transporte", str(e), parent=self)
            return None

    def _transporte_mudou(self, compra: dict) -> None:
        if self.winfo_exists():
            self.transporte = compra.get("transporte")
            self._atualizar_totais()

    def _falta_o_transporte(self) -> bool:
        """Frete à parte por pagar: a compra não conclui antes dele (salvo com “Concluir o frete junto com a compra”)."""
        t = self.transporte or {}
        if not t.get("a_parte") or t["concluido"] or (t["automatico"] and t["transportador_id"]):
            return False
        if messagebox.askyesno("Transporte da compra", "Esta compra tem transporte com pagamento à parte não concluído: ele precisa ser "
                                                       "concluído antes da compra.\n\nAbrir o transporte agora?", parent=self):
            self.abrir_transporte()
        return True

    def guardar(self) -> bool:
        """Guarda sem concluir: não mexe no estoque nem nas contas. Volta pela lista de compras (não concluídas)."""
        if not lancar_digitado(self, self.campo_produto, "Compra"):
            return False
        resp = self._gravar(concluir=False)
        if resp is None:
            return False
        messagebox.showinfo("Compra", f"Compra {resp['id']} guardada sem concluir ({brl(resp['total'])}). "
                            "O estoque só entra quando ela for concluída (F2).", parent=self)
        self.destroy()
        return True

    def finalizar(self, pagamentos: list | None = None) -> bool:
        """F2: escolhe as formas de pagamento e conclui. Faltando pagar, a compra fica não concluída com o que foi pago."""
        if not lancar_digitado(self, self.campo_produto, "Compra"):
            return False
        if not self.itens:
            messagebox.showinfo("Compra", "Adicione ao menos um item.", parent=self)
            return False
        if self._falta_o_transporte():
            return False
        from opensac_terminal.telas.caixa import caixa_atual
        aberto = caixa_atual(self.app)
        caixa_id = aberto["id"] if aberto else None
        if pagamentos is None:
            from opensac_terminal.telas.pagamento_compra import DialogoPagamentoCompra
            dlg = DialogoPagamentoCompra(self, self.app, self.total(), self.ja_pago, caixa_id)
            self.wait_window(dlg)
            if dlg.resultado is None:
                return False
            pagamentos = dlg.resultado
        resp = self._gravar(concluir=False)  # 1º grava itens e totais; depois paga (se o pagamento falhar, a compra fica guardada)
        if resp is None:
            return False
        try:
            pago = self.app.api.pagar_compra(resp["id"], pagamentos, caixa_id)
        except ErroApi as e:
            messagebox.showerror("Compra", f"A compra {resp['id']} ficou guardada, mas o pagamento não foi aceito: {e}", parent=self)
            return False
        self.concluida = resp["id"]
        self.var_concluida.set("Sim" if pago["concluida"] else "Não")
        if pago["concluida"]:
            if pago["troco"]:
                messagebox.showinfo("Compra", f"Troco: {brl(pago['troco'])}.", parent=self)
            self._travar_concluida()
        else:
            messagebox.showinfo("Compra", f"Compra {resp['id']} ficou NÃO CONCLUÍDA: faltam {brl(pago['resto'])}. "
                                "Termine de pagar pela lista de compras.", parent=self)
            self.destroy()
        return True

    def _travar_concluida(self) -> None:
        """Como no original: a tela continua na compra concluída, só para ver. Fechar não pergunta nada; Compras > Nova começa outra."""
        self.title(f"Compra {self.concluida} (concluída)")
        self.marcar_salvo()

        def travar(w):
            for f in w.winfo_children():
                if isinstance(f, (ttk.Entry, ttk.Button, ttk.Checkbutton)):  # Combobox e Spinbox são Entry
                    f.state(["disabled"])
                travar(f)
        travar(self)

        def avisar(_e=None):
            messagebox.showinfo("Compra", "Compra concluída.", parent=self)
            return "break"
        for tecla in ("<F2>", "<Control-s>", "<F6>", "<F7>", "<Control-Delete>"):
            self.bind(tecla, avisar)
        for tecla in ("<Control-Delete>", "<Return>", "<Right>", "<Left>", "<Delete>"):
            self.arvore.bind(tecla, avisar)
        self.focus_set()


class JanelaCompras(Janela):
    """Compras feitas: ver, terminar as não concluídas, imprimir e estornar."""
    AJUDA = "compras"
    MENU_REGISTRO = True  # botão direito: Primeiro/Anterior/Próximo/Último, Novo, Alterar, Excluir, Atualizar
    ATALHOS_TELA = [("Enter / duplo clique", "Ver a compra (a não concluída abre para terminar)"), ("F2", "Concluir a compra não concluída"),
                    ("Shift + F2", "Estornar a compra selecionada"), ("Shift + Ctrl + Insert", "Clonar a compra selecionada")]

    def __init__(self, app):
        super().__init__(app, "Compras realizadas", "1300x460")
        _q, self.botoes = self.barra([("⟳ Atualizar", self.carregar, "atualizar"), None, ("＋ Nova compra", self.nova, "nova"),
                    ("📂 Importar nota/lista", self.importar, "importar"), None, ("Clonar", self.clonar, "clonar"), ("Ver itens", self.ver, "ver"), ("Obs.", self.observacoes, "observacoes"), ("🚚 Transporte", self.transporte, "transporte"), ("✓ Concluir", self.continuar, "concluir"), ("🖨 Imprimir", self.imprimir, "imprimir"),
                    ("Estornar", self.estornar, "estornar"),
                    None, ("Relatórios ▾", self.menu_relatorios, "relatorios")])
        self.filtro = FiltroMovimento(self, [("", "Código ou fornecedor"), ("nota", "Número da nota"), ("produto", "Produto"),
                                             ("forma", "Forma de pagamento")], self.carregar)
        self.filtro.pack(fill="x", padx=12, pady=(0, 6))
        self.rotulo = MostrarMais(self, self.carregar)
        self.rotulo.pack(side="bottom", anchor="w", padx=16, pady=(0, 10))
        cols = ("id", "data", "fornecedor", "documento", "total", "situacao")
        self.arvore = Grade(self, columns=cols, show="headings", selectmode="browse")
        for col, texto, larg, anc in zip(cols, ("Código", "Data", "Fornecedor", "Número nota", "Total", "Situação"),
                                         (60, 90, 260, 120, 110, 100), "wwwwew"):
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "fornecedor")
        self.arvore.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.arvore.bind("<Double-1>", lambda _e: self.ver())
        self.arvore.bind("<Return>", lambda _e: self.ver())
        self.bind("<Shift-F2>", lambda _e: (self.estornar(), "break")[1])
        self.bind("<F2>", lambda _e: (self.continuar(), "break")[1])
        self.bind("<Shift-Control-Insert>", lambda _e: (self.clonar(), "break")[1])
        self.registros: list[dict] = []
        self.carregar()
        if opcao("com_nao_concluidas"):
            self.after(200, self.avisar_nao_concluidas)

    def avisar_nao_concluidas(self) -> list:
        """Configurações locais > Compras: avisa ao abrir se há compras não concluídas (como no original)."""
        abertas = [c for c in self.registros if c["situacao"] == "não concluída"]
        if abertas:
            nums = ", ".join(str(c["id"]) for c in abertas[:10]) + ("…" if len(abertas) > 10 else "")
            messagebox.showinfo("Compras não concluídas", f"Há {len(abertas)} compra(s) não concluída(s): nº {nums}.\n\n"
                                "Selecione na lista e use ✓ Concluir (F2) para terminar.", parent=self)
        return abertas

    def continuar(self):
        """Abre a compra não concluída selecionada para mexer nos itens e terminar de pagar (F2)."""
        cid = self._escolhida()
        if cid is None:
            messagebox.showinfo("Concluir compra", "Selecione uma compra não concluída na lista.", parent=self)
            return None
        try:
            c = self.app.api.compra(cid)
        except ErroApi as e:
            messagebox.showerror("Compra", str(e), parent=self)
            return None
        if c["situacao"] != "não concluída":
            messagebox.showinfo("Concluir compra", f"A compra {cid} está {c['situacao']}.", parent=self)
            return None
        return self._abrir(c)

    def clonar(self):
        """Compra nova com o fornecedor, os itens e os custos da selecionada (como no original)."""
        cid = self._escolhida()
        if cid is None:
            messagebox.showinfo("Clonar", "Selecione a compra que será copiada.", parent=self)
            return None
        try:
            return self._abrir(self.app.api.compra(cid), copia=True)
        except ErroApi as e:
            messagebox.showerror("Compra", str(e), parent=self)
            return None

    def _abrir(self, c: dict, copia: bool = False):
        j = JanelaCompra(self.app, c, copia)
        if j.winfo_exists():
            j.bind("<Destroy>", lambda e: self.carregar() if e.widget is j and self.winfo_exists() else None, add="+")
        return j

    def carregar(self):
        consulta = self.filtro.consulta()
        if consulta is None:
            return
        self.arvore.delete(*self.arvore.get_children())
        try:
            registros = self.app.api.compras(**self.rotulo.da_consulta(consulta))
        except ErroApi as e:
            messagebox.showerror("Compras", str(e), parent=self)
            return
        self.registros = registros
        self.rotulo.mostrar(len(registros))
        for c in registros:
            self.arvore.insert("", "end", iid=str(c["id"]), values=(c["id"], _data_tela(c["data"]), c["fornecedor"] or "—",
                                                                    c["documento"], brl(c["total"]), c["situacao"]))

    def _escolhida(self) -> int | None:
        sel = self.arvore.selection()
        return int(sel[0]) if sel else None

    def importar(self):
        """Nota XML, planilha ou lista do fornecedor: acha os produtos, pergunta os duvidosos e dá entrada."""
        from opensac_terminal.telas.importar_compra import JanelaImportarCompra
        return JanelaImportarCompra(self.app, ao_gravar=self.carregar)

    def nova(self):
        j = JanelaCompra(self.app)
        if j.winfo_exists():
            self.wait_window(j)
        self.carregar()

    def ver(self):
        cid = self._escolhida()
        if cid is None:
            return None
        try:
            c = self.app.api.compra(cid)
        except ErroApi as e:
            messagebox.showerror("Compra", str(e), parent=self)
            return None
        if c["situacao"] == "não concluída":
            return self.continuar()
        linhas = [f"{i['quantidade']:g} {i['unidade']} · {i['descricao']} · {brl_custo(i['custo'])} → {brl(i['total'])}"
                  + (f"  (= {i['unidades']:g} na unidade do produto)" if i["embalagem"] else "") for i in c["itens"]]
        from opensac_terminal.telas.pagamento_compra import NOMES
        pagos = [f"{NOMES.get(p['forma'], p['forma'])}: {brl(p['valor'])}" + (f" em {p['parcelas']}x" if p["parcelas"] > 1 else "")
                 + (" (do caixa)" if p["origem"] == "caixa" else f" ({p['origem']})" if p["origem"] else "") for p in c.get("pagamentos", [])]
        t = c.get("transporte")
        frete = "" if not t else (f"\nFrete ({t['modalidade_nome']}): {brl(t['total'])}" + (f" · {t['transportador']}" if t["transportador"] else "")
                                  + (", pago à parte" if t["a_parte"] else ", dentro do total"))
        texto = "\n".join(linhas) + f"\n\nTotal {brl(c['total'])}{frete}" + ("\n\nPagamentos:\n" + "\n".join(pagos) if pagos else "")
        messagebox.showinfo(f"Compra {cid} ({c['situacao']})", texto + (f"\n\nObservações: {c['observacoes']}" if c.get("observacoes") else ""), parent=self)
        return c

    def observacoes(self, texto: str | None = None) -> bool:
        """Como no original: a observação pode ser corrigida mesmo com a compra concluída (nada mais muda nela)."""
        from opensac_terminal.telas.vendas import _dialogo_observacoes
        cid = self._escolhida()
        if cid is None:
            messagebox.showinfo("Observações", "Selecione uma compra na lista.", parent=self)
            return False
        try:
            if texto is None:
                texto = _dialogo_observacoes(self, self.app.api.compra(cid).get("observacoes") or "", True, "Observações da compra")
            if texto is None:
                return False
            self.app.api.observacoes_da_compra(cid, " / ".join(x.strip() for x in texto.splitlines() if x.strip()))
        except ErroApi as e:
            messagebox.showerror("Observações", str(e), parent=self)
            return False
        return True

    RELATORIOS = [("Listagem de compras", "compras"), ("Produtos comprados", "produtos_comprados"), None,
                  ("Total de compra por data de entrada", "compras_por_data"), ("Total de compra por mês de entrada", "compras_por_mes"),
                  ("Total de compra por fornecedor", "compras_por_fornecedor")]

    def menu_relatorios(self):
        """Relatórios da tela de compras, como no original: Esta compra, Listagem, Produtos comprados e Total de compra por…"""
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Esta compra", command=self.esta_compra,
                         state="normal" if self._escolhida() is not None else "disabled")
        menu.add_command(label="Etiquetas dos produtos", command=self.etiquetas,
                         state="normal" if self._escolhida() is not None else "disabled")
        menu.add_separator()
        for item in self.RELATORIOS:
            if item is None:
                menu.add_separator()
            else:
                menu.add_command(label=item[0], command=lambda n=item[1]: self.abrir_relatorio(n))
        botao = getattr(self, "botoes", {}).get("relatorios")
        x, y = (botao.winfo_rootx(), botao.winfo_rooty() + botao.winfo_height()) if botao else self.winfo_pointerxy()
        menu.tk_popup(x, y)
        return menu

    def etiquetas(self):
        """Opções > Etiquetas para produtos do original: a tela de etiquetas já com os produtos desta compra."""
        from opensac_terminal.telas.etiquetas import JanelaEtiquetas
        cid = self._escolhida()
        if cid is None:
            return None
        jan = JanelaEtiquetas(self.app)
        jan.adicionar_compra(cid)
        return jan

    def esta_compra(self):
        cid = self._escolhida()
        if cid is None:
            messagebox.showinfo("Esta compra", "Selecione uma compra na lista.", parent=self)
            return None
        from opensac_terminal.telas.relatorios import JanelaRelatorioDaVenda
        return JanelaRelatorioDaVenda(self.app, "esta_compra", cid, campo="compra_id")

    def abrir_relatorio(self, nome: str):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        return JanelaRelatorios(self.app, nome)

    def imprimir(self) -> str | None:
        cid = self._escolhida()
        if cid is None:
            return None
        try:
            dados = self.app.api.pdf_compra(cid)
        except ErroApi as e:
            messagebox.showerror("Compra", str(e), parent=self)
            return None
        caminho = os.path.join(tempfile.gettempdir(), f"opensac-compra-{cid}.pdf")
        Path(caminho).write_bytes(dados)
        try:
            imprimir_arquivo(caminho)
        except OSError:
            abrir_arquivo(caminho)
        return caminho

    def transporte(self):
        """Transporte da compra selecionada (modalidade do frete, transportadora e pagamento à parte)."""
        cid = self._escolhida()
        if cid is None:
            messagebox.showinfo("Transporte", "Selecione uma compra na lista.", parent=self)
            return None
        from opensac_terminal.telas.transporte_compra import JanelaTransporteCompra
        try:
            c = self.app.api.compra(cid)
        except ErroApi as e:
            messagebox.showerror("Transporte", str(e), parent=self)
            return None
        if c["situacao"] == "estornada":
            messagebox.showinfo("Transporte", f"A compra {cid} foi estornada.", parent=self)
            return None
        return JanelaTransporteCompra(self.app, c, lambda _c: self.carregar() if self.winfo_exists() else None)

    def estornar(self) -> bool:
        cid = self._escolhida()
        if cid is None or not messagebox.askyesno(
                "Estornar compra", f"Estornar a compra {cid}? O estoque diminui e as contas a pagar são excluídas.", parent=self):
            return False
        from opensac_terminal.telas.caixa import caixa_atual
        aberto = caixa_atual(self.app)
        try:
            t = self.app.api.compra(cid).get("transporte") or {}
            junto = bool(t.get("a_parte") and (t["concluido"] or t["pago"]))
            if junto and not messagebox.askyesno("Estornar compra", "Esta compra tem transporte pago à parte. Estornar o transporte junto?\n\n"
                                                 "(Não: nada é estornado.)", parent=self):
                return False
            avisos = self.app.api.estornar_compra(cid, aberto["id"] if aberto else None, junto)
        except ErroApi as e:
            messagebox.showerror("Estornar", str(e), parent=self)
            return False
        if avisos:
            messagebox.showinfo("Estornar", f"Compra {cid} estornada.\n\n" + "\n".join(avisos), parent=self)
        self.carregar()
        return True
