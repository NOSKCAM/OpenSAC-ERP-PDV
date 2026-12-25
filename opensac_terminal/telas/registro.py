"""Cadastros (clientes, fornecedores, vendedores, produtos) com abas e navegação."""
import tkinter as tk
from datetime import date
from tkinter import messagebox, simpledialog, ttk

from opensac_core.configuracao import CAMPOS_MAIUSCULOS
from opensac_core.dinheiro import arredondar, milhar, num_txt
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import (
    CASAS,
    EdicaoComAviso,
    Janela,
    autoajustar,
    brl_custo,
    digitar_em_maiusculas,
    editar_ao_digitar,
    montar_grade,
    para_numero,
)
from opensac_terminal.telas.subitens import PainelEmbalagens

OPCOES = {"tipo": ("", "PRODUTO COMUM", "FARMACÊUTICO", "COMBUSTÍVEL", "FINANCEIRO", "Mercadoria para revenda", "Matéria-prima", "Embalagem", "Produto em processo", "Produto acabado",
                   "Subproduto", "Produto intermediário", "Material de uso e consumo", "Ativo imobilizado", "Serviço", "Outros"),
          "escala_relevante": ("", "Sim", "Não"),
          "origem": ("", "0 - Nacional", "1 - Estrangeira (importação direta)", "2 - Estrangeira (mercado interno)",
                     "3 - Nacional, importação entre 40% e 70%", "4 - Nacional, processos básicos", "5 - Nacional, importação até 40%",
                     "6 - Estrangeira sem similar nacional", "7 - Estrangeira sem similar (mercado interno)",
                     "8 - Nacional, importação acima de 70%"),
          "sexo": ("", "Masculino", "Feminino"),
          "estado_civil": ("", "Solteiro(a)", "Casado(a)", "Separado(a)", "Divorciado(a)", "Viúvo(a)", "Outro"),
          "residencia": ("", "Própria", "Financiada", "Alugada", "Cedida")}
# “…” da ST: origem 0 (nacional) + CST, como o original grava (ex.: 060); Simples Nacional usa o CSOSN
SITUACOES_TRIBUTARIAS = [
    ("000", "Tributada integralmente"), ("010", "Tributada e com cobrança do ICMS por substituição tributária"),
    ("020", "Com redução de base de cálculo"), ("030", "Isenta ou não tributada e com cobrança do ICMS por ST"),
    ("040", "Isenta"), ("041", "Não tributada"), ("050", "Suspensão"), ("051", "Diferimento"),
    ("060", "ICMS cobrado anteriormente por substituição tributária"),
    ("070", "Com redução de base de cálculo e cobrança do ICMS por ST"), ("090", "Outras"),
    ("101", "Simples Nacional: tributada com permissão de crédito"), ("102", "Simples Nacional: tributada sem permissão de crédito"),
    ("103", "Simples Nacional: isenção do ICMS para faixa de receita bruta"),
    ("201", "Simples Nacional: com crédito e cobrança do ICMS por ST"), ("202", "Simples Nacional: sem crédito e com cobrança por ST"),
    ("300", "Simples Nacional: imune"), ("400", "Simples Nacional: não tributada"),
    ("500", "Simples Nacional: ICMS cobrado anteriormente por ST ou antecipação"), ("900", "Simples Nacional: outros")]
# campos que se completam ao sair: dinheiro com as casas do preço/2, peso com 3 (0,7 → 0,70 / 0,700)
AUTOAJUSTE = {"preco": "preco", "custo": "custo", "preco_promocao": "preco", "limite_credito": 2, "renda_mensal": 2,
              "valor_pauta": 2, "comissao": 2, "icms": 2, "peso_liquido": 3, "peso_bruto": 3}
OUTRA_UNIDADE = "Outra…"
DATAS_TELA = {"data_cadastro", "data_nascimento", "promocao_inicio", "promocao_fim"}
OPERADORES = ("Começa com", "Igual a", "Termina com", "Contém", "Contém as partes")  # mesma ordem do original
OPERADOR_PADRAO = "Contém"


def _data_tela(iso: str) -> str:
    """AAAA-MM-DD (banco) → dd/mm/aaaa (tela)."""
    partes = str(iso or "").split("-")
    return "/".join(reversed(partes)) if len(partes) == 3 else str(iso or "")


def _data_banco(texto: str) -> str:
    """dd/mm/aaaa (tela) → AAAA-MM-DD (banco); vazio continua vazio."""
    texto = texto.strip()
    if not texto:
        return ""
    try:
        dia, mes, ano = (int(x) for x in texto.split("/"))
        if ano < 1000:
            raise ValueError
        return date(ano, mes, dia).isoformat()
    except ValueError:
        raise ValueError(f"data inválida: {texto[:20]} (use dd/mm/aaaa)") from None


def corresponde(valor, termo: str, operador: str) -> bool:
    """Regras do Localizar: começa com, igual a, termina com, contém, contém as partes (em qualquer ordem)."""
    v, t = str(valor if valor is not None else "").lower(), termo.lower().strip()
    if not t:
        return True
    if operador in ("Começa com", "Começando com"):
        return v.startswith(t)
    if operador == "Termina com":
        return v.endswith(t)
    if operador == "Igual a":
        return v == t
    if operador == "Contém as partes":
        return all(parte in v for parte in t.split())
    return t in v


def _campos(*grupos):
    """Cada item: (chave, rótulo, largura, aba, tipo). Tipos: t texto, n número, b sim/não, i só leitura, e estoque."""
    return [c for g in grupos for c in g]


FORNECEDORES_NOMES: dict[int, str] = {}  # lido uma vez por tela de produtos (para mostrar o nome no campo Fornecedor)

REGISTROS = {
    "produtos": {"titulo": "Produtos", "rotulo": "produto", "campos": [
        ("id", "Registro", 8, "Topo", "i"), ("codigo", "Código", 18, "Topo", "t"), ("tipo", "Tipo", 18, "Topo", "t"),
        ("codigo_barras", "GTIN (Código barras)", 18, "Topo", "t"), ("referencia", "Referência", 18, "Topo", "t"),
        ("localizacao", "Localização", 24, "Topo", "t"), ("descricao", "Descrição", 46, "Topo", "t"),
        ("unidade", "Unidade", 8, "Topo", "t"), ("complemento", "Complemento", 40, "Topo", "t"),
        ("custo", "Preço custo", 14, "Topo", "n"), ("markup", "Markup", 10, "Topo", "m"),
        ("preco", "Preço venda", 14, "Topo", "n"), ("ativo", "Ativo", 8, "Topo", "b"),
        ("fabricante", "Fabricante", 24, "Principal", "t"), ("grupo", "Grupo", 24, "Principal", "t"),
        ("estoque", "Estoque", 12, "Principal", "e"), ("disponivel", "Estoque disponível", 12, "Principal", "i"),
        ("estoque_minimo", "Estoque mínimo", 12, "Principal", "n"),
        ("fornecedor_id", "Fornecedor", 30, "Principal", "f"),
        ("aviso_reposicao", "Avisar para repor (lista de pedido)", 10, "Principal", "b"),
        ("peso_liquido", "Peso líquido", 12, "Principal", "n"), ("peso_bruto", "Peso bruto", 12, "Principal", "n"),
        ("comissao", "Comissão (%)", 10, "Principal", "n"), ("escala_relevante", "Escala relevante", 14, "Principal", "t"),
        ("ult_data", "Data emissão", 12, "Principal", "i"), ("ult_qtd", "Quantidade entrada", 12, "Principal", "i"),
        ("ult_preco", "Preço", 12, "Principal", "i"),
        ("ncm", "NCM", 14, "Classificação tributária", "t"), ("ex_tipi", "ExTIPI", 8, "Classificação tributária", "t"),
        ("cest", "CEST", 12, "Classificação tributária", "t"), ("origem", "Origem", 20, "Classificação tributária", "t"),
        ("grupo_beneficio", "Grupo benefício fiscal", 16, "Classificação tributária", "t"),
        ("grupo_cfop", "Grupo CFOP", 16, "Classificação tributária", "t"),
        ("grupo_ipi", "Grupo IPI", 16, "Classificação tributária", "t"),
        ("grupo_pis", "Grupo PIS", 16, "Classificação tributária", "t"),
        ("grupo_cofins", "Grupo COFINS", 16, "Classificação tributária", "t"),
        ("grupo_icms", "Grupo ICMS", 16, "Classificação tributária", "t"),
        ("grupo_ibs_cbs", "Grupo IBS/CBS", 16, "Classificação tributária", "t"),
        ("situacao_tributaria", "ST (situação tributária)", 10, "Classificação tributária", "t"),
        ("icms", "ICMS (%)", 10, "Classificação tributária", "n"),
        ("un_tributavel", "Unidade", 8, "Outros dados tributários", "t"),
        ("gtin_tributavel", "GTIN", 18, "Outros dados tributários", "t"),
        ("qtd_tributavel", "Quantidade", 12, "Outros dados tributários", "n"),
        ("valor_pauta", "Valor pauta", 12, "Outros dados tributários", "n"),
        ("aviso", "Aviso", 50, "Aviso", "x"),
        ("preco_promocao", "Preço promoção", 14, "Promoção", "n"), ("promocao_inicio", "Início", 12, "Promoção", "d"),
        ("promocao_fim", "Fim", 12, "Promoção", "d")],
        # posição na tela como no cadastro original: (campo, peso da largura) ou ("#Título", linhas, peso) para um quadro
        "layout": {
            "Topo": [[("codigo", 2), ("tipo", 3), ("codigo_barras", 3), ("referencia", 3), ("localizacao", 3)],
                     [("descricao", 12), ("unidade", 2)],
                     [("complemento", 6), ("custo", 2), ("markup", 2), ("preco", 2), ("ativo", 1)]],
            "Principal": [[("fabricante", 3), ("grupo", 3)],
                          [("fornecedor_id", 4), ("aviso_reposicao", 2)],
                          [("#Estoque", [[("estoque", 1), ("disponivel", 1), ("estoque_minimo", 1)]], 3),
                           ("#Peso", [[("peso_liquido", 1), ("peso_bruto", 1)]], 2)],
                          [("#Outros", [[("comissao", 1), ("escala_relevante", 1)]], 2),
                           ("#Última compra", [[("ult_data", 1), ("ult_qtd", 1), ("ult_preco", 1)]], 3)]],
            "Classificação tributária": [[("ncm", 6), ("ex_tipi", 1)], [("cest", 2)],
                                         [("origem", 1), ("grupo_beneficio", 1)], [("grupo_cfop", 1), ("grupo_ipi", 1)],
                                         [("grupo_pis", 1), ("grupo_cofins", 1)], [("grupo_icms", 1), ("grupo_ibs_cbs", 1)],
                                         [("situacao_tributaria", 1), ("icms", 1)]],
            "Outros dados tributários": [[("#Dados da unidade tributável", [[
                ("un_tributavel", 1), ("gtin_tributavel", 2), ("qtd_tributavel", 1), ("valor_pauta", 1)]], 1)]],
            "Aviso": [[("aviso", 1)]],
        },
        "ordem_abas": ["Principal", "Tabelas de preços", "Classificação tributária", "Outros dados tributários", "Aviso",
                       "Promoção", "Embalagens"]},
}

