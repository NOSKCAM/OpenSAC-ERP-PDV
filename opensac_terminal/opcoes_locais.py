"""Opções das Configurações locais (valem só para este computador).

Cada página é uma lista de blocos descritos como dados; a janela desenha os blocos e as telas leem o valor com
`opcao(chave)`. Só entra aqui opção que de fato muda alguma coisa no programa.
Blocos:
  ("checks", título|None, colunas, [(chave, rótulo, padrão), ...])
  ("radio",  título, chave, [(valor, rótulo), ...], padrão)
  ("texto",  rótulo, chave, padrão, largura)
  ("nota",   texto)
"""
from opensac_core.bobina import CAMPOS_BOBINA
from opensac_core.dinheiro import num_txt
from opensac_terminal.telas.base import ler_config

COLUNAS_PRODUTO = [  # colunas extras dos itens (venda, orçamento, devolução): chave do produto, rótulo, largura, âncora
    ("codigo_barras", "Código barras", 120, "w"), ("referencia", "Referência", 90, "w"), ("ncm", "NCM", 80, "w"),
    ("localizacao", "Localização", 90, "w"), ("custo", "Preço custo", 95, "e"), ("comissao", "Comissão", 80, "e"),
    ("fabricante", "Fabricante", 110, "w"), ("markup", "Markup", 75, "e"), ("st_icms", "ST e ICMS", 90, "w"),
    ("unit_desconto", "Unit. com desc.", 95, "e"),  # preço unitário já com o desconto da linha
]
_ROT = {c: r for c, r, _l, _a in COLUNAS_PRODUTO}


def _exibir(prefixo: str, chaves: list[str], marcadas: tuple = ()) -> tuple:
    return ("checks", "Exibir na tela", 3, [(f"{prefixo}_col_{c}", _ROT[c], c in marcadas) for c in chaves])


def _relatorio(prefixo: str) -> list:
    return [
        ("radio", "Imprimir no código do item", f"{prefixo}_imprimir", [("codigo", "Código"), ("codigo_barras", "Código barras"),
                                                                       ("referencia", "Referência")], "codigo"),
        ("radio", "Ordenar itens por", f"{prefixo}_ordem", [("inclusao", "Inclusão"), ("codigo", "Código"),
                                                           ("descricao", "Descrição")], "inclusao"),
        ("checks", "Cabeçalho do pedido impresso", 1, [
            (f"{prefixo}_rel_empresa_doc", "CPF/CNPJ e IE da empresa", False),
            (f"{prefixo}_rel_empresa_end", "Endereço e telefone da empresa", True),
            (f"{prefixo}_rel_data_hora", "Data e hora da impressão", True),
            (f"{prefixo}_rel_cliente_doc", "CPF/CNPJ e IE do cliente", True),
            (f"{prefixo}_rel_cliente_end", "Endereço do cliente", True),
            (f"{prefixo}_rel_cliente_email", "E-mail do cliente", True),
            (f"{prefixo}_rel_assinatura", "Local para assinatura", True),
            (f"{prefixo}_compacto", "Reduzir o espaçamento entre linhas", False)]),
        ("checks", "Pedido em bobina (impressão direta)", 2, [
            (f"{prefixo}_bob_empresa_doc", "CPF/CNPJ da empresa", False),
            (f"{prefixo}_bob_empresa_end", "Endereço da empresa", True), (f"{prefixo}_bob_empresa_email", "E-mail da empresa", True),
            (f"{prefixo}_bob_empresa_fone", "Telefone da empresa", True), (f"{prefixo}_bob_data_hora", "Data e hora atual", True),
            (f"{prefixo}_bob_cliente_end", "Endereço do cliente", True), (f"{prefixo}_bob_cliente_fone", "Telefone do cliente", True),
            (f"{prefixo}_bob_cliente_email", "E-mail do cliente", True),
            (f"{prefixo}_bob_assinatura", "Assinatura (só no crediário)", True)]),
    ]


