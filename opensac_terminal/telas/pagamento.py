"""Janela de forma de pagamento (F2 na venda): 1 Dinheiro · 2 Crédito · 3 Débito · 4 Pix · 5 Crediário.

Pagamento dividido: valor menor que o que falta vira uma parte e a janela pede a próxima forma (Pix + dinheiro,
Pix de duas pessoas, dois crediários, crediário no nome de outro cliente…).
"""
import sys
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from opensac_core import pix
from opensac_core.dinheiro import arredondar
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import COR, Janela, autoajustar, brl, para_numero
from opensac_terminal.telas.pagamento_original import (
    NAO_INFORMAR,
    _data_iso,
    _data_tela,
)

OPCOES = [("dinheiro", "Dinheiro"), ("credito", "Cartão de crédito"), ("debito", "Cartão de débito"),
          ("pix", "Pix"), ("crediario", "Crediário")]


def matriz_qr(texto: str):
    """Matriz do QR Code (linhas de 0/1) com o segno embutido em _vendor; None se não der para gerar."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_vendor"))
        import segno
        return [list(linha) for linha in segno.make(texto, error="m", micro=False).matrix]
    except Exception:  # noqa: BLE001 - sem QR ainda dá para usar o copia e cola
        return None
    finally:
        sys.path.pop(0)


class JanelaPagamento(Janela):
    """Escolhe a forma, mostra taxa/troco/QR e devolve `self.resultado` (ou None se cancelar)."""
    AJUDA = "pagamento"
    ATALHOS_TELA = [("1 a 5", "Escolher a forma (na lista)"), ("Alt + 1 a 5", "Escolher estando num campo"),
                    ("Enter", "Concluir a venda (valor menor: vira uma parte e pede a próxima forma)"),
                    ("Ctrl + Z", "Desfazer a última parte"), ("Esc", "Voltar para a venda")]


    def __init__(self, app, total: float, cliente: dict | None, config: dict, inicial: str = "dinheiro"):
        super().__init__(app, "Forma de pagamento", "460x760")
        self.total, self.cliente, self.config = round(total, 2), cliente, config
        self.modo_dividido = (config or {}).get("pagamento_dividido", "original")
        self.resultado: dict | None = None
        self.forma = inicial
        self.partes: list[dict] = []        # partes já pagas (pagamento dividido)
        self.cliente_parte: dict | None = None  # crediário desta parte no nome de outro cliente
        self.minsize(440, 700)
        self.rotulo_total = ttk.Label(self, text=f"Total  {brl(self.total)}", font=(app.familia, 15, "bold"),
                                      foreground=COR["acento_escuro"])
        self.rotulo_total.pack(anchor="w", padx=16, pady=(14, 4))
        self.quadro_partes = ttk.Frame(self, style="Plano.TFrame")
        self.quadro_partes.pack(fill="x", padx=16)
        self.lista = tk.Frame(self, background=COR["fundo"], takefocus=1, highlightthickness=0)
        self.lista.pack(fill="x", padx=16)
        self.linhas = {}
        for n, (chave, nome) in enumerate(OPCOES, start=1):
            linha = tk.Label(self.lista, text=f"  {n}   {nome}", anchor="w", font=(app.familia, 12), padx=10, pady=7,
                             background=COR["card"], foreground=COR["texto"], cursor="hand2")
            linha.pack(fill="x", pady=2)
            linha.bind("<Button-1>", lambda _e, c=chave: self.escolher(c))
            self.linhas[chave] = linha
            # número sozinho escolhe quando o foco está na lista (e ele fica na lista); dentro de um campo ele digita
            # o valor (use Alt+número ou ↑/↓)
            for tecla in (str(n), f"<KP_{n}>"):  # na janela toda, menos dentro de um campo de digitar
                self.bind(tecla, lambda e, c=chave: None if self._digitando(e) else self.escolher(c, foco=False) or "break")
            for tecla in (f"<Alt-Key-{n}>", f"<Control-Key-{n}>"):
                self.bind(tecla, lambda _e, c=chave: self.escolher(c) or "break")
        for tecla, passo in (("<Up>", -1), ("<Down>", 1), ("<KP_Up>", -1), ("<KP_Down>", 1)):
            self.bind(tecla, lambda e, d=passo: None if self._digitando(e) else self.mover(d, foco=False) or "break")
        self.bind("<Right>", lambda e: None if self._digitando(e) else self._ir_ao_valor() or "break")
        self.lista.bind("<KP_Enter>", lambda _e: self._ir_ao_valor() or "break")
        self.lista.bind("<FocusIn>", lambda _e: self._marcar_lista(True), add="+")
        self.lista.bind("<FocusOut>", lambda _e: self._marcar_lista(False), add="+")
        self.dica_teclas = ttk.Label(self, text=f"1 a {len(OPCOES)} ou ↑ ↓ trocam a forma · Tab ou → vai para o valor · Enter conclui",
                                     style="Suave.TLabel")
        self.dica_teclas.pack(anchor="w", padx=16, pady=(2, 0))
        self.detalhe = ttk.Frame(self, style="Card.TFrame", padding=12)
        self.detalhe.pack(fill="both", expand=True, padx=16, pady=10)
        self.corpo = ttk.Frame(self.detalhe, style="Plano.TFrame")
        self.corpo.pack(fill="both", expand=True)
        self.aviso = ttk.Label(self, text="", style="Erro.TLabel", wraplength=420)
        self.aviso.pack(anchor="w", padx=16)
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", padx=16, pady=(4, 14))
        self.botao_ok = ttk.Button(rodape, text="✓ Concluir venda", style="Primario.TButton", command=self.confirmar)
        self.botao_ok.pack(side="left")
        ttk.Button(rodape, text="Cancelar", command=self.destroy).pack(side="right")
        self.bind("<Return>", lambda _e: self.confirmar() or "break")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Control-z>", lambda _e: self.desfazer_parte() or "break")
        self.var_valor, self.var_taxa, self.var_parcelas = tk.StringVar(), tk.StringVar(), tk.StringVar(value="1")
        self.var_parte = tk.StringVar()
        self.var_parte.trace_add("write", lambda *_: self._troco())
        self.var_bandeira = tk.StringVar()
        self._cartoes: tuple[list[dict], list[dict]] | None = None
        self.var_administradora, self.var_vezes, self.var_data = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.var_comprovante, self.var_autorizacao = tk.StringVar(), tk.StringVar()
        self.var_autorizacao.trace_add("write", lambda *_: self._maiusculas())
        self.var_vezes.trace_add("write", lambda *_: self._troco())
        self.var_parcelas_iniciada = False  # as parcelas padrão da configuração entram só na primeira vez
        self.var_valor.trace_add("write", lambda *_: self._troco())
        self.var_taxa.trace_add("write", lambda *_: self._troco())
        self.escolher(inicial, foco=False)
        self.grab_set()
        self.lista.focus_set()
        self.after(80, self._garantir_foco)

    def _garantir_foco(self) -> None:
        """Windows: a janela às vezes abre sem o foco. Se a pessoa já foi para um campo, o cursor fica onde ela pôs."""
        if self.winfo_exists() and not isinstance(self.focus_get(), (ttk.Entry, tk.Entry)):
            self.lista.focus_force()

    def mover(self, passo: int, foco: bool = False):
        """↑/↓: forma anterior / seguinte (dá a volta)."""
        ordem = [c for c, _n in OPCOES]
        i = ordem.index(self.forma) if self.forma in ordem else 0
        self.escolher(ordem[(i + passo) % len(ordem)], foco=foco)

    @staticmethod
    def _digitando(evento) -> bool:
        """A tecla veio de um campo de digitar (valor, parcelas, bandeira): lá o número digita e a seta é do campo."""
        return isinstance(evento.widget, (ttk.Entry, tk.Entry, ttk.Spinbox, ttk.Combobox, tk.Text))

    def _ir_ao_valor(self):
        if self.entrada is not None:
            self.entrada.focus_set()

    def _marcar_lista(self, com_foco: bool):
        """A lista mostra que está com o foco (borda), para saber que os números escolhem a forma."""
        self.lista.config(highlightthickness=2 if com_foco else 0, highlightcolor=COR["acento"])

    def _cadastros_cartao(self) -> tuple[list[dict], list[dict]]:
        """(administradoras, bandeiras) ativas, lidas uma vez. Sem cadastro, a caixa de escolha nem aparece."""
        if self._cartoes is None:
            try:
                resp = self.app.api.bandeiras(ativas=True)
                self._cartoes = (resp.get("administradoras") or [], resp["bandeiras"])
            except ErroApi:
                self._cartoes = ([], [])
        return self._cartoes

    def _maiusculas(self):  # o original grava a autorização em maiúsculas
        texto = self.var_autorizacao.get()
        if texto != texto.upper():
            self.var_autorizacao.set(texto.upper())

    def _campos_cartao(self, forma: str):
        """Os mesmos dados da janela "Pagamento via cartão", numa tela só e em duas colunas (cabe em monitor de 768)."""
        quadro = ttk.Frame(self.corpo, style="Plano.TFrame")
        quadro.pack(fill="x")
        for c in range(6):
            quadro.columnconfigure(c, weight=1, uniform="cartao")

        def rotulo(texto, linha, coluna, vao):
            ttk.Label(quadro, text=texto, style="CardSuave.TLabel").grid(row=linha, column=coluna, columnspan=vao, sticky="w")

        def por(w, linha, coluna, vao):
            w.grid(row=linha + 1, column=coluna, columnspan=vao, sticky="ew", padx=(0, 6), pady=(0, 6))
            return w

        administradoras, bandeiras = self._cadastros_cartao()
        listas = [("Administradora", self.var_administradora, administradoras), ("Bandeira do cartão", self.var_bandeira, bandeiras)]
        listas = [x for x in listas if x[2]]
        for n, (nome, var, cadastro) in enumerate(listas):
            var.set(NAO_INFORMAR)
            rotulo(nome, 0, n * 3, 3)
            cb = por(ttk.Combobox(quadro, textvariable=var, state="readonly", width=12,
                                  values=[NAO_INFORMAR] + [x["nome"] for x in cadastro]), 0, n * 3, 3)
            if var is self.var_bandeira:
                self.cb_bandeira = cb
        self.var_vezes.set("1")
        self.var_data.set(_data_tela(date.today()))
        self.var_comprovante.set("")
        self.var_autorizacao.set("")
        rotulo("Parcelas", 2, 0, 2)
        por(ttk.Combobox(quadro, textvariable=self.var_vezes, width=4, values=[str(x) for x in range(1, 25)],
                         state="readonly" if forma == "credito" else "disabled"), 2, 0, 2)
        rotulo("Taxa (%)", 2, 2, 2)
        por(ttk.Entry(quadro, textvariable=self.var_taxa, width=6), 2, 2, 2)
        rotulo("Data emissão", 2, 4, 2)
        por(ttk.Entry(quadro, textvariable=self.var_data, width=10), 2, 4, 2)
        rotulo("Nº comprovante", 4, 0, 3)
        por(ttk.Entry(quadro, textvariable=self.var_comprovante, width=12), 4, 0, 3)
        rotulo("Nº autorização", 4, 3, 3)
        por(ttk.Entry(quadro, textvariable=self.var_autorizacao, width=12), 4, 3, 3)

    def _dados_cartao(self) -> dict | None:
        """Nada é obrigatório; ValueError com o texto do aviso quando algo foi digitado errado."""
        if self.forma not in ("credito", "debito"):
            return None
        texto_data = self.var_data.get().strip()
        try:
            emissao = _data_iso(texto_data) if texto_data else None
        except ValueError:
            raise ValueError("Data emissão inválida (use DD/MM/AAAA).") from None
        comprovante, autorizacao = self.var_comprovante.get().strip(), self.var_autorizacao.get().strip()
        if len(comprovante) > 20 or len(autorizacao) > 128:
            raise ValueError("O nº do comprovante aceita até 20 letras ou números, e o da autorização até 128.")
        return {"administradora_id": self._id_escolhido(0, self.var_administradora), "comprovante": comprovante, "autorizacao": autorizacao,
                "data": emissao.isoformat() if emissao and emissao != date.today() else ""}

    def _id_escolhido(self, qual: int, var: tk.StringVar) -> int | None:
        return next((x["id"] for x in self._cadastros_cartao()[qual] if x["nome"] == var.get()), None)

    def _taxa_pct(self) -> float:
        chave = {"credito": "taxa_credito", "debito": "taxa_debito", "pix": "taxa_pix"}.get(self.forma)
        padrao = self.config.get(chave, "0") if chave else "0"
        texto = self.var_taxa.get().strip() or padrao
        return para_numero(texto) if texto else 0.0

    @property
    def restante(self) -> float:
        """Quanto ainda falta pagar (o total menos as partes já lançadas)."""
        return round(self.total - sum(p["valor"] for p in self.partes), 2)

    def _valor_desta_forma(self) -> float:
        """Valor que esta forma paga: o digitado em "Valor nesta forma" ou tudo o que falta. Dinheiro: o entregue, até o que falta."""
        if self.forma == "dinheiro":
            texto = self.var_valor.get().strip()
            return min(para_numero(texto), self.restante) if texto else self.restante
        texto = self.var_parte.get().strip()
        return round(para_numero(texto), 2) if texto else self.restante

    def _total_com_taxa(self) -> tuple[float, float]:
        try:
            pct = self._taxa_pct() if self.forma in ("credito", "debito", "pix") else 0.0
            base = self._valor_desta_forma()
        except ValueError:
            pct, base = 0.0, self.restante
        taxa = arredondar(base * pct / 100, 2)
        return taxa, round(base + taxa, 2)

    def _mostrar_partes(self):
        for w in self.quadro_partes.winfo_children():
            w.destroy()
        if not self.partes:
            return
        for p in self.partes:
            extra = f" {p['parcelas']}x" if p["parcelas"] > 1 else ""
            dono = f" — {p['nome_cliente']}" if p.get("nome_cliente") else ""
            ttk.Label(self.quadro_partes, text=f"✔ {p['rotulo']}{extra}  {brl(p['valor'] + p.get('taxa', 0))}{dono}",
                      style="Suave.TLabel").pack(anchor="w")
        ttk.Button(self.quadro_partes, text="↶ Desfazer a última parte (Ctrl+Z)", command=self.desfazer_parte,
                   takefocus=0).pack(anchor="w", pady=(2, 4))

    def desfazer_parte(self) -> bool:
        if not self.partes:
            return False
        self.partes.pop()
        self._mostrar_partes()
        self.escolher(self.forma)
        return True

    def escolher(self, forma: str, foco: bool = True):
        self.forma = forma
        self.aviso.config(text="")
        for chave, linha in self.linhas.items():
            marcado = chave == forma
            linha.config(background=COR["acento"] if marcado else COR["card"],
                         foreground="white" if marcado else COR["texto"])
        for w in self.corpo.winfo_children():
            w.destroy()
        self.var_valor.set("")
        self.var_parte.set("")
        self.cliente_parte = None
        chave = {"credito": "taxa_credito", "debito": "taxa_debito", "pix": "taxa_pix"}.get(forma)
        self.var_taxa.set(str(self.config.get(chave, "0")).replace(".", ",") if chave else "")
        self.entrada = None
        suave = dict(style="CardSuave.TLabel")
        taxa_padrao = float(self.config.get(chave, 0) or 0) if chave else 0
        if forma == "dinheiro":
            ttk.Label(self.corpo, text="Valor recebido (vazio = valor exato)", **suave).pack(anchor="w")
            self.entrada = ttk.Entry(self.corpo, textvariable=self.var_valor)
            autoajustar(self.entrada, 2)
            self.entrada.pack(fill="x")
        else:
            ttk.Label(self.corpo, text=f"Valor nesta forma (vazio = o que falta, {brl(self.restante)})", **suave).pack(anchor="w")
            self.e_parte = ttk.Entry(self.corpo, textvariable=self.var_parte, width=14,
                                     state="disabled" if self.modo_dividido == "uma" else "normal")
            self.e_parte.pack(anchor="w", pady=(0, 8))
            self.entrada = self.e_parte
        if forma in ("credito", "debito"):
            self._campos_cartao(forma)
        elif forma == "pix" and taxa_padrao > 0:
            ttk.Label(self.corpo, text="Taxa (%) somada ao total", **suave).pack(anchor="w")
            self.entrada = ttk.Entry(self.corpo, textvariable=self.var_taxa, width=10)
            self.entrada.pack(anchor="w")
        elif forma == "crediario":
            cfg = self.config or {}
            mensal = (cfg.get("crediario_prazo_inicial", "30"), cfg.get("crediario_intervalo", "30")) == ("30", "30")
            ttk.Label(self.corpo, text="Parcelas (mensais)" if mensal else
                      f"Parcelas (1ª em {cfg.get('crediario_prazo_inicial')} dias, depois a cada {cfg.get('crediario_intervalo')})",
                      **suave).pack(anchor="w")
            if not self.var_parcelas_iniciada:
                self.var_parcelas.set(str(cfg.get("crediario_parcelas", "1")))
                self.var_parcelas_iniciada = True
            self.entrada = ttk.Spinbox(self.corpo, from_=1, to=48, textvariable=self.var_parcelas, width=6,
                                       state="normal" if cfg.get("crediario_alterar", "1") == "1" else "disabled")
            self.entrada.pack(anchor="w")
            self._situacao_cliente(cfg)
            linha = ttk.Frame(self.corpo, style="Plano.TFrame")
            linha.pack(anchor="w", fill="x", pady=(8, 0))
            self.botao_outro = ttk.Button(linha, text="👤 Outro cliente…", command=self.outro_cliente, takefocus=0)
            self.rotulo_dono = ttk.Label(linha, text=f"Em nome de: {self.cliente['nome']}" if self.cliente else "Sem cliente",
                                         style="CardSuave.TLabel")
            self.rotulo_dono.pack(side="left", padx=8)
            if self.cliente is None:
                self.aviso.config(text="Crediário precisa de cliente: escolha o cliente na venda.")
        self.detalhe_info = ttk.Label(self.corpo, text="", style="Card.TLabel", font=(self.app.familia, 12, "bold"))
        self.detalhe_info.pack(anchor="w", pady=(10, 0))
        if forma == "pix":
            self._mostrar_pix()
        self._troco()
        for w in [w for p in (self.corpo, *self.corpo.winfo_children()) for w in p.winfo_children()]:  # nos campos de digitar, ↑/↓ também trocam a forma (números digitam)
            if isinstance(w, ttk.Entry) and not isinstance(w, (ttk.Combobox, ttk.Spinbox)):
                w.bind("<Up>", lambda _e: self.mover(-1, foco=True) or "break")
                w.bind("<Down>", lambda _e: self.mover(1, foco=True) or "break")
        # o valor já vem preenchido com o que falta e selecionado: Enter aceita, ou digita por cima
        valor_falta = f"{self.restante:.2f}".replace(".", ",")
        (self.var_valor if forma == "dinheiro" else self.var_parte).set(valor_falta)
        campo_valor = self.e_parte if forma != "dinheiro" else self.corpo.winfo_children()[1]
        if self.entrada is not None and foco:
            self.entrada.focus_set()
            if self.entrada is campo_valor:
                self.entrada.select_range(0, "end")
                self.entrada.icursor("end")
        elif foco:
            self.lista.focus_set()

    def _situacao_cliente(self, cfg: dict):
        """Limite de crédito e valor em aberto do cliente, para quem vende saber antes de parcelar."""
        if self.cliente is None or cfg.get("crediario_mostrar_situacao", "1") != "1":
            return
        try:
            aberto = sum(t["valor"] - t["pago"] for t in self.app.api.contas_da_parte(self.cliente["id"]))
        except ErroApi:
            aberto = None
        limite = float(self.cliente.get("limite_credito") or 0)
        partes = [f"Limite: {brl(limite)}" if limite > 0 else "Sem limite definido"]
        if aberto is not None:
            partes.append(f"em aberto: {brl(aberto)}")
        ttk.Label(self.corpo, text=" · ".join(partes), style="CardSuave.TLabel").pack(anchor="w", pady=(6, 0))

    def _mostrar_outro_cliente(self, valor: float) -> None:
        """“Outro cliente” só existe no pagamento dividido (já há outra parte, ou esta paga menos que o total) e só no modo
        Livre; fora dele o crediário é sempre do cliente da venda, como no original."""
        botao = getattr(self, "botao_outro", None)
        if botao is None or not botao.winfo_exists():
            return
        dividindo = self.modo_dividido == "livre" and (bool(self.partes) or valor < self.restante - 0.005)
        if dividindo and not botao.winfo_manager():
            botao.pack(side="left", before=self.rotulo_dono)
        elif not dividindo and botao.winfo_manager():
            botao.pack_forget()
            self.cliente_parte = None
            self.rotulo_dono.config(text=f"Em nome de: {self.cliente['nome']}" if self.cliente else "Sem cliente")

    def outro_cliente(self):
        """Crediário desta parte no nome de outra pessoa (ex.: o amigo que assume metade)."""
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        self.grab_release()
        j = JanelaLocalizarPessoa(self.app, "cliente")
        j.transient(self)
        self.wait_window(j)
        self.grab_set()
        if j.escolhido:
            self.cliente_parte = j.escolhido
            self.rotulo_dono.config(text=f"Em nome de: {j.escolhido['nome']}")
            self.aviso.config(text="")

    def _troco(self):
        if not hasattr(self, "detalhe_info") or not self.detalhe_info.winfo_exists():
            return
        taxa, com_taxa = self._total_com_taxa()
        if self.partes:
            self.rotulo_total.config(text=f"Total {brl(self.total)} · falta {brl(self.restante)}")
        else:
            self.rotulo_total.config(text=f"Total  {brl(self.total + taxa)}")
        linhas = []
        try:
            base = self._valor_desta_forma()
        except ValueError:
            base = self.restante
        if taxa:
            linhas.append(f"{brl(base)} + taxa {brl(taxa)} = {brl(com_taxa)}")
        if self.forma == "dinheiro" and self.var_valor.get().strip():
            try:
                dif = round(para_numero(self.var_valor.get()) - self.restante, 2)
                linhas.append(f"Troco: {brl(dif)}" if dif >= 0 else f"Falta: {brl(-dif)} (Enter: completar com outra forma)")
            except ValueError:
                linhas.append("Valor inválido")
        elif self.forma != "dinheiro" and base < self.restante - 0.005:
            linhas.append(f"Depois desta parte falta {brl(self.restante - base)}")
        if self.forma == "crediario":
            self._mostrar_outro_cliente(base)
        if self.forma in ("crediario", "credito"):
            try:
                n = max(int((self.var_vezes if self.forma == "credito" else self.var_parcelas).get() or 1), 1)
                if n > 1 or self.forma == "crediario":
                    linhas.append(f"{n}× de {brl((com_taxa if self.forma == 'credito' else base) / n)}")
            except ValueError:
                pass
        self.detalhe_info.config(text="\n".join(linhas))
        if self.forma == "pix":
            self._mostrar_pix()

    def _mostrar_pix(self):
        for w in getattr(self, "pix_widgets", []):
            w.destroy()
        self.pix_widgets = []
        c = self.config
        _taxa, valor = self._total_com_taxa()
        try:
            codigo = pix.payload(c.get("pix_chave", ""), c.get("pix_nome", ""), c.get("pix_cidade", ""), valor)
        except Exception as e:  # noqa: BLE001
            msg = ttk.Label(self.corpo, text=f"{e}\nSem QR: receba na maquininha/app e confirme.", style="CardSuave.TLabel",
                            wraplength=380)
            msg.pack(anchor="w", pady=6)
            self.pix_widgets.append(msg)
            return
        matriz = matriz_qr(codigo)
        if matriz:
            borda, n = 4, len(matriz)
            lado = max(3, 190 // (n + 2 * borda))
            tela = tk.Canvas(self.corpo, width=lado * (n + 2 * borda), height=lado * (n + 2 * borda), background="white",
                             highlightthickness=0)
            for y, linha in enumerate(matriz):
                for x, v in enumerate(linha):
                    if v:
                        tela.create_rectangle((x + borda) * lado, (y + borda) * lado, (x + borda + 1) * lado,
                                              (y + borda + 1) * lado, fill="black", outline="black")
            tela.pack(pady=6)
            self.pix_widgets.append(tela)
        copiar = ttk.Button(self.corpo, text="Copiar Pix copia e cola",
                            command=lambda: (self.clipboard_clear(), self.clipboard_append(codigo)), takefocus=0)
        copiar.pack(anchor="w")
        nota = ttk.Label(self.corpo, text="O cliente paga pelo QR; confira no seu banco/app e então conclua.",
                         style="CardSuave.TLabel", wraplength=380)
        nota.pack(anchor="w", pady=(4, 0))
        self.pix_widgets += [copiar, nota]
        self.codigo_pix = codigo

    def confirmar(self) -> bool:
        dono = self.cliente_parte or self.cliente
        if self.forma == "crediario" and dono is None:
            self.aviso.config(text="Crediário precisa de cliente: use “Outro cliente…”.")
            return False
        try:
            taxa_pct = self._taxa_pct() if self.forma in ("credito", "debito", "pix") else 0.0
            recebido = para_numero(self.var_valor.get()) if self.forma == "dinheiro" and self.var_valor.get().strip() else None
            parcelas = max(int((self.var_parcelas if self.forma == "crediario" else self.var_vezes).get() or 1), 1) \
                if self.forma in ("crediario", "credito") else 1
            valor = self._valor_desta_forma()
        except ValueError:
            self.aviso.config(text="Valor inválido.")
            return False
        if valor <= 0:
            self.aviso.config(text="O valor precisa ser maior que zero.")
            return False
        if valor > self.restante + 0.005:
            self.aviso.config(text=f"Valor maior que o que falta ({brl(self.restante)}).")
            return False
        try:
            cartao = self._dados_cartao()
        except ValueError as e:
            self.aviso.config(text=str(e))
            return False
        bandeira_id = self._id_escolhido(1, self.var_bandeira) if cartao else None
        nome = dict(OPCOES)[self.forma]
        parte = {"forma": self.forma, "valor": round(valor, 2), "parcelas": parcelas, "taxa_pct": taxa_pct,
                 "taxa": arredondar(valor * taxa_pct / 100, 2), "bandeira_id": bandeira_id, "cartao": cartao, "rotulo": nome,
                 "recebido": recebido if recebido is not None and recebido >= valor else valor,
                 "cliente_id": (dono or {}).get("id") if self.forma == "crediario" else None,
                 "nome_cliente": self.cliente_parte["nome"] if self.forma == "crediario" and self.cliente_parte else ""}
        if valor < self.restante - 0.005 and not messagebox.askyesno(
                "Pagamento", f"Valor menor que o total: falta {brl(self.restante - valor)}.\n\n"
                "Informar outra forma de pagamento?\n(Não: a venda fica pendente e abre a próxima)", parent=self):
            # como no original: o que falta fica como resto e a venda fica pendente (não concluída)
            pagas = self.partes + [parte]
            self.resultado = {"pendente": True, "partes": pagas, "resto": round(self.restante - valor, 2)}
            self.destroy()
            return False
        if valor < self.restante - 0.005 and self.modo_dividido == "uma":
            self.aviso.config(text=f"Pagamento dividido desligado nas configurações: esta forma precisa pagar {brl(self.restante)}.")
            return False
        if (self.modo_dividido == "original" and self.forma in ("crediario", "cheque_pre")
                and any(p["forma"] in ("crediario", "cheque_pre") for p in self.partes)):
            self.aviso.config(text="Igual ao original: só uma parte a prazo por venda.")
            return False
        if self.config.get("tef_integrador") and (self.forma in ("credito", "debito") or (self.forma == "pix" and messagebox.askyesno(
                "Pix", "Cobrar este Pix na maquininha?", parent=self))):
            from opensac_terminal.telas.maquininha import cobrar_na_maquininha
            pago = cobrar_na_maquininha(self, self.app.api, self.forma, valor + parte["taxa"], parcelas, (self.cliente or {}).get("id"))
            if pago is None:
                self.aviso.config(text="O pagamento não foi aprovado na maquininha.")
                return False
            cartao = parte["cartao"] = {**(cartao or {}), **pago}
        if valor < self.restante - 0.005:  # parte (já confirmou que informa outra forma): pede a próxima
            self.partes.append(parte)
            self._mostrar_partes()
            self.escolher("pix" if self.forma == "dinheiro" else "dinheiro")
            self.aviso.config(text=f"{nome}: {brl(valor)} lançado. Falta {brl(self.restante)}: escolha a próxima forma.")
            return False
        if not self.partes and not self.cliente_parte:  # forma única: igual a antes
            self.resultado = dict(forma=self.forma, recebido=recebido, parcelas=parcelas, taxa_pct=taxa_pct,
                                  bandeira_id=bandeira_id, cartao=cartao)
        else:
            if self.forma == "dinheiro" and recebido is not None:
                parte["recebido"] = recebido  # o troco sai desta última parte
            partes = self.partes + [parte]
            self.resultado = dict(forma="varias", parcelas=1, pagamentos=[
                {k: p[k] for k in ("forma", "valor", "parcelas", "taxa_pct", "bandeira_id", "cartao", "recebido", "cliente_id")}
                for p in partes])
        self.destroy()
        return True
