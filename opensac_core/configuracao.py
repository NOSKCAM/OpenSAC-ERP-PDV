"""Configurações do sistema (guardadas no banco). Cada uma tem um padrão seguro."""
from opensac_core.dinheiro import num_txt

PADROES = {
    "backup_automatico": "0",     # o usuário liga se quiser
    "backup_pasta": "",           # caminho completo; vazio = pasta "backups" ao lado do banco
    "backup_hora": "22:00",       # hora do backup automático diário
    "backup_manter": "7",         # quantas cópias guardar
    "backup_tecnobyte": "0",      # um arquivo só, que restaura no OpenSAC e no Tecnobyte (opensac_vault/unico.py)
    "backup_criptografado": "0",  # com senha; desligado por padrão
    "ramo": "", "ramo_nome": "", "ramo_servicos": "0",  # opensac_core/ramos.py; vazio = sem ramo, igual ao original
    "empresa_nome": "OpenSAC",
    "empresa_documento": "", "empresa_ie": "",           # CPF/CNPJ e inscrição estadual impressos no pedido (se pedido)
    "empresa_endereco": "", "empresa_telefone": "", "empresa_email": "",
    "venda_imprimir_ao_concluir": "0",   # nosso (no original imprime-se pelo ícone): 1 = imprime o pedido ao concluir em Vendas
    "pdv_imprimir_ao_concluir": "1",     # o mesmo, no PDV (o original não tem PDV)
    "venda_exige_vendedor": "1",         # como no original: sem vendedor não conclui a venda (se houver vendedor cadastrado)
    "venda_nova_apos_concluir": "0",     # nosso: 1 = já abre outra venda com o mesmo vendedor; 0 = fica na venda concluída, como no original
    "venda_leitor_automatico": "1",      # o leitor de código de barras adiciona o produto em qualquer campo da tela de vendas
    "tecnobyte_ativo": "0",              # 1 = o app consulta o Tecnobyte ao vivo e o caixa soma as vendas de lá (só leitura)
    "servidor_bandeja": "0",             # 1 = ícone do servidor perto do relógio do Windows (opensac_server/bandeja.py)
    "tecnobyte_banco": "", "tecnobyte_servidor": "localhost", "tecnobyte_porta": "3050", "tecnobyte_minutos": "5", "tecnobyte_na_hora": "1", "tecnobyte_mao_dupla": "0",
    "textos_limite_original": "1",       # 1 = observações/histórico com o tamanho do original (40, 50 ou 80 letras)
    "textos_maiusculos": "1",            # como no original: cadastros e observações são gravados em MAIÚSCULAS
    "venda_sem_estoque": "0",            # 1 = deixa vender mesmo sem estoque (fica negativo)
    "caixa_obrigatorio": "0",            # 1 = só vende (Vendas e PDV) com o caixa deste computador aberto
    "caixa_troco_padrao": "0",           # troco inicial sugerido ao abrir o caixa
    "venda_desconto_maximo": "100",      # % máximo de desconto por item (100 = sem limite)
    "juros_padrao": "0",                 # % ao mês nas contas a receber/pagar geradas (crediário, compras)
    "crediario_parcelas": "1",           # parcelas que já vêm na tela do crediário
    "crediario_prazo_inicial": "30",     # dias até a 1ª parcela
    "crediario_intervalo": "30",         # dias entre as parcelas (dias corridos, como no original)
    "crediario_alterar": "1",            # 1 = o vendedor pode mudar o número de parcelas na venda
    "crediario_mostrar_situacao": "0",   # como no original (vem desligado): mostra limite e valor em aberto do cliente na tela do crediário
    "crediario_bloquear_limite": "1",    # recusa a prazo acima do limite do cliente (quem tem permissão libera)
    "crediario_bloquear_atraso": "1",    # como no original: recusa a prazo se o cliente tem conta vencida há mais de...
    "crediario_atraso_max": "0",         # ... N dias (0 = qualquer conta vencida). Quem tem permissão libera
    "crediario_dia_fixo": "0",           # 0 = vencimento por intervalo; 1 a 31 = todo mês neste dia (Vencimento > Dia fixo do original)
    "crediario_mesmo_dia": "0",          # nossa: 1 = com 30 e 30 dias, vence sempre no mesmo dia do mês; 0 = dias corridos, como no original
    "pagar_data_futura": "0",            # como no original: 1 = conta a pagar aceita data de pagamento futura
    "devolucao_alterar_data": "0",       # como no original: 1 = a data da devolução pode ser mudada (quem tem a permissão)
    "devolucao_atualizar_data": "0",     # como no original: 1 = devolução guardada, ao concluir, fica com a data do dia
    "crediario_alterar_data_receb": "1", # 1 = a data do recebimento pode ser mudada ao receber uma conta
    "crediario_verificar_orcamento": "0", "crediario_verificar_pedido": "0",  # como no original (desligado): avisa a situação do cliente ao imprimir
    "casas_preco": "2",
    "casas_custo": "4",                  # casas decimais do preço de custo (2 a 4), como no original
    "markup_tipo": "multiplicador",      # como no original: multiplicador (custo × 1,40) | percentual (custo + 40%)
    "markup_ao_mudar_custo": "perguntar",  # como no original, ao mudar o custo no produto: perguntar | preco | markup
    "venda_aviso_cliente_concluir": "0", # como no original (desligado): aviso do cliente também ao concluir a venda
    "venda_aviso_cliente_imprimir": "0", "orcamento_aviso_cliente_imprimir": "0",  # ... e ao imprimir
    "casas_desconto": "2",               # casas decimais do desconto em % (2 a 4), como no original
    "cliente_codigo_min": "0", "cliente_codigo_max": "0",  # autocodificação de clientes (0 e 0 = sem faixa)                  # casas decimais mostradas no preço unitário (2 a 4; ex.: 0,125 por grama)
    "impressao_margem_mm": "15",         # margem das folhas (pedido, recibo), em milímetros
    "carne_layout": "", "promissoria_layout": "", "recibo_layout": "",  # layouts do editor (vazio = modelo padrão)
    "pedido_layout": "",                 # nome de um layout "cupom" desenhado no editor ("" = pedido padrão)
    "pedido_papel": "bobina80",          # a4 | meia | bobina80 | bobina58 (cupom de 80 mm é o mais comum em PDV)
    "recibo_papel": "bobina80",
    "moeda_singular": "real", "moeda_plural": "reais",   # para escrever o total por extenso
    "pagamento_dividido": "original",    # livre | original (1 crediário, só no cliente da venda) | uma (uma forma por venda)
    "pwa_origens": "",                   # endereços (https://…) do app de celular hospedado fora, ex. no Firebase
    "balanca_formato": "desligado",      # desligado | peso | valor (etiqueta de balança que começa com 2)
    "conferencia_quantidade": "0",       # desbloqueio: 1 = na conferência de mercadoria dá para digitar a quantidade (no original cada leitura conta 1)
    "promocoes_excluir_vencidas": "0",   # como no original (desligado): 1 = apaga as promoções com data final antiga
    "backup_sugerir_ao_sair": "1",       # pergunta se quer fazer backup ao fechar o programa
    "taxa_credito": "5",          # % somado ao total no cartão de crédito
    "taxa_debito": "0",
    "taxa_pix": "0",
    "cartao_dias_debito": "0",           # dias até cair o débito (0 = conta na data da venda; só mude se souber o prazo da sua maquininha)
    "cartao_dias_credito": "0",          # dias até cair o crédito (0 = data da venda; parcelas seguintes de 30 em 30 dias)
    "cartao_taxa_op_debito": "0",        # % que a operadora desconta no débito (conciliação; não muda o preço ao cliente)
    "cartao_taxa_op_credito": "0",       # % que a operadora desconta no crédito
    "cartao_por_bandeira": "0",          # 1 = taxa e prazo da maquininha vêm de Cadastro > Cartões e bandeiras
    "tef_integrador": "",                # maquininha pela internet: "" (desligada), smarttef ou tefpos; as chaves não ficam no banco
    "pix_chave": "", "pix_nome": "", "pix_cidade": "",
    "pix_conta_id": "",                  # conta bancária que recebe Pix, depósito e transferência das vendas (vazio = a única ativa)
    "lista_unidades": "UN,PC,CX,FD,PCT,DZ,KG,G,L,ML,M,M2,M3,PAR,KIT,JG,SC,GF,FR,RL",
    "pessoa_unificar_diferentes": "0",   # desbloqueio: unificar cadastros com nome, nome usual ou endereço diferentes
    "pessoa_exige_documento": "0",       # como no original: 1 = pessoa só salva com CPF/CNPJ (estrangeira: o documento de fora)
    "produto_obrigatorios": "1",         # como no original: produto não salva com Comissão, Fabricante ou Grupo em branco
    "produto_unidade_da_lista": "1",     # unidade do produto escolhida da lista acima (0 = digita qualquer uma, como no original)
    "produto_sem_vinculo_para_todos": "0",  # desbloqueio: produto sem nenhum vendedor vinculado aparece para todos os vendedores
    "compra_frete_automatico": "0",      # nosso: concluir a compra já lança o frete à parte como conta a pagar da transportadora
    "compra_custo_ultima": "0",          # desbloqueio: 1 = o custo do produto vira o da última compra, sem a média (0 = custo médio, como no original)
    "compra_atualizar_preco_venda": "0", # como no original: ao concluir a compra, o preço de venda acompanha o custo (mesma margem)
    "compra_preco_zerado": "0",          # como no original: só com isto ligado aceita item de compra com preço zero (brinde, doação)
    "relatorio_limitar": "0",            # como no original: relatório traz todas as linhas; 1 = só as N mais recentes (PC fraco)
    "relatorio_tabelas_sem_limite": "0",  # original: até 5 tabelas de preço lado a lado; 1 = quantas quiser
    "relatorio_max_linhas": "5000",      # usado só com relatorio_limitar = 1
    # Vendas (como no original: tudo desligado por padrão)
    "notificacao_hora_resumo": "08:00",  # hora do aviso "Contas do dia" no celular
    "venda_alterar_data": "0",           # 1 = a data da venda pode ser mudada na tela
    "venda_atualizar_data": "0",         # 1 = venda não concluída/orçamento, ao concluir, fica com a data do dia
    "venda_alterar_preco": "0",          # 1 = preço editável na venda (e só para quem tem a permissão)
    "venda_preco_zerado": "0",
    "venda_bloquear_desc_promo": "0",    # 1 = produto em promoção não aceita desconto nem preço menor (quem altera preço passa)
    "venda_estornar_com_devolucao": "0",  # 1 = estorna a venda que tem devolução (no original, estorna a devolução antes)
    "venda_alterar_comissao": "0",       # 1 = comissão do item mudada na venda (só quem tem a permissão)
    "venda_alterar_st_icms": "0",        # 1 = ST e ICMS do item mudados na venda (só quem tem a permissão)           # 1 = aceita item com preço zero na venda (cortesia)
    "venda_agrupar_itens": "0",          # 1 = itens repetidos com mesmo preço e desconto saem numa linha só no pedido
    "orcamento_agrupar_itens": "0",      # o mesmo, no orçamento
    "orcamento_preco_zerado": "0",       # 1 = aceita item com preço zero no orçamento
    "venda_dados_cheque": "1",           # como no original: venda no cheque pede banco/agência/conta/número e grava em cheques recebidos
    "venda_titulo": "PEDIDO", "orcamento_titulo": "ORÇAMENTO",   # título impresso, com o texto de fábrica do original
    "venda_rodape": "OBRIGADO PELA PREFERÊNCIA", "venda_rodape_bobina": "VOLTE SEMPRE",
    "orcamento_rodape": "OBRIGADO PELA PREFERÊNCIA", "orcamento_rodape_bobina": "VOLTE SEMPRE",
    "venda_rodape_html": "", "orcamento_rodape_html": "",  # rodapé do pedido/orçamento em HTML (Shift+Ctrl+F5)
    # Boleto bancário (Configurações gerais > Boleto bancário, como no manual do original)
    "boleto_modelo": "folha",            # folha = ficha completa desenhada; preimpresso = só os dados, para papel do banco
    "boleto_local_pagamento": "Pagável em qualquer banco até o vencimento",
    "boleto_especie": "DM", "boleto_aceite": "N", "boleto_moeda": "R$",
    "boleto_instrucao1": "", "boleto_instrucao2": "", "boleto_instrucao3": "",
    "boleto_instrucao4": "juro_mora",    # juro_mora = "juros de x% ao mês"; mora_diaria = "mora diária de R$ y"
    "boleto_obs_venda": "nao",           # sempre / perguntar / nao: imprime a observação da venda no boleto
}
BOOLEANAS = {"conferencia_quantidade", "servidor_bandeja", "tecnobyte_na_hora", "tecnobyte_mao_dupla", "tecnobyte_ativo", "pessoa_exige_documento", "cartao_por_bandeira", "backup_automatico", "backup_tecnobyte", "backup_criptografado", "devolucao_atualizar_data", "pdv_imprimir_ao_concluir", "venda_imprimir_ao_concluir", "venda_nova_apos_concluir",
             "venda_exige_vendedor", "venda_sem_estoque", "caixa_obrigatorio", "venda_leitor_automatico", "promocoes_excluir_vencidas",
             "backup_sugerir_ao_sair", "crediario_alterar", "crediario_mostrar_situacao", "relatorio_limitar", "relatorio_tabelas_sem_limite",
             "compra_preco_zerado", "compra_custo_ultima", "compra_frete_automatico", "produto_sem_vinculo_para_todos", "compra_atualizar_preco_venda", "textos_limite_original", "textos_maiusculos", "produto_unidade_da_lista", "produto_obrigatorios", "venda_alterar_data", "venda_atualizar_data",
             "venda_alterar_preco", "venda_preco_zerado", "venda_bloquear_desc_promo", "venda_estornar_com_devolucao", "orcamento_preco_zerado", "venda_dados_cheque",
             "venda_agrupar_itens", "orcamento_agrupar_itens",
             "venda_aviso_cliente_concluir", "venda_aviso_cliente_imprimir", "orcamento_aviso_cliente_imprimir",
             "venda_alterar_comissao", "venda_alterar_st_icms",
             "crediario_bloquear_atraso", "crediario_mesmo_dia", "pagar_data_futura", "devolucao_alterar_data", "crediario_bloquear_limite", "crediario_alterar_data_receb", "crediario_verificar_orcamento", "crediario_verificar_pedido"}
