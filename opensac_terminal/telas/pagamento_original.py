"""Pagamento como no original: a janela “Meio de pagamento” (1 a 7) e, depois do OK, uma janela só da forma escolhida.

Se o valor for menor que o que falta, pergunta se informa outro meio (Sim volta para a lista; Não deixa a venda
pendente com o resto). Devolve `self.resultado` no mesmo formato da JanelaPagamento (as telas de Vendas e PDV
não mudam). Configurações locais > Vendas: “Pagamento como no original” (desligado = a janela única do OpenSAC).
"""
import tkinter as tk
from datetime import date, timedelta
from tkinter import messagebox, ttk

from opensac_core import pix
from opensac_core.dinheiro import arredondar
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    COR,
    Dica,
    Janela,
    autoajustar,
    botoes_ok_cancelar,
    brl,
    montar_grade,
    para_numero,
)

MEIOS = [("dinheiro", "Dinheiro"), ("cheque", "Cheque"), ("crediario", "Crediário"), ("cartao", "Cartão"),
         ("deposito", "Depósito"), ("transferencia", "Transferência"), ("pix", "Pix")]
DIAS_SEMANA = ["SEGUNDA-FEIRA", "TERÇA-FEIRA", "QUARTA-FEIRA", "QUINTA-FEIRA", "SEXTA-FEIRA", "SÁBADO", "DOMINGO"]


def _numero(texto: str) -> str:
    return f"{texto:.2f}".replace(".", ",")


