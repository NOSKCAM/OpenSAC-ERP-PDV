"""Contas a receber e a pagar (e as Contas do cliente/fornecedor).

Lista com filtros (em aberto, recebidas, todas; cliente; vencimento; documento), juro do dia e atraso,
conta lançada à mão, receber/pagar (parcial gera restante ou dá desconto), estorno, parcelamento com as
parcelas acertadas à mão, juro em lote, itens da venda/compra que gerou a conta, formulários e relatórios.
"""
import tempfile
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from opensac_core.dinheiro import dividir, num_txt
from opensac_terminal.cliente import ErroApi
from opensac_terminal.opcoes_locais import opcao
from opensac_terminal.telas.bancario import _iso, _tela
from opensac_terminal.telas.base import (
    COR,
    Janela,
    botoes_ok_cancelar,
    brl,
    imprimir_arquivo,
    ligar_ficha_produto,
    montar_grade,
    para_numero,
    quadro,
)

SITUACOES = {"Em aberto": "abertas", "Recebidas": "recebidas", "Todas": "todas"}
SITUACOES_PAGAR = {"Em aberto": "abertas", "Pagas": "recebidas", "Todas": "todas"}
FORMAS_RECEBER = {"Dinheiro": "dinheiro", "Pix": "pix", "Cartão de débito": "debito", "Cartão de crédito": "credito",
                  "Cheque": "cheque", "Depósito": "deposito", "Transferência": "transferencia"}


def _papel(tipo: str) -> str:
    return "cliente" if tipo == "receber" else "fornecedor"


def _rotulo(tipo: str) -> str:
    return "Cliente" if tipo == "receber" else "Fornecedor"


def _iso_ou_vazio(texto: str) -> str:
    return _iso(texto) if texto.strip() else ""


def _dinheiro(v) -> str:
    return brl(v or 0).replace("R$ ", "")


def _pdf(dados: bytes, nome: str) -> None:
    arq = Path(tempfile.mkdtemp(prefix="opensac-")) / nome
    arq.write_bytes(dados)
    imprimir_arquivo(arq)


class _Dialogo(tk.Toplevel):
    """Janelinha modal com corpo em quadro e botões OK/Cancelar; `resultado` fica None se cancelar."""

    def __init__(self, pai, titulo: str):
        super().__init__(pai)
        self.title(titulo)
        self.transient(pai)
        self.configure(background=COR["fundo"])
        self.resultado = None
        self._vars: list[tk.StringVar] = []  # o Tk esquece o texto de variáveis sem dono
        self.q, self.c = quadro(self)
        self.q.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        rodape = ttk.Frame(self, style="Plano.TFrame")
        rodape.pack(fill="x", padx=12, pady=(0, 12))
        botoes_ok_cancelar(rodape, self.ok, self.destroy)
        self.bind("<Escape>", lambda _e: self.destroy())

    def campo(self, linha, coluna, rotulo, inicial="", largura=12, span=1, so_leitura=False):
        ttk.Label(self.c, text=rotulo, style="CardSuave.TLabel").grid(row=linha, column=coluna, columnspan=span,
                                                                       sticky="w", padx=(0, 10))
        var = tk.StringVar(value=inicial)
        self._vars.append(var)
        e = ttk.Entry(self.c, textvariable=var, width=largura, state="readonly" if so_leitura else "normal")
        e.grid(row=linha + 1, column=coluna, columnspan=span, sticky="ew", padx=(0, 10), pady=(0, 8))
        return var, e

    def ok(self):
        raise NotImplementedError

    def esperar(self):
        self.grab_set()
        self.wait_window(self)
        return self.resultado


class DialogoPeriodoRecibo(_Dialogo):
    """Dia (ou período) dos recebimentos que entram num recibo só."""

    def __init__(self, pai, so_um_dia: bool):
        super().__init__(pai, "Recibo de uma data" if so_um_dia else "Recibo de um período")
        hoje = date.today()
        self.v_de, e = self.campo(0, 0, "Data" if so_um_dia else "De", (hoje if so_um_dia else hoje.replace(day=1)).strftime("%d/%m/%Y"), 11)
        self.v_ate = None if so_um_dia else self.campo(0, 1, "Até", hoje.strftime("%d/%m/%Y"), 11)[0]
        self.bind("<Return>", lambda _e: self.ok())
        e.focus_set()

    def ok(self):
        try:
            de = _iso_ou_vazio(self.v_de.get())
            ate = _iso_ou_vazio(self.v_ate.get()) if self.v_ate else de
        except (ValueError, IndexError):
            de = ate = ""
        if not de or not ate or de > ate:
            messagebox.showinfo(self.title(), "Data inválida: use DD/MM/AAAA.", parent=self)
            return
        self.resultado = (de, ate)
        self.destroy()


class DialogoAcrescimos(_Dialogo):
    """Frete, seguro e outras despesas da venda (somam ao total; vão para o original como VALORFRETE/SEGURO/DESPESAS)."""
    AJUDA = "venda"

    def __init__(self, pai, atuais: dict | None = None):
        super().__init__(pai, "Frete, seguro e despesas")
        a = atuais or {}
        self.vars = {}
        for col, (chave, rotulo) in enumerate((("frete", "Frete (R$)"), ("seguro", "Seguro (R$)"), ("despesas", "Outras despesas (R$)"))):
            self.vars[chave], e = self.campo(0, col, rotulo, brl(a.get(chave) or 0).replace("R$", "").strip(), 12)
            if col == 0:
                e.focus_set()
                e.select_range(0, "end")
        self.bind("<Return>", lambda _e: self.ok())

    def ok(self):
        try:
            valores = {k: round(para_numero(v.get() or "0"), 2) for k, v in self.vars.items()}
        except ValueError:
            messagebox.showwarning("Frete e despesas", "Valor inválido.", parent=self)
            return
        if any(x < 0 for x in valores.values()):
            messagebox.showwarning("Frete e despesas", "Os valores não podem ser negativos.", parent=self)
            return
        self.resultado = valores
        self.destroy()


