"""Recibo, promissória, duplicata e carnê: escolha o cliente, marque a parcela e gere o PDF."""
import tempfile
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Grade,
    Janela,
    abrir_arquivo,
    brl,
    ler_config,
    salvar_config,
)
from opensac_terminal.telas.contas import _Dialogo, _iso_ou_vazio

# Documentos avulsos (digitados, sem conta a receber): (chave, rótulo, largura); "data" = DD/MM/AAAA
CAMPOS_AVULSO = {
    "recibo": [("numero", "Nº", 8), ("valor", "Valor", 10), ("data", "Data", 11), ("pessoa", "Recebido de / pago a", 30),
               ("recebedor", "Quem recebe (Outro)", 30), ("cidade", "Cidade", 18), ("referente", "Referente a", 60)],
    "promissoria": [("numero", "Nº", 8), ("emissao", "Emissão", 11), ("vencimento", "Vencimento", 11), ("valor", "Valor", 10),
                    ("credor", "Credor (vazio = a empresa)", 30), ("credor_documento", "CPF/CNPJ do credor", 18),
                    ("praca", "Praça de pagamento", 18), ("emitente", "Emitente", 30), ("emitente_documento", "CPF/CNPJ do emitente", 18),
                    ("emitente_endereco", "Endereço do emitente", 60)],
    "duplicata": [("fatura_numero", "Fatura nº", 8), ("fatura_valor", "Valor da fatura", 10), ("numero", "Duplicata nº", 8),
                  ("valor", "Valor", 10), ("emissao", "Emissão", 11), ("vencimento", "Vencimento", 11),
                  ("condicoes", "Condições especiais", 60), ("sacado_codigo", "Código", 8), ("sacado", "Sacado", 30),
                  ("sacado_documento", "CPF/CNPJ", 18), ("sacado_rg_ie", "RG/IE", 14), ("sacado_endereco", "Endereço", 40),
                  ("sacado_cep", "CEP", 10), ("sacado_localidade", "Cidade", 18), ("sacado_uf", "UF", 4), ("praca", "Praça de pagamento", 18)],
}
_DATAS = {"data", "emissao", "vencimento"}
_TIPOS_RECIBO = {"Recebimento (a empresa recebeu)": "recebimento", "Pagamento (a empresa pagou)": "pagamento", "Outro": "outro"}


def _do_cliente(tipo: str, c: dict) -> dict:
    """Preenche o documento avulso com o cliente escolhido."""
    rua = " ".join(x for x in (c.get("logradouro"), c.get("numero")) if x)
    endereco = ", ".join(x for x in (rua, c.get("bairro")) if x)
    if tipo == "recibo":
        return {"pessoa": c.get("nome", "")}
    if tipo == "promissoria":
        return {"emitente": c.get("nome", ""), "emitente_documento": c.get("documento") or "",
                "emitente_endereco": ", ".join(x for x in (endereco, c.get("localidade"), c.get("uf")) if x)}
    return {"sacado": c.get("nome", ""), "sacado_codigo": str(c.get("id", "")), "sacado_documento": c.get("documento") or "",
            "sacado_rg_ie": c.get("rg_ie") or "", "sacado_endereco": endereco, "sacado_cep": c.get("cep") or "",
            "sacado_localidade": c.get("localidade") or "", "sacado_uf": c.get("uf") or ""}