def _papel(prefixo: str, com_geral: bool = False) -> list:
    """Tamanho do papel (A4, Carta ou personalizado em mm), como no original."""
    escolhas = [("a4", "A4 (210 × 297 mm)"), ("carta", "Carta (215,9 × 279,4 mm)"), ("personalizado", "Personalizado")]
    if com_geral:
        escolhas.insert(0, ("geral", "O das Configurações gerais (Impressão)"))
    return [("radio", "Tamanho do papel", f"{prefixo}_papel", escolhas, "geral" if com_geral else "a4"),
            ("texto", "Personalizado: largura (mm)", f"{prefixo}_larg", "210", 6),
            ("texto", "Personalizado: altura (mm)", f"{prefixo}_alt", "297", 6)]


def _ajuste_pre(prefixo: str) -> list:
    return [("texto", "Pré-impresso: mover para a direita (mm, pode ser negativo)", f"{prefixo}_dx", "0", 6),
            ("texto", "Pré-impresso: mover para baixo (mm, pode ser negativo)", f"{prefixo}_dy", "0", 6)]


TODAS = ["codigo_barras", "referencia", "ncm", "localizacao", "custo", "st_icms", "comissao", "fabricante", "markup", "unit_desconto"]

PAGINAS: list[tuple[str, str | None, list | None]] = [
    ("Geral", None, [
        ("checks", None, 1, [
            ("ponto_para_virgula", "Converter ponto do teclado numérico para vírgula", False),
            ("enter_avanca", "Enter passa para o próximo campo (desligado: só o Tab, como no original)", False),
            ("ordenar_cabecalho", "Ordenar dados ao clicar no cabeçalho de uma coluna", False),
            ("lembrar_janelas", "Lembrar o tamanho das janelas, a largura e a ordem das colunas", True),
            ("janelas_repetidas", "Permitir a mesma tela mais de uma vez", False),
            ("aviso_backup", "Exibir aviso de backup desatualizado (recomendado)", True),
            ("cep_automatico", "Pesquisar o endereço sozinho ao digitar o CEP (usa a internet)", False),
            ("hora_ajustar", "Ajustar a data/hora deste computador com a do servidor ao entrar", False),
            ("hora_bloquear", "Bloquear se a hora diferir mais de 30 min da do servidor", True),
            ("dica_iniciar", "Exibir uma dica ao entrar", True),
            ("menu_manual", "Exibir o ícone do manual na janela principal", True),
            ("receber_impressoes", "Imprimir aqui o que for pedido pelo app de celular", True),
            ("aceitar_remoto", "Aceitar acesso remoto pedido pelo celular do admin", True)]),
        ("nota", "O ponto vira vírgula ao abrir o OpenSAC de novo."),
    ]),
    ("Aparência", None, None),
    ("Produtos", None, [
        ("checks", "Campos opcionais ao localizar (busca de produto)", 3, [
            ("prod_loc_codigo_barras", "Código de barras", True), ("prod_loc_referencia", "Referência", True),
            ("prod_loc_fabricante", "Fabricante", True), ("prod_loc_estoque", "Estoque", True),
            ("prod_loc_localizacao", "Localização", True), ("prod_loc_grupo", "Grupo", True), ("prod_loc_ncm", "NCM", True),
            ("prod_loc_custo", "Preço de custo", True), ("prod_loc_comissao", "Comissão", True),
            ("prod_loc_ativo", "Ativo (mostra “inativo”)", True)]),
        ("radio", "Procurar produto (campo de busca)", "prod_busca_modo",
         [("tudo", "Código e descrição juntos"), ("codigo", "Só código / barras / referência"), ("descricao", "Só descrição")], "tudo"),
        ("checks", None, 1, [("prod_busca_colunas", "Sugestões em colunas, com o digitado em negrito", False),
                             ("prod_sugestao_completa", "Sugestões ao digitar: mostrar os campos marcados acima", False)]),
        ("texto", "Valor padrão no produto novo: ST (situação tributária)", "prod_padrao_st", "", 8),
        ("texto", "Valor padrão no produto novo: ICMS (%)", "prod_padrao_icms", "", 8),
        ("texto", "Valor padrão no produto novo: comissão (%)", "prod_padrao_comissao", "", 8),
        ("texto", "Título das etiquetas de produtos", "prod_titulo_etiqueta", "", 30),
        ("checks", None, 1, [("prod_gerar_barras", "Gerar código de barras interno (começa com 2) se ficar vazio ao salvar", False)]),
        ("checks", None, 1, [("prod_abrir_novo", "Ao abrir Produtos, começar um produto novo\n"
                              "(desligado: mostra o último cadastrado)", True)]),
    ]),
    ("Pessoas", None, [
        ("checks", "Campos opcionais ao localizar (…)", 3, [
            ("pes_loc_nome_usual", "Nome usual", True), ("pes_loc_documento", "CPF/CNPJ", True),
            ("pes_loc_ie", "RG / Insc. estadual", True), ("pes_loc_im", "Inscrição municipal", True),
            ("pes_loc_telefones", "Telefones", True), ("pes_loc_emails", "E-mail", True),
            ("pes_loc_localidade", "Localidade", True), ("pes_loc_endereco", "Logradouro e nº", True),
            ("pes_loc_complemento", "Complemento", True), ("pes_loc_bairro", "Bairro", True), ("pes_loc_cep", "CEP", True),
            ("pes_loc_uf", "UF", True), ("pes_loc_pais", "País", True),
            ("pes_loc_vinculado", "Vendedor vinculado", True), ("pes_loc_funcao", "Função", True),
            ("pes_loc_ativo", "Ativo", False)]),
        ("checks", None, 1, [("pes_busca_lista", "Cliente/vendedor: lista ao digitar nome, código, CPF ou telefone", False)]),
        ("radio", "Tipo padrão no cadastro novo", "pes_tipo_padrao", [("Física", "Física"), ("Jurídica", "Jurídica")], "Física"),
    ]),
    ("Bobina", None, [
        ("checks", None, 1, [("bob_ativo", "Imprimir o pedido direto na impressora de bobina (sem PDF)", False)]),
        ("texto", "Porta ou impressora", "bob_porta", "", 34),
        ("nota", "Ex.: COM1 (serial), LPT1, \\\\PC\\Impressora (compartilhada) ou o nome da impressora no Windows (USB)."),
        ("radio", "Largura do papel", "bob_largura", [("80", "80 mm (48 letras)"), ("58", "58 mm (32 letras)")], "80"),
        ("texto", "Velocidade (só porta COM)", "bob_velocidade", "115200", 9),
        ("texto", "Avanço do papel antes do corte (linhas)", "bob_avanco", "5", 4),
        ("checks", "Opções", 1, [("bob_sem_acentos", "Substituir caracteres acentuados (ã → a)", True),
                                 ("bob_cortar", "Cortar o papel após cada cupom", True),
                                 ("bob_gaveta", "Abrir a gaveta após a impressão", False)]),
        ("texto", "Vias de cada cupom", "bob_vias", "1", 4),
        ("texto", "Comando de início (ASCII decimal, ex.: 27,64)", "bob_cmd_inicio", "", 24),
        ("texto", "Comando para separar as vias", "bob_cmd_copias", "", 24),
        ("texto", "Comando de fim de impressão", "bob_cmd_fim", "", 24),
        ("botoes", [("🖨 Imprimir teste", "testar_bobina"), ("Abrir gaveta", "abrir_gaveta")]),
    ]),
    ("Conexão", None, None),
    ("Internet", None, [
        ("checks", None, 1, [("proxy_usar", "Usar um servidor proxy para acessar a internet", False)]),
        ("texto", "Servidor proxy", "proxy_servidor", "", 30),
        ("texto", "Porta", "proxy_porta", "", 8),
        ("texto", "Usuário (se o proxy pedir)", "proxy_usuario", "", 24),
        ("senha", "Senha do proxy", "proxy_senha", 24),
        ("nota", "O servidor do OpenSAC (rede da loja) nunca passa pelo proxy. Vale ao abrir o OpenSAC de novo."),
    ]),
    ("Teste de conexão", "Internet", None),
    ("E-mail", "Conexão", [
        ("texto", "Servidor de envio (SMTP), ex.: smtp.gmail.com", "smtp_servidor", "", 34),
        ("radio", "Segurança", "smtp_seguranca", [("starttls", "STARTTLS (587)"), ("ssl", "SSL/TLS (465)"),
                                                  ("nenhuma", "Nenhuma (25)")], "starttls"),
        ("texto", "Porta (vazio = a da segurança escolhida)", "smtp_porta", "", 8),
        ("checks", None, 1, [("smtp_autenticar", "O servidor exige conta e senha", True)]),
        ("texto", "Conta (usuário, normalmente o próprio e-mail)", "smtp_usuario", "", 34),
        ("senha", "Senha (no Gmail/Outlook, uma “senha de app”)", "smtp_senha", 24),
        ("texto", "E-mail do remetente (vazio = a conta)", "smtp_remetente", "", 34),
        ("texto", "Nome que aparece para quem recebe", "smtp_nome", "", 34),
        ("texto", "Cópia oculta para (separe com ponto e vírgula)", "smtp_copia_oculta", "", 34),
        ("botoes", [("✉ Testar a conta", "testar_email"), ("✉ Enviar e-mail de teste…", "enviar_teste_email")]),
        ("nota", "A senha fica protegida neste computador. Cada computador usa a sua própria conta de e-mail."),
    ]),
    ("Lembretes", None, None),
    ("Orçamentos", None, [
        _exibir("orc", TODAS),
        ("checks", None, 1, [("orc_so_com_estoque", "Localizar somente produtos com estoque", False),
                             ("orc_aviso_minimo", "Exibir aviso de estoque abaixo do mínimo", True),
                             ("orc_sem_descricao", "Permitir orçamento sem descrição dos itens (pergunta ao imprimir)", False)]),
    ]),
    ("Relatórios do orçamento", "Orçamentos", _relatorio("orc")),
    ("Vendas", None, [
        _exibir("ven", TODAS, ("comissao",)),
        ("checks", None, 1, [("ven_so_com_estoque", "Localizar somente produtos com estoque", False),
                             ("ven_aviso_minimo", "Exibir aviso de estoque abaixo do mínimo", True),
                             ("ven_aviso_preco", "Sempre exibir aviso de preço diferente do de tabela", True),
                             ("ven_abertas_localidade", "Exibir localidade do cliente na tela de vendas abertas", False),
                             ("ven_nao_concluidas", "Exibir vendas não concluídas ao abrir as Vendas", True),
                             ("ven_obs_contas", "Gravar observações em contas a receber", False),
                             ("ven_desconto_reais", "Desconto do item em R$ (desligado: em %, como no original)", False),
                             ("ven_painel_adicionar", "Painel separado “Adicionar produto” (em vez da linha na lista)",
                              False),
                             ("pagamento_original", "Pagamento como no original (lista Meio de pagamento\n"
                              "e uma janela para cada forma; desligado: janela única)", True)]),
    ]),
    ("Relatórios da venda", "Vendas", _relatorio("ven")),
    ("Devoluções", None, [_exibir("dev", ["codigo_barras", "referencia", "ncm", "localizacao", "fabricante"]),
                          ("checks", None, 1, [("dev_nao_concluidas", "Exibir devoluções não concluídas ao abrir as Devoluções", True)])]),
    ("Compras", None, [_exibir("com", ["codigo_barras", "referencia", "ncm", "localizacao", "fabricante"]),
                       ("checks", None, 1, [("com_nao_concluidas", "Verificar se existem compras não concluídas ao abrir as Compras",
                                             True)])]),
    ("Caixa", None, [
        ("texto", "Número do caixa deste computador (1 a 99)", "caixa_numero", "1", 6),
        ("checks", None, 1, [("caixa_perguntar_abrir", "Ao concluir uma venda com o caixa fechado, perguntar se abre", False),
                             ("caixa_imprimir_fechamento", "Imprimir o resumo ao fechar o caixa", True),
                             ("caixa_devolucao", "Dinheiro devolvido ao cliente (devolução) sai do caixa aberto", True)]),
        ("nota", "Abertura (troco inicial), sangria, suprimento e fechamento ficam em Movimentação > Caixa. "
                 "Para só vender com o caixa aberto, ligue a opção em Configurações gerais."),
    ]),
    ("Contas a receber", None, [
        ("checks", "Exibir na lista", 2, [("cr_obs_venda", "Observações da venda (crediário)", False),
                                          ("cr_bairro", "Bairro do cliente", False)]),
        ("checks", "Observações da venda (como no original)", 1, [
            ("cr_obs_cliente", "Exibir observações da venda nas contas do cliente", False),
            ("cr_obs_recebidas", "Exibir observações da venda nas contas recebidas", False)]),
        ("checks", "Ao receber", 1, [("cr_troco", "Em dinheiro: mostrar a janela de troco", True),
                                     ("cr_parcial_perguntar", "Valor menor: perguntar se a diferença vira conta ou desconto\n"
                                      "(desligado: gera a conta restante, como no original)", False),
                                     ("cr_perguntar_recibo", "Perguntar se imprime o recibo depois de receber", False)]),
    ]),
    ("Duplicata", None, [
        ("texto", "Condição 1 (texto livre impresso na duplicata)", "dup_condicao1", "", 50),
        ("radio", "Condição 2", "dup_condicao2", [("juro", "Juro de mora"), ("mora", "Mora diária"), ("nenhuma", "Nenhuma")], "juro"),
    ]),
    ("Promissória", None, [
        ("radio", "Modelo", "prom_modelo", [("comum", "Papel comum"), ("preimpresso", "Pré-impresso (só os dados)")], "comum"),
        ("radio", "Numeração", "prom_numeracao", [("parcela", "Código da parcela"), ("documento", "Número do documento")],
         "parcela"),
        ("radio", "Praça de pagamento", "prom_praca", [("credor", "Localidade do credor"), ("devedor", "Localidade do devedor")],
         "credor"),
        *_papel("prom"), *_ajuste_pre("prom"),
    ]),
    ("Carnê", None, [
        ("radio", "Modelo de formulário", "car_modelo", [("desenhado", "Desenhado na impressora (com código de barras)"),
                                                        ("simples", "Formulário simples"),
                                                        ("preimpresso", "Formulário pré-impresso (só os dados)")], "desenhado"),
        *_papel("car"), *_ajuste_pre("car"),
    ]),
    ("Recibo", None, _papel("rec", com_geral=True)),
    ("Relatórios", None, [
        ("checks", None, 1, [("rel_zebrada", "Pré-visualização zebrada (linhas intercaladas na tela)", True),
                             ("rel_sem_acentos", "Substituir caracteres acentuados ao imprimir relatórios e pedidos", False)]),
        ("nota", "Na bobina, os acentos, o avanço e os comandos ficam na página Bobina."),
    ]),
]