def _data_tela(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _data_iso(texto: str) -> date:
    dia, mes, ano = texto.strip().split("/")
    return date(int(ano), int(mes), int(dia))


def _somar_mes(d: date, meses: int, dia: int) -> date:
    import calendar
    ano, mes = d.year + (d.month - 1 + meses) // 12, (d.month - 1 + meses) % 12 + 1
    return date(ano, mes, min(dia, calendar.monthrange(ano, mes)[1]))


def calcular_parcelas(total: float, qtd: int, emissao: date, prazo: int, intervalo: int,
                      dia_fixo: int | None = None) -> list[tuple[date, float]]:
    """Como o original: com Intervalo, 1ª em emissão + prazo inicial e as outras a cada `intervalo` dias corridos;
    com Dia fixo, todo mês no dia escolhido, a 1ª no primeiro desse dia depois do prazo inicial. O centavo que
    sobra vai na última parcela."""
    base = round(total / qtd, 2)
    valores = [base] * qtd
    valores[-1] = round(total - base * (qtd - 1), 2)
    inicio = emissao + timedelta(days=prazo)
    if dia_fixo:
        primeira = _somar_mes(inicio, 0, dia_fixo)
        if primeira < inicio:
            primeira = _somar_mes(inicio, 1, dia_fixo)
        datas = [_somar_mes(primeira, n, dia_fixo) for n in range(qtd)]
    else:
        datas = [inicio + timedelta(days=n * intervalo) for n in range(qtd)]
    return list(zip(datas, valores))


class _Dialogo(tk.Toplevel):
    """Janelinha de uma forma: corpo, OK e Cancelar (Enter = OK, Esc = Cancelar). `self.resultado` ou None."""

    def __init__(self, mestre, titulo: str):
        super().__init__(mestre)
        self.title(titulo)
        self.transient(mestre)
        self.resizable(False, False)
        self.configure(background=COR["fundo"])
        self.resultado = None
        self.c = ttk.Frame(self, padding=14)
        self.c.pack(fill="both", expand=True)
        self.rodape = ttk.Frame(self, padding=(14, 0, 14, 14))
        self.rodape.pack(fill="x")
        botoes_ok_cancelar(self.rodape, self.ok, self.destroy, padx=(0, 8))
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<KP_Enter>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def campo_valor(self, linha: int, rotulo: str, valor: float, coluna: int = 0) -> ttk.Entry:
        """Valor que já vem preenchido e SELECIONADO: digitar troca o número todo, Enter aceita como está."""
        ttk.Label(self.c, text=rotulo).grid(row=linha, column=coluna, sticky="w", padx=(0, 8), pady=4)
        var = tk.StringVar(value=_numero(valor))
        ent = ttk.Entry(self.c, textvariable=var, width=14, justify="right")
        ent.grid(row=linha, column=coluna + 1, sticky="ew", pady=4)
        autoajustar(ent, 2)
        ent.var = var
        self.after(60, lambda: (ent.focus_force(), ent.select_range(0, "end"), ent.icursor("end")))
        return ent

    def ler_valor(self, ent: ttk.Entry) -> float | None:
        try:
            v = round(para_numero(ent.var.get()), 2)
        except ValueError:
            v = -1
        if v <= 0:
            messagebox.showinfo(self.title(), "Informe um valor maior que zero.", parent=self)
            ent.focus_set()
            return None
        return v

    def esperar(self):
        self.grab_set()
        self.wait_window(self)
        return self.resultado

    def ok(self):  # cada forma preenche
        raise NotImplementedError


class DialogoValor(_Dialogo):
    """Dinheiro, Cheque, Depósito e Transferência: só o valor (já vem o que falta, selecionado)."""

    def __init__(self, mestre, titulo: str, restante: float, troco: bool = False):
        super().__init__(mestre, titulo)
        self.restante, self.troco = restante, troco
        self.e_valor = self.campo_valor(0, "Valor", restante)

    def ok(self):
        v = self.ler_valor(self.e_valor)
        if v is None:
            return
        if v > self.restante + 0.005 and not self.troco:
            messagebox.showinfo(self.title(), f"Valor maior que o que falta ({brl(self.restante)}).", parent=self)
            return
        self.resultado = v
        self.destroy()


NAO_INFORMAR = "(não informar)"


class DialogoCartao(_Dialogo):
    """Pagamento via cartão como no original, em passos: administradora, bandeira, tipo de pagamento e os dados
    (parcelas, valor total, data emissão, nº comprovante e nº autorização). Aqui nada além do valor é obrigatório:
    as listas têm “(não informar)” e o passo sem nenhum cadastro é pulado. Voltar (ou Backspace na lista) volta um passo."""

    TIPOS = [("credito", "Cartão de crédito"), ("debito", "Cartão de débito")]

    def __init__(self, mestre, restante: float, config: dict, bandeiras: list[dict], administradoras: list[dict] | None = None):
        super().__init__(mestre, "Pagamento via cartão")
        self.restante, self.config = restante, config
        self.escolhas = {"administradora": None, "bandeira": None, "tipo": "credito"}
        self.passos = []
        if administradoras:
            self.passos.append(("administradora", "Selecione a administradora de cartões", self._opcoes(administradoras)))
        if bandeiras:
            self.passos.append(("bandeira", "Selecione a bandeira do cartão", self._opcoes(bandeiras)))
        self.passos.append(("tipo", "Selecione o tipo de pagamento.", self.TIPOS))
        self.var_parcelas, self.var_taxa = tk.StringVar(value="1"), tk.StringVar()
        self.var_data = tk.StringVar(value=_data_tela(date.today()))
        self.var_comprovante, self.var_autorizacao = tk.StringVar(), tk.StringVar()
        self.var_valor = tk.StringVar(value=_numero(restante))
        self.var_autorizacao.trace_add("write", lambda *_: self._maiusculas())
        self.bt_voltar = ttk.Button(self.rodape, text="◀ Voltar", command=self.voltar)
        self.bt_voltar.pack(side="left")
        self.lista = None
        self.passo = 0
        self.mostrar()

    @staticmethod
    def _opcoes(cadastros: list[dict]) -> list[tuple]:
        return [(c["id"], c["nome"]) for c in cadastros] + [(None, NAO_INFORMAR)]

    def _maiusculas(self):  # o original grava a autorização em maiúsculas
        texto = self.var_autorizacao.get()
        if texto != texto.upper():
            self.var_autorizacao.set(texto.upper())

    def mostrar(self):
        for w in self.c.winfo_children():
            w.destroy()
        self.lista = None
        self.bt_voltar.configure(state="normal" if self.passo else "disabled")
        if self.passo == len(self.passos):
            return self._mostrar_dados()
        chave, titulo, opcoes = self.passos[self.passo]
        ttk.Label(self.c, text=titulo).pack(anchor="w", pady=(0, 8))
        quadro_lista = ttk.Frame(self.c)
        quadro_lista.pack(fill="both", expand=True)
        self.lista = tk.Listbox(quadro_lista, height=8, width=54, activestyle="none", exportselection=False, relief="solid", bd=1,
                                highlightthickness=0, background=COR["card"], foreground=COR["texto"],
                                selectbackground=COR["acento"], selectforeground="white")
        rolagem = ttk.Scrollbar(quadro_lista, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=rolagem.set)
        self.lista.pack(side="left", fill="both", expand=True)
        if len(opcoes) > 8:
            rolagem.pack(side="right", fill="y")
        for _valor, texto in opcoes:
            self.lista.insert("end", " " + texto)
        valores = [v for v, _t in opcoes]
        visto = self.passos[self.passo][0] in getattr(self, "_vistos", set())
        i = valores.index(self.escolhas[chave]) if (visto or chave == "tipo") and self.escolhas[chave] in valores else 0
        self.lista.selection_set(i)
        self.lista.activate(i)
        self.lista.see(i)
        self.lista.bind("<Double-1>", lambda _e: (self.ok(), "break")[1])
        self.lista.bind("<BackSpace>", lambda _e: self.voltar())
        self.lista.focus_set()

    def _mostrar_dados(self):
        ttk.Label(self.c, text="Informe os dados solicitados.").grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 2))
        ttk.Label(self.c, text=self.resumo(), style="Suave.TLabel").grid(row=1, column=0, columnspan=5, sticky="w", pady=(0, 8))
        tipo = self.escolhas["tipo"]
        # duas linhas para caber na mesma janela das listas, sem cortar em monitor pequeno
        campos = [("Parcelas", self.var_parcelas, 6, "center", "", (2, 0, 1)), ("Valor total", self.var_valor, 12, "right", "", (2, 1, 1)),
                  ("Data emissão", self.var_data, 11, "center", "Data que está no comprovante da maquininha", (2, 2, 1)),
                  ("Taxa (%)", self.var_taxa, 6, "right", "Taxa somada ao total, cobrada do cliente", (2, 3, 1)),
                  ("Nº comprovante", self.var_comprovante, 20, "left", "Número do comprovante de pagamento (NSU, CV, DOC). Opcional", (4, 0, 2)),
                  ("Nº autorização", self.var_autorizacao, 20, "left", "Número de autorização da transação. Opcional", (4, 2, 2))]
        for n, (rotulo, var, largura, lado, dica, (linha, coluna, vao)) in enumerate(campos):
            ttk.Label(self.c, text=rotulo).grid(row=linha, column=coluna, columnspan=vao, sticky="w", pady=(8 if linha == 4 else 0, 0))
            if n == 0:
                ent = self.cb_parcelas = ttk.Combobox(self.c, textvariable=var, width=4, values=[str(x) for x in range(1, 25)],
                                                      state="readonly" if tipo == "credito" else "disabled")
            else:
                ent = ttk.Entry(self.c, textvariable=var, width=largura, justify=lado)
            ent.grid(row=linha + 1, column=coluna, columnspan=vao, sticky="ew", padx=(0, 8))
            if dica:
                Dica(ent, dica)
            if n == 1:
                self.e_valor = ent
                ent.var = var
                autoajustar(ent, 2)
        if tipo == "debito":
            self.var_parcelas.set("1")
        self.var_taxa.set(str(self.config.get(f"taxa_{tipo}", "0") or "0").replace(".", ","))
        self.after(60, self._focar_valor)

    def _focar_valor(self):
        if self.winfo_exists() and self.e_valor.winfo_exists():
            self.e_valor.focus_force()
            self.e_valor.select_range(0, "end")

    def resumo(self) -> str:
        nomes = [dict(opcoes)[self.escolhas[chave]] for chave, _t, opcoes in self.passos if self.escolhas[chave] is not None]
        return "   •   ".join(nomes)

    def voltar(self):
        if self.passo:
            self.passo -= 1
            self.mostrar()

    def ok(self):
        if self.passo < len(self.passos):
            chave, _titulo, opcoes = self.passos[self.passo]
            sel = self.lista.curselection()
            self.escolhas[chave] = opcoes[sel[0] if sel else self.lista.index("active")][0]
            self._vistos = getattr(self, "_vistos", set()) | {chave}
            self.passo += 1
            return self.mostrar()
        v = self.ler_valor(self.e_valor)
        if v is None:
            return None
        aviso = None
        if v > self.restante + 0.005:
            aviso = f"Valor maior que o que falta ({brl(self.restante)})."
        try:
            taxa = para_numero(self.var_taxa.get() or "0")
            if not 0 <= taxa <= 100:
                raise ValueError
        except ValueError:
            aviso = aviso or "Confira a taxa (0 a 100%)."
        emissao = None
        try:
            emissao = _data_iso(self.var_data.get()) if self.var_data.get().strip() else None
        except ValueError:
            aviso = aviso or "Data emissão inválida (use DD/MM/AAAA)."
        comprovante, autorizacao = self.var_comprovante.get().strip(), self.var_autorizacao.get().strip()
        if len(comprovante) > 20 or len(autorizacao) > 128:
            aviso = aviso or "O nº do comprovante aceita até 20 letras ou números, e o da autorização até 128."
        if aviso:
            messagebox.showinfo("Cartão", aviso, parent=self)
            return None
        # data de hoje = a da venda (que pode ser outra, se a loja deixa mudar a data)
        self.resultado = {"forma": self.escolhas["tipo"], "valor": v, "taxa_pct": taxa, "parcelas": int(self.var_parcelas.get() or 1),
                          "bandeira_id": self.escolhas["bandeira"],
                          "cartao": {"administradora_id": self.escolhas["administradora"], "comprovante": comprovante,
                                     "autorizacao": autorizacao,
                                     "data": emissao.isoformat() if emissao and emissao != date.today() else ""}}
        self.destroy()
        return None