class JanelaRegistro(EdicaoComAviso, Janela):
    """Cadastro com abas, navegação, novo, alterar, excluir, salvar e busca (teclas do menu Registro do original)."""
    AJUDA = "cadastros"
    ATALHOS_TELA = [("Ctrl + Insert", "Novo"), ("Ctrl + S", "Salvar"), ("Ctrl + Backspace", "Cancelar"),
                    ("Ctrl + Home / End", "Primeiro / último"), ("Ctrl + PgUp / PgDn", "Anterior / próximo"),
                    ("F5", "Alterar estoque (produtos)"), ("F6 / F7", "Últimas vendas / últimas compras (produtos)"),
                    ("Ctrl + L", "Localizar"), ("Shift + Ctrl + Insert", "Clonar produto"), ("Ctrl + P", "Assistente de relatórios")]


    def __init__(self, app, chave: str, abrir_em: tuple | None = None):
        """abrir_em = (valor, campo): já abre naquele registro (duplo clique num produto de outra tela)."""
        espec = REGISTROS[chave]
        super().__init__(app, espec["titulo"], "1020x760" if espec.get("layout") else "980x580")
        self.minsize(820, 520)
        self.espec, self.chave = espec, chave
        self.chave_tela = chave
        FORNECEDORES_NOMES.clear()  # fornecedor cadastrado depois da última vez aparece na lista
        self.campos = espec["campos"]
        self.todos: list[dict] = []
        self.registros: list[dict] = []
        self.pos = 0
        self.filtro_registros, self.ordem_registros = None, []  # Filtro personalizado / Ordenar
        self.ids_sql, self.expressao_sql = None, ""  # Filtro SQL (só administrador)
        self.novo_ativo = False      # criando ou alterando
        self.edit_id: int | None = None  # id do registro que está sendo alterado (None = criando)
        self.vars = {c[0]: tk.StringVar() for c in self.campos}
        digitar_em_maiusculas(self, [self.vars[c] for c in CAMPOS_MAIUSCULOS["produto" if self.chave == "produtos" else "pessoa"] if c in self.vars])
        self.entradas: dict[str, ttk.Widget] = {}

        quadro_barra, b = self.barra([
            ("⏮ Primeiro (Ctrl+Home)", self.primeiro, "primeiro"), ("◀ Anterior (Ctrl+PgUp)", self.anterior, "anterior"),
            ("▶ Próximo (Ctrl+PgDn)", self.proximo, "proximo"), ("⏭ Último (Ctrl+End)", self.ultimo, "ultimo"), None,
            ("＋ Novo (Ctrl+Insert)", self.novo, "novo"), ("✎ Alterar (Ctrl+Enter)", self.alterar, "alterar"),
            ("🗑 Excluir", self.excluir, "excluir"), ("✓ Salvar (Ctrl+S)", self.salvar, "salvar"),
            ("✕ Cancelar (Ctrl+Backspace)", self.cancelar, "cancelar"), None, ("⟳ Atualizar", self.carregar, "atualizar"), None,
            ("🔍 Localizar (Ctrl+L)", self.localizar, "localizar"), ("⚲ Filtro personalizado", self.filtro_personalizado, "filtrar"),
            ("⇅ Ordenar", self.ordenar_registros, "ordenar")], imagens=True)
        self.botoes = b
        self._montar_menu()
        # o Localizar é uma janela própria (Ferramentas > Localizar, Ctrl+L ou a lupa), como no original;
        # estas variáveis guardam só o "mostrar só os achados" de quem chama filtrar() por código
        self.var_busca, self.var_campo, self.var_operador = tk.StringVar(), tk.StringVar(value="Qualquer campo"), \
            tk.StringVar(value=OPERADOR_PADRAO)
        for v in (self.var_busca, self.var_campo, self.var_operador):
            v.trace_add("write", lambda *_: self.filtrar())
        self.bind("<Control-l>", lambda _e: (self.localizar(), "break")[1])

        self.textos: dict[str, tk.Text] = {}
        self.aba_do_campo: dict[str, ttk.Frame] = {}
        self.layout = espec.get("layout")
        if self.layout:
            topo = ttk.Frame(self, padding=(14, 0))
            topo.pack(fill="x")
            self._montar_layout(topo, self.layout["Topo"])
            self.aviso_codigo = ttk.Label(topo, style="Suave.TLabel")
            self.aviso_codigo.pack(anchor="w")
        self.abas = ttk.Notebook(self)
        self.abas.pack(fill="both", expand=True, padx=12, pady=6)
        if self.layout:
            self._montar_abas_com_layout(app)
        else:
            self._montar_abas_em_grade(app, chave)
        self.rotulo_pos = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.rotulo_pos.pack(fill="x", padx=16, pady=(0, 10), side="bottom", before=self.abas)  # sempre à vista
        if chave == "produtos":
            from opensac_terminal.telas.ramo import campos_de, ramo_da_loja
            self.ramo = ramo_da_loja(app)
            if self.ramo["servicos"] or campos_de(self.ramo, "produto"):
                self.botao_ramo = ttk.Button(self, text=f"Dados do ramo ({self.ramo['nome'] or 'campos da loja'})…", style="Mini.TButton", command=self.dados_do_ramo)
                self.botao_ramo.place(in_=self.rotulo_pos, relx=1, rely=.5, anchor="e")  # na linha do “Registro 1 de N”: não tira espaço da ficha
        for tecla, acao in (("<Control-Home>", self.primeiro), ("<Control-Prior>", self.anterior),
                            ("<Control-Next>", self.proximo), ("<Control-End>", self.ultimo),
                            ("<Control-Insert>", self.novo), ("<Control-Return>", self.alterar),
                            ("<Control-Delete>", self.excluir), ("<Control-s>", self.salvar),
                            ("<Control-BackSpace>", self.cancelar), ("<Control-p>", self.assistente_relatorios)):
            self.bind(tecla, lambda _e, a=acao: (a(), "break")[1])
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        if chave == "produtos":
            self.bind("<F5>", lambda _e: self.alterar_estoque())
            self.bind("<F6>", lambda _e: self.consulta_produto("vendas"))
            self.bind("<F7>", lambda _e: self.consulta_produto("compras"))
            self.bind("<Shift-Control-Insert>", lambda _e: self.clonar())
        self._ligar_edicao_direta()
        self.carregar()
        if abrir_em is not None:
            if not self.ir_para_id(*abrir_em):
                self.rotulo_pos.config(text=f"{espec['rotulo'].capitalize()} {abrir_em[0]} não encontrado no cadastro.")
        elif chave == "produtos":
            from opensac_terminal.opcoes_locais import opcao
            if opcao("prod_abrir_novo"):  # Configurações locais > Produtos: já abre um produto novo em branco
                self.novo()

    def _ligar_edicao_direta(self):
        """Como no original: clicar num campo já começa a alterar o registro da tela (ou a cadastrar, se não há nenhum)."""
        tipos = {c[0]: c[4] for c in self.campos}

        def clicou(chave_c, ent):
            if self.novo_ativo or tipos.get(chave_c) in ("i", "e"):
                return None
            (self.alterar if self.registros else self.novo)()
            if not self.novo_ativo or not self._editavel(chave_c, tipos.get(chave_c, "t")):
                return None
            ent.focus_set()
            if isinstance(ent, ttk.Combobox) and "readonly" in ent.state():
                ent.after(30, lambda: ent.event_generate("<Down>"))
            return "break"
        for chave_c, ent in list(self.entradas.items()) + list(self.textos.items()):
            ent.bind("<Button-1>", lambda _e, k=chave_c, w=ent: clicou(k, w), add="+")
            if isinstance(ent, ttk.Entry) and not isinstance(ent, ttk.Combobox):
                editar_ao_digitar(ent, lambda k=chave_c, w=ent: clicou(k, w) == "break")

    def _montar_abas_em_grade(self, app, chave):
        por_aba: dict[str, list] = {}
        for campo in self.campos:
            por_aba.setdefault(campo[3], []).append(campo)
        for aba, campos in por_aba.items():
            card = ttk.Frame(self.abas, style="Plano.TFrame", padding=16)
            self.abas.add(card, text=aba)
            if chave == "produtos" and aba == "Promoção":
                self.painel_embalagens = PainelEmbalagens(self.abas, app)
                self.abas.add(self.painel_embalagens, text="Embalagens")
            # muitas linhas: duas colunas, para nada ficar escondido embaixo da janela
            metade = (len(campos) + 1) // 2 if len(campos) > 7 else len(campos)
            for n, (chave_c, rotulo, largura, _aba, tipo) in enumerate(campos):
                linha, coluna = (n, 0) if n < metade else (n - metade, 2)
                ttk.Label(card, text=rotulo, style="CardSuave.TLabel").grid(
                    row=linha, column=coluna, sticky="e", padx=(16 if coluna else 0, 10), pady=4)
                celula = ttk.Frame(card, style="Plano.TFrame")
                celula.grid(row=linha, column=coluna + 1, sticky="w", pady=4)
                if tipo in ("b", "f") or chave_c in OPCOES:
                    ent = ttk.Combobox(celula, textvariable=self.vars[chave_c], state="readonly",
                                       values=self._opcoes_fornecedor() if tipo == "f" else OPCOES.get(chave_c, ("Sim", "Não")),
                                       width=16 if chave_c in OPCOES or tipo == "f" else 6)
                elif chave_c == "unidade" and chave == "produtos":
                    ent = self._combo_unidade(celula, width=8)
                else:
                    ent = ttk.Entry(celula, textvariable=self.vars[chave_c], width=min(largura, 34))
                    if chave_c in AUTOAJUSTE:
                        autoajustar(ent, AUTOAJUSTE[chave_c])
                ent.pack(side="left")
                self.entradas[chave_c] = ent
                if chave == "produtos" and chave_c == "estoque":
                    ttk.Button(celula, text="Entrada…", style="Barra.TButton", command=self.entrada_estoque).pack(
                        side="left", padx=6)
                if chave == "produtos" and chave_c == "preco":
                    ttk.Button(celula, text="Margem…", style="Barra.TButton", command=self.calcular_margem).pack(
                        side="left", padx=6)
                if chave == "produtos" and chave_c == "codigo":
                    ent.bind("<FocusOut>", lambda _e: self.conferir_codigo())
                    ttk.Button(celula, text="Sugerir", style="Barra.TButton", command=self.sugerir_codigo).pack(
                        side="left", padx=6)
                    self.aviso_codigo = ttk.Label(card, style="CardSuave.TLabel", wraplength=360)
                    self.aviso_codigo.grid(row=metade + 1, column=0, columnspan=4, sticky="w", pady=(8, 0))

    def _consulta_precos(self):
        from opensac_terminal.telas.consulta_precos import JanelaConsultaPrecos
        JanelaConsultaPrecos(self.app)

    def _relatorios(self):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        JanelaRelatorios(self.app)

    def consulta_produto(self, tipo: str) -> bool:
        """Consultas do produto na tela (a alteração manual sem produto lista a de todos)."""
        from opensac_terminal.telas.consultas_produto import JanelaConsultaProduto
        produto = self.registros[self.pos] if self.registros and not self.novo_ativo else None
        if produto is None and tipo != "manual":
            messagebox.showinfo(self.title(), "Escolha um produto primeiro (Ctrl+L localiza).", parent=self)
            return False
        JanelaConsultaProduto(self.app, tipo, produto)
        return True

    def sugestao_compra(self, escolha: dict | None = None):
        from opensac_terminal.telas.consultas_produto import sugestao_compra
        return sugestao_compra(self, self.app, escolha)

    def relatorio_produtos(self, nome: str, extra: dict | None = None) -> bool:
        from opensac_terminal.telas.consultas_produto import abrir_relatorio
        return abrir_relatorio(self, self.app, nome, extra)

    def alterar_em_lote(self, acao: str, confirmar=None) -> int | None:
        """Opções > Alterar comissão / Alterar preços de vários produtos; recarrega a lista depois."""
        from opensac_terminal.telas.consultas_produto import DialogoLote
        if not self.sair_da_edicao():
            return None
        dialogo = DialogoLote(self, self.app, acao)
        if confirmar is not None:  # testes: preenchem o diálogo e confirmam sem esperar
            return confirmar(dialogo)
        n = dialogo.esperar()
        if n is not None:
            self.carregar()
            messagebox.showinfo("Produtos", f"{n} produto(s) alterado(s).", parent=self)
        return n

    def dados_do_ramo(self) -> bool:
        """Tamanho, cor, validade… do produto da tela. Cadastro aberto é salvo antes."""
        from opensac_terminal.telas.ramo import editar_campos
        if (self.novo_ativo and not self.salvar()) or not self.registros:
            return False
        r = self.registros[self.pos]
        if not editar_campos(self, self.app, self.ramo, "produto", r["id"], r["descricao"], bool(r.get("servico"))):
            return False
        self.carregar()
        self.ir_para_id(r["id"], "id")
        if hasattr(self.app, "cadastros_mudaram"):
            self.app.cadastros_mudaram()
        return True

    def vincular_vendedor(self):
        """Ferramentas > Produtos vinculados ao vendedor."""
        from opensac_terminal.telas.vinculos_produto import JanelaProdutosVendedor
        return JanelaProdutosVendedor(self.app) if self.sair_da_edicao() else None

    def zerar_estoque(self, confirmar=None) -> int | None:
        """Opções > Zerar estoque de um fabricante e/ou grupo (ou de todos)."""
        from opensac_terminal.telas.consultas_produto import DialogoZerarEstoque
        if not self.sair_da_edicao():
            return None
        dialogo = DialogoZerarEstoque(self, self.app)
        if confirmar is not None:  # testes: preenchem o diálogo e confirmam sem esperar
            return confirmar(dialogo)
        n = dialogo.esperar()
        if n is not None:
            self.carregar()
            messagebox.showinfo("Zerar estoque", f"{n} produto(s) com o estoque zerado.", parent=self)
        return n

    def criar_codigos_barras(self) -> int | None:
        """Opções > Criar códigos de barras: para todos os produtos que estão sem (código interno, começa com 2)."""
        if not self.sair_da_edicao() or not messagebox.askyesno(
                "Criar códigos de barras", "Criar um código de barras para todos os produtos que estão sem?\n\nÉ um código interno "
                "da loja (começa com 2), para imprimir em etiqueta. Quem já tem código não muda.", parent=self):
            return None
        try:
            n = self.app.api.criar_codigos_barras()
        except ErroApi as e:
            messagebox.showerror("Criar códigos de barras", str(e), parent=self)
            return None
        self.carregar()
        messagebox.showinfo("Criar códigos de barras", f"{n} produto(s) receberam código." if n else "Nenhum produto sem código de barras.",
                            parent=self)
        return n

    def desativar_produtos(self):
        from opensac_terminal.telas.consultas_produto import JanelaDesativarProdutos
        return JanelaDesativarProdutos(self.app, self.carregar) if self.sair_da_edicao() else None

    def _abrir_procura(self, funcao):
        """“…”: se não está editando, começa a alterar (ou cadastrar) antes, para o valor escolhido poder entrar."""
        if not self.novo_ativo:
            (self.alterar if self.registros else self.novo)()
        if self.novo_ativo:
            funcao()

    def procurar_classificacao(self, tipo: str):
        """“…” de Fabricante e Grupo: abre o cadastro para escolher (e cadastrar um novo, se faltar)."""
        from opensac_terminal.telas.classificacoes import JanelaClassificacoes
        return JanelaClassificacoes(self.app, tipo, escolher=self.vars[tipo].set)

    def procurar_st(self):
        """“…” da ST: lista das situações tributárias (CST do regime normal e CSOSN do Simples Nacional)."""
        jan = tk.Toplevel(self)
        jan.title("Situação tributária (ST)")
        jan.transient(self)
        jan.geometry("560x420")
        lista = tk.Listbox(jan, font=(self.app.familia, 11), activestyle="dotbox")
        lista.pack(fill="both", expand=True, padx=10, pady=10)
        for codigo, texto in SITUACOES_TRIBUTARIAS:
            lista.insert("end", f"{codigo}  {texto}")
        atual = self.vars["situacao_tributaria"].get().strip()
        i = next((n for n, (c, _t) in enumerate(SITUACOES_TRIBUTARIAS) if c == atual), 0)
        lista.selection_set(i); lista.see(i); lista.activate(i)

        def usar(_e=None):
            sel = lista.curselection()
            if sel:
                self.vars["situacao_tributaria"].set(SITUACOES_TRIBUTARIAS[sel[0]][0])
            jan.destroy()
        lista.bind("<Double-1>", usar)
        lista.bind("<Return>", usar)
        jan.bind("<Escape>", lambda _e: jan.destroy())
        lista.focus_set()
        return jan

    def procurar_ncm(self) -> None:
        """"…" do campo NCM: abre o cadastro de NCM para escolher (duplo clique ou Enter)."""
        from opensac_terminal.telas.classificacoes import JanelaCodigos
        JanelaCodigos(self.app, "ncm", escolher=self.vars["ncm"].set)

    def _montar_menu(self):
        """Menu da janela como no original: Registro, Ferramentas, Opções, Consultas, Relatórios."""
        barra = tk.Menu(self)
        reg = tk.Menu(barra, tearoff=0)
        for item in (("Novo", self.novo, "Ctrl+Insert"), ("Alterar", self.alterar, "Ctrl+Enter"),
                                   ("Excluir", self.excluir, "Ctrl+Del"), ("Salvar", self.salvar, "Ctrl+S"),
                                   ("Cancelar", self.cancelar, "Ctrl+Backspace"), None,
                                   ("Primeiro", self.primeiro, "Ctrl+Home"), ("Anterior", self.anterior, "Ctrl+PgUp"),
                                   ("Próximo", self.proximo, "Ctrl+PgDn"), ("Último", self.ultimo, "Ctrl+End"), None,
                                   ("Atualizar", self.atualizar, "")):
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
        if self.chave == "produtos":
            for rotulo, coluna in (("Filtrar por fabricante…", "fabricante"), ("Filtrar por grupo…", "grupo")):
                fer.add_command(label=rotulo, command=lambda r=rotulo, c=coluna: self.filtrar_por(r, c))
        fer.add_command(label="Ordenar…", command=self.ordenar_registros)
        fer.add_command(label="Mostrar todos (tirar o filtro)", command=self.mostrar_todos_registros)
        if getattr(self.app, "papel", "") == "admin":
            fer.add_command(label="Filtro SQL… (administrador)", command=self.filtro_sql)
        fer.add_separator()
        fer.add_command(label="Assistente de relatórios…", command=self.assistente_relatorios, accelerator="Ctrl+P")
        fer.add_command(label="Exportar dados…", command=self.exportar_dados)
        fer.add_command(label="Importar dados (arquivo padrão)…", command=self.importar_dados)
        if self.chave == "produtos":
            fer.add_command(label="Importar de arquivo texto (planilha)…", command=self.importar_texto)
        fer.add_separator()
        if self.chave == "produtos":
            fer.add_command(label="Alterar estoque…", command=self.alterar_estoque, accelerator="F5")
            fer.add_command(label="Entrada de estoque…", command=self.entrada_estoque)
            fer.add_command(label="Calcular preço pela margem…", command=self.calcular_margem)
            fer.add_command(label="Sugerir código", command=self.sugerir_codigo)
            fer.add_command(label="Clonar produto", command=self.clonar, accelerator="Shift+Ctrl+Insert")
            fer.add_separator()
            fer.add_command(label="Produtos vinculados ao vendedor…", command=self.vincular_vendedor)
        else:
            fer.add_command(label="Atualizar lista", command=self.carregar)
        barra.add_cascade(label="Ferramentas", menu=fer)
        opc = tk.Menu(barra, tearoff=0)
        if self.chave == "produtos":
            opc.add_command(label="Alterar estoque…", command=self.alterar_estoque, accelerator="F5")
            opc.add_command(label="Zerar estoque…", command=self.zerar_estoque)
            opc.add_command(label="Criar códigos de barras (GTIN)…", command=self.criar_codigos_barras)
            opc.add_command(label="Assistente para desativar produtos…", command=self.desativar_produtos)
            opc.add_command(label="Alterar margem…", command=lambda: self.alterar_em_lote("margem"))
            opc.add_command(label="Alterar comissão…", command=lambda: self.alterar_em_lote("comissao"))
            opc.add_command(label="Alterar preços…", command=lambda: self.alterar_em_lote("precos"))
            opc.add_separator()
        opc.add_command(label="Mostrar todos", command=lambda: self.var_busca.set(""))
        opc.add_command(label="Ajuda desta tela", command=lambda: abrir_ajuda(self, topico=self.AJUDA))
        barra.add_cascade(label="Opções", menu=opc)
        cons = tk.Menu(barra, tearoff=0)
        if self.chave == "produtos":
            cons.add_command(label="Consulta de preços", command=self._consulta_precos)
            cons.add_separator()
            cons.add_command(label="Últimas vendas", command=lambda: self.consulta_produto("vendas"), accelerator="F6")
            cons.add_command(label="Últimas compras", command=lambda: self.consulta_produto("compras"), accelerator="F7")
            cons.add_command(label="Movimentação de estoque", command=lambda: self.consulta_produto("movimentacao"))
            cons.add_command(label="Alteração manual de estoque", command=lambda: self.consulta_produto("manual"))
            cons.add_command(label="Sugestão de compra", command=self.sugestao_compra)
        else:
            cons.add_command(label="Ajuda desta tela", command=lambda: abrir_ajuda(self, topico=self.AJUDA))
        barra.add_cascade(label="Consultas", menu=cons)
        rel = tk.Menu(barra, tearoff=0)
        rel.add_command(label="Relatórios…", command=self._relatorios)
        if self.chave == "produtos":
            from opensac_terminal.telas.consultas_produto import RELATORIOS
            rel.add_separator()
            for nome, titulo in RELATORIOS.items():
                rel.add_command(label=titulo + "…", command=lambda n=nome: self.relatorio_produtos(n))
        barra.add_cascade(label="Relatórios", menu=rel)
        self.config(menu=barra)

    # --- layout do cadastro original (rótulo em cima, campos em linhas, quadros)
    def _montar_layout(self, mestre, linhas):
        for itens in linhas:
            linha = ttk.Frame(mestre)
            linha.pack(fill="x", pady=2)
            for col, item in enumerate(itens):
                if item[0].startswith("#"):
                    quadro = ttk.LabelFrame(linha, text=item[0][1:], padding=6)
                    quadro.grid(row=0, column=col, sticky="nsew", padx=3)
                    linha.columnconfigure(col, weight=item[2], uniform="")
                    self._montar_layout(quadro, item[1])
                else:
                    linha.columnconfigure(col, weight=item[1])
                    self._campo_com_rotulo(linha, col, item[0])

    def _campo_com_rotulo(self, linha, col, chave_c):
        campo = next(c for c in self.campos if c[0] == chave_c)
        _k, rotulo, _l, _aba, tipo = campo
        celula = ttk.Frame(linha)
        celula.grid(row=0, column=col, sticky="nsew", padx=3)
        ttk.Label(celula, text=rotulo, style="Suave.TLabel").pack(anchor="w")
        if tipo == "x":
            ent = tk.Text(celula, height=12, wrap="word", font=("TkDefaultFont", 10))
            ent.pack(fill="both", expand=True)
            self.textos[chave_c] = ent
        elif tipo in ("b", "f") or chave_c in OPCOES:
            ent = ttk.Combobox(celula, textvariable=self.vars[chave_c], state="readonly",
                               values=self._opcoes_fornecedor() if tipo == "f" else OPCOES.get(chave_c, ("Sim", "Não")))
            ent.pack(fill="x")
        elif chave_c == "unidade" and self.chave == "produtos":
            ent = self._combo_unidade(celula)
            ent.pack(fill="x")
        else:
            ent = ttk.Entry(celula, textvariable=self.vars[chave_c], justify="right" if tipo in ("n", "e", "i", "m") and chave_c != "codigo" else "left")
            procurar = {"ncm": self.procurar_ncm, "fabricante": lambda: self.procurar_classificacao("fabricante"),
                        "grupo": lambda: self.procurar_classificacao("grupo"), "situacao_tributaria": self.procurar_st,
                        "preco": self.calcular_margem}.get(chave_c) if self.chave == "produtos" else None
            if procurar:  # "…" como no original: abre a lista do cadastro (Alt+↓ e F4 também)
                ttk.Button(celula, text="…", width=2, style="Mini.TButton", takefocus=0,
                           command=lambda f=procurar: self._abrir_procura(f)).pack(side="right")
                for tecla in ("<F4>", "<Alt-Down>"):
                    ent.bind(tecla, lambda _e, f=procurar: (self._abrir_procura(f), "break")[1])
                ent.pack(side="left", fill="x", expand=True)
            else:
                ent.pack(fill="x")
        self.entradas[chave_c] = ent
        if chave_c in AUTOAJUSTE and isinstance(ent, ttk.Entry) and not isinstance(ent, ttk.Combobox):
            autoajustar(ent, AUTOAJUSTE[chave_c])
        if chave_c == "estoque" and self.chave == "produtos":
            self._botoes_estoque(celula)
        if chave_c == "codigo":
            ent.bind("<FocusOut>", lambda _e: self.conferir_codigo())
        if chave_c == "preco":
            ent.bind("<FocusOut>", lambda _e: self._recalcular_markup())
        if chave_c == "custo":
            ent.bind("<FocusOut>", lambda _e: self._custo_mudou())
        if chave_c == "markup":
            ent.bind("<FocusOut>", lambda _e: self._preco_pelo_markup())

    def _montar_abas_com_layout(self, app):
        for aba in self.espec["ordem_abas"]:
            quadro = ttk.Frame(self.abas, padding=12)
            self.abas.add(quadro, text=aba)
            if aba in self.layout:
                self._montar_layout(quadro, self.layout[aba])
                for linhas in self.layout[aba]:
                    for item in linhas:
                        for k in ([item[0]] if not item[0].startswith("#") else [i[0] for r in item[1] for i in r]):
                            self.aba_do_campo[k] = quadro
            elif aba == "Tabelas de preços":
                self.grade_tabelas = montar_grade(quadro, [
                    ("nome", "Nome", 260, "w", True), ("desconto", "Desconto", 100, "e", False),
                    ("acrescimo", "Acréscimo", 100, "e", False), ("preco_tabela", "Preço tabela", 120, "e", False),
                    ("preco_promocao", "Preço promoção", 130, "e", False)])
                self.grade_tabelas.pack(fill="both", expand=True)
            elif aba == "Promoção":
                self._montar_abas_em_grade_unica(quadro, "Promoção")
            elif aba == "Embalagens":
                self.abas.forget(quadro)
                self.painel_embalagens = PainelEmbalagens(self.abas, app)
                self.abas.add(self.painel_embalagens, text="Embalagens")

    def _montar_abas_em_grade_unica(self, card, aba):
        campos = [c for c in self.campos if c[3] == aba]
        for n, (chave_c, rotulo, largura, _a, tipo) in enumerate(campos):
            ttk.Label(card, text=rotulo, style="CardSuave.TLabel").grid(row=n, column=0, sticky="e", padx=(0, 10), pady=4)
            ent = ttk.Entry(card, textvariable=self.vars[chave_c], width=min(largura, 34))
            ent.grid(row=n, column=1, sticky="w", pady=4)
            self.entradas[chave_c] = ent
            self.aba_do_campo[chave_c] = card

    def _recalcular_markup(self):
        try:
            custo, preco = para_numero(self.vars["custo"].get() or "0"), para_numero(self.vars["preco"].get() or "0")
        except ValueError:
            return
        self._custo_lido = custo
        if custo > 0 and preco > 0:
            self.vars["markup"].set(f"{(preco / custo - 1) * 100:.2f}".replace(".", ",") if self._markup_percentual()
                                    else f"{preco / custo:.4f}".replace(".", ","))

    def _markup_percentual(self) -> bool:
        """Configurações gerais > Produtos > Tipo de markup (de fábrica multiplicador, como no original)."""
        return (getattr(self.app, "prefs", None) or {}).get("markup_tipo") == "percentual"

    def _custo_mudou(self, perguntar=None) -> None:
        """Custo alterado num produto que já tem preço: recalcula o preço ou o markup, conforme Configurações gerais >
        Produtos > “Ao mudar o custo no produto” (de fábrica pergunta, como no original)."""
        try:
            custo, preco = para_numero(self.vars["custo"].get() or "0"), para_numero(self.vars["preco"].get() or "0")
            markup = para_numero(self.vars["markup"].get() or "0")
        except ValueError:
            return
        if self.novo_ativo and custo > 0 and preco > 0 and markup and custo != getattr(self, "_custo_lido", custo):
            self._custo_lido = custo  # a pergunta tira o foco do campo: não pergunta duas vezes
            modo = (getattr(self.app, "prefs", None) or {}).get("markup_ao_mudar_custo", "perguntar")
            if modo == "preco" or (modo == "perguntar" and (perguntar or messagebox.askyesno)(
                    "Preço de custo", "Atualizar o preço de venda?", parent=self)):
                self._preco_pelo_markup()
        self._recalcular_markup()

    def _preco_pelo_markup(self):
        try:
            custo, markup = para_numero(self.vars["custo"].get() or "0"), para_numero(self.vars["markup"].get() or "0")
        except ValueError:
            return
        if custo > 0:
            preco = custo * (1 + markup / 100) if self._markup_percentual() else custo * markup
            if preco > 0:
                self.vars["preco"].set(f"{arredondar(preco, CASAS['preco']):.{CASAS['preco']}f}".replace(".", ","))

    def _preencher_detalhe(self, atual: dict):
        """Última compra e tabelas de preços do produto na tela (vêm do servidor sob demanda)."""
        det = {"ultima_compra": None, "tabelas": []}
        if atual.get("id"):
            try:
                det = self.app.api.detalhe_produto(atual["id"])
            except ErroApi:
                pass  # sem detalhe a ficha continua utilizável
        c = det["ultima_compra"] or {}
        self.vars["ult_data"].set(_data_tela(c.get("data", "")))
        self.vars["ult_qtd"].set(f"{num_txt(c['quantidade'])}".replace(".", ",") if c else "")
        self.vars["ult_preco"].set(f"{c['custo_unitario']:.2f}".replace(".", ",") if c else "")
        self.grade_tabelas.delete(*self.grade_tabelas.get_children())
        for t in det["tabelas"]:
            self.grade_tabelas.insert("", "end", values=(t["nome"], f"{t['desconto']:.2f}".replace(".", ","),
                                                         f"{t['acrescimo']:.2f}".replace(".", ","),
                                                         f"{t['preco_tabela']:.2f}".replace(".", ","),
                                                         f"{t['preco_promocao']:.2f}".replace(".", ",")))

    # --- dados e navegação
    def carregar(self):
        try:
            self.todos = self.app.api.listar(self.chave)
        except ErroApi as e:
            self.rotulo_pos.config(text=str(e))
            return
        self.novo_ativo, self.edit_id = False, None
        self.filtrar()

    def filtrar(self):
        termo = self.var_busca.get().strip() if hasattr(self, "var_busca") else ""
        operador = self.var_operador.get() if termo else OPERADOR_PADRAO
        campo = next((c[0] for c in self.campos if c[1] == self.var_campo.get()), None) if termo else None
        self.registros = [r for r in self.todos if not termo or (
            corresponde(r.get(campo), termo, operador) if campo else any(corresponde(v, termo, operador) for v in r.values()))]
        from opensac_terminal.filtro_lista import aplicar_em_registros
        self.registros = aplicar_em_registros(self.registros, self.filtro_registros, self.ordem_registros)
        if self.ids_sql is not None:
            self.registros = [r for r in self.registros if r["id"] in self.ids_sql]
        self.pos = min(self.pos, max(len(self.registros) - 1, 0))
        self.mostrar()

    def localizar(self):
        """Abre a janela Localizar com todos os registros; o escolhido vira o registro da tela."""
        if not self.sair_da_edicao():
            return None
        from opensac_terminal.telas.localizar import JanelaLocalizarRegistro
        campos = [(c[0], c[1]) for c in self.campos if c[4] != "i" or c[0] == "id"]
        principal = next((c for c in campos if c[0] in ("descricao", "nome")), campos[0])
        campos.remove(principal)
        campos.insert(0, principal)
        codigo = next((c for c in self.campos if c[0] == "codigo"), None) or next(c for c in self.campos if c[0] == "id")
        colunas = [(codigo[0], codigo[1], 90), (principal[0], principal[1], 320)]
        colunas += [(c[0], c[1], 110) for c in self.campos[:8] if c[0] not in (codigo[0], principal[0], "id") and c[4] != "i"][:3]
        return JanelaLocalizarRegistro(self.app, f"Localizar · {self.espec['titulo']}", self.todos, campos, colunas,
                                       lambda r: self.ir_para_id(r["id"]))

    # ---------- Filtrar / Ordenar (manual: Menu Ferramentas) sobre os registros da tela ----------
    def _conjunto(self):
        from opensac_terminal.telas.ferramentas_lista import ConjuntoRegistros
        return ConjuntoRegistros(self, [(c[0], c[1]) for c in self.campos if c[4] != "m"])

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
        return DialogoFiltroSql(self, self.chave)

    # ---------- exportar / importar (manual: Exportar dados) ----------
    def _campos_gravaveis(self) -> list[str]:
        return [c[0] for c in self.campos if c[4] not in ("i", "m")]

    def exportar_dados(self, resultado=None, caminho: str | None = None) -> int | None:
        """Exporta a lista atual: arquivo texto com os campos marcados ou arquivo padrão (para outro computador)."""
        from tkinter import filedialog

        from opensac_terminal import exportacao
        from opensac_terminal.telas import exportar
        campos = [(c[0], c[1]) for c in self.campos if c[4] != "m"]
        resultado = resultado or exportar.perguntar(self, self.espec["titulo"], campos, quantos=len(self.registros))
        if not resultado:
            return None
        tipo, escolhidos = resultado
        padrao = tipo == exportar.PADRAO
        caminho = caminho or filedialog.asksaveasfilename(
            parent=self, title="Exportar dados", initialfile=f"{self.chave}.{'opensac' if padrao else 'txt'}",
            defaultextension=".opensac" if padrao else ".txt",
            filetypes=[("Arquivo padrão do OpenSAC", "*.opensac")] if padrao else [("Arquivo texto", "*.txt *.csv")])
        if not caminho:
            return None
        try:
            if padrao:
                gravaveis = self._campos_gravaveis()
                n = exportacao.gravar_padrao(caminho, self.chave, [{k: r.get(k) for k in gravaveis} for r in self.registros])
            else:
                n = exportacao.gravar_texto(caminho, self.registros, escolhidos)
        except OSError as e:
            messagebox.showerror("Exportar dados", f"Não foi possível gravar o arquivo: {e}", parent=self)
            return None
        self.rotulo_pos.config(text=f"{n} registro(s) exportado(s) para {caminho}")
        return n

    def importar_texto(self):
        from opensac_terminal.telas.importar_texto import JanelaImportarTexto
        return JanelaImportarTexto(self, "produtos")

    def importar_dados(self, caminho: str | None = None) -> tuple[int, int, list[str]] | None:
        """Importa um arquivo padrão: cria só os que ainda não existem aqui (não altera os existentes), como no original."""
        from tkinter import filedialog

        from opensac_terminal import exportacao
        caminho = caminho or filedialog.askopenfilename(parent=self, title="Importar dados",
                                                        filetypes=[("Arquivo padrão do OpenSAC", "*.opensac"), ("Todos", "*.*")])
        if not caminho:
            return None
        try:
            registros = exportacao.ler_padrao(caminho, self.chave)
        except exportacao.ArquivoInvalido as e:
            messagebox.showerror("Importar dados", str(e), parent=self)
            return None
        chave_unica = next((k for k in ("codigo", "descricao", "nome") if any(c[0] == k for c in self.campos)), "id")
        novos, repetidos = exportacao.separar_novos(registros, self.todos, (chave_unica,))
        gravaveis, criados, erros = self._campos_gravaveis(), 0, []
        for r in novos:
            try:
                self.app.api.criar(self.chave, {k: r[k] for k in gravaveis if k in r and r[k] is not None})
                criados += 1
            except ErroApi as e:
                erros.append(f"{r.get(chave_unica)}: {e}")
        self.carregar()
        texto = f"{criados} importado(s); {repetidos} já existia(m) e não foram alterados"
        if erros:
            texto += f"; {len(erros)} com erro:\n" + "\n".join(erros[:10])
        messagebox.showinfo("Importar dados", texto, parent=self)
        return criados, repetidos, erros

    def _editavel(self, chave_c: str, tipo: str) -> bool:
        """Id nunca muda; estoque só no cadastro novo (depois, use F5)."""
        return self.novo_ativo and tipo != "i" and not (tipo == "e" and self.edit_id is not None)

    def mostrar(self):
        criando = self.novo_ativo and self.edit_id is None
        atual = self.registros[self.pos] if self.registros and not criando else {}
        for chave_c, _r, _l, _aba, tipo in self.campos:
            self.vars[chave_c].set("" if criando else self._formatar(chave_c, atual.get(chave_c, "")))
            ent = self.entradas.get(chave_c)
            if ent is None:
                continue  # campo guardado mas sem lugar nesta tela
            if tipo == "x":
                ent.config(state="normal")
                ent.delete("1.0", "end")
                ent.insert("1.0", "" if criando else str(atual.get(chave_c) or ""))
                ent.config(state="normal" if self._editavel(chave_c, tipo) else "disabled")
                continue
            if chave_c == "unidade" and isinstance(ent, ttk.Combobox):
                self._valores_unidade(ent, atual.get("unidade"))
                livre = not self._unidade_da_lista()
                ent.state((["!disabled", "!readonly"] if livre else ["!disabled", "readonly"]) if self._editavel(chave_c, tipo)
                          else ["disabled"])
            elif tipo in ("b", "f") or chave_c in OPCOES:
                ent.state(["!disabled", "readonly"] if self._editavel(chave_c, tipo) else ["disabled"])
            else:
                ent.state(["!disabled", "!readonly"] if self._editavel(chave_c, tipo) else ["readonly"])
                # só vendo, o Tab também anda nos campos (e digitar já altera); os que nunca mudam são pulados
                ent.configure(takefocus=int(self._editavel(chave_c, tipo) or (not self.novo_ativo and tipo not in ("i", "e"))))
        if criando and "ativo" in self.vars:
            self.vars["ativo"].set("Sim")
        if criando and self.chave == "produtos" and "unidade" in self.vars:
            self.vars["unidade"].set("UN")
        if criando and self.chave == "produtos":  # Configurações locais > Produtos: valores padrão do produto novo
            from opensac_terminal.opcoes_locais import opcao
            for chave_c, opc in (("situacao_tributaria", "prod_padrao_st"), ("icms", "prod_padrao_icms"),
                                 ("comissao", "prod_padrao_comissao")):
                if chave_c in self.vars and (opcao(opc) or "").strip():
                    self.vars[chave_c].set(opcao(opc).strip())
            if "comissao" in self.vars and not self.vars["comissao"].get().strip():
                self.vars["comissao"].set("0,00")  # quase ninguém usa comissão: já vem zero (muda se quiser)
        if self.chave == "produtos" and "tipo" in self.vars and not self.vars["tipo"].get() and (criando or not atual.get("servico")):
            self.vars["tipo"].set("PRODUTO COMUM")  # como no original
        if self.layout:
            if not self.novo_ativo:  # só vendo: 1.963.692,8, como no original (editando fica sem os pontos)
                self.vars["estoque"].set(milhar(atual.get("estoque") or 0) if atual else "")
            self.vars["disponivel"].set(self.vars["estoque"].get())
            self._recalcular_markup()
            self._preencher_detalhe({} if criando else atual)
        if hasattr(self, "painel_embalagens"):
            self.painel_embalagens.carregar(None if criando else atual)
            self.painel_embalagens.habilitar(self.novo_ativo)
        if getattr(self, "dica_estoque", None) is not None:
            self.dica_estoque.config(text="Digite o estoque que já tem." if criando else
                                     "Muda sozinho com compras e vendas. Para corrigir: F5.")
        total = len(self.registros)
        if self.edit_id is not None:
            self.rotulo_pos.config(text="Alterando: mude o que precisa e clique em Salvar (Ctrl+S) ou Cancelar.")
        elif criando:
            self.rotulo_pos.config(text="Novo registro: preencha os campos e clique em Salvar.")
        else:
            filtro = (f"  ·  com filtro personalizado ({total} de {len(self.todos)}; Ferramentas > Mostrar todos)"
                      if self.filtro_registros or self.ids_sql is not None else "")
            self.rotulo_pos.config(text=f"Registro {self.pos + 1 if total else 0} de {total}{filtro}")
        for nome in ("salvar", "cancelar"):
            self.botoes[nome].state(["!disabled"] if self.novo_ativo else ["disabled"])
        for nome in ("novo", "alterar", "excluir", "atualizar"):
            self.botoes[nome].state(["disabled"] if self.novo_ativo else ["!disabled"])

    @staticmethod
    def _formatar(chave, valor):
        if valor is None:
            return ""
        if chave in DATAS_TELA:
            return _data_tela(valor)
        if chave == "custo" and valor != "":
            return brl_custo(valor)[3:].replace(".", "")
        if chave in ("preco", "preco_promocao") and valor != "":
            return f"{valor:.{CASAS['preco']}f}".replace(".", ",")
        if chave in ("limite_credito", "renda_mensal") and valor != "":
            return f"{valor:.2f}".replace(".", ",")
        if chave in ("estoque", "estoque_minimo", "comissao", "icms", "peso_liquido", "peso_bruto", "qtd_tributavel",
                     "valor_pauta") and valor != "":
            return f"{num_txt(valor)}".replace(".", ",")
        if chave in ("ativo", "aviso_reposicao"):
            return "Sim" if valor in (1, True, "1", "Sim") else "Não"
        if chave == "fornecedor_id":
            return FORNECEDORES_NOMES.get(int(valor), str(valor)) if str(valor).isdigit() else ""
        return str(valor)

    def _opcoes_fornecedor(self) -> list[str]:
        """Fornecedores para o produto: "código · nome" (o primeiro, vazio, é nenhum)."""
        if not FORNECEDORES_NOMES:
            try:
                for f in self.app.api.fornecedores():
                    FORNECEDORES_NOMES[int(f["id"])] = f"{f['id']} · {f['nome']}"
            except ErroApi:
                pass
        return [""] + sorted(FORNECEDORES_NOMES.values(), key=lambda t: t.partition(" · ")[2].lower())

    def _ir(self, pos) -> bool:
        if self.registros and self.sair_da_edicao():
            self.pos = max(0, min(pos, len(self.registros) - 1))
            self.mostrar()
            return True
        return False

    def _vizinho(self, passo: int):
        """Do produto novo em branco, a seta volta para o registro que estava na tela (não pula nenhum)."""
        self._ir(self.pos if self.novo_ativo and self.edit_id is None else self.pos + passo)

    def ir_para_id(self, registro_id, campo: str = "id") -> bool:
        """Abre direto num registro (ex.: duplo clique num item da venda abre a ficha daquele produto)."""
        if self.var_busca.get() if hasattr(self, "var_busca") else False:
            self.var_busca.set("")
        i = next((n for n, r in enumerate(self.registros) if str(r.get(campo)) == str(registro_id)), None)
        if i is None and (self.filtro_registros or self.ids_sql is not None):  # escondido por filtro: tira e procura de novo
            self.filtro_registros, self.ids_sql, self.expressao_sql = None, None, ""
            self.filtrar()
            i = next((n for n, r in enumerate(self.registros) if str(r.get(campo)) == str(registro_id)), None)
        if i is None:
            return False
        return self._ir(i)

    def primeiro(self): self._ir(0)
    def anterior(self): self._vizinho(-1)
    def proximo(self): self._vizinho(1)
    def ultimo(self): self._ir(len(self.registros) - 1)

    # como no original: produto não salva com estes campos em branco (Configurações gerais > Produtos desliga)
    OBRIGATORIOS_PRODUTO = (("comissao", "Comissão"), ("fabricante", "Fabricante"), ("grupo", "Grupo"))

    def _obrigatorios_ok(self) -> bool:
        if self.chave != "produtos" or str(getattr(self.app, "prefs", {}).get("produto_obrigatorios", "1")) == "0":
            return True
        for campo, rotulo in self.OBRIGATORIOS_PRODUTO:
            if campo in self.vars and campo in self.entradas and not self.vars[campo].get().strip():
                messagebox.showerror("Erro", f"O campo '{rotulo}' não pode ficar em branco.", parent=self)
                quadro = self.aba_do_campo.get(campo) or getattr(self.entradas[campo].master, "master", None)
                if quadro in self.abas.tabs() or str(quadro) in self.abas.tabs():
                    self.abas.select(quadro)
                self.entradas[campo].focus_set()
                return False
        return True

    def _foco_inicial(self):
        for chave_c, _r, _l, _aba, tipo in self.campos:
            if self._editavel(chave_c, tipo) and chave_c in self.entradas:
                quadro = self.aba_do_campo.get(chave_c) or getattr(self.entradas[chave_c].master, "master", None)
                if quadro in self.abas.tabs() or str(quadro) in self.abas.tabs():
                    self.abas.select(quadro)
                self.entradas[chave_c].focus_set()
                break

    def novo(self):
        if self.novo_ativo and self.edit_id is None and not self.sair_da_edicao():
            return  # já tinha um novo com dados digitados
        self.novo_ativo, self.edit_id = True, None
        self.mostrar()
        self._marcar_retrato()
        self._foco_inicial()

    def alterar(self):
        """Ctrl+Enter: libera o registro da tela para edição."""
        if not self.registros or self.novo_ativo:
            return
        self.novo_ativo, self.edit_id = True, self.registros[self.pos]["id"]
        self._aberto = dict(self.registros[self.pos])
        self.mostrar()
        self._marcar_retrato()
        self._foco_inicial()

    def excluir(self) -> bool:
        """Ctrl+Del: exclui o registro da tela. Com movimentação, o sistema recusa e manda inativar."""
        if not self.registros or self.novo_ativo:
            return False
        reg = self.registros[self.pos]
        nome = reg.get("nome") or reg.get("descricao")
        if not messagebox.askyesno("Excluir", f"Excluir {self.espec['rotulo']} {reg['id']} ({nome})?\nNão dá para desfazer."):
            return False
        try:
            self.app.api.excluir(self.chave, reg["id"])
        except ErroApi as e:
            messagebox.showerror("Excluir", str(e))
            return False
        self.carregar()
        return True

    def cancelar(self):
        self.novo_ativo, self.edit_id = False, None
        self.mostrar()

    def clonar(self):
        """Novo produto com os dados do atual, menos código, código de barras, referência e estoque (únicos)."""
        if self.chave != "produtos" or not self.registros or self.novo_ativo:
            return
        base = dict(self.registros[self.pos])
        self.novo()
        for campo in ("descricao", "unidade", "fabricante", "grupo", "ncm", "preco", "custo", "estoque_minimo", "localizacao"):
            if campo in self.vars and base.get(campo) not in (None, ""):
                self.vars[campo].set(self._formatar(campo, base[campo]))
        self.vars["estoque"].set("0")
        self.entradas["codigo"].focus_set()
        self.rotulo_pos.config(text="Clone: dê um código novo (ou deixe vazio para gerar) e salve.")

    # --- unidade do produto: escolhida da lista (Configurações gerais > Vendas), “Outra…” cadastra uma nova
    def _unidade_da_lista(self) -> bool:
        return str(getattr(self.app, "prefs", {}).get("produto_unidade_da_lista", "1")) != "0"

    def _lista_unidades(self) -> list[str]:
        texto = getattr(self.app, "prefs", {}).get("lista_unidades") or "UN,PC,CX,FD,PCT,DZ,KG,G,L,ML,M"
        return [u.strip().upper() for u in texto.split(",") if u.strip()]

    def _valores_unidade(self, combo, atual=None):
        lista = self._lista_unidades()
        if atual and atual.upper() not in lista:
            lista.append(atual.upper())  # veio do original com outra unidade: continua aparecendo
        combo.config(values=lista + [OUTRA_UNIDADE])

    def _combo_unidade(self, celula, width=None):
        combo = ttk.Combobox(celula, textvariable=self.vars["unidade"], state="readonly", **({"width": width} if width else {}))
        self._valores_unidade(combo)
        combo.bind("<<ComboboxSelected>>", lambda _e: self.outra_unidade() if self.vars["unidade"].get() == OUTRA_UNIDADE else None)
        combo.bind("<FocusOut>", lambda _e: self.vars["unidade"].set(self.vars["unidade"].get().strip().upper()[:6]), add="+")
        return combo

    def outra_unidade(self, sigla: str | None = None) -> bool:
        """“Outra…”: cadastra uma unidade nova (sigla com letra, até 6) e já escolhe ela."""
        anterior = next((u for u in self._lista_unidades()), "UN")
        if sigla is None:
            sigla = simpledialog.askstring("Nova unidade", "Sigla da unidade nova (ex.: CX, FD, M2).\n"
                                           "Comece com letra; até 6 letras/números.", parent=self)
        if not sigla:
            self.vars["unidade"].set(anterior)
            return False
        try:
            lista = self.app.api.nova_unidade(sigla)
        except ErroApi as e:
            messagebox.showinfo("Nova unidade", str(e), parent=self)
            self.vars["unidade"].set(anterior)
            return False
        self.app.prefs = {**getattr(self.app, "prefs", {}), "lista_unidades": ",".join(lista)}
        self._valores_unidade(self.entradas["unidade"])
        self.vars["unidade"].set(sigla.strip().upper())
        return True

    def _botoes_estoque(self, celula):
        """Estoque: depois de salvo só muda por compra/venda ou pela correção (F5), como no original — fica escrito ali."""
        linha = ttk.Frame(celula)
        linha.pack(fill="x", pady=(2, 0))
        ttk.Button(linha, text="Entrada…", style="Barra.TButton", command=self.entrada_estoque, takefocus=0).pack(side="left")
        ttk.Button(linha, text="Corrigir (F5)", style="Barra.TButton", command=self.alterar_estoque, takefocus=0).pack(side="left", padx=4)
        self.dica_estoque = ttk.Label(celula, text="", style="Suave.TLabel", wraplength=200, justify="left")
        self.dica_estoque.pack(anchor="w")

    def alterar_estoque(self) -> bool:
        """F5 em Produtos: corrige o estoque do produto na tela (compras e vendas já atualizam sozinhas)."""
        if self.chave != "produtos" or not self.registros:
            return False
        if self.novo_ativo:
            messagebox.showinfo("Alterar estoque", "No produto novo, digite o estoque no campo Estoque. "
                                "Alterando um produto: salve ou cancele antes de corrigir o estoque (F5).", parent=self)
            return False
        produto = self.registros[self.pos]
        resp = simpledialog.askstring("Alterar estoque", f"Novo estoque de {produto['descricao']} "
                                      f"(hoje {num_txt(produto['estoque'])}):", parent=self,
                                      initialvalue=f"{num_txt(produto['estoque'])}".replace(".", ","))
        if not resp:
            return False
        motivo = simpledialog.askstring("Alterar estoque", "Motivo (opcional, fica na consulta de alterações manuais):",
                                        parent=self) or ""
        try:
            self.app.api.ajustar_estoque(produto["id"], para_numero(resp), motivo.strip())
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Alterar estoque", f"Não foi possível alterar: {e}")
            return False
        self.carregar()
        return True

    def entrada_estoque(self, embalagem: str | None = None, quantidade: str | None = None) -> bool:
        """Entrada por embalagem: 3 fardos de 6 → +18 unidades. Sem produto salvo ainda, só preenche o campo Estoque."""
        criando = self.novo_ativo and self.edit_id is None
        if self.novo_ativo and not criando:
            messagebox.showinfo("Entrada de estoque", "Salve ou cancele a alteração antes de lançar a entrada.", parent=self)
            return False
        if not criando and not self.registros:
            return False
        lista = self.painel_embalagens.dados()[0] if criando else self.registros[self.pos].get("embalagens", [])
        base = (self.vars["unidade"].get().strip() or "UN").upper() if criando else \
            (self.registros[self.pos].get("unidade") or "UN").upper()
        if quantidade is None:
            dialogo = _DialogoEntrada(self, [base] + [e["nome"] for e in lista])
            self.wait_window(dialogo)
            if not dialogo.resultado:
                return False
            embalagem, quantidade = dialogo.resultado
        try:
            n = para_numero(quantidade)
            fator = next((e["fator"] for e in lista if e["nome"] == embalagem), 1.0)
            if criando:
                atual = para_numero(self.vars["estoque"].get() or "0")
                self.vars["estoque"].set(f"{num_txt(atual + n * fator)}".replace(".", ","))
            else:
                self.app.api.entrada_estoque(self.registros[self.pos]["id"], n, "" if embalagem == base else embalagem)
                self.carregar()
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Entrada de estoque", str(e), parent=self)
            return False
        return True

    def calcular_margem(self, margem: str | None = None) -> bool:
        """Preço de venda a partir do custo e da margem de lucro (margem sobre o preço de venda)."""
        if not self.novo_ativo:
            return False
        if margem is None:
            margem = simpledialog.askstring("Margem de lucro", "Margem de lucro desejada (%):", parent=self)
        if not margem:
            return False
        try:
            custo = para_numero(self.vars["custo"].get() or "0")
            preco = self.app.api.margem(custo, para_numero(margem))
        except (ErroApi, ValueError) as e:
            messagebox.showerror("Margem de lucro", str(e), parent=self)
            return False
        self.vars["preco"].set(f"{preco:.2f}".replace(".", ","))
        return True

    # --- código de produto: conferir e sugerir
    def conferir_codigo(self):
        """Ao sair do campo, avisa na hora se o código já existe e oferece o próximo livre."""
        if not self.novo_ativo or self.edit_id is not None or self.chave != "produtos":
            return
        codigo = self.vars["codigo"].get().strip()
        if not codigo:
            self.aviso_codigo.config(text="Vazio: o sistema gera o próximo número.")
            return
        try:
            r = self.app.api.conferir_codigo_produto(codigo)
        except ErroApi as e:
            self.aviso_codigo.config(text=str(e))
            return
        self.aviso_codigo.config(text="✔ código livre" if r["livre"] else f"✘ já existe — sugestão: {r['sugestao']}")

    def sugerir_codigo(self):
        if not self.novo_ativo:
            self.novo()
        try:
            digitado = self.vars["codigo"].get().strip()
            r = self.app.api.conferir_codigo_produto(digitado) if digitado else {
                "sugestao": self.app.api.proximo_codigo_produto(), "livre": True}
        except ErroApi as e:
            messagebox.showerror("Produtos", str(e))
            return
        self.vars["codigo"].set(r["sugestao"])
        self.aviso_codigo.config(text="✔ código livre")

    def _gtin_aceito(self, codigo: str) -> bool:
        """Como no original: código de barras com o dígito errado pergunta antes de gravar (só quando mudou)."""
        from opensac_core.codigo_barras import gtin_valido
        antigo = next((r.get("codigo_barras") for r in self.todos if r.get("id") == self.edit_id), None) if self.edit_id else None
        if not codigo or codigo == (antigo or "") or gtin_valido(codigo):
            return True
        return messagebox.askyesno("GTIN (código de barras)", f"Código GTIN inválido: {codigo}\n\nPode ter faltado ou trocado um número. "
                                   "Aceitar mesmo assim?", parent=self)

    def salvar(self) -> bool:
        if not self.novo_ativo:
            return False
        if not self._obrigatorios_ok():
            return False
        valores = {}
        try:
            for chave_c, rotulo, _l, _aba, tipo in self.campos:
                if not self._editavel(chave_c, tipo):
                    continue
                if tipo == "m":
                    continue  # só ajuda a calcular o preço, não é gravado
                texto = self.textos[chave_c].get("1.0", "end").strip() if tipo == "x" else self.vars[chave_c].get().strip()
                if tipo == "n" or tipo == "e":
                    valores[chave_c] = para_numero(texto) if texto else 0.0
                elif tipo == "d":
                    valores[chave_c] = _data_banco(texto)
                elif tipo == "b":
                    valores[chave_c] = 1 if texto != "Não" else 0
                else:
                    valores[chave_c] = texto
            if self.chave == "produtos" and "codigo_barras" in valores and not valores["codigo_barras"]:
                from opensac_terminal.opcoes_locais import opcao, proximo_barras_interno
                if opcao("prod_gerar_barras"):  # Configurações locais > Produtos
                    valores["codigo_barras"] = proximo_barras_interno(r.get("codigo_barras") for r in self.todos)
                    self.vars["codigo_barras"].set(valores["codigo_barras"])
            if self.chave == "produtos" and not self._gtin_aceito(valores.get("codigo_barras") or ""):
                return False
            if self.edit_id is None:
                novo_id = self.app.api.criar(self.chave, valores)
            else:
                self.app.api.atualizar(self.chave, self.edit_id, valores, {k: v for k, v in self._aberto.items() if k in valores})
                novo_id = self.edit_id
            if hasattr(self, "painel_embalagens"):
                self.painel_embalagens.definir_base(valores.get("unidade") or "UN")
                lista, padrao = self.painel_embalagens.dados()
                self.app.api.salvar_embalagens(novo_id, lista, padrao)
        except (ErroApi, ValueError) as e:
            sugestao = getattr(e, "sugestao", None)
            if sugestao and self.chave == "produtos" and messagebox.askyesno(
                    "Código repetido", f"{e}\n\nUsar o próximo código livre ({sugestao})?"):
                self.vars["codigo"].set(sugestao)
                return self.salvar()
            if not sugestao:
                messagebox.showerror(self.espec["titulo"], f"Não foi possível salvar: {e}")
            return False
        self.var_busca.set("")
        self.carregar()
        for i, r in enumerate(self.registros):  # vai direto ao registro que acabou de salvar
            if r.get("id") == novo_id:
                self._ir(i)
        self.rotulo_pos.config(text=f"Registro salvo. Registro {self.pos + 1} de {len(self.registros)}")
        if hasattr(self.app, "cadastros_mudaram"):
            self.app.cadastros_mudaram()  # Vendas/PDV abertas já enxergam o que foi salvo
        if self.chave == "produtos" and "preco" in valores and not valores["preco"]:
            self._perguntar_preco()
        return True

    def _perguntar_preco(self):
        """Salvo sem preço de venda: não obriga, mas avisa e oferece colocar o preço agora."""
        if not messagebox.askyesno("Produto sem preço de venda",
                                   "O produto foi cadastrado sem o preço de venda (R$ 0,00).\n\n"
                                   "Deseja informar o preço de venda agora?", parent=self):
            return
        self.alterar()
        if "preco" in self.entradas:
            self.entradas["preco"].focus_set()
            self.entradas["preco"].select_range(0, "end")