# o que o OpenSAC traz de novo (desmarcado = como no original); a página “Original × OpenSAC” liga/desliga tudo
NOVIDADES = [
    ("vis_cartoes_totais", "Vendas: totais em cartões no rodapé", False),
    ("vis_situacao_colorida", "Vendas: Situação numa etiqueta colorida", False),
    ("vis_barra_status", "Vendas: barra de status (operador, caixa, nº)", False),
    ("vis_obs_linhas", "Vendas: Observações em duas linhas", False),
    ("prod_busca_colunas", "Produto: lista em colunas ao digitar", False),
    ("pes_busca_lista", "Cliente/vendedor: lista ao digitar o nome", False),
    ("vis_devolvidos", "Vendas: item devolvido em vermelho + detalhes", False),
    ("cr_perguntar_recibo", "Contas: perguntar do recibo depois de receber", False),
    ("cr_parcial_perguntar", "Contas: valor menor pergunta se vira conta ou desconto", False),
    ("ven_desconto_reais", "Vendas: desconto do item em R$ (em vez de %)", False),
    ("ordenar_cabecalho", "Listas: ordenar ao clicar no nome da coluna", False),
    ("cep_automatico", "Pessoas: endereço sozinho ao digitar o CEP (internet)", False),
    ("ponto_para_virgula", "Teclado: ponto do teclado numérico vira vírgula", False),
    ("enter_avanca", "Teclado: Enter passa para o próximo campo", False),
    ("janelas_repetidas", "Janelas: abrir a mesma tela mais de uma vez", False),
]
PAGINAS.append(("Original × OpenSAC", None, [
    ("nota", "Deixe o programa igual ao original com um clique, ou escolha só o que quer manter do OpenSAC."),
    ("botoes", [("Tudo como o original", "tudo_original"), ("Tudo do OpenSAC", "tudo_opensac")]),
    ("checks", "Personalizado (marcado = jeito do OpenSAC)", 1, NOVIDADES),
    ("nota", "Vale ao abrir as janelas de novo. As mesmas opções também aparecem em Geral, Aparência, Produtos e Pessoas."),
]))