class DialogoConta(_Dialogo):
    """Nova conta lançada à mão, ou alterar uma (recebida/paga só muda observação e juro)."""

    def __init__(self, janela, tipo: str, conta: dict | None = None, parte: dict | None = None):
        super().__init__(janela, ("Alterar" if conta else "Nova") + (" conta a receber" if tipo == "receber" else " conta a pagar"))
        self.janela, self.tipo, self.conta = janela, tipo, conta
        c = conta or {}
        travada = bool(c and (c.get("quitado") or (c.get("pago") or 0) > 0))
        self.v_parte, e_parte = self.campo(0, 0, _rotulo(tipo), c.get("parte") or (parte or {}).get("id") or "", 7, so_leitura=travada)
        ttk.Button(self.c, text="…", width=2, style="Mini.TButton", command=self.localizar).grid(row=1, column=1, sticky="w")
        self.l_nome = ttk.Label(self.c, text=c.get("nome") or (parte or {}).get("nome") or "", style="Caixa.TLabel", width=30)
        self.l_nome.grid(row=1, column=2, columnspan=3, sticky="ew", pady=(0, 8))
        self.v_doc, _ = self.campo(2, 0, "Documento", c.get("documento") or "", 14, span=2, so_leitura=travada)
        self.v_parcela, _ = self.campo(2, 2, "Parcela", c.get("parcela") or 1, 6, so_leitura=travada)
        self.v_emissao, _ = self.campo(4, 0, "Emissão", _tela(c.get("emissao") or date.today().isoformat()), 11, span=2,
                                       so_leitura=travada)
        self.v_venc, _ = self.campo(4, 2, "Vencimento", _tela(c.get("vencimento") or ""), 11, so_leitura=travada)
        self.v_valor, _ = self.campo(4, 3, "Valor", _dinheiro(c["valor"]) if c else "", 12, so_leitura=travada)
        self.v_juro, _ = self.campo(4, 4, "Juro (% ao mês)", f"{num_txt(c.get('juro_mensal') or 0)}".replace(".", ","), 8)
        self.v_obs, _ = self.campo(6, 0, "Observações", c.get("observacao") or "", 40, span=5)
        if travada:
            ttk.Label(self.c, text="Conta já " + ("recebida" if tipo == "receber" else "paga") +
                      ": só observação e juro podem mudar.", style="CardSuave.TLabel").grid(row=8, column=0, columnspan=5, sticky="w")
        e_parte.bind("<FocusOut>", lambda _e: self._nome_da_parte())
        e_parte.bind("<Alt-Down>", lambda _e: self.localizar())
        self.bind("<Return>", lambda _e: self.ok())
        self.after(60, e_parte.focus_set)

    def localizar(self):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        j = JanelaLocalizarPessoa(self.janela.app, _papel(self.tipo))
        self.wait_window(j)
        if j.escolhido:
            self.v_parte.set(j.escolhido["id"])
            self.l_nome.config(text=j.escolhido["nome"])

    def _nome_da_parte(self):
        nome = self.janela.nome_da_parte(self.v_parte.get())
        self.l_nome.config(text=nome or "não cadastrado")

    def ok(self):
        try:
            dados = {"parte_id": self.v_parte.get().strip(), "documento": self.v_doc.get(), "parcela": int(self.v_parcela.get() or 1),
                     "emissao": _iso_ou_vazio(self.v_emissao.get()), "vencimento": _iso_ou_vazio(self.v_venc.get()),
                     "valor": para_numero(self.v_valor.get() or "0"), "juro_mensal": para_numero(self.v_juro.get() or "0"),
                     "observacao": self.v_obs.get()}
            self.resultado = self.janela.app.api.salvar_conta(self.tipo, dados, (self.conta or {}).get("id"))
        except (ValueError, ErroApi) as e:
            messagebox.showerror(self.title(), str(e) or "Confira as datas (DD/MM/AAAA) e os valores.", parent=self)
            return
        self.destroy()


