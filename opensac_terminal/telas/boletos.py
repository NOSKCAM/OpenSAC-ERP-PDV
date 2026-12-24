"""Boleto bancário: Cadastro > Cobranças bancárias, emitir/imprimir pelas contas a receber, Receber boleto
(pelo número do extrato de cobrança) e Consultas > Boletos bancários. Como no original.

O boleto só é pago pelo banco se a loja tiver convênio de cobrança (contrato) com ele."""
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.bancario import _Formulario, _iso, _tela
from opensac_terminal.telas.base import (
    Janela,
    botoes_ok_cancelar,
    brl,
    montar_grade,
    para_numero,
    quadro,
)
from opensac_terminal.telas.contas import _Dialogo, _pdf

BANCOS = {"001": "Banco do Brasil", "033": "Santander", "104": "Caixa Econômica Federal", "237": "Bradesco",
          "341": "Itaú", "756": "Sicoob", "077": "Inter (só pela internet)", "461": "Asaas (só pela internet)"}
NO_BANCO = {"novo": "Falta registrar", "enviando": "Enviando", "erro": "Recusado", "incerto": "Conferir no banco", "processando": "Processando",
            "registrado": "Registrado", "pago": "Pago", "cancelado": "Cancelado"}
SITUACOES = {"Em aberto": "aberto", "Recebidos": "recebido", "Cancelados": "cancelado", "Todos": ""}


def _num(v) -> str:
    return f"{float(v or 0):.2f}".replace(".", ",")


def _cobrancas(janela, app, so_ativas=True) -> list[dict]:
    try:
        return app.api.cobrancas(so_ativas)
    except ErroApi as e:
        messagebox.showerror("Cobranças bancárias", str(e), parent=janela)
        return []


def escolher_cobranca(janela, app) -> int | None:
    """Uma cobrança ativa: usa direto; várias: pergunta qual. Nenhuma: explica onde cadastrar."""
    lista = _cobrancas(janela, app)
    if not lista:
        messagebox.showinfo("Boleto", "Não há cobrança bancária ativa. Cadastre em Cadastro > Cobranças bancárias "
                            "(dados do convênio de cobrança que o banco passa).", parent=janela)
        return None
    if len(lista) == 1:
        return lista[0]["id"]
    nomes = [f"{c['id']} · {c['nome']} ({c['banco_nome']})" for c in lista]
    f = _Formulario(janela, "Qual cobrança?", [("c", "Cobrança bancária", nomes[0], nomes)])
    janela.wait_window(f)
    return int(f.resultado["c"].split(" · ")[0]) if f.resultado else None


def _com_obs_da_venda(janela, app) -> bool:
    """Configurações gerais > Boleto bancário > Observação da venda: sempre, perguntar ou não."""
    try:
        regra = app.api.configuracoes().get("boleto_obs_venda", "nao")
    except ErroApi:
        regra = "nao"
    return regra == "sempre" or (regra == "perguntar" and messagebox.askyesno(
        "Boleto", "Imprimir a observação da venda no boleto?", parent=janela))


def emitir_e_imprimir(janela, app, titulo_ids: list[int], venda_id: int | None = None) -> bool:
    """Contas do cliente > Boletos (ou Vendas > Relatórios > Boletos): gera (ou reaproveita) o boleto de cada conta
    e abre o PDF para imprimir."""
    if not titulo_ids and not venda_id:
        messagebox.showinfo("Boleto", "Marque as contas a receber que vão ter boleto.", parent=janela)
        return False
    cobranca = escolher_cobranca(janela, app)
    if cobranca is None:
        return False
    obs_venda = _com_obs_da_venda(janela, app)
    try:
        feitos = app.api.emitir_boletos(titulo_ids, cobranca, venda_id)
        prontos = [b["id"] for b in feitos if b["linha_digitavel"]]
        if prontos:
            _pdf(app.api.pdf_boletos(prontos, obs_venda), "boletos.pdf")
    except ErroApi as e:
        messagebox.showerror("Boleto", str(e), parent=janela)
        return False
    _avisar_nao_registrados(janela, feitos)
    return bool(prontos)