# opções desenhadas dentro de páginas próprias (Aparência), fora da lista acima
BLOCOS_APARENCIA = [
    ("radio", "Botões do menu inicial", "menu_botoes", [("normal", "Normal"), ("grande", "Grandes")], "normal"),
    ("checks", "Visual novo (desmarque para ficar como no original)", 1, [
        ("vis_cartoes_totais", "Vendas: totais em cartões no rodapé", False),
        ("vis_situacao_colorida", "Vendas: Situação numa etiqueta colorida", False),
        ("vis_barra_status", "Vendas: barra de status (operador, caixa, nº)", False),
        ("vis_obs_linhas", "Vendas: Observações em duas linhas", False),
        ("vis_devolvidos", "Vendas: item devolvido em vermelho + detalhes", False)]),
]

PADROES: dict = {}
for _nome, _mae, _blocos in [*PAGINAS, ("Aparência", None, BLOCOS_APARENCIA)]:
    for _b in _blocos or []:
        if _b[0] == "checks":
            PADROES.update({c: p for c, _r, p in _b[3]})
        elif _b[0] == "radio":
            PADROES[_b[2]] = _b[4]
        elif _b[0] == "texto":
            PADROES[_b[2]] = _b[3]


def opcao(chave: str, cfg: dict | None = None):
    """Valor da opção neste computador (ou o padrão da tela de configurações)."""
    cfg = ler_config() if cfg is None else cfg
    return cfg.get(chave, PADROES.get(chave))