class DialogoTroco(_Dialogo):
    """Ao receber em dinheiro, como no original: quanto o cliente entregou e o troco (só faz a conta; nada disso é gravado)."""

    def __init__(self, pai, total: float):
        super().__init__(pai, "Troco")
        self.total = total
        ttk.Label(self.c, text="Informe o valor em dinheiro para calcular o troco.", style="Card.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.campo(1, 0, "Valor total", _dinheiro(total), 12, so_leitura=True)
        self.v_dinheiro, e = self.campo(1, 1, "Valor em dinheiro", _dinheiro(total), 14)
        self.v_troco, _ = self.campo(1, 2, "Troco", "0,00", 12, so_leitura=True)
        self.v_dinheiro.trace_add("write", lambda *_a: self.v_troco.set(_dinheiro(max(self._entregue() - total, 0))))
        e.bind("<Return>", lambda _e: self.ok())
        self.after(60, lambda: (e.focus_set(), e.select_range(0, "end")))

    def _entregue(self) -> float:
        try:
            return para_numero(self.v_dinheiro.get() or "0")
        except ValueError:
            return 0.0

    def ok(self):
        if self._entregue() < self.total - 0.005:
            messagebox.showinfo("Troco", "O valor em dinheiro é menor que o valor total.", parent=self)
            return
        self.resultado = self._entregue()
        self.destroy()


class DialogoReceber(_Dialogo):
    """Receber (ou pagar) uma conta: data, desconto e valor; o total com juro é refeito pela data."""

    def __init__(self, janela, tipo: str, conta: dict):
        acao = "Receber" if tipo == "receber" else "Pagar"
        super().__init__(janela, f"{acao} — conta {conta['id']}")
        self.janela, self.tipo, self.conta, self.acao = janela, tipo, conta, acao
        self.campo(0, 0, _rotulo(tipo), f"{conta.get('parte')} · {conta.get('nome') or ''}", 40, span=4, so_leitura=True)
        self.campo(2, 0, "Emissão", _tela(conta.get("emissao") or ""), 11, so_leitura=True)
        self.campo(2, 1, "Vencimento", _tela(conta["vencimento"]), 11, so_leitura=True)
        self.campo(2, 2, "Valor sem juro", _dinheiro(conta["saldo"]), 12, so_leitura=True)
        self.v_taxa, e_taxa = self.campo(2, 3, "Juro (% ao mês)", f"{num_txt(conta.get('juro_mensal') or 0)}".replace(".", ","), 8)
        self.v_data, e_data = self.campo(4, 0, f"Data do {'recebimento' if tipo == 'receber' else 'pagamento'}",
                                         _tela(date.today().isoformat()), 11,
                                         so_leitura=tipo == "receber" and (getattr(janela.app, "prefs", None) or {}).get(
                                             "crediario_alterar_data_receb", "1") != "1")
        self.v_desc, e_desc = self.campo(4, 1, "Desconto", "0,00", 11)
        self.v_juro, _ = self.campo(4, 2, "Juro", "", 12, so_leitura=True)
        self.v_total, _ = self.campo(4, 3, "Total com juro", "", 12, so_leitura=True)
        self.v_valor, e_valor = self.campo(6, 0, "Valor " + ("recebido" if tipo == "receber" else "pago"), "", 14, span=2)
        ttk.Label(self.c, text="Forma", style="CardSuave.TLabel").grid(row=6, column=2, sticky="w")
        self.v_forma = tk.StringVar(value="Dinheiro")
        self._vars.append(self.v_forma)
        ttk.Combobox(self.c, textvariable=self.v_forma, state="readonly", width=16, values=list(FORMAS_RECEBER)).grid(
            row=7, column=2, columnspan=2, sticky="w", pady=(0, 8))
        self.total = 0.0
        for e in (e_data, e_desc, e_taxa):
            e.bind("<FocusOut>", lambda _e: self.recalcular())
        e_valor.bind("<Return>", lambda _e: self.ok())
        self.recalcular(primeira=True)
        self.after(60, lambda: (e_valor.focus_set(), e_valor.select_range(0, "end")))

    def recalcular(self, primeira: bool = False) -> bool:
        try:
            c = self.janela.app.api.calcular_conta(self.conta["id"], _iso(self.v_data.get()), para_numero(self.v_desc.get() or "0"),
                                                   self._taxa())
        except (ValueError, ErroApi) as e:
            messagebox.showerror(self.acao, str(e) or "Data inválida (DD/MM/AAAA).", parent=self)
            return False
        mudou = abs(self.total - c["total"]) > 0.004
        self.total = c["total"]
        self.v_juro.set(_dinheiro(c["juro"]))
        self.v_total.set(_dinheiro(c["total"]))
        if primeira or mudou:
            self.v_valor.set(_dinheiro(c["total"]))
        return True

    def _taxa(self):
        """Taxa digitada, só quando mudou (senão vale a da conta)."""
        taxa = para_numero(self.v_taxa.get() or "0")
        return None if abs(taxa - float(self.conta.get("juro_mensal") or 0)) < 1e-9 else taxa

    def ok(self):
        if not self.recalcular():
            return
        try:
            valor = para_numero(self.v_valor.get())
            desconto = para_numero(self.v_desc.get() or "0")
        except ValueError:
            messagebox.showerror(self.acao, "Valor inválido.", parent=self)
            return
        restante = None
        if valor < self.total - 0.005 and not opcao("cr_parcial_perguntar"):  # como no original: avisa e gera a conta restante
            if not messagebox.askokcancel(self.acao, "Pagamento parcial.\nSerá gerada uma conta restante de "
                                          f"{brl(self.total - valor)}.", parent=self):
                return
            restante = "restante"
        elif valor < self.total - 0.005:
            sim = messagebox.askyesnocancel(
                self.acao, f"O valor ({brl(valor)}) é menor que o total ({brl(self.total)}).\n\n"
                "Sim: gera uma nova conta com o restante.\nNão: dá a diferença como desconto.", parent=self)
            if sim is None:
                return
            restante = "restante" if sim else "desconto"
        elif valor > self.total + 0.005:  # como no original
            if not messagebox.askyesno(self.acao, f"O valor ({brl(valor)}) é maior que o total ({brl(self.total)}).\n\n"
                                       f"A diferença de {brl(valor - self.total)} será considerada como juro. Continuar?", parent=self):
                return
            restante = "juro"
        if self.tipo == "receber" and self.v_forma.get() == "Dinheiro" and opcao("cr_troco") \
                and DialogoTroco(self, valor).esperar() is None:
            return
        try:
            from opensac_terminal.telas.caixa import caixa_atual
            cx = caixa_atual(self.janela.app)
            self.resultado = self.janela.app.api.baixar_conta(self.conta["id"], valor, _iso(self.v_data.get()), desconto, restante,
                                                              self._taxa(), FORMAS_RECEBER[self.v_forma.get()],
                                                              cx["id"] if cx else None)
        except (ValueError, ErroApi) as e:
            messagebox.showerror(self.acao, str(e), parent=self)
            return
        self.destroy()


class DialogoParcelamento(_Dialogo):
    """Parcelamento: gera as parcelas e deixa acertar vencimento e valor de cada uma (a diferença tem de zerar)."""

    def __init__(self, janela, tipo: str, parte: dict | None = None):
        super().__init__(janela, "Parcelamento")
        self.janela, self.tipo = janela, tipo
        self.v_parte, e_parte = self.campo(0, 0, _rotulo(tipo), (parte or {}).get("id") or "", 7)
        ttk.Button(self.c, text="…", width=2, style="Mini.TButton", command=self.localizar).grid(row=1, column=1, sticky="w")
        self.l_nome = ttk.Label(self.c, text=(parte or {}).get("nome") or "", style="Caixa.TLabel", width=30)
        self.l_nome.grid(row=1, column=2, columnspan=4, sticky="ew", pady=(0, 8))
        self.v_total, _ = self.campo(2, 0, "Valor total", "", 12, span=2)
        self.v_qtd, _ = self.campo(2, 2, "Parcelas", "1", 6)
        self.v_prazo, _ = self.campo(2, 3, "1ª vence em (dias)", "30", 8)
        self.v_intervalo, _ = self.campo(2, 4, "Intervalo (dias)", "30", 8)
        self.v_doc, _ = self.campo(4, 0, "Documento", "", 14, span=2)
        self.v_data, _ = self.campo(4, 2, "Data base", _tela(date.today().isoformat()), 11)
        self.v_juro, _ = self.campo(4, 3, "Juro (% ao mês)", "0", 8)
        ttk.Button(self.c, text="⟳ Gerar parcelas", command=self.gerar).grid(row=5, column=4, sticky="ew", pady=(0, 8))
        self.grade = montar_grade(self.c, [("n", "Parcela", 70, "center", False), ("venc", "Vencimento", 110, "center", True),
                                           ("valor", "Valor", 110, "e", True)], height=7)
        self.grade.grid(row=6, column=0, columnspan=5, sticky="nsew")
        self.c.rowconfigure(6, weight=1)
        self.c.columnconfigure(2, weight=1)
        self.l_dif = ttk.Label(self.c, text="Diferença: 0,00 · duplo clique numa parcela para acertar", style="CardSuave.TLabel")
        self.l_dif.grid(row=7, column=0, columnspan=5, sticky="w", pady=(6, 0))
        self.grade.bind("<Double-1>", lambda _e: self.editar())
        e_parte.bind("<FocusOut>", lambda _e: self.l_nome.config(text=self.janela.nome_da_parte(self.v_parte.get()) or "não cadastrado"))
        self.after(60, e_parte.focus_set)

    def localizar(self):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        j = JanelaLocalizarPessoa(self.janela.app, _papel(self.tipo))
        self.wait_window(j)
        if j.escolhido:
            self.v_parte.set(j.escolhido["id"])
            self.l_nome.config(text=j.escolhido["nome"])

    def _numeros(self):
        return (para_numero(self.v_total.get()), int(self.v_qtd.get()), int(self.v_prazo.get()), int(self.v_intervalo.get()),
                _iso(self.v_data.get()))

    def gerar(self):
        from datetime import timedelta
        try:
            total, qtd, prazo, intervalo, base = self._numeros()
            if total <= 0 or not 1 <= qtd <= 200:
                raise ValueError
        except ValueError:
            messagebox.showerror("Parcelamento", "Confira valor total, parcelas (1 a 200), prazos e data base.", parent=self)
            return
        valores = dividir(total, qtd)
        dia = date.fromisoformat(base)
        self.grade.delete(*self.grade.get_children())
        for n in range(1, qtd + 1):
            valor = valores[n - 1]
            venc = dia + timedelta(days=prazo + intervalo * (n - 1))
            self.grade.insert("", "end", values=(n, _tela(venc.isoformat()), _dinheiro(valor)))
        self._diferenca()

    def _lista(self):
        return [(_iso(self.grade.item(i, "values")[1]), para_numero(self.grade.item(i, "values")[2]))
                for i in self.grade.get_children()]

    def _diferenca(self) -> float:
        try:
            total = para_numero(self.v_total.get())
        except ValueError:
            total = 0.0
        dif = round(total - sum(v for _d, v in self._lista()), 2)
        self.l_dif.config(text=f"Diferença: {_dinheiro(dif)} · duplo clique numa parcela para acertar",
                          foreground=COR["vermelho"] if abs(dif) > 0.004 else "")
        return dif

    def editar(self):
        sel = self.grade.selection()
        if not sel:
            return
        n, venc, valor = self.grade.item(sel[0], "values")
        from tkinter import simpledialog
        novo_venc = simpledialog.askstring("Parcelamento", f"Vencimento da parcela {n} (DD/MM/AAAA):", initialvalue=venc, parent=self)
        if novo_venc is None:
            return
        novo_valor = simpledialog.askstring("Parcelamento", f"Valor da parcela {n}:", initialvalue=valor, parent=self)
        if novo_valor is None:
            return
        try:
            self.grade.item(sel[0], values=(n, _tela(_iso(novo_venc)), _dinheiro(para_numero(novo_valor))))
        except ValueError:
            messagebox.showerror("Parcelamento", "Data ou valor inválido.", parent=self)
        self._diferenca()

    def ok(self):
        try:
            total, qtd, prazo, intervalo, base = self._numeros()
            if not self.grade.get_children():
                self.gerar()
            if abs(self._diferenca()) > 0.004:
                messagebox.showerror("Parcelamento", "A soma das parcelas precisa bater com o valor total.", parent=self)
                return
            self.resultado = self.janela.app.api.parcelar_contas(
                self.tipo, int(self.v_parte.get()), total, qtd, prazo, intervalo, base, self.v_doc.get().strip(),
                para_numero(self.v_juro.get() or "0"), lista=self._lista())
        except (ValueError, ErroApi) as e:
            messagebox.showerror("Parcelamento", str(e) or "Confira os números e as datas.", parent=self)
            return
        self.destroy()


class DialogoJuroLote(_Dialogo):
    """Muda o juro mensal de várias contas em aberto de uma vez (precisa de algum filtro)."""

    def __init__(self, janela, tipo: str, parte_id=""):
        super().__init__(janela, "Alterar juro das contas em aberto")
        self.janela, self.tipo = janela, tipo
        self.v_juro, e = self.campo(0, 0, "Novo juro (% ao mês)", "", 10)
        self.v_parte, _ = self.campo(0, 1, f"Só do {_rotulo(tipo).lower()} (código)", parte_id or "", 10)
        self.v_de, _ = self.campo(2, 0, "Vencimento de", "", 11)
        self.v_ate, _ = self.campo(2, 1, "até", "", 11)
        ttk.Label(self.c, text="Escolha ao menos um filtro: o juro de todas as contas não muda de uma vez.",
                  style="CardSuave.TLabel").grid(row=4, column=0, columnspan=2, sticky="w")
        self.after(60, e.focus_set)

    def ok(self):
        try:
            self.resultado = self.janela.app.api.juro_em_lote(
                self.tipo, para_numero(self.v_juro.get()), self.v_parte.get().strip() or None,
                _iso_ou_vazio(self.v_de.get()), _iso_ou_vazio(self.v_ate.get()))
        except (ValueError, ErroApi) as e:
            messagebox.showerror(self.title(), str(e) or "Confira o juro e as datas.", parent=self)
            return
        self.destroy()


class JanelaItensDaConta(Janela):
    """Itens da venda (ou compra) que gerou a conta, como no crediário do original."""
    AJUDA = "contas"

    def __init__(self, app, titulo_id: int, dados: dict | None = None):
        dados = dados or app.api.itens_da_conta(titulo_id)  # o erro sobe para quem chamou (conta lançada à mão)
        origem = dados["origem"]
        super().__init__(app, f"Itens da {origem} {dados['id']}", "760x420")
        self.dados = dados
        q, c = quadro(self)
        q.pack(fill="x", padx=12, pady=(18, 6))
        info = [(origem.capitalize(), dados["id"]), ("Data", _tela(str(dados.get("data") or "")[:10])),
                ("Total", brl(dados.get("total") or 0))]
        if origem == "venda":
            info.append(("Vendedor", dados.get("vendedor") or ""))
        for n, (rot, val) in enumerate(info):
            ttk.Label(c, text=rot, style="CardSuave.TLabel").grid(row=0, column=n, sticky="w", padx=(0, 14))
            ttk.Label(c, text=val, style="Caixa.TLabel", width=14 if n < 3 else 24).grid(row=1, column=n, sticky="w", padx=(0, 14))
        if dados.get("observacoes"):
            ttk.Label(c, text="Observações", style="CardSuave.TLabel").grid(row=2, column=0, sticky="w", pady=(6, 0))
            ttk.Label(c, text=dados["observacoes"], style="Caixa.TLabel", wraplength=640).grid(
                row=3, column=0, columnspan=4, sticky="ew")
        q, c = quadro(self)
        q.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.grade = montar_grade(c, [("codigo", "Código", 90, "w", False), ("descricao", "Descrição", 260, "w", True),
                                      ("unidade", "Un.", 50, "center", False), ("quantidade", "Qtde.", 70, "e", False),
                                      ("preco", "Preço", 100, "e", False), ("total", "Total", 100, "e", False)])
        rolagem = ttk.Scrollbar(c, orient="vertical", command=self.grade.yview)
        self.grade.configure(yscrollcommand=rolagem.set)
        self.grade.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")
        ligar_ficha_produto(self.grade, app)
        for i in dados["itens"]:
            self.grade.insert("", "end", values=(i["codigo"], i["descricao"], i.get("unidade") or "",
                                                 f"{num_txt(i['quantidade'])}".replace(".", ","), _dinheiro(i["preco"]), _dinheiro(i["total"])))
        self.bind("<Escape>", lambda _e: self.destroy())


class JanelaContas(Janela):
    LOCALIZAR = ("procurar",)  # Ctrl+L: localizar cliente/fornecedor e filtrar as contas dele
    """Contas a receber / a pagar. Com `parte` vira “Contas do cliente” (ou do fornecedor)."""
    AJUDA = "contas"
    MENU_REGISTRO = True  # botão direito: Primeiro/Anterior/Próximo/Último, Novo, Alterar, Excluir, Atualizar
    ATALHOS_TELA = [("Insert", "Nova conta"), ("Enter", "Alterar a conta"), ("Delete", "Excluir a conta"),
                    ("F2", "Receber / pagar as marcadas"), ("Shift + F2", "Estornar"), ("F5", "Contas do cliente/fornecedor (já nelas: procurar outro)"),
                    ("F9", "Cadastro do cliente/fornecedor"),
                    ("F7", "Itens da venda/compra"), ("Ctrl + clique", "Marcar várias para receber juntas")]

    def __init__(self, app, tipo: str = "receber", parte: dict | None = None):
        self.tipo, self.parte = tipo, parte
        base = "Contas a receber" if tipo == "receber" else "Contas a pagar"
        titulo = f"Contas do {_rotulo(tipo).lower()} — {parte['nome']}" if parte else base
        super().__init__(app, titulo, "1100x620")
        self.registros: list[dict] = []
        self._nomes: dict[str, str] = {}
        acao = "Receber" if tipo == "receber" else "Pagar"
        botoes = [("＋ Nova (Ins)", self.nova, "novo", "NOVA"), ("✎ Alterar", self.alterar, "alterar", "ALT."), ("🗑 Excluir", self.excluir, "excluir", "EXC."),
                  None, (f"✔ {acao} (F2)", self.receber, "receber", acao.upper()), ("↶ Estornar", self.estornar, "estornar", "ESTORNO"),
                  ("⊘ Cancelar conta (sem receber)" if tipo == "receber" else "⊘ Cancelar conta (sem pagar)", self.cancelar_conta, "cancelar", "CANC."),
                  None, ("☰ Itens da " + ("venda" if tipo == "receber" else "compra") + " (F7)", self.itens, "itens", "ITENS"),
                  (f"👤 {'Procurar' if parte else 'Contas do'} {_rotulo(tipo).lower()} (F5)", self.contas_da_parte, "parte", "CLIENTE" if tipo == "receber" else "FORNEC."),
                  None, ("➗ Parcelamento", self.parcelar, "parcelar", "PARC."), ("% Alterar juro", self.juro_lote, "juro", "JURO")]
        if tipo == "receber":
            botoes += [None, ("🧾 Recibo", self.recibo, "imprimir", "RECIBO"), ("📑 Carnê", lambda: self.formulario("carne"), "carne", "CARNÊ"),
                       ("✍ Promissória", lambda: self.formulario("promissoria"), "promissoria", "PROM."),
                       ("📄 Duplicata", lambda: self.formulario("duplicata"), "duplicata", "DUPL."),
                       ("🏦 Boleto", self.boleto, "boleto", "BOLETO")]
        botoes += [None, ("📊 Relatórios", self.relatorios, "relatorios", "RELAT."), ("⟳ Atualizar", self.carregar, "atualizar", "ATUAL.")]
        self.barra(botoes, so_icone=True)
        self._montar_filtros()
        self._montar_lista()
        self.bind("<Insert>", lambda _e: self.nova())
        self.bind("<F2>", lambda _e: self.receber())
        self.bind("<Shift-F2>", lambda _e: self.estornar())
        self.bind("<F5>", lambda _e: self.contas_da_parte())
        self.bind("<F9>", lambda _e: self.cadastro_da_parte())
        self.bind("<F6>", lambda _e: self.contas_da_parte())
        self.bind("<F7>", lambda _e: self.itens())
        self.carregar()

    # ---------- montagem ----------
    def _montar_filtros(self):
        q, c = quadro(self)
        q.pack(fill="x", padx=12, pady=(0, 6))
        situacoes = SITUACOES if self.tipo == "receber" else SITUACOES_PAGAR
        self.var_situacao = tk.StringVar(value="Em aberto")
        self.var_parte = tk.StringVar(value=str(self.parte["id"]) if self.parte else "")
        self.var_de, self.var_ate, self.var_doc = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(c, text="Situação", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        cb = ttk.Combobox(c, textvariable=self.var_situacao, state="readonly", values=list(situacoes), width=11)
        cb.grid(row=1, column=0, sticky="w", padx=(0, 12))
        cb.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        ttk.Label(c, text=_rotulo(self.tipo), style="CardSuave.TLabel").grid(row=0, column=1, sticky="w")
        linha = ttk.Frame(c, style="Plano.TFrame")
        linha.grid(row=1, column=1, sticky="ew", padx=(0, 12))
        e = ttk.Entry(linha, textvariable=self.var_parte, width=6, justify="right")
        e.pack(side="left")
        ttk.Button(linha, text="…", width=2, style="Mini.TButton", takefocus=0, command=self.procurar).pack(side="left", padx=2)
        self.l_parte = ttk.Label(linha, text=self.parte["nome"] if self.parte else "todos", style="Caixa.TLabel", width=14, anchor="w")
        self.l_parte.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda _e: self.carregar())
        e.bind("<Alt-Down>", lambda _e: self.procurar())
        c.columnconfigure(1, weight=1)
        for n, (rot, var) in enumerate((("Vencimento de", self.var_de), ("até", self.var_ate), ("Documento", self.var_doc)), start=2):
            ttk.Label(c, text=rot, style="CardSuave.TLabel").grid(row=0, column=n, sticky="w")
            ent = ttk.Entry(c, textvariable=var, width=11 if n < 4 else 12)
            ent.grid(row=1, column=n, sticky="w", padx=(0, 12))
            ent.bind("<Return>", lambda _e: self.carregar())
        ttk.Button(c, text="🔍 Filtrar", command=self.carregar).grid(row=1, column=5, sticky="w")
        ttk.Button(c, text="Limpar", command=self.limpar).grid(row=1, column=6, sticky="w", padx=(6, 0))

    def _montar_lista(self):
        q, c = quadro(self)
        q.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        # Configurações locais > Contas a receber: observações da venda na lista, nas contas do cliente e nas recebidas
        self.obs_so_recebidas = not opcao("cr_obs_venda") and not (self.parte and opcao("cr_obs_cliente"))
        self.mostra_obs = self.tipo == "receber" and (not self.obs_so_recebidas or bool(opcao("cr_obs_recebidas")))
        self.mostra_bairro = opcao("cr_bairro")
        colunas = [("id", "Código", 70, "center", False), ("parte", _rotulo(self.tipo), 70, "center", False),
                   ("nome", "Nome", 200, "w", True), ("nome_usual", "Nome usual", 130, "w", True)]
        if self.mostra_bairro:
            colunas.append(("bairro", "Bairro", 110, "w", False))
        colunas += [("documento", "Documento", 100, "w", False), ("parcela", "Parc.", 50, "center", False),
                    ("emissao", "Emissão", 90, "center", False), ("vencimento", "Vencimento", 90, "center", False),
                    ("valor", "Valor", 90, "e", False), ("juro", "Juro", 75, "e", False), ("total", "Total", 90, "e", False),
                    ("dias", "Atraso", 60, "center", False),
                    ("origem", "Venda" if self.tipo == "receber" else "Compra", 65, "center", False),
                    ("observacao", "Observações", 160, "w", True)]
        if self.mostra_obs:
            colunas.append(("obs_venda", "Obs. da venda", 160, "w", True))
        colunas += [("data_rec", "Recebida em" if self.tipo == "receber" else "Paga em", 95, "center", False),
                    ("recebido", "Recebido" if self.tipo == "receber" else "Pago", 90, "e", False)]
        self.ids_colunas = [cid for cid, *_r in colunas]
        self.grade = montar_grade(c, colunas, selectmode="extended")
        self.grade.rolavel = True
        rv = ttk.Scrollbar(c, orient="vertical", command=self.grade.yview)
        rh = ttk.Scrollbar(c, orient="horizontal", command=self.grade.xview)
        self.grade.configure(yscrollcommand=rv.set, xscrollcommand=rh.set)
        rh.pack(side="bottom", fill="x")
        self.grade.pack(side="left", fill="both", expand=True)
        rv.pack(side="right", fill="y")
        self.grade.tag_configure("atrasada", foreground=COR["vermelho"])
        self.grade.tag_configure("quitada", foreground=COR["suave"])
        self.grade.bind("<Double-1>", lambda _e: self.itens(silencioso_sem_origem=True) or None)
        self.grade.bind("<Return>", lambda _e: self.alterar())
        self.grade.bind("<Delete>", lambda _e: self.excluir())
        self.grade.bind("<<TreeviewSelect>>", lambda _e: self._somar())
        self.rotulo = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.rotulo.pack(fill="x", padx=16, pady=(0, 10))

    # ---------- dados ----------
    def nome_da_parte(self, codigo) -> str:
        codigo = str(codigo).strip()
        if not codigo.isdigit():
            return ""
        if not self._nomes:
            try:
                self._nomes = {str(p["id"]): p["nome"] for p in self.app.api.localizar_pessoas(_papel(self.tipo))}
            except ErroApi:
                return ""
        return self._nomes.get(codigo, "")

    def filtros(self) -> dict:
        situacoes = SITUACOES if self.tipo == "receber" else SITUACOES_PAGAR
        return {"situacao": situacoes.get(self.var_situacao.get(), "abertas"), "parte_id": self.var_parte.get().strip(),
                "venc_de": _iso_ou_vazio(self.var_de.get()), "venc_ate": _iso_ou_vazio(self.var_ate.get()),
                "documento": self.var_doc.get().strip(), "obs_venda": self.mostra_obs}

    def carregar(self):
        if self.parte and not self.var_parte.get().strip():  # aqui sempre há um cliente: apagar o código volta ao de antes
            self.var_parte.set(self.parte["id"])
        try:
            filtros = self.filtros()
            self.registros = self.app.api.lista_contas(self.tipo, **filtros)
        except ValueError:
            self.rotulo.config(text="Datas no formato DD/MM/AAAA.")
            return
        except ErroApi as e:
            self.rotulo.config(text=str(e))
            return
        parte = filtros["parte_id"]
        self.l_parte.config(text=(self.nome_da_parte(parte) or "não cadastrado") if parte else "todos")
        if self.parte and parte != str(self.parte["id"]):  # escolheu outro: a janela passa a ser a dele
            self.parte = {"id": parte, "nome": self.nome_da_parte(parte) or f"código {parte}"}
            self.title(f"Contas do {_rotulo(self.tipo).lower()} — {self.parte['nome']}")
        self.grade.delete(*self.grade.get_children())
        for r in self.registros:
            tag = "quitada" if r["quitado"] else "atrasada" if r["dias_atraso"] > 0 else ""
            linha = {"id": r["id"], "parte": r["parte"], "nome": r["nome"], "nome_usual": r["nome_usual"], "bairro": r.get("bairro", ""),
                     "documento": r.get("documento") or "", "parcela": r["parcela"], "emissao": _tela(r.get("emissao") or ""),
                     "vencimento": _tela(r["vencimento"]), "valor": _dinheiro(r["valor"] if r["quitado"] else r["saldo"]),
                     "juro": _dinheiro(r["juro"]) if not r["quitado"] else "", "total": _dinheiro(r["total"]) if not r["quitado"] else "",
                     "dias": r["dias_atraso"] or "", "origem": r.get("origem_id") or "", "observacao": r.get("observacao") or "",
                     "obs_venda": "" if self.obs_so_recebidas and not r["quitado"] else r.get("obs_venda", ""), "data_rec": _tela(r.get("data_recebimento") or ""),
                     "recebido": _dinheiro(r.get("total_recebido")) if r.get("total_recebido") else ""}
            self.grade.insert("", "end", iid=str(r["id"]), tags=(tag,), values=[linha[c] for c in self.ids_colunas])
        self._somar()

    def _somar(self):
        abertas = [r for r in self.registros if not r["quitado"]]
        marcadas = self.marcadas()
        texto = (f"{len(self.registros)} conta(s)" + (" — mostrando só as 2000 primeiras; use os filtros" if len(self.registros) >= 2000 else "")
                 + f"   ·   em aberto {brl(sum(r['saldo'] for r in abertas))} + juro {brl(sum(r['juro'] for r in abertas))}"
                 f" = {brl(sum(r['total'] for r in abertas))}")
        if len(marcadas) > 1:
            texto += f"   ·   {len(marcadas)} marcadas: {brl(sum(r['total'] for r in marcadas if not r['quitado']))}"
        self.rotulo.config(text=texto)

    def marcadas(self) -> list[dict]:
        ids = set(self.grade.selection())
        return [r for r in self.registros if str(r["id"]) in ids]

    def selecionada(self, acao: str) -> dict | None:
        m = self.marcadas()
        if not m:
            messagebox.showinfo(acao, "Escolha uma conta na lista.", parent=self)
            return None
        return m[0]

    def limpar(self):
        for v in (self.var_de, self.var_ate, self.var_doc):
            v.set("")
        if not self.parte:
            self.var_parte.set("")
        self.var_situacao.set("Em aberto")
        self.carregar()

    def procurar(self):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        j = JanelaLocalizarPessoa(self.app, _papel(self.tipo))
        self.wait_window(j)
        if j.escolhido:
            self.var_parte.set(j.escolhido["id"])
            self.carregar()

    # ---------- ações ----------
    def nova(self):
        parte = {"id": self.var_parte.get().strip(), "nome": self.nome_da_parte(self.var_parte.get())} if self.var_parte.get().strip() else None
        if DialogoConta(self, self.tipo, parte=parte).esperar():
            self.carregar()

    def alterar(self):
        r = self.selecionada("Alterar")
        if r and DialogoConta(self, self.tipo, conta=r).esperar():
            self.carregar()

    def excluir(self):
        r = self.selecionada("Excluir")
        if not r or not messagebox.askyesno("Excluir", f"Excluir a conta {r['id']} ({brl(r['valor'])}, vence {_tela(r['vencimento'])})?",
                                            parent=self):
            return
        try:
            self.app.api.excluir_conta(r["id"])
        except ErroApi as e:
            messagebox.showerror("Excluir", str(e), parent=self)
            return
        self.carregar()

    def receber(self):
        acao = "Receber" if self.tipo == "receber" else "Pagar"
        abertas = [r for r in self.marcadas() if not r["quitado"]]
        if not abertas:
            messagebox.showinfo(acao, "Marque uma ou mais contas em aberto.", parent=self)
            return
        if len(abertas) == 1:
            feito = DialogoReceber(self, self.tipo, abertas[0]).esperar()
            if feito:
                self.carregar()
                if self.tipo == "receber" and opcao("cr_perguntar_recibo") and messagebox.askyesno(
                        "Recibo", "Imprimir o recibo?", parent=self):
                    self._recibo(abertas[0]["id"])
            return
        total = round(sum(r["total"] for r in abertas), 2)
        if not messagebox.askyesno(acao, f"{acao} {len(abertas)} contas inteiras, com os juros de hoje?\n\nTotal: {brl(total)}",
                                   parent=self):
            return
        feitas = 0
        for r in abertas:
            try:
                self.app.api.baixar_conta(r["id"], r["total"])
                feitas += 1
            except ErroApi as e:
                messagebox.showerror(acao, f"Conta {r['id']}: {e}", parent=self)
                break
        self.carregar()
        messagebox.showinfo(acao, f"{feitas} conta(s) registrada(s).", parent=self)

    def estornar(self):
        r = self.selecionada("Estornar")
        if not r:
            return
        if not r["quitado"]:
            messagebox.showinfo("Estornar", "Esta conta ainda está em aberto: não há o que estornar.", parent=self)
            return
        if not messagebox.askyesno("Estornar", f"Desfazer o {'recebimento' if self.tipo == 'receber' else 'pagamento'} da conta "
                                   f"{r['id']}? (a conta de restante, se houver e não estiver paga, é apagada)", parent=self):
            return
        try:
            self.app.api.estornar_conta(r["id"])
        except ErroApi as e:
            messagebox.showerror("Estornar", str(e), parent=self)
            return
        self.carregar()

    def cancelar_conta(self, motivo: str | None = None) -> bool:
        """Baixa com valor zerado: a conta sai das abertas sem entrar dinheiro; Estornar traz de volta."""
        r = self.selecionada("Cancelar conta")
        if not r:
            return False
        if motivo is None:
            motivo = simpledialog.askstring("Cancelar conta", f"Cancelar a conta {r['id']} de {r['nome'] or '—'} "
                                            f"({brl(r['valor'])}) sem {'receber' if self.tipo == 'receber' else 'pagar'} nada?\n\n"
                                            "Motivo (opcional):", parent=self)
            if motivo is None:
                return False
        try:
            self.app.api.cancelar_conta(r["id"], motivo)
        except ErroApi as e:
            messagebox.showerror("Cancelar conta", str(e), parent=self)
            return False
        self.carregar()
        return True

    def itens(self, silencioso_sem_origem: bool = False):
        r = self.selecionada("Itens")
        if not r:
            return None
        if not r.get("origem_id"):
            if silencioso_sem_origem:
                return self.alterar()
            messagebox.showinfo("Itens", "Esta conta foi lançada à mão: não veio de uma " +
                                ("venda." if self.tipo == "receber" else "compra."), parent=self)
            return None
        try:
            return JanelaItensDaConta(self.app, r["id"])
        except ErroApi as e:
            messagebox.showerror("Itens", str(e), parent=self)
            return None

    def contas_da_parte(self):
        if self.parte:  # já está nas contas de um: procura outro, como no original (Opções > Procurar cliente, F5)
            self.procurar()
            return self
        r = self.marcadas()[0] if self.marcadas() else None
        codigo = str(r["parte"]) if r else self.var_parte.get().strip()
        if not codigo:
            self.procurar_e_abrir()
            return None
        return abrir_contas_da_parte(self.app, self.tipo, codigo, self.nome_da_parte(codigo) or (r or {}).get("nome", ""))

    def cadastro_da_parte(self):
        """F9, como no original: abre o cadastro do cliente (ou fornecedor) da conta marcada."""
        from opensac_terminal.telas.pessoas import JanelaPessoas
        papel = _papel(self.tipo)
        codigo = str(self.marcadas()[0]["parte"]) if self.marcadas() else (self.parte or {}).get("id") or self.var_parte.get().strip()
        j = JanelaPessoas(self.app, "Clientes" if papel == "cliente" else "Fornecedores")
        if codigo:
            j.ir_para_papel(papel, codigo)
        return j

    def procurar_e_abrir(self):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        j = JanelaLocalizarPessoa(self.app, _papel(self.tipo))
        self.wait_window(j)
        if j.escolhido:
            abrir_contas_da_parte(self.app, self.tipo, j.escolhido["id"], j.escolhido["nome"])

    def parcelar(self):
        codigo = self.var_parte.get().strip()
        parte = {"id": codigo, "nome": self.nome_da_parte(codigo)} if codigo else None
        ids = DialogoParcelamento(self, self.tipo, parte).esperar()
        if ids:
            self.carregar()
            messagebox.showinfo("Parcelamento", f"{len(ids)} parcela(s) lançada(s).", parent=self)

    def juro_lote(self):
        n = DialogoJuroLote(self, self.tipo, self.var_parte.get().strip()).esperar()
        if n is not None:
            self.carregar()
            messagebox.showinfo("Alterar juro", f"{n} conta(s) alterada(s).", parent=self)

    def _recibo(self, titulo_id: int):
        try:
            _pdf(self.app.api.pdf_recibo(titulo_id), "recibo.pdf")
        except ErroApi as e:
            messagebox.showerror("Recibo", str(e), parent=self)

    def recibo(self):
        """Como no original: da conta marcada, de tudo o que foi recebido (ou pago) num dia ou num período."""
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Recibo da conta selecionada", command=self.recibo_da_conta)
        menu.add_command(label="Recibo de uma data…", command=lambda: self.recibo_do_periodo(so_um_dia=True))
        menu.add_command(label="Recibo de um período…", command=self.recibo_do_periodo)
        menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        return menu

    def recibo_da_conta(self):
        r = self.selecionada("Recibo")
        if not r:
            return None
        if self.tipo == "receber":
            return self._recibo(r["id"])
        if not r.get("total_recebido"):
            messagebox.showinfo("Recibo", "Esta conta ainda não foi paga.", parent=self)
            return None
        return self._recibo_avulso(r["nome"], r["total_recebido"], f"Pagamento de conta: {r['id']}", r.get("data_recebimento"))

    def recibo_do_periodo(self, so_um_dia: bool = False, datas: tuple | None = None):
        codigo = str(self.marcadas()[0]["parte"]) if self.marcadas() else self.var_parte.get().strip()
        if not codigo:
            messagebox.showinfo("Recibo", f"Marque uma conta do {_rotulo(self.tipo).lower()} ou informe o código dele no filtro.", parent=self)
            return None
        datas = datas or DialogoPeriodoRecibo(self, so_um_dia).esperar()
        if not datas:
            return None
        de, ate = datas
        try:
            contas = [c for c in self.app.api.lista_contas(self.tipo, situacao="recebidas", parte_id=codigo, rec_de=de, rec_ate=ate)
                      if c.get("total_recebido")]
        except ErroApi as e:
            messagebox.showerror("Recibo", str(e), parent=self)
            return None
        if not contas:
            messagebox.showinfo("Recibo", "Nenhum registro encontrado.", parent=self)
            return None
        verbo = "Recebimento" if self.tipo == "receber" else "Pagamento"
        texto = f"{verbo} de contas nesta data." if de == ate else f"{verbo} de contas entre os dias {_tela(de)} e {_tela(ate)}."
        return self._recibo_avulso(contas[0]["nome"], sum(c["total_recebido"] for c in contas), texto, ate)

    def _recibo_avulso(self, pessoa: str, valor: float, referente: str, dia: str | None):
        from opensac_terminal.telas.formularios import DialogoAvulso
        dlg = DialogoAvulso(self, "recibo", dados={
            "tipo": "recebimento" if self.tipo == "receber" else "pagamento", "pessoa": pessoa,
            "valor": f"{valor:.2f}".replace(".", ","), "data": _tela(dia or date.today().isoformat()), "referente": referente})
        dlg.grab_set()
        return dlg

    def formulario(self, tipo: str):
        """Carnê (todas as parcelas da venda da conta escolhida), promissória ou duplicata."""
        r = self.selecionada("Formulário")
        if not r:
            return
        numero, todas = r["id"], False
        if tipo == "carne":
            if not r.get("origem_id"):
                messagebox.showinfo("Carnê", "Esta conta não veio de uma venda a prazo; não há carnê.", parent=self)
                return
            numero = r["origem_id"]
        elif r.get("origem_id"):
            todas = messagebox.askyesno("Formulário", "Imprimir de todas as parcelas desta venda?\n(Sim: uma folha com 3 por "
                                        "página, pronta para cortar. Não: só a parcela escolhida.)", parent=self)
        try:
            _pdf(self.app.api.pdf_formulario(tipo, numero, todas), f"{tipo}.pdf")
        except ErroApi as e:
            messagebox.showerror("Formulário", str(e), parent=self)

    def boleto(self) -> bool:
        """Boletos das contas marcadas (escolhe a cobrança se houver mais de uma) e abre o PDF para imprimir."""
        from opensac_terminal.telas.boletos import emitir_e_imprimir
        ids = [r["id"] for r in self.marcadas() if not r["quitado"]]
        return emitir_e_imprimir(self, self.app, ids)

    def relatorios(self):
        """Menu com os relatórios de contas (abre na tela de relatórios já com o cliente do filtro)."""
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        nomes = RELATORIOS_RECEBER if self.tipo == "receber" else RELATORIOS_PAGAR
        parte = self.var_parte.get().strip()
        extra = {"parte_id": parte, "obs_venda": "1" if self.mostra_obs else ""}
        titulo = f"Relatórios — só do {_rotulo(self.tipo).lower()} {parte} {self.nome_da_parte(parte)}" if parte else "Relatórios"
        menu = tk.Menu(self, tearoff=0)
        for chave, rotulo in nomes:
            menu.add_command(label=rotulo, command=lambda k=chave: JanelaRelatorios(self.app, k, extra=extra, titulo=titulo))
        menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())


