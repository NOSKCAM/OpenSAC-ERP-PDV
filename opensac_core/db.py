"""Conexão e esquema do banco SQLite do OpenSAC-Core."""
import sqlite3
import zlib
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    login TEXT UNIQUE NOT NULL,
    senha_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    admin INTEGER NOT NULL DEFAULT 0,
    papel TEXT NOT NULL DEFAULT 'leitura'
);
CREATE TABLE IF NOT EXISTS acesso_horarios (
    id INTEGER PRIMARY KEY,
    login TEXT NOT NULL,
    dia INTEGER NOT NULL,
    inicio TEXT NOT NULL,
    fim TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_acesso_horarios_login ON acesso_horarios(login);
CREATE TABLE IF NOT EXISTS acesso_liberacoes (
    login TEXT PRIMARY KEY,
    ate TEXT NOT NULL,
    por TEXT
);
CREATE TABLE IF NOT EXISTS impressoras_remotas (
    computador TEXT NOT NULL,
    nome TEXT NOT NULL,
    padrao INTEGER NOT NULL DEFAULT 0,
    visto_em TEXT NOT NULL,
    PRIMARY KEY (computador, nome)
);
CREATE TABLE IF NOT EXISTS fila_impressao (
    id INTEGER PRIMARY KEY,
    computador TEXT NOT NULL,
    impressora TEXT,
    titulo TEXT,
    pdf BLOB,
    pedido_por TEXT,
    criado_em TEXT NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'pendente',
    erro TEXT,
    atualizado_em TEXT
);
CREATE INDEX IF NOT EXISTS ix_fila_impressao ON fila_impressao(computador, situacao);
CREATE TABLE IF NOT EXISTS inscricoes_push (
    endpoint TEXT PRIMARY KEY,
    login TEXT NOT NULL,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    eventos TEXT NOT NULL,
    venda_minima REAL NOT NULL DEFAULT 500,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS terminais_copia (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    chave_hash TEXT NOT NULL,
    criado_em TEXT NOT NULL,
    criado_por TEXT,
    copia_em TEXT,
    recebido_em TEXT
);
CREATE TABLE IF NOT EXISTS copia_recebidas (
    grupo TEXT PRIMARY KEY,
    terminal_id INTEGER NOT NULL,
    quando TEXT NOT NULL,
    resposta TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS copia_numeros (
    rodada TEXT NOT NULL,
    local INTEGER NOT NULL,
    numero INTEGER NOT NULL,
    PRIMARY KEY (rodada, local)
);
CREATE TABLE IF NOT EXISTS copia_completados (
    rodada TEXT NOT NULL,
    tabela TEXT NOT NULL,
    chave TEXT NOT NULL,
    campos TEXT NOT NULL,
    PRIMARY KEY (rodada, tabela, chave)
);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY,
    quando TEXT NOT NULL,
    usuario TEXT NOT NULL,
    acao TEXT NOT NULL,
    detalhe TEXT NOT NULL,
    origem TEXT NOT NULL,
    hash_anterior TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS grupos_clientes (
    id INTEGER PRIMARY KEY,
    nome TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    documento TEXT UNIQUE,
    email TEXT,
    grupo_id INTEGER REFERENCES grupos_clientes(id)
);
CREATE TABLE IF NOT EXISTS fornecedores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    documento TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS produtos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT UNIQUE NOT NULL,
    descricao TEXT NOT NULL,
    unidade TEXT NOT NULL DEFAULT 'UN',
    ncm TEXT,
    preco REAL NOT NULL DEFAULT 0,
    custo REAL NOT NULL DEFAULT 0,
    estoque REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS vendas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id INTEGER REFERENCES clientes(id),
    data TEXT NOT NULL,
    total REAL NOT NULL,
    orcamento INTEGER NOT NULL DEFAULT 0,
    chave TEXT,
    estornada INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ajustes_estoque (
    id INTEGER PRIMARY KEY,
    produto_id INTEGER NOT NULL,
    quando TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    antes REAL NOT NULL,
    depois REAL NOT NULL,
    usuario TEXT,
    motivo TEXT
);
CREATE TABLE IF NOT EXISTS itens_venda (
    id INTEGER PRIMARY KEY,
    venda_id INTEGER NOT NULL REFERENCES vendas(id),
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    quantidade REAL NOT NULL,
    preco_unitario REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS compras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fornecedor_id INTEGER REFERENCES fornecedores(id),
    data TEXT NOT NULL,
    total REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS itens_compra (
    id INTEGER PRIMARY KEY,
    compra_id INTEGER NOT NULL REFERENCES compras(id),
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    quantidade REAL NOT NULL,
    custo_unitario REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pessoas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    nome_usual TEXT, tipo_pessoa TEXT, documento TEXT, id_estrangeiro TEXT, indicador_ie TEXT,
    ie TEXT, im TEXT, suframa TEXT, grupo TEXT, data_nascimento TEXT, data_cadastro TEXT,
    cep TEXT, logradouro TEXT, numero TEXT, complemento TEXT, bairro TEXT, localidade TEXT, uf TEXT, pais TEXT,
    aviso TEXT, observacoes TEXT,
    vendedor INTEGER NOT NULL DEFAULT 0, cliente INTEGER NOT NULL DEFAULT 0,
    fornecedor INTEGER NOT NULL DEFAULT 0, transportador INTEGER NOT NULL DEFAULT 0,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS pessoa_telefones (
    id INTEGER PRIMARY KEY AUTOINCREMENT, pessoa_id INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL DEFAULT 1, numero TEXT NOT NULL, observacao TEXT
);
CREATE TABLE IF NOT EXISTS pessoa_internet (
    id INTEGER PRIMARY KEY AUTOINCREMENT, pessoa_id INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL DEFAULT 1, tipo TEXT, endereco TEXT NOT NULL, observacao TEXT
);
CREATE TABLE IF NOT EXISTS pessoa_contatos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, pessoa_id INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL DEFAULT 1, nome TEXT NOT NULL, observacao TEXT
);
CREATE TABLE IF NOT EXISTS pessoa_referencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT, pessoa_id INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    nome TEXT NOT NULL, telefone TEXT, observacao TEXT
);
CREATE TABLE IF NOT EXISTS transportadores (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, documento TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS vendedores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    documento TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS baixas_estoque (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL CHECK (tipo IN ('perda', 'consumo', 'doacao')),
    data TEXT NOT NULL,
    motivo TEXT,
    destinatario TEXT,
    observacoes TEXT,
    estornada INTEGER NOT NULL DEFAULT 0,
    chave TEXT
);
CREATE TABLE IF NOT EXISTS itens_baixa (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    baixa_id INTEGER NOT NULL REFERENCES baixas_estoque(id),
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    quantidade REAL NOT NULL,
    custo_unitario REAL NOT NULL,
    preco_unitario REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS devolucoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    venda_id INTEGER NOT NULL REFERENCES vendas(id),
    data TEXT NOT NULL,
    motivo TEXT,
    valor REAL NOT NULL,
    abatido REAL NOT NULL DEFAULT 0,
    a_devolver REAL NOT NULL DEFAULT 0,
    chave TEXT
);
CREATE TABLE IF NOT EXISTS itens_devolucao (
    id INTEGER PRIMARY KEY,
    devolucao_id INTEGER NOT NULL REFERENCES devolucoes(id),
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    quantidade REAL NOT NULL,
    preco_unitario REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS devolucoes_abertas (
    -- devolução guardada para concluir depois; não mexe em nada até ser concluída
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    venda_id INTEGER NOT NULL REFERENCES vendas(id),
    data TEXT NOT NULL,
    motivo TEXT,
    itens TEXT NOT NULL,                    -- [[produto_id, quantidade], ...]
    usuario TEXT,
    concluida INTEGER NOT NULL DEFAULT 0,   -- 0 aberta, 1 concluída, 2 excluída
    sac_id INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_devolucao_aberta ON devolucoes_abertas(venda_id) WHERE concluida = 0;
CREATE TABLE IF NOT EXISTS vendas_rascunho (
    -- do OpenSAC (não vai para o original): a venda em andamento, gravada a cada item, para não perder se o
    -- programa fechar sem querer. Não mexe em estoque nem em contas; some quando a venda é concluída ou descartada.
    id TEXT PRIMARY KEY,
    usuario TEXT NOT NULL,
    tela TEXT NOT NULL,
    dados TEXT NOT NULL,
    atualizado TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pagamentos_enviados (
    -- mão dupla: pagamentos (PAGTO.ID) que o OpenSAC gravou no Tecnobyte. O caixa daqui já os conta: não soma de novo como de lá.
    id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS vendas_esperando (
    -- mão dupla: vendas feitas com o computador do Tecnobyte desligado, esperando para entrar lá (opensac_vault/esperando.py)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provisorio INTEGER NOT NULL,                  -- o número que ela teve enquanto esperava
    quando TEXT NOT NULL,
    total REAL NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'esperando',   -- esperando | recolhida (saiu do banco, vai ser enviada agora) | enviada | recusada
    numero INTEGER,                               -- o definitivo, depois de enviada
    erro TEXT,
    dados TEXT NOT NULL                           -- a venda inteira (JSON)
);
CREATE TABLE IF NOT EXISTS vendas_importadas (
    -- como no original (IMPORTACAOVENDA): a venda tem o número normal da loja; aqui fica de qual pedido de fora ela veio.
    -- O uuid é de cada pedido e não se repete: importar de novo não duplica, e notebook novo começando do 1 não confunde.
    venda_id INTEGER PRIMARY KEY,
    vendedor_id INTEGER,
    pedido TEXT NOT NULL,
    uuid TEXT NOT NULL UNIQUE,
    importado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vinculos_fornecedor (
    -- do OpenSAC (não vai para o original): o código que o fornecedor usa na nota/lista para cada produto da loja
    fornecedor_id INTEGER NOT NULL REFERENCES fornecedores(id),
    codigo TEXT NOT NULL,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    PRIMARY KEY (fornecedor_id, codigo)
);
CREATE TABLE IF NOT EXISTS listas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    fornecedor_id INTEGER REFERENCES fornecedores(id),
    telefone TEXT,
    criada TEXT NOT NULL,
    observacoes TEXT
);
CREATE TABLE IF NOT EXISTS itens_lista (
    id INTEGER PRIMARY KEY,
    lista_id INTEGER NOT NULL REFERENCES listas(id) ON DELETE CASCADE,
    produto_id INTEGER REFERENCES produtos(id),
    descricao TEXT NOT NULL,
    quantidade REAL NOT NULL,
    unidade TEXT NOT NULL DEFAULT 'UN'
);
CREATE TABLE IF NOT EXISTS tabelas_preco (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    ajuste_pct REAL NOT NULL DEFAULT 0,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS precos_tabela (
    tabela_id INTEGER NOT NULL REFERENCES tabelas_preco(id),
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    preco REAL NOT NULL,
    PRIMARY KEY (tabela_id, produto_id)
);
CREATE TABLE IF NOT EXISTS promocoes (          -- várias por produto: uma por tabela de preço e período (opensac_core/promocoes.py)
    id INTEGER PRIMARY KEY,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    tabela_id INTEGER REFERENCES tabelas_preco(id),  -- vazio = preço normal
    coeficiente REAL NOT NULL,                  -- 0,9 = 10% de desconto sobre o preço da tabela
    inicio TEXT, fim TEXT                       -- vazio = sem início / sem fim
);
CREATE TABLE IF NOT EXISTS cheques (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id INTEGER REFERENCES clientes(id),
    titulo_id INTEGER REFERENCES titulos(id),
    emitente TEXT NOT NULL DEFAULT '',
    banco TEXT NOT NULL DEFAULT '',
    agencia TEXT NOT NULL DEFAULT '',
    conta TEXT NOT NULL DEFAULT '',
    numero TEXT NOT NULL,
    valor REAL NOT NULL,
    emissao TEXT NOT NULL,
    bom_para TEXT NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'carteira',
    observacoes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS embalagens (
    id INTEGER PRIMARY KEY,
    produto_id INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    fator REAL NOT NULL CHECK (fator > 0),
    preco REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS contatos_cliente (
    id INTEGER PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL DEFAULT 1,
    nome TEXT NOT NULL,
    observacao TEXT
);
CREATE TABLE IF NOT EXISTS referencias_cliente (
    id INTEGER PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    telefone TEXT,
    observacao TEXT
);
CREATE TABLE IF NOT EXISTS recebiveis_cartao (
    id INTEGER PRIMARY KEY,
    venda_id INTEGER NOT NULL REFERENCES vendas(id),
    forma TEXT NOT NULL,
    parcela INTEGER NOT NULL DEFAULT 1,
    parcelas INTEGER NOT NULL DEFAULT 1,
    bruto REAL NOT NULL,
    taxa_operadora REAL NOT NULL DEFAULT 0,
    liquido REAL NOT NULL,
    previsto TEXT NOT NULL,
    recebido_em TEXT
);
CREATE TABLE IF NOT EXISTS caixas (       -- abertura e fechamento de caixa (um aberto por número de caixa)
    id INTEGER PRIMARY KEY,
    numero INTEGER NOT NULL DEFAULT 1,
    aberto_em TEXT NOT NULL,
    aberto_por TEXT,
    troco_inicial REAL NOT NULL DEFAULT 0,
    fechado_em TEXT,
    fechado_por TEXT,
    esperado TEXT,                      -- JSON {forma: valor} calculado no fechamento
    contado TEXT,                       -- JSON {forma: valor} informado por quem fechou
    diferenca REAL,                     -- contado - esperado (todas as formas)
    observacoes TEXT
);
CREATE TABLE IF NOT EXISTS caixa_movimentos (  -- sangria (tira dinheiro) e suprimento (põe troco)
    id INTEGER PRIMARY KEY,
    caixa_id INTEGER NOT NULL REFERENCES caixas(id),
    tipo TEXT NOT NULL CHECK (tipo IN ('sangria', 'suprimento')),
    valor REAL NOT NULL,
    motivo TEXT,
    usuario TEXT,
    quando TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS caixa_tecnobyte (  -- Tecnobyte ao vivo: o que foi pago lá com este caixa aberto
    caixa_id INTEGER PRIMARY KEY REFERENCES caixas(id),
    de INTEGER NOT NULL,                -- último pagamento de lá na abertura
    ate INTEGER NOT NULL,               -- último já somado
    somas TEXT,                         -- vendas, contas recebidas e pagas por forma (JSON)
    lido_em TEXT
);
CREATE TABLE IF NOT EXISTS pagamentos_compra (  -- como a compra foi paga (uma linha por forma)
    id INTEGER PRIMARY KEY,
    compra_id INTEGER NOT NULL REFERENCES compras(id),
    forma TEXT NOT NULL,
    valor REAL NOT NULL,                 -- quanto esta forma pagou da compra (sem o troco)
    parcelas INTEGER NOT NULL DEFAULT 1,  -- crediário/cheque pré: vira contas a pagar nessas parcelas
    origem TEXT,                         -- dinheiro: "caixa" (saiu do caixa aberto) ou de onde veio (digitado)
    caixa_id INTEGER REFERENCES caixas(id),
    troco REAL NOT NULL DEFAULT 0,
    quando TEXT
);
CREATE TABLE IF NOT EXISTS produto_vendedores (  -- produtos vinculados ao vendedor (um produto pode ter vários)
    id INTEGER PRIMARY KEY,
    produto_id INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
    vendedor_id INTEGER NOT NULL REFERENCES vendedores(id) ON DELETE CASCADE,
    UNIQUE (produto_id, vendedor_id)
);
CREATE TABLE IF NOT EXISTS compra_transportes (  -- modalidade do frete e transportadora da compra
    id INTEGER PRIMARY KEY,
    compra_id INTEGER NOT NULL UNIQUE REFERENCES compras(id),
    modalidade INTEGER NOT NULL,         -- 1 a 6, ver transporte_compra.MODALIDADES
    transportador_id INTEGER REFERENCES transportadores(id),
    concluido INTEGER NOT NULL DEFAULT 0,
    sac_id INTEGER
);
CREATE TABLE IF NOT EXISTS pagamentos_transporte (  -- como o frete pago à parte foi pago (igual a pagamentos_compra)
    id INTEGER PRIMARY KEY,
    transporte_id INTEGER NOT NULL REFERENCES compra_transportes(id) ON DELETE CASCADE,
    forma TEXT NOT NULL,
    valor REAL NOT NULL,
    parcelas INTEGER NOT NULL DEFAULT 1,
    origem TEXT,
    caixa_id INTEGER REFERENCES caixas(id),
    troco REAL NOT NULL DEFAULT 0,
    quando TEXT
);
CREATE TABLE IF NOT EXISTS pagamentos_venda (   -- venda paga em várias partes (forma_pagamento = 'varias')
    id INTEGER PRIMARY KEY,
    venda_id INTEGER NOT NULL REFERENCES vendas(id),
    forma TEXT NOT NULL,
    valor REAL NOT NULL,                 -- parte do total dos produtos que esta forma paga (sem a taxa)
    taxa REAL NOT NULL DEFAULT 0,        -- acréscimo de cartão/Pix cobrado nesta parte
    parcelas INTEGER NOT NULL DEFAULT 1,
    cliente_id INTEGER REFERENCES clientes(id),  -- crediário/cheque: quem deve esta parte (pode ser outro cliente)
    bandeira_id INTEGER REFERENCES bandeiras_cartao(id),
    recebido REAL NOT NULL DEFAULT 0,    -- dinheiro: quanto entregou (troco = recebido - valor)
    troco REAL NOT NULL DEFAULT 0
);
-- todas as formas de todas as vendas: as de uma forma só e as partes das divididas
CREATE VIEW IF NOT EXISTS v_pagamentos AS
    SELECT v.id venda_id, v.data, v.orcamento, v.estornada, p.forma, ROUND(p.valor + p.taxa, 2) total, p.taxa
    FROM pagamentos_venda p JOIN vendas v ON v.id = p.venda_id
    UNION ALL
    SELECT id, data, orcamento, estornada, COALESCE(forma_pagamento, ''), total, taxa
    FROM vendas WHERE COALESCE(forma_pagamento, '') <> 'varias';
CREATE TABLE IF NOT EXISTS administradoras_cartao (   -- quem opera a maquininha (Cielo, Stone...), como no original
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE,
    ativo INTEGER NOT NULL DEFAULT 1
);
-- o que vem no papel da maquininha; continua guardado se a venda for estornada (serve para cancelar no cartão)
CREATE TABLE IF NOT EXISTS dados_cartao (
    id INTEGER PRIMARY KEY,
    venda_id INTEGER NOT NULL REFERENCES vendas(id),
    pagamento_id INTEGER REFERENCES pagamentos_venda(id),  -- vazio = venda de uma forma só
    administradora_id INTEGER REFERENCES administradoras_cartao(id),
    comprovante TEXT,
    autorizacao TEXT,
    data TEXT,                          -- data de emissão do comprovante
    parcelas INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS terminais_pos (       -- maquininhas ligadas pela internet (SmartTEF / TEFPos)
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    serial TEXT NOT NULL UNIQUE,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS pagamentos_tef (      -- cada cobrança mandada para a maquininha, mesmo a negada ou sem venda
    id INTEGER PRIMARY KEY,
    referencia TEXT NOT NULL UNIQUE,
    integrador TEXT NOT NULL,
    externo_id TEXT,                    -- número do pagamento no serviço
    terminal_id INTEGER REFERENCES terminais_pos(id),
    forma TEXT NOT NULL,
    parcelas INTEGER NOT NULL DEFAULT 1,
    valor REAL NOT NULL,
    situacao TEXT NOT NULL,             -- enviando, aguardando, aprovado, negado, cancelado, estornando, estornado, incerto
    motivo TEXT, nsu TEXT, autorizacao TEXT, adquirente TEXT, bandeira TEXT,
    venda_id INTEGER,
    criado_em TEXT NOT NULL, estornado_em TEXT, usuario TEXT
);
CREATE INDEX IF NOT EXISTS ix_pagamentos_tef_venda ON pagamentos_tef(venda_id);
CREATE TABLE IF NOT EXISTS bandeiras_cartao (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE,          -- ex.: "Visa", "Mastercard", "Elo"
    taxa_debito REAL NOT NULL DEFAULT 0,   -- % que a operadora desconta (não muda o preço ao cliente)
    taxa_credito REAL NOT NULL DEFAULT 0,
    dias_debito INTEGER NOT NULL DEFAULT 0,  -- dias até o dinheiro cair (0 = no dia da venda)
    dias_credito INTEGER NOT NULL DEFAULT 0,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS contas_bancarias (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE,          -- ex.: "Caixa da loja", "Banco do Brasil"
    banco TEXT, agencia TEXT, numero TEXT,
    saldo_inicial REAL NOT NULL DEFAULT 0,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS movimentos_bancarios (
    id INTEGER PRIMARY KEY,
    conta_id INTEGER NOT NULL REFERENCES contas_bancarias(id),
    data TEXT NOT NULL,
    descricao TEXT NOT NULL,
    valor REAL NOT NULL,                -- positivo = entrada (crédito); negativo = saída (débito)
    documento TEXT,
    transferencia INTEGER,              -- id do movimento par numa transferência entre contas
    usuario TEXT,
    criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- lançamento cancelado (Opções do original): sai daqui de cima e dos saldos, mas pode voltar em "Desfazer cancelamento"
CREATE TABLE IF NOT EXISTS movimentos_cancelados (
    id INTEGER PRIMARY KEY,
    conta_id INTEGER NOT NULL REFERENCES contas_bancarias(id),
    data TEXT NOT NULL, descricao TEXT NOT NULL, valor REAL NOT NULL, documento TEXT, vencimento TEXT,
    ofx_chave TEXT, usuario TEXT, criado_em TEXT, sac_id INTEGER, alterado INTEGER NOT NULL DEFAULT 0,
    par INTEGER,                        -- transferência: as duas pernas têm o mesmo número
    cancelado_por TEXT, cancelado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS classificacoes (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('fabricante', 'grupo', 'profissao', 'grupo_pessoa', 'localidade', 'pais')),
    nome TEXT NOT NULL,
    UNIQUE (tipo, nome)
);
CREATE TABLE IF NOT EXISTS campos_extras (      -- campos do ramo da loja (opensac_core/ramos.py)
    id INTEGER PRIMARY KEY,
    onde TEXT NOT NULL CHECK (onde IN ('produto', 'cliente', 'venda')),
    nome TEXT NOT NULL, tipo TEXT NOT NULL DEFAULT 'texto', opcoes TEXT NOT NULL DEFAULT '',
    impresso INTEGER NOT NULL DEFAULT 0, ativo INTEGER NOT NULL DEFAULT 1, ordem INTEGER NOT NULL DEFAULT 0,
    ramo TEXT,                                  -- de que ramo veio; vazio = a loja criou
    UNIQUE (onde, nome)
);
CREATE TABLE IF NOT EXISTS valores_extras (     -- o que foi escrito neles; só um dos três donos
    id INTEGER PRIMARY KEY,
    campo_id INTEGER NOT NULL REFERENCES campos_extras(id),
    produto_id INTEGER REFERENCES produtos(id) ON DELETE CASCADE,
    cliente_id INTEGER REFERENCES clientes(id) ON DELETE CASCADE,
    venda_id INTEGER REFERENCES vendas(id) ON DELETE CASCADE,
    valor TEXT NOT NULL,
    CHECK ((produto_id IS NOT NULL) + (cliente_id IS NOT NULL) + (venda_id IS NOT NULL) = 1),
    UNIQUE (campo_id, produto_id), UNIQUE (campo_id, cliente_id), UNIQUE (campo_id, venda_id)
);
CREATE TABLE IF NOT EXISTS pedidos_ramo (       -- o que a pessoa disse que falta no ramo dela
    id INTEGER PRIMARY KEY, quando TEXT NOT NULL, usuario TEXT, ramo TEXT, texto TEXT NOT NULL, feito INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS conferencias (       -- conferência de mercadoria: não mexe no estoque
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    venda_id INTEGER, compra_id INTEGER,        -- um dos dois
    situacao TEXT NOT NULL DEFAULT 'aberta',    -- aberta | concluida | excluida (falta apagar no Tecnobyte)
    concluida_em TEXT, usuario TEXT, observacoes TEXT, sac_id INTEGER
);
CREATE TABLE IF NOT EXISTS itens_conferencia (
    conferencia_id INTEGER NOT NULL REFERENCES conferencias(id),
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    origem REAL NOT NULL, conferida REAL NOT NULL DEFAULT 0, ordem INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (conferencia_id, produto_id)
);
CREATE TABLE IF NOT EXISTS inventarios (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    descricao TEXT NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'aberto' CHECK (situacao IN ('aberto', 'concluido', 'cancelado')),
    resumo TEXT
);
CREATE TABLE IF NOT EXISTS itens_inventario (
    inventario_id INTEGER NOT NULL REFERENCES inventarios(id),
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    esperado REAL NOT NULL,
    contado REAL,
    PRIMARY KEY (inventario_id, produto_id)
);
CREATE TABLE IF NOT EXISTS titulos (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('receber', 'pagar')),
    origem_id INTEGER,
    parte TEXT NOT NULL,
    parcela INTEGER NOT NULL DEFAULT 1,
    valor REAL NOT NULL,
    vencimento TEXT NOT NULL,
    pago REAL NOT NULL DEFAULT 0,
    quitado INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS cobrancas_bancarias (     -- Cadastros > Cobranças bancárias (contrato de boleto com o banco)
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    banco TEXT NOT NULL,                -- 001, 033, 104, 237, 341, 756
    conta_bancaria_id INTEGER REFERENCES contas_bancarias(id),  -- onde entra o dinheiro do boleto pago
    agencia TEXT, agencia_dv TEXT, conta TEXT, conta_dv TEXT,
    carteira TEXT, cedente TEXT, modalidade TEXT NOT NULL DEFAULT '01',
    registrada INTEGER NOT NULL DEFAULT 1,
    proximo_numero INTEGER NOT NULL DEFAULT 1,
    juro_mensal REAL NOT NULL DEFAULT 0, multa REAL NOT NULL DEFAULT 0,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS boletos (
    id INTEGER PRIMARY KEY,
    titulo_id INTEGER NOT NULL REFERENCES titulos(id),
    cobranca_id INTEGER NOT NULL REFERENCES cobrancas_bancarias(id),
    numero INTEGER NOT NULL,            -- sequência da cobrança (o "nosso número" sai dele)
    nosso_numero TEXT NOT NULL,
    emissao TEXT NOT NULL, vencimento TEXT NOT NULL, valor REAL NOT NULL,
    codigo_barras TEXT NOT NULL, linha_digitavel TEXT NOT NULL,
    recebido_em TEXT, valor_recebido REAL,
    cancelado INTEGER NOT NULL DEFAULT 0,
    UNIQUE (cobranca_id, numero)
);
CREATE INDEX IF NOT EXISTS ix_boletos_titulo ON boletos(titulo_id);
"""


_ENDERECO = [("logradouro", "TEXT"), ("numero", "TEXT"), ("complemento", "TEXT"), ("bairro", "TEXT"), ("cep", "TEXT"),
             ("localidade", "TEXT"), ("uf", "TEXT"), ("pais", "TEXT")]
_CONTATO = [("nome_usual", "TEXT"), ("rg_ie", "TEXT"), ("telefone", "TEXT"), ("celular", "TEXT"),
            ("data_cadastro", "TEXT"), ("ativo", "INTEGER NOT NULL DEFAULT 1"), ("observacoes", "TEXT")]
# colunas acrescentadas depois da primeira versão (valem para banco novo e antigo)
COLUNAS_NOVAS = {
    "devolucoes": [("caixa_id", "INTEGER"), ("usuario", "TEXT"), ("movimento_id", "INTEGER"), ("sac_id", "INTEGER"),  # de onde saiu o dinheiro
                   ("estornada", "INTEGER NOT NULL DEFAULT 0"), ("parcelas_antes", "TEXT"),
                   ("cancelada", "INTEGER NOT NULL DEFAULT 0")],  # para desfazer a devolução
    # hora da conclusão e quanto o estoque mudou em cada item: é o que permite estornar o inventário
    "inventarios": [("concluido_em", "TEXT"), ("sac_id", "INTEGER")],
    "itens_inventario": [("ajuste", "REAL")],
    "clientes": _CONTATO + _ENDERECO + [
        ("limite_credito", "REAL NOT NULL DEFAULT 0"), ("aviso", "TEXT"), ("fax", "TEXT"), ("residencia", "TEXT"),
        ("renda_mensal", "REAL NOT NULL DEFAULT 0"), ("data_nascimento", "TEXT"), ("sexo", "TEXT"),
        ("estado_civil", "TEXT"), ("nome_pai", "TEXT"), ("nome_mae", "TEXT"), ("nome_conjuge", "TEXT"),
        ("profissao", "TEXT"), ("local_trabalho", "TEXT"), ("pessoa_id", "INTEGER"), ("vendedor_vinculado", "INTEGER")],
    "fornecedores": _CONTATO + _ENDERECO + [("email", "TEXT"), ("pessoa_id", "INTEGER")],
    "vendedores": _CONTATO + _ENDERECO + [("email", "TEXT"), ("pessoa_id", "INTEGER")],
    # dados que só fazem sentido para quem é cliente (a ficha única de Pessoas guarda tudo)
    "pessoas": [("limite_credito", "REAL NOT NULL DEFAULT 0"), ("renda_mensal", "REAL NOT NULL DEFAULT 0"),
                ("residencia", "TEXT"), ("sexo", "TEXT"), ("estado_civil", "TEXT"), ("nome_pai", "TEXT"),
                ("nome_mae", "TEXT"), ("nome_conjuge", "TEXT"), ("profissao", "TEXT"), ("local_trabalho", "TEXT"),
                ("vendedor_vinculado", "INTEGER"),  # cliente atendido por este vendedor (id do cadastro de vendedores)
                ("sac_id", "INTEGER")],  # sac_id: número do cadastro no Tecnobyte (para exportar de volta)
    "transportadores": _CONTATO + _ENDERECO + [("email", "TEXT"), ("pessoa_id", "INTEGER")],
    "produtos": [("sac_id", "INTEGER"), ("codigo_barras", "TEXT"), ("referencia", "TEXT"), ("fabricante", "TEXT"), ("grupo", "TEXT"),
                 ("estoque_minimo", "REAL NOT NULL DEFAULT 0"), ("localizacao", "TEXT"),
                 ("ativo", "INTEGER NOT NULL DEFAULT 1"), ("preco_promocao", "REAL NOT NULL DEFAULT 0"),
                 ("promocao_inicio", "TEXT"), ("promocao_fim", "TEXT"), ("comissao", "REAL NOT NULL DEFAULT 0"),
                 ("situacao_tributaria", "TEXT"), ("icms", "REAL NOT NULL DEFAULT 0"),
                 ("venda_padrao", "TEXT"),
                 # ficha completa como no cadastro original (tipo, pesos, aviso e dados fiscais guardados para a NF-e)
                 ("tipo", "TEXT"), ("complemento", "TEXT"), ("peso_liquido", "REAL NOT NULL DEFAULT 0"),
                 ("peso_bruto", "REAL NOT NULL DEFAULT 0"), ("escala_relevante", "TEXT"), ("aviso", "TEXT"),
                 ("ex_tipi", "TEXT"), ("cest", "TEXT"), ("origem", "TEXT"), ("grupo_beneficio", "TEXT"),
                 ("grupo_cfop", "TEXT"), ("grupo_ipi", "TEXT"), ("grupo_pis", "TEXT"), ("grupo_cofins", "TEXT"),
                 ("grupo_icms", "TEXT"), ("grupo_ibs_cbs", "TEXT"), ("un_tributavel", "TEXT"), ("gtin_tributavel", "TEXT"),
                 ("qtd_tributavel", "REAL NOT NULL DEFAULT 0"), ("valor_pauta", "REAL NOT NULL DEFAULT 0"),
                 # do OpenSAC (não vão para o original): fornecedor do produto e aviso de reposição (lista de pedido)
                 ("fornecedor_id", "INTEGER"), ("aviso_reposicao", "INTEGER NOT NULL DEFAULT 0"),
                 ("servico", "INTEGER NOT NULL DEFAULT 0")],  # 1 = mão de obra, corte de cabelo...: vende sem ter estoque
    # lista de pedido: quando mudou e se já foi enviada ao fornecedor (com data e hora)
    "listas": [("alterada", "TEXT"), ("enviada", "INTEGER NOT NULL DEFAULT 0"), ("enviada_em", "TEXT"),
               ("contato", "TEXT"), ("cabecalho", "TEXT")],  # quem atende no fornecedor; cabeçalho vazio = o automático
    "usuarios": [("nome", "TEXT"), ("permissoes_extra", "TEXT"), ("permissoes_negadas", "TEXT"), ("desconto_max", "REAL"),
                 ("ativo", "INTEGER NOT NULL DEFAULT 1"),
                 ("vendedor_id", "INTEGER")],  # quem este usuário é no cadastro de vendedores
    "titulos": [("sac_id", "INTEGER"), ("documento", "TEXT"), ("emissao", "TEXT"), ("juro_mensal", "REAL NOT NULL DEFAULT 0"),
                ("observacao", "TEXT"), ("titulo_origem_id", "INTEGER REFERENCES titulos(id)"),
                ("data_recebimento", "TEXT"), ("desconto", "REAL NOT NULL DEFAULT 0"),
                ("juro_recebido", "REAL NOT NULL DEFAULT 0"), ("total_recebido", "REAL NOT NULL DEFAULT 0"),
                ("forma_recebimento", "TEXT"), ("caixa_id", "INTEGER"),
                ("transporte_id", "INTEGER REFERENCES compra_transportes(id)")],  # conta a pagar do frete da compra
    "vendas": [("frete", "REAL NOT NULL DEFAULT 0"), ("seguro", "REAL NOT NULL DEFAULT 0"), ("despesas", "REAL NOT NULL DEFAULT 0"),
               ("sac_id", "INTEGER"), ("vendedor_id", "INTEGER REFERENCES vendedores(id)"), ("observacoes", "TEXT"),
               ("forma_pagamento", "TEXT"), ("recebido", "REAL NOT NULL DEFAULT 0"), ("troco", "REAL NOT NULL DEFAULT 0"),
               ("desconto", "REAL NOT NULL DEFAULT 0"), ("taxa", "REAL NOT NULL DEFAULT 0"),
               ("convertido_em", "INTEGER"), ("pendente", "INTEGER NOT NULL DEFAULT 0"),
               ("hora", "TEXT"),  # HH:MM:SS (o original só tem a data: ao exportar, a hora vai no começo da observação)
               ("tabela_preco_id", "INTEGER REFERENCES tabelas_preco(id)"),
               ("bandeira_id", "INTEGER REFERENCES bandeiras_cartao(id)"), ("caixa_id", "INTEGER"),
               ("prevenda_sac_id", "INTEGER")],  # orçamento: número da pré-venda no Tecnobyte
    "recebiveis_cartao": [("bandeira_id", "INTEGER REFERENCES bandeiras_cartao(id)"), ("pagamento_id", "INTEGER")],
    # como no original: espécie e aceite por cobrança (vazio = o das Configurações gerais) e faixa de números do banco
    "cobrancas_bancarias": [("especie", "TEXT"), ("aceite", "TEXT"), ("numero_minimo", "INTEGER NOT NULL DEFAULT 1"),
                            ("numero_maximo", "INTEGER NOT NULL DEFAULT 0"),
                            ("internet", "INTEGER NOT NULL DEFAULT 0"), ("producao", "INTEGER NOT NULL DEFAULT 1"),  # registro direto no banco
                            ("variacao", "TEXT"), ("conciliado_em", "TEXT"),
                            ("numeracao", "TEXT NOT NULL DEFAULT 'manual'")],  # automatica = nº da conta a receber
    # situacao_banco: vazio = boleto sem internet; novo, enviando, erro, incerto, processando, registrado, pago, cancelado
    "boletos": [("id_banco", "TEXT"), ("situacao_banco", "TEXT"), ("motivo_banco", "TEXT"), ("pix", "TEXT")],
    "compras": [("documento", "TEXT"), ("observacoes", "TEXT"), ("estornada", "INTEGER NOT NULL DEFAULT 0"),
                ("chave", "TEXT"), ("data_emissao", "TEXT"), ("total_produtos", "REAL"), ("desconto", "REAL NOT NULL DEFAULT 0"),
                ("frete", "REAL NOT NULL DEFAULT 0"), ("outros", "REAL NOT NULL DEFAULT 0"), ("ipi", "REAL NOT NULL DEFAULT 0"),
                ("concluida", "INTEGER NOT NULL DEFAULT 1"), ("sac_id", "INTEGER")],
    "itens_compra": [("embalagem", "TEXT"), ("fator", "REAL NOT NULL DEFAULT 1"), ("preco", "REAL"),
                     ("desconto", "REAL NOT NULL DEFAULT 0"), ("ipi", "REAL NOT NULL DEFAULT 0"), ("st", "TEXT"),
                     ("icms", "REAL NOT NULL DEFAULT 0")],
    # venda_id / titulo_id: lançamento criado sozinho por uma venda ou recebimento em Pix, depósito ou transferência
    "movimentos_bancarios": [("vencimento", "TEXT"), ("compensacao", "TEXT"), ("ofx_chave", "TEXT"), ("venda_id", "INTEGER"),
                             ("titulo_id", "INTEGER"), ("compra_id", "INTEGER"), ("sac_id", "INTEGER"), ("transporte_id", "INTEGER"),
                             ("alterado", "INTEGER NOT NULL DEFAULT 0")],  # mudado aqui: a volta leva a mudança
    # sac_id: número do registro no Tecnobyte, para a volta não criar de novo o que já está lá
    "contas_bancarias": [("sac_id", "INTEGER")], "baixas_estoque": [("sac_id", "INTEGER")],
    "ajustes_estoque": [("sac_id", "INTEGER")],
    "classificacoes": [("uf", "TEXT"), ("pais", "TEXT")],  # localidade: UF e país (manual: Cadastro de localidades)
    "cheques": [("documento", "TEXT NOT NULL DEFAULT ''"), ("data_baixa", "TEXT"), ("venda_id", "INTEGER REFERENCES vendas(id)"),
                ("sac_id", "INTEGER")],  # número do cheque no original (CHEQUERECEBIDO.ID)
    "itens_venda": [("desconto", "REAL NOT NULL DEFAULT 0"), ("embalagem", "TEXT"), ("fator", "REAL NOT NULL DEFAULT 1"),
                    ("comissao", "REAL"), ("situacao_tributaria", "TEXT"), ("icms", "REAL"),  # NULL = a do produto
                    ("custo", "REAL")],  # custo do produto no dia da venda (NULL = venda antiga: usa o de hoje)
}


def _migrar(con: sqlite3.Connection) -> None:
    """Atualiza bancos criados antes dos papéis: admin vira 'admin', o resto fica sem privilégios."""
    colunas = {l["name"] for l in con.execute("PRAGMA table_info(usuarios)")}
    if "papel" not in colunas:
        con.execute("ALTER TABLE usuarios ADD COLUMN papel TEXT NOT NULL DEFAULT 'leitura'")
        con.execute("UPDATE usuarios SET papel = 'admin' WHERE admin = 1")
        con.commit()
    colunas_vendas = {l["name"] for l in con.execute("PRAGMA table_info(vendas)")}
    if "chave" not in colunas_vendas:
        con.execute("ALTER TABLE vendas ADD COLUMN chave TEXT")
    if "estornada" not in colunas_vendas:
        con.execute("ALTER TABLE vendas ADD COLUMN estornada INTEGER NOT NULL DEFAULT 0")
    sem_compensacao = "compensacao" not in {l["name"] for l in con.execute("PRAGMA table_info(movimentos_bancarios)")}
    for tabela, novas in COLUNAS_NOVAS.items():
        existentes = {l["name"] for l in con.execute(f"PRAGMA table_info({tabela})")}
        for nome, tipo in novas:
            if nome not in existentes:
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")
    if sem_compensacao:  # lançamentos de antes da data de compensação contavam como já efetivados: continuam assim
        con.execute("UPDATE movimentos_bancarios SET vencimento = data, compensacao = data")
    for v in con.execute("SELECT id, vendedor_id, chave, data FROM vendas WHERE chave LIKE 'vendedor-%-%'").fetchall():
        # pedidos importados antes de existir a tabela: a marca ficava só na chave da venda
        con.execute("INSERT OR IGNORE INTO vendas_importadas VALUES (?, ?, ?, ?, ?)",
                    (v["id"], v["vendedor_id"], v["chave"].split("-")[2], v["chave"], v["data"]))
    sql = (con.execute("SELECT sql FROM sqlite_master WHERE name = 'classificacoes'").fetchone() or [""])[0]
    if "'fabricante', 'grupo')" in sql:  # bancos antigos só aceitavam fabricante/grupo: recria aceitando as listas das pessoas
        con.executescript("""
            ALTER TABLE classificacoes RENAME TO classificacoes_antiga;
            CREATE TABLE classificacoes (id INTEGER PRIMARY KEY,
                tipo TEXT NOT NULL CHECK (tipo IN ('fabricante', 'grupo', 'profissao', 'grupo_pessoa', 'localidade', 'pais')),
                nome TEXT NOT NULL, UNIQUE (tipo, nome));
            INSERT INTO classificacoes (id, tipo, nome) SELECT id, tipo, nome FROM classificacoes_antiga;
            DROP TABLE classificacoes_antiga;""")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_produtos_barras ON produtos(codigo_barras) WHERE codigo_barras IS NOT NULL")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_baixas_chave ON baixas_estoque(chave) WHERE chave IS NOT NULL")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_devolucoes_chave ON devolucoes(chave) WHERE chave IS NOT NULL")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_vendas_chave ON vendas(chave) WHERE chave IS NOT NULL")
    con.commit()


# Índices: sem eles cada busca lê a tabela inteira (com 50 mil vendas isso trava). Criados depois da migração
# porque algumas colunas só existem depois dela. IF NOT EXISTS: rodar de novo não custa nada.
INDICES = [
    ("itens_venda", "venda_id"), ("itens_venda", "produto_id"), ("vendas", "data"), ("vendas", "cliente_id"),
    ("vendas", "vendedor_id"), ("vendas", "bandeira_id"), ("vendas", "orcamento, pendente"), ("titulos", "tipo, quitado, vencimento"),
    ("titulos", "tipo, origem_id"), ("titulos", "parte, tipo"), ("titulos", "titulo_origem_id"), ("clientes", "nome"), ("produtos", "descricao"), ("pessoas", "nome"), ("pessoas", "documento"),
    ("clientes", "pessoa_id"), ("fornecedores", "pessoa_id"), ("vendedores", "pessoa_id"), ("transportadores", "pessoa_id"),
    ("pessoa_telefones", "pessoa_id"), ("pessoa_internet", "pessoa_id"), ("pessoa_contatos", "pessoa_id"), ("pessoa_referencias", "pessoa_id"),
    ("dados_cartao", "venda_id"), ("recebiveis_cartao", "venda_id"), ("recebiveis_cartao", "previsto"), ("recebiveis_cartao", "recebido_em"),
    ("produtos", "grupo"), ("produtos", "fabricante"), ("produtos", "preco_promocao"), ("promocoes", "produto_id"), ("produtos", "codigo_barras"), ("produtos", "referencia"), ("fornecedores", "nome"), ("itens_compra", "compra_id"),
    ("itens_compra", "produto_id"), ("compras", "data"), ("devolucoes", "venda_id"), ("itens_devolucao", "devolucao_id"),
    ("embalagens", "produto_id"), ("pagamentos_venda", "venda_id"), ("pagamentos_compra", "compra_id"), ("pagamentos_transporte", "transporte_id"), ("titulos", "transporte_id"), ("produto_vendedores", "vendedor_id"), ("compras", "concluida"), ("vendas", "caixa_id"), ("titulos", "caixa_id"), ("caixas", "numero, fechado_em"), ("caixa_movimentos", "caixa_id"), ("auditoria", "id"), ("cheques", "vencimento"), ("movimentos_bancarios", "conta_id, data"), ("movimentos_bancarios", "venda_id"), ("ajustes_estoque", "produto_id"),
    ("valores_extras", "produto_id"), ("valores_extras", "cliente_id"), ("valores_extras", "venda_id"),
]


def _indices(con: sqlite3.Connection) -> None:
    criou = False
    for tabela, colunas in INDICES:
        nome = f"ix_{tabela}_{colunas.replace(', ', '_')}"
        try:
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name=?", (nome,)).fetchone():
                continue
            con.execute(f"CREATE INDEX IF NOT EXISTS {nome} ON {tabela}({colunas})")
            criou = True
        except sqlite3.OperationalError:
            continue  # tabela ou coluna que esta versão do banco não tem
    if criou:
        con.execute("ANALYZE")  # o planejador de consultas passa a conhecer o tamanho das tabelas
        con.commit()


def _assinatura(funcao) -> bytes:
    """Bytes que mudam quando o código da função muda (iguais entre execuções; sem endereços de memória)."""
    cod = funcao.__code__
    simples = [c for c in cod.co_consts if isinstance(c, (str, int, float, bytes, tuple))]
    return cod.co_code + repr(simples).encode() + repr(cod.co_names).encode()


# O servidor abre uma conexão por pedido: montar tabelas, migrações e índices a cada vez gastava CPU à toa.
# Agora só roda quando o banco ainda não está na versão deste programa (guardada em PRAGMA user_version).
# COLUNAS_NOVAS entra na conta: uma coluna nova também tem que fazer o banco já instalado ser atualizado
VERSAO_ESQUEMA = zlib.crc32(SCHEMA.encode() + repr(COLUNAS_NOVAS).encode() + _assinatura(_migrar)
                            + _assinatura(_indices)) & 0x7FFFFFFF or 1


def numero_do_papel(con, tabela: str, pessoa_id: int) -> int | None:
    """Ligado ao Tecnobyte, cliente, vendedor e fornecedor têm o código da pessoa, como lá. Sem ele, o próximo livre."""
    if not getattr(con, "mesmo_numero", False) or con.execute(f"SELECT 1 FROM {tabela} WHERE id = ?", (pessoa_id,)).fetchone():
        return None
    return pessoa_id


def conectar(caminho: str = ":memory:", fabrica: type[sqlite3.Connection] = sqlite3.Connection) -> sqlite3.Connection:
    con = sqlite3.connect(caminho, factory=fabrica)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if caminho != ":memory:":
        # WAL: quem lê não bloqueia quem grava (vários terminais ao mesmo tempo) e gravar é bem mais rápido.
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA synchronous = NORMAL")   # seguro no WAL: no pior caso perde só a última gravação numa queda de energia
        con.execute("PRAGMA busy_timeout = 20000")   # espera até 20 s em vez de dar "banco travado"
        con.execute("PRAGMA temp_store = MEMORY")
        con.execute("PRAGMA cache_size = -20000")    # até ~20 MB de cache por conexão (não mais que isso de RAM)
        con.execute("PRAGMA mmap_size = 134217728")  # leitura direta do arquivo, sem copiar (até 128 MB)
    if caminho == ":memory:" or con.execute("PRAGMA user_version").fetchone()[0] != VERSAO_ESQUEMA:
        con.executescript(SCHEMA)
        _migrar(con)
        _indices(con)
        if caminho != ":memory:":
            con.execute(f"PRAGMA user_version = {VERSAO_ESQUEMA}")
            con.commit()
    if caminho != ":memory:" and con.execute("PRAGMA application_id").fetchone()[0] != (dia := int(date.today().strftime("%Y%m%d"))):
        _virar_promocoes(con, dia)
    return con


def _virar_promocoes(con, dia: int) -> None:
    """Uma vez por dia: a ficha do produto passa a mostrar a promoção que vale hoje (uma acabou ontem, outra começa agora).
    O dia fica no próprio banco (application_id), para um backup antigo restaurado também ser acertado."""
    from opensac_core import promocoes
    try:
        promocoes.espelhar(con)
        con.execute(f"PRAGMA application_id = {dia}")
        con.commit()
    except sqlite3.OperationalError:  # banco ocupado: a próxima conexão tenta de novo
        con.rollback()