def colunas_extras(prefixo: str, cfg: dict | None = None) -> list[tuple]:
    """Colunas marcadas em “Exibir na tela” de Vendas/Orçamentos/Devoluções/Compras, na ordem da lista."""
    cfg = ler_config() if cfg is None else cfg
    return [c for c in COLUNAS_PRODUTO if opcao(f"{prefixo}_col_{c[0]}", cfg)]


def valor_coluna(produto: dict, chave: str, brl) -> str:
    if chave == "markup":
        custo = produto.get("custo") or 0
        return f"{produto.get('preco', 0) / custo:.2f}".replace(".", ",") if custo else ""
    if chave == "custo":
        from opensac_terminal.telas.base import brl_custo
        return brl_custo(produto.get("custo") or 0)
    if chave == "unit_desconto":
        return brl(produto["_unit_desconto"]) if produto.get("_unit_desconto") is not None else ""
    if chave == "comissao":
        return f"{num_txt(produto.get('comissao') or 0)}%".replace(".", ",")
    if chave == "st_icms":
        icms = f"{num_txt(produto.get('icms') or 0)}%".replace(".", ",")
        return f"{produto.get('situacao_tributaria') or ''} {icms}".strip()
    return str(produto.get(chave) or "")


def url_proxy(host: str, porta: str = "", usuario: str = "", senha: str = "") -> str:
    """http://usuario:senha@host:porta (usuário e senha só se o proxy pedir; caracteres especiais codificados)."""
    from urllib.parse import quote
    host, porta, usuario = host.strip(), str(porta).strip(), usuario.strip()
    esquema, _, resto = host.rpartition("://")
    conta = f"{quote(usuario, safe='')}:{quote(senha, safe='')}@" if usuario else ""
    return f"{esquema or 'http'}://{conta}{resto}" + (f":{porta}" if porta else "")