RELATORIOS_RECEBER = [("receber_emitidas", "Contas emitidas"), ("receber_emissao_baixa", "Emissão × recebimento"),
                      ("receber_prazos", "Prazos (a vencer e vencidas por faixa)"), ("receber_por_cliente", "Em aberto por cliente"),
                      ("receber_por_bairro", "Em aberto por bairro"), ("receber_por_vencimento", "Em aberto por vencimento"),
                      ("receber_total_cliente", "Total em aberto de cada cliente"), ("recebidas", "Contas recebidas"),
                      ("recebido_por_cliente", "Total recebido de cada cliente"),
                      ("receber_por_mes", "Total em aberto por mês"), ("recebido_por_mes", "Total recebido por mês"),
                      ("recebidas_detalhadas", "Contas recebidas detalhadas"),
                      ("recebido_por_meio", "Total recebido por cliente e meio de pagamento")]
RELATORIOS_PAGAR = [("pagar_emitidas", "Contas emitidas"), ("pagar_emissao_baixa", "Emissão × pagamento"),
                    ("pagar_prazos", "Prazos (a vencer e vencidas por faixa)"), ("pagar_por_fornecedor", "Em aberto por fornecedor"),
                    ("pagar_por_vencimento", "Em aberto por vencimento"), ("pagar_total_fornecedor", "Total em aberto de cada fornecedor"),
                    ("pagas", "Contas pagas"), ("pago_por_fornecedor", "Total pago a cada fornecedor"),
                    ("pagar_por_mes", "Total em aberto por mês"), ("pago_por_mes", "Total pago por mês"),
                    ("pagas_detalhadas", "Contas pagas detalhadas")]