class DialogoAvulso(_Dialogo):
    """Ferramentas > Recibo, promissória, duplicata: documento avulso, digitado na hora (nada é gravado)."""
    AJUDA = "formularios"
    NOMES = {"recibo": "Recibo avulso", "promissoria": "Promissória avulsa", "duplicata": "Duplicata avulsa"}

    def __init__(self, pai, tipo: str, cliente: dict | None = None, dados: dict | None = None):
        """dados: já vem preenchido (recibo das contas); sem eles e sem cliente, volta com o que foi digitado da última vez."""
        super().__init__(pai, self.NOMES[tipo])
        self.tipo, self.vars = tipo, {}
        hoje = date.today().strftime("%d/%m/%Y")
        ultimo = {} if cliente or dados else (ler_config().get("avulsos") or {}).get(tipo) or {}
        inicial = _do_cliente(tipo, cliente) if cliente else {k: v for k, v in (dados or ultimo).items() if ultimo == {} or k not in _DATAS}
        if tipo == "duplicata":  # Configurações locais > Duplicata > Condição 1 vale também para a avulsa
            from opensac_terminal.opcoes_locais import opcao
            inicial.setdefault("condicoes", opcao("dup_condicao1") or "")
        linha, col = 0, 0
        if tipo == "recibo":
            ttk.Label(self.c, text="Tipo", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
            self.cb_rec = ttk.Combobox(self.c, state="readonly", width=30, values=list(_TIPOS_RECIBO))
            self.cb_rec.current(0)
            if inicial.get("tipo") in _TIPOS_RECIBO.values():
                self.cb_rec.current(list(_TIPOS_RECIBO.values()).index(inicial["tipo"]))
            self.cb_rec.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))
            linha = 2
        for n, (chave, rotulo, larg) in enumerate(CAMPOS_AVULSO[tipo]):
            ini = inicial.get(chave, hoje if chave in ("data", "emissao") else "")
            largo = larg >= 40  # campo comprido ocupa a linha toda
            if largo and col:
                linha, col = linha + 2, 0
            self.vars[chave], e = self.campo(linha, col, rotulo, ini, larg, 3 if largo else 1)
            if n == 0:
                e.focus_set()
            col = 0 if largo or col == 2 else col + 1
            linha += 2 if col == 0 else 0
        self.bind("<Return>", lambda _e: self.ok())

    def ok(self):
        dados = {k: v.get().strip() for k, v in self.vars.items()}
        digitado = dict(dados)
        try:
            for chave in _DATAS & dados.keys():
                dados[chave] = _iso_ou_vazio(dados[chave])
        except (ValueError, IndexError):
            messagebox.showinfo(self.title(), "Data inválida: use DD/MM/AAAA.", parent=self)
            return
        if self.tipo == "recibo":
            dados["tipo"] = _TIPOS_RECIBO[self.cb_rec.get()]
        try:
            pdf = self.master.app.api.pdf_avulso(self.tipo, dados)
        except ErroApi as e:
            messagebox.showinfo(self.title(), str(e), parent=self)
            return
        arq = Path(tempfile.gettempdir()) / f"opensac-{self.tipo}-avulso.pdf"
        arq.write_bytes(pdf)
        salvar_config(avulsos={**(ler_config().get("avulsos") or {}),
                               self.tipo: digitado | ({"tipo": dados["tipo"]} if self.tipo == "recibo" else {})})
        abrir_arquivo(str(arq))
        self.resultado = arq
        self.destroy()


