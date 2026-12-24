"""Pessoas: ficha única de quem é cliente, fornecedor, vendedor e/ou transportador (layout do cadastro original)."""
from __future__ import annotations

import json
import tkinter as tk
import urllib.error
import urllib.request
import webbrowser
from tkinter import messagebox, simpledialog, ttk

from opensac_core.configuracao import CAMPOS_MAIUSCULOS
from opensac_core.pessoas import INDICADORES_IE, PAPEIS, TIPOS, TIPOS_INTERNET
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import (
    Dica,
    EdicaoComAviso,
    Janela,
    digitar_em_maiusculas,
    editar_ao_digitar,
    ler_config,
    montar_grade,
)
from opensac_terminal.telas.registro import (
    OPERADOR_PADRAO,
    _data_banco,
    _data_tela,
    corresponde,
)

ROTULO_PAPEL = {"vendedor": "Vendedor", "cliente": "Cliente", "fornecedor": "Fornecedor", "transportador": "Transportador"}
DADOS_CLIENTE = [("limite_credito", "Limite de crédito"), ("renda_mensal", "Renda mensal"), ("residencia", "Residência"),
                 ("sexo", "Sexo"), ("estado_civil", "Estado civil"), ("nome_pai", "Nome do pai"), ("nome_mae", "Nome da mãe"),
                 ("nome_conjuge", "Nome do cônjuge"), ("profissao", "Profissão"), ("local_trabalho", "Local de trabalho"),
                 ("vendedor_vinculado", "Vendedor que atende (já vem escolhido em Vendas)")]
FILTROS = ("Todas", "Clientes", "Fornecedores", "Vendedores", "Transportadores", "Inativas")
LISTAS = {  # aba -> (colunas (chave, título, largura), campos do formulário (chave, rótulo, opções ou None))
    "Telefones": ([("ordem", "Ordem", 70), ("numero", "Número", 200), ("observacao", "Observações", 380)],
                  [("numero", "Número", None), ("observacao", "Observações", None)]),
    "Internet": ([("ordem", "Ordem", 70), ("tipo", "Tipo", 120), ("endereco", "Endereço", 300), ("observacao", "Observações", 260)],
                 [("tipo", "Tipo", TIPOS_INTERNET), ("endereco", "Endereço", None), ("observacao", "Observações", None)]),
    "Contatos": ([("ordem", "Ordem", 70), ("nome", "Nome", 320), ("observacao", "Observações", 340)],
                 [("nome", "Nome", None), ("observacao", "Observações", None)]),
    "Referências": ([("nome", "Nome", 300), ("telefone", "Telefone", 160), ("observacao", "Observações", 260)],
                    [("nome", "Nome", None), ("telefone", "Telefone", None), ("observacao", "Observações", None)]),
}
CHAVE_LISTA = {"Telefones": "telefones", "Internet": "internet", "Contatos": "contatos", "Referências": "referencias"}
ENDERECO = [("cep", "CEP"), ("logradouro", "Logradouro"), ("numero", "Número"), ("complemento", "Complemento"),
            ("bairro", "Bairro"), ("localidade", "Localidade"), ("uf", "Unidade federativa"), ("pais", "País")]


UFS = ("AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
       "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO", "EX")
# Campos que sugerem da lista do cadastro (Cadastro > Localidades, Países, Profissões, Grupos de pessoas), mas aceitam texto livre.
# opções do manual (Outros dados do cliente); a caixa aceita digitar outro valor
OPCOES_SUGERIDAS = {"residencia": ["Própria", "Financiada", "Alugada", "Cedida"], "sexo": ["Masculino", "Feminino"],
                    "estado_civil": ["Solteiro", "Casado", "Separado", "Divorciado", "Viúvo", "Outro"]}
LISTA_DO_CAMPO = {"localidade": "localidade", "pais": "pais", "profissao": "profissao", "grupo": "grupo_pessoa"}