def abrir_contas_da_parte(app, tipo: str, codigo, nome: str = "") -> JanelaContas:
    """Contas do cliente (receber) ou do fornecedor (pagar): código do cadastro daquele papel."""
    return JanelaContas(app, tipo, parte={"id": str(codigo), "nome": nome or f"código {codigo}"})


class DialogoChequeVenda(_Dialogo):
    """Configurações gerais > Vendas > “Pedir os dados do cheque”: banco, agência, conta, nº e emitente.
    No pré-datado com várias parcelas, os cheques seguintes recebem os números em sequência."""
    AJUDA = "cheques"

    def __init__(self, pai, emitente: str = "", parcelas: int = 1):
        super().__init__(pai, "Dados do cheque")
        self.var_banco, e = self.campo(0, 0, "Banco", largura=6)
        self.var_agencia, _ = self.campo(0, 1, "Agência", largura=8)
        self.var_conta, _ = self.campo(0, 2, "Conta", largura=12)
        self.var_numero, _ = self.campo(2, 0, "Nº do cheque" + (" (1º)" if parcelas > 1 else ""), largura=10)
        self.var_emitente, _ = self.campo(2, 1, "Emitente", emitente, largura=24, span=2)
        if parcelas > 1:
            ttk.Label(self.c, text=f"{parcelas} cheques: os números seguintes vêm em sequência.",
                      style="CardSuave.TLabel").grid(row=4, column=0, columnspan=3, sticky="w")
        e.focus_set()
        self.bind("<Return>", lambda _e: self.ok())

    def ok(self):
        if not self.var_numero.get().strip():
            messagebox.showinfo("Cheque", "Informe o número do cheque.", parent=self)
            return
        self.resultado = {"banco": self.var_banco.get().strip(), "agencia": self.var_agencia.get().strip(),
                          "conta": self.var_conta.get().strip(), "numero": self.var_numero.get().strip(),
                          "emitente": self.var_emitente.get().strip()}
        self.destroy()