class DialogoPix(_Dialogo):
    """Pix como no original: nome da chave, data, histórico, valor, copia e cola com Copiar e o QR ao lado."""

    def __init__(self, mestre, restante: float, config: dict, venda: str = ""):
        super().__init__(mestre, "Pix")
        self.restante, self.config, self.codigo = restante, config, ""
        esq = ttk.Frame(self.c)
        esq.grid(row=0, column=0, sticky="nsew")
        ttk.Label(esq, text="Nome da chave").grid(row=0, column=0, sticky="w")
        nome = ("PIX " + (config.get("pix_nome") or "")).strip()
        self.app = getattr(mestre, "app", mestre)
        self.var_chave = tk.StringVar(value=nome if config.get("pix_chave") else "")
        linha_chave = ttk.Frame(esq)
        linha_chave.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        self.cb_chave = ttk.Combobox(linha_chave, textvariable=self.var_chave, state="readonly", width=30,
                                     values=[nome] if config.get("pix_chave") else [])
        self.cb_chave.pack(side="left", fill="x", expand=True)
        self.bt_chave = ttk.Button(linha_chave, text="…", width=3, command=self.cadastrar_chave, takefocus=0)
        self.bt_chave.pack(side="left", padx=(4, 0))
        Dica(self.bt_chave, "Cadastrar ou trocar a chave Pix da loja")
        ttk.Label(esq, text="Data").grid(row=0, column=1, sticky="w")
        ttk.Label(esq, text=_data_tela(date.today()), style="Caixa.TLabel", width=12).grid(row=1, column=1, sticky="ew")
        ttk.Label(esq, text="Histórico").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.var_hist = tk.StringVar(value="PIX RECEBIDO" + (f", VENDA: {venda}" if venda else ""))
        ttk.Entry(esq, textvariable=self.var_hist, width=36).grid(row=3, column=0, sticky="ew", padx=(0, 10))
        ttk.Label(esq, text="Valor").grid(row=2, column=1, sticky="w", pady=(8, 0))
        self.e_valor = ttk.Entry(esq, width=12, justify="right")
        self.e_valor.var = tk.StringVar(value=_numero(restante))
        self.e_valor.configure(textvariable=self.e_valor.var)
        self.e_valor.grid(row=3, column=1, sticky="ew")
        autoajustar(self.e_valor, 2)
        self.e_valor.bind("<FocusOut>", lambda _e: self.after_idle(self.gerar), add="+")
        self.after(60, lambda: (self.e_valor.focus_force(), self.e_valor.select_range(0, "end")))
        ttk.Label(esq, text="Copie e cole").grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.texto = tk.Text(esq, height=4, width=48, wrap="char", font=("TkFixedFont", 9), relief="flat")
        self.texto.grid(row=5, column=0, columnspan=2, sticky="ew")
        ttk.Button(esq, text="Copiar", command=self.copiar, takefocus=0).grid(row=6, column=1, sticky="e", pady=(6, 0))
        taxa = float(str(config.get("taxa_pix", "0") or 0).replace(",", "."))
        self.taxa_pct = taxa
        self.l_taxa = ttk.Label(esq, text="", style="Suave.TLabel")
        self.l_taxa.grid(row=6, column=0, sticky="w", pady=(6, 0))
        self.qr = tk.Canvas(self.c, width=200, height=200, background="white", highlightthickness=1,
                            highlightbackground=COR["borda"])
        self.qr.grid(row=0, column=1, sticky="n", padx=(10, 0))
        self.gerar()

    def gerar(self):
        from opensac_terminal.telas.pagamento import matriz_qr
        try:
            valor = round(para_numero(self.e_valor.var.get()), 2)
        except ValueError:
            return
        total = arredondar(valor * (1 + self.taxa_pct / 100), 2)
        self.l_taxa.config(text=f"Taxa {self.taxa_pct:g}%: cobra {brl(total)}" if self.taxa_pct else "")
        self.qr.delete("all")
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        c = self.config
        try:
            self.codigo = pix.payload(c.get("pix_chave", ""), c.get("pix_nome", ""), c.get("pix_cidade", ""), total)
        except Exception as e:  # noqa: BLE001  sem chave cadastrada: recebe pela maquininha/app e confirma
            self.codigo = ""
            self.qr.create_text(100, 100, text=f"Sem QR:\n{e}", width=180, justify="center")
            self.texto.configure(state="disabled")
            return
        self.texto.insert("1.0", self.codigo)
        self.texto.configure(state="disabled")
        matriz = matriz_qr(self.codigo)
        if matriz:
            n, borda = len(matriz), 2
            lado = max(2, 196 // (n + 2 * borda))
            for y, linha in enumerate(matriz):
                for x, v in enumerate(linha):
                    if v:
                        self.qr.create_rectangle((x + borda) * lado, (y + borda) * lado, (x + borda + 1) * lado,
                                                 (y + borda + 1) * lado, fill="black", outline="black")

    def cadastrar_chave(self):
        """Sem chave cadastrada (ou para trocar): cadastra aqui mesmo e o QR sai na hora."""
        d = DialogoChavePix(self, self.config)
        d.esperar()
        self.grab_set()
        if not d.resultado:
            return
        try:
            self.app.api.salvar_configuracoes(d.resultado)
        except ErroApi as e:
            messagebox.showerror("Pix", f"Não foi possível salvar a chave: {e}", parent=self)
            return
        self.config = {**self.config, **d.resultado}
        nome = ("PIX " + d.resultado["pix_nome"]).strip()
        self.cb_chave.configure(values=[nome])
        self.var_chave.set(nome)
        self.gerar()
        self.e_valor.focus_set()

    def copiar(self):
        if self.codigo:
            self.clipboard_clear()
            self.clipboard_append(self.codigo)

    def ok(self):
        v = self.ler_valor(self.e_valor)
        if v is None:
            return
        if v > self.restante + 0.005:
            messagebox.showinfo("Pix", f"Valor maior que o que falta ({brl(self.restante)}).", parent=self)
            return
        self.resultado = {"valor": v, "taxa_pct": self.taxa_pct}
        self.destroy()


class DialogoChavePix(_Dialogo):
    """Cadastro rápido da chave Pix (o mesmo de Configurações gerais > Pagamento e Pix)."""

    def __init__(self, mestre, config: dict):
        super().__init__(mestre, "Chave Pix")
        self.vars = {}
        for i, (chave, rotulo, largura) in enumerate((("pix_chave", "Chave Pix (CPF, CNPJ, celular, e-mail ou aleatória)", 40),
                                                      ("pix_nome", "Nome de quem recebe (até 25 letras)", 25),
                                                      ("pix_cidade", "Cidade (até 15 letras)", 15))):
            ttk.Label(self.c, text=rotulo).grid(row=2 * i, column=0, sticky="w", pady=(8 if i else 0, 0))
            self.vars[chave] = tk.StringVar(value=config.get(chave, "") or "")
            e = ttk.Entry(self.c, textvariable=self.vars[chave], width=largura)
            e.grid(row=2 * i + 1, column=0, sticky="w")
            if i == 0:
                self.after(60, e.focus_force)

    def ok(self):
        valores = {k: v.get().strip() for k, v in self.vars.items()}
        if not all(valores.values()):
            messagebox.showinfo("Chave Pix", "Preencha a chave, o nome e a cidade.", parent=self)
            return
        try:
            pix.payload(valores["pix_chave"], valores["pix_nome"], valores["pix_cidade"], 1.0)
        except Exception as e:  # noqa: BLE001  mostra o motivo (chave inválida, nome grande demais...)
            messagebox.showinfo("Chave Pix", str(e), parent=self)
            return
        self.resultado = valores
        self.destroy()


class DialogoParcelamento(_Dialogo):
    """“Parcelamento de contas a receber”, como no original: cliente, documento, data, total (já com o valor que
    falta, selecionado), juro de mora, Dia fixo ou Intervalo, parcelas, prazo inicial, intervalo, a grade das
    parcelas (duplo clique acerta data e valor), Diferença e Total parcelas, e o botão Calcular."""

    def __init__(self, mestre, app, restante: float, cliente: dict | None, config: dict, documento: str = "",
                 emissao: date | None = None, outro_cliente: bool = True, dividido: bool = False):
        super().__init__(mestre, "Parcelamento de contas a receber")
        self.app, self.restante, self.config = app, restante, config
        self.cliente, self.cliente_venda = cliente, cliente
        self.outro_cliente, self.dividido = outro_cliente, dividido
        self.emissao = emissao or date.today()
        self.documento = documento
        self.parcelas: list[list] = []  # [vencimento(date), valor]
        c = self.c
        ttk.Label(c, text="Cliente").grid(row=0, column=0, sticky="w")
        linha = ttk.Frame(c)
        linha.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 6))
        self.var_cod = tk.StringVar(value=str(cliente["id"]) if cliente else "")
        self.e_cod = ttk.Entry(linha, textvariable=self.var_cod, width=8, justify="right")
        self.e_cod.pack(side="left")
        self.e_cod.bind("<FocusOut>", lambda _e: self._cliente_pelo_codigo())
        self.e_cod.bind("<Alt-Down>", lambda _e: (self.localizar_cliente(), "break")[1])
        self.b_cli = ttk.Button(linha, text="…", width=2, style="Mini.TButton", takefocus=0, command=self.localizar_cliente)
        self.b_cli.pack(side="left", padx=(2, 6))
        self.l_nome = ttk.Label(linha, text=cliente["nome"] if cliente else "", style="Caixa.TLabel", width=40)
        self.l_nome.pack(side="left", fill="x", expand=True)

        def rotulo(r, col, texto):
            ttk.Label(c, text=texto).grid(row=r, column=col, sticky="w", padx=(0, 12))

        rotulo(2, 0, "Documento")
        rotulo(2, 1, "Data emissão")
        rotulo(2, 2, "Total")
        rotulo(2, 3, "Juro de mora")
        ttk.Label(c, text=documento or "(nº da venda)", style="Caixa.TLabel", width=14).grid(row=3, column=0, sticky="ew", padx=(0, 12))
        ttk.Label(c, text=_data_tela(self.emissao), style="Caixa.TLabel", width=12).grid(row=3, column=1, sticky="ew", padx=(0, 12))
        self.e_total = ttk.Entry(c, width=12, justify="right")
        self.e_total.var = tk.StringVar(value=_numero(restante))
        self.e_total.configure(textvariable=self.e_total.var)
        self.e_total.grid(row=3, column=2, sticky="ew", padx=(0, 12))
        autoajustar(self.e_total, 2)
        self.e_total.var.trace_add("write", lambda *_: self._travar_cliente())
        self._travar_cliente()
        self.var_juro = tk.StringVar(value=_numero(float(str(config.get("juros_padrao", "0") or 0).replace(",", "."))))
        e_juro = ttk.Entry(c, textvariable=self.var_juro, width=8, justify="right")
        e_juro.grid(row=3, column=3, sticky="ew")
        autoajustar(e_juro, 2)

        fixo = int(config.get("crediario_dia_fixo", "0") or 0)
        self.var_modo = tk.StringVar(value="fixo" if fixo else "intervalo")
        modo = ttk.LabelFrame(c, text="Vencimento", padding=6)
        modo.grid(row=4, column=0, rowspan=4, sticky="nsew", pady=(8, 0), padx=(0, 12))
        ttk.Radiobutton(modo, text="Dia fixo", value="fixo", variable=self.var_modo, command=self._modo).pack(anchor="w", pady=4)
        ttk.Radiobutton(modo, text="Intervalo", value="intervalo", variable=self.var_modo, command=self._modo).pack(anchor="w", pady=4)
        rotulo(4, 1, "Parcelas")
        rotulo(4, 2, "Dia do vencimento")
        rotulo(4, 3, "Diferença")
        self.var_qtd = tk.StringVar(value=str(config.get("crediario_parcelas", "1") or "1"))
        self.var_dia = tk.StringVar(value=str(fixo or self.emissao.day))
        ttk.Spinbox(c, from_=1, to=200, textvariable=self.var_qtd, width=6, command=self.calcular).grid(
            row=5, column=1, sticky="ew", padx=(0, 12))
        self.s_dia = ttk.Spinbox(c, from_=1, to=31, textvariable=self.var_dia, width=6, command=self.calcular)
        self.s_dia.grid(row=5, column=2, sticky="ew", padx=(0, 12))
        self.l_dif = ttk.Label(c, text="0,00", style="Caixa.TLabel", anchor="e", width=12)
        self.l_dif.grid(row=5, column=3, sticky="ew")
        rotulo(6, 1, "Prazo inicial")
        rotulo(6, 2, "Intervalo")
        rotulo(6, 3, "Total parcelas")
        self.var_prazo = tk.StringVar(value=str(config.get("crediario_prazo_inicial", "30") or "30"))
        self.var_intervalo = tk.StringVar(value=str(config.get("crediario_intervalo", "30") or "30"))
        ttk.Spinbox(c, from_=0, to=365, textvariable=self.var_prazo, width=6, command=self.calcular).grid(
            row=7, column=1, sticky="ew", padx=(0, 12))
        self.s_intervalo = ttk.Spinbox(c, from_=1, to=365, textvariable=self.var_intervalo, width=6, command=self.calcular)
        self.s_intervalo.grid(row=7, column=2, sticky="ew", padx=(0, 12))
        self.l_soma = ttk.Label(c, text="0,00", style="Caixa.TLabel", anchor="e", width=12)
        self.l_soma.grid(row=7, column=3, sticky="ew")
        self.grade = montar_grade(c, [("n", "Parcela", 60, "e", False), ("doc", "Documento", 110, "w", False),
                                      ("venc", "Vencimento", 100, "center", False), ("dia", "Dia", 130, "w", True),
                                      ("valor", "Valor", 100, "e", False)], height=7)
        self.grade.grid(row=8, column=0, columnspan=4, sticky="nsew", pady=(10, 0))
        self.grade.bind("<Double-1>", lambda _e: self.editar())
        self.grade.bind("<Return>", lambda _e: (self.editar(), "break")[1])
        b_calcular = ttk.Button(self.rodape, text="⚡ Calcular", command=self.calcular)
        b_calcular.pack(side="left")
        b_calcular.lower()  # Tab: grade, Calcular, OK, Cancelar
        for w in (self.e_total, e_juro):
            w.bind("<FocusOut>", lambda _e: self.calcular(), add="+")
        self._modo()
        self.after(60, lambda: (self.e_total.focus_force(), self.e_total.select_range(0, "end")))

    # ---------- cliente ----------
    def _travar_cliente(self) -> None:
        """O crediário é do cliente da venda, como no original. Outro cliente só no pagamento dividido (já há outra parte, ou
        esta paga menos que o total) com o modo Livre ligado; venda sem cliente escolhe aqui."""
        if self.cliente_venda is None:
            return
        try:
            menor = self._total() < self.restante - 0.005
        except ValueError:
            menor = False
        pode = self.outro_cliente and (self.dividido or menor)
        for w in (self.e_cod, self.b_cli):
            w.configure(state="normal" if pode else "disabled")
        if not pode and (self.cliente or {}).get("id") != self.cliente_venda["id"]:
            self.cliente = self.cliente_venda
            self.var_cod.set(str(self.cliente["id"]))
            self.l_nome.config(text=self.cliente["nome"])

    def _cliente_pelo_codigo(self):
        cod = self.var_cod.get().strip()
        if not cod:
            self.cliente = None
            self.l_nome.config(text="")
            return
        if self.cliente and str(self.cliente["id"]) == cod:
            return
        try:
            achado = next((c for c in self.app.api.clientes() if str(c["id"]) == cod and c.get("ativo", 1)), None)
        except ErroApi:
            achado = None
        self.cliente = achado
        self.l_nome.config(text=achado["nome"] if achado else "não cadastrado")

    def localizar_cliente(self):
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        j = JanelaLocalizarPessoa(self.app, "cliente")
        j.transient(self)
        self.wait_window(j)
        if getattr(j, "escolhido", None):
            self.cliente = j.escolhido
            self.var_cod.set(str(j.escolhido["id"]))
            self.l_nome.config(text=j.escolhido["nome"])
        self.grab_set()

    # ---------- parcelas ----------
    def _modo(self):
        fixo = self.var_modo.get() == "fixo"
        self.s_dia.configure(state="normal" if fixo else "disabled")
        self.s_intervalo.configure(state="disabled" if fixo else "normal")
        self.calcular()

    def _total(self) -> float:
        return round(para_numero(self.e_total.var.get()), 2)

    def calcular(self) -> bool:
        try:
            total, qtd = self._total(), int(self.var_qtd.get())
            prazo, intervalo = int(self.var_prazo.get()), int(self.var_intervalo.get())
            dia = int(self.var_dia.get()) if self.var_modo.get() == "fixo" else None
            if total <= 0 or not 1 <= qtd <= 200 or not 0 <= prazo <= 365 or not 1 <= intervalo <= 365 or (dia and not 1 <= dia <= 31):
                raise ValueError
        except ValueError:
            return False
        self.parcelas = [[d, v] for d, v in calcular_parcelas(total, qtd, self.emissao, prazo, intervalo, dia)]
        self._mostrar()
        return True

    def _mostrar(self):
        self.grade.delete(*self.grade.get_children())
        for n, (venc, valor) in enumerate(self.parcelas, start=1):
            doc = f"{self.documento}-{n}" if self.documento else f"(venda)-{n}"
            self.grade.insert("", "end", iid=str(n - 1), values=(n, doc, _data_tela(venc), DIAS_SEMANA[venc.weekday()], _numero(valor)))
        soma = round(sum(v for _d, v in self.parcelas), 2)
        try:
            dif = round(self._total() - soma, 2)
        except ValueError:
            dif = 0.0
        self.l_soma.config(text=_numero(soma))
        self.l_dif.config(text=_numero(dif), foreground=COR["vermelho"] if abs(dif) > 0.005 else COR["texto"])

    def editar(self):
        from tkinter import simpledialog
        sel = self.grade.selection()
        if not sel:
            return
        i = int(sel[0])
        venc, valor = self.parcelas[i]
        nova = simpledialog.askstring("Parcela", f"Vencimento da parcela {i + 1} (DD/MM/AAAA):", initialvalue=_data_tela(venc), parent=self)
        if nova is None:
            return
        novo_valor = simpledialog.askstring("Parcela", f"Valor da parcela {i + 1}:", initialvalue=_numero(valor), parent=self)
        if novo_valor is None:
            return
        try:
            d, v = _data_iso(nova), round(para_numero(novo_valor), 2)
            if v <= 0 or d < self.emissao:
                raise ValueError
        except ValueError:
            messagebox.showinfo("Parcela", "Data (a partir da emissão) ou valor inválido.", parent=self)
            return
        self.parcelas[i] = [d, v]
        self._mostrar()

    def ok(self):
        self._cliente_pelo_codigo()
        if self.cliente is None:
            messagebox.showinfo("Crediário", "Crediário precisa de cliente: digite o código ou use o “…”.", parent=self)
            self.e_cod.focus_set()
            return
        try:
            total = self._total()
            juro = round(para_numero(self.var_juro.get() or "0"), 2)
            if not 0 <= juro <= 100:
                raise ValueError
        except ValueError:
            messagebox.showinfo("Crediário", "Confira o total e o juro de mora (0 a 100%).", parent=self)
            return
        if total <= 0 or total > self.restante + 0.005:
            messagebox.showinfo("Crediário", f"O total precisa ser maior que zero e até {brl(self.restante)}.", parent=self)
            return
        if not self.parcelas:
            self.calcular()
        if abs(total - sum(v for _d, v in self.parcelas)) > 0.005:
            messagebox.showinfo("Crediário", "A diferença precisa ser zero: acerte as parcelas ou clique em Calcular.", parent=self)
            return
        self.resultado = {"valor": total, "juro": juro, "cliente": self.cliente, "parcelas": len(self.parcelas),
                          "plano": [{"vencimento": d.isoformat(), "valor": v} for d, v in self.parcelas]}
        self.destroy()