# guardadas no banco, mas nunca devolvidas pela API nem alteradas por definir()
INTERNAS = {"backup_chave", "backup_sal", "backup_ultimo", "backup_unico_tentado", "logo_tela", "logo_impressao", "sac_origem", "primeiros_passos"}


CASAS_DE = {"casas_preco": "preço", "casas_desconto": "desconto", "casas_custo": "preço de custo"}
ESCOLHAS = {"markup_tipo": ("multiplicador", "percentual"), "markup_ao_mudar_custo": ("perguntar", "preco", "markup")}
ESCOLHAS_BOLETO = {"boleto_modelo": ("folha", "preimpresso"), "boleto_instrucao4": ("juro_mora", "mora_diaria", "nenhuma"),
                   "boleto_obs_venda": ("sempre", "perguntar", "nao"), "boleto_aceite": ("N", "S")}


def _garantir(con):
    con.execute("CREATE TABLE IF NOT EXISTS configuracoes (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)")


def todas(con) -> dict:
    _garantir(con)
    r = dict(PADROES)
    r.update({l["chave"]: l["valor"] for l in con.execute("SELECT chave, valor FROM configuracoes")
              if l["chave"] not in INTERNAS})
    r["tem_logo"] = "1" if interna(con, "logo_tela") else "0"
    r["backup_tem_senha"] = "1" if interna(con, "backup_chave") else "0"
    return r


