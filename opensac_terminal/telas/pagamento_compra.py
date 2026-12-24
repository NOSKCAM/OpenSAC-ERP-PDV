"""Concluir a compra (F2): formas de pagamento, como na venda. Dinheiro pergunta se saiu do caixa aberto deste
computador (vira sangria) ou de onde veio; a prazo vira contas a pagar; o que faltar deixa a compra não concluída."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from opensac_terminal.telas.base import (
    Grade,
    Janela,
    autoajustar,
    brl,
    para_numero,
    quadro,
)

FORMAS = {"Dinheiro": "dinheiro", "PIX": "pix", "Cartão de débito": "debito", "Cartão de crédito": "credito",
          "Cheque à vista": "cheque", "Cheque pré-datado (contas a pagar)": "cheque_pre",
          "A prazo (contas a pagar)": "crediario", "Outra forma": "outros"}
NOMES = {v: k for k, v in FORMAS.items()}
A_PRAZO = {"crediario", "cheque_pre"}


class DialogoPagamentoCompra(Janela):
    """resultado: lista de {forma, valor, parcelas, origem} ou None (cancelou)."""
    AJUDA = "compras"

    def __init__(self, pai, app, total: float, ja_pago: float = 0.0, caixa_id: int | None = None,
                 de_que: str = "da compra"):
        super().__init__(app, f"Pagamento {de_que}", "760x500")
        self.de_que = de_que
        self.transient(pai)
        self.total, self.ja_pago, self.caixa_id = round(total, 2), round(ja_pago, 2), caixa_id
        self.pagamentos: list[dict] = []
        self.resultado: list[dict] | None = None
        ttk.Label(self, text=f"Total {de_que} {brl(self.total)}" + (f"   ·   já pago {brl(self.ja_pago)}" if self.ja_pago else ""),
                  font=(app.familia, 12, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        q, linha = quadro(self, "Forma de pagamento")
        q.pack(fill="x", padx=12, pady=4)
        for col, texto in enumerate(("Forma", "Valor", "Parcelas")):
            ttk.Label(linha, text=texto, style="CardSuave.TLabel").grid(row=0, column=col, sticky="w", padx=(0, 10))
        self.cb_forma = ttk.Combobox(linha, state="readonly", values=list(FORMAS), width=34)
        self.cb_forma.current(0)
        self.cb_forma.grid(row=1, column=0, padx=(0, 10))
        self.cb_forma.bind("<<ComboboxSelected>>", lambda _e: self._forma_mudou())
        self.var_valor, self.var_parcelas = tk.StringVar(), tk.StringVar(value="1")
        self.e_valor = ttk.Entry(linha, textvariable=self.var_valor, width=12)
        autoajustar(self.e_valor, 2)
        self.e_valor.grid(row=1, column=1, padx=(0, 10))
        self.sp_parcelas = ttk.Spinbox(linha, from_=1, to=48, textvariable=self.var_parcelas, width=4, state="disabled")
        self.sp_parcelas.grid(row=1, column=2, padx=(0, 10))
        ttk.Button(linha, text="＋ Adicionar", command=self.adicionar_da_tela).grid(row=1, column=3)
        self.e_valor.bind("<Return>", lambda _e: self.adicionar_da_tela())
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", side="bottom", padx=12, pady=(4, 12))
        ttk.Button(rodape, text="✕ Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="✓ Concluir (F2)", style="Primario.TButton", command=self.concluir).pack(side="right", padx=8)
        ttk.Button(rodape, text="Remover pagamento", command=self.remover).pack(side="left")
        self.rotulo_conta = ttk.Label(self, text="", font=(app.familia, 11, "bold"), anchor="e")
        self.rotulo_conta.pack(fill="x", side="bottom", padx=14)
        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True, padx=12, pady=4)
        self.grade = Grade(corpo, columns=("forma", "valor", "parcelas", "origem"), show="headings", height=5)
        for col, texto, larg, anc in (("forma", "Forma", 220, "w"), ("valor", "Valor", 100, "e"), ("parcelas", "Parcelas", 70, "e"),
                                      ("origem", "De onde veio", 260, "w")):
            self.grade.heading(col, text=texto, anchor=anc)
            self.grade.column(col, width=larg, anchor=anc, stretch=col == "origem")
        self.grade.pack(fill="both", expand=True)
        self.bind("<F2>", lambda _e: (self.concluir(), "break")[1])
        self._atualizar()
        self.e_valor.focus_set()

    def falta(self) -> float:
        return round(self.total - self.ja_pago - sum(p["valor"] for p in self.pagamentos), 2)

    def _forma_mudou(self):
        self.sp_parcelas.configure(state="normal" if FORMAS[self.cb_forma.get()] in A_PRAZO else "disabled")

    def _atualizar(self):
        self.grade.delete(*self.grade.get_children())
        for p in self.pagamentos:
            origem = "caixa aberto deste computador" if p.get("origem") == "caixa" else p.get("origem", "")
            self.grade.insert("", "end", values=(NOMES[p["forma"]], brl(p["valor"]), p["parcelas"] if p["forma"] in A_PRAZO else "", origem))
        falta = self.falta()
        pago = round(sum(p["valor"] for p in self.pagamentos), 2)
        self.rotulo_conta.config(text=f"Pagamentos: {brl(pago)}   Resto: {brl(max(0.0, falta))}   Troco: {brl(max(0.0, -falta))}")
        self.var_valor.set(f"{max(falta, 0):.2f}".replace(".", ",") if falta > 0 else "")

    def _origem_do_dinheiro(self) -> str | None:
        """Pergunta de onde saiu o dinheiro: caixa aberto (vira sangria) ou outro lugar (digitado)."""
        if self.caixa_id and messagebox.askyesno(
                "Pagamento em dinheiro", "O dinheiro saiu do caixa aberto deste computador?\n\n"
                "Sim: ele sai do caixa automaticamente (como uma sangria).\nNão: você diz de onde veio.", parent=self):
            return "caixa"
        aviso = "" if self.caixa_id else "O caixa deste computador está fechado.\n\n"
        origem = simpledialog.askstring("Pagamento em dinheiro", f"{aviso}De onde veio o dinheiro deste pagamento?\n"
                                        "(ex.: cofre, conta do banco, dinheiro do dono)", parent=self)
        if origem is None:
            return None
        if not origem.strip():
            messagebox.showinfo("Pagamento em dinheiro", "Diga de onde veio o dinheiro.", parent=self)
            return None
        return origem.strip()

    def adicionar(self, forma: str, valor: float, parcelas: int = 1, origem: str | None = None) -> bool:
        if valor <= 0:
            messagebox.showinfo("Pagamento", "Informe um valor maior que zero.", parent=self)
            return False
        if valor > self.falta() + 0.005 and forma != "dinheiro":
            messagebox.showinfo("Pagamento", f"Falta só {brl(max(self.falta(), 0))}. Troco só no dinheiro.", parent=self)
            return False
        if forma == "dinheiro" and origem is None:
            origem = self._origem_do_dinheiro()
            if origem is None:
                return False
        self.pagamentos.append({"forma": forma, "valor": round(valor, 2), "parcelas": max(1, int(parcelas)),
                                "origem": origem or ""})
        self._atualizar()
        return True

    def adicionar_da_tela(self) -> bool:
        try:
            valor = para_numero(self.var_valor.get())
            parcelas = int(self.var_parcelas.get() or 1)
        except ValueError:
            messagebox.showinfo("Pagamento", "Valor ou parcelas inválido.", parent=self)
            return False
        return self.adicionar(FORMAS[self.cb_forma.get()], valor, parcelas)

    def remover(self):
        sel = self.grade.selection()
        if sel:
            del self.pagamentos[self.grade.index(sel[0])]
            self._atualizar()

    def concluir(self) -> bool:
        falta = self.falta()
        if falta > 0.005 and messagebox.askyesno(
                "Pagamento", f"Ainda faltam {brl(falta)}.\n\nInformar outra forma de pagamento?\n"
                + ("(Não: a compra fica não concluída, com o que já foi pago, e o estoque só entra quando terminar de pagar.)"
                   if self.de_que == "da compra" else "(Não: o transporte fica não concluído, com o que já foi pago.)"),
                parent=self):
            return False
        self.resultado = list(self.pagamentos)
        self.destroy()
        return True
