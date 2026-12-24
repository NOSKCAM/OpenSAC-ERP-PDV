"""Transporte da compra: modalidade do frete, transportadora e pagamento à parte (como no original)."""
from __future__ import annotations

from tkinter import messagebox, ttk

from opensac_core.transporte_compra import (
    A_PARTE,
    COM_TRANSPORTADORA,
    MODALIDADES,
    SEM_OCORRENCIA,
)
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, brl, montar_grade, quadro
from opensac_terminal.telas.caixa import caixa_atual
from opensac_terminal.telas.pagamento_compra import NOMES, DialogoPagamentoCompra

AVISO_VAZIO = "A modalidade escolhida diz se o valor do transporte fica dentro do total da compra ou é pago à parte."
AVISO_A_PARTE = "O valor do transporte NÃO entra no total da compra: é pago à parte, aqui nesta tela."
AVISO_DENTRO = "O valor do transporte está dentro do total da compra."


class JanelaTransporteCompra(Janela):
    AJUDA = "compras"
    ATALHOS_TELA = [("F2", "Pagar e concluir o transporte"), ("Shift + F2", "Estornar o transporte"), ("Ctrl + S", "Salvar"), ("Esc", "Fechar")]

    def __init__(self, app, compra: dict, ao_mudar=None):
        super().__init__(app, f"Transporte da compra nº {compra['id']}", "760x600")
        self.minsize(720, 560)
        self.compra, self.ao_mudar = compra, ao_mudar
        try:
            self.transportadoras = app.api.localizar_pessoas("transportador")
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            self.transportadoras = []
        gravado = compra.get("transporte") or {}
        if gravado.get("transportador_id") and gravado["transportador_id"] not in [t["id"] for t in self.transportadoras]:
            self.transportadoras.append({"id": gravado["transportador_id"], "nome": gravado["transportador"]})  # ficou inativa depois
        q, c = quadro(self, "Compra", padding=8)
        q.pack(fill="x", padx=12, pady=(18, 4))
        ttk.Label(c, style="Card.TLabel", text=f"Fornecedor: {compra.get('fornecedor') or '—'}    Nota: {compra.get('documento') or '—'}    "
                                               f"Entrada: {'/'.join(reversed(compra['data'].split('-')))}").pack(anchor="w")
        q, c = quadro(self, "Transporte", padding=8)
        q.pack(fill="x", padx=12, pady=4)
        ttk.Label(c, text="Modalidade de frete", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.cb_modalidade = ttk.Combobox(c, state="readonly", width=36, values=[f"{k} · {n}" for k, n in MODALIDADES.items()])
        self.cb_modalidade.grid(row=1, column=0, sticky="w", padx=(0, 12))
        self.cb_modalidade.bind("<<ComboboxSelected>>", lambda _e: self._modalidade_mudou())
        ttk.Label(c, text="Transportadora", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w")
        self.cb_transportadora = ttk.Combobox(c, state="readonly", width=38, values=["", *(f"{t['id']} · {t['nome']}" for t in self.transportadoras)])
        self.cb_transportadora.grid(row=1, column=1, sticky="ew")
        self.cb_transportadora.bind("<<ComboboxSelected>>", lambda _e: self._endereco())
        c.columnconfigure(1, weight=1)
        self.rotulo_endereco = ttk.Label(c, style="CardSuave.TLabel", wraplength=680)
        self.rotulo_endereco.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.rotulo_aviso = ttk.Label(c, style="Card.TLabel", wraplength=680)
        self.rotulo_aviso.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        rodape = ttk.Frame(self, padding=(12, 4, 12, 12))
        rodape.pack(fill="x", side="bottom")
        self.bt_pagar = ttk.Button(rodape, text="✓ Pagar e concluir (F2)", style="Primario.TButton", command=self.concluir)
        self.bt_estornar = ttk.Button(rodape, text="Estornar", command=self.estornar)
        self.bt_salvar = ttk.Button(rodape, text="Salvar (Ctrl+S)", command=self.salvar)
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        for b in (self.bt_pagar, self.bt_salvar):
            b.pack(side="right", padx=(0, 8))
        self.bt_estornar.pack(side="left")
        self.rotulo_conta = ttk.Label(self, font=(app.familia, 11, "bold"), anchor="e")
        self.rotulo_conta.pack(fill="x", side="bottom", padx=14)
        q, c = quadro(self, "Pagamentos do transporte", padding=8)
        q.pack(fill="both", expand=True, padx=12, pady=4)
        self.grade = montar_grade(c, [("forma", "Forma", 220, "w", True), ("valor", "Valor", 110, "e", False),
                                      ("parcelas", "Parcelas", 70, "e", False), ("origem", "De onde veio", 200, "w", False)])
        self.grade.pack(fill="both", expand=True)
        self.bind("<F2>", lambda _e: (self.concluir(), "break")[1])
        self.bind("<Shift-F2>", lambda _e: (self.estornar(), "break")[1])
        self.bind("<Control-s>", lambda _e: (self.salvar(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self._mostrar(compra.get("transporte"))

    @property
    def transporte(self) -> dict | None:
        return self.compra.get("transporte")

    def modalidade(self) -> int:
        return self.cb_modalidade.current() + 1  # a lista segue a ordem 1..6; 0 = nada escolhido

    def _transportador(self) -> int | None:
        i = self.cb_transportadora.current()
        return self.transportadoras[i - 1]["id"] if i > 0 else None

    def _mostrar(self, t: dict | None) -> None:
        """Põe na tela o que está gravado (None = compra sem dados de transporte)."""
        self.compra["transporte"] = t
        if t:
            self.cb_modalidade.current(t["modalidade"] - 1)
        else:
            self.cb_modalidade.set("")
        ids = [x["id"] for x in self.transportadoras]
        self.cb_transportadora.current(ids.index(t["transportador_id"]) + 1 if t and t["transportador_id"] in ids else 0)
        self.grade.delete(*self.grade.get_children())
        for p in (t or {}).get("pagamentos", []):
            origem = "caixa aberto deste computador" if p["origem"] == "caixa" else p["origem"] or ""
            self.grade.insert("", "end", values=(NOMES.get(p["forma"], p["forma"]), brl(p["valor"]), p["parcelas"] if p["parcelas"] > 1 else "", origem))
        self._atualizar()

    def _modalidade_mudou(self) -> None:
        if self.modalidade() not in COM_TRANSPORTADORA:
            self.cb_transportadora.current(0)
        self._atualizar()

    def _endereco(self) -> None:
        t = next((x for x in self.transportadoras if x["id"] == self._transportador()), None) or {}
        partes = [t.get(k) for k in ("endereco", "bairro", "localidade", "telefones") if t.get(k)]
        self.rotulo_endereco.config(text=" · ".join(str(p) for p in partes))

    def _atualizar(self) -> None:
        m, t = self.modalidade(), self.transporte or {}
        pago, a_parte = t.get("pago", 0.0), m in A_PARTE
        total = round((self.compra.get("frete") or 0) + (self.compra.get("outros") or 0), 2)
        travado = bool(t.get("concluido") or pago)
        self.cb_modalidade.config(state="disabled" if travado else "readonly")
        self.cb_transportadora.config(state="readonly" if m in COM_TRANSPORTADORA and not travado else "disabled")
        self.rotulo_aviso.config(text=AVISO_VAZIO if not m else AVISO_A_PARTE if a_parte else AVISO_DENTRO if m != SEM_OCORRENCIA else
                                 "Sem ocorrência: a compra fica sem dados de transporte.")
        resto = max(round(total - pago, 2), 0) if a_parte else 0
        situacao = "   Concluído: " + ("Sim" if t.get("concluido") else "Não") if a_parte else ""
        self.rotulo_conta.config(text=f"Frete + outros valores: {brl(total)}" + (f"   Pago: {brl(pago)}   Resto: {brl(resto)}" if a_parte else "") + situacao)
        self.bt_pagar.state(["!disabled" if a_parte and not t.get("concluido") else "disabled"])
        self.bt_estornar.state(["!disabled" if travado else "disabled"])
        self.bt_salvar.state(["disabled" if travado else "!disabled"])
        self._endereco()

    def _mudou(self, compra: dict | None = None) -> None:
        self.compra = compra or self.app.api.compra(self.compra["id"])
        self._mostrar(self.compra.get("transporte"))
        if self.ao_mudar:
            self.ao_mudar(self.compra)

    def salvar(self) -> bool:
        m = self.modalidade()
        if not m:
            messagebox.showinfo(self.title(), "Escolha a modalidade de frete.", parent=self)
            return False
        if (self.transporte or {}).get("concluido"):
            return False
        if m not in COM_TRANSPORTADORA and (self.transporte or {}).get("transportador_id") and not messagebox.askyesno(
                self.title(), "Esta modalidade não tem transportadora. Retirar a transportadora informada?", parent=self):
            return False
        try:
            self.app.api.salvar_transporte(self.compra["id"], m, self._transportador())
            self._mudou()
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return False
        return True

    def concluir(self, pagamentos: list | None = None) -> bool:
        """F2: grava o transporte, escolhe as formas de pagamento e conclui. Faltando pagar, fica não concluído."""
        if self.modalidade() not in A_PARTE or (self.transporte or {}).get("concluido"):
            return False
        if self.modalidade() in COM_TRANSPORTADORA and self._transportador() is None:
            messagebox.showinfo(self.title(), "Informe a transportadora.", parent=self)
            return False
        if not (self.transporte or {}).get("pago") and not self.salvar():
            return False
        aberto = caixa_atual(self.app)
        caixa_id = aberto["id"] if aberto else None
        t = self.transporte
        if pagamentos is None:
            pagamentos = []
            if t["resto"] > 0:
                dlg = DialogoPagamentoCompra(self, self.app, t["total"], t["pago"], caixa_id, "do transporte")
                self.wait_window(dlg)
                if dlg.resultado is None:
                    return False
                pagamentos = dlg.resultado
        try:
            r = self.app.api.concluir_transporte(self.compra["id"], pagamentos, caixa_id)
            self._mudou()
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return False
        troco = f" Troco: {brl(r['troco'])}." if r["troco"] else ""
        messagebox.showinfo(self.title(), f"Transporte concluído.{troco}" if r["concluido"] else
                            f"O transporte ficou NÃO CONCLUÍDO: faltam {brl(r['resto'])}.", parent=self)
        return r["concluido"]

    def estornar(self) -> bool:
        if not (self.transporte or {}).get("pago") and not (self.transporte or {}).get("concluido"):
            return False
        if not messagebox.askyesno(self.title(), "Estornar este transporte? A conta a pagar da transportadora é excluída e o dinheiro "
                                                 "que saiu do caixa volta.", parent=self):
            return False
        aberto = caixa_atual(self.app)
        try:
            avisos = self.app.api.estornar_transporte(self.compra["id"], aberto["id"] if aberto else None)
            self._mudou()
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return False
        if avisos:
            messagebox.showinfo(self.title(), "Transporte estornado.\n\n" + "\n".join(avisos), parent=self)
        return True
