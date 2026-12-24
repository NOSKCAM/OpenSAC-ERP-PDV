"""Caixa: abertura (troco inicial), suprimento, sangria e fechamento (esperado × contado em cada forma)."""
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.opcoes_locais import opcao
from opensac_terminal.telas.base import (
    COR,
    Janela,
    autoajustar,
    brl,
    imprimir_arquivo,
    montar_grade,
    para_numero,
    quadro,
)

NOMES = {"dinheiro": "Dinheiro", "pix": "Pix", "debito": "Cartão de débito", "credito": "Cartão de crédito", "cheque": "Cheque à vista"}


def numero_do_caixa() -> int:
    try:
        return max(1, min(99, int(str(opcao("caixa_numero") or "1").strip())))
    except ValueError:
        return 1


def caixa_atual(app) -> dict | None:
    """Caixa aberto deste computador (ou None). Erro de rede conta como fechado."""
    try:
        return app.api.caixa_aberto(numero_do_caixa())["caixa"]
    except ErroApi:
        return None


def garantir_caixa(app, pai=None) -> tuple[bool, int | None]:
    """Antes de vender: devolve (pode vender, caixa_id). Caixa fechado: pergunta se abre (e exige, se a opção geral mandar)."""
    try:
        info = app.api.caixa_aberto(numero_do_caixa())
    except ErroApi:
        return True, None
    if info["caixa"]:
        return True, info["caixa"]["id"]
    if not info["obrigatorio"] and not opcao("caixa_perguntar_abrir"):
        return True, None
    texto = (f"O caixa {numero_do_caixa()} está fechado.\n\n" +
             ("É preciso abrir o caixa para vender. Abrir agora?" if info["obrigatorio"] else
              "Abrir agora? (Não: vende sem caixa)"))
    if messagebox.askyesno("Caixa", texto, parent=pai):
        novo = abrir_caixa(app, pai, info.get("troco_padrao") or "0")
        if novo:
            return True, novo
    return (not info["obrigatorio"]), None


def abrir_caixa(app, pai=None, troco_padrao: str = "0") -> int | None:
    texto = simpledialog.askstring("Abrir caixa", f"Caixa {numero_do_caixa()}\n\nTroco inicial (dinheiro na gaveta):",
                                   initialvalue=str(troco_padrao).replace(".", ","), parent=pai)
    if texto is None:
        return None
    try:
        return app.api.abrir_caixa(numero_do_caixa(), para_numero(texto or "0"))
    except (ValueError, ErroApi) as e:
        messagebox.showerror("Abrir caixa", str(e) or "Valor inválido.", parent=pai)
        return None