class _DialogoEntrada(tk.Toplevel):
    """Pergunta a embalagem e a quantidade de uma entrada de estoque."""

    def __init__(self, mestre, embalagens: list[str]):
        super().__init__(mestre)
        self.title("Entrada de estoque")
        self.transient(mestre)
        self.resultado = None
        self.var_emb, self.var_qtd = tk.StringVar(value=embalagens[-1]), tk.StringVar(value="1")
        corpo = ttk.Frame(self, padding=14)
        corpo.pack()
        ttk.Label(corpo, text="Chegou em").grid(row=0, column=0, sticky="w")
        ttk.Combobox(corpo, textvariable=self.var_emb, values=embalagens, state="readonly", width=12).grid(row=0, column=1, padx=8)
        ttk.Label(corpo, text="Quantidade").grid(row=1, column=0, sticky="w", pady=8)
        entrada = ttk.Entry(corpo, textvariable=self.var_qtd, width=10)
        entrada.grid(row=1, column=1, sticky="w", padx=8)
        entrada.bind("<Return>", lambda _e: self.ok())
        botoes = ttk.Frame(corpo)
        botoes.grid(row=2, column=0, columnspan=2, sticky="e")
        ttk.Button(botoes, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(botoes, text="Lançar entrada", style="Primario.TButton", command=self.ok).pack(side="right", padx=6)
        entrada.focus_set()
        self.grab_set()

    def ok(self):
        self.resultado = (self.var_emb.get(), self.var_qtd.get())
        self.destroy()