def _avisar_nao_registrados(janela, boletos: list[dict]) -> None:
    fora = [f"Boleto {b['numero']} ({b['cliente'].get('nome', '')}): {b['motivo_banco'] or NO_BANCO.get(b['situacao_banco'], '')}"
            for b in boletos if b["situacao_banco"] and not b["linha_digitavel"]]
    if fora:
        messagebox.showwarning("Boleto pela internet", "O banco não registrou:\n\n" + "\n".join(fora[:8]) + ("\n…" if len(fora) > 8 else "")
                               + "\n\nCorrija e use Registrar em Movimentação > Boletos bancários.", parent=janela)


class JanelaCobrancas(Janela):
    """Cadastro > Cobranças bancárias: o contrato de boleto com cada banco (carteira, convênio, próximo número)."""
    AJUDA = "boleto"
    ATALHOS_TELA = [("Ctrl + Insert", "Nova cobrança"), ("Enter / duplo clique", "Alterar")]

    def __init__(self, app):
        super().__init__(app, "Cobranças bancárias (boleto)", "1000x460")
        self.lista: list[dict] = []
        self.barra([("＋ Nova", self.nova, "nova"), ("✎ Alterar", self.alterar, "alt"), None,
                    ("🌐 Registro pela internet…", self.internet, "internet")])
        ttk.Label(self, text="O boleto só é pago se a loja tiver convênio de cobrança com o banco: os dados abaixo vêm do "
                  "contrato (carteira, código do beneficiário/convênio). O próximo número nunca volta para trás.",
                  style="Suave.TLabel", wraplength=960, justify="left").pack(side="bottom", fill="x", padx=14, pady=(0, 10))
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(6, 4))
        self.grade = montar_grade(c, [("nome", "Cobrança", 200, "w", True), ("banco", "Banco", 170, "w", False),
                                      ("agencia", "Agência", 80, "w", False), ("conta", "Conta", 100, "w", False),
                                      ("carteira", "Carteira", 70, "w", False), ("cedente", "Beneficiário/convênio", 150, "w", False),
                                      ("proximo", "Próximo nº", 85, "e", False), ("ativo", "Ativa", 55, "center", False)])
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<Double-1>", lambda _e: self.alterar())
        self.grade.bind("<Return>", lambda _e: self.alterar())
        self.bind("<Control-Insert>", lambda _e: (self.nova(), "break")[1])
        self.carregar()

    def carregar(self):
        self.grade.delete(*self.grade.get_children())
        self.lista = _cobrancas(self, self.app, False)
        for c in self.lista:
            self.grade.insert("", "end", iid=str(c["id"]), values=(
                c["nome"], f"{c['banco']} {c['banco_nome']}", f"{c['agencia'] or ''}-{c['agencia_dv'] or ''}".strip("-"),
                f"{c['conta'] or ''}-{c['conta_dv'] or ''}".strip("-"), c["carteira"] or "", c["cedente"] or "",
                c["proximo_numero"], "Sim" if c["ativo"] else "Não"))

    def _form(self, c: dict | None, respostas: dict | None = None) -> bool:
        c = c or {}
        if respostas is None:
            try:
                contas = self.app.api.contas_bancarias(True)
            except ErroApi:
                contas = []
            nomes_conta = ["(nenhuma)"] + [f"{x['id']} · {x['nome']}" for x in contas]
            atual_conta = next((n for n in nomes_conta if n.split(" · ")[0] == str(c.get("conta_bancaria_id"))), "(nenhuma)")
            bancos = [f"{k} {v}" for k, v in BANCOS.items()]
            f = _Formulario(self, "Cobrança bancária", [
                ("nome", "Nome (ex.: Boleto BB)", c.get("nome", ""), None),
                ("banco", "Banco", next((b for b in bancos if b.startswith(str(c.get("banco", "001")))), bancos[0]), bancos),
                ("conta_bancaria_id", "Conta bancária onde cai o dinheiro", atual_conta, nomes_conta),
                ("agencia", "Agência (sem dígito)", c.get("agencia") or "", None),
                ("agencia_dv", "Dígito da agência", c.get("agencia_dv") or "", None),
                ("conta", "Conta (sem dígito)", c.get("conta") or "", None),
                ("conta_dv", "Dígito da conta", c.get("conta_dv") or "", None),
                ("carteira", "Carteira", c.get("carteira") or "", None),
                ("cedente", "Código do beneficiário / convênio", c.get("cedente") or "", None),
                ("modalidade", "Modalidade (Sicoob; padrão 01)", c.get("modalidade") or "01", None),
                ("registrada", "Cobrança registrada", "Sim" if c.get("registrada", 1) else "Não", ["Sim", "Não"]),
                ("especie", "Espécie do documento (vazio = a das Configurações)", c.get("especie") or "", None),
                ("aceite", "Aceite", {"S": "S", "N": "N"}.get(c.get("aceite") or "", "(o das Configurações)"),
                 ["(o das Configurações)", "S", "N"]),
                ("numeracao", "Numeração", "Automática (nº da conta a receber)" if c.get("numeracao") == "automatica"
                 else "Manual (faixa do banco)", ["Automática (nº da conta a receber)", "Manual (faixa do banco)"]),
                ("numero_minimo", "Faixa de números do banco: mínimo", str(c.get("numero_minimo", 1)), None),
                ("numero_maximo", "Faixa de números do banco: máximo (0 = sem máximo)", str(c.get("numero_maximo", 0)), None),
                ("proximo_numero", "Próximo número do boleto", str(c.get("proximo_numero", 1)), None),
                ("juro_mensal", "Juro ao mês após vencer (%)", _num(c.get("juro_mensal")), None),
                ("multa", "Multa após vencer (%)", _num(c.get("multa")), None),
                ("ativo", "Ativa", "Sim" if c.get("ativo", 1) else "Não", ["Sim", "Não"])])
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return False
        d = dict(respostas)
        d["banco"] = str(d.get("banco", "")).split(" ")[0]
        conta = str(d.get("conta_bancaria_id", ""))
        d["conta_bancaria_id"] = int(conta.split(" · ")[0]) if conta[:1].isdigit() else None
        d["registrada"] = 1 if d.get("registrada", "Sim") == "Sim" else 0
        d["ativo"] = 1 if d.get("ativo", "Sim") == "Sim" else 0
        d["aceite"] = d.get("aceite", "") if d.get("aceite") in ("S", "N") else ""
        d["numeracao"] = "automatica" if str(d.get("numeracao", "")).startswith("Automática") else "manual"
        try:
            d["proximo_numero"] = int(d.get("proximo_numero") or 1)
            d["numero_minimo"] = int(d.get("numero_minimo") or 1)
            d["numero_maximo"] = int(d.get("numero_maximo") or 0)
            d["juro_mensal"] = para_numero(str(d.get("juro_mensal") or "0"))
            d["multa"] = para_numero(str(d.get("multa") or "0"))
        except ValueError:
            messagebox.showinfo("Cobrança bancária", "Confira os números (próximo, faixa), o juro e a multa.", parent=self)
            return False
        if c.get("id"):
            d["id"] = c["id"]
        try:
            self.app.api.salvar_cobranca(d)
        except ErroApi as e:
            messagebox.showinfo("Cobrança bancária", str(e), parent=self)
            return False
        self.carregar()
        return True

    def internet(self) -> bool:
        """Liga o registro direto no banco nesta cobrança e guarda as chaves dele no PC do servidor."""
        c = self._escolhida()
        if c is None:
            messagebox.showinfo("Registro pela internet", "Marque a cobrança na lista.", parent=self)
            return False
        try:
            bancos = self.app.api.boleto_internet()
        except ErroApi as e:
            messagebox.showerror("Registro pela internet", str(e), parent=self)
            return False
        if c["banco"] not in bancos:
            messagebox.showinfo("Registro pela internet", "Este banco não tem registro pela internet no programa. Tem: "
                                + ", ".join(b["nome"] for b in bancos.values()) + ".", parent=self)
            return False
        d = DialogoInternet(self, c, bancos[c["banco"]]["campos"])
        self.wait_window(d)
        if not d.resultado:
            return False
        try:
            self.app.api.salvar_cobranca({**{k: c[k] for k in ("id", "nome", "banco", "agencia", "conta", "carteira", "cedente", "modalidade", "proximo_numero")},
                                          **d.resultado})
        except ErroApi as e:
            messagebox.showinfo("Registro pela internet", str(e), parent=self)
            return False
        self.carregar()
        return True

    def _escolhida(self) -> dict | None:
        sel = self.grade.selection()
        return next((c for c in self.lista if str(c["id"]) == sel[0]), None) if sel else None

    def nova(self, respostas: dict | None = None) -> bool:
        return self._form(None, respostas)

    def alterar(self, respostas: dict | None = None) -> bool:
        c = self._escolhida()
        return c is not None and self._form(c, respostas)