class DialogoFechar(tk.Toplevel):
    """Fechamento: para cada forma, o esperado e o que foi contado; a diferença aparece na hora."""

    def __init__(self, janela, resumo: dict):
        super().__init__(janela)
        self.title(f"Fechar caixa {resumo['caixa']['numero']}")
        self.transient(janela)
        self.configure(background=COR["fundo"])
        self.janela, self.resumo, self.resultado = janela, resumo, None
        q, c = quadro(self, "Conte a gaveta e os comprovantes")
        q.pack(fill="both", expand=True, padx=12, pady=12)
        for n, rot in enumerate(("Forma", "Esperado", "Contado", "Diferença")):
            ttk.Label(c, text=rot, style="CardSuave.TLabel").grid(row=0, column=n, sticky="w", padx=(0, 12))
        self.vars, self.difs = {}, {}
        for i, (forma, nome) in enumerate(NOMES.items(), start=1):
            esperado = resumo["esperado"][forma]
            ttk.Label(c, text=nome, style="Card.TLabel").grid(row=i, column=0, sticky="w", padx=(0, 12), pady=3)
            ttk.Label(c, text=brl(esperado), style="Card.TLabel").grid(row=i, column=1, sticky="e", padx=(0, 12))
            var = tk.StringVar(value="" if forma == "dinheiro" else f"{esperado:.2f}".replace(".", ","))
            e = ttk.Entry(c, textvariable=var, width=12, justify="right")
            e.grid(row=i, column=2, sticky="w", padx=(0, 12))
            autoajustar(e, 2)
            dif = ttk.Label(c, text="", style="Card.TLabel", width=12, anchor="e")
            dif.grid(row=i, column=3, sticky="e")
            var.trace_add("write", lambda *_a, f=forma: self._diferenca(f))
            self.vars[forma], self.difs[forma] = var, dif
            if i == 1:
                self.after(60, e.focus_set)
        self.total = ttk.Label(c, text="", style="Card.TLabel", font=(janela.app.familia, 11, "bold"))
        self.total.grid(row=len(NOMES) + 1, column=0, columnspan=4, sticky="w", pady=(8, 4))
        ttk.Label(c, text="Observações", style="CardSuave.TLabel").grid(row=len(NOMES) + 2, column=0, sticky="w")
        self.var_obs = tk.StringVar()
        ttk.Entry(c, textvariable=self.var_obs, width=46).grid(row=len(NOMES) + 3, column=0, columnspan=4, sticky="ew")
        rodape = ttk.Frame(self, style="Plano.TFrame")
        rodape.pack(fill="x", padx=12, pady=(0, 12))
        b_cancelar = ttk.Button(rodape, text="✖ Cancelar", command=self.destroy)
        b_cancelar.pack(side="right")
        ttk.Button(rodape, text="✔ Fechar o caixa", style="Primario.TButton", command=self.ok).pack(side="right", padx=8)
        b_cancelar.lift()  # o Tab passa primeiro no botão de fechar o caixa
        self.bind("<Escape>", lambda _e: self.destroy())
        for f in NOMES:
            self._diferenca(f)

    def _contado(self, forma):
        texto = self.vars[forma].get().strip()
        return None if not texto else para_numero(texto)

    def _diferenca(self, forma):
        total = 0.0
        for f in NOMES:
            try:
                v = self._contado(f)
            except ValueError:
                v = None
            d = 0.0 if v is None else round(v - self.resumo["esperado"][f], 2)
            total += d
            if f == forma or forma is None:
                self.difs[f].config(text="" if v is None else brl(d),
                                    foreground=COR["vermelho"] if d < -0.004 else COR["acento_escuro"] if d > 0.004 else "")
        self.total.config(text=f"Diferença total: {brl(total)}" + ("  (falta)" if total < -0.004 else "  (sobra)" if total > 0.004 else ""))

    def ok(self):
        try:
            contado = {f: self._contado(f) for f in NOMES}
        except ValueError:
            messagebox.showerror("Fechar caixa", "Valor inválido.", parent=self)
            return
        if contado["dinheiro"] is None and not messagebox.askyesno(
                "Fechar caixa", "O dinheiro não foi contado. Fechar considerando o valor esperado?", parent=self):
            return
        try:
            self.resultado = self.janela.app.api.fechar_caixa(self.resumo["caixa"]["id"], contado, self.var_obs.get().strip())
        except ErroApi as e:
            messagebox.showerror("Fechar caixa", str(e), parent=self)
            return
        self.destroy()

    def esperar(self):
        self.grab_set()
        self.wait_window(self)
        return self.resultado