class JanelaFormularios(Janela):
    AJUDA = "formularios"
    ATALHOS_TELA = [("Enter", "Gerar o documento marcado"), ("Esc", "Fechar")]

    def __init__(self, app, tipo: str = "promissoria"):
        super().__init__(app, "Recibo, promissória, duplicata e carnê", "820x520")
        try:
            self.clientes = app.api.clientes()
        except ErroApi as e:
            messagebox.showerror("Documentos", str(e))
            self.after(0, self.destroy)
            return
        topo = ttk.Frame(self)
        topo.pack(fill="x", padx=12, pady=(22, 6))
        ttk.Label(topo, text="Cliente").pack(side="left")
        self.cb = ttk.Combobox(topo, state="readonly", width=34, values=[c["nome"] for c in self.clientes])
        self.cb.pack(side="left", padx=6)
        self.cb.bind("<<ComboboxSelected>>", lambda _e: self.carregar())
        ttk.Label(topo, text="Documento").pack(side="left", padx=(12, 0))
        self.tipos = {"Recibo (parcela paga)": "recibo", "Promissória": "promissoria", "Duplicata": "duplicata", "Carnê (venda toda)": "carne"}
        self.cb_tipo = ttk.Combobox(topo, state="readonly", width=22, values=list(self.tipos))
        self.cb_tipo.pack(side="left", padx=6)
        self.cb_tipo.current(list(self.tipos.values()).index(tipo))
        cols = ("id", "venda", "parcela", "vencimento", "valor", "situacao")
        self.arvore = Grade(self, columns=cols, show="headings", selectmode="browse")
        for col, texto, larg, anc in zip(cols, ("Título", "Venda", "Parcela", "Vencimento", "Valor", "Situação"),
                                         (80, 80, 80, 110, 110, 120), ("e", "e", "center", "center", "e", "w")):
            self.arvore.heading(col, text=texto, anchor=anc)
            self.arvore.column(col, width=larg, anchor=anc, stretch=col == "situacao")
        self.arvore.pack(fill="both", expand=True, padx=12, pady=6)
        self.arvore.bind("<Return>", lambda _e: self.gerar())
        self.arvore.bind("<Double-1>", lambda _e: self.gerar())
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", padx=12, pady=(0, 12))
        self.var_todas = ttk.Checkbutton(rodape, text="Todas as parcelas da venda")
        self.var_todas.state(["!alternate", "selected"])
        self.var_todas.pack(side="left")
        ttk.Button(rodape, text="Gerar PDF", command=self.gerar).pack(side="right")
        ttk.Button(rodape, text="Digitar avulso…", command=self.avulso).pack(side="right", padx=8)
        self.bind("<Escape>", lambda _e: self.destroy())

    def avulso(self):
        """Documento avulso (sem parcela): digitado na hora, já preenchido com o cliente escolhido, se houver."""
        tipo = self.tipos[self.cb_tipo.get()]
        if tipo == "carne":
            messagebox.showinfo("Documentos", "O carnê sai das parcelas de uma venda. Avulso: recibo, promissória ou duplicata.", parent=self)
            return
        i = self.cb.current()
        return DialogoAvulso(self, tipo, self.clientes[i] if i >= 0 else None).esperar()

    def carregar(self):
        i = self.cb.current()
        self.arvore.delete(*self.arvore.get_children())
        if i < 0:
            return
        try:
            contas = self.app.api.contas_da_parte(self.clientes[i]["id"], quitadas=True)
        except ErroApi as e:
            messagebox.showerror("Documentos", str(e), parent=self)
            return
        for t in contas:
            self.arvore.insert("", "end", iid=str(t["id"]), values=(
                t["id"], t.get("origem_id") or "", t["parcela"], "/".join(reversed(t["vencimento"].split("-"))),
                brl(t["valor"]), "Paga" if t["quitado"] else "Em aberto"))

    def gerar(self):
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo("Documentos", "Marque uma parcela na lista.", parent=self)
            return
        tipo = self.tipos[self.cb_tipo.get()]
        titulo = int(sel[0])
        todas = self.var_todas.instate(["selected"])
        try:
            if tipo == "recibo":
                dados = self.app.api.pdf_recibo(titulo)
            elif tipo == "carne":
                venda = self.arvore.item(sel[0], "values")[1]
                if not venda:
                    messagebox.showinfo("Carnê", "Esta parcela não veio de uma venda: o carnê é feito por venda.", parent=self)
                    return
                dados = self.app.api.pdf_formulario("carne", int(venda))
            else:
                dados = self.app.api.pdf_formulario(tipo, titulo, todas)
        except ErroApi as e:
            messagebox.showinfo("Documentos", str(e), parent=self)
            return
        arq = Path(tempfile.gettempdir()) / f"opensac-{tipo}-{titulo}.pdf"
        arq.write_bytes(dados)
        abrir_arquivo(str(arq))