class DialogoInternet(tk.Toplevel):
    """Chaves que o banco passa para registrar boleto pela internet. As já guardadas não voltam para a tela."""

    def __init__(self, janela, c: dict, campos: list[dict]):
        super().__init__(janela)
        self.title(f"Registro pela internet: {c['nome']}")
        self.transient(janela)
        self.resizable(False, False)
        self.resultado = None
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        guardadas = set(c.get("chaves_preenchidas") or [])
        self.var_ligado = tk.BooleanVar(value=bool(c["internet"]))
        ttk.Checkbutton(corpo, text="Registrar os boletos direto no banco", variable=self.var_ligado).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.var_ambiente = tk.StringVar(value="Produção (valendo)" if c["producao"] else "Testes do banco")
        ttk.Label(corpo, text="Ambiente", style="Suave.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=3)
        ttk.Combobox(corpo, textvariable=self.var_ambiente, state="readonly", values=["Produção (valendo)", "Testes do banco"], width=30).grid(row=1, column=1, sticky="ew")
        linha = 2
        self.var_variacao = tk.StringVar(value=c.get("variacao") or "")
        if c["banco"] == "001":
            ttk.Label(corpo, text="Variação da carteira", style="Suave.TLabel").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=3)
            ttk.Entry(corpo, textvariable=self.var_variacao, width=32).grid(row=2, column=1, sticky="ew")
            linha = 3
        self.chaves: dict[str, tk.StringVar] = {}
        for campo in (x for x in campos if not x["campo"].startswith("certificado")):
            texto = campo["rotulo"] + (" (guardada)" if campo["campo"] in guardadas else "")
            ttk.Label(corpo, text=texto, style="Suave.TLabel").grid(row=linha, column=0, sticky="w", padx=(0, 10), pady=3)
            self.chaves[campo["campo"]] = tk.StringVar()
            ttk.Entry(corpo, textvariable=self.chaves[campo["campo"]], show="•", width=32).grid(row=linha, column=1, sticky="ew")
            linha += 1
        self.arquivos: list[str] = []
        self.var_senha = tk.StringVar()
        if any(x["campo"].startswith("certificado") for x in campos):
            tem = {"certificado", "certificado_chave"} <= guardadas
            self.rotulo_cert = ttk.Label(corpo, text="Certificado e chave guardados" if tem else "Falta o certificado", style="Suave.TLabel", wraplength=230)
            self.rotulo_cert.grid(row=linha, column=0, sticky="w", padx=(0, 10), pady=3)
            ttk.Button(corpo, text="Escolher arquivos (.pfx, ou .crt e .key)…", command=self.escolher).grid(row=linha, column=1, sticky="ew")
            ttk.Label(corpo, text="Senha do .pfx (se tiver)", style="Suave.TLabel").grid(row=linha + 1, column=0, sticky="w", padx=(0, 10), pady=3)
            ttk.Entry(corpo, textvariable=self.var_senha, show="•", width=32).grid(row=linha + 1, column=1, sticky="ew")
            linha += 2
        ttk.Label(corpo, text="O banco passa essas chaves no site dele, depois de liberar a cobrança por API no contrato. Elas ficam só no computador "
                  "do servidor. Campo vazio mantém a chave guardada.", style="Suave.TLabel", wraplength=460, justify="left").grid(
                      row=linha, column=0, columnspan=2, sticky="w", pady=(8, 8))
        botoes = ttk.Frame(corpo)
        botoes.grid(row=linha + 1, column=0, columnspan=2, sticky="e")
        botoes_ok_cancelar(botoes, self.ok, self.destroy)
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())

    def escolher(self) -> None:
        self.arquivos = list(filedialog.askopenfilenames(parent=self, title="Certificado do banco",
                                                         filetypes=[("Certificado", "*.pfx *.p12 *.crt *.cer *.pem *.key"), ("Todos", "*.*")]))
        if self.arquivos:
            self.rotulo_cert.config(text=f"{len(self.arquivos)} arquivo(s) escolhido(s)")

    def ok(self) -> None:
        import base64
        certificados = []
        try:
            for nome in self.arquivos:
                with open(nome, "rb") as f:
                    certificados.append({"conteudo": base64.b64encode(f.read(200_000)).decode(), "senha": self.var_senha.get()})
        except OSError as e:
            messagebox.showerror("Certificado", f"Não consegui ler o arquivo: {e}", parent=self)
            return
        self.resultado = {"internet": self.var_ligado.get(), "producao": self.var_ambiente.get().startswith("Produção"),
                          "variacao": self.var_variacao.get().strip(), "chaves": {k: v.get() for k, v in self.chaves.items()}, "certificados": certificados}
        self.destroy()