def interna(con, chave: str) -> str | None:
    _garantir(con)
    linha = con.execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,)).fetchone()
    return linha[0] if linha else None


def definir_interna(con, chave: str, valor: str) -> None:
    _garantir(con)
    con.execute("INSERT INTO configuracoes (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
                (chave, valor))
    con.commit()


def normalizar_origens(texto: str) -> str:
    """Lista de endereços do app (PWA) de fora, separados por vírgula/espaço: só https://domínio, sem caminho."""
    from urllib.parse import urlparse

    from opensac_core.servicos import ErroNegocio
    origens = []
    for parte in texto.replace(",", " ").split():
        u = urlparse(parte.strip().rstrip("/"))
        if u.scheme != "https" or not u.hostname or u.path or u.query:
            raise ErroNegocio(f"endereço do app inválido: {parte} (use https://seu-dominio, sem caminho)")
        origem = f"https://{u.hostname}" + (f":{u.port}" if u.port else "")
        if origem not in origens:
            origens.append(origem)
    return ",".join(origens)


def obter(con, chave: str) -> str:
    return todas(con)[chave]


# tamanho de cada texto no banco do original (Firebird); valem enquanto “textos_limite_original” estiver ligada
LIMITES_ORIGINAL = {"venda_obs": (80, "observação da venda"), "compra_obs": (80, "observação da compra"),
                    "compra_nota": (10, "nota da compra (número)"),
                    "conta_obs": (40, "observação da conta"), "cheque_obs": (40, "observação do cheque"),
                    "banco_historico": (50, "histórico do lançamento"), "baixa_obs": (40, "observação"),
                    "caixa_motivo": (50, "observação da sangria ou suprimento"),
                    "devolucao_obs": (80, "observação da devolução"), "inventario_obs": (80, "descrição do inventário"),
                    "conferencia_obs": (80, "observação da conferência")}