class JanelaCaixa(Janela):
    AJUDA = "caixa"
    ATALHOS_TELA = [("F2", "Abrir caixa"), ("F3", "Suprimento"), ("F4", "Sangria"), ("F9", "Fechar caixa"), ("F5", "Atualizar")]

    def __init__(self, app):
        super().__init__(app, f"Caixa {numero_do_caixa()}", "860x580")
        self.resumo: dict | None = None
        self.barra([("🔓 Abrir caixa (F2)", self.abrir, "abrir"), ("＋ Suprimento (F3)", lambda: self.movimento("suprimento"), "sup"),
                    ("－ Sangria (F4)", lambda: self.movimento("sangria"), "sang"), ("🔒 Fechar caixa (F9)", self.fechar, "fechar"),
                    None, ("🖨 Imprimir resumo", self.imprimir, "imprimir"), ("⟳ Atualizar (F5)", self.atualizar, "atu"),
                    ("🗂 Caixas anteriores", self.anteriores, "ant")])
        self.situacao = ttk.Label(self, text="", font=(app.familia, 13, "bold"))
        self.situacao.pack(anchor="w", padx=16, pady=(0, 4))
        q, c = quadro(self, "Por forma de pagamento")
        q.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.grade = montar_grade(c, [("forma", "Forma", 160, "w", True), ("vendas", "Vendas", 110, "e", False),
                                      ("recebido", "Recebido de contas", 140, "e", False), ("pago", "Contas pagas", 110, "e", False),
                                      ("esperado", "Esperado no caixa", 140, "e", False)], height=7)
        self.grade.pack(fill="both", expand=True)
        q, c = quadro(self, "Sangrias e suprimentos")
        q.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.movs = montar_grade(c, [("hora", "Hora", 70, "center", False), ("tipo", "Tipo", 110, "w", False),
                                     ("valor", "Valor", 100, "e", False), ("motivo", "Observação", 200, "w", True),
                                     ("usuario", "Usuário", 110, "w", False)], height=5)
        self.movs.pack(fill="both", expand=True)
        self.rodape = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.rodape.pack(fill="x", padx=16, pady=(0, 10))
        self.bind("<F2>", lambda _e: self.abrir())
        self.bind("<F3>", lambda _e: self.movimento("suprimento"))
        self.bind("<F4>", lambda _e: self.movimento("sangria"))
        self.bind("<F9>", lambda _e: self.fechar())
        self.bind("<F5>", lambda _e: self.atualizar())
        self.atualizar()

    def atualizar(self):
        self.grade.delete(*self.grade.get_children())
        self.movs.delete(*self.movs.get_children())
        cx = caixa_atual(self.app)
        if cx is None:
            self.resumo = None
            self.situacao.config(text=f"Caixa {numero_do_caixa()} FECHADO", foreground=COR["vermelho"])
            self.rodape.config(text="Abra o caixa (F2) informando o troco inicial.")
            return
        try:
            self.resumo = r = self.app.api.caixa_resumo(cx["id"])
        except ErroApi as e:
            self.rodape.config(text=str(e))
            return
        self.situacao.config(text=f"Caixa {cx['numero']} ABERTO desde {cx['aberto_em'][8:10]}/{cx['aberto_em'][5:7]} "
                                  f"{cx['aberto_em'][11:16]} · {cx['aberto_por'] or ''} · troco inicial {brl(cx['troco_inicial'])}",
                             foreground=COR["acento_escuro"])
        for l in r["linhas"]:
            self.grade.insert("", "end", values=(l["nome"], brl(l["vendas"]), brl(l["recebido"]) if l["recebido"] else "",
                                                 brl(l["pago"]) if l["pago"] else "",
                                                 brl(l["esperado"]) if l["conferir"] else "a prazo (não entra)"))
        de_la = r.get("tecnobyte")
        if de_la:
            self.situacao.config(text=self.situacao.cget("text") + f"\nTecnobyte: {de_la['vendas']} venda(s), {brl(de_la['total'])} (já somadas)"
                                 + (f"\n{de_la['aviso']}" if de_la["aviso"] else ""), wraplength=820, justify="left")
        for m in r["movimentos"]:
            self.movs.insert("", "end", values=(m["quando"][11:16], m["tipo"].capitalize(), brl(m["valor"]), m["motivo"] or "",
                                                m["usuario"] or ""))
        self.rodape.config(text=f"{r['vendas']} venda(s) · total vendido {brl(r['total_vendido'])} · a prazo {brl(r['a_prazo'])} · "
                                f"suprimentos {brl(r['suprimentos'])} · sangrias {brl(r['sangrias'])} · "
                                f"dinheiro na gaveta {brl(r['esperado']['dinheiro'])}")

    def abrir(self):
        if self.resumo:
            messagebox.showinfo("Abrir caixa", "O caixa já está aberto.", parent=self)
            return None
        try:
            padrao = self.app.api.caixa_aberto(numero_do_caixa()).get("troco_padrao") or "0"
        except ErroApi:
            padrao = "0"
        novo = abrir_caixa(self.app, self, padrao)
        self.atualizar()
        return novo

    def movimento(self, tipo: str):
        if not self.resumo:
            messagebox.showinfo("Caixa", "Abra o caixa primeiro (F2).", parent=self)
            return None
        valor = simpledialog.askstring(tipo.capitalize(), "Valor:" if tipo == "suprimento" else
                                       f"Valor a retirar (há {brl(self.resumo['esperado']['dinheiro'])} em dinheiro):", parent=self)
        if not valor:
            return None
        motivo = simpledialog.askstring(tipo.capitalize(), "Observação (de quê, para onde):", parent=self) or ""
        try:
            novo = self.app.api.movimentar_caixa(self.resumo["caixa"]["id"], tipo, para_numero(valor), motivo)
        except (ValueError, ErroApi) as e:
            messagebox.showerror(tipo.capitalize(), str(e) or "Valor inválido.", parent=self)
            return None
        self.atualizar()
        return novo

    def fechar(self):
        if not self.resumo:
            messagebox.showinfo("Fechar caixa", "O caixa já está fechado.", parent=self)
            return None
        caixa_id = self.resumo["caixa"]["id"]
        r = DialogoFechar(self, self.resumo).esperar()
        if r is None:
            return None
        self.atualizar()
        messagebox.showinfo("Caixa fechado", f"Diferença: {brl(r['diferenca'])}", parent=self)
        if opcao("caixa_imprimir_fechamento"):
            self._imprimir(caixa_id)
        return r

    def _imprimir(self, caixa_id: int):
        try:
            arq = Path(tempfile.mkdtemp(prefix="opensac-")) / f"caixa-{caixa_id}.pdf"
            arq.write_bytes(self.app.api.pdf_caixa(caixa_id))
            imprimir_arquivo(arq)
        except (ErroApi, OSError) as e:
            messagebox.showerror("Imprimir", str(e), parent=self)

    def imprimir(self):
        if self.resumo:
            self._imprimir(self.resumo["caixa"]["id"])
        else:
            self.anteriores()

    def anteriores(self):
        """Lista dos últimos caixas (abertos e fechados) com a diferença; duplo clique imprime o resumo."""
        try:
            lista = self.app.api.caixas(numero_do_caixa())
        except ErroApi as e:
            messagebox.showerror("Caixas", str(e), parent=self)
            return None
        j = Janela(self.app, "Caixas anteriores", "720x420")
        j.AJUDA = "caixa"
        q, c = quadro(j)
        q.pack(fill="both", expand=True, padx=12, pady=(18, 12))
        g = montar_grade(c, [("id", "Nº", 60, "center", False), ("aberto", "Aberto em", 140, "center", False),
                             ("fechado", "Fechado em", 140, "center", False), ("troco", "Troco", 90, "e", False),
                             ("dif", "Diferença", 100, "e", False), ("quem", "Fechado por", 120, "w", True)])
        g.pack(fill="both", expand=True)
        for cx in lista:
            g.insert("", "end", iid=str(cx["id"]), values=(
                cx["id"], cx["aberto_em"].replace("T", " ")[:16], (cx["fechado_em"] or "aberto").replace("T", " ")[:16],
                brl(cx["troco_inicial"]), brl(cx["diferenca"]) if cx["diferenca"] is not None else "", cx["fechado_por"] or ""))
        g.bind("<Double-1>", lambda _e: g.selection() and self._imprimir(int(g.selection()[0])))
        return j