class DialogoReceberBoleto(_Dialogo):
    """Contas a receber > Receber boleto: escolhe a cobrança, digita o número do boleto (do extrato do banco) e a data;
    o resto (cliente, vencimento, valor, juro até a data) vem sozinho."""
    AJUDA = "boleto"

    def __init__(self, janela, app):
        super().__init__(janela, "Receber boleto")
        self.app, self.boleto = app, None
        self.cobrancas = _cobrancas(self, app, False)
        nomes = [f"{c['id']} · {c['nome']}" for c in self.cobrancas]
        ttk.Label(self.c, text="Cobrança", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        self.var_cob = tk.StringVar(value=nomes[0] if nomes else "")
        self._vars.append(self.var_cob)
        ttk.Combobox(self.c, textvariable=self.var_cob, values=nomes, state="readonly", width=28).grid(
            row=1, column=0, sticky="ew", padx=(0, 10), pady=(0, 8))
        self.var_num, e_num = self.campo(0, 1, "Nº do boleto", "", 10)
        self.var_data, _ = self.campo(0, 2, "Data do recebimento", date.today().strftime("%d/%m/%Y"), 12)
        ttk.Button(self.c, text="🔎 Localizar", command=self.localizar).grid(row=1, column=3, sticky="w", pady=(0, 8))
        self.info = ttk.Label(self.c, text="Digite o número e toque em Localizar (ou Enter).", style="CardSuave.TLabel",
                              wraplength=560, justify="left")
        self.info.grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 8))
        self.var_valor, self.e_valor = self.campo(3, 0, "Valor recebido", "", 14)
        e_num.focus_set()
        e_num.bind("<Return>", lambda _e: self.localizar())
        if not nomes:
            self.info.config(text="Não há cobrança bancária cadastrada (Cadastro > Cobranças bancárias).")

    def localizar(self) -> bool:
        try:
            cob = int(self.var_cob.get().split(" · ")[0])
            numero = int(self.var_num.get().strip())
            dia = _iso(self.var_data.get())
        except (ValueError, IndexError):
            self.info.config(text="Escolha a cobrança e digite o número do boleto e a data (DD/MM/AAAA).")
            return False
        try:
            b = self.app.api.localizar_boleto(cob, numero, dia)
        except ErroApi as e:
            self.boleto = None
            self.info.config(text=str(e))
            return False
        self.boleto = b
        texto = (f"{b['cliente'].get('nome', '')} · nosso número {b['nosso_numero']} · vencimento {_tela(b['vencimento'])} · "
                 f"valor {brl(b['valor'])} · situação: {b['situacao']}")
        calc = b.get("calculo")
        if calc:
            texto += f"\nJuro até {_tela(dia)}: {brl(calc.get('juro', 0))}   ·   Total: {brl(calc['total'])}"
            self.var_valor.set(_num(calc["total"]))
            self.e_valor.focus_set()
        self.info.config(text=texto)
        return True

    def ok(self, confirmar: bool = True):
        if not self.boleto and not self.localizar():
            return
        if self.boleto["situacao"] != "aberto":
            messagebox.showinfo("Receber boleto", f"Este boleto está {self.boleto['situacao']}.", parent=self)
            return
        try:
            valor = para_numero(self.var_valor.get())
        except ValueError:
            messagebox.showinfo("Receber boleto", "Valor recebido inválido.", parent=self)
            return
        try:
            self.resultado = self.app.api.receber_boleto(self.boleto["id"], valor, _iso(self.var_data.get()))
        except ErroApi as e:
            messagebox.showerror("Receber boleto", str(e), parent=self)
            return
        self.destroy()