def aplicar_proxy(cfg: dict | None = None, servidor_opensac: str = "") -> None:
    """Configura o proxy da internet para os acessos feitos com urllib (teste de conexão, CEP…)."""
    import os
    from urllib.parse import urlparse
    cfg = ler_config() if cfg is None else cfg
    if not opcao("proxy_usar", cfg) or not str(opcao("proxy_servidor", cfg)).strip():
        return
    from opensac_terminal.email_envio import ler_senha
    url = url_proxy(str(opcao("proxy_servidor", cfg)), str(opcao("proxy_porta", cfg)), str(cfg.get("proxy_usuario") or ""),
                    ler_senha(str(cfg.get("proxy_senha") or "")))
    os.environ["HTTP_PROXY"] = os.environ["HTTPS_PROXY"] = url
    sem = {"localhost", "127.0.0.1"}
    if servidor_opensac:
        sem.add(urlparse(servidor_opensac if "://" in servidor_opensac else "http://" + servidor_opensac).hostname or "")
    os.environ["NO_PROXY"] = ",".join(sorted(s for s in sem if s))


def opcoes_pedido(prefixo: str = "ven", cfg: dict | None = None) -> dict:
    """O que a página “Relatórios da venda/orçamento” pede para o pedido impresso."""
    cfg = ler_config() if cfg is None else cfg
    cab = [c for c in ("empresa_doc", "empresa_end", "data_hora", "cliente_doc", "cliente_end", "cliente_email", "assinatura")
           if opcao(f"{prefixo}_rel_{c}", cfg)]
    opcoes = {"imprimir": opcao(f"{prefixo}_imprimir", cfg), "ordem": opcao(f"{prefixo}_ordem", cfg), "cabecalho": cab}
    if opcao(f"{prefixo}_compacto", cfg):
        opcoes["compacto"] = "1"
    return opcoes