# tamanho dos campos de cadastro no banco do original (lido da estrutura do Firebird): para exportar sem cortar nada
LIMITES_CADASTRO = {
    "pessoa": {"nome": 50, "nome_usual": 50, "logradouro": 40, "numero": 6, "complemento": 20, "bairro": 40, "cep": 10,
               "ie": 20, "im": 15, "suframa": 9, "id_estrangeiro": 20, "rg_ie": 20, "telefone": 20, "celular": 20,
               "fax": 20, "email": 50, "aviso": 200},
    "produto": {"codigo": 10, "codigo_barras": 14, "descricao": 50, "unidade": 6, "referencia": 15, "localizacao": 8,
                "complemento": 100, "un_tributavel": 6, "gtin_tributavel": 14, "aviso": 200},
}
# campos que o original grava em maiúsculas (e-mail, aviso e observações da ficha ficam como foram digitados)
CAMPOS_MAIUSCULOS = {
    "pessoa": ("nome", "nome_usual", "ie", "im", "rg_ie", "suframa", "grupo", "logradouro", "numero", "complemento", "bairro", "localidade",
               "uf", "pais", "nome_pai", "nome_mae", "nome_conjuge", "profissao", "local_trabalho"),
    "produto": ("codigo", "referencia", "descricao", "unidade", "complemento", "fabricante", "grupo", "localizacao"),
}
NOMES_CAMPO = {"nome_usual": "apelido", "logradouro": "rua", "numero": "número", "codigo": "código", "descricao": "descrição",
               "codigo_barras": "código de barras", "referencia": "referência", "localizacao": "localização",
               "rg_ie": "RG / IE", "ie": "IE", "im": "IM", "cep": "CEP", "un_tributavel": "unidade tributável",
               "gtin_tributavel": "GTIN tributável", "id_estrangeiro": "documento de estrangeiro"}


