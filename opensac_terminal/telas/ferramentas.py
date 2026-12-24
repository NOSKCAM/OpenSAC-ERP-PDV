"""Calculadora, configurações e teclas de atalho."""
import contextlib
import os
import tkinter as tk
from tkinter import messagebox, ttk

from opensac_terminal.calculo import calcular
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import (
    ATALHOS,
    COR,
    Janela,
    Rolavel,
    botoes_ok_cancelar,
    ler_casas,
    montar_grade,
    quadro,
)

MODOS_DIVIDIDO = {"Livre (vários crediários e clientes)": "livre", "Igual ao original": "original", "Desligado (uma forma só)": "uma"}


class JanelaCalculadora(Janela):
    """F12: calculadora comum, com botões e teclado (números, + - * /, Enter =, vírgula, Backspace, Delete limpa)."""
    AJUDA = "atalhos"
    BOTOES = (("%", "C", "⌫", "/"), ("7", "8", "9", "*"), ("4", "5", "6", "-"), ("1", "2", "3", "+"), ("±", "0", ",", "="))
    TEXTO = {"/": "÷", "*": "×", "-": "−", "⌫": "⌫"}

    def __init__(self, app):
        super().__init__(app, "Calculadora", "300x440")
        from opensac_terminal.calculo import Calculadora
        self.calc = Calculadora()
        self.var = tk.StringVar()  # conta digitada de uma vez (ex.: colada): calcular() resolve
        topo = ttk.Frame(self, padding=(14, 28, 14, 4))
        topo.pack(fill="x")
        self.linha_conta = ttk.Label(topo, text="", style="Suave.TLabel", anchor="e")
        self.linha_conta.pack(fill="x")
        self.resultado = ttk.Label(topo, text="0", anchor="e", font=(app.familia, 24, "bold"))
        self.resultado.pack(fill="x")
        grade = ttk.Frame(self, padding=(10, 4, 10, 10))
        grade.pack(fill="both", expand=True)
        for r, linha in enumerate(self.BOTOES):
            grade.rowconfigure(r, weight=1, uniform="l")
            for c, t in enumerate(linha):
                grade.columnconfigure(c, weight=1, uniform="c")
                estilo = "Primario.TButton" if t == "=" else "TButton"
                ttk.Button(grade, text=self.TEXTO.get(t, t), style=estilo, takefocus=0,
                           command=lambda t=t: self.teclar(t)).grid(row=r, column=c, sticky="nsew", padx=2, pady=2)
        teclas = {"<Return>": "=", "<KP_Enter>": "=", "<equal>": "=", "<BackSpace>": "⌫", "<Delete>": "C",
                  "<KP_Add>": "+", "<KP_Subtract>": "-", "<KP_Multiply>": "*", "<KP_Divide>": "/", "<KP_Decimal>": ","}
        for tecla, t in teclas.items():
            self.bind(tecla, lambda _e, t=t: (self.teclar(t), "break")[1])
        self.bind("<Key>", self._tecla)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Control-c>", lambda _e: (self.clipboard_clear(), self.clipboard_append(self.calc.visor)))
        self.focus_set()

    def _tecla(self, e):
        t = {"x": "*", "X": "*", ".": ","}.get(e.char, e.char)
        if t and (t.isdigit() or t in "+-*/,%="):
            self.teclar(t)
            return "break"
        return None

    def teclar(self, sequencia: str) -> None:
        for t in sequencia:
            self.calc.tecla(t)
        self.resultado.config(text=self.calc.visor)
        self.linha_conta.config(text=self.calc.conta)

    def calcular(self) -> bool:
        """Resolve de uma vez a conta em self.var (com prioridade de × e ÷ e parênteses)."""
        try:
            valor = calcular(self.var.get())
        except ValueError as e:
            self.resultado.config(text=str(e))
            return False
        self.calc.limpar()
        self.calc.atual = self.calc.formatar(valor)
        self.linha_conta.config(text=self.var.get() + " =")
        self.resultado.config(text=self.calc.visor)
        return True


from opensac_core.papeis import PAPEIS as _CAT  # noqa: E402

PAPEIS = {p["nome"]: k for k, p in _CAT.items() if not k.startswith("et_")}

MARCAS_VENDA = (("venda_alterar_data", "Permitir que a data da venda seja alterada"),
                ("devolucao_alterar_data", "Permitir que a data da devolução seja alterada (quem tem a permissão)"),
                ("devolucao_atualizar_data", "Atualizar a data ao concluir a devolução guardada"),
                ("venda_atualizar_data", "Atualizar a data ao concluir a venda não concluída"),
                ("venda_alterar_preco", "Permitir que o preço seja alterado (só quem tem a permissão)"),
                ("venda_bloquear_desc_promo", "Bloquear desconto para produtos em promoção"),
                ("venda_estornar_com_devolucao", "Permitir estornar venda que tem devolução"),
                ("venda_preco_zerado", "Permitir vendas com preço zerado (cortesia)"),
                ("venda_alterar_comissao", "Permitir que a comissão seja alterada (só quem tem a permissão)"),
                ("venda_alterar_st_icms", "Permitir que o ST e o ICMS sejam alterados (só quem tem a permissão)"),
                ("venda_agrupar_itens", "Agrupar itens duplicados ao imprimir o pedido"),
                ("venda_aviso_cliente_concluir", "Exibir o aviso do cliente ao concluir a venda"),
                ("venda_aviso_cliente_imprimir", "Exibir o aviso do cliente ao imprimir a venda"),
                ("venda_dados_cheque", "Pedir os dados do cheque (vai para Cheques recebidos)"))
TEXTOS_VENDA = (("venda_titulo", "Título do pedido"), ("venda_rodape", "Rodapé do pedido (folha)"),
                ("venda_rodape_bobina", "Rodapé do pedido em bobina"), ("venda_rodape_html", "Rodapé do pedido em HTML"))
MARCAS_ORCAMENTO = (("orcamento_preco_zerado", "Permitir orçamento com preço zerado (cortesia, bonificação)"),
                    ("orcamento_aviso_cliente_imprimir", "Exibir o aviso do cliente ao imprimir o orçamento"),
                    ("orcamento_agrupar_itens", "Agrupar itens duplicados ao imprimir o orçamento"))
MARKUP_TIPO = {"Multiplicador (custo × 1,40)": "multiplicador", "Percentagem (custo + 40%)": "percentual"}
MARKUP_CUSTO = {"Perguntar": "perguntar", "Recalcular o preço de venda": "preco", "Recalcular só o markup": "markup"}
TEXTOS_ORCAMENTO = (("orcamento_titulo", "Título do orçamento"), ("orcamento_rodape", "Rodapé do orçamento (folha)"),
                    ("orcamento_rodape_bobina", "Rodapé do orçamento em bobina"), ("orcamento_rodape_html", "Rodapé do orçamento em HTML"))