class JanelaBoletos(Janela):
    """Consultas > Boletos bancários: filtros por situação, cobrança, datas e faixa de número; imprimir, receber, cancelar."""
    AJUDA = "boleto"
    ATALHOS_TELA = [("F5", "Atualizar"), ("F2", "Receber o boleto marcado"), ("Ctrl + P", "Imprimir os marcados"),
                    ("Ctrl + clique", "Marcar vários")]

    def __init__(self, app):
        super().__init__(app, "Boletos bancários", "1240x600")
        self.registros: list[dict] = []
        cobrancas = _cobrancas(self, app, False)
        self.pela_internet = any(x["internet"] for x in cobrancas)  # sem banco ligado, a tela continua a de sempre
        self.barra([("🖨 Imprimir", self.imprimir, "imprimir"), ("✔ Receber (F2)", self.receber, "receber"),
                    ("✖ Cancelar boleto", self.cancelar, "exc"), None, ("⟳ Atualizar (F5)", self.carregar, "atualizar"),
                    *([None, ("🌐 Registrar", self.registrar, "registrar"), ("⇅ Conciliar", self.conciliar, "conciliar"),
                       ("📅 Mudar vencimento…", self.mudar_vencimento, "vencimento")] if self.pela_internet else [])])
        q, c = quadro(self)
        q.pack(fill="x", padx=12, pady=(0, 6))
        self.v = {k: tk.StringVar() for k in ("venc_de", "venc_ate", "emis_de", "emis_ate", "rec_de", "rec_ate", "num_de", "num_ate",
                                              "cliente", "uf", "localidade")}
        self.var_sit, self.var_cob = tk.StringVar(value="Em aberto"), tk.StringVar(value="Todas")
        cobs = ["Todas"] + [f"{x['id']} · {x['nome']}" for x in cobrancas]
        campos = [("Situação", self.var_sit, list(SITUACOES), 11), ("Cobrança", self.var_cob, cobs, 18),
                  ("Vencimento de", self.v["venc_de"], None, 11), ("até", self.v["venc_ate"], None, 11),
                  ("Emissão de", self.v["emis_de"], None, 11), ("até", self.v["emis_ate"], None, 11),
                  ("Recebido de", self.v["rec_de"], None, 11), ("até", self.v["rec_ate"], None, 11),
                  ("Nº de", self.v["num_de"], None, 7), ("até", self.v["num_ate"], None, 7),
                  ("Cliente (parte do nome)", self.v["cliente"], None, 18), ("UF", self.v["uf"], None, 4),
                  ("Cidade", self.v["localidade"], None, 16)]
        for n, (rot, var, opcoes, larg) in enumerate(campos):  # duas linhas de filtros: nada fica cortado na tela
            linha, col = (0, n) if n < 6 else (2, n - 6) if n < 10 else (4, n - 10)
            ttk.Label(c, text=rot, style="CardSuave.TLabel").grid(row=linha, column=col, sticky="w")
            w = (ttk.Combobox(c, textvariable=var, values=opcoes, state="readonly", width=larg) if opcoes
                 else ttk.Entry(c, textvariable=var, width=larg))
            w.grid(row=linha + 1, column=col, sticky="w", padx=(0, 8), pady=(0, 4))
            if opcoes:
                w.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
            else:
                w.bind("<Return>", lambda _e: self.carregar())
        ttk.Button(c, text="Filtrar", command=self.carregar).grid(row=5, column=3, sticky="w")
        q2, c2 = quadro(self, None)
        q2.pack(fill="both", expand=True, padx=12, pady=(0, 4))
        self.grade = montar_grade(c2, [("numero", "Nº", 60, "e", False), ("nn", "Nosso número", 145, "w", False),
                                       ("cliente", "Cliente", 250, "w", True), ("cobranca", "Cobrança", 120, "w", False),
                                       ("emissao", "Emissão", 90, "center", False), ("venc", "Vencimento", 90, "center", False),
                                       ("valor", "Valor", 95, "e", False), ("sit", "Situação", 85, "w", False),
                                       ("rec", "Recebido em", 95, "center", False), ("vrec", "Valor recebido", 105, "e", False),
                                       *([("banco", "No banco", 150, "w", True)] if self.pela_internet else [])],
                                   selectmode="extended")
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<Double-1>", lambda _e: self.receber())
        self.rotulo = ttk.Label(self, text="", style="Suave.TLabel")
        self.rotulo.pack(side="bottom", fill="x", padx=14, pady=(0, 8))
        self.bind("<F5>", lambda _e: self.carregar())
        self.bind("<F2>", lambda _e: self.receber())
        self.bind("<Control-p>", lambda _e: (self.imprimir(), "break")[1])
        self.carregar()

    def filtros(self) -> dict:
        f = {"situacao": SITUACOES.get(self.var_sit.get(), "")}
        cob = self.var_cob.get()
        if cob[:1].isdigit():
            f["cobranca_id"] = cob.split(" · ")[0]
        for chave, de, ate in (("vencimento", "venc_de", "venc_ate"), ("emissao", "emis_de", "emis_ate"),
                               ("recebido_em", "rec_de", "rec_ate")):
            if self.v[de].get().strip():
                f[f"{chave}_de"] = _iso(self.v[de].get())
            if self.v[ate].get().strip():
                f[f"{chave}_ate"] = _iso(self.v[ate].get())
        for k in ("cliente", "uf", "localidade"):
            if self.v[k].get().strip():
                f[k] = self.v[k].get().strip()
        for k in ("num_de", "num_ate"):
            if self.v[k].get().strip():
                f["numero_de" if k == "num_de" else "numero_ate"] = int(self.v[k].get().strip())
        return f

    def carregar(self):
        try:
            filtros = self.filtros()
        except ValueError:
            messagebox.showinfo("Boletos", "Confira as datas (DD/MM/AAAA) e os números.", parent=self)
            return
        try:
            self.registros = self.app.api.consultar_boletos(filtros)
        except ErroApi as e:
            messagebox.showerror("Boletos", str(e), parent=self)
            return
        self.grade.delete(*self.grade.get_children())
        for b in self.registros:
            self.grade.insert("", "end", iid=str(b["id"]), values=(
                b["numero"], b["nosso_numero"], b["cliente"].get("nome", ""), b["cobranca"], _tela(b["emissao"]),
                _tela(b["vencimento"]), brl(b["valor"]), b["situacao"], _tela(b["recebido_em"] or ""),
                brl(b["valor_recebido"]) if b["valor_recebido"] is not None else "",
                *([" ".join(x for x in (NO_BANCO.get(b["situacao_banco"] or "", ""), b["motivo_banco"]) if x)] if self.pela_internet else [])))
        total = sum(b["valor"] for b in self.registros)
        self.rotulo.config(text=f"{len(self.registros)} boleto(s) · {brl(total)}" + (" (mostrando os 500 primeiros)"
                                                                                       if len(self.registros) >= 500 else ""))

    def marcados(self) -> list[dict]:
        sel = set(self.grade.selection())
        return [b for b in self.registros if str(b["id"]) in sel]

    def registrar(self) -> bool:
        """Manda de novo o que o banco recusou ou o que ficou sem resposta."""
        m = [b for b in (self.marcados() or self.registros) if b["situacao"] == "aberto" and b["situacao_banco"] in ("novo", "erro", "incerto", "enviando")]
        if not m:
            messagebox.showinfo("Registrar", "Nenhum boleto esperando registro.", parent=self)
            return False
        try:
            feitos = self.app.api.registrar_boletos([b["id"] for b in m[:100]])
        except ErroApi as e:
            messagebox.showerror("Registrar", str(e), parent=self)
            return False
        self.carregar()
        _avisar_nao_registrados(self, feitos)
        return True

    def conciliar(self) -> bool:
        """Pergunta ao banco quais boletos foram pagos e já dá baixa nas contas."""
        cob = self.var_cob.get()
        try:
            r = self.app.api.conciliar_boletos(int(cob.split(" · ")[0]) if cob[:1].isdigit() else None)
        except ErroApi as e:
            messagebox.showerror("Conciliar", str(e), parent=self)
            return False
        self.carregar()
        texto = f"{r['conferidos']} conferido(s) no banco.\n{r['pagos']} pago(s): {brl(r['valor'])}\n{r['cancelados']} cancelado(s) pelo banco"
        if r["problemas"]:
            texto += "\n\nPara conferir:\n" + "\n".join(r["problemas"][:8])
        messagebox.showinfo("Conciliar", texto, parent=self)
        return True

    def mudar_vencimento(self) -> bool:
        m = self.marcados()
        if not m:
            messagebox.showinfo("Mudar vencimento", "Marque o boleto na lista.", parent=self)
            return False
        f = _Formulario(self, "Mudar vencimento", [("data", f"Novo vencimento do boleto {m[0]['numero']}", _tela(m[0]["vencimento"]), None)])
        self.wait_window(f)
        if not f.resultado:
            return False
        try:
            self.app.api.vencimento_boleto(m[0]["id"], _iso(f.resultado["data"]))
        except (ErroApi, ValueError) as e:
            messagebox.showinfo("Mudar vencimento", str(e) if isinstance(e, ErroApi) else "Data inválida (use DD/MM/AAAA).", parent=self)
            return False
        self.carregar()
        return True

    def imprimir(self) -> bool:
        m = self.marcados() or self.registros
        if not m:
            messagebox.showinfo("Imprimir", "Nenhum boleto na lista.", parent=self)
            return False
        try:
            _pdf(self.app.api.pdf_boletos([b["id"] for b in m], _com_obs_da_venda(self, self.app)), "boletos.pdf")
        except ErroApi as e:
            messagebox.showerror("Imprimir", str(e), parent=self)
            return False
        return True

    def receber(self):
        m = self.marcados()
        d = DialogoReceberBoleto(self, self.app)
        if m and m[0]["situacao"] == "aberto":
            d.var_cob.set(next((f"{c['id']} · {c['nome']}" for c in d.cobrancas if c["id"] == m[0]["cobranca_id"]),
                               d.var_cob.get()))
            d.var_num.set(str(m[0]["numero"]))
            d.localizar()
        if d.esperar():
            self.carregar()

    def cancelar(self, confirmar: bool = True) -> bool:
        m = self.marcados()
        if not m:
            messagebox.showinfo("Cancelar boleto", "Marque o boleto na lista.", parent=self)
            return False
        b = m[0]
        if confirmar and not messagebox.askyesno("Cancelar boleto", f"Cancelar o boleto {b['numero']} de "
                                                 f"{b['cliente'].get('nome', '')}? A conta a receber continua em aberto.", parent=self):
            return False
        try:
            self.app.api.cancelar_boleto(b["id"])
        except ErroApi as e:
            messagebox.showinfo("Cancelar boleto", str(e), parent=self)
            return False
        self.carregar()
        return True