class PagamentoOriginal(Janela):
    """A janela “Meio de pagamento”. Mesma entrada e saída da JanelaPagamento: (app, total, cliente, config, inicial)."""
    AJUDA = "pagamento"
    ATALHOS_TELA = [("1 a 7", "Escolher o meio"), ("↑ ↓", "Trocar"), ("Enter", "OK"), ("Esc", "Voltar para a venda")]

    def __init__(self, app, total: float, cliente: dict | None, config: dict, inicial: str = "dinheiro"):
        super().__init__(app, "Meio de pagamento", "340x400")
        self.total, self.cliente, self.config = round(total, 2), cliente, config or {}
        self.modo_dividido = self.config.get("pagamento_dividido", "original")
        self.resultado: dict | None = None
        self.partes: list[dict] = []
        self.resizable(False, False)
        self.l_falta = ttk.Label(self, text="", font=(app.familia, 12, "bold"), foreground=COR["acento_escuro"])
        self.l_falta.pack(anchor="w", padx=16, pady=(12, 0))
        caixa = ttk.LabelFrame(self, padding=(14, 6))
        caixa.pack(fill="both", expand=True, padx=16, pady=10)
        self.var = tk.StringVar(value="crediario" if inicial == "crediario" else "dinheiro")
        self.botoes = []
        for n, (chave, nome) in enumerate(MEIOS, start=1):
            b = ttk.Radiobutton(caixa, text=f"{n} - {nome}", value=chave, variable=self.var)
            b.pack(anchor="w", pady=3)
            b.bind("<Double-1>", lambda _e: self.after_idle(self.ok))
            self.botoes.append(b)
            self.bind(str(n), lambda _e, c=chave: self.var.set(c))
            self.bind(f"<KP_{n}>", lambda _e, c=chave: self.var.set(c))
        for alvo in (self, *self.botoes):  # nos botões também: o teclado do programa não leva o foco embora
            for tecla, passo in (("<Up>", -1), ("<Down>", 1), ("<KP_Up>", -1), ("<KP_Down>", 1)):
                alvo.bind(tecla, lambda _e, d=passo: (self.mover(d), "break")[1])
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", padx=16, pady=(0, 14))
        botoes_ok_cancelar(rodape, self.ok, self.destroy, padx=(0, 8))
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<KP_Enter>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self._falta()
        self.after(80, self._focar)

    @property
    def restante(self) -> float:
        return round(self.total - sum(p["valor"] for p in self.partes), 2)

    def _falta(self):
        pago = self.total - self.restante
        self.l_falta.config(text=f"Total {brl(self.total)}" + (f" · falta {brl(self.restante)}" if pago > 0.005 else ""))

    def _focar(self):
        if self.winfo_exists():
            i = [c for c, _n in MEIOS].index(self.var.get())
            self.botoes[i].focus_force()

    def mover(self, passo: int):
        ordem = [c for c, _n in MEIOS]
        i = (ordem.index(self.var.get()) + passo) % len(ordem)
        self.var.set(ordem[i])
        self.botoes[i].focus_set()

    def _cadastros_cartao(self) -> tuple[list[dict], list[dict]]:
        """(bandeiras, administradoras) ativas; sem cadastro, a janela pula aquele passo."""
        try:
            resp = self.app.api.bandeiras(ativas=True)
        except ErroApi:
            return [], []
        return resp["bandeiras"], resp.get("administradoras") or []

    def ok(self):
        meio = self.var.get()
        restante = self.restante
        self.withdraw()  # como no original: a lista fecha e abre a janela da forma
        parte = self._perguntar(meio, restante)
        if not self.winfo_exists():
            return
        if parte is None:  # cancelou a janela da forma: volta para a lista
            self.deiconify()
            self._focar()
            return
        if (self.modo_dividido == "original" and parte["forma"] in ("crediario", "cheque_pre")
                and any(p["forma"] in ("crediario", "cheque_pre") for p in self.partes)):
            messagebox.showinfo("Pagamento", "Igual ao original: só um crediário por venda.", parent=self.app)
            self.deiconify()
            return
        self.partes.append(parte)
        if self.restante > 0.005:
            if self.modo_dividido == "uma":
                self.partes.pop()
                messagebox.showinfo("Pagamento", "Pagamento dividido desligado nas configurações: "
                                    f"esta forma precisa pagar {brl(restante)}.", parent=self.app)
                self.deiconify()
                return
            if messagebox.askyesno("Pagamento", f"Valor menor que o total: falta {brl(self.restante)}.\n\n"
                                   "Informar outro meio de pagamento?", parent=self.app):
                self._falta()
                self.var.set("dinheiro")
                self.deiconify()
                self._focar()
                return
            self.resultado = {"pendente": True, "partes": list(self.partes), "resto": self.restante}
            self.destroy()
            return
        self._concluir()

    def _perguntar(self, meio: str, restante: float) -> dict | None:
        base = {"parcelas": 1, "taxa_pct": 0.0, "bandeira_id": None, "cliente_id": None, "nome_cliente": ""}
        mestre = self.master
        if meio in ("dinheiro", "cheque", "deposito", "transferencia"):
            v = DialogoValor(mestre, dict(MEIOS)[meio], restante, troco=meio == "dinheiro").esperar()
            if v is None:
                return None
            valor = min(v, restante)
            return {**base, "forma": meio, "valor": valor, "recebido": v, "rotulo": dict(MEIOS)[meio], "taxa": 0.0}
        if meio == "cartao":
            r = DialogoCartao(mestre, restante, self.config, *self._cadastros_cartao()).esperar()
            if r is None:
                return None
            taxa = arredondar(r["valor"] * r["taxa_pct"] / 100, 2)
            if not self._na_maquininha(r, r["forma"], r["valor"] + taxa):
                return None
            rotulo = "Cartão de crédito" if r["forma"] == "credito" else "Cartão de débito"
            return {**base, **r, "recebido": r["valor"], "rotulo": rotulo, "taxa": taxa}
        if meio == "pix":
            r = DialogoPix(mestre, restante, self.config).esperar()
            if r is None:
                return None
            if (self.config.get("tef_integrador") and messagebox.askyesno("Pix", "Cobrar este Pix na maquininha?", parent=mestre)
                    and not self._na_maquininha(r, "pix", r["valor"] + arredondar(r["valor"] * r["taxa_pct"] / 100, 2))):
                return None
            return {**base, "forma": "pix", "cartao": r.get("cartao"), "valor": r["valor"], "taxa_pct": r["taxa_pct"], "recebido": r["valor"],
                    "rotulo": "Pix", "taxa": arredondar(r["valor"] * r["taxa_pct"] / 100, 2)}
        r = DialogoParcelamento(mestre, self.app, restante, self.cliente, self.config,
                                outro_cliente=self.modo_dividido == "livre", dividido=bool(self.partes)).esperar()
        if r is None:
            return None
        if self.cliente is None:  # venda sem cliente: o do crediário passa a ser o cliente da venda
            self.cliente = r["cliente"]
        outro = self.cliente and r["cliente"]["id"] != self.cliente["id"]
        return {**base, "forma": "crediario", "valor": r["valor"], "recebido": r["valor"], "parcelas": r["parcelas"],
                "plano": r["plano"], "juro": r["juro"], "rotulo": "Crediário", "taxa": 0.0,
                "cliente_id": r["cliente"]["id"], "nome_cliente": r["cliente"]["nome"] if outro else "",
                "cliente": r["cliente"]}

    def _na_maquininha(self, r: dict, forma: str, valor: float) -> bool:
        """Maquininha pela internet (desligada de fábrica): cobra nela e põe o comprovante no pagamento. False = não foi pago."""
        if not self.config.get("tef_integrador"):
            return True
        from opensac_terminal.telas.maquininha import cobrar_na_maquininha
        pago = cobrar_na_maquininha(self.master, self.app.api, forma, valor, int(r.get("parcelas") or 1), (self.cliente or {}).get("id"))
        if pago is None:
            return False
        r["cartao"] = {**(r.get("cartao") or {}), **pago}
        return True

    def _concluir(self):
        p = self.partes
        cliente_venda = next((x["cliente"] for x in p if x.get("cliente") and not x["nome_cliente"]), None)
        if len(p) == 1 and not p[0]["nome_cliente"]:
            x = p[0]
            self.resultado = dict(forma=x["forma"], recebido=x["recebido"] if x["forma"] == "dinheiro" else None,
                                  parcelas=x["parcelas"], taxa_pct=x["taxa_pct"], bandeira_id=x["bandeira_id"],
                                  cartao=x.get("cartao"),
                                  plano=x.get("plano"), juro=x.get("juro"))
        else:
            self.resultado = dict(forma="varias", parcelas=1, pagamentos=[
                {**{k: x.get(k) for k in ("forma", "valor", "parcelas", "taxa_pct", "bandeira_id", "recebido", "cliente_id",
                                          "plano", "juro", "cartao")}} for x in p])
        if cliente_venda:
            self.resultado["cliente"] = cliente_venda
        self.destroy()


def janela_pagamento(app, total, cliente, config, inicial="dinheiro"):
    """A janela de pagamento escolhida em Configurações locais > Vendas (padrão: como no original)."""
    from opensac_terminal.opcoes_locais import opcao
    if opcao("pagamento_original"):
        return PagamentoOriginal(app, total, cliente, config, inicial)
    from opensac_terminal.telas.pagamento import JanelaPagamento
    return JanelaPagamento(app, total, cliente, config, inicial)