def maiusculo(con, texto):
    """O texto em maiúsculas, enquanto “textos_maiusculos” estiver ligada (padrão do original)."""
    return texto.upper() if isinstance(texto, str) and obter(con, "textos_maiusculos") == "1" else texto


def conferir_cadastro(con, tipo: str, dados: dict) -> None:
    """Recusa texto maior que o campo do original (cliente/fornecedor/vendedor = "pessoa", ou "produto"), com a opção ligada.
    Antes, põe em maiúsculas os textos que o original grava assim (muda o próprio `dados`)."""
    from opensac_core.servicos import ErroNegocio
    for campo in CAMPOS_MAIUSCULOS[tipo]:
        if campo in dados:
            dados[campo] = maiusculo(con, dados[campo])
    if tipo == "pessoa" and dados.get("uf"):
        dados["uf"] = conferir_uf(dados["uf"])
    if obter(con, "textos_limite_original") != "1":
        return
    for campo, limite in LIMITES_CADASTRO[tipo].items():
        valor = dados.get(campo)
        if isinstance(valor, str) and len(valor.strip()) > limite:
            raise ErroNegocio(f"o campo {NOMES_CAMPO.get(campo, campo.replace('_', ' '))} pode ter no máximo {limite} letras, "
                              f"como no original (tem {len(valor.strip())}). Para não ter limite, desmarque “Limitar textos ao "
                              "tamanho do original” em Configurações gerais > Geral.")