def campos_bobina(prefixo: str = "ven", cfg: dict | None = None) -> list[str]:
    """Dados extras do pedido em bobina (Configurações locais > Relatórios da venda > Pedido em bobina)."""
    cfg = ler_config() if cfg is None else cfg
    return [c for c in CAMPOS_BOBINA
            if opcao(f"{prefixo}_bob_{c}", cfg)]


def detalhes_produto(p: dict, cfg: dict | None = None) -> str:
    """Pedaços extras da linha de sugestão de produto (Configurações locais > Produtos > campos ao localizar)."""
    cfg = ler_config() if cfg is None else cfg
    partes = []
    tudo = opcao("prod_sugestao_completa", cfg)  # desligado: a linha é curta (barras, referência e estoque)
    curtos, longos = (("codigo_barras", "barras"), ("referencia", "ref.")), (("fabricante", ""), ("localizacao", "loc."), ("grupo", "grupo"), ("ncm", "NCM"))
    for chave, rotulo in curtos + (longos if tudo else ()):
        if opcao(f"prod_loc_{chave}", cfg) and p.get(chave):
            partes.append(f"{rotulo} {p[chave]}".strip())
    if opcao("prod_loc_estoque", cfg):
        partes.append(f"estoque {num_txt(p.get('estoque') or 0)}")
    if tudo and opcao("prod_loc_custo", cfg) and p.get("custo") is not None:
        partes.append(f"custo {p['custo']:.2f}".replace(".", ","))
    if tudo and opcao("prod_loc_comissao", cfg) and p.get("comissao"):
        partes.append(f"comissão {num_txt(p['comissao'])}%")
    if opcao("prod_loc_ativo", cfg) and not p.get("ativo", 1):
        partes.append("inativo")
    return "".join(" · " + x for x in partes)


