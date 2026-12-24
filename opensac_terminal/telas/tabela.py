"""Tabelas simples (contas a receber/pagar, atrasos)."""
import tempfile
from pathlib import Path
from tkinter import messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Grade,
    Janela,
    brl,
    imprimir_arquivo,
    para_numero,
)

TIPOS_COLUNA = {"id": (80, "center"), "titulo_id": (80, "center"), "cliente_id": (90, "center"), "parcela": (80, "center"),
                "vencimento": (120, "center"), "valor": (120, "e"), "pago": (120, "e"), "saldo": (120, "e"),
                "dias_atraso": (120, "center")}


def _data(v) -> str:
    partes = str(v).split("-")
    return "/".join(reversed(partes)) if len(partes) == 3 else v


class JanelaTabela(Janela):
    """Lista em tabela (contas a receber, contas a pagar, atrasos), com pagamento quando faz sentido."""
    AJUDA = "contas"

    COLUNAS = {
        "receber": ("A receber", ("id", "parcela", "vencimento", "valor", "pago"),
                    ("Título", "Parcela", "Vencimento", "Valor", "Pago")),
        "pagar": ("A pagar", ("id", "parcela", "vencimento", "valor", "pago"),
                  ("Título", "Parcela", "Vencimento", "Valor", "Pago")),
        "atrasos": ("Atrasos", ("titulo_id", "cliente_id", "parcela", "saldo", "dias_atraso"),
                    ("Título", "Cliente", "Parcela", "Saldo", "Dias de atraso")),
    }

    def __init__(self, app, chave: str):
        titulo, colunas, cabecalhos = self.COLUNAS[chave]
        super().__init__(app, titulo, "780x460")
        self.chave, self.colunas = chave, colunas
        botoes = [("⟳ Atualizar", self.carregar, "atualizar")]
        if chave in ("receber", "pagar"):
            botoes += [None, ("Registrar pagamento", self.pagar, "pagar")]
            if chave == "receber":
                botoes += [("🧾 Recibo (PDF)", self.recibo, "imprimir"), ("📑 Carnê", lambda: self.formulario("carne"), "carne"),
                           ("✍ Promissória", lambda: self.formulario("promissoria"), "promissoria"),
                           ("📄 Duplicata", lambda: self.formulario("duplicata"), "duplicata")]
        self.barra(botoes)
        corpo = ttk.Frame(self, style="Card.TFrame", padding=6)
        corpo.pack(fill="both", expand=True, padx=12, pady=6)
        self.arvore = Grade(corpo, columns=colunas, show="headings", selectmode="browse")
        for col, cab in zip(colunas, cabecalhos):
            larg, anc = TIPOS_COLUNA.get(col, (140, "w"))
            self.arvore.heading(col, text=cab, anchor=anc)
            self.arvore.column(col, width=larg, minwidth=60, anchor=anc, stretch=False)
        barra_rolagem = ttk.Scrollbar(corpo, orient="vertical", command=self.arvore.yview)
        self.arvore.configure(yscrollcommand=barra_rolagem.set)
        self.arvore.pack(side="left", fill="both", expand=True)
        barra_rolagem.pack(side="right", fill="y")
        self.rotulo = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.rotulo.pack(fill="x", padx=16, pady=(0, 10))
        self.carregar()

    def carregar(self):
        try:
            if self.chave == "atrasos":
                dados = self.app.api.atrasos()
            else:
                dados = self.app.api.contas(self.chave)
        except ErroApi as e:
            self.rotulo.config(text=str(e))
            return
        self.registros = dados
        self.arvore.delete(*self.arvore.get_children())
        for linha in dados:
            valores = [linha.get(c, "") for c in self.colunas]
            self.arvore.insert("", "end", values=[
                brl(v) if c in ("valor", "pago", "saldo") else _data(v) if c == "vencimento" else v
                for c, v in zip(self.colunas, valores)])
        self.rotulo.config(text=f"{len(dados)} registro(s)" + (" — mostrando só os 2000 de vencimento mais antigo" if len(dados) >= 2000 else ""))

    def recibo(self):
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo("Recibo", "Escolha um título na lista.")
            return
        try:
            dados = self.app.api.pdf_recibo(int(self.arvore.item(sel[0], "values")[0]))
        except ErroApi as e:
            messagebox.showerror("Recibo", str(e))
            return
        arq = Path(tempfile.mkdtemp(prefix="opensac-")) / "recibo.pdf"
        arq.write_bytes(dados)
        imprimir_arquivo(arq)

    def formulario(self, tipo: str):
        """Carnê (todas as parcelas da venda do título escolhido), promissória ou duplicata do título escolhido."""
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo("Formulário", "Escolha um título na lista.")
            return
        titulo = next((r for r in self.registros if str(r["id"]) == self.arvore.item(sel[0], "values")[0]), None)
        numero = int(self.arvore.item(sel[0], "values")[0])
        if tipo == "carne":
            if titulo is None or not titulo.get("origem_id"):
                messagebox.showinfo("Carnê", "Este título não veio de uma venda a prazo; não há carnê.")
                return
            numero = titulo["origem_id"]
        todas = False
        if tipo != "carne" and titulo is not None and titulo.get("origem_id"):
            todas = messagebox.askyesno("Formulário", "Imprimir de todas as parcelas desta venda?\n(Sim: uma folha com 3 por página, "
                                        "pronta para cortar. Não: só a parcela escolhida.)")
        try:
            dados = self.app.api.pdf_formulario(tipo, numero, todas)
        except ErroApi as e:
            messagebox.showerror("Formulário", str(e))
            return
        arq = Path(tempfile.mkdtemp(prefix="opensac-")) / f"{tipo}.pdf"
        arq.write_bytes(dados)
        imprimir_arquivo(arq)

    def pagar(self):
        sel = self.arvore.selection()
        if not sel:
            messagebox.showinfo("Pagamento", "Escolha um título na lista.")
            return
        titulo_id = int(self.arvore.item(sel[0], "values")[0])
        valor = self.app.perguntar("Registrar pagamento", "Valor pago (ex.: 25,50):")
        if not valor:
            return
        try:
            saldo = self.app.api.pagar(titulo_id, para_numero(valor))
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Pagamento", str(e))
            return
        messagebox.showinfo("Pagamento", f"Registrado. Saldo restante: {brl(saldo)}")
        self.carregar()