def conferir_uf(uf) -> str:
    """Sigla do estado. Aceita o nome ("Pernambuco" vira PE); outra coisa é recusada (no Tecnobyte a cidade sumia junto)."""
    from opensac_core.codigos import UFS
    from opensac_core.importar_compra import _sem_acento as sem_acento
    from opensac_core.servicos import ErroNegocio
    texto = sem_acento(str(uf)).strip().upper()
    for sigla, nome, _codigo in UFS:
        if texto in (sigla, sem_acento(nome).upper()):
            return sigla
    if texto == "EX":  # exterior
        return texto
    raise ErroNegocio(f"o estado (UF) “{str(uf).strip()[:20]}” não existe: use a sigla, como PE ou SP")


def limite_texto(con, campo: str) -> int | None:
    """Letras que o campo aceita (como no original) ou None = sem limite (opção desligada)."""
    return LIMITES_ORIGINAL[campo][0] if obter(con, "textos_limite_original") == "1" else None


def conferir_texto(con, campo: str, texto) -> str:
    """Texto sem espaços nas pontas; recusa o que passar do tamanho do original (com a opção ligada)."""
    from opensac_core.servicos import ErroNegocio
    t = str(texto or "").strip()
    limite = limite_texto(con, campo)
    if limite and len(t) > limite:
        raise ErroNegocio(f"a {LIMITES_ORIGINAL[campo][1]} pode ter no máximo {limite} letras, como no original "
                          f"(tem {len(t)}). Para não ter limite, desmarque “Limitar textos ao tamanho do original” "
                          "em Configurações gerais > Geral.")
    return maiusculo(con, t)


UNIDADE_VALIDA = __import__("re").compile(r"^[A-Z][A-Z0-9]{0,5}$")  # UN, CX, FD, M2…: começa com letra; 6 = tamanho do original


def unidades(con) -> list[str]:
    """Unidades da lista (Configurações gerais), na ordem cadastrada."""
    return [u.strip().upper() for u in obter(con, "lista_unidades").split(",") if u.strip()]


def adicionar_unidade(con, sigla: str) -> list[str]:
    """“Outra…” no cadastro do produto: põe uma unidade nova no fim da lista."""
    from opensac_core.servicos import ErroNegocio
    sigla = (sigla or "").strip().upper()
    if not UNIDADE_VALIDA.match(sigla):
        raise ErroNegocio("unidade inválida: comece com letra e use até 6 letras/números (ex.: CX, FD, M2). Número sozinho não vale.")
    lista = unidades(con)
    if sigla not in lista:
        definir(con, "lista_unidades", ",".join(lista + [sigla]))
    return unidades(con)