def opcoes_bobina(cfg: dict | None = None) -> dict:
    """Configuração da bobina deste computador, já convertida (porta, colunas, velocidade, avanço, acentos, corte, gaveta)."""
    cfg = ler_config() if cfg is None else cfg

    def inteiro(chave: str, padrao: int) -> int:
        try:
            return int(str(opcao(chave, cfg)).strip())
        except ValueError:
            return padrao
    return {"ativo": bool(opcao("bob_ativo", cfg)), "porta": str(opcao("bob_porta", cfg) or "").strip(),
            "colunas": 32 if opcao("bob_largura", cfg) == "58" else 48, "velocidade": inteiro("bob_velocidade", 115200),
            "avanco": inteiro("bob_avanco", 5), "acentos": not opcao("bob_sem_acentos", cfg),
            "cortar": bool(opcao("bob_cortar", cfg)), "gaveta": bool(opcao("bob_gaveta", cfg)),
            "vias": max(1, min(inteiro("bob_vias", 1), 5)), "inicio": str(opcao("bob_cmd_inicio", cfg) or ""),
            "copias": str(opcao("bob_cmd_copias", cfg) or ""), "fim": str(opcao("bob_cmd_fim", cfg) or "")}


def papel_escolhido(prefixo: str, cfg: dict | None = None) -> str:
    """Papel das páginas Carnê/Promissória/Recibo para mandar ao servidor: a4, carta, "LxA" (mm) ou "" (o das gerais)."""
    cfg = ler_config() if cfg is None else cfg
    papel = opcao(f"{prefixo}_papel", cfg)
    if papel == "geral":
        return ""
    if papel == "personalizado":
        return f"{str(opcao(f'{prefixo}_larg', cfg)).strip()}x{str(opcao(f'{prefixo}_alt', cfg)).strip()}".replace(",", ".")
    return papel


def diferenca_de_hora(hora_servidor: str | None, agora=None, limite_min: int = 30) -> str:
    """Texto do problema se o relógio deste computador estiver mais de `limite_min` minutos longe do servidor ("" se ok)."""
    from datetime import datetime
    if not hora_servidor:
        return ""
    try:
        servidor = datetime.fromisoformat(hora_servidor)
    except ValueError:
        return ""
    minutos = abs(((agora or datetime.now()) - servidor).total_seconds()) / 60
    if minutos <= limite_min:
        return ""
    return (f"A hora deste computador está {minutos:.0f} min diferente da do servidor "
            f"({servidor.strftime('%d/%m/%Y %H:%M')}).")


def ajustar_hora(hora_servidor: str | None, definir=None) -> bool:
    """Acerta o relógio deste computador pela hora do servidor (Windows: SetLocalTime). Precisa de permissão do
    Windows para mudar a hora; sem ela (ou fora do Windows) devolve False e vale a comparação de 30 min."""
    import sys
    from datetime import datetime
    try:
        alvo = datetime.fromisoformat(hora_servidor or "")
    except ValueError:
        return False
    if definir is None:
        if not sys.platform.startswith("win"):
            return False
        import ctypes
        from ctypes import wintypes

        class SYSTEMTIME(ctypes.Structure):
            _fields_ = [(n, wintypes.WORD) for n in ("wYear", "wMonth", "wDayOfWeek", "wDay", "wHour", "wMinute",
                                                       "wSecond", "wMilliseconds")]

        def definir(d):
            st = SYSTEMTIME(d.year, d.month, d.isoweekday() % 7, d.day, d.hour, d.minute, d.second, d.microsecond // 1000)
            return bool(ctypes.windll.kernel32.SetLocalTime(ctypes.byref(st)))
    try:
        return bool(definir(alvo.replace(tzinfo=None)))
    except OSError:
        return False


def dica_aleatoria() -> str:
    """Uma frase de algum tópico da Central de ajuda (a dica do dia)."""
    import random

    from opensac_terminal.ajuda import TOPICOS
    frases = [(t["titulo"], f) for t in TOPICOS for b in t["blocos"] if b[0] == "l" for f in b[1] if isinstance(f, str)]
    titulo, frase = random.choice(frases)
    return f"{titulo}: {frase}"


def proximo_barras_interno(existentes) -> str:
    """EAN-13 de uso interno (começa com 2): o próximo número livre depois dos que já existem, com o dígito verificador."""
    usados = [int(b[1:12]) for b in existentes if b and len(b) == 13 and b.isdigit() and b[0] == "2"]
    base = f"2{(max(usados) + 1 if usados else 1):011d}"
    soma = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(base))
    return base + str((10 - soma % 10) % 10)