MARCAS_CREDIARIO = (("crediario_bloquear_limite", "Bloquear crédito por limite insuficiente (quem tem permissão libera)"),
                    ("crediario_bloquear_atraso", "Bloquear crédito por atraso maior que o nº de dias abaixo"),
                    ("crediario_mesmo_dia", "Vencer sempre no mesmo dia do mês (não é do original)"),
                    ("pagar_data_futura", "Contas a pagar: permitir data de pagamento futura"),
                    ("crediario_alterar_data_receb", "Permitir alterar a data do recebimento"),
                    ("crediario_verificar_orcamento", "Verificar a situação do cliente ao imprimir orçamento"),
                    ("crediario_verificar_pedido", "Verificar a situação do cliente ao imprimir pedido"))
TEXTOS_CREDIARIO = (("crediario_atraso_max", "Atraso máximo em dias (0 = qualquer conta vencida bloqueia)"),
                    ("crediario_dia_fixo", "Vencimento em dia fixo do mês (1 a 31; 0 = por intervalo de dias)"))
TEXTOS_GERAL = (("casas_desconto", "Casas decimais do desconto em % (2, 3 ou 4)"),
                ("cliente_codigo_min", "Autocodificação de clientes: código mínimo (0 = sem faixa)"),
                ("cliente_codigo_max", "Autocodificação de clientes: código máximo (0 = sem máximo)"))
PAGINAS_GERAIS = ("Geral", "Produtos", "Vendas", "Orçamentos", "Crediário", "Pagamento e Pix", "Impressão", "Backup", "Relatórios",
                  "Boleto bancário")
TEXTOS_BOLETO = (("boleto_local_pagamento", "Local de pagamento"), ("boleto_especie", "Espécie do documento (DM, NP, RC…)"),
                 ("boleto_moeda", "Moeda (espécie)"), ("boleto_instrucao1", "Instrução 1"), ("boleto_instrucao2", "Instrução 2"),
                 ("boleto_instrucao3", "Instrução 3"))
ESCOLHAS_BOLETO = (("boleto_modelo", "Modelo", {"folha": "Folha completa desenhada", "preimpresso": "Papel do banco (só os dados)"}),
                   ("boleto_aceite", "Aceite", {"N": "N (não)", "S": "S (sim)"}),
                   ("boleto_instrucao4", "Instrução 4 (juros após vencer)",
                    {"juro_mora": "Juros de x% ao mês", "mora_diaria": "Mora diária em R$", "nenhuma": "Não imprimir"}),
                   ("boleto_obs_venda", "Observação da venda no boleto", {"sempre": "Sempre", "perguntar": "Perguntar", "nao": "Não"}))
CAMPOS_EMPRESA = (("empresa_documento", "CPF/CNPJ"), ("empresa_ie", "Inscrição estadual"),
                  ("empresa_endereco", "Endereço (rua, nº, bairro, cidade - UF)"), ("empresa_telefone", "Telefone"),
                  ("empresa_email", "E-mail"))


def pedir_backup_ao_servidor(app, janela=None, mostrar=None) -> bool:
    """Terminal: a cópia é feita no servidor, onde ficam os dados. Uma janelinha espera sem travar a tela."""
    import threading
    mostrar = mostrar or (lambda titulo, texto, erro=False: (messagebox.showerror if erro else messagebox.showinfo)(titulo, texto, parent=janela or app))
    completo = False
    if (getattr(app, "prefs", None) or {}).get("backup_tecnobyte") == "1":  # só para quem usa os dois programas
        resposta = messagebox.askyesnocancel("Backup", "Fazer o backup completo, que serve no OpenSAC e no Tecnobyte?\n\n"
                                             "Sim: completo (leva alguns minutos, e você pode continuar usando).\n"
                                             "Não: só do OpenSAC (rápido).", parent=janela or app)
        if resposta is None:
            return False
        completo = resposta
    if completo:
        return _pedir_backup_completo(app, mostrar)
    espera, saida = tk.Toplevel(janela or app), {}
    espera.title("Backup")
    espera.resizable(False, False)
    espera.configure(background=COR["fundo"])
    espera.protocol("WM_DELETE_WINDOW", lambda: None)  # some sozinha quando o servidor responder
    ttk.Label(espera, text="Fazendo o backup no servidor…\nPode levar alguns minutos se o banco for grande.").pack(padx=24, pady=(18, 8))
    barra = ttk.Progressbar(espera, mode="indeterminate", length=280)
    barra.pack(padx=24, pady=(0, 18))
    barra.start(15)
    espera.transient(janela or app)

    def trabalho():
        try:
            saida["r"] = app.api.pedir_backup()
        except Exception as e:  # noqa: BLE001 - qualquer falha vira aviso; a janela de espera nunca fica presa
            saida["erro"] = str(e)
    t = threading.Thread(target=trabalho, daemon=True)
    t.start()

    def olhar():
        espera.after(150, olhar) if t.is_alive() else espera.destroy()
    espera.after(150, olhar)
    espera.wait_window()
    if "erro" in saida:
        mostrar("Backup", f"O servidor não conseguiu fazer o backup: {saida['erro']}", True)
        return False
    r = saida["r"]
    quando = str(r["ultimo"])[11:16]
    mostrar("Backup", f"Backup feito no servidor às {quando}.\nArquivo: {r['arquivo']}" if r["feito"]
            else f"O servidor já fez um backup às {quando}. Não precisa de outro agora.")
    return True


def _pedir_backup_completo(app, mostrar, a_cada: int = 10_000) -> bool:
    """Começa no servidor e avisa no fim, sem prender a tela. Fechar este terminal não para o backup."""
    try:
        r = app.api.pedir_backup(completo=True)
    except Exception as e:  # noqa: BLE001 - qualquer falha vira aviso
        mostrar("Backup", f"O servidor não conseguiu começar o backup: {e}", True)
        return False
    if not r.get("andamento"):
        mostrar("Backup", f"O servidor já fez um backup às {str(r['ultimo'])[11:16]}. Não precisa de outro agora.")
        return True

    def olhar():
        try:
            s = app.api.andamento_backup()
        except Exception:  # noqa: BLE001 - rede caiu ou alguém saiu: o servidor continua sozinho
            return
        if s["andamento"]:
            app.after(a_cada, olhar)
        elif s["erro"]:
            mostrar("Backup", s["erro"], True)
        elif s["arquivo"]:
            mostrar("Backup", f"Backup completo feito no servidor.\nArquivo: {s['arquivo']}")
    mostrar("Backup", "O backup completo começou no servidor. Pode continuar usando: aviso quando terminar.\nNão desligue o servidor."
            if r["comecou"] else "Já tem um backup completo sendo feito no servidor. Aviso quando terminar.")
    app.after(a_cada, olhar)
    return True


