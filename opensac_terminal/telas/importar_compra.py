"""Compras > Importar nota ou lista: o XML da NF-e, a planilha/lista do fornecedor ou o texto colado (ex.: do WhatsApp).

O programa acha cada produto no estoque (código de barras, código do fornecedor já ligado antes ou nome parecido) e
pergunta “esse produto é qual?” quando não tem certeza. A margem % põe o preço de venda em cima do custo.
"""
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from opensac_core.dinheiro import arredondar
from opensac_terminal.busca import filtrar_produtos
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Janela,
    brl,
    brl_custo,
    montar_grade,
    para_numero,
    quadro,
)

FORMAS = [("crediario", "A prazo (contas a pagar)"), ("dinheiro", "Dinheiro do caixa"), ("pix", "PIX"), ("debito", "Cartão de débito"),
          ("credito", "Cartão de crédito"), ("outros", "Outros")]


def _num(texto) -> float:
    try:
        return para_numero(str(texto or "0")) if str(texto or "").strip() else 0.0
    except ValueError:
        return 0.0


def _qtd(v: float) -> str:
    return f"{v:g}".replace(".", ",")


class JanelaImportarCompra(Janela):
    AJUDA = "importar_compra"
    ATALHOS_TELA = [("Ctrl + O", "Abrir arquivo (nota XML, planilha, lista)"), ("Ctrl + V", "Colar o texto da lista"),
                    ("Enter / duplo clique", "Dizer qual é o produto do item"), ("F2", "Dar entrada no estoque")]

    def __init__(self, app, ao_gravar=None):
        super().__init__(app, "Importar nota ou lista", "1180x680")
        self.minsize(980, 560)
        self.ao_gravar = ao_gravar
        self.r: dict | None = None
        self.itens: list[dict] = []
        try:
            self.produtos = [p for p in app.api.produtos() if p.get("ativo", 1)]
            self.fornecedores = [f for f in app.api.fornecedores() if f.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror("Importar", str(e))
            self.after(0, self.destroy)
            return
        self.por_id = {p["id"]: p for p in self.produtos}
        self.barra([("📂 Abrir arquivo…", self.abrir, "abrir"), ("📋 Colar texto da lista…", self.colar, "colar")])
        self._cabecalho()
        q, c = quadro(self, "Itens: os em laranja precisam que você diga qual é o produto (Enter ou duplo clique)")
        q.pack(fill="both", expand=True, padx=12, pady=(4, 4))
        self.grade = montar_grade(c, [("sit", "", 34, "center", False), ("nota", "Na nota / lista", 300, "w", True),
                                      ("qtd", "Qtd", 70, "e", False), ("custo", "Custo", 90, "e", False),
                                      ("prod", "Produto da loja", 280, "w", True), ("por", "Como achou", 130, "w", False),
                                      ("marg", "Margem %", 80, "e", False), ("preco", "Preço novo", 110, "e", False)])
        self.grade.pack(fill="both", expand=True)
        self.grade.tag_configure("pergunta", foreground="#b45309")
        self.grade.tag_configure("baixa", foreground="#b91c1c")
        self.grade.bind("<Double-1>", lambda _e: self.escolher())
        self.grade.bind("<Return>", lambda _e: self.escolher())
        self._rodape()
        self.bind("<Control-o>", lambda _e: (self.abrir(), "break")[1])
        self.bind("<Control-v>", lambda _e: (self.colar(), "break")[1] if self.focus_get() is self.grade or not self.itens else None)
        self.bind("<F2>", lambda _e: (self.gravar(), "break")[1])

    # ---------- montar a tela ----------
    def _cabecalho(self):
        q, c = quadro(self, "Nota / lista")
        q.pack(fill="x", padx=12, pady=(4, 4))
        c.columnconfigure(5, weight=1)
        self.info = ttk.Label(c, text="Abra o arquivo que o fornecedor mandou (XML da nota, planilha .xlsx, .csv) ou cole o texto da lista.",
                              style="CardSuave.TLabel", wraplength=1100, justify="left")
        self.info.grid(row=0, column=0, columnspan=6, sticky="w")
        ttk.Label(c, text="Fornecedor", style="CardSuave.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.cb_forn = ttk.Combobox(c, state="readonly", width=40)
        self.cb_forn.grid(row=1, column=1, sticky="w", pady=(8, 0), padx=(8, 0))
        ttk.Label(c, text="Nº da nota", style="CardSuave.TLabel").grid(row=1, column=2, sticky="w", padx=(16, 0), pady=(8, 0))
        self.var_doc = tk.StringVar()
        ttk.Entry(c, textvariable=self.var_doc, width=14).grid(row=1, column=3, sticky="w", padx=(8, 0), pady=(8, 0))
        ttk.Label(c, text="Margem % (preço de venda em cima do custo; vazio = não muda o preço)", style="CardSuave.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.var_margem = tk.StringVar()
        ttk.Entry(c, textvariable=self.var_margem, width=8).grid(row=2, column=2, sticky="w", padx=(16, 0), pady=(8, 0))
        ttk.Button(c, text="Pôr em todos", command=self.margem_todos).grid(row=2, column=3, sticky="w", padx=(8, 0), pady=(8, 0))
        self._preencher_fornecedores(None)

    def _rodape(self):
        f = ttk.Frame(self, style="Plano.TFrame")
        f.pack(fill="x", padx=12, pady=(4, 12))
        linha1 = ttk.Frame(f, style="Plano.TFrame")
        linha1.pack(fill="x")
        ttk.Label(linha1, text="Pagamento").pack(side="left")
        self.cb_forma = ttk.Combobox(linha1, state="readonly", values=[t for _, t in FORMAS], width=24)
        self.cb_forma.current(0)
        self.cb_forma.pack(side="left", padx=(6, 12))
        ttk.Label(linha1, text="Parcelas").pack(side="left")
        self.var_parc = tk.StringVar(value="1")
        ttk.Spinbox(linha1, from_=1, to=48, textvariable=self.var_parc, width=4).pack(side="left", padx=(6, 12))
        self.rot_total = ttk.Label(linha1, text="", font=(self.app.familia, 13, "bold"))
        self.rot_total.pack(side="right")
        linha2 = ttk.Frame(f, style="Plano.TFrame")
        linha2.pack(fill="x", pady=(8, 0))
        self.rot_faltam = ttk.Label(linha2, text="", foreground="#b45309")
        self.rot_faltam.pack(side="left")
        ttk.Button(linha2, text="✕ Fechar", command=self.destroy).pack(side="right")
        ttk.Button(linha2, text="✓ Dar entrada no estoque (F2)", style="Primario.TButton", command=self.gravar).pack(side="right", padx=8)

    def _preencher_fornecedores(self, r):
        self.opcoes_forn = [("", "— sem fornecedor —")]
        if r and not r.get("fornecedor_achado") and (r.get("fornecedor") or {}).get("nome"):
            self.opcoes_forn.append(("novo", "Cadastrar: " + r["fornecedor"]["nome"]))
        self.opcoes_forn += [(f["id"], f["nome"]) for f in self.fornecedores]
        self.cb_forn.config(values=[t for _, t in self.opcoes_forn])
        alvo = (r or {}).get("fornecedor_achado")
        ids = [o[0] for o in self.opcoes_forn]
        self.cb_forn.current(ids.index(alvo["id"]) if alvo and alvo["id"] in ids else (1 if len(ids) > 1 and ids[1] == "novo" else 0))

    # ---------- ler ----------
    def abrir(self):
        caminho = filedialog.askopenfilename(parent=self, title="Nota ou lista do fornecedor", filetypes=[
            ("Nota XML, planilha ou lista", "*.xml *.xlsx *.csv *.txt"), ("Todos os arquivos", "*.*")])
        if not caminho:
            return
        try:
            dados = Path(caminho).read_bytes()
        except OSError as e:
            messagebox.showerror("Importar", f"Não deu para abrir o arquivo: {e}", parent=self)
            return
        self._ler(lambda: self.app.api.importar_compra_ler(Path(caminho).name, dados))

    def colar(self):
        try:
            texto = self.clipboard_get()
        except tk.TclError:
            texto = ""
        jan = tk.Toplevel(self)
        jan.title("Texto da lista")
        jan.transient(self)
        ttk.Label(jan, text="Cole aqui a lista (um produto por linha, com quantidade e valor). Linhas de total e cabeçalho são puladas.",
                  wraplength=560).pack(padx=12, pady=(12, 6), anchor="w")
        caixa = tk.Text(jan, width=80, height=18, font=("Consolas", 11))
        caixa.pack(padx=12, fill="both", expand=True)
        caixa.insert("1.0", texto)
        fim = ttk.Frame(jan)
        fim.pack(fill="x", padx=12, pady=10)

        def ok():
            t = caixa.get("1.0", "end")
            jan.destroy()
            self._ler(lambda: self.app.api.importar_compra_ler(texto=t))
        ttk.Button(fim, text="Cancelar", command=jan.destroy).pack(side="right")
        ttk.Button(fim, text="Achar os produtos", style="Primario.TButton", command=ok).pack(side="right", padx=8)
        caixa.focus_set()

    def _ler(self, chamar):
        try:
            self.r = chamar()
        except ErroApi as e:
            messagebox.showinfo("Importar", str(e), parent=self)
            return
        r = self.r
        self.itens = [{**ln, "escolha": ln["produto"]["id"] if ln.get("produto") else None, "conversao": 1.0, "margem": ""}
                      for ln in r["linhas"]]
        self.itens.sort(key=lambda it: it["escolha"] is not None)  # as perguntas primeiro
        origem = {"nfe": f"Nota {r.get('numero')} de {r.get('emissao')} · total {brl(r.get('total_nota') or 0)}",
                  "foto": "Lista colada"}.get(r["tipo"], "Lista importada")
        aviso = f" · ESTA NOTA JÁ FOI IMPORTADA (compra {r['ja_importada']}): salvar de novo não repete a entrada." if r.get("ja_importada") else ""
        self.info.config(text=f"{origem} · {len(r['linhas'])} item(ns): {r['achados']} achado(s) no estoque, "
                              f"{r.get('perguntas', 0)} para você dizer qual é.{aviso}")
        self.var_doc.set(r.get("numero") or "")
        self._preencher_fornecedores(r)
        self._redesenhar()
        filhos = self.grade.get_children()
        if filhos:
            self.grade.selection_set(filhos[0])
            self.grade.focus(filhos[0])
            self.grade.focus_set()

    # ---------- conta e tela ----------
    def _custo_un(self, it) -> float:
        q = float(it["quantidade"]) or 1
        return (float(it["custo"]) * q - float(it.get("desconto") or 0)) / (q * (float(it["conversao"]) or 1))

    def _preco_novo(self, it) -> float | None:
        if str(it["margem"]).strip() == "":
            return None
        return arredondar(self._custo_un(it) * (1 + _num(it["margem"]) / 100), 2)

    def _redesenhar(self):
        sel = self.grade.selection()
        self.grade.delete(*self.grade.get_children())
        for n, it in enumerate(self.itens):
            esc = it["escolha"]
            p = self.por_id.get(esc) if isinstance(esc, int) else None
            nome_prod = "PRODUTO NOVO (será cadastrado)" if esc == "novo" else (p["descricao"] if p else "? Esse produto é qual?")
            novo = self._preco_novo(it)
            baixa = p is not None and novo is not None and novo < float(p.get("preco") or 0) - 0.004
            por = it.get("achado_por") if p and it.get("produto") and it["produto"]["id"] == esc else ("escolhido" if esc else "")
            self.grade.insert("", "end", iid=str(n), tags=("pergunta",) if esc is None else (("baixa",) if baixa else ()), values=(
                "⚠" if esc is None else "✓", it.get("descricao") or it.get("codigo_fornecedor"),
                _qtd(float(it["quantidade"])) + (f" {it['unidade']}" if it.get("unidade") else ""), brl_custo(it["custo"]),
                nome_prod, por, it["margem"], (brl(novo) + (" ↓ mais barato" if baixa else "")) if novo is not None else ""))
        if sel and self.grade.exists(sel[0]):
            self.grade.selection_set(sel[0])
        faltam = sum(1 for it in self.itens if it["escolha"] is None)
        self.rot_faltam.config(text=f"⚠ Falta dizer qual é o produto de {faltam} item(ns): selecione e tecle Enter." if faltam else "")
        total = sum(float(it["custo"]) * float(it["quantidade"]) - float(it.get("desconto") or 0) for it in self.itens)
        self.rot_total.config(text=f"Total: {brl(total)}" if self.itens else "")

    def margem_todos(self):
        for it in self.itens:
            it["margem"] = self.var_margem.get().strip()
        self._redesenhar()

    def escolher(self):
        sel = self.grade.selection()
        if not sel:
            return
        it = self.itens[int(sel[0])]
        d = _EscolherProduto(self, it)
        self.wait_window(d)
        if d.resultado:
            it.update(d.resultado)
            self._redesenhar()
            prox = next((str(i) for i, x in enumerate(self.itens) if x["escolha"] is None), None)
            if prox:
                self.grade.selection_set(prox)
                self.grade.focus(prox)
                self.grade.see(prox)

    # ---------- gravar ----------
    def gravar(self):
        if not self.itens:
            messagebox.showinfo("Importar", "Abra a nota ou cole a lista primeiro.", parent=self)
            return
        faltam = [n for n, it in enumerate(self.itens) if it["escolha"] is None]
        if faltam:
            messagebox.showinfo("Importar", f"Falta dizer qual é o produto de {len(faltam)} item(ns) (em laranja). "
                                "Selecione o item e tecle Enter.", parent=self)
            self.grade.selection_set(str(faltam[0]))
            self.grade.see(str(faltam[0]))
            return
        novos = sum(1 for it in self.itens if it["escolha"] == "novo")
        if novos and not messagebox.askyesno("Importar", f"{novos} produto(s) novo(s) serão cadastrados. Continuar?", parent=self):
            return
        baixam = sum(1 for it in self.itens if isinstance(it["escolha"], int) and self._preco_novo(it) is not None
                     and self._preco_novo(it) < float(self.por_id[it["escolha"]].get("preco") or 0) - 0.004)
        if baixam and not messagebox.askyesno("Importar", f"Atenção: o preço de {baixam} produto(s) vai ficar MAIS BARATO que o de hoje. "
                                              "Continuar assim?", parent=self):
            return
        r = self.r or {}
        forn = self.opcoes_forn[self.cb_forn.current()][0] if self.cb_forn.current() >= 0 else ""
        cab = {"chave": r.get("chave") or "", "numero": self.var_doc.get().strip(), "emissao": r.get("emissao") or ""}
        if forn == "novo":
            cab["criar_fornecedor"] = r.get("fornecedor")
        elif forn:
            cab["fornecedor_id"] = forn
        itens = []
        for it in self.itens:
            base = {"produto_id": it["escolha"]} if isinstance(it["escolha"], int) else {"novo": {
                "descricao": it.get("descricao") or it.get("codigo_fornecedor"), "codigo_barras": it.get("codigo_barras"),
                "unidade": it.get("unidade"), "ncm": it.get("ncm")}}
            itens.append({**base, "codigo_fornecedor": it.get("codigo_fornecedor") or "", "quantidade": it["quantidade"],
                          "custo": it["custo"], "desconto": it.get("desconto") or 0, "conversao": it["conversao"],
                          "margem": None if str(it["margem"]).strip() == "" else _num(it["margem"])})
        forma = FORMAS[self.cb_forma.current()][0]
        corpo = {"cabecalho": cab, "itens": itens, "parcelas": max(1, int(_num(self.var_parc.get()) or 1))}
        if not r.get("chave"):
            corpo["chave"] = uuid.uuid4().hex  # clicar duas vezes não dá entrada duas vezes
        if forma != "crediario":
            total = arredondar(sum(float(i["custo"]) * float(i["quantidade"]) - float(i["desconto"]) for i in itens), 2)
            corpo["pagamentos"] = [{"forma": forma, "valor": total, "parcelas": 1, "origem": "caixa" if forma == "dinheiro" else ""}]
            if forma == "dinheiro":  # sai do caixa aberto deste computador, como uma sangria
                from opensac_terminal.telas.caixa import caixa_atual
                aberto = caixa_atual(self.app)
                if not aberto:
                    messagebox.showinfo("Importar", "O caixa deste computador está fechado. Abra o caixa ou escolha outra forma de pagamento.",
                                        parent=self)
                    return
                corpo["caixa_id"] = aberto["id"]
        try:
            g = self.app.api.importar_compra_gravar(corpo)
        except ErroApi as e:
            messagebox.showinfo("Importar", str(e), parent=self)
            return
        messagebox.showinfo("Importar", f"Entrada feita: compra {g['compra_id']}."
                            + (f"\n{g['novos']} produto(s) novo(s) cadastrado(s)." if g["novos"] else "")
                            + (f"\n{g['precos']} preço(s) mudado(s) pela margem." if g["precos"] else ""), parent=self)
        if self.ao_gravar:
            self.ao_gravar()
        self.destroy()


class _EscolherProduto(tk.Toplevel):
    """“Esse produto é qual?”: os parecidos do estoque, a busca, ou produto novo; e a conversão e a margem do item."""

    def __init__(self, pai: JanelaImportarCompra, it: dict):
        super().__init__(pai)
        self.title("Esse produto é qual?")
        self.transient(pai)
        self.resultado = None
        self.pai, self.it = pai, it
        self.geometry("720x520")
        self.minsize(600, 440)
        corpo = ttk.Frame(self, padding=(12, 12, 12, 0))
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text=it.get("descricao") or it.get("codigo_fornecedor"), font=(pai.app.familia, 13, "bold"), wraplength=680).pack(
            anchor="w", padx=12, pady=(0, 0))
        ttk.Label(corpo, text=f"{_qtd(float(it['quantidade']))} {it.get('unidade') or ''} × {brl_custo(it['custo'])}"
                  + (f" · código de barras {it['codigo_barras']}" if it.get("codigo_barras") else "")
                  + (f" · cód. do fornecedor {it['codigo_fornecedor']}" if it.get("codigo_fornecedor") else "")).pack(anchor="w", padx=12)
        ttk.Label(corpo, text="Buscar no estoque pelo nome ou código (vazio = os mais parecidos):", style="Suave.TLabel").pack(anchor="w", padx=12, pady=(10, 2))
        self.var_busca = tk.StringVar()
        e = ttk.Entry(corpo, textvariable=self.var_busca)
        e.pack(fill="x", padx=12)
        self.lista = tk.Listbox(corpo, height=10, activestyle="dotbox", font=(pai.app.familia, 11))
        self.lista.pack(fill="both", expand=True, padx=12, pady=6)
        f = ttk.Frame(corpo)
        f.pack(fill="x", padx=12)
        self.var_conv = tk.StringVar(value=_qtd(float(it.get("conversao") or 1)))
        self.var_marg = tk.StringVar(value=str(it.get("margem") or ""))
        ttk.Label(f, text=f"Cada {it.get('unidade') or 'unidade'} da nota tem quantas unidades da loja?").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.var_conv, width=8).grid(row=0, column=1, padx=8)
        ttk.Label(f, text="Margem %").grid(row=0, column=2, sticky="w", padx=(12, 0))
        ttk.Entry(f, textvariable=self.var_marg, width=8).grid(row=0, column=3, padx=8)
        fim = ttk.Frame(corpo)
        fim.pack(fill="x", padx=12, pady=10)
        ttk.Button(fim, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(fim, text="Usar o selecionado", style="Primario.TButton", command=self.usar).pack(side="right", padx=8)
        ttk.Button(fim, text="É produto novo (cadastrar)", command=self.novo).pack(side="left")
        self.var_busca.trace_add("write", lambda *_: self._listar())
        self.lista.bind("<Double-1>", lambda _e: self.usar())
        self.lista.bind("<Return>", lambda _e: self.usar())
        e.bind("<Down>", lambda _e: (self.lista.focus_set(), self.lista.selection_set(0)))
        self.bind("<Escape>", lambda _e: self.destroy())
        self._listar()
        e.focus_set()
        self.grab_set()

    def _listar(self):
        texto = self.var_busca.get().strip()
        if texto:
            achados = list(filtrar_produtos(self.pai.produtos, texto, limite=60))
            self.opcoes = [(p, "") for p in achados]
        else:
            sugest = [(self.pai.por_id.get(s["id"], s), f"{round(s['semelhanca'] * 100)}% parecido") for s in self.it.get("sugestoes") or []]
            atual = self.pai.por_id.get(self.it["escolha"]) if isinstance(self.it.get("escolha"), int) else None
            self.opcoes = ([(atual, "escolhido agora")] if atual else []) + [o for o in sugest if not atual or o[0]["id"] != atual["id"]]
        self.lista.delete(0, "end")
        for p, nota in self.opcoes:
            self.lista.insert("end", f"{p['codigo']} · {p['descricao']}  —  {brl(p.get('preco') or 0)}" + (f"   ({nota})" if nota else ""))
        if not self.opcoes:
            self.lista.insert("end", "Nenhum parecido: busque pelo nome acima ou marque que é produto novo.")
        else:
            self.lista.selection_set(0)

    def _extras(self):
        conv = _num(self.var_conv.get()) or 1
        if conv <= 0:
            raise ValueError
        return {"conversao": conv, "margem": self.var_marg.get().strip()}

    def usar(self):
        sel = self.lista.curselection()
        if not sel or sel[0] >= len(self.opcoes):
            messagebox.showinfo("Produto", "Selecione um produto na lista (ou busque pelo nome).", parent=self)
            return
        try:
            self.resultado = {"escolha": self.opcoes[sel[0]][0]["id"], **self._extras()}
        except ValueError:
            messagebox.showinfo("Produto", "Conversão inválida.", parent=self)
            return
        self.destroy()

    def novo(self):
        try:
            self.resultado = {"escolha": "novo", **self._extras()}
        except ValueError:
            messagebox.showinfo("Produto", "Conversão inválida.", parent=self)
            return
        self.destroy()
