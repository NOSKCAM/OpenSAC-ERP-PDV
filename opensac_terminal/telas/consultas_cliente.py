"""Consultas e relatórios do cadastro de Clientes (como no manual do original): Aniversariantes, Histórico do
cliente, Clientes com/sem vendas, Endereços e Maiores clientes. Abrem na janela de Relatórios (imprimir, PDF, CSV)."""
from datetime import date
from tkinter import ttk

from opensac_terminal.telas.contas import _Dialogo

RELATORIOS = {"aniversariantes": "Aniversariantes", "clientes_com_vendas": "Clientes com vendas",
              "clientes_sem_vendas": "Clientes sem vendas", "enderecos_clientes": "Endereços",
              "maiores_clientes": "Maiores clientes"}
MESES = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro",
         "Novembro", "Dezembro")


class DialogoFiltroClientes(_Dialogo):
    """Filtros dos clientes (vazio = todos): grupo, localidade, UF, país; no Aniversariantes, o mês."""

    def __init__(self, janela, nome: str):
        super().__init__(janela, RELATORIOS[nome])
        self.nome, self.cb_mes = nome, None
        linha = 0
        if nome == "aniversariantes":
            ttk.Label(self.c, text="Mês", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
            self.cb_mes = ttk.Combobox(self.c, values=MESES, state="readonly", width=14)
            self.cb_mes.current(date.today().month - 1)
            self.cb_mes.grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=(0, 8))
            linha = 2
        self.var_grupo, _e = self.campo(linha, 0, "Grupo de clientes", largura=18)
        self.var_localidade, _e = self.campo(linha, 1, "Localidade (cidade)", largura=18)
        self.var_uf, _e = self.campo(linha + 2, 0, "UF", largura=6)
        self.var_pais, _e = self.campo(linha + 2, 1, "País", largura=18)
        ttk.Label(self.c, text="Deixe em branco para todos os clientes ativos.", style="CardSuave.TLabel").grid(
            row=linha + 4, column=0, columnspan=2, sticky="w")

    def ok(self):
        extra = {"grupo_clientes": self.var_grupo.get().strip(), "localidade": self.var_localidade.get().strip(),
                 "uf": self.var_uf.get().strip().upper(), "pais": self.var_pais.get().strip()}
        if self.cb_mes is not None:
            extra["mes"] = str(MESES.index(self.cb_mes.get()) + 1)
        self.resultado = extra
        self.destroy()


def abrir_relatorio(janela, app, nome: str, extra: dict | None = None) -> bool:
    """Pergunta os filtros (ou usa `extra` dado) e abre o relatório pronto na janela de Relatórios."""
    if extra is None:
        extra = DialogoFiltroClientes(janela, nome).esperar() if nome in RELATORIOS else {}
    if extra is None:
        return False
    from opensac_terminal.telas.relatorios import JanelaRelatorios
    JanelaRelatorios(app, abrir=nome, extra=extra).gerar()
    return True