def abrir_programa_backup(janela=None) -> bool:
    """Abre o programa de backup (separado do sistema, como no original). Devolve False se não conseguiu."""
    import subprocess
    import sys
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[2]
    ambiente = {**os.environ, "PYTHONPATH": str(raiz) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    if getattr(sys, "frozen", False):  # instalado: abre o OpenSAC Vault.exe (ou o próprio .exe no modo backup)
        vault = Path(sys.executable).with_name("OpenSAC Vault.exe")
        comando, raiz = ([str(vault)] if vault.exists() else [sys.executable, "backup"]), Path(sys.executable).parent
    else:
        comando = [sys.executable, "-m", "opensac_backup"]
    try:
        subprocess.Popen(comando, cwd=str(raiz), env=ambiente)  # noqa: S603
    except OSError as e:
        messagebox.showerror("Backup", f"Não consegui abrir o programa de backup: {e}", parent=janela)
        return False
    return True


class JanelaConfiguracoes(Janela):
    """Configurações gerais. Só o administrador abre e altera."""
    AJUDA = "config"

    def __init__(self, app):
        super().__init__(app, "Configurações gerais", "820x600")
        self.minsize(700, 480)
        try:
            self.valores = app.api.configuracoes()
        except ErroApi as e:
            messagebox.showerror("Configurações", str(e))
            self.after(0, self.destroy)
            return
        v = self.valores
        self.var_imprimir = tk.BooleanVar(value=v["venda_imprimir_ao_concluir"] == "1")
        self.var_imprimir_pdv = tk.BooleanVar(value=v.get("pdv_imprimir_ao_concluir", "1") == "1")
        self.var_nova = tk.BooleanVar(value=v["venda_nova_apos_concluir"] == "1")
        self.var_exige = tk.BooleanVar(value=v.get("venda_exige_vendedor", "1") == "1")
        self.var_leitor = tk.BooleanVar(value=v.get("venda_leitor_automatico", "1") == "1")
        self.var_sem_estoque = tk.BooleanVar(value=v.get("venda_sem_estoque", "0") == "1")
        self.var_caixa = tk.BooleanVar(value=v.get("caixa_obrigatorio", "0") == "1")
        self.var_troco = tk.StringVar(value=str(v.get("caixa_troco_padrao", "0")).replace(".", ","))
        self.var_bandeja = tk.BooleanVar(value=v.get("servidor_bandeja", "0") == "1")
        self.var_resumo = tk.StringVar(value=v.get("notificacao_hora_resumo", "08:00"))
        self.var_desc_max = tk.StringVar(value=str(v.get("venda_desconto_maximo", "100")).replace(".", ","))
        self.var_juros = tk.StringVar(value=str(v.get("juros_padrao", "0")).replace(".", ","))
        self.var_cred_parc = tk.StringVar(value=v.get("crediario_parcelas", "1"))
        self.var_cred_prazo = tk.StringVar(value=v.get("crediario_prazo_inicial", "30"))
        self.var_cred_inter = tk.StringVar(value=v.get("crediario_intervalo", "30"))
        self.var_cred_alt = tk.BooleanVar(value=v.get("crediario_alterar", "1") == "1")
        self.var_cred_sit = tk.BooleanVar(value=v.get("crediario_mostrar_situacao", "1") == "1")
        self.var_moeda = (tk.StringVar(value=v.get("moeda_singular", "real")), tk.StringVar(value=v.get("moeda_plural", "reais")))
        self.var_balanca = tk.StringVar(value=v.get("balanca_formato", "desligado"))
        self.var_pwa = tk.StringVar(value=v.get("pwa_origens", "").replace(",", ", "))
        self.var_dividido = tk.StringVar(value={k: n for n, k in MODOS_DIVIDIDO.items()}.get(v.get("pagamento_dividido", "original")))
        self.var_exige_doc = tk.BooleanVar(value=v.get("pessoa_exige_documento", "0") == "1")
        self.var_unif_dif = tk.BooleanVar(value=v.get("pessoa_unificar_diferentes", "0") == "1")
        self.var_maiusculas = tk.BooleanVar(value=v.get("textos_maiusculos", "1") == "1")
        self.var_limite_txt = tk.BooleanVar(value=v.get("textos_limite_original", "1") == "1")
        self.var_promo = tk.BooleanVar(value=v.get("promocoes_excluir_vencidas", "0") == "1")
        self.var_sugerir = tk.BooleanVar(value=v.get("backup_sugerir_ao_sair", "1") == "1")
        self.var_papel = tk.StringVar(value=next((n for n, k in PAPEIS.items() if k == {"bobina": "bobina80"}.get(v.get("recibo_papel"), v.get("recibo_papel", "a4"))), "Folha A4"))
        _nome = {k: n for n, k in PAPEIS.items()}
        self.var_papel_pedido = tk.StringVar(value=_nome.get(v.get("pedido_papel"), _nome["a4"]))
        self.var_margem_imp = tk.StringVar(value=str(v.get("impressao_margem_mm", "15")))
        self.var_casas = tk.StringVar(value=str(v.get("casas_preco", "2")))
        self.var_casas_custo = tk.StringVar(value=str(v.get("casas_custo", "4")))
        self.var_mk_tipo = tk.StringVar(value={k: n for n, k in MARKUP_TIPO.items()}.get(v.get("markup_tipo", "multiplicador")))
        self.var_mk_custo = tk.StringVar(value={k: n for n, k in MARKUP_CUSTO.items()}.get(v.get("markup_ao_mudar_custo", "perguntar")))
        self.var_empresa = tk.StringVar(value=v["empresa_nome"])
        self.var_unidades = tk.StringVar(value=v["lista_unidades"])
        self.var_unid_lista = tk.BooleanVar(value=v.get("produto_unidade_da_lista", "1") == "1")
        self.var_prod_obrig = tk.BooleanVar(value=v.get("produto_obrigatorios", "1") == "1")
        self.var_preco_zero = tk.BooleanVar(value=v.get("compra_preco_zerado", "0") == "1")
        self.var_custo_ultima = tk.BooleanVar(value=v.get("compra_custo_ultima", "0") == "1")
        self.var_frete_auto = tk.BooleanVar(value=v.get("compra_frete_automatico", "0") == "1")
        self.var_conf_qtd = tk.BooleanVar(value=v.get("conferencia_quantidade", "0") == "1")
        self.var_sem_vinculo = tk.BooleanVar(value=v.get("produto_sem_vinculo_para_todos", "0") == "1")
        self.var_compra_venda = tk.BooleanVar(value=v.get("compra_atualizar_preco_venda", "0") == "1")
        self.var_marcas = {k: tk.BooleanVar(value=v.get(k, "0") == "1") for k, _r in MARCAS_VENDA + MARCAS_ORCAMENTO + MARCAS_CREDIARIO}
        self.var_textos_doc = {k: tk.StringVar(value=v.get(k, "")) for k, _r in
                               TEXTOS_VENDA + TEXTOS_ORCAMENTO + TEXTOS_CREDIARIO + TEXTOS_GERAL + TEXTOS_BOLETO}
        self.var_rel_limitar = tk.BooleanVar(value=v.get("relatorio_limitar", "0") == "1")
        self.var_rel_tabelas = tk.BooleanVar(value=v.get("relatorio_tabelas_sem_limite", "0") == "1")
        self.var_rel_max = tk.StringVar(value=str(v.get("relatorio_max_linhas", "5000")))
        self.var_por_bandeira = tk.BooleanVar(value=v.get("cartao_por_bandeira", "0") == "1")
        self.var_dados = {k: tk.StringVar(value=v.get(k, "")) for k, _r in CAMPOS_EMPRESA}
        self.var_taxas = {k: tk.StringVar(value=str(v.get(k, "")).replace(".", ","))
                          for k in ("taxa_credito", "taxa_debito", "taxa_pix", "pix_chave", "pix_nome", "pix_cidade",
                                    "cartao_dias_debito", "cartao_dias_credito", "cartao_taxa_op_debito", "cartao_taxa_op_credito")}

        linha = ttk.Frame(self)
        linha.pack(fill="x", padx=12, pady=(6, 12), side="bottom")  # botões sempre à vista
        ttk.Button(linha, text="Salvar", style="Primario.TButton", command=self.salvar).pack(side="left")
        ttk.Button(linha, text="Fechar", command=self.destroy).pack(side="right")

        divisor = ttk.PanedWindow(self, orient="horizontal")
        divisor.pack(fill="both", expand=True, padx=12, pady=(12, 0))
        esq = ttk.Frame(divisor, style="Card.TFrame", padding=6)
        self.dir = ttk.Frame(divisor, style="Card.TFrame", padding=6)
        divisor.add(esq, weight=0)
        divisor.add(self.dir, weight=1)
        self.arvore = ttk.Treeview(esq, show="tree", selectmode="browse", height=14)
        self.arvore.column("#0", width=170)
        self.arvore.pack(fill="both", expand=True)
        self.arvore.bind("<<TreeviewSelect>>", lambda _e: self.ir(self.arvore.selection()[0]) if self.arvore.selection() else None)
        self.titulo = tk.Label(self.dir, text="", background=COR["verde_logo"], foreground="white",
                               font=(app.familia, 11, "bold"), pady=6)
        self.titulo.pack(fill="x")
        self.paginas = {}
        for nome in PAGINAS_GERAIS:
            self.arvore.insert("", "end", iid=nome, text=nome)
            self.paginas[nome] = Rolavel(self.dir)
        geral, produtos, vendas, orcamentos, crediario, pagamento, impressao, backup, relatorios, boleto = (
            self.paginas[n].corpo for n in PAGINAS_GERAIS)
        self._pagina_boleto(boleto, v)

        q, c = quadro(geral, "Empresa")
        q.pack(fill="x", pady=(0, 6))
        ttk.Label(c, text="Nome que sai no pedido impresso", style="CardSuave.TLabel").pack(anchor="w")
        ttk.Entry(c, textvariable=self.var_empresa).pack(fill="x")
        dados = ttk.Frame(c, style="Plano.TFrame")
        dados.pack(fill="x", pady=(6, 0))
        dados.columnconfigure(0, weight=1)
        dados.columnconfigure(1, weight=1)
        for n, (chave, rotulo) in enumerate(CAMPOS_EMPRESA):
            ttk.Label(dados, text=rotulo, style="CardSuave.TLabel").grid(row=2 * (n // 2), column=n % 2, sticky="w", padx=(0, 10), pady=(4, 0))
            ttk.Entry(dados, textvariable=self.var_dados[chave]).grid(row=2 * (n // 2) + 1, column=n % 2, sticky="ew", padx=(0, 10))
        ttk.Label(c, text="Saem no cabeçalho do pedido quando marcados em Configurações locais > Relatórios da venda.",
                  style="CardSuave.TLabel", wraplength=480).pack(anchor="w", pady=(6, 0))

        q, c = quadro(geral, "Pessoas")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Exigir CPF/CNPJ no cadastro de pessoas", variable=self.var_exige_doc).pack(anchor="w")
        ttk.Checkbutton(c, text="Desbloqueio: unificar pessoas com dados diferentes",
                        variable=self.var_unif_dif).pack(anchor="w")
        q, c = quadro(geral, "Textos")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Gravar textos em maiúsculas, como no original", variable=self.var_maiusculas).pack(anchor="w")
        ttk.Checkbutton(c, text="Limitar textos ao tamanho do original", variable=self.var_limite_txt).pack(anchor="w")
        ttk.Label(c, text="Observação da venda e da compra: 80 letras; da conta, do cheque e de perdas/consumo/doações: 40; "
                          "histórico do movimento bancário: 50. Desmarcado, não há limite (ao exportar para o original, "
                          "o texto é cortado no tamanho de lá).", style="CardSuave.TLabel", wraplength=480).pack(anchor="w", pady=(4, 0))

        q, c = quadro(vendas, "Vendas")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Imprimir o pedido assim que a venda for concluída (não é do original)", variable=self.var_imprimir).pack(anchor="w")
        ttk.Checkbutton(c, text="PDV: imprimir o pedido assim que a venda for concluída", variable=self.var_imprimir_pdv).pack(anchor="w", pady=(4, 0))
        ttk.Checkbutton(c, text="Ao concluir, abrir nova venda com o mesmo vendedor (não é do original)",
                        variable=self.var_nova).pack(anchor="w", pady=(4, 0))
        ttk.Checkbutton(c, text="Exigir vendedor para vender (como no original)", variable=self.var_exige).pack(anchor="w", pady=(4, 0))
        ttk.Checkbutton(c, text="Só vender com o caixa aberto (abertura e fechamento de caixa)",
                        variable=self.var_caixa).pack(anchor="w")
        linha_t = ttk.Frame(c, style="Plano.TFrame")
        linha_t.pack(fill="x", pady=(4, 0))
        ttk.Label(linha_t, text="Troco que já vem ao abrir o caixa (R$)", style="CardSuave.TLabel").pack(side="left")
        ttk.Entry(linha_t, textvariable=self.var_troco, width=9).pack(side="left", padx=6)
        ttk.Checkbutton(c, text="Leitor de código de barras funciona em qualquer campo da venda",
                        variable=self.var_leitor).pack(anchor="w", pady=(4, 0))

        q, c = quadro(vendas, "Regras da venda")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Permitir vender sem estoque (o estoque fica negativo)",
                        variable=self.var_sem_estoque).pack(anchor="w")
        linha_r = ttk.Frame(c, style="Plano.TFrame")
        linha_r.pack(fill="x", pady=(6, 0))
        ttk.Label(linha_r, text="Desconto máximo por item (%)", style="CardSuave.TLabel").pack(side="left")
        ttk.Entry(linha_r, textvariable=self.var_desc_max, width=7).pack(side="left", padx=6)
        ttk.Label(linha_r, text="100 = sem limite", style="CardSuave.TLabel").pack(side="left")
        linha_c = ttk.Frame(c, style="Plano.TFrame")
        linha_c.pack(fill="x", pady=(6, 0))
        ttk.Label(linha_c, text="Casas decimais no preço unitário", style="CardSuave.TLabel").pack(side="left")
        ttk.Combobox(linha_c, textvariable=self.var_casas, state="readonly", width=4, values=["2", "3", "4"]).pack(side="left", padx=6)
        ttk.Label(linha_c, text="3 ou 4: preço por grama", style="CardSuave.TLabel").pack(side="left")
        linha_j = ttk.Frame(c, style="Plano.TFrame")
        linha_j.pack(fill="x", pady=(6, 0))
        ttk.Label(linha_j, text="Juros por atraso (% ao mês)", style="CardSuave.TLabel").pack(side="left")
        ttk.Entry(linha_j, textvariable=self.var_juros, width=7).pack(side="left", padx=6)
        ttk.Label(linha_j, text="vale p/ contas novas", style="CardSuave.TLabel").pack(side="left")

        self._marcas_e_textos(vendas, "Como no original (desligado por padrão)", MARCAS_VENDA, TEXTOS_VENDA)
        self._marcas_e_textos(orcamentos, "Orçamentos", MARCAS_ORCAMENTO, TEXTOS_ORCAMENTO)
        self._marcas_e_textos(geral, "Números e códigos", (), TEXTOS_GERAL)

        q, c = quadro(crediario, "Crediário")
        q.pack(fill="x", pady=6)
        for rotulo, var, dica in (("Parcelas que já vêm na venda", self.var_cred_parc, "1 a 48"),
                                  ("Dias até a 1ª parcela", self.var_cred_prazo, "30 = daqui a um mês"),
                                  ("Dias entre as parcelas", self.var_cred_inter, "dias corridos")):
            linha = ttk.Frame(c, style="Plano.TFrame")
            linha.pack(fill="x", pady=(0, 6))
            ttk.Label(linha, text=rotulo, style="CardSuave.TLabel").pack(side="left")
            ttk.Entry(linha, textvariable=var, width=6).pack(side="left", padx=6)
            ttk.Label(linha, text=dica, style="CardSuave.TLabel").pack(side="left")
        ttk.Checkbutton(c, text="O vendedor pode mudar o número de parcelas na venda", variable=self.var_cred_alt).pack(anchor="w")
        ttk.Checkbutton(c, text="Mostrar limite e valor em aberto do cliente ao parcelar", variable=self.var_cred_sit).pack(anchor="w")
        ttk.Label(c, text="Se o cliente tem limite de crédito, a venda é recusada quando o limite estoura.",
                  style="CardSuave.TLabel", wraplength=480).pack(anchor="w", pady=(4, 0))
        self._marcas_e_textos(crediario, "Bloqueios e avisos (como no original)", MARCAS_CREDIARIO, TEXTOS_CREDIARIO)

        q, c = quadro(produtos, "Custo e markup")
        q.pack(fill="x", pady=6)
        for rotulo, var, valores, largura in (
                ("Casas decimais no preço de custo", self.var_casas_custo, ["2", "3", "4"], 4),
                ("Tipo de markup", self.var_mk_tipo, list(MARKUP_TIPO), 30),
                ("Ao mudar o custo no produto", self.var_mk_custo, list(MARKUP_CUSTO), 30)):
            linha_k = ttk.Frame(c, style="Plano.TFrame")
            linha_k.pack(fill="x", pady=(0, 4))
            ttk.Label(linha_k, text=rotulo, style="CardSuave.TLabel").pack(side="left")
            ttk.Combobox(linha_k, textvariable=var, state="readonly", width=largura, values=valores).pack(side="left", padx=6)

        q, c = quadro(produtos, "Promoções, balança e moeda")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Apagar sozinho as promoções vencidas", variable=self.var_promo).pack(anchor="w")
        linha_m = ttk.Frame(c, style="Plano.TFrame")
        linha_m.pack(fill="x", pady=(8, 0))
        ttk.Label(linha_m, text="Moeda no total por extenso: 1", style="CardSuave.TLabel").pack(side="left")
        ttk.Entry(linha_m, textvariable=self.var_moeda[0], width=9).pack(side="left", padx=4)
        ttk.Label(linha_m, text="/ vários", style="CardSuave.TLabel").pack(side="left")
        ttk.Entry(linha_m, textvariable=self.var_moeda[1], width=9).pack(side="left", padx=4)
        linha_b = ttk.Frame(c, style="Plano.TFrame")
        linha_b.pack(fill="x", pady=(8, 0))
        ttk.Label(linha_b, text="Etiqueta de balança (começa com 2):", style="CardSuave.TLabel").pack(side="left")
        ttk.Combobox(linha_b, textvariable=self.var_balanca, width=16,
                     values=["desligado", "peso", "valor", "2CCCCCTTTTTTD", "2CCCCCPPPPPPD"]).pack(side="left", padx=6)
        ttk.Label(c, text="peso: 2 CCCCC PPPPP D (gramas) · valor: 2 CCCCC VVVVV D (centavos) · CCCCC = código do produto. "
                          "Ou escreva a máscara da sua balança: C = código, T = total, P = peso (13 posições, começa com 2)",
                  style="CardSuave.TLabel", wraplength=480).pack(anchor="w", pady=(2, 0))

        linha_p = ttk.Frame(c, style="Plano.TFrame")
        linha_p.pack(fill="x", pady=(8, 0))
        ttk.Label(linha_p, text="App de celular hospedado fora (ex.: Firebase):", style="CardSuave.TLabel").pack(side="left")
        ttk.Entry(linha_p, textvariable=self.var_pwa, width=34).pack(side="left", padx=6, fill="x", expand=True)
        ttk.Label(c, text="Endereços https:// do app (separe por vírgula). Só eles podem usar o servidor pela internet. "
                          "Vazio = o app só abre pelo próprio servidor da loja.",
                  style="CardSuave.TLabel", wraplength=480).pack(anchor="w", pady=(2, 0))

        ttk.Checkbutton(c, text="Ícone do servidor perto do relógio",
                        variable=self.var_bandeja).pack(anchor="w", pady=(8, 0))
        linha_r = ttk.Frame(c, style="Plano.TFrame")
        linha_r.pack(fill="x", pady=(8, 0))
        ttk.Label(linha_r, text="Hora do aviso “Contas do dia” no celular (HH:MM):", style="CardSuave.TLabel").pack(side="left")
        ttk.Entry(linha_r, textvariable=self.var_resumo, width=7).pack(side="left", padx=6)

        linha_d = ttk.Frame(c, style="Plano.TFrame")
        linha_d.pack(fill="x", pady=(8, 0))
        ttk.Label(linha_d, text="Pagamento dividido:", style="CardSuave.TLabel").pack(side="left")
        ttk.Combobox(linha_d, textvariable=self.var_dividido, state="readonly", width=30,
                     values=list(MODOS_DIVIDIDO)).pack(side="left", padx=6)
        ttk.Label(c, text="Igual ao original: várias formas, mas só um crediário, no cliente da venda (exporta sem surpresa).",
                  style="CardSuave.TLabel", wraplength=480).pack(anchor="w", pady=(2, 0))

        q, c = quadro(relatorios, "Tamanho dos relatórios")
        q.pack(fill="x", pady=6)
        linha_r = ttk.Frame(c, style="Plano.TFrame")
        linha_r.pack(fill="x")
        ttk.Checkbutton(linha_r, text="Limitar a listagem às", variable=self.var_rel_limitar).pack(side="left")
        ttk.Entry(linha_r, textvariable=self.var_rel_max, width=9).pack(side="left", padx=6)
        ttk.Label(linha_r, text="linhas mais recentes", style="CardSuave.TLabel").pack(side="left")
        ttk.Label(c, text="Desligado (padrão, como no original): o relatório traz todas as linhas do período. "
                  "Ligue em computador fraco; os totais continuam sendo do período todo.", style="CardSuave.TLabel",
                  wraplength=480).pack(anchor="w", pady=(2, 0))
        ttk.Checkbutton(c, text="Tabela de preços: mais de 5 lado a lado (original: até 5)",
                        variable=self.var_rel_tabelas).pack(anchor="w", pady=(4, 0))

        q, c = quadro(relatorios, "Logo da empresa")
        q.pack(fill="x", pady=6)
        ttk.Label(c, text="Aparece no login, no menu inicial, nos pedidos, recibos, relatórios e formulários. "
                  "Pode ser PNG, JPG ou outra imagem; vale para todos os computadores.", style="CardSuave.TLabel",
                  wraplength=480).pack(anchor="w")
        linha_l = ttk.Frame(c, style="Plano.TFrame")
        linha_l.pack(fill="x", pady=(6, 0))
        ttk.Button(linha_l, text="Escolher imagem…", command=self.escolher_logo).pack(side="left")
        ttk.Button(linha_l, text="Remover", command=self.remover_logo).pack(side="left", padx=6)
        self.rotulo_logo = ttk.Label(linha_l, text="Logo enviada." if v.get("tem_logo") == "1" else "Nenhuma logo enviada.",
                                     style="CardSuave.TLabel")
        self.rotulo_logo.pack(side="left", padx=6)

        q, c = quadro(geral, "Este computador")
        q.pack(fill="x", pady=6)
        ttk.Label(c, text="Tema, cores, fundo, ponto→vírgula, conexão e lembretes ficam em Ferramentas > "
                  "Configurações locais (valem só para este computador).", style="CardSuave.TLabel", wraplength=480).pack(anchor="w")
        ttk.Button(c, text="Abrir configurações locais", command=self.abrir_locais).pack(anchor="w", pady=(6, 0))

        q, c = quadro(impressao, "Impressoras deste computador")
        q.pack(fill="x", pady=6)
        ttk.Button(c, text="Procurar impressoras", command=self.procurar_impressoras).pack(anchor="w")
        self.rotulo_impressoras = ttk.Label(c, text="Clique para ver as impressoras que o computador reconhece.",
                                            style="CardSuave.TLabel", wraplength=480, justify="left")
        self.rotulo_impressoras.pack(anchor="w", pady=(6, 0))

        q, c = quadro(impressao, "Pedido da venda")
        q.pack(fill="x", pady=6)
        ttk.Label(c, text="Papel", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Combobox(c, textvariable=self.var_papel_pedido, state="readonly", width=28, values=list(PAPEIS)).grid(
            row=1, column=0, sticky="w", padx=(0, 16))
        ttk.Label(c, text="Margem das folhas (mm)", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Spinbox(c, from_=5, to=40, textvariable=self.var_margem_imp, width=6).grid(row=1, column=1, sticky="w")
        ttk.Label(c, text="A margem vale para o pedido e para o recibo. Impressoras costumam cortar até 5 mm da borda: "
                  "15 mm é seguro.", style="CardSuave.TLabel", wraplength=480).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        q, c = quadro(impressao, "Recibo")
        q.pack(fill="x", pady=6)
        ttk.Label(c, text="Papel", style="CardSuave.TLabel").pack(anchor="w")
        ttk.Combobox(c, textvariable=self.var_papel, state="readonly", width=22, values=list(PAPEIS)).pack(anchor="w")
        q, c = quadro(impressao, "Várias etiquetas por folha")
        q.pack(fill="x", pady=6)
        ttk.Label(c, text="Etiquetas de produto e de endereço, em grade na folha A4, sem desperdiçar papel: "
                  "menu Relatórios > Etiquetas.", style="CardSuave.TLabel", wraplength=480).pack(anchor="w")

        q, c = quadro(pagamento, "Pagamento (F2 na venda)")
        q.pack(fill="x", pady=6)
        for col, (chave, rotulo) in enumerate((("taxa_credito", "Taxa crédito %"), ("taxa_debito", "Taxa débito %"),
                                               ("taxa_pix", "Taxa Pix %"))):
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").grid(row=0, column=col, sticky="w", padx=(0, 10))
            ttk.Entry(c, textvariable=self.var_taxas[chave], width=9).grid(row=1, column=col, sticky="w", padx=(0, 10))
        for col, (chave, rotulo) in enumerate((("pix_chave", "Chave Pix (QR)"), ("pix_nome", "Nome do recebedor"),
                                               ("pix_cidade", "Cidade"))):
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").grid(row=2, column=col, sticky="w", padx=(0, 10), pady=(8, 0))
            ttk.Entry(c, textvariable=self.var_taxas[chave], width=18).grid(row=3, column=col, sticky="ew", padx=(0, 10))

        self.contas_pix = {"Automática (só há uma)": ""}
        with contextlib.suppress(ErroApi):  # sem permissão no bancário: fica a escolha que já estava
            self.contas_pix |= {x["nome"]: str(x["id"]) for x in app.api.contas_bancarias(ativas=True)}
        atual = str(v.get("pix_conta_id", "") or "")
        self.var_conta_pix = tk.StringVar(value=next((n for n, i in self.contas_pix.items() if i == atual), ""))
        ttk.Label(c, text="Conta bancária que recebe Pix, depósito e transferência", style="CardSuave.TLabel").grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Combobox(c, textvariable=self.var_conta_pix, state="readonly", width=34, values=list(self.contas_pix)).grid(
            row=5, column=0, columnspan=3, sticky="w")

        q, c = quadro(pagamento, "Cartões e Pix: quando o dinheiro cai")
        q.pack(fill="x", pady=6)
        for col, (chave, rotulo) in enumerate((("cartao_dias_debito", "Dias p/ cair o débito (0 = no dia)"), ("cartao_dias_credito", "Dias p/ cair o crédito (0 = no dia)"),
                                               ("cartao_taxa_op_debito", "Taxa da maquininha, débito %"),
                                               ("cartao_taxa_op_credito", "Taxa da maquininha, crédito %"))):
            linha, coluna = 2 * (col // 2), col % 2  # duas por linha: os títulos cabem inteiros
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").grid(row=linha, column=coluna, sticky="w", padx=(0, 16),
                                                                     pady=(6 if linha else 0, 0))
            ttk.Entry(c, textvariable=self.var_taxas[chave], width=9).grid(row=linha + 1, column=coluna, sticky="w", padx=(0, 16))
        ttk.Label(c, text="Opcional. Se não souber, deixe 0: as vendas aparecem na data em que foram feitas e você marca quando conferir na maquininha. Não muda o preço cobrado do cliente.",
                  style="CardSuave.TLabel", wraplength=480).grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Checkbutton(c, text="Taxa e prazo por bandeira (Cadastro > Cartões e bandeiras)", variable=self.var_por_bandeira).grid(
            row=5, column=0, columnspan=4, sticky="w", pady=(8, 0))

        q, c = quadro(backup, "Backup")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Sugerir backup ao fechar o programa", variable=self.var_sugerir).pack(anchor="w", pady=(0, 6))
        local = self.app.neste_servidor()
        ttk.Label(c, text="O backup tem programa próprio, separado do sistema: lá você faz a cópia, restaura e escolhe "
                  "a hora do backup automático, a pasta e a senha." if local else
                  "Os dados ficam no servidor, então o backup é feito lá. Daqui você pede, e ele faz na hora. Para restaurar ou "
                  "mudar a hora, a pasta e a senha, use o OpenSAC Vault no computador servidor.", style="CardSuave.TLabel", wraplength=480).pack(anchor="w")
        ttk.Button(c, text="Abrir programa de backup" if local else "Pedir backup ao servidor",
                   command=lambda: self.app.fazer_backup(self)).pack(anchor="w", pady=(6, 0))
        ttk.Button(c, text="❓ Ajuda sobre estas opções", command=lambda: abrir_ajuda(self.app, topico="regras")).pack(anchor="w", pady=(6, 0))

        q, c = quadro(produtos, "Compras")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Desbloqueio: usar o custo da última compra, sem custo médio",
                        variable=self.var_custo_ultima).pack(anchor="w")
        ttk.Checkbutton(c, text="Preço de venda acompanha o custo (mesma margem)",
                        variable=self.var_compra_venda).pack(anchor="w")
        ttk.Checkbutton(c, text="Permitir compra com preço zerado (brinde, doação)", variable=self.var_preco_zero).pack(anchor="w")
        ttk.Checkbutton(c, text="Frete à parte: concluir junto com a compra\n(vira conta a pagar da transportadora, sozinho)",
                        variable=self.var_frete_auto).pack(anchor="w")

        q, c = quadro(produtos, "Conferência de mercadoria")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Desbloqueio: permitir digitar a quantidade\n(inteira ou por peso; no original cada leitura conta 1)",
                        variable=self.var_conf_qtd).pack(anchor="w")

        q, c = quadro(produtos, "Produtos vinculados ao vendedor")
        q.pack(fill="x", pady=6)
        ttk.Checkbutton(c, text="Desbloqueio: produto sem nenhum vendedor\nvinculado aparece para todos os vendedores",
                        variable=self.var_sem_vinculo).pack(anchor="w")

        q, c = quadro(produtos, "Unidades de medida")
        q.pack(fill="x", pady=6)
        ttk.Label(c, text="Unidades (separadas por vírgula)", style="CardSuave.TLabel").pack(anchor="w")
        ttk.Entry(c, textvariable=self.var_unidades).pack(fill="x")
        ttk.Checkbutton(c, text="Produto: unidade só desta lista\n(desligado: digita qualquer uma, como no original)",
                        variable=self.var_unid_lista).pack(anchor="w", pady=(6, 0))
        ttk.Checkbutton(c, text="Produto: Comissão, Fabricante e Grupo obrigatórios\n(como no original; desligado: podem ficar em branco)",
                        variable=self.var_prod_obrig).pack(anchor="w", pady=(6, 0))
        self.ir("Geral")
        self.bind("<Escape>", lambda _e: self.destroy())


    def ir(self, pagina: str) -> None:
        """Mostra só a página escolhida na árvore (as outras ficam montadas, escondidas)."""
        for nome, frame in self.paginas.items():
            if nome != pagina:
                frame.pack_forget()
        self.paginas[pagina].pack(fill="both", expand=True)
        self.titulo.config(text=pagina)
        if self.arvore.selection() != (pagina,):
            self.arvore.selection_set(pagina)

    def procurar_impressoras(self) -> list[dict]:
        """Mostra as impressoras que o computador enxerga e o papel que parece certo para cada uma (é só um palpite)."""
        from opensac_terminal import impressoras
        achadas = impressoras.listar()
        if not achadas:
            self.rotulo_impressoras.config(text="Nenhuma impressora encontrada. Instale o driver e tente de novo.")
            return achadas
        nome = {k: p["nome"] for k, p in _CAT.items()}
        linhas = [f"• {i['nome']}{' (padrão)' if i['padrao'] else ''} — papel provável: {nome[impressoras.papel_provavel(i['nome'])]}"
                  for i in achadas]
        self.rotulo_impressoras.config(text="\n".join(linhas) + "\nO tamanho do papel você confirma nas opções abaixo.")
        return achadas

    def escolher_logo(self):
        from tkinter import filedialog

        from opensac_terminal import imagens
        arq = filedialog.askopenfilename(parent=self, title="Logo da empresa",
                                         filetypes=[("Imagens", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"), ("Todos", "*.*")])
        if not arq:
            return
        try:
            tela, imp = imagens.preparar_logo(arq)
            self.app.api.enviar_logo(tela, imp)
        except (imagens.ErroImagem, ErroApi) as e:
            messagebox.showerror("Logo", str(e), parent=self)
            return
        self.rotulo_logo.config(text="Logo enviada. Ela aparece no menu na próxima vez que entrar.")

    def remover_logo(self):
        try:
            self.app.api.remover_logo()
        except ErroApi as e:
            messagebox.showerror("Logo", str(e), parent=self)
            return
        self.rotulo_logo.config(text="Nenhuma logo enviada.")

    def abrir_locais(self):
        from opensac_terminal.telas.config_local import JanelaConfigLocal
        return JanelaConfigLocal(self.app)

    def _pagina_boleto(self, pagina, v: dict):
        """Configurações gerais > Boleto bancário (como no original). Os dados do banco ficam em Cadastro > Cobranças."""
        self.var_boleto = {}
        q, c = quadro(pagina, "Impressão do boleto")
        q.pack(fill="x", pady=(0, 6))
        for chave, rotulo, opcoes in ESCOLHAS_BOLETO:
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").pack(anchor="w", pady=(4, 0))
            self.var_boleto[chave] = (tk.StringVar(value=opcoes.get(v.get(chave, ""), next(iter(opcoes.values())))), opcoes)
            ttk.Combobox(c, textvariable=self.var_boleto[chave][0], values=list(opcoes.values()), state="readonly",
                         width=34).pack(anchor="w")
        self._marcas_e_textos(pagina, "Textos do boleto (até 80 letras cada)", (), TEXTOS_BOLETO)
        ttk.Label(pagina, text="Agência, conta, carteira e convênio de cada banco: Cadastro > Cobranças bancárias.",
                  style="Suave.TLabel", wraplength=480).pack(anchor="w", pady=(4, 0))

    def _marcas_e_textos(self, pagina, titulo, marcas, textos):
        q, c = quadro(pagina, titulo)
        q.pack(fill="x", pady=6)
        for chave, rotulo in marcas:
            ttk.Checkbutton(c, text=rotulo, variable=self.var_marcas[chave]).pack(anchor="w", pady=(0, 2))
        for chave, rotulo in textos:
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").pack(anchor="w", pady=(6, 0))
            ttk.Entry(c, textvariable=self.var_textos_doc[chave]).pack(fill="x")

    def salvar(self) -> bool:
        try:
            self.valores = self.app.api.salvar_configuracoes({
                "empresa_nome": self.var_empresa.get().strip() or "OpenSAC",
                "venda_imprimir_ao_concluir": self.var_imprimir.get(),
                "pdv_imprimir_ao_concluir": self.var_imprimir_pdv.get(),
                "venda_nova_apos_concluir": self.var_nova.get(),
                "venda_exige_vendedor": self.var_exige.get(),
                "venda_leitor_automatico": self.var_leitor.get(),
                "venda_sem_estoque": self.var_sem_estoque.get(),
                "caixa_obrigatorio": self.var_caixa.get(),
                "caixa_troco_padrao": self.var_troco.get().strip() or "0",
                "servidor_bandeja": self.var_bandeja.get(),
                "notificacao_hora_resumo": self.var_resumo.get().strip() or "08:00",
                "casas_preco": self.var_casas.get(),
                "casas_custo": self.var_casas_custo.get(),
                "markup_tipo": MARKUP_TIPO.get(self.var_mk_tipo.get(), "multiplicador"),
                "markup_ao_mudar_custo": MARKUP_CUSTO.get(self.var_mk_custo.get(), "perguntar"),
                "recibo_papel": PAPEIS[self.var_papel.get()],
                "pedido_papel": PAPEIS[self.var_papel_pedido.get()],
                "impressao_margem_mm": self.var_margem_imp.get().strip(),
                "promocoes_excluir_vencidas": self.var_promo.get(),
                "pessoa_exige_documento": self.var_exige_doc.get(),
                "pessoa_unificar_diferentes": self.var_unif_dif.get(),
                "textos_maiusculos": self.var_maiusculas.get(),
                "textos_limite_original": self.var_limite_txt.get(),
                "backup_sugerir_ao_sair": self.var_sugerir.get(),
                "moeda_singular": self.var_moeda[0].get().strip(),
                "moeda_plural": self.var_moeda[1].get().strip(),
                "balanca_formato": self.var_balanca.get(),
                "pwa_origens": self.var_pwa.get().strip(),
                "pagamento_dividido": MODOS_DIVIDIDO.get(self.var_dividido.get(), "original"),
                "venda_desconto_maximo": self.var_desc_max.get().strip(),
                "juros_padrao": self.var_juros.get().strip(),
                "crediario_parcelas": self.var_cred_parc.get().strip(),
                "crediario_prazo_inicial": self.var_cred_prazo.get().strip(),
                "crediario_intervalo": self.var_cred_inter.get().strip(),
                "crediario_alterar": self.var_cred_alt.get(),
                "crediario_mostrar_situacao": self.var_cred_sit.get(),
                "lista_unidades": self.var_unidades.get().strip(),
                "produto_unidade_da_lista": self.var_unid_lista.get(),
                "produto_obrigatorios": self.var_prod_obrig.get(),
                **{k: var.get().strip() for k, var in self.var_dados.items()},
                "cartao_por_bandeira": self.var_por_bandeira.get(),
                "relatorio_limitar": self.var_rel_limitar.get(), "relatorio_tabelas_sem_limite": self.var_rel_tabelas.get(),
                "compra_custo_ultima": self.var_custo_ultima.get(),
                "compra_atualizar_preco_venda": self.var_compra_venda.get(),
                "compra_frete_automatico": self.var_frete_auto.get(),
                "conferencia_quantidade": self.var_conf_qtd.get(),
                "produto_sem_vinculo_para_todos": self.var_sem_vinculo.get(),
                "compra_preco_zerado": self.var_preco_zero.get(),
                **{k: var.get() for k, var in self.var_marcas.items()},
                **{k: var.get().strip() for k, var in self.var_textos_doc.items()},
                **{k: next((c for c, n in ops.items() if n == var.get()), "") for k, (var, ops) in self.var_boleto.items()},
                "relatorio_max_linhas": self.var_rel_max.get().strip().replace(".", ""),
                **{k: var.get().strip() for k, var in self.var_taxas.items()},
                **({"pix_conta_id": self.contas_pix[self.var_conta_pix.get()]} if self.var_conta_pix.get() in self.contas_pix else {}),
            })
        except ErroApi as e:
            messagebox.showerror("Configurações", str(e), parent=self)
            return False
        self.app.configs = self.valores
        ler_casas(self.valores)
        if getattr(self.app, "prefs", None) is not None:  # vale já, sem entrar de novo
            self.app.prefs.update({k: self.valores[k] for k in self.app.prefs if k in self.valores})
        messagebox.showinfo("Configurações", "Configurações salvas.", parent=self)
        return True



class JanelaJanelas(Janela):
    """Ferramentas > Janelas (Ctrl+Alt+J), como no original: lista as telas abertas e traz a escolhida para a frente."""
    AJUDA = "atalhos"

    def __init__(self, app):
        super().__init__(app, "Janelas", "420x320")
        self.abertas = [app] + [w for w in app.winfo_children() if isinstance(w, tk.Toplevel) and w is not self and w.winfo_viewable()]
        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=12)
        botoes_ok_cancelar(rodape, self.escolher, self.destroy)
        q, c = quadro(self)
        q.pack(fill="both", expand=True, padx=12, pady=(12, 0))
        self.grade = montar_grade(c, [("titulo", "Telas abertas", 340, "w", True)])
        self.grade.pack(fill="both", expand=True)
        for n, w in enumerate(self.abertas):
            self.grade.insert("", "end", iid=str(n), values=(w.title(),))
        self.grade.selection_set("0")
        self.grade.focus("0")
        self.grade.focus_set()
        self.grade.bind("<Double-1>", lambda _e: self.escolher())
        self.grade.bind("<Return>", lambda _e: self.escolher())
        self.bind("<Escape>", lambda _e: self.destroy())

    def escolher(self):
        sel = self.grade.selection()
        if not sel:
            return None
        janela = self.abertas[int(sel[0])]
        self.destroy()
        if janela.winfo_exists():
            janela.deiconify()
            janela.lift()
            janela.focus_force()
        return janela


class JanelaAtalhos(Janela):
    AJUDA = "atalhos"
    def __init__(self, app):
        super().__init__(app, "Teclas de atalho", "560x460")
        texto = tk.Text(self, wrap="word", relief="flat", background=COR["card"], font=(app.familia, 10), padx=14, pady=10)
        for grupo, itens in ATALHOS:
            texto.insert("end", grupo + "\n", "t")
            for tecla, acao in itens:
                texto.insert("end", f"   {tecla}   —   {acao}\n")
            texto.insert("end", "\n")
        texto.tag_configure("t", font=(app.familia, 10, "bold"), foreground=COR["acento"])
        texto.config(state="disabled")
        texto.pack(fill="both", expand=True, padx=12, pady=12)