class DialogoFiscalItem(_Dialogo):
    """Ctrl+I na venda: comissão (%) e ST/ICMS do item, mudados só nesta venda (vazio = o do cadastro do produto)."""
    AJUDA = "vendas"

    def __init__(self, pai, produto: dict, comissao: bool, impostos: bool):
        super().__init__(pai, f"Comissão e impostos — {produto.get('descricao', '')}"[:60])
        atual = produto.get("fiscal") or {}
        def txt(chave):
            v = atual.get(chave, produto.get(chave))
            return "" if v in (None, "") else f"{num_txt(v)}".replace(".", ",") if isinstance(v, (int, float)) else str(v)
        self.vars = {}
        if comissao:
            self.vars["comissao"], e = self.campo(0, 0, "Comissão (%)", txt("comissao"), 8)
            e.focus_set()
        if impostos:
            self.vars["situacao_tributaria"], _ = self.campo(0, 1, "Situação tributária (ST)", txt("situacao_tributaria"), 8)
            self.vars["icms"], _ = self.campo(0, 2, "ICMS (%)", txt("icms"), 8)
        self.bind("<Return>", lambda _e: self.ok())

    def ok(self):
        r = {}
        try:
            for chave, var in self.vars.items():
                texto = var.get().strip()
                r[chave] = (texto or None) if chave == "situacao_tributaria" else (para_numero(texto) if texto else None)
        except ValueError:
            messagebox.showinfo("Item", "Use números (ex.: 5 ou 2,5).", parent=self)
            return
        self.resultado = r
        self.destroy()


class DialogoAutorizacao(_Dialogo):
    """Autorização requerida: outro usuário (com a permissão) libera só esta operação."""
    AJUDA = "usuarios"

    def __init__(self, pai, motivo: str):
        super().__init__(pai, "Autorização requerida")
        ttk.Label(self.c, text=f"{motivo[:1].upper()}{motivo[1:]}.\nQuem tem a permissão pode liberar só esta vez:",
                  style="CardSuave.TLabel", wraplength=360).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.var_login, e = self.campo(1, 0, "Login", largura=16)
        self.var_senha, s = self.campo(1, 1, "Senha", largura=16)
        s.configure(show="•")
        e.focus_set()
        self.bind("<Return>", lambda _e: self.ok())

    def ok(self):
        if not self.var_login.get().strip() or not self.var_senha.get():
            return
        self.resultado = (self.var_login.get().strip(), self.var_senha.get())
        self.destroy()
