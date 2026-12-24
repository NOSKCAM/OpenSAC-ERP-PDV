"""Cartões e Pix: tudo que foi vendido em crédito, débito e Pix, mês a mês, sem juros. Você marca o que já conferiu/recebeu."""
from datetime import date, timedelta
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, brl, montar_grade
from opensac_terminal.telas.registro import _data_tela

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
FORMAS = {"Todas": "", "Cartão de crédito": "credito", "Cartão de débito": "debito", "PIX": "pix"}
SITUACOES = {"Todos": "todos", "A receber": "pendente", "Recebidos": "recebido"}
NOME_FORMA = {"credito": "Crédito", "debito": "Débito", "pix": "PIX"}


def nome_do_mes(mes: str) -> str:
    return f"{MESES[int(mes[5:7]) - 1].capitalize()} de {mes[:4]}"


def mes_vizinho(mes: str, passo: int) -> str:
    d = date.fromisoformat(mes + "-01")
    d = (d + timedelta(days=32)).replace(day=1) if passo > 0 else (d - timedelta(days=1)).replace(day=1)
    return d.isoformat()[:7]


class JanelaCartoes(Janela):
    AJUDA = "cartoes"
    ATALHOS_TELA = [("PgUp / PgDn", "Mês anterior / seguinte"), ("Enter", "Marcar os selecionados como recebidos"), ("Esc", "Fechar")]

    def __init__(self, app):
        super().__init__(app, "Cartões e Pix (crédito, débito, Pix)", "1260x700")
        self.mes = date.today().isoformat()[:7]
        self.barra([("◀ Mês anterior", lambda: self.ir(-1), "ant"), ("Mês seguinte ▶", lambda: self.ir(1), "prox"), None,
                    ("✓ Marcar selecionados", self.marcar_selecionados, "ok"),
                    ("✓ Marcar o mês todo", self.marcar_mes, "mes"), ("✓ Tudo que já venceu", self.marcar_vencido, "venc"), None,
                    ("↺ Desfazer", self.desfazer, "des"), ("Sem plano…", self.sem_plano, "plano"), ("🖨 Imprimir…", self.imprimir, "imp")])
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12)
        self.rotulo_mes = ttk.Label(topo, text="", font=(app.familia, 14, "bold"))
        self.rotulo_mes.pack(side="left")
        self.cb_forma = ttk.Combobox(topo, state="readonly", width=17, values=list(FORMAS))
        self.cb_forma.current(0)
        self.cb_forma.pack(side="right")
        ttk.Label(topo, text="Forma").pack(side="right", padx=6)
        self.cb_sit = ttk.Combobox(topo, state="readonly", width=11, values=list(SITUACOES))
        self.cb_sit.current(0)
        self.cb_sit.pack(side="right", padx=(0, 14))
        ttk.Label(topo, text="Mostrar").pack(side="right", padx=6)
        for cb in (self.cb_forma, self.cb_sit):
            cb.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        self.resumo = ttk.Label(self, text="", style="Suave.TLabel", wraplength=1050, justify="left")
        self.resumo.pack(fill="x", padx=12, pady=(4, 6))
        self.abas = ttk.Notebook(self)
        self.abas.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        a1, a2 = ttk.Frame(self.abas), ttk.Frame(self.abas)
        self.abas.add(a1, text="  Repasses do mês  ")
        self.abas.add(a2, text="  Mês a mês  ")
        self.arvore = montar_grade(a1, [
            ("venda", "Venda", 60, "e", False), ("data", "Data", 90, "center", False), ("cliente", "Cliente", 150, "w", True), ("forma", "Forma", 130, "w", False),
            ("parc", "Parc.", 50, "center", False), ("bruto", "Bruto", 90, "e", False), ("taxa", "Taxa", 75, "e", False),
            ("liquido", "Líquido", 90, "e", False), ("previsto", "Vence", 90, "center", False), ("sit", "Situação", 145, "w", False),
            ("comprovante", "Comprovante", 105, "w", False), ("autorizacao", "Autorização", 100, "w", False)],
            selectmode="extended")
        self.arvore.tag_configure("atrasado", foreground="#c62828")
        self.arvore.tag_configure("recebido", foreground="#2e7d32")
        self.arvore.pack(fill="both", expand=True, pady=(6, 4))
        self.semanas = montar_grade(a1, [("sem", "Semana", 220, "w", True), ("liq", "Total líq.", 130, "e", False),
                                         ("pend", "Falta marcar", 130, "e", False)])
        self.semanas.configure(height=5)
        self.semanas.pack(fill="x", pady=(0, 6))
        self.meses = montar_grade(a2, [
            ("mes", "Mês", 120, "w", True), ("vendido", "Vendido", 120, "e", False), ("credito", "Crédito", 100, "e", False),
            ("debito", "Débito", 100, "e", False), ("pix", "PIX", 100, "e", False), ("taxa", "Taxa maq.", 110, "e", False),
            ("liquido", "Total líq.", 120, "e", False), ("recebido", "Já recebido", 120, "e", False), ("pendente", "Falta marcar", 120, "e", False)])
        self.meses.tag_configure("falta", foreground="#c62828")
        self.meses.tag_configure("total", font=(app.familia, 10, "bold"))
        self.meses.pack(fill="both", expand=True, pady=6)
        ttk.Label(a2, text="“Vendido” é pela data da venda. “Total líq.”, “Já recebido” e “Falta marcar” são pela data de vencimento (igual à da venda, se você não configurou prazo).",
                  style="Suave.TLabel").pack(anchor="w", pady=(0, 6))
        self.bind("<Prior>", lambda _e: self.ir(-1))
        self.bind("<Next>", lambda _e: self.ir(1))
        self.arvore.bind("<Return>", lambda _e: self.marcar_selecionados())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.carregar()
        self.after(200, self._avisar_sem_plano)

    def _avisar_sem_plano(self):
        """Como no original: com o plano (taxa por bandeira) em uso, avisa ao abrir se ficou cartão sem ele."""
        if not self.winfo_exists():
            return
        try:
            n = len(self.app.api.cartoes_sem_plano()) if self.app.api.bandeiras()["por_bandeira"] else 0
        except ErroApi:
            return
        if n and messagebox.askyesno("Cartões", f"{n} pagamento(s) de cartão sem plano. Deseja resolvê-los agora?", parent=self):
            self.sem_plano()

    def sem_plano(self):
        from opensac_terminal.telas.cartoes_sem_plano import JanelaCartoesSemPlano
        return JanelaCartoesSemPlano(self.app, ao_mudar=lambda: self.winfo_exists() and self.carregar())

    # ---------- dados ----------
    def ir(self, passo: int):
        self.mes = mes_vizinho(self.mes, passo)
        self.carregar()

    def carregar(self):
        forma, sit = FORMAS[self.cb_forma.get()], SITUACOES[self.cb_sit.get()]
        try:
            d = self.app.api.cartoes(self.mes, forma, sit)
            meses = self.app.api.cartoes_meses()
        except ErroApi as e:
            messagebox.showerror("Cartões", str(e), parent=self)
            return
        self.rotulo_mes.config(text=nome_do_mes(self.mes))
        r = d["resumo"]
        self.resumo.config(text=(f"Total do mês: {brl(r['liquido'])} ({brl(r['bruto'])} − {brl(r['taxa'])} de taxa da maquininha)   ·   "
                                 f"Já conferido/recebido: {brl(r['recebido'])}   ·   Falta conferir: {brl(r['pendente'])}"
                                 + (f"   ·   VENCIDOS sem marcar: {brl(r['atrasado'])}" if r["atrasado"] else "") + f"   ·   {r['qtd']} repasse(s)"))
        self.arvore.delete(*self.arvore.get_children())
        for l in d["linhas"]:
            tag = "recebido" if l["recebido_em"] else "atrasado" if l["atrasado"] else ""
            sit_txt = f"Recebido {_data_tela(l['recebido_em'])}" if l["recebido_em"] else "ATRASADO" if l["atrasado"] else "A receber"
            self.arvore.insert("", "end", iid=str(l["id"]), tags=(tag,), values=(
                l["venda_id"], _data_tela(l["venda_data"]), l["cliente"], " ".join(x for x in (NOME_FORMA[l["forma"]], l.get("bandeira")) if x), f"{l['parcela']}/{l['parcelas']}", brl(l["bruto"]),
                brl(l["taxa_operadora"]), brl(l["liquido"]), _data_tela(l["previsto"]), sit_txt,
                l.get("comprovante") or "", l.get("autorizacao") or ""))
        self.semanas.delete(*self.semanas.get_children())
        for s in d["semanas"]:
            self.semanas.insert("", "end", values=(s["semana"], brl(s["liquido"]), brl(s["pendente"])))
        self.meses.delete(*self.meses.get_children())
        soma = {k: round(sum(m[k] for m in meses), 2) for k in ("vendido", "credito", "debito", "pix", "taxa", "liquido", "recebido", "pendente")}
        if meses:
            self.meses.insert("", "end", tags=("total",), values=("TOTAL (12 meses)", *[brl(soma[k]) for k in (
                "vendido", "credito", "debito", "pix", "taxa", "liquido", "recebido", "pendente")]))
        for m in reversed(meses):
            self.meses.insert("", "end", tags=("falta" if m["pendente"] and m["mes"] < date.today().isoformat()[:7] else "",), values=(
                nome_do_mes(m["mes"]), brl(m["vendido"]), brl(m["credito"]), brl(m["debito"]), brl(m["pix"]), brl(m["taxa"]),
                brl(m["liquido"]), brl(m["recebido"]), brl(m["pendente"])))

    # ---------- ações ----------
    def _executar(self, texto: str, funcao, *args, **kw) -> bool:
        try:
            n = funcao(*args, **kw)
        except ErroApi as e:
            messagebox.showinfo("Cartões", str(e), parent=self)
            return False
        self.carregar()
        messagebox.showinfo("Cartões", f"{n} repasse(s) {texto}.", parent=self)
        return True

    def marcar_selecionados(self) -> bool:
        ids = [int(i) for i in self.arvore.selection()]
        if not ids:
            messagebox.showinfo("Cartões", "Selecione os repasses na lista (Ctrl ou Shift para vários).", parent=self)
            return False
        return self._executar("marcado(s) como recebido(s)", self.app.api.cartoes_receber, ids=ids)

    def marcar_mes(self) -> bool:
        forma = FORMAS[self.cb_forma.get()]
        if not messagebox.askyesno("Cartões", f"Marcar TODOS os repasses a receber de {nome_do_mes(self.mes)} como recebidos"
                                   + (f" ({self.cb_forma.get()})" if forma else "") + "?\nConfira o extrato da operadora antes.", parent=self):
            return False
        return self._executar("marcado(s) como recebido(s)", self.app.api.cartoes_receber, mes=self.mes, forma=forma)

    def marcar_vencido(self) -> bool:
        forma = FORMAS[self.cb_forma.get()]
        if not messagebox.askyesno("Cartões", "Marcar como recebido tudo que já passou da data prevista (até hoje)?", parent=self):
            return False
        return self._executar("marcado(s) como recebido(s)", self.app.api.cartoes_receber, forma=forma, ate=date.today().isoformat())

    def desfazer(self) -> bool:
        ids = [int(i) for i in self.arvore.selection()]
        if not ids:
            messagebox.showinfo("Cartões", "Selecione os repasses que quer voltar para “a receber”.", parent=self)
            return False
        return self._executar("voltaram para “a receber” (Pix não volta: cai na hora)", self.app.api.cartoes_desfazer, ids)

    def imprimir(self):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        j = JanelaRelatorios(self.app, "repasses_cartao")
        j.update_idletasks()
        ini = date.fromisoformat(self.mes + "-01")
        fim = (ini + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        j.var_de.set(ini.strftime("%d/%m/%Y"))
        j.var_ate.set(fim.strftime("%d/%m/%Y"))
        j.gerar()