class _DialogoLinha(tk.Toplevel):
    """Janelinha para preencher uma linha de telefone, e-mail, contato ou referência."""

    def __init__(self, mestre, titulo, campos, inicial):
        super().__init__(mestre)
        self.title(titulo)
        self.transient(mestre)
        self.resultado = None
        self.vars = {}
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)
        primeiro = None
        for n, (chave, rotulo, opcoes) in enumerate(campos):
            ttk.Label(corpo, text=rotulo).grid(row=n, column=0, sticky="e", padx=(0, 8), pady=4)
            v = tk.StringVar(value=str(inicial.get(chave) or ""))
            self.vars[chave] = v
            ent = ttk.Combobox(corpo, textvariable=v, values=opcoes, state="readonly") if opcoes else \
                ttk.Entry(corpo, textvariable=v, width=44)
            ent.grid(row=n, column=1, sticky="ew", pady=4)
            primeiro = primeiro or ent
        barra = ttk.Frame(corpo)
        barra.grid(row=len(campos), column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(barra, text="Cancelar", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(barra, text="✔ Confirmar", style="Primario.TButton", command=self.confirmar).pack(side="right")
        self.bind("<Return>", lambda _e: self.confirmar())
        self.bind("<Escape>", lambda _e: self.destroy())
        primeiro.focus_set()
        self.grab_set()

    def confirmar(self):
        self.resultado = {k: v.get().strip() for k, v in self.vars.items()}
        self.destroy()


class JanelaPessoas(EdicaoComAviso, Janela):
    AJUDA = "pessoas"
    ATALHOS_TELA = [("Ctrl + Insert", "Nova pessoa"), ("Ctrl + Enter", "Alterar"), ("Ctrl + S", "Salvar"),
                    ("Ctrl + Backspace", "Cancelar"), ("Ctrl + Home / End", "Primeira / última"),
                    ("Ctrl + PgUp / PgDn", "Anterior / próxima"), ("Ctrl + P", "Assistente de relatórios")]

    def __init__(self, app, filtro: str | None = None):
        super().__init__(app, "Pessoas", "1060x780")
        self.minsize(900, 640)
        self.todos: list[dict] = []
        self.registros: list[dict] = []
        self.pos = 0
        self.filtro_registros, self.ordem_registros = None, []  # Filtro personalizado / Ordenar
        self.ids_sql, self.expressao_sql = None, ""  # Filtro SQL (só administrador)
        self.editando = False
        self.edit_id: int | None = None
        self.fichas: dict[int, dict] = {}
        self.listas: dict[str, list[dict]] = {k: [] for k in CHAVE_LISTA.values()}
        self.vars = {k: tk.StringVar() for k in (
            "id", "tipo_pessoa", "documento", "id_estrangeiro", "indicador_ie", "ie", "im", "suframa", "nome", "nome_usual",
            "grupo", "data_nascimento", "data_cadastro", "ativo", *PAPEIS, *(c for c, _ in DADOS_CLIENTE), *(c for c, _ in ENDERECO))}
        digitar_em_maiusculas(self, [self.vars[c] for c in CAMPOS_MAIUSCULOS["pessoa"] if c in self.vars])
        self.entradas: dict[str, tk.Widget] = {}
        self.textos: dict[str, tk.Text] = {}
        self.grades: dict[str, ttk.Treeview] = {}
        self.botoes_lista: dict[str, list[ttk.Button]] = {}
        self._montar_barra()
        self._montar_menu()
        self._montar_busca()
        if filtro in FILTROS:  # ex.: Vendas > Cadastro de clientes abre já mostrando só clientes
            self.var_filtro.set(filtro)
        self._montar_cabecalho()
        self._montar_abas()
        self.rotulo_pos = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.rotulo_pos.pack(fill="x", padx=16, pady=(0, 8), side="bottom", before=self.abas)  # sempre à vista
        from opensac_terminal.telas.ramo import campos_de, ramo_da_loja
        self.ramo = ramo_da_loja(app)
        if campos_de(self.ramo, "cliente"):
            self.botao_ramo = ttk.Button(self, text=f"Dados do ramo ({self.ramo['nome'] or 'campos da loja'})…", style="Mini.TButton", command=self.dados_do_ramo)
            self.botao_ramo.place(in_=self.rotulo_pos, relx=1, rely=.5, anchor="e")  # na linha do “Registro 1 de N”: não tira espaço da ficha
        for tecla, acao in (("<Control-Home>", self.primeiro), ("<Control-Prior>", self.anterior),
                            ("<Control-Next>", self.proximo), ("<Control-End>", self.ultimo),
                            ("<Control-Insert>", self.novo), ("<Control-Return>", self.alterar),
                            ("<Control-Delete>", self.excluir), ("<Control-s>", self.salvar), ("<Control-BackSpace>", self.cancelar), ("<Control-p>", self.assistente_relatorios)):
            self.bind(tecla, lambda _e, a=acao: (a(), "break")[1])
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self._ligar_edicao_direta()
        self.carregar()

    # ---------- montagem ----------
    def _montar_barra(self):
        _q, self.botoes = self.barra([
            ("⏮ Primeiro (Ctrl+Home)", self.primeiro, "primeiro"), ("◀ Anterior (Ctrl+PgUp)", self.anterior, "anterior"),
            ("▶ Próximo (Ctrl+PgDn)", self.proximo, "proximo"), ("⏭ Último (Ctrl+End)", self.ultimo, "ultimo"), None,
            ("＋ Novo (Ctrl+Insert)", self.novo, "novo"), ("✎ Alterar (Ctrl+Enter)", self.alterar, "alterar"),
            ("🗑 Excluir", self.excluir, "excluir"), ("✓ Salvar (Ctrl+S)", self.salvar, "salvar"),
            ("✕ Cancelar (Ctrl+Backspace)", self.cancelar, "cancelar"), None, ("⟳ Atualizar", self.carregar, "atualizar"), None,
            ("🔍 Localizar (Ctrl+L)", self.localizar, "localizar"), ("⚲ Filtro personalizado", self.filtro_personalizado, "filtrar"),
            ("⇅ Ordenar", self.ordenar_registros, "ordenar")], imagens=True)

    def _montar_menu(self):
        barra = tk.Menu(self)
        reg = tk.Menu(barra, tearoff=0)
        for item in (("Novo", self.novo, "Ctrl+Insert"), ("Alterar", self.alterar, "Ctrl+Enter"), ("Excluir", self.excluir, "Ctrl+Del"),
                     ("Salvar", self.salvar, "Ctrl+S"), ("Cancelar", self.cancelar, "Ctrl+Backspace"), None,
                     ("Primeira", self.primeiro, "Ctrl+Home"), ("Anterior", self.anterior, "Ctrl+PgUp"),
                     ("Próxima", self.proximo, "Ctrl+PgDn"), ("Última", self.ultimo, "Ctrl+End")):
            if item is None:
                reg.add_separator()
            else:
                reg.add_command(label=item[0], command=item[1], accelerator=item[2])
        reg.add_separator()
        reg.add_command(label="Fechar", command=self.fechar)
        barra.add_cascade(label="Registro", menu=reg)
        fer = tk.Menu(barra, tearoff=0)
        fer.add_command(label="Localizar…", command=self.localizar, accelerator="Ctrl+L")
        fer.add_separator()
        fer.add_command(label="Filtro personalizado…", command=self.filtro_personalizado)
        for rotulo, coluna in (("Filtrar por localidade…", "localidade"), ("Filtrar por grupo…", "grupo"),
                               ("Filtrar por profissão…", "profissao"), ("Filtrar aniversariantes do mês…", "data_nascimento")):
            fer.add_command(label=rotulo, command=lambda r=rotulo, c=coluna: self.filtrar_por(r, c))
        fer.add_command(label="Ordenar…", command=self.ordenar_registros)
        fer.add_command(label="Mostrar todos (tirar o filtro)", command=self.mostrar_todos_registros)
        if getattr(self.app, "papel", "") == "admin":
            fer.add_command(label="Filtro SQL… (administrador)", command=self.filtro_sql)
        fer.add_separator()
        fer.add_command(label="Assistente de relatórios…", command=self.assistente_relatorios, accelerator="Ctrl+P")
        fer.add_command(label="Exportar dados…", command=self.exportar_dados)
        fer.add_command(label="Importar dados (arquivo padrão)…", command=self.importar_dados)
        fer.add_command(label="Importar de arquivo texto (planilha)…", command=self.importar_texto)
        fer.add_separator()
        fer.add_command(label="Vincular clientes ao vendedor…", command=self.vincular_clientes)
        fer.add_command(label="Vincular produtos ao vendedor…", command=self.vincular_produtos)
        fer.add_command(label="Unificar cadastro duplicado…", command=self.unificar)
        fer.add_separator()
        fer.add_command(label="Buscar endereço pelo CEP", command=self.buscar_cep)
        fer.add_command(label="Cadastrar ou atualizar pelo CNPJ…", command=self.buscar_cnpj)
        fer.add_command(label="Enviar e-mail para a pessoa", command=self.enviar_email)
        fer.add_command(label="Abrir o site da pessoa", command=self.abrir_site)
        fer.add_command(label="Atualizar lista", command=self.carregar)
        barra.add_cascade(label="Ferramentas", menu=fer)
        opc = tk.Menu(barra, tearoff=0)
        for f in FILTROS:
            opc.add_command(label=f"Mostrar: {f}", command=lambda f=f: self.var_filtro.set(f))
        opc.add_separator()
        opc.add_command(label="Enviar e-mail para as pessoas da lista…", command=self.email_filtrados)
        opc.add_separator()
        opc.add_command(label="Ajuda desta tela", command=lambda: abrir_ajuda(self, topico=self.AJUDA))
        barra.add_cascade(label="Opções", menu=opc)
        cons = tk.Menu(barra, tearoff=0)
        cons.add_command(label="Contas a receber / pagar da pessoa", command=self.contas)
        cons.add_separator()
        cons.add_command(label="Aniversariantes…", command=lambda: self.relatorio_clientes("aniversariantes"))
        cons.add_command(label="Histórico do cliente", command=self.historico_cliente)
        cons.add_command(label="Clientes com vendas…", command=lambda: self.relatorio_clientes("clientes_com_vendas"))
        cons.add_command(label="Clientes sem vendas…", command=lambda: self.relatorio_clientes("clientes_sem_vendas"))
        barra.add_cascade(label="Consultas", menu=cons)
        rel = tk.Menu(barra, tearoff=0)
        rel.add_command(label="Relatórios…", command=self._relatorios)
        rel.add_separator()
        rel.add_command(label="Ficha cadastral", command=lambda: self.documento_cliente("ficha"))
        rel.add_command(label="Carta de inclusão no SPC", command=lambda: self.documento_cliente("spc_inclusao"))
        rel.add_command(label="Carta de exclusão do SPC", command=lambda: self.documento_cliente("spc_exclusao"))
        rel.add_separator()
        rel.add_command(label="Endereços…", command=lambda: self.relatorio_clientes("enderecos_clientes"))
        rel.add_command(label="Maiores clientes…", command=lambda: self.relatorio_clientes("maiores_clientes"))
        barra.add_cascade(label="Relatórios", menu=rel)
        self.config(menu=barra)

    def unificar(self):
        """Ferramentas > Unificar cadastro duplicado: a pessoa da tela já vem como a que fica."""
        from opensac_terminal.telas.pessoas_ferramentas import JanelaUnificarPessoas
        if not self.sair_da_edicao():
            return None
        return JanelaUnificarPessoas(self.app, self.registros[self.pos]["id"] if self.registros else None, self.carregar)

    def dados_do_ramo(self) -> bool:
        """Alergias, tipo de cabelo… do cliente da tela. Ficha aberta é salva antes."""
        from opensac_terminal.telas.ramo import editar_campos
        if self.editando and not self.salvar():
            return False
        cid = self._cliente_da_tela("Dados do ramo")
        return cid is not None and editar_campos(self, self.app, self.ramo, "cliente", cid, self._ficha()["nome"])

    def vincular_clientes(self):
        from opensac_terminal.telas.pessoas_ferramentas import JanelaVendedorClientes
        if not self.sair_da_edicao():
            return None
        try:
            na_lista = {r["id"] for r in self.registros if r.get("cliente")}
            ids = [c["id"] for c in self.app.api.clientes() if c.get("pessoa_id") in na_lista]
        except ErroApi:
            ids = []
        return JanelaVendedorClientes(self.app, ids, self._ficha().get("vendedor_id"))

    def vincular_produtos(self):
        from opensac_terminal.telas.vinculos_produto import JanelaProdutosVendedor
        if not self.sair_da_edicao():
            return None
        return JanelaProdutosVendedor(self.app, self._ficha().get("vendedor_id"))

    def relatorio_clientes(self, nome: str, extra: dict | None = None) -> bool:
        from opensac_terminal.telas.consultas_cliente import abrir_relatorio
        return abrir_relatorio(self, self.app, nome, extra)

    def _cliente_da_tela(self, titulo: str) -> int | None:
        if not self.registros or self.editando:
            return None
        ficha = self._ficha()
        if not ficha.get("cliente_id"):
            messagebox.showinfo(titulo, f"{ficha.get('nome', '')} não é cliente.", parent=self)
            return None
        return ficha["cliente_id"]

    def documento_cliente(self, tipo: str):
        """Ficha cadastral ou carta do SPC do cliente na tela, em PDF (abre no leitor de PDF)."""
        import tempfile
        from pathlib import Path

        from opensac_terminal.telas.base import abrir_arquivo
        cid = self._cliente_da_tela("Documento do cliente")
        if cid is None:
            return None
        try:
            dados = self.app.api.documento_cliente(tipo, cid)
        except ErroApi as e:
            messagebox.showerror("Documento do cliente", str(e), parent=self)
            return None
        arq = Path(tempfile.gettempdir()) / f"opensac-{tipo}-{cid}.pdf"
        arq.write_bytes(dados)
        abrir_arquivo(str(arq))
        return arq

    def historico_cliente(self) -> bool:
        """Resumo do cliente na tela: vendas, contas a receber e recebidas."""
        cid = self._cliente_da_tela("Histórico do cliente")
        return cid is not None and self.relatorio_clientes("historico_cliente", {"cliente_id": cid})

    def _relatorios(self):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        JanelaRelatorios(self.app)

    def _montar_busca(self):
        """O Localizar é uma janela própria (Ferramentas > Localizar, Ctrl+L ou a lupa), como no original.
        "Mostrar" (clientes, vendedores...) fica no menu Opções e no título da janela."""
        self.var_busca, self.var_campo = tk.StringVar(), tk.StringVar(value="Qualquer campo")
        self.var_operador, self.var_filtro = tk.StringVar(value=OPERADOR_PADRAO), tk.StringVar(value=FILTROS[0])
        for v in (self.var_busca, self.var_campo, self.var_operador, self.var_filtro):
            v.trace_add("write", lambda *_: self.filtrar())
        self.var_filtro.trace_add("write", lambda *_: self.title(
            "Pessoas" if self.var_filtro.get() == "Todas" else f"Pessoas · {self.var_filtro.get()}"))
        self.bind("<Control-l>", lambda _e: (self.localizar(), "break")[1])

    def localizar(self):
        """Abre a janela Localizar com as pessoas que a tela está mostrando; a escolhida vira a ficha da tela."""
        if not self.sair_da_edicao():
            return None
        from opensac_terminal.telas.localizar import JanelaLocalizarRegistro
        campos = [("nome", "Nome"), ("nome_usual", "Nome usual"), ("id", "Código"), ("documento", "CPF/CNPJ"),
                  ("telefone", "Telefone")]
        colunas = [("id", "Código", 80), ("nome", "Nome", 300), ("nome_usual", "Nome usual", 160),
                   ("documento", "CPF/CNPJ", 130), ("telefone", "Telefone", 120)]
        titulo = "Localizar" + ("" if self.var_filtro.get() == "Todas" else f" · {self.var_filtro.get()}")
        return JanelaLocalizarRegistro(self.app, titulo, self.registros, campos, colunas, self._ir_para_pessoa)

    # ---------- Filtrar / Ordenar (manual: Menu Ferramentas) sobre os registros da tela ----------
    def _conjunto(self):
        from opensac_terminal.telas.ferramentas_lista import ConjuntoRegistros
        return ConjuntoRegistros(self, self.CAMPOS_TEXTO)

    def filtrar_por(self, titulo: str, coluna: str):
        from opensac_terminal.telas.ferramentas_lista import filtrar_por
        return filtrar_por(self, self._conjunto(), titulo.rstrip("…"), coluna)

    def filtro_personalizado(self):
        from opensac_terminal.telas.ferramentas_lista import DialogoFiltro
        if not self.sair_da_edicao():
            return None
        return DialogoFiltro(self._conjunto())

    def assistente_relatorios(self, colunas: list[str] | None = None, abrir=None):
        """Ferramentas > Assistente de relatórios: marca os campos e imprime os registros (com filtro e ordem atuais)."""
        from opensac_terminal.telas.ferramentas_lista import assistente_relatorios
        return assistente_relatorios(self._conjunto(), colunas, abrir)

    def ordenar_registros(self):
        from opensac_terminal.telas.ferramentas_lista import DialogoOrdenar
        if not self.sair_da_edicao():
            return None
        return DialogoOrdenar(self._conjunto())

    def mostrar_todos_registros(self):
        from opensac_terminal.telas.ferramentas_lista import mostrar_todos
        if not self.sair_da_edicao():
            return None
        self.ids_sql, self.expressao_sql = None, ""
        return mostrar_todos(self._conjunto())

    def filtro_sql(self):
        from opensac_terminal.telas.filtro_sql import DialogoFiltroSql
        if not self.sair_da_edicao():
            return None
        return DialogoFiltroSql(self, "pessoas")

    # ---------- exportar / importar (manual: Exportar dados) ----------
    CAMPOS_TEXTO = [("id", "Código"), ("nome", "Nome"), ("nome_usual", "Nome usual"), ("tipo_pessoa", "Tipo"),
                    ("documento", "CPF/CNPJ"), ("ie", "Inscrição estadual / RG"), ("telefone", "Telefone"),
                    ("logradouro", "Logradouro"), ("numero", "Número"), ("complemento", "Complemento"),
                    ("bairro", "Bairro"), ("cep", "CEP"), ("localidade", "Localidade"), ("uf", "UF"),
                    ("data_nascimento", "Data nascimento"), ("data_cadastro", "Data cadastro"), ("grupo", "Grupo"),
                    ("limite_credito", "Limite de crédito"), ("cliente", "Cliente"), ("fornecedor", "Fornecedor"),
                    ("vendedor", "Vendedor"), ("transportador", "Transportador"), ("ativo", "Ativo")]
    _FORA_DO_PADRAO = ("id", "sac_id", "cliente_id", "vendedor_id", "fornecedor_id", "transportador_id")

    def exportar_dados(self, resultado=None, caminho: str | None = None) -> int | None:
        """Exporta as pessoas da lista atual (respeita o Mostrar): arquivo texto ou arquivo padrão com a ficha inteira."""
        from tkinter import filedialog

        from opensac_terminal import exportacao
        from opensac_terminal.telas import exportar
        resultado = resultado or exportar.perguntar(self, self.title(), self.CAMPOS_TEXTO, quantos=len(self.registros))
        if not resultado:
            return None
        tipo, escolhidos = resultado
        padrao = tipo == exportar.PADRAO
        caminho = caminho or filedialog.asksaveasfilename(
            parent=self, title="Exportar dados", initialfile=f"pessoas.{'opensac' if padrao else 'txt'}",
            defaultextension=".opensac" if padrao else ".txt",
            filetypes=[("Arquivo padrão do OpenSAC", "*.opensac")] if padrao else [("Arquivo texto", "*.txt *.csv")])
        if not caminho:
            return None
        try:
            if padrao:  # ficha inteira (telefones, internet, contatos, referências) de cada pessoa
                fichas = []
                for n, r in enumerate(self.registros, 1):
                    if n % 50 == 0:
                        self.rotulo_pos.config(text=f"Exportando {n} de {len(self.registros)}…")
                        self.update_idletasks()
                    f = self.app.api.pessoa(r["id"])
                    fichas.append({k: v for k, v in f.items() if k not in self._FORA_DO_PADRAO})
                n = exportacao.gravar_padrao(caminho, "pessoas", fichas)
            else:
                n = exportacao.gravar_texto(caminho, self.registros, escolhidos)
        except (OSError, ErroApi) as e:
            messagebox.showerror("Exportar dados", f"Não foi possível exportar: {e}", parent=self)
            return None
        self.rotulo_pos.config(text=f"{n} pessoa(s) exportada(s) para {caminho}")
        return n

    def importar_texto(self):
        from opensac_terminal.telas.importar_texto import JanelaImportarTexto
        return JanelaImportarTexto(self, "pessoas")

    def importar_dados(self, caminho: str | None = None) -> tuple[int, int, list[str]] | None:
        """Cria só as pessoas que ainda não existem aqui (mesmo CPF/CNPJ ou mesmo nome = já existe), como no original."""
        from tkinter import filedialog

        from opensac_terminal import exportacao
        caminho = caminho or filedialog.askopenfilename(parent=self, title="Importar dados",
                                                        filetypes=[("Arquivo padrão do OpenSAC", "*.opensac"), ("Todos", "*.*")])
        if not caminho:
            return None
        try:
            fichas = exportacao.ler_padrao(caminho, "pessoas")
        except exportacao.ArquivoInvalido as e:
            messagebox.showerror("Importar dados", str(e), parent=self)
            return None
        novos, repetidos = exportacao.separar_novos(fichas, self.todos, ("documento", "nome"))
        criados, erros = 0, []
        for f in novos:
            try:
                self.app.api.salvar_pessoa({k: v for k, v in f.items() if k not in self._FORA_DO_PADRAO})
                criados += 1
            except ErroApi as e:
                erros.append(f"{f.get('nome')}: {e}")
        self.carregar()
        texto = f"{criados} importada(s); {repetidos} já existia(m) e não foram alteradas"
        if erros:
            texto += f"; {len(erros)} com erro:\n" + "\n".join(erros[:10])
        messagebox.showinfo("Importar dados", texto, parent=self)
        return criados, repetidos, erros

    def _ir_para_pessoa(self, pessoa: dict):
        i = next((n for n, r in enumerate(self.registros) if r["id"] == pessoa["id"]), None)
        if i is not None:
            self._ir(i)

    def ir_para_papel(self, papel: str, codigo) -> bool:
        """Vai até a pessoa pelo código que ela tem como cliente ou fornecedor (contas, vendas e compras usam esse código)."""
        try:
            pid = next((x["pessoa_id"] for x in self.app.api.localizar_pessoas(papel) if str(x["id"]) == str(codigo)), None)
        except ErroApi:
            pid = None
        i = next((n for n, r in enumerate(self.registros) if r["id"] == pid), None)
        if i is not None:
            self._ir(i)
        return i is not None

    def _campo(self, linha, col, chave, rotulo, peso=1, opcoes=None, ler=False):
        celula = ttk.Frame(linha)
        celula.grid(row=0, column=col, sticky="nsew", padx=3)
        linha.columnconfigure(col, weight=peso)
        titulo = ttk.Label(celula, text=rotulo, style="Suave.TLabel")
        titulo.pack(anchor="w")
        if chave == "data_nascimento":  # como no original: empresa tem data de fundação
            self.vars["tipo_pessoa"].trace_add("write", lambda *_a: titulo.config(
                text="Data fundação" if self.vars["tipo_pessoa"].get() == "Jurídica" else rotulo))
        if opcoes is not None:
            ent = ttk.Combobox(celula, textvariable=self.vars[chave], values=opcoes, state="readonly")
        else:
            ent = self._caixa_sugerida(celula, chave)
        if chave != "uf":  # começa estreito e estica com a janela: cabe até em monitor pequeno
            ent.configure(width=max(5, 4 * peso))
        if chave in LISTA_DO_CAMPO and opcoes is None:
            self._botao_lista(celula, chave, ent).pack(side="right", padx=(2, 0))
            ent.pack(side="left", fill="x", expand=True)
        else:
            ent.pack(fill="x")
        self.entradas[chave] = ent
        return celula

    def _caixa_sugerida(self, pai, chave):
        """Entrada comum; UF e os campos com lista no cadastro viram caixa com sugestões (dá para digitar outro)."""
        if chave == "uf":
            ent = ttk.Combobox(pai, textvariable=self.vars[chave], values=UFS, width=4)
            ent.bind("<FocusOut>", lambda _e: self.vars[chave].set(self.vars[chave].get().strip().upper()), add="+")
        elif chave in OPCOES_SUGERIDAS:
            ent = ttk.Combobox(pai, textvariable=self.vars[chave], values=OPCOES_SUGERIDAS[chave])
        elif chave == "vendedor_vinculado":
            ent = ttk.Combobox(pai, textvariable=self.vars[chave])
            ent.configure(postcommand=lambda: ent.configure(values=["", *self._vendedores(renovar=True).values()]))
        elif chave in LISTA_DO_CAMPO:
            ent = ttk.Combobox(pai, textvariable=self.vars[chave])
            ent.configure(postcommand=lambda: ent.configure(values=self._lista(LISTA_DO_CAMPO[chave])))
            if chave == "localidade":  # manual: a localidade traz a UF e o país
                for ev in ("<<ComboboxSelected>>", "<FocusOut>"):
                    ent.bind(ev, lambda _e: self.preencher_uf_da_localidade(), add="+")
        else:
            return ttk.Entry(pai, textvariable=self.vars[chave])
        ent.livre = True
        return ent

    def _vendedores(self, renovar: bool = False) -> dict[int, str]:
        """número do vendedor -> "3 · Nome" (para mostrar e escolher o vendedor do cliente)."""
        if renovar or not hasattr(self, "_nomes_vendedores"):
            try:
                self._nomes_vendedores = {v["id"]: f"{v['id']} · {v['nome']}" for v in self.app.api.vendedores()}
            except ErroApi:
                self._nomes_vendedores = {}
        return self._nomes_vendedores

    def _botao_lista(self, pai, chave: str, ent):
        """“…” de Localidade, País, Profissão e Grupo: abre o cadastro dessa lista para escolher (ou cadastrar um novo)."""
        botao = ttk.Button(pai, text="…", width=2, style="Mini.TButton", takefocus=0,
                           command=lambda: self.escolher_da_lista(chave))
        Dica(botao, "Escolher do cadastro (F4)")
        ent.bind("<F4>", lambda _e: (self.escolher_da_lista(chave), "break")[1])
        return botao

    def escolher_da_lista(self, chave: str):
        from opensac_terminal.telas.classificacoes import JanelaClassificacoes
        if not self.editando:
            if not self.registros:
                return None
            self.alterar()
            if not self.editando:
                return None

        def usar(nome: str):
            self.vars[chave].set(nome)
            self.__dict__.get("_listas", {}).pop(LISTA_DO_CAMPO[chave], None)  # pode ter cadastrado um novo
            if chave == "localidade":
                self.preencher_uf_da_localidade()
        return JanelaClassificacoes(self.app, LISTA_DO_CAMPO[chave], escolher=usar)

    def _itens_lista(self, tipo: str) -> list[dict]:
        """Itens da lista do cadastro, lidos só quando precisa (e guardados enquanto a janela estiver aberta)."""
        cache = self.__dict__.setdefault("_listas", {})
        if tipo not in cache:
            try:
                cache[tipo] = self.app.api.classificacoes(tipo)
            except ErroApi:
                return []
        return cache[tipo]

    def _lista(self, tipo: str) -> list[str]:
        return [i["nome"] for i in self._itens_lista(tipo)]

    def preencher_uf_da_localidade(self) -> bool:
        """UF e país vazios: vêm da localidade escolhida (se ela tiver UF no cadastro de localidades)."""
        if "uf" not in self.vars or self.vars["uf"].get().strip():
            return False
        nome = self.vars["localidade"].get().strip().lower()
        loc = next((i for i in self._itens_lista("localidade") if i["nome"].lower() == nome and i.get("uf")), None)
        if loc is None:
            return False
        self.vars["uf"].set(loc["uf"])
        if "pais" in self.vars and not self.vars["pais"].get().strip():
            self.vars["pais"].set(loc.get("pais") or "")
        return True

    def _montar_cabecalho(self):
        topo = ttk.Frame(self, padding=(14, 2))
        topo.pack(fill="x")
        sn = ("Sim", "Não")
        linhas = [ttk.Frame(topo) for _ in range(4)]
        for linha in linhas:
            linha.pack(fill="x", pady=1)  # espaços curtos: a ficha inteira cabe em monitor de 768 px de altura
        self._campo(linhas[0], 0, "id", "Código", 1)
        for col, papel in enumerate(("vendedor", "cliente", "fornecedor", "transportador"), start=1):  # ordem do original
            self._campo(linhas[0], col, papel, ROTULO_PAPEL[papel], 2, sn)
        self._campo(linhas[0], 5, "tipo_pessoa", "Tipo", 2, TIPOS)
        self._campo(linhas[0], 6, "documento", "CPF/CNPJ", 3)
        self._campo(linhas[1], 0, "id_estrangeiro", "Id estrangeiro", 2)
        self._campo(linhas[1], 1, "indicador_ie", "Indicador IE", 3, INDICADORES_IE)
        self._campo(linhas[1], 2, "ie", "Inscrição estadual", 3)
        self._campo(linhas[1], 3, "im", "Inscrição municipal", 3)
        self._campo(linhas[1], 4, "suframa", "Suframa", 2)
        self._campo(linhas[1], 5, "ativo", "Ativo", 1, sn)
        self._campo(linhas[2], 0, "nome", "Nome", 1)
        self._campo(linhas[3], 0, "nome_usual", "Nome usual", 1)
        extra = ttk.Frame(topo)
        extra.pack(fill="x", pady=1)
        self._campo(extra, 0, "grupo", "Grupo", 6)
        self._campo(extra, 1, "data_nascimento", "Data nascimento", 2)
        self._campo(extra, 2, "data_cadastro", "Data cadastro", 2)
        self.aviso_documento = ttk.Label(topo, style="Suave.TLabel")
        self.aviso_documento.pack(anchor="w")

    def _montar_abas(self):
        self.abas = ttk.Notebook(self)
        self.abas.pack(fill="both", expand=True, padx=12, pady=6)
        end = ttk.Frame(self.abas, padding=12)
        self.abas.add(end, text="Endereço")
        grade_ender = [("cep", 0, 0, 1), ("logradouro", 0, 1, 4), ("numero", 0, 5, 1), ("complemento", 0, 6, 2),
                       ("bairro", 1, 0, 3), ("localidade", 1, 3, 3), ("uf", 2, 0, 3), ("pais", 2, 3, 4)]
        rotulos = dict(ENDERECO)
        for chave, linha, col, largura in grade_ender:
            celula = ttk.Frame(end)
            celula.grid(row=linha, column=col, columnspan=largura, sticky="ew", padx=4, pady=4)
            ttk.Label(celula, text=rotulos[chave], style="Suave.TLabel").pack(anchor="w")
            caixa = ttk.Frame(celula)
            caixa.pack(fill="x")
            ent = self._caixa_sugerida(caixa, chave)
            ent.pack(side="left", fill="x", expand=True)
            if chave in LISTA_DO_CAMPO:
                self._botao_lista(caixa, chave, ent).pack(side="left", padx=(2, 0))
            if chave == "cep":
                ttk.Button(caixa, text="…", width=2, style="Mini.TButton", command=self.buscar_cep).pack(side="left", padx=(2, 0))
                ent.bind("<FocusOut>", lambda _e: self._cep_automatico(), add="+")
            self.entradas[chave] = ent
        for c in range(8):
            end.columnconfigure(c, weight=1)
        for aba in LISTAS:
            self._montar_lista(aba)
        outros = ttk.Frame(self.abas, padding=12)
        self.abas.add(outros, text="Dados do cliente")
        for n, (chave, rotulo) in enumerate(DADOS_CLIENTE):
            celula = ttk.Frame(outros)
            celula.grid(row=n // 2, column=n % 2, sticky="ew", padx=8, pady=4)
            ttk.Label(celula, text=rotulo, style="Suave.TLabel").pack(anchor="w")
            self.entradas[chave] = self._caixa_sugerida(celula, chave)
            self.entradas[chave].pack(fill="x")
        outros.columnconfigure(0, weight=1)
        outros.columnconfigure(1, weight=1)
        for aba, chave in (("Aviso", "aviso"), ("Observações", "observacoes")):
            quadro = ttk.Frame(self.abas, padding=8)
            self.abas.add(quadro, text=aba)
            ttk.Label(quadro, text="Este aviso aparece ao vender para a pessoa." if chave == "aviso" else "",
                      style="Suave.TLabel").pack(anchor="w")
            t = tk.Text(quadro, wrap="word", height=12)
            t.pack(fill="both", expand=True)
            self.textos[chave] = t

    def _montar_lista(self, aba):
        quadro = ttk.Frame(self.abas, padding=8)
        self.abas.add(quadro, text=aba)
        barra = ttk.Frame(quadro)
        barra.pack(fill="x", pady=(0, 6))
        botoes = []
        acoes = [("＋ Adicionar", lambda a=aba: self.linha_adicionar(a)), ("✎ Editar", lambda a=aba: self.linha_editar(a)),
                 ("－ Remover", lambda a=aba: self.linha_remover(a))]
        if aba == "Internet":
            acoes += [("✉ E-mail", self.enviar_email), ("🌐 Site", self.abrir_site)]
        for texto, cmd in acoes:
            b = ttk.Button(barra, text=texto, style="Barra.TButton", command=cmd)
            b.pack(side="left", padx=2)
            botoes.append(b)
        self.botoes_lista[aba] = botoes
        colunas = LISTAS[aba][0]
        grade = montar_grade(quadro, [(c, t, w, "w", i == len(colunas) - 1) for i, (c, t, w) in enumerate(colunas)])
        grade.pack(fill="both", expand=True)
        grade.bind("<Double-1>", lambda _e, a=aba: self.linha_editar(a))
        self.grades[aba] = grade

    # ---------- listas (telefones, internet, contatos, referências) ----------
    def _redesenhar(self, aba):
        chave, grade = CHAVE_LISTA[aba], self.grades[aba]
        grade.delete(*grade.get_children())
        for n, item in enumerate(self.listas[chave], start=1):
            valores = [item.get(c) or (n if c == "ordem" else "") for c, _t, _w in LISTAS[aba][0]]
            grade.insert("", "end", iid=str(n - 1), values=valores)

    def _selecionada(self, aba):
        sel = self.grades[aba].selection()
        return int(sel[0]) if sel else None

    def linha_adicionar(self, aba):
        if not self.editando:
            return
        d = _DialogoLinha(self, f"{aba}: nova linha", LISTAS[aba][1], {"tipo": "E-mail"} if aba == "Internet" else {})
        self.wait_window(d)
        if d.resultado:
            self.listas[CHAVE_LISTA[aba]].append(d.resultado)
            self._redesenhar(aba)

    def linha_editar(self, aba):
        i = self._selecionada(aba)
        if not self.editando or i is None:
            return
        lista = self.listas[CHAVE_LISTA[aba]]
        d = _DialogoLinha(self, f"{aba}: alterar linha", LISTAS[aba][1], lista[i])
        self.wait_window(d)
        if d.resultado:
            lista[i] = {**lista[i], **d.resultado}
            self._redesenhar(aba)

    def linha_remover(self, aba):
        i = self._selecionada(aba)
        if not self.editando or i is None:
            return
        del self.listas[CHAVE_LISTA[aba]][i]
        self._redesenhar(aba)

    def _endereco_internet(self, tipo_email: bool):
        i = self._selecionada("Internet")
        lista = self.listas["internet"]
        candidatos = [lista[i]] if i is not None else lista
        for item in candidatos:
            e = item.get("endereco") or ""
            if tipo_email and ("@" in e or item.get("tipo") == "E-mail"):
                return e
            if not tipo_email and "@" not in e and e:
                return e
        return None

    def enviar_email(self):
        e = self._endereco_internet(True)
        if not e:
            messagebox.showinfo("Internet", "Escolha uma linha de e-mail na aba Internet.", parent=self)
            return
        if ler_config().get("smtp_servidor"):  # e-mail configurado neste computador: manda pelo próprio OpenSAC
            nome = self.registros[self.pos]["nome"] if self.registros else ""
            self.app.enviar_email([(nome, e)])
        else:
            webbrowser.open(f"mailto:{e}")

    def email_filtrados(self):
        """Opções > Enviar e-mail para as pessoas da lista (as filtradas na tela)."""
        lista = []
        for r in self.registros:
            for email in str(r.get("emails") or "").split(" / "):
                if "@" in email:
                    lista.append((r["nome"], email.strip()))
                    break
        if not lista:
            messagebox.showinfo("Enviar e-mail", "Nenhuma pessoa da lista tem e-mail cadastrado.", parent=self)
            return None
        return self.app.enviar_email(lista)

    def abrir_site(self):
        e = self._endereco_internet(False)
        if not e:
            messagebox.showinfo("Internet", "Escolha uma linha com site ou rede social na aba Internet.", parent=self)
            return
        webbrowser.open(e if "://" in e else "https://" + e)

    def _cep_automatico(self) -> None:
        """Configurações locais > Geral: ao sair do CEP, preenche o endereço se a rua ainda está vazia."""
        from opensac_terminal.opcoes_locais import opcao
        cep = "".join(c for c in self.vars["cep"].get() if c.isdigit())
        if self.editando and len(cep) == 8 and not self.vars["logradouro"].get().strip() and opcao("cep_automatico"):
            self.buscar_cep(silencioso=True)

    def buscar_cep(self, silencioso: bool = False):
        cep = "".join(c for c in self.vars["cep"].get() if c.isdigit())
        if len(cep) != 8 and silencioso:
            return
        if len(cep) != 8:
            messagebox.showinfo("CEP", "Digite o CEP com 8 números.", parent=self)
            return
        try:  # só o CEP sai do computador (pelo botão … ou, se ligado nas Configurações locais, ao sair do campo)
            with urllib.request.urlopen(f"https://viacep.com.br/ws/{cep}/json/", timeout=6) as r:
                d = json.loads(r.read().decode("utf-8"))
        except (OSError, ValueError):
            if not silencioso:
                messagebox.showwarning("CEP", "Não consegui consultar o CEP (sem internet?). Preencha o endereço à mão.", parent=self)
            return
        if d.get("erro"):
            if silencioso:
                return
            messagebox.showwarning("CEP", "CEP não encontrado.", parent=self)
            return
        if self.editando:
            for chave, campo in (("logradouro", "logradouro"), ("bairro", "bairro"), ("localidade", "localidade"), ("uf", "uf")):
                self.vars[chave].set(d.get(campo, ""))
            self.vars["pais"].set(self.vars["pais"].get() or "Brasil")

    def buscar_cnpj(self, cnpj: str | None = None) -> bool:
        """Ferramentas > Cadastrar ou atualizar pelo CNPJ: traz os dados da empresa da Receita (BrasilAPI, como o original).
        Se o CNPJ já está em outra ficha, oferece atualizar aquela. Nada é gravado antes do Salvar."""
        doc = cnpj or (self.vars["documento"].get() if self.editando else "")
        if not doc.strip():
            doc = simpledialog.askstring("CNPJ", "CNPJ da empresa:", parent=self) or ""
        numero = "".join(c for c in doc.upper() if c.isalnum())
        if not numero:
            return False
        if len(numero) != 14:
            messagebox.showinfo("CNPJ", "Digite o CNPJ com 14 números.", parent=self)
            return False
        try:  # só o CNPJ sai do computador, e só quando a pessoa pede
            pedido = urllib.request.Request(f"https://brasilapi.com.br/api/cnpj/v1/{numero}", headers={"User-Agent": "OpenSAC"})
            with urllib.request.urlopen(pedido, timeout=12) as r:
                d = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            messagebox.showwarning("CNPJ", "CNPJ não encontrado." if e.code in (400, 404) else
                                   "O serviço de consulta está ocupado. Tente de novo daqui a pouco.", parent=self)
            return False
        except (OSError, ValueError):
            messagebox.showwarning("CNPJ", "Não consegui consultar o CNPJ (sem internet?). Preencha à mão.", parent=self)
            return False
        dona = next((p for p in self.todos if "".join(c for c in str(p.get("documento") or "").upper() if c.isalnum()) == numero), None)
        if dona and not (self.editando and self.edit_id == dona["id"]):
            if not messagebox.askyesno("CNPJ", f"CNPJ já cadastrado ({dona['id']} · {dona['nome']}).\nDeseja atualizar os dados?",
                                       parent=self):
                return False
            self.editando, self.edit_id = False, None
            if dona not in self.registros:
                self.registros = self.todos
            self.pos = self.registros.index(dona)
            self.alterar()
        elif not self.editando:
            self.novo()
        self._preencher_empresa(numero, d)
        return True

    def _preencher_empresa(self, numero: str, d: dict) -> None:
        """Põe na ficha o que veio da consulta; o que veio vazio não apaga o que já estava escrito."""
        rua = " ".join(x for x in (str(d.get("descricao_tipo_de_logradouro") or ""), str(d.get("logradouro") or "")) if x).strip()
        valores = {"tipo_pessoa": "Jurídica", "documento": numero, "nome": d.get("razao_social"), "nome_usual": d.get("nome_fantasia"),
                   "logradouro": rua, "numero": d.get("numero"), "complemento": d.get("complemento"), "bairro": d.get("bairro"),
                   "localidade": d.get("municipio"), "uf": d.get("uf"), "cep": d.get("cep"), "pais": "Brasil"}
        for chave, valor in valores.items():
            if str(valor or "").strip():
                self.vars[chave].set(str(valor).strip())
        fone = "".join(c for c in str(d.get("ddd_telefone_1") or "") if c.isdigit())
        ja = {"".join(c for c in str(t.get("numero") or "") if c.isdigit()) for t in self.listas["telefones"]}
        if fone and fone not in ja:
            self.listas["telefones"].append({"numero": fone, "observacao": ""})
            self._redesenhar("Telefones")

    def contas(self):
        """Contas do cliente (a receber) e/ou do fornecedor (a pagar) desta pessoa, na tela completa de contas."""
        if not self.registros or self.editando:
            return []
        from opensac_terminal.telas.contas import abrir_contas_da_parte
        ficha = self._ficha()
        abertas = [abrir_contas_da_parte(self.app, tipo, ficha[f"{papel}_id"], ficha["nome"])
                   for papel, tipo in (("cliente", "receber"), ("fornecedor", "pagar")) if ficha.get(f"{papel}_id")]
        if not abertas:
            messagebox.showinfo("Contas da pessoa", f"{ficha['nome']} não é cliente nem fornecedor: não tem contas.", parent=self)
        return abertas

    # ---------- dados e navegação ----------
    def carregar(self):
        try:
            self.todos = self.app.api.pessoas()
        except ErroApi as e:
            self.rotulo_pos.config(text=str(e))
            return
        self.fichas.clear()
        self.editando, self.edit_id = False, None
        self.filtrar()

    def _passa_no_filtro(self, r):
        f = self.var_filtro.get()
        if f == "Inativas":
            return not r.get("ativo")
        papel = {"Clientes": "cliente", "Fornecedores": "fornecedor", "Vendedores": "vendedor",
                 "Transportadores": "transportador"}.get(f)
        return papel is None or bool(r.get(papel))

    def filtrar(self):
        if not hasattr(self, "rotulo_pos") or self.editando:
            return
        termo, op = self.var_busca.get().strip(), self.var_operador.get()
        chave = {"Código": "id", "Nome": "nome", "Nome usual": "nome_usual", "CPF/CNPJ": "documento",
                 "Telefone": "telefone"}.get(self.var_campo.get())
        achados = []
        for r in self.todos:
            if not self._passa_no_filtro(r):
                continue
            if termo and not (corresponde(r.get(chave), termo, op) if chave else any(
                    corresponde(r.get(k), termo, op) for k in ("id", "nome", "nome_usual", "documento", "telefone"))):
                continue
            achados.append(r)
        from opensac_terminal.filtro_lista import aplicar_em_registros
        self.registros = aplicar_em_registros(achados, self.filtro_registros, self.ordem_registros)
        if self.ids_sql is not None:
            self.registros = [r for r in self.registros if r["id"] in self.ids_sql]
        self.pos = min(self.pos, max(len(achados) - 1, 0))
        self.mostrar()

    def _ficha(self) -> dict:
        if not self.registros:
            return {}
        pid = self.registros[self.pos]["id"]
        if pid not in self.fichas:
            try:
                self.fichas[pid] = self.app.api.pessoa(pid)
            except ErroApi as e:
                self.rotulo_pos.config(text=str(e))
                return dict(self.registros[self.pos])
        return self.fichas[pid]

    def _ligar_edicao_direta(self):
        """Como no original: clicar num campo já começa a alterar (ou a cadastrar, sem ninguém na tela), e no
        Código parado digita-se o número e Enter/Tab leva até a pessoa."""
        def clicou(ent):
            if self.editando:
                return None
            (self.alterar if self.registros else self.novo)()
            if self.editando:
                ent.focus_set()
                if isinstance(ent, ttk.Combobox) and not getattr(ent, "livre", False):
                    ent.after(30, lambda: ent.event_generate("<Down>"))
                return "break"
            return None
        for chave, ent in self.entradas.items():
            if chave != "id":
                ent.bind("<Button-1>", lambda _e, w=ent: clicou(w), add="+")
                if not isinstance(ent, ttk.Combobox):
                    editar_ao_digitar(ent, lambda w=ent: clicou(w) == "break")
                    ent.configure(takefocus=1)  # só vendo, o Tab também anda nos campos
        for t in self.textos.values():
            t.bind("<Button-1>", lambda _e, w=t: clicou(w), add="+")
        cod = self.entradas["id"]
        cod.bind("<Return>", lambda _e: (self._ir_codigo(), "break")[1], add="+")
        cod.bind("<Tab>", lambda _e: None if self._ir_codigo() else "break", add="+")

    def _ir_codigo(self) -> bool:
        if self.editando:
            return True
        texto = self.vars["id"].get().strip()
        atual = str(self.registros[self.pos]["id"]) if self.registros else ""
        if texto == atual:
            return True
        i = next((n for n, r in enumerate(self.registros) if str(r["id"]) == texto), None) if texto.isdigit() else None
        if i is None:
            messagebox.showerror("Pessoas", f"Código {texto or '(vazio)'} não encontrado"
                                 + (" (há um filtro ligado)." if len(self.registros) != len(self.todos) else "."), parent=self)
            self.vars["id"].set(atual)
            self.entradas["id"].focus_set()
            self.entradas["id"].select_range(0, "end")
            return False
        self._ir(i)
        return True

    def _estado_campos(self):
        for chave, ent in self.entradas.items():
            if chave == "id":  # parado: digita o código e vai até a pessoa; nova: vazio = automático; alterando: fixo
                ent.state(["readonly"] if self.editando and self.edit_id is not None else ["!disabled", "!readonly"])
            elif getattr(ent, "livre", False):
                ent.state(["!disabled", "!readonly"] if self.editando else ["disabled"])
            elif isinstance(ent, ttk.Combobox):
                ent.state(["!disabled", "readonly"] if self.editando else ["disabled"])
            else:
                ent.state(["!disabled", "!readonly"] if self.editando else ["readonly"])
        for t in self.textos.values():
            t.config(state="normal" if self.editando else "disabled")
        for botoes in self.botoes_lista.values():
            for b in botoes[:3]:
                b.state(["!disabled"] if self.editando else ["disabled"])

    def mostrar(self):
        criando = self.editando and self.edit_id is None
        ficha = {} if criando or not self.registros else self._ficha()
        for k, v in self.vars.items():
            valor = ficha.get(k)
            if k in ("data_nascimento", "data_cadastro"):
                v.set(_data_tela(valor))
            elif k == "vendedor_vinculado":
                v.set(self._vendedores().get(valor, str(valor)) if valor else "")
            elif k in PAPEIS or k == "ativo":
                v.set("Sim" if valor in (1, True, "1") else "Não")
            else:
                v.set("" if valor is None else str(valor))
        if criando:
            self.vars["ativo"].set("Sim")
            from opensac_terminal.opcoes_locais import (
                opcao,  # Configurações locais > Pessoas
            )
            padrao = opcao("pes_tipo_padrao")
            self.vars["tipo_pessoa"].set(padrao if padrao in TIPOS else TIPOS[0])
        for chave, t in self.textos.items():
            t.config(state="normal")
            t.delete("1.0", "end")
            t.insert("1.0", str(ficha.get(chave) or ""))
        for aba, chave in CHAVE_LISTA.items():
            self.listas[chave] = [dict(x) for x in ficha.get(chave, [])]
            self._redesenhar(aba)
        self._estado_campos()
        total = len(self.registros)
        if self.edit_id is not None:
            msg = "Alterando: mude o que precisa e clique em Salvar (Ctrl+S) ou Cancelar."
        elif criando:
            msg = "Nova pessoa: preencha, marque se é cliente, fornecedor, vendedor ou transportador e clique em Salvar."
        else:
            msg = f"Pessoa {self.pos + 1 if total else 0} de {total}"
        if self.filtro_registros or self.ids_sql is not None:
            msg += f"  ·  com filtro personalizado ({len(self.registros)} de {len(self.todos)}; Ferramentas > Mostrar todos)"
        self.rotulo_pos.config(text=msg)
        for nome in ("salvar", "cancelar"):
            self.botoes[nome].state(["!disabled"] if self.editando else ["disabled"])
        for nome in ("novo", "alterar", "excluir", "atualizar"):
            self.botoes[nome].state(["disabled"] if self.editando else ["!disabled"])

    def _ir(self, pos):
        if self.registros and self.sair_da_edicao():
            self.pos = max(0, min(pos, len(self.registros) - 1))
            self.mostrar()

    def primeiro(self): self._ir(0)
    def anterior(self): self._ir(self.pos - 1)
    def proximo(self): self._ir(self.pos + 1)
    def ultimo(self): self._ir(len(self.registros) - 1)

    def novo(self, papel: str | None = None):
        """Nova ficha; `papel` ('cliente', 'vendedor'…) já vem marcado (usado pela venda)."""
        if self.editando:
            return
        self.editando, self.edit_id = True, None
        self.mostrar()
        if papel in PAPEIS:
            self.vars[papel].set("Sim")
        self._marcar_retrato()
        self.entradas["nome"].focus_set()

    def alterar(self):
        if not self.registros or self.editando:
            return
        self.editando, self.edit_id = True, self.registros[self.pos]["id"]
        self._aberto = dict(self.registros[self.pos])
        self.mostrar()
        self._marcar_retrato()
        self.entradas["nome"].focus_set()

    def cancelar(self):
        self.editando, self.edit_id = False, None
        self.mostrar()

    def excluir(self):
        if not self.registros or self.editando:
            return
        r = self.registros[self.pos]
        if not messagebox.askyesno("Excluir", f"Excluir {r['nome']}?\nNão dá para desfazer.", parent=self):
            return
        try:
            self.app.api.excluir_pessoa(r["id"])
        except ErroApi as e:
            messagebox.showerror("Excluir", str(e), parent=self)
            return
        self.carregar()

    def salvar(self) -> bool:
        if not self.editando:
            return False
        v = {k: x.get().strip() for k, x in self.vars.items()}
        try:
            dados = {k: v[k] for k in ("tipo_pessoa", "documento", "id_estrangeiro", "indicador_ie", "ie", "im", "suframa",
                                       "nome", "nome_usual", "grupo", *(c for c, _ in ENDERECO), *(c for c, _ in DADOS_CLIENTE))}
            dados["data_nascimento"] = _data_banco(v["data_nascimento"])
            dados["data_cadastro"] = _data_banco(v["data_cadastro"])
            for papel in PAPEIS:
                dados[papel] = 1 if v[papel] == "Sim" else 0
            dados["ativo"] = 0 if v["ativo"] == "Não" else 1
            for chave, t in self.textos.items():
                dados[chave] = t.get("1.0", "end").strip()
            for chave, itens in self.listas.items():
                dados[chave] = [{**i, "ordem": n} if chave != "referencias" else i for n, i in enumerate(itens, start=1)]
            if self.edit_id is None and v["id"]:
                dados["id"] = v["id"]
            if self.edit_id is not None:  # o servidor recusa se outro computador mudou a ficha nesse meio tempo
                dados["_era"] = {k: v for k, v in self._aberto.items() if k in dados and not isinstance(v, (list, dict))}
            novo_id = self.app.api.salvar_pessoa(dados, self.edit_id)
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Pessoas", f"Não foi possível salvar: {e}", parent=self)
            return False
        self.var_busca.set("")
        self.editando, self.edit_id = False, None
        self.carregar()
        for i, r in enumerate(self.registros):
            if r["id"] == novo_id:
                self._ir(i)
        self.rotulo_pos.config(text=f"Salvo. Pessoa {self.pos + 1} de {len(self.registros)}")
        if hasattr(self.app, "cadastros_mudaram"):
            self.app.cadastros_mudaram()  # Vendas/PDV abertas já enxergam o que foi salvo
        return True