def conferir_unidade(con, valor: str) -> str:
    """Unidade do produto em maiúsculas; com “só da lista” ligado, tem que estar na lista."""
    from opensac_core.servicos import ErroNegocio
    valor = (valor or "").strip().upper() or "UN"
    if obter(con, "produto_unidade_da_lista") == "1" and valor not in unidades(con):
        raise ErroNegocio(f"unidade “{valor}” não está na lista. Escolha uma da lista ou cadastre a nova em “Outra…” "
                          "(ou na lista de Configurações gerais > Vendas).")
    return valor


def definir(con, chave: str, valor) -> None:
    from opensac_core.servicos import ErroNegocio
    if chave not in PADROES:
        raise ErroNegocio(f"configuração desconhecida: {chave}")
    valor = "1" if valor is True else "0" if valor is False else str(valor).strip()
    if chave in BOOLEANAS and valor not in ("0", "1"):
        raise ErroNegocio("use sim/não")
    escolhas = ESCOLHAS_BOLETO.get(chave)
    if escolhas and valor not in escolhas:
        raise ErroNegocio("boleto: use " + ", ".join(escolhas))
    if chave == "tef_integrador" and valor not in ("", "smarttef", "tefpos"):
        raise ErroNegocio("maquininha pela internet: use smarttef, tefpos ou vazio (desligada)")
    if chave.startswith("boleto_") and len(valor) > 80:
        raise ErroNegocio("texto do boleto: até 80 letras (é o que cabe na linha)")
    if chave == "backup_manter" and not (valor.isdigit() and 1 <= int(valor) <= 365):
        raise ErroNegocio("manter entre 1 e 365 cópias")
    if chave == "relatorio_max_linhas" and not (valor.isdigit() and 100 <= int(valor) <= 1_000_000):
        raise ErroNegocio("máximo de linhas do relatório entre 100 e 1.000.000")
    if chave == "lista_unidades":
        unidades = [u.strip().upper() for u in valor.split(",") if u.strip()]
        ruins = [u for u in unidades if not UNIDADE_VALIDA.match(u)]
        if not unidades or ruins:
            raise ErroNegocio((f"unidade inválida: {', '.join(ruins)}. " if ruins else "") +
                              "Use siglas separadas por vírgula, começando com letra, até 6 letras/números (ex.: UN,CX,FD,M2)")
        valor = ",".join(dict.fromkeys(unidades))
    if chave == "backup_criptografado" and valor == "1" and not interna(con, "backup_chave"):
        raise ErroNegocio("defina a senha do backup antes de ligar a criptografia")
    if chave == "backup_pasta" and valor:
        from pathlib import PurePosixPath, PureWindowsPath
        if not (PureWindowsPath(valor).is_absolute() or PurePosixPath(valor).is_absolute()):
            raise ErroNegocio("informe o caminho completo da pasta (ex.: C:\\OpenSAC\\backups ou /home/loja/backups)")
        if ".." in valor.replace("\\", "/").split("/"):
            raise ErroNegocio("pasta de backup inválida")
    if chave == "pagamento_dividido" and valor not in ("livre", "original", "uma"):
        raise ErroNegocio("pagamento dividido: livre, original ou uma")
    if chave in ("pedido_papel", "recibo_papel"):
        from opensac_core.papeis import PAPEIS
        valor = {"bobina": "bobina80"}.get(valor, valor)
        if valor not in PAPEIS or valor.startswith("et_"):
            raise ErroNegocio("papel: " + ", ".join(k for k in PAPEIS if not k.startswith("et_")))
    if chave == "impressao_margem_mm":
        try:
            m = float(valor.replace(",", "."))
            if not 5 <= m <= 40:
                raise ValueError
        except ValueError:
            raise ErroNegocio("margem entre 5 e 40 mm") from None
        valor = f"{num_txt(m)}"
    if chave in ("crediario_parcelas", "crediario_prazo_inicial", "crediario_intervalo"):
        limite = {"crediario_parcelas": (1, 48), "crediario_prazo_inicial": (0, 365), "crediario_intervalo": (1, 365)}[chave]
        if not (valor.isdigit() and limite[0] <= int(valor) <= limite[1]):
            raise ErroNegocio(f"informe um número inteiro de {limite[0]} a {limite[1]}")
        valor = str(int(valor))
    if chave in CASAS_DE and valor not in ("2", "3", "4"):
        raise ErroNegocio(f"casas decimais do {CASAS_DE[chave]}: 2, 3 ou 4")
    if chave in ESCOLHAS and valor not in ESCOLHAS[chave]:
        raise ErroNegocio("use " + ", ".join(ESCOLHAS[chave]))
    if chave == "crediario_dia_fixo":
        valor = valor or "0"
        if not (valor.isdigit() and int(valor) <= 31):
            raise ErroNegocio("dia do vencimento: 1 a 31 (0 = por intervalo de dias)")
        valor = str(int(valor))
    if chave in ("cliente_codigo_min", "cliente_codigo_max", "crediario_atraso_max"):
        valor = valor or "0"
        if not valor.isdigit() or (chave == "crediario_atraso_max" and int(valor) > 3650):
            raise ErroNegocio("informe um número inteiro")
        valor = str(int(valor))
    if chave == "balanca_formato" and valor not in ("desligado", "peso", "valor"):
        from opensac_core.balanca import mascara_valida
        if not mascara_valida(valor):
            raise ErroNegocio("balança: use desligado, peso, valor ou uma máscara de 13 posições "
                              "começando com 2 (C = código, T = total ou P = peso), ex.: 2CCCCCTTTTTTD")
        valor = valor.upper()
    if chave == "pwa_origens":
        valor = normalizar_origens(valor)
    if chave in ("moeda_singular", "moeda_plural"):
        if not valor or len(valor) > 20:
            raise ErroNegocio("nome da moeda: até 20 letras")
    if chave == "caixa_troco_padrao":
        valor = (valor.replace(".", "").replace(",", ".") if "," in valor else valor) or "0"
        try:
            certo = 0 <= float(valor) <= 1_000_000
        except ValueError:
            certo = False
        if not certo:
            raise ErroNegocio("troco inicial do caixa: use um valor em reais (ex.: 50,00)")
    if chave in ("venda_desconto_maximo", "juros_padrao"):
        try:
            v = float(valor.replace(",", "."))
            if not (0 <= v <= 100):
                raise ValueError
        except ValueError:
            raise ErroNegocio("informe uma porcentagem entre 0 e 100") from None
        valor = f"{num_txt(v)}"
    if chave.startswith("taxa_"):
        try:
            if not 0 <= float(valor.replace(",", ".")) <= 100:
                raise ValueError
        except ValueError:
            raise ErroNegocio("taxa entre 0 e 100 (%)") from None
        valor = valor.replace(",", ".")
    if chave == "pix_nome" and len(valor) > 25 or chave == "pix_cidade" and len(valor) > 15:
        raise ErroNegocio("nome do recebedor até 25 letras e cidade até 15 (regra do Pix)")
    if chave in ("backup_hora", "notificacao_hora_resumo"):
        partes = valor.split(":")
        if len(partes) != 2 or not all(p.isdigit() for p in partes) or int(partes[0]) > 23 or int(partes[1]) > 59:
            raise ErroNegocio("hora no formato HH:MM (ex.: 08:00)")
        valor = f"{int(partes[0]):02d}:{int(partes[1]):02d}"
    _garantir(con)
    con.execute("INSERT INTO configuracoes (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
                (chave, valor))
    con.commit()
