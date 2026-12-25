"""Regras de negócio do OpenSAC-Core: acesso, cadastros, vendas, compras e financeiro."""
import hashlib
import heapq
import hmac
import os
import re
from datetime import date, datetime, timedelta

from opensac_core import seguranca
from opensac_core.dinheiro import (
    BRUTO_ITEM_VENDA,
    TOTAL_ITEM_COMPRA,
    arred_sql,
    arredondar,
    dividir,
    num_txt,
    preco_da_venda_sql,
    reais,
)


class ErroNegocio(Exception):
    """Erro de regra de negócio (dado inválido, estoque insuficiente etc.)."""


class ErroDuplicado(ErroNegocio):
    """Código ou documento já usado por outro registro; `sugestao` traz o próximo código livre, se houver."""

    def __init__(self, mensagem, sugestao=None):
        super().__init__(mensagem)
        self.sugestao = sugestao


# ---------- Acesso e usuários ----------

def _hash_senha(senha: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha512", senha.encode(), salt, 200_000).hex()


def _checar_senha(senha: str, login: str) -> None:
    try:
        seguranca.validar_senha(senha, login)
    except seguranca.SenhaFraca as e:
        raise ErroNegocio(str(e)) from None


def criar_usuario(con, login: str, senha: str, admin: bool = False, papel: str | None = None) -> int:
    """Sem papel informado, o usuário nasce com o menor privilégio ('leitura'); admin=True vira 'admin'."""
    papel = papel or ("admin" if admin else "leitura")
    if papel not in seguranca.PAPEIS:
        raise ErroNegocio(f"papel inválido: {papel}")
    if not login.strip():
        raise ErroNegocio("login não pode ficar vazio")
    _checar_senha(senha, login)
    salt = os.urandom(16)
    cur = con.execute(
        "INSERT INTO usuarios (login, senha_hash, salt, admin, papel) VALUES (?, ?, ?, ?, ?)",
        (login, _hash_senha(senha, salt), salt.hex(), int(papel == "admin"), papel),
    )
    con.commit()
    return cur.lastrowid


_SAL_FALSO = bytes(16)
_HASH_FALSO = "0" * 128  # só para comparar: o tempo igual vem do _hash_senha calculado em autenticar (abrir fica leve)


def autenticar(con, login: str, senha: str) -> bool:
    """Gasta o mesmo tempo com usuário existente ou não, para não revelar quem tem conta."""
    row = con.execute("SELECT senha_hash, salt FROM usuarios WHERE login = ?", (login,)).fetchone()
    if row is None:
        esperado = _hash_senha(senha, _SAL_FALSO)
        hmac.compare_digest(esperado, _HASH_FALSO)
        return False
    esperado = _hash_senha(senha, bytes.fromhex(row["salt"]))
    return hmac.compare_digest(esperado, row["senha_hash"])


def papel_do_usuario(con, login: str) -> str | None:
    row = con.execute("SELECT papel FROM usuarios WHERE login = ?", (login,)).fetchone()
    return row["papel"] if row else None


def trocar_senha(con, login: str, senha_nova: str) -> None:
    _checar_senha(senha_nova, login)
    salt = os.urandom(16)
    con.execute(
        "UPDATE usuarios SET senha_hash = ?, salt = ? WHERE login = ?",
        (_hash_senha(senha_nova, salt), salt.hex(), login),
    )
    con.commit()


def recuperar_admin(con, login: str, senha: str) -> bool:
    """Redefine a senha e garante papel admin; cria o usuário se não existir. True se já existia."""
    existe = con.execute("SELECT 1 FROM usuarios WHERE login = ?", (login,)).fetchone() is not None
    if existe:
        trocar_senha(con, login, senha)
        con.execute("UPDATE usuarios SET admin = 1, papel = 'admin' WHERE login = ?", (login,))
        con.commit()
    else:
        criar_usuario(con, login, senha, admin=True)
    return existe


USUARIO_PADRAO = ("ADM", "12345")  # como no original: o banco novo já vem com este administrador


def garantir_usuario_padrao(con) -> bool:
    """Banco sem nenhum usuário (instalação nova): cria ADM / 12345. True se criou. Troque a senha depois."""
    if con.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone():
        return False
    login, senha = USUARIO_PADRAO
    salt = os.urandom(16)
    con.execute("INSERT INTO usuarios (login, senha_hash, salt, admin, papel) VALUES (?, ?, ?, 1, 'admin')",
                (login, _hash_senha(senha, salt), salt.hex()))
    con.commit()
    return True


# ---------- Cadastros ----------

def _dv_cpf_cnpj(digitos: str, pesos: list[int]) -> int:
    resto = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
    return 0 if resto < 2 else 11 - resto


def normalizar_documento(doc) -> str | None:
    """Só dígitos; vazio vira None; CPF/CNPJ precisam ter dígitos verificadores corretos."""
    d = "".join(c for c in str(doc or "") if c.isdigit())
    if not d:
        return None
    if len(d) == 11 and d != d[0] * 11:
        ok = (_dv_cpf_cnpj(d[:9], list(range(10, 1, -1))) == int(d[9])
              and _dv_cpf_cnpj(d[:10], list(range(11, 1, -1))) == int(d[10]))
    elif len(d) == 14 and d != d[0] * 14:
        p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        ok = (_dv_cpf_cnpj(d[:12], p1) == int(d[12])
              and _dv_cpf_cnpj(d[:13], [6] + p1) == int(d[13]))
    else:
        ok = False
    if not ok:
        raise ErroNegocio("CPF/CNPJ inválido")
    return d


def _checar_duplicado(con, tabela, documento, rotulo):
    if documento is None:
        return
    dono = con.execute(f"SELECT id, nome FROM {tabela} WHERE documento = ?", (documento,)).fetchone()
    if dono:
        raise ErroDuplicado(f"CPF/CNPJ já cadastrado em {rotulo} {dono['id']} ({dono['nome']})")


# maiores valores que o programa original aceita (o banco dele não guarda mais que isto)
QTD_MIN, QTD_MAX, PRECO_MAX, VALOR_MAX = 0.001, 9_999_999.999, 999_999_999.9999, 999_999_999.99


def conferir_limites(rotulo: str, quantidade: float | None = None, preco: float | None = None, total: float | None = None) -> None:
    """Recusa número absurdo: quase sempre é o código de barras lido no campo da quantidade ou do preço."""
    if quantidade is not None and not QTD_MIN - 1e-9 <= quantidade <= QTD_MAX:
        raise ErroNegocio(f"quantidade inválida em {rotulo}: use de 0,001 a 9.999.999,999 (o código de barras foi lido no campo errado?)")
    if preco is not None and not 0 <= preco <= PRECO_MAX:
        raise ErroNegocio(f"preço inválido em {rotulo}: o máximo é 999.999.999,99 (o código de barras foi lido no campo errado?)")
    if total is not None and total > VALOR_MAX:
        raise ErroNegocio(f"total inválido em {rotulo}: passa de R$ 999.999.999,99")


def _guardadas_com_produto(con, produto_id: int) -> str:
    """Como no original: vendas guardadas (não concluídas) que também têm o produto. Ajuda a achar onde ele está preso."""
    ids = [str(r[0]) for r in con.execute(
        "SELECT DISTINCT v.id FROM vendas v JOIN itens_venda i ON i.venda_id = v.id WHERE i.produto_id = ? AND v.pendente = 1 "
        "AND v.orcamento = 1 AND v.estornada = 0 AND v.convertido_em IS NULL ORDER BY v.id LIMIT 6", (produto_id,))]
    if not ids:
        return ""
    return f". Vendas guardadas com este produto: {', '.join(ids[:5])}{'…' if len(ids) > 5 else ''}"


def _falta_estoque(con, produto_id: int, prod, pedido: float) -> str:
    return (f"estoque insuficiente de {prod['descricao']} (cód. {prod['codigo']}): tem {num_txt(prod['estoque'])}, pediu {num_txt(pedido)}"
            f"{_guardadas_com_produto(con, produto_id)} (para deixar ficar negativo: Configurações > Vendas > Permitir venda sem estoque disponível)")


def _nome_obrigatorio(nome) -> str:
    nome = " ".join(str(nome or "").split())
    if not nome:
        raise ErroNegocio("nome é obrigatório")
    return nome


def proximo_codigo_produto(con) -> str:
    """Próximo número livre: maior código numérico existente + 1 (1, 2, 3...). Nunca repete."""
    n = 0
    for (cod,) in con.execute("SELECT codigo FROM produtos"):
        if str(cod).isdigit():
            n = max(n, int(cod))
    return str(n + 1)


def codigo_produto_livre(con, codigo) -> bool:
    return con.execute("SELECT 1 FROM produtos WHERE UPPER(codigo) = ?", (str(codigo).strip().upper(),)).fetchone() is None


def sugerir_codigo_produto(con, desejado=None) -> str:
    """Devolve o próprio código se estiver livre; senão o próximo livre parecido.

    'AB-7' ocupado → 'AB-8'; '15' ocupado → '16'; 'CANETA' ocupado → 'CANETA-2'.
    Sem código desejado, é o próximo número da sequência.
    """
    desejado = str(desejado or "").strip().upper()
    if not desejado:
        return proximo_codigo_produto(con)
    if codigo_produto_livre(con, desejado):
        return desejado
    m = re.match(r"^(.*?)(\d+)$", desejado)
    prefixo, numero, largura = (m.group(1), int(m.group(2)), len(m.group(2))) if m else (desejado + "-", 1, 0)
    while True:
        numero += 1
        candidato = f"{prefixo}{numero:0{largura}d}"
        if codigo_produto_livre(con, candidato):
            return candidato


def cadastrar_produto(con, codigo, descricao, preco, custo=0.0, unidade="UN", ncm=None, **extras) -> int:
    from opensac_core import cadastros
    return cadastros.criar(con, "produtos", {"codigo": codigo, "descricao": descricao, "preco": preco, "custo": custo,
                                             "unidade": unidade, "ncm": ncm, **extras})


def cadastrar_cliente(con, nome, documento=None, email=None, grupo=None, **extras) -> int:
    from opensac_core import cadastros
    return cadastros.criar(con, "clientes", {"nome": nome, "documento": documento, "email": email,
                                             "grupo": grupo, **extras})


def cadastrar_fornecedor(con, nome, documento=None, **extras) -> int:
    from opensac_core import cadastros
    return cadastros.criar(con, "fornecedores", {"nome": nome, "documento": documento, **extras})


def cadastrar_vendedor(con, nome, documento=None, **extras) -> int:
    from opensac_core import cadastros
    return cadastros.criar(con, "vendedores", {"nome": nome, "documento": documento, **extras})


# ---------- Vendas ----------

def _saldo_devedor(con, cliente_id) -> float:
    return con.execute("SELECT COALESCE(SUM(valor - pago), 0) FROM titulos WHERE tipo = 'receber' AND parte = ? AND quitado = 0",
                       (str(cliente_id),)).fetchone()[0]


def conferir_credito(con, cliente, valor: float) -> None:
    """Configurações gerais > Crediário: bloqueia por limite insuficiente e por atraso maior que N dias.
    Quem tem a permissão de liberar crédito passa por cima (liberar_credito), como no original."""
    from opensac_core import configuracao
    if configuracao.obter(con, "crediario_bloquear_limite") == "1" and cliente["limite_credito"] > 0:
        aberto = _saldo_devedor(con, cliente["id"])
        if aberto + valor > cliente["limite_credito"] + 0.005:
            raise ErroNegocio(f"limite de crédito excedido ({cliente['nome']}): limite {reais(cliente['limite_credito'])}, "
                              f"em aberto {reais(aberto)}, nesta venda {reais(valor)}")
    if configuracao.obter(con, "crediario_bloquear_atraso") == "1":
        dias = int(float(configuracao.obter(con, "crediario_atraso_max") or 0))
        limite = (date.today() - timedelta(days=dias)).isoformat()
        venc = con.execute("SELECT MIN(vencimento) FROM titulos WHERE tipo = 'receber' AND parte = ? AND quitado = 0 "
                           "AND vencimento < ?", (str(cliente["id"]), limite)).fetchone()[0]
        if venc:
            atraso = (date.today() - date.fromisoformat(venc)).days
            raise ErroNegocio(f"crédito de {cliente['nome']} bloqueado: conta vencida há {atraso} dias "
                              f"(o máximo é {dias}; limite de crédito por atraso)")


def aviso_situacao(con, venda_id: int) -> str:
    """Configurações gerais > Crediário > “Verificar situação do cliente ao imprimir orçamento/pedido”:
    texto com as contas vencidas e o limite do cliente da venda ("" = nada a avisar ou opção desligada)."""
    from opensac_core import configuracao
    v = con.execute("SELECT cliente_id, orcamento, pendente FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    orcamento = bool(v and v["orcamento"] and not v["pendente"])
    aviso_cad = ""
    if v and v["cliente_id"] and configuracao.obter(
            con, "orcamento_aviso_cliente_imprimir" if orcamento else "venda_aviso_cliente_imprimir") == "1":
        aviso_cad = "\n".join(avisos_da_venda(con, v["cliente_id"], []))  # aviso escrito no cadastro do cliente
    return "\n".join(x for x in (aviso_cad, _situacao_do_cliente(con, v, orcamento)) if x)


def _situacao_do_cliente(con, v, orcamento: bool) -> str:
    from opensac_core import configuracao
    chave = "crediario_verificar_orcamento" if orcamento else "crediario_verificar_pedido"
    if v is None or not v["cliente_id"] or configuracao.obter(con, chave) != "1":
        return ""
    c = con.execute("SELECT id, nome, limite_credito FROM clientes WHERE id = ?", (v["cliente_id"],)).fetchone()
    vencidas = con.execute("SELECT COUNT(*), COALESCE(SUM(valor - pago), 0), MIN(vencimento) FROM titulos WHERE tipo = 'receber' "
                           "AND parte = ? AND quitado = 0 AND vencimento < ?", (str(c["id"]), date.today().isoformat())).fetchone()
    avisos = []
    if vencidas[0]:
        dias = (date.today() - date.fromisoformat(vencidas[2])).days
        avisos.append(f"{vencidas[0]} conta(s) vencida(s), {reais(vencidas[1])} (a mais antiga há {dias} dias)")
    aberto = _saldo_devedor(con, c["id"])
    if c["limite_credito"] > 0 and aberto > c["limite_credito"] + 0.005:
        avisos.append(f"em aberto {reais(aberto)}, acima do limite de {reais(c['limite_credito'])}")
    return f"{c['nome']}: " + "; ".join(avisos) if avisos else ""


FORMAS_PAGAMENTO = {"dinheiro": "Dinheiro", "pix": "PIX", "debito": "Cartão de débito", "credito": "Cartão de crédito",
                    "cheque": "Cheque à vista", "cheque_pre": "Cheque pré-datado", "crediario": "Crediário",
                    "deposito": "Depósito", "transferencia": "Transferência", "varias": "Várias formas"}
COM_TAXA = {"credito", "debito", "pix"}
A_PRAZO = {"crediario", "cheque_pre"}


def _fiscal_item(extra) -> tuple:
    """(comissão %, ST, ICMS %) mudados na venda para o item; None = vale o do cadastro do produto."""
    extra = extra or {}
    def pct(chave):
        if extra.get(chave) in (None, ""):
            return None
        v = round(float(extra[chave]), 4)
        if not 0 <= v <= 100:
            raise ErroNegocio(f"{'comissão' if chave == 'comissao' else 'ICMS'} entre 0 e 100%")
        return v
    st = str(extra.get("situacao_tributaria") or "").strip()[:10] or None
    return pct("comissao"), st, pct("icms")


def _linhas_venda(con, itens, orcamento, tabela_id=None, desc_max_usuario=None, preco_livre=False) -> list[tuple]:
    """Confere os itens e devolve (produto_id, quantidade em unidades, preço por unidade, desconto, total, embalagem, fator).

    Item: (produto_id, quantidade[, preço ou None[, desconto em R$[, embalagem]]]). Com embalagem, quantidade e preço
    são da embalagem (2 fardos a R$ 30); o estoque e `itens_venda.quantidade` ficam em unidades (12 UN).
    """
    from opensac_core import configuracao
    sem_estoque = configuracao.obter(con, "venda_sem_estoque") == "1"
    desc_max = 100.0 if preco_livre else float(configuracao.obter(con, "venda_desconto_maximo"))  # como no original:
    # quem pode alterar o preço não fica preso ao desconto máximo
    zerado_ok = configuracao.obter(con, "orcamento_preco_zerado" if orcamento else "venda_preco_zerado") == "1"
    if desc_max_usuario is not None and not preco_livre:
        desc_max = min(desc_max, float(desc_max_usuario))  # o limite do usuário nunca passa do limite geral
    linhas, pedido = [], {}
    bloqueia_promo = not preco_livre and configuracao.obter(con, "venda_bloquear_desc_promo") == "1"
    for item in itens:
        produto_id, quantidade = item[0], item[1]
        if quantidade <= 0:
            raise ErroNegocio("quantidade deve ser positiva")
        prod = con.execute("SELECT codigo, descricao, preco, estoque, servico, ativo, preco_promocao, promocao_inicio, promocao_fim "
                           "FROM produtos WHERE id = ?", (produto_id,)).fetchone()
        if prod is None:
            raise ErroNegocio(f"produto {produto_id} não existe")
        if not prod["ativo"]:
            raise ErroNegocio(f"o produto {produto_id} ({prod['descricao']}) está inativo")
        from opensac_core.embalagens import achar
        emb = achar(con, produto_id, item[4] if len(item) > 4 else None)
        fator = emb["fator"] if emb else 1.0
        padrao = _preco_padrao(con, produto_id, prod, emb, tabela_id)
        preco = item[2] if len(item) > 2 and item[2] is not None else padrao
        if preco < 0:
            raise ErroNegocio(f"preço negativo em '{prod['descricao']}'")
        if preco < 0.005 and not zerado_ok:
            raise ErroNegocio(f"'{prod['descricao']}' está com preço zerado. Para aceitar (cortesia), ligue "
                              f"“Permitir {'orçamento' if orcamento else 'venda'} com preço zerado” em Configurações gerais.")
        desconto = round(float(item[3]), 2) if len(item) > 3 and item[3] else 0.0
        bruto = arredondar(preco * quantidade, 2)
        if desconto < 0 or desconto > bruto:
            raise ErroNegocio(f"desconto inválido em '{prod['descricao']}' (máximo {reais(bruto)})")
        # 10% de R$ 0,55 são 5,5 centavos: o centavo arredondado para cima não é passar do máximo
        if bruto and desconto * 100 > desc_max * bruto + (0.999 if desc_max > 0 else 0.005):
            raise ErroNegocio(f"desconto acima do máximo permitido ({num_txt(desc_max)}%) em '{prod['descricao']}'")
        unidades = round(quantidade * fator, 6)
        conferir_limites(f"'{prod['descricao']}'", unidades, preco, bruto)
        if bloqueia_promo and _em_promocao(con, produto_id, prod, tabela_id) and (desconto or preco + 0.005 < padrao):
            raise ErroNegocio(f"'{prod['descricao']}' está em promoção: não aceita desconto nem preço menor que o da promoção "
                              "(Configurações gerais > Vendas > Bloquear desconto para produtos em promoção)")
        pedido[produto_id] = round(pedido.get(produto_id, 0) + unidades, 6)  # o mesmo produto pode estar em várias linhas
        if not orcamento and not sem_estoque and not prod["servico"] and prod["estoque"] + 1e-9 < pedido[produto_id]:
            raise ErroNegocio(_falta_estoque(con, produto_id, prod, pedido[produto_id]))
        fiscal = _fiscal_item(item[5] if len(item) > 5 else None)
        linhas.append((produto_id, unidades, round(preco / fator, 6), desconto, round(bruto - desconto, 2),
                       emb["nome"] if emb else None, fator, fiscal))
    return linhas


def _pagamento(forma, cliente, total, recebido, orcamento) -> tuple[str | None, float, float]:
    """Decide forma, valor recebido e troco. Sem forma: crediário com cliente, dinheiro sem."""
    if orcamento:
        return None, 0.0, 0.0
    forma = forma or ("crediario" if cliente is not None else "dinheiro")
    if forma not in FORMAS_PAGAMENTO or forma == "varias":
        raise ErroNegocio(f"forma de pagamento desconhecida: {forma}")
    if forma in A_PRAZO and cliente is None:
        raise ErroNegocio(f"{FORMAS_PAGAMENTO[forma].lower()} precisa de cliente")
    if forma != "dinheiro" or recebido is None:
        return forma, total, 0.0
    recebido = round(float(recebido), 2)
    if recebido + 0.005 < total:
        raise ErroNegocio(f"valor recebido menor que o total: falta {reais(total - recebido)}")
    return forma, recebido, round(recebido - total, 2)


def registrar_venda(con, cliente_id, itens, data=None, orcamento=False, parcelas=1, chave=None,
                    vendedor_id=None, observacoes=None, liberar_credito=False, forma=None, recebido=None,
                    taxa_pct=0.0, origem_id=None, pendente=False, tabela_id=None, desc_max_usuario=None,
                    bandeira_id=None, pagamentos=None, caixa_id=None, preco_livre=False, acrescimos=None,
                    plano=None, juro=None, cartao=None) -> int:
    """`cartao`: dados do comprovante, todos opcionais ({administradora_id, comprovante, autorizacao, data}).

    `plano`: parcelas do crediário escolhidas na janela de parcelamento (lista de {vencimento, valor}); sem ele,
    as parcelas saem iguais pelo prazo e intervalo das configurações. `juro`: juro de mora (% ao mês) dessas parcelas.

    itens: lista de (produto_id, quantidade[, preço ou None[, desconto em R$ na linha]]).

    `acrescimos`: {frete, seguro, despesas} em R$, somados ao total (como VALORFRETE/SEGURO/DESPESAS do original).

    `pagamentos`: venda paga em várias partes, lista de {forma, valor, parcelas, cliente_id, bandeira_id, taxa_pct,
    recebido}. Cada parte gera o que geraria sozinha (parcelas do crediário no cliente daquela parte, repasse do
    cartão/Pix, troco do dinheiro). Uma parte só, sem outro cliente, é a venda comum.

    Orçamento não mexe em estoque nem gera títulos. Venda baixa o estoque; crediário e cheque pré-datado
    (precisam de cliente) geram títulos a receber em parcelas mensais. Dinheiro calcula o troco.
    Recusa cliente, vendedor ou produto inativo e dívida acima do limite (a menos que `liberar_credito`).
    """
    if chave:  # mesmo envio repetido (clique duplo, rede ruim): devolve a venda já feita
        antiga = con.execute("SELECT id FROM vendas WHERE chave = ?", (chave,)).fetchone()
        if antiga:
            return antiga["id"]
    if not itens:
        raise ErroNegocio("venda sem itens")
    from opensac_core import configuracao
    observacoes = configuracao.conferir_texto(con, "venda_obs", observacoes) or None
    cliente = None
    if cliente_id is not None:
        cliente = con.execute("SELECT * FROM clientes WHERE id = ?", (cliente_id,)).fetchone()
        if cliente is None:
            raise ErroNegocio(f"o cliente {cliente_id} não existe")
        if not cliente["ativo"]:
            raise ErroNegocio(f"o cliente {cliente_id} ({cliente['nome']}) está inativo")
    if vendedor_id is not None:
        vend = con.execute("SELECT nome, ativo FROM vendedores WHERE id = ?", (vendedor_id,)).fetchone()
        if vend is None:
            raise ErroNegocio(f"o vendedor {vendedor_id} não existe")
        if not vend["ativo"]:
            raise ErroNegocio(f"o vendedor {vendedor_id} ({vend['nome']}) está inativo")
    if pagamentos and not orcamento:
        unica = pagamentos[0] if len(pagamentos) == 1 else None
        if unica and str(unica.get("cliente_id") or cliente_id or "") == str(cliente_id or ""):
            forma, recebido = unica.get("forma"), unica.get("recebido")
            parcelas, taxa_pct = int(unica.get("parcelas") or 1), unica.get("taxa_pct") or 0
            bandeira_id, pagamentos = unica.get("bandeira_id"), None
            cartao = unica.get("cartao") or cartao
            plano, juro = unica.get("plano") or plano, unica.get("juro") if unica.get("juro") not in (None, "") else juro
    else:
        pagamentos = None
    if cliente is None and parcelas > 1 and not orcamento and forma != "credito" and not pagamentos:  # parcelado no cartão: quem deve é a operadora
        raise ErroNegocio("venda parcelada precisa de cliente")
    if origem_id is not None:  # a venda nasce de um orçamento / venda não concluída
        origem = con.execute("SELECT orcamento, pendente, data, hora, convertido_em, estornada FROM vendas WHERE id = ?", (origem_id,)).fetchone()
        if origem is None or not origem["orcamento"]:
            raise ErroNegocio(f"{origem_id} não é um orçamento nem venda em aberto (já foi concluída?)")
        if origem["convertido_em"]:
            raise ErroNegocio(f"o orçamento {origem_id} já virou a venda {origem['convertido_em']}")
        if orcamento and not (pendente and origem["pendente"]):
            raise ErroNegocio("um orçamento não vira outro orçamento: grave um novo")
    # como no original, a venda não concluída é a mesma do começo ao fim: guardar de novo ou concluir mantém o número
    numero = origem_id if origem_id is not None and origem["pendente"] else None
    if data is None and numero and (orcamento or configuracao.obter(con, "venda_atualizar_data") != "1"):
        data = origem["data"]  # como no original: a venda não concluída mantém a data em que foi aberta
        hora = origem["hora"]
    else:
        hora = None
    data = data or date.today().isoformat()
    hora = hora or datetime.now().strftime("%H:%M:%S")  # o original só guarda a data; a hora vai na observação ao exportar
    if tabela_id:
        from opensac_core.tabelas_preco import obter_linha
        if not obter_linha(con, tabela_id)["ativo"]:
            raise ErroNegocio("a tabela de preço está inativa")
    linhas = _linhas_venda(con, itens, orcamento, tabela_id, desc_max_usuario, preco_livre)
    extras = conferir_acrescimos(acrescimos)
    total = round(sum(l[4] for l in linhas) + sum(extras.values()), 2)
    if total < 0.005 and not orcamento and configuracao.obter(con, "venda_preco_zerado") != "1":  # como no original
        raise ErroNegocio("não é permitido concluir a venda com o total zerado. Para aceitar (cortesia), ligue "
                          "“Permitir venda com preço zerado” em Configurações gerais.")
    desconto = round(sum(l[3] for l in linhas), 2)
    taxa = 0.0
    if pagamentos:
        partes = _partes_pagamento(con, pagamentos, cliente_id, total, liberar_credito)
        venda_id = _gravar_venda_dividida(con, partes, cliente_id, data, total, desconto, linhas, chave, vendedor_id,
                                          observacoes, tabela_id, origem_id, caixa_id, extras, numero)
        con.execute("UPDATE vendas SET hora = ? WHERE id = ?", (hora, venda_id))
        con.commit()
        return venda_id
    if forma in COM_TAXA and not orcamento:  # acréscimo da maquininha/Pix cobrado do cliente
        taxa_pct = float(taxa_pct or 0)
        if not 0 <= taxa_pct <= 100:
            raise ErroNegocio("taxa entre 0 e 100%")
        taxa = arredondar(total * taxa_pct / 100, 2)
        total = round(total + taxa, 2)
    forma, recebido, troco = _pagamento(forma, cliente, total, recebido, orcamento)
    if parcelas < 0 or (forma in A_PRAZO and not orcamento and not plano and not 1 <= parcelas <= 200):
        raise ErroNegocio("parcelamento: de 1 a 200 parcelas")  # com 0, a venda a prazo ficava sem conta a receber
    a_prazo = forma in A_PRAZO
    if a_prazo and not liberar_credito:
        conferir_credito(con, cliente, total)

    bandeira = int(bandeira_id) if bandeira_id and forma in ("credito", "debito") else None
    if bandeira and not con.execute("SELECT 1 FROM bandeiras_cartao WHERE id = ?", (bandeira,)).fetchone():
        raise ErroNegocio(f"a bandeira {bandeira} não existe")
    from opensac_core import bancario, cartoes
    do_cartao = cartoes.conferir_dados(con, cartao, forma, parcelas) if not orcamento else None
    sac_id = _liberar_numero(con, numero)
    numero = numero or _numero_novo(con, orcamento and not pendente)
    cur = con.execute(
        "INSERT INTO vendas (id, sac_id, cliente_id, data, total, orcamento, chave, vendedor_id, observacoes, forma_pagamento, "
        "recebido, troco, desconto, taxa, pendente, tabela_preco_id, bandeira_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (numero, sac_id, cliente_id, data, total, int(orcamento), chave or None, vendedor_id, observacoes or None, forma,
         recebido, troco, desconto, taxa, int(bool(pendente and orcamento)), tabela_id or None, bandeira),
    )
    venda_id = cur.lastrowid
    con.execute("UPDATE vendas SET hora = ? WHERE id = ?", (hora, venda_id))
    _gravar_acrescimos(con, venda_id, extras)
    if caixa_id and not orcamento:
        con.execute("UPDATE vendas SET caixa_id = ? WHERE id = ?", (caixa_id, venda_id))
    for produto_id, quantidade, preco, desc, _total, embalagem, fator, fiscal in linhas:
        con.execute(
            "INSERT INTO itens_venda (venda_id, produto_id, quantidade, preco_unitario, desconto, embalagem, fator, "
            "comissao, situacao_tributaria, icms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (venda_id, produto_id, quantidade, preco, desc, embalagem, fator, *fiscal),
        )
        if not orcamento:
            con.execute("UPDATE produtos SET estoque = ROUND(estoque - ?, 6) WHERE id = ?", (quantidade, produto_id))
    _custo_e_comissao_do_dia(con, venda_id)
    if a_prazo:
        gerar_parcelas(con, "receber", venda_id, cliente_id, total, parcelas, data, plano=plano, juro=juro)
    elif forma in ("credito", "debito", "pix") and not orcamento:
        cartoes.gravar_dados(con, venda_id, do_cartao)
        cartoes.gerar(con, venda_id, forma, total, (do_cartao or {}).get("data") or data, parcelas if forma == "credito" else 1, bandeira)
    if not orcamento:
        bancario.lancar_sozinho(con, forma, total, data, venda_id)
    if origem_id is not None and not numero:
        con.execute("UPDATE vendas SET convertido_em = ? WHERE id = ?", (venda_id, origem_id))
    con.commit()
    return venda_id


ESPERANDO, ORCAMENTO_DE_LA = 800_000_000, 900_000_000  # faixas da mão dupla (opensac_vault/esperando.py e espelho.py)


def numero_visivel(venda_id: int | None) -> str:
    """O número como a pessoa vê. Na mão dupla com o Tecnobyte os orçamentos e as vendas esperando usam outra faixa por dentro:
    o orçamento aparece com o número que tem lá; a venda que ainda espera, como provisória."""
    if not venda_id or venda_id <= ESPERANDO:
        return str(venda_id or "")
    return str(venda_id - ORCAMENTO_DE_LA) if venda_id > ORCAMENTO_DE_LA else f"{venda_id - ESPERANDO} (provisório)"


def _numero_novo(con, orcamento: bool = False) -> int | None:
    """Na mão dupla com o Tecnobyte, o número que ele daria à próxima venda. Fora dela, None: o próximo daqui."""
    proximo = getattr(con, "proximo_numero", None)
    return proximo(bool(orcamento)) if proximo else None


def _liberar_numero(con, numero: int | None) -> int | None:
    """Tira a venda em aberto para a nova entrar no lugar com o mesmo número, na mesma gravação. Devolve o número dela no
    original (se veio de lá). Se outro terminal concluiu no meio do caminho, recusa: a venda não sai duas vezes."""
    if not numero:
        return None
    if not con.execute("UPDATE vendas SET pendente = 1 WHERE id = ? AND orcamento = 1 AND convertido_em IS NULL AND estornada = 0",
                       (numero,)).rowcount:
        raise ErroNegocio(f"a venda {numero} não está mais em aberto (concluída ou descartada em outro computador)")
    sac_id = con.execute("SELECT sac_id FROM vendas WHERE id = ?", (numero,)).fetchone()[0]
    con.execute("DELETE FROM itens_venda WHERE venda_id = ?", (numero,))
    con.execute("DELETE FROM vendas WHERE id = ?", (numero,))
    return sac_id


def _custo_e_comissao_do_dia(con, venda_id: int) -> None:
    """Como no original: cada item guarda o custo e a % de comissão do produto naquele dia. Mudar o cadastro depois
    não mexe no lucro nem na comissão do que já foi vendido."""
    con.execute("UPDATE itens_venda SET (custo, comissao) = (SELECT p.custo, COALESCE(itens_venda.comissao, p.comissao) FROM produtos p "
                "WHERE p.id = itens_venda.produto_id) WHERE venda_id = ?", (venda_id,))


ACRESCIMOS = ("frete", "seguro", "despesas")


def conferir_acrescimos(acrescimos) -> dict:
    """Frete, seguro e outras despesas da venda: números em R$, nunca negativos (ausente = 0)."""
    saida = {}
    for nome in ACRESCIMOS:
        try:
            valor = round(float((acrescimos or {}).get(nome) or 0), 2)
        except (TypeError, ValueError) as e:
            raise ErroNegocio(f"{nome}: valor inválido") from e
        if valor < 0:
            raise ErroNegocio(f"{nome} não pode ser negativo")
        saida[nome] = valor
    return saida


def _gravar_acrescimos(con, venda_id: int, extras: dict) -> None:
    if any(extras.values()):
        con.execute("UPDATE vendas SET frete = ?, seguro = ?, despesas = ? WHERE id = ?",
                    (extras["frete"], extras["seguro"], extras["despesas"], venda_id))


def _partes_pagamento(con, pagamentos, cliente_id, total, liberar_credito) -> list[dict]:
    """Confere as partes: formas conhecidas, valores que somam o total, cliente em quem compra a prazo e limite de crédito."""
    if len(pagamentos) > 200:
        raise ErroNegocio("no máximo 200 partes de pagamento numa venda")
    from opensac_core import cartoes, configuracao
    modo = configuracao.obter(con, "pagamento_dividido")
    if modo == "uma" and len(pagamentos) > 1:
        raise ErroNegocio("o pagamento dividido está desligado nas configurações: use uma forma só")
    partes, dividas = [], {}
    for n, p in enumerate(pagamentos, start=1):
        forma = p.get("forma")
        if forma not in FORMAS_PAGAMENTO or forma == "varias":
            raise ErroNegocio(f"parte {n}: forma de pagamento desconhecida: {forma}")
        try:
            valor = round(float(p.get("valor") or 0), 2)
            parcelas = int(p.get("parcelas") or 1)
            taxa_pct = float(p.get("taxa_pct") or 0) if forma in COM_TAXA else 0.0
            recebido = round(float(p["recebido"]), 2) if forma == "dinheiro" and p.get("recebido") not in (None, "") else valor
        except (TypeError, ValueError):
            raise ErroNegocio(f"parte {n}: valor, parcelas ou taxa inválidos") from None
        if valor <= 0:
            raise ErroNegocio(f"parte {n}: o valor precisa ser maior que zero")
        if not 1 <= parcelas <= 200 or (forma != "credito" and forma not in A_PRAZO and parcelas != 1):
            raise ErroNegocio(f"parte {n}: parcelas só em crediário, cheque pré-datado ou cartão de crédito")
        if not 0 <= taxa_pct <= 100:
            raise ErroNegocio(f"parte {n}: taxa entre 0 e 100%")
        if recebido + 0.005 < valor:
            raise ErroNegocio(f"parte {n}: dinheiro entregue menor que o valor da parte")
        devedor = None
        if forma in A_PRAZO:
            devedor = p.get("cliente_id") or cliente_id
            if modo == "original" and str(devedor) != str(cliente_id):
                raise ErroNegocio(f"parte {n}: no modo igual ao original, a prazo só no nome do cliente da venda")
            if modo == "original" and any(x["forma"] in A_PRAZO for x in partes):
                raise ErroNegocio(f"parte {n}: no modo igual ao original, só uma parte a prazo por venda")
            if devedor in (None, ""):
                raise ErroNegocio(f"parte {n}: {FORMAS_PAGAMENTO[forma].lower()} precisa de cliente")
            c = con.execute("SELECT id, nome, ativo, limite_credito FROM clientes WHERE id = ?", (int(devedor),)).fetchone()
            if c is None:
                raise ErroNegocio(f"parte {n}: o cliente {devedor} não existe")
            if not c["ativo"]:
                raise ErroNegocio(f"parte {n}: o cliente {devedor} ({c['nome']}) está inativo")
            devedor = c["id"]
            dividas[devedor] = (c, round(dividas.get(devedor, (c, 0.0))[1] + valor, 2))
        bandeira = int(p["bandeira_id"]) if p.get("bandeira_id") and forma in ("credito", "debito") else None
        if bandeira and not con.execute("SELECT 1 FROM bandeiras_cartao WHERE id = ?", (bandeira,)).fetchone():
            raise ErroNegocio(f"parte {n}: a bandeira {bandeira} não existe")
        do_cartao = cartoes.conferir_dados(con, p.get("cartao"), forma, parcelas)
        partes.append({"forma": forma, "valor": valor, "taxa": arredondar(valor * taxa_pct / 100, 2), "parcelas": parcelas,
                       "cliente_id": devedor, "bandeira_id": bandeira, "cartao": do_cartao,
                       "recebido": recebido if forma == "dinheiro" else valor,
                       "troco": round(recebido - valor, 2) if forma == "dinheiro" else 0.0,
                       "plano": p.get("plano") if forma in A_PRAZO else None,
                       "juro": p.get("juro") if forma in A_PRAZO else None})
    soma = round(sum(p["valor"] for p in partes), 2)
    if abs(soma - total) > 0.005:
        falta = round(total - soma, 2)
        raise ErroNegocio(f"as formas de pagamento somam {reais(soma)} e a venda é {reais(total)}: "
                          + (f"falta {reais(falta)}" if falta > 0 else f"sobra {reais(-falta)}"))
    if not liberar_credito:
        for c, valor in dividas.values():
            conferir_credito(con, c, valor)
    return partes


def _gravar_venda_dividida(con, partes, cliente_id, data, total, desconto, linhas, chave, vendedor_id, observacoes,
                           tabela_id, origem_id, caixa_id=None, extras=None, mesmo_numero=None) -> int:
    taxa = round(sum(p["taxa"] for p in partes), 2)
    total = round(total + taxa, 2)
    recebido = round(sum(p["recebido"] + p["taxa"] for p in partes), 2)
    troco = round(sum(p["troco"] for p in partes), 2)
    sac_id = _liberar_numero(con, mesmo_numero)
    numero_venda = mesmo_numero or _numero_novo(con)
    venda_id = con.execute(
        "INSERT INTO vendas (id, sac_id, cliente_id, data, total, orcamento, chave, vendedor_id, observacoes, forma_pagamento, "
        "recebido, troco, desconto, taxa, pendente, tabela_preco_id) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, 'varias', ?, ?, ?, ?, 0, ?)",
        (numero_venda, sac_id, cliente_id, data, total, chave or None, vendedor_id, observacoes or None, recebido, troco, desconto, taxa,
         tabela_id or None)).lastrowid
    _gravar_acrescimos(con, venda_id, extras or {})
    if caixa_id:
        con.execute("UPDATE vendas SET caixa_id = ? WHERE id = ?", (caixa_id, venda_id))
    for produto_id, quantidade, preco, desc, _total, embalagem, fator, fiscal in linhas:
        con.execute("INSERT INTO itens_venda (venda_id, produto_id, quantidade, preco_unitario, desconto, embalagem, fator, "
                    "comissao, situacao_tributaria, icms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (venda_id, produto_id, quantidade, preco, desc, embalagem, fator, *fiscal))
        con.execute("UPDATE produtos SET estoque = ROUND(estoque - ?, 6) WHERE id = ?", (quantidade, produto_id))
    _custo_e_comissao_do_dia(con, venda_id)
    from opensac_core import bancario, cartoes
    numero = 1  # as parcelas de dois crediários seguem a numeração (venda-1, venda-2, …), sem repetir documento
    for p in partes:
        pagamento_id = con.execute(
            "INSERT INTO pagamentos_venda (venda_id, forma, valor, taxa, parcelas, cliente_id, bandeira_id, recebido, troco) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (venda_id, p["forma"], p["valor"], p["taxa"], p["parcelas"],
                                                  p["cliente_id"], p["bandeira_id"], p["recebido"], p["troco"])).lastrowid
        if p["forma"] in A_PRAZO:
            gerar_parcelas(con, "receber", venda_id, p["cliente_id"], p["valor"], p["parcelas"], data, numero,
                           plano=p.get("plano"), juro=p.get("juro"))
            numero += len(p["plano"]) if p.get("plano") else p["parcelas"]
        bancario.lancar_sozinho(con, p["forma"], round(p["valor"] + p["taxa"], 2), data, venda_id)
        if p["forma"] in COM_TAXA:
            cartoes.gravar_dados(con, venda_id, p["cartao"], pagamento_id)
            cartoes.gerar(con, venda_id, p["forma"], round(p["valor"] + p["taxa"], 2), (p["cartao"] or {}).get("data") or data,
                          p["parcelas"] if p["forma"] == "credito" else 1, p["bandeira_id"], pagamento_id)
    if origem_id is not None and not mesmo_numero:
        con.execute("UPDATE vendas SET convertido_em = ? WHERE id = ?", (venda_id, origem_id))
    con.commit()
    return venda_id


def pagamentos_da_venda(con, venda_id: int) -> list[dict]:
    """Partes do pagamento (venda dividida) ou a forma única da venda, no mesmo formato."""
    partes = [dict(r) for r in con.execute(
        "SELECT p.id, p.forma, p.valor, p.taxa, p.parcelas, p.cliente_id, COALESCE(c.nome, '') cliente, p.bandeira_id, p.recebido, p.troco "
        "FROM pagamentos_venda p LEFT JOIN clientes c ON c.id = p.cliente_id WHERE p.venda_id = ? ORDER BY p.id", (venda_id,))]
    if not partes:
        v = con.execute("SELECT forma_pagamento, total, taxa, recebido, troco, cliente_id, bandeira_id FROM vendas WHERE id = ?", (venda_id,)).fetchone()
        if v is None or not v["forma_pagamento"]:
            return []
        n = con.execute("SELECT COUNT(*) FROM titulos WHERE tipo = 'receber' AND origem_id = ?", (venda_id,)).fetchone()[0]
        partes = [{"forma": v["forma_pagamento"], "valor": round(v["total"] - v["taxa"], 2), "taxa": v["taxa"],
                   "parcelas": n or 1, "cliente_id": v["cliente_id"], "cliente": "", "bandeira_id": v["bandeira_id"],
                   "recebido": v["recebido"], "troco": v["troco"]}]
    from opensac_core import cartoes
    do_cartao = cartoes.dados_da_venda(con, venda_id)
    bandeiras = {r["id"]: r["nome"] for r in con.execute("SELECT id, nome FROM bandeiras_cartao")} if any(p["bandeira_id"] for p in partes) else {}
    for p in partes:
        dados = do_cartao.get(p.pop("id", None)) or {}
        p.update({k: dados.get(k) or "" for k in ("administradora", "comprovante", "autorizacao", "data_cartao")})
        p["bandeira"] = bandeiras.get(p["bandeira_id"], "")
        if p["forma"] == "credito" and dados.get("parcelas"):
            p["parcelas"] = dados["parcelas"]
        p["nome_forma"] = FORMAS_PAGAMENTO.get(p["forma"], p["forma"])
    return partes


def texto_pagamento(con, venda_id: int) -> str:
    """Uma linha para cupom e pedido: "PIX R$ 50,00 + Dinheiro R$ 20,00 + Crediário 3x R$ 30,00 (Maria)"."""
    v = con.execute("SELECT cliente_id FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    partes = []
    for p in pagamentos_da_venda(con, venda_id):
        valor = f"R$ {p['valor'] + p['taxa']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        vezes = f" {p['parcelas']}x" if p["parcelas"] > 1 else ""
        dono = f" ({p['cliente']})" if p["cliente"] and v and p["cliente_id"] != v["cliente_id"] else ""
        partes.append(f"{p['nome_forma']}{vezes} {valor}{dono}")
    return " + ".join(partes)


def descartar_orcamento(con, venda_id: int) -> None:
    """Apaga um orçamento ou venda não concluída (não mexeu em estoque nem em contas). Venda de verdade não se apaga."""
    v = con.execute("SELECT orcamento, convertido_em FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    if v is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    if not v["orcamento"]:
        raise ErroNegocio("só orçamento ou venda não concluída pode ser descartado; venda concluída se estorna")
    if v["convertido_em"]:
        raise ErroNegocio(f"o orçamento {venda_id} virou a venda {v['convertido_em']} e fica no histórico")
    con.execute("DELETE FROM itens_venda WHERE venda_id = ?", (venda_id,))
    con.execute("DELETE FROM vendas_importadas WHERE venda_id = ?", (venda_id,))  # descartou: o pedido pode ser importado de novo
    con.execute("DELETE FROM vendas WHERE id = ?", (venda_id,))
    con.commit()


def _preco_padrao(con, produto_id: int, prod, emb, tabela_id) -> float:
    """Preço do cadastro hoje: a tabela de preço manda; sem ela vale o da embalagem ou o vigente × fator."""
    from opensac_core.cadastros import preco_vigente
    fator = emb["fator"] if emb else 1.0
    if tabela_id:
        from opensac_core.tabelas_preco import preco_unitario
        return arredondar(preco_unitario(con, tabela_id, {**dict(prod), "id": produto_id}) * fator, 2)
    return emb["preco"] if emb and emb["preco"] > 0 else arredondar(preco_vigente(prod) * fator) if emb else preco_vigente(prod)  # em caixa: 2 casas, como a tela mostra


def _em_promocao(con, produto_id: int, prod, tabela_id) -> bool:
    from opensac_core.cadastros import preco_vigente
    from opensac_core.promocoes import coeficientes
    return bool(coeficientes(con, tabela_id, produto_id=produto_id)) if tabela_id else preco_vigente(prod) < prod["preco"]


def precos_diferentes(con, itens, tabela_id=None) -> list[str]:
    """Descrição dos itens (produto, quantidade, preço ou None, desconto, embalagem…) com preço diferente do de tabela."""
    from opensac_core.embalagens import achar
    saida = []
    for i in itens:
        if i[2] is None:
            continue
        prod = con.execute("SELECT * FROM produtos WHERE id = ?", (i[0],)).fetchone()
        if prod and abs(_preco_padrao(con, i[0], prod, achar(con, i[0], i[4]), tabela_id) - i[2]) >= 0.005:
            saida.append(prod["descricao"])
    return saida


def precos_combinados(con, venda_id: int) -> set:
    """{(produto, embalagem, preço)} gravados num orçamento/venda: ao importar ou clonar, o preço combinado vale,
    como no original, mesmo para quem não pode alterar preço."""
    return {(l["produto_id"], l["embalagem"] or None, round(l["preco"], 4)) for l in con.execute(
        f"SELECT produto_id, embalagem, {preco_da_venda_sql('')} preco FROM itens_venda WHERE venda_id = ?", (venda_id,))}


def avisos_da_venda(con, cliente_id, produto_ids) -> list[str]:
    """Avisos que a tela mostra antes de vender: aviso do cliente e produtos com estoque no mínimo."""
    avisos = []
    if cliente_id is not None:
        c = con.execute("SELECT nome, aviso FROM clientes WHERE id = ?", (cliente_id,)).fetchone()
        if c and c["aviso"]:
            avisos.append(f"Aviso sobre {c['nome']}: {c['aviso']}")
    for pid in produto_ids:
        p = con.execute("SELECT descricao, estoque, estoque_minimo FROM produtos WHERE servico = 0 AND id = ?", (pid,)).fetchone()
        if p and p["estoque_minimo"] > 0 and p["estoque"] <= p["estoque_minimo"]:
            avisos.append(f"{p['descricao']}: estoque {num_txt(p['estoque'])} está no mínimo ({num_txt(p['estoque_minimo'])}) ou abaixo")
    return avisos


# ---------- Perdas, consumo interno e doações ----------

MOTIVOS_PERDA = ("DANIFICADO", "VENCIDO", "FURTADO", "PERDA DE PESO", "OUTRO")
TIPOS_BAIXA = {"perda": "Perda", "consumo": "Consumo interno", "doacao": "Doação"}


def registrar_baixa(con, tipo, itens, data=None, motivo=None, destinatario=None, observacoes=None, chave=None) -> int:
    """Tira produtos do estoque sem venda. itens: (produto_id, quantidade). Perda exige motivo; doação, destinatário."""
    if tipo not in TIPOS_BAIXA:
        raise ErroNegocio(f"tipo de baixa desconhecido: {tipo}")
    if chave:
        antiga = con.execute("SELECT id FROM baixas_estoque WHERE chave = ?", (chave,)).fetchone()
        if antiga:
            return antiga["id"]
    if not itens:
        raise ErroNegocio("informe ao menos um produto")
    from opensac_core import configuracao as _cfg
    observacoes = _cfg.conferir_texto(con, "baixa_obs", observacoes) or None
    motivo = (motivo or "").strip().upper() or None
    if tipo == "perda" and motivo not in MOTIVOS_PERDA:
        raise ErroNegocio("escolha o motivo da perda: " + ", ".join(MOTIVOS_PERDA))
    if tipo == "doacao" and not (destinatario or "").strip():
        raise ErroNegocio("informe quem recebe a doação")
    from opensac_core import configuracao
    try:
        data = date.fromisoformat(data).isoformat() if data else date.today().isoformat()
    except ValueError:
        raise ErroNegocio("data inválida (use AAAA-MM-DD)") from None
    sem_estoque = configuracao.obter(con, "venda_sem_estoque") == "1"  # mesma regra de estoque das vendas
    linhas, pedido = [], {}
    for produto_id, quantidade in itens:
        if quantidade <= 0:
            raise ErroNegocio("quantidade deve ser positiva")
        prod = con.execute("SELECT codigo, descricao, estoque, servico, custo, preco FROM produtos WHERE id = ?", (produto_id,)).fetchone()
        if prod is None:
            raise ErroNegocio(f"produto {produto_id} não existe")
        conferir_limites(f"'{prod['descricao']}'", quantidade)
        pedido[produto_id] = round(pedido.get(produto_id, 0) + quantidade, 6)
        if prod["estoque"] + 1e-9 < pedido[produto_id] and not sem_estoque and not prod["servico"]:
            raise ErroNegocio(_falta_estoque(con, produto_id, prod, pedido[produto_id]))
        linhas.append((produto_id, quantidade, prod["custo"], prod["preco"]))
    cur = con.execute("INSERT INTO baixas_estoque (tipo, data, motivo, destinatario, observacoes, chave) VALUES (?, ?, ?, ?, ?, ?)",
                      (tipo, data, motivo, (destinatario or "").strip() or None,
                       observacoes or None, chave or None))
    for produto_id, quantidade, custo, preco in linhas:
        con.execute("INSERT INTO itens_baixa (baixa_id, produto_id, quantidade, custo_unitario, preco_unitario) VALUES (?, ?, ?, ?, ?)",
                    (cur.lastrowid, produto_id, quantidade, custo, preco))
        con.execute("UPDATE produtos SET estoque = ROUND(estoque - ?, 6) WHERE id = ?", (quantidade, produto_id))
    con.commit()
    return cur.lastrowid


def estornar_baixa(con, baixa_id: int) -> None:
    b = con.execute("SELECT estornada FROM baixas_estoque WHERE id = ?", (baixa_id,)).fetchone()
    if b is None:
        raise ErroNegocio(f"o registro {baixa_id} não existe")
    if b["estornada"]:
        raise ErroNegocio(f"o registro {baixa_id} já foi estornado")
    for it in con.execute("SELECT produto_id, quantidade FROM itens_baixa WHERE baixa_id = ?", (baixa_id,)).fetchall():
        con.execute("UPDATE produtos SET estoque = ROUND(estoque + ?, 6) WHERE id = ?", (it["quantidade"], it["produto_id"]))
    con.execute("UPDATE baixas_estoque SET estornada = 1 WHERE id = ?", (baixa_id,))
    con.commit()


def _parecido(texto: str) -> str:
    """Pedaço de texto para o LIKE; % e _ digitados valem como letras (usar com ESCAPE '\\')."""
    return "%" + texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def filtro_de_movimento(campo: str, texto: str, de: str, ate: str, *, tabela: str, itens: str, ligacao: str, pessoa: str = "", vendedor: str = "",
                        formas: str = "") -> tuple[list[str], list]:
    """Partes do WHERE para os “Filtrar por…” das listas (número ou pessoa, vendedor, produto, forma de pagamento e período).
    `tabela`: apelido na consulta; `itens`/`ligacao`: tabela dos itens e a coluna dela que aponta para cá."""
    onde, args, texto = [], [], (texto or "").strip()
    if texto and campo == "produto":
        onde.append(f"{tabela}.id IN (SELECT {ligacao} FROM {itens} WHERE produto_id IN "
                    "(SELECT id FROM produtos WHERE codigo = ? OR codigo_barras = ? OR descricao LIKE ? ESCAPE '\\'))")
        args += [texto, texto, _parecido(texto)]
    elif texto and campo == "vendedor" and vendedor:
        onde.append(f"{vendedor} LIKE ? ESCAPE '\\'"); args.append(_parecido(texto))
    elif texto and campo == "forma" and formas:
        nomes = [k for k, r in FORMAS_PAGAMENTO.items() if texto.casefold() in r.casefold() or texto.casefold() == k]
        onde.append(formas.replace("{}", ", ".join("?" * len(nomes)) or "NULL")); args += nomes * formas.count("{}")
    elif campo not in ("", "produto", "vendedor", "forma"):
        raise ErroNegocio(f"filtro desconhecido: {campo}")
    elif texto.isdigit():
        numeros = [int(texto)] + ([ESPERANDO + int(texto), ORCAMENTO_DE_LA + int(texto)] if tabela == "v" and int(texto) < ESPERANDO else [])
        onde.append(f"{tabela}.id IN ({', '.join('?' * len(numeros))})"); args += numeros
    elif texto and pessoa:
        onde.append(pessoa); args += [_parecido(texto)] * pessoa.count("?")
    for valor, sinal in ((de, ">="), (ate, "<=")):
        if valor:
            onde.append(f"{tabela}.data {sinal} ?"); args.append(valor)
    return onde, args


def listar_baixas(con, tipo=None, limite=None, texto: str = "", campo: str = "", de: str = "", ate: str = "") -> list[dict]:
    if limite is None:  # todos, como no original (ou o limite ligado em Configurações > Relatórios)
        from opensac_core.relatorios_gerais import limite_linhas
        limite = limite_linhas(con)
    onde, args = filtro_de_movimento(campo, texto, de, ate, tabela="b", itens="itens_baixa", ligacao="baixa_id",
                                     pessoa="(COALESCE(b.destinatario, '') || ' ' || COALESCE(b.motivo, '') || ' ' || COALESCE(b.observacoes, '')) LIKE ? ESCAPE '\\'")
    linhas = con.execute(
        "SELECT b.id, b.tipo, b.data, b.motivo, b.destinatario, b.estornada, "
        f"COALESCE(SUM({arred_sql('i.quantidade * i.custo_unitario')}), 0) total_custo, COALESCE(SUM({arred_sql('i.quantidade * i.preco_unitario')}), 0) total_venda "
        "FROM baixas_estoque b LEFT JOIN itens_baixa i ON i.baixa_id = b.id "
        f"WHERE {' AND '.join(['(? IS NULL OR b.tipo = ?)', *onde])} GROUP BY b.id ORDER BY b.id DESC LIMIT ?", (tipo, tipo, *args, limite)).fetchall()
    return [dict(l) | {"situacao": "estornada" if l["estornada"] else "registrada"} for l in linhas]


def situacao_venda(venda) -> str:
    if venda["estornada"]:
        return "estornada"
    if venda["orcamento"]:
        return "convertido" if venda["convertido_em"] else "não concluída" if venda["pendente"] else "orçamento"
    return "concluída"


def listar_vendas(con, limite: int = 200, texto: str = "", de: str = "", ate: str = "", abertas: bool = False,
                  so: tuple[str, list] = ("", []), campo: str = "") -> list[dict]:
    """Vendas mais recentes primeiro. Filtros (Localizar): número ou nome do cliente (ou `campo`: vendedor, produto, forma) e período.
    `so`: o que este usuário pode ver (vinculos_vendedor.filtro_vendas)."""
    filtros, args = ([so[0]], list(so[1])) if so[0] else ([], [])
    if abertas:  # orçamentos e vendas não concluídas que ainda podem virar venda
        filtros.append("v.orcamento = 1 AND v.convertido_em IS NULL AND v.estornada = 0")
    onde, mais = filtro_de_movimento(campo, texto, de, ate, tabela="v", itens="itens_venda", ligacao="venda_id", vendedor="vd.nome",
                                     pessoa="(c.nome LIKE ? ESCAPE '\\' OR c.nome_usual LIKE ? ESCAPE '\\' "
                                            "OR v.id IN (SELECT venda_id FROM valores_extras WHERE venda_id IS NOT NULL AND valor LIKE ? ESCAPE '\\'))",
                                     formas="(v.forma_pagamento IN ({}) OR v.id IN (SELECT venda_id FROM pagamentos_venda WHERE forma IN ({})))")
    filtros += onde
    args += mais
    sql = (
        "SELECT v.id, v.data, v.hora, v.total, v.orcamento, v.estornada, v.convertido_em, v.pendente, v.forma_pagamento, COALESCE(c.nome, '') cliente, "
        "COALESCE(vd.nome, '') vendedor, COALESCE(c.localidade, '') localidade, "
        "(SELECT COALESCE(SUM(d.valor), 0) FROM devolucoes d WHERE d.venda_id = v.id AND d.estornada = 0) devolvido "
        "FROM vendas v LEFT JOIN clientes c ON c.id = v.cliente_id LEFT JOIN vendedores vd ON vd.id = v.vendedor_id "
        "{} ORDER BY v.id DESC LIMIT ?")

    def buscar(*faixa: str) -> list:
        partes = [*filtros, *faixa]
        return con.execute(sql.format(("WHERE " + " AND ".join(partes)) if partes else ""), (*args, limite)).fetchall()
    if (con.execute("SELECT MAX(id) FROM vendas").fetchone()[0] or 0) <= ESPERANDO:
        linhas = buscar()
    else:  # mão dupla: os orçamentos e as vendas esperando têm outra faixa de números; entram na lista pela data
        linhas = list(heapq.merge(buscar(f"v.id <= {ESPERANDO}"), buscar(f"v.id > {ESPERANDO} AND v.id <= {ORCAMENTO_DE_LA}"),
                                  buscar(f"v.id > {ORCAMENTO_DE_LA}"), key=lambda l: (l["data"], l["hora"] or ""), reverse=True))[:limite]
    return [{"id": l["id"], "numero": numero_visivel(l["id"]), "data": l["data"], "hora": l["hora"] or "", "total": l["total"], "cliente": l["cliente"], "vendedor": l["vendedor"],
             "localidade": l["localidade"], "forma": FORMAS_PAGAMENTO.get(l["forma_pagamento"] or "", ""),
             "situacao": situacao_venda(l), "devolvido": l["devolvido"]} for l in linhas]


_CAMPOS_CLIENTE = ("nome", "nome_usual", "documento", "telefone", "celular", "logradouro", "numero", "complemento",
                   "bairro", "localidade", "uf", "pais")


def contar_vendas(con, so: tuple[str, list] = ("", [])) -> dict:
    """Quantas vendas há em cada situação (uma consulta só, usa a tabela inteira)."""
    r = con.execute("SELECT COUNT(*) total, COALESCE(SUM(estornada), 0) estornadas, "
                    "COALESCE(SUM(orcamento = 1 AND pendente = 0 AND estornada = 0), 0) orcamentos, "
                    "COALESCE(SUM(orcamento = 1 AND pendente = 1 AND estornada = 0), 0) guardadas, "
                    "COALESCE(SUM(orcamento = 0 AND estornada = 0), 0) concluidas FROM vendas v" + (f" WHERE {so[0]}" if so[0] else ""), so[1]).fetchone()
    return dict(r)


def obter_venda(con, venda_id: int) -> dict:
    """Venda completa para a tela: cabeçalho, dados do cliente, itens, totais e parcelas."""
    v = con.execute("SELECT v.*, COALESCE(vd.nome, '') vendedor FROM vendas v "
                    "LEFT JOIN vendedores vd ON vd.id = v.vendedor_id WHERE v.id = ?", (venda_id,)).fetchone()
    if v is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    venda = {k: v[k] for k in ("id", "data", "total", "cliente_id", "vendedor_id", "vendedor", "observacoes",
                               "recebido", "troco", "desconto", "taxa", "convertido_em", "pendente", "tabela_preco_id",
                               "frete", "seguro", "despesas")}
    venda["numero"] = numero_visivel(venda_id)
    venda["forma"] = FORMAS_PAGAMENTO.get(v["forma_pagamento"] or "", "")
    venda["situacao"] = situacao_venda(v)
    venda["pagamentos"] = pagamentos_da_venda(con, venda_id) if not v["orcamento"] else []
    if v["forma_pagamento"] == "varias":
        venda["forma"] = " + ".join(f"{p['nome_forma']} {p['valor'] + p['taxa']:.2f}".replace(".", ",") for p in venda["pagamentos"])
    cliente = con.execute("SELECT * FROM clientes WHERE id = ?", (v["cliente_id"],)).fetchone() if v["cliente_id"] else None
    venda["cliente"] = {k: cliente[k] for k in _CAMPOS_CLIENTE} if cliente else None
    venda["itens"] = [dict(l) for l in con.execute(
        "SELECT i.produto_id, p.codigo, p.descricao, COALESCE(i.embalagem, p.unidade) unidade, "
        f"i.quantidade / i.fator quantidade, {preco_da_venda_sql()} preco, i.desconto, "
        f"ROUND({BRUTO_ITEM_VENDA} - i.desconto, 2) total, i.embalagem, i.fator, i.quantidade unidades "
        "FROM itens_venda i JOIN produtos p ON p.id = i.produto_id WHERE i.venda_id = ? ORDER BY i.id", (venda_id,))]
    venda["parcelas"] = [dict(l) for l in con.execute(
        "SELECT parcela, valor, vencimento, pago, quitado FROM titulos WHERE tipo = 'receber' AND origem_id = ? "
        "ORDER BY parcela", (venda_id,))]
    venda["devolvido"] = con.execute("SELECT COALESCE(SUM(valor), 0) FROM devolucoes WHERE venda_id = ? AND estornada = 0",
                                     (venda_id,)).fetchone()[0]
    from opensac_core import devolucoes
    feitas = devolucoes.da_venda(con, venda_id)
    if feitas:  # com as estornadas também, para o histórico
        venda["devolucoes"] = feitas
    if venda["devolvido"]:
        voltou = devolucoes.quantidades_devolvidas(con, venda_id)
        for item in venda["itens"]:  # em unidades: reparte o devolvido pelas linhas do mesmo produto, na ordem
            q = min(voltou.get(item["produto_id"], 0), item["unidades"])
            item["devolvida"] = round(q / (item["fator"] or 1), 4)
            voltou[item["produto_id"]] = voltou.get(item["produto_id"], 0) - q
    return venda


def navegar_venda(con, atual: int | None, direcao: str, so: tuple[str, list] = ("", [])) -> int | None:
    """Id da primeira, anterior, próxima ou última venda (None quando não há)."""
    consultas = {"primeira": ("SELECT MIN(v.id) FROM vendas v WHERE 1 = 1", ()), "ultima": ("SELECT MAX(v.id) FROM vendas v WHERE 1 = 1", ()),
                 "anterior": ("SELECT MAX(v.id) FROM vendas v WHERE v.id < ?", (atual or 2**62,)),
                 "proxima": ("SELECT MIN(v.id) FROM vendas v WHERE v.id > ?", (atual or 0,))}
    if direcao not in consultas:
        raise ErroNegocio(f"direção inválida: {direcao}")
    sql, args = consultas[direcao]
    # mão dupla: os orçamentos têm outra faixa de números; quem está nas vendas anda nas vendas, quem está neles anda neles
    if direcao in ("ultima", "anterior", "proxima"):
        nos_orcamentos = (atual or 0) > ORCAMENTO_DE_LA
        sql += f" AND v.id {'>' if nos_orcamentos else '<='} {ORCAMENTO_DE_LA}"
    return con.execute(sql + (f" AND {so[0]}" if so[0] else ""), (*args, *so[1])).fetchone()[0]


def gravar_observacoes_nas_contas(con, venda_id: int) -> int:
    """Copia as observações da venda para as parcelas a receber dela que ainda não têm observação própria
    (Configurações locais > Vendas > Gravar observações em contas a receber, como no original). Devolve quantas mudaram."""
    from opensac_core import configuracao
    tamanho = configuracao.limite_texto(con, "conta_obs") or 1_000_000  # sem limite: o texto inteiro
    with con:
        return con.execute(f"UPDATE titulos SET observacao = (SELECT substr(trim(observacoes), 1, {int(tamanho)}) FROM vendas WHERE id = ?) "
                           "WHERE tipo = 'receber' AND origem_id = ? AND COALESCE(observacao, '') = '' "
                           "AND (SELECT COALESCE(observacoes, '') FROM vendas WHERE id = ? AND orcamento = 0) <> ''",
                           (venda_id, venda_id, venda_id)).rowcount


def _alterar_observacoes(con, tabela: str, limite: str, id_: int, observacoes: str | None, coluna: str = "observacoes") -> None:
    from opensac_core import configuracao
    texto = configuracao.conferir_texto(con, limite, observacoes)
    with con:
        if not con.execute(f"UPDATE {tabela} SET {coluna} = ? WHERE id = ?", (texto or None, id_)).rowcount:
            raise ErroNegocio(f"o registro {id_} não existe")


def alterar_observacoes_compra(con, compra_id: int, observacoes: str | None) -> None:
    """Compra já concluída: só a observação muda."""
    _alterar_observacoes(con, "compras", "compra_obs", compra_id, observacoes)


def alterar_observacoes_devolucao(con, devolucao_id: int, observacoes: str | None) -> None:
    """Devolução já feita: só o motivo (a observação dela) muda."""
    _alterar_observacoes(con, "devolucoes", "devolucao_obs", devolucao_id, observacoes, "motivo")


def alterar_observacoes_baixa(con, baixa_id: int, observacoes: str | None) -> None:
    """Perda, consumo ou doação já registrada: só a observação muda."""
    _alterar_observacoes(con, "baixas_estoque", "baixa_obs", baixa_id, observacoes)


def obter_baixa(con, baixa_id: int) -> dict:
    b = con.execute("SELECT id, tipo, data, motivo, destinatario, observacoes, estornada FROM baixas_estoque WHERE id = ?",
                    (baixa_id,)).fetchone()
    if b is None:
        raise ErroNegocio(f"o registro {baixa_id} não existe")
    itens = [dict(i) for i in con.execute(
        "SELECT p.codigo, p.descricao, p.unidade, i.quantidade, "
        f"{arred_sql('i.quantidade * i.custo_unitario')} total_custo, {arred_sql('i.quantidade * i.preco_unitario')} total_venda "
        "FROM itens_baixa i JOIN produtos p ON p.id = i.produto_id WHERE i.baixa_id = ? ORDER BY i.id", (baixa_id,))]
    return dict(b) | {"situacao": "estornada" if b["estornada"] else "registrada", "itens": itens}


def alterar_observacoes_venda(con, venda_id: int, observacoes: str | None) -> None:
    """Única coisa que se muda numa venda já concluída: o texto de observações (nada de itens, valores ou cliente)."""
    venda = con.execute("SELECT orcamento FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    if venda is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    from opensac_core import configuracao
    texto = configuracao.conferir_texto(con, "venda_obs", observacoes)
    with con:
        con.execute("UPDATE vendas SET observacoes = ? WHERE id = ?", (texto or None, venda_id))


def estornar_venda(con, venda_id: int) -> None:
    """Desfaz uma venda concluída: devolve o estoque e apaga as parcelas a receber.

    Recusa orçamento, venda já estornada e venda com dinheiro já recebido (estorne o pagamento antes).
    A venda não some: fica marcada como estornada, para o histórico.
    """
    venda = con.execute("SELECT * FROM vendas WHERE id = ?", (venda_id,)).fetchone()
    if venda is None:
        raise ErroNegocio(f"a venda {venda_id} não existe")
    if venda["estornada"]:
        raise ErroNegocio(f"a venda {venda_id} já foi estornada")
    if venda["orcamento"]:
        raise ErroNegocio("orçamento não foi concluído, então não há o que estornar")
    from opensac_core import configuracao
    if configuracao.obter(con, "venda_estornar_com_devolucao") != "1" and con.execute(
            "SELECT 1 FROM devolucoes WHERE venda_id = ? AND estornada = 0", (venda_id,)).fetchone():
        raise ErroNegocio("essa venda tem devolução: estorne a devolução antes (Vendas > Consultas > Devoluções desta venda)")
    if con.execute("SELECT 1 FROM devolucoes_abertas WHERE venda_id = ? AND concluida = 0", (venda_id,)).fetchone():
        raise ErroNegocio("essa venda tem devolução em aberto: conclua ou exclua a devolução antes (Devolução > Devoluções abertas)")
    recebido = con.execute("SELECT COALESCE(SUM(pago), 0) FROM titulos WHERE tipo = 'receber' AND origem_id = ?",
                           (venda_id,)).fetchone()[0]
    if recebido > 0:
        raise ErroNegocio(f"já foram recebidos {reais(recebido)} dessa venda: estorne os pagamentos antes")
    contas_da_venda = "titulo_id IN (SELECT id FROM titulos WHERE tipo = 'receber' AND origem_id = ?)"
    if con.execute(f"SELECT 1 FROM boletos WHERE cancelado = 0 AND {contas_da_venda}", (venda_id,)).fetchone():
        raise ErroNegocio("há boleto em aberto nas contas dessa venda: cancele o boleto antes de estornar")
    cheques_da_venda = f"(venda_id = ? OR {contas_da_venda})"
    if con.execute(f"SELECT 1 FROM cheques WHERE situacao <> 'carteira' AND {cheques_da_venda}", (venda_id, venda_id)).fetchone():
        raise ErroNegocio("um cheque recebido nessa venda já foi depositado, baixado ou devolvido: volte ele para a carteira antes")
    con.execute(f"DELETE FROM boletos WHERE {contas_da_venda}", (venda_id,))  # só sobraram os cancelados
    con.execute(f"DELETE FROM cheques WHERE {cheques_da_venda}", (venda_id, venda_id))  # na carteira: volta para o cliente
    from opensac_core.devolucoes import quantidades_devolvidas
    devolvidas = quantidades_devolvidas(con, venda_id)  # o que já voltou por devolução não volta de novo
    for item in con.execute("SELECT produto_id, quantidade FROM itens_venda WHERE venda_id = ?", (venda_id,)).fetchall():
        volta = item["quantidade"] - devolvidas.get(item["produto_id"], 0)
        devolvidas[item["produto_id"]] = max(0, devolvidas.get(item["produto_id"], 0) - item["quantidade"])
        if volta > 0:
            con.execute("UPDATE produtos SET estoque = ROUND(estoque + ?, 6) WHERE id = ?", (volta, item["produto_id"]))
    con.execute("DELETE FROM titulos WHERE tipo = 'receber' AND origem_id = ?", (venda_id,))
    con.execute("DELETE FROM recebiveis_cartao WHERE venda_id = ?", (venda_id,))
    con.execute("DELETE FROM movimentos_bancarios WHERE venda_id = ?", (venda_id,))  # o Pix/depósito desta venda sai do banco
    con.execute("UPDATE vendas SET estornada = 1 WHERE id = ?", (venda_id,))
    con.commit()


def ajustar_estoque(con, produto_id: int, novo_estoque: float, usuario: str = "", motivo: str = "") -> float:
    """Correção manual de estoque (compras e vendas já atualizam sozinhas). Devolve o estoque anterior."""
    prod = con.execute("SELECT estoque FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if prod is None:
        raise ErroNegocio(f"o produto {produto_id} não existe")
    if novo_estoque < 0:
        raise ErroNegocio("estoque não pode ser negativo")
    if novo_estoque:
        conferir_limites("estoque", novo_estoque)
    if con.execute("SELECT 1 FROM itens_inventario t JOIN inventarios i ON i.id = t.inventario_id "
                   "WHERE i.situacao = 'aberto' AND t.produto_id = ?", (produto_id,)).fetchone():
        raise ErroNegocio("este produto está num inventário não concluído: conte ele no inventário (ou conclua o inventário) "
                          "em vez de mudar o estoque aqui, senão a diferença entra duas vezes")  # como no original
    con.execute("UPDATE produtos SET estoque = ? WHERE id = ?", (novo_estoque, produto_id))
    from opensac_core.relatorios_produtos import registrar_ajuste
    registrar_ajuste(con, produto_id, prod["estoque"], novo_estoque, usuario, motivo)  # Consultas > Alteração manual
    con.commit()
    return prod["estoque"]


def zerar_estoque(con, grupo: str = "", fabricante: str = "", tudo: bool = False, usuario: str = "") -> int:
    """Zera o estoque dos produtos de um grupo e/ou fabricante (ou de todos, com `tudo`). Devolve quantos mudaram.
    Cada mudança fica na consulta Alteração manual de estoque. Produto em inventário aberto barra tudo."""
    onde, args = ["p.estoque <> 0"], []
    for campo, valor in (("grupo", grupo), ("fabricante", fabricante)):
        if (valor or "").strip():
            onde.append(f"p.{campo} = ? COLLATE NOCASE")
            args.append(valor.strip())
    if not args and not tudo:
        raise ErroNegocio("escolha um grupo ou um fabricante, ou marque todos os produtos")
    produtos = con.execute(f"SELECT p.id, p.estoque, p.descricao FROM produtos p WHERE {' AND '.join(onde)}", args).fetchall()
    contando = {r[0] for r in con.execute("SELECT t.produto_id FROM itens_inventario t JOIN inventarios i ON i.id = t.inventario_id "
                                          "WHERE i.situacao = 'aberto'")}
    preso = next((p for p in produtos if p["id"] in contando), None)
    if preso:
        raise ErroNegocio(f"{preso['descricao']} está num inventário não concluído: conclua ou cancele o inventário antes")
    from opensac_core.relatorios_produtos import registrar_ajuste
    for p in produtos:
        con.execute("UPDATE produtos SET estoque = 0 WHERE id = ?", (p["id"],))
        registrar_ajuste(con, p["id"], p["estoque"], 0, usuario, "zerar estoque")
    con.commit()
    return len(produtos)


def conferir_plano(plano, valor_total: float, data_inicial: str) -> list[tuple[str, float]]:
    """Parcelas montadas na janela de parcelamento: datas válidas, a partir da emissão, e a soma igual ao total."""
    if not isinstance(plano, list) or not 1 <= len(plano) <= 200:
        raise ErroNegocio("parcelamento: de 1 a 200 parcelas")
    saida = []
    for n, p in enumerate(plano, start=1):
        try:
            venc = date.fromisoformat(str(p["vencimento"])[:10])
            valor = round(float(p["valor"]), 2)
        except (KeyError, TypeError, ValueError):
            raise ErroNegocio(f"parcelamento: parcela {n} com data ou valor inválido") from None
        if valor <= 0:
            raise ErroNegocio(f"parcelamento: a parcela {n} precisa ter valor")
        if venc < date.fromisoformat(data_inicial):
            raise ErroNegocio(f"parcelamento: a parcela {n} vence antes da emissão")
        saida.append((venc.isoformat(), valor))
    soma = round(sum(v for _d, v in saida), 2)
    if abs(soma - round(valor_total, 2)) > 0.005:
        raise ErroNegocio(f"parcelamento: as parcelas somam {reais(soma)} e o total é {reais(valor_total)} (diferença precisa ser zero)")
    return saida


def gerar_parcelas(con, tipo, origem_id, parte_id, valor_total, parcelas, data_inicial, numero_inicial: int = 1,
                   plano=None, juro=None):
    """Divide o valor em parcelas mensais; o centavo que sobra vai na última. `numero_inicial`: o 2º crediário da
    mesma venda continua a numeração do 1º (os vencimentos contam do começo de novo). Com `plano` (janela de
    parcelamento, como no original) as datas e os valores vêm prontos."""
    from opensac_core import configuracao
    if juro in (None, ""):
        juro = float(configuracao.obter(con, "juros_padrao"))
    else:
        juro = float(juro)
        if not 0 <= juro <= 100:
            raise ErroNegocio("juro de mora entre 0 e 100% ao mês")
    if round(valor_total, 2) <= 0:  # cortesia: uma conta de R$ 0,00 nunca poderia ser recebida e ficaria atrasada para sempre
        return
    if plano:
        for n, (venc, valor) in enumerate(conferir_plano(plano, valor_total, data_inicial), start=1):
            con.execute(
                "INSERT INTO titulos (tipo, origem_id, parte, parcela, valor, vencimento, documento, emissao, juro_mensal) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tipo, origem_id, str(parte_id), n + numero_inicial - 1, valor, venc,
                 f"{origem_id}-{n + numero_inicial - 1}", data_inicial, juro))
        return
    if not 1 <= parcelas <= 200:
        raise ErroNegocio("parcelamento: de 1 a 200 parcelas")
    valores = dividir(valor_total, parcelas)
    if min(valores) <= 0:
        raise ErroNegocio(f"parcelas demais: {reais(valor_total)} não dá nem um centavo por parcela em {parcelas} vezes")
    inicio = date.fromisoformat(data_inicial)
    for n, (valor, venc) in enumerate(zip(valores, _vencimentos(con, inicio, parcelas), strict=True), start=1):
        con.execute(
            "INSERT INTO titulos (tipo, origem_id, parte, parcela, valor, vencimento, documento, emissao, juro_mensal) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (tipo, origem_id, str(parte_id), n + numero_inicial - 1, valor, venc.isoformat(),
             f"{origem_id}-{n + numero_inicial - 1}", data_inicial, juro),
        )


def _vencimentos(con, inicio: date, parcelas: int) -> list[date]:
    """Datas das parcelas sem plano escolhido na tela: por intervalo em dias corridos ou todo mês num dia fixo, como no
    original; a opção “mesmo dia do mês” troca 30 + 30 dias por parcelas mensais."""
    from opensac_core import configuracao
    prazo, passo, fixo = (int(configuracao.obter(con, f"crediario_{c}")) for c in ("prazo_inicial", "intervalo", "dia_fixo"))
    if fixo:
        base = inicio + timedelta(days=prazo)
        primeira = _somar_meses(base.replace(day=1), 0, fixo)
        pula = int(primeira < base)
        return [_somar_meses(base.replace(day=1), n + pula, fixo) for n in range(parcelas)]
    if (prazo, passo) == (30, 30) and configuracao.obter(con, "crediario_mesmo_dia") == "1":
        return [_somar_meses(inicio, n) for n in range(1, parcelas + 1)]
    return [inicio + timedelta(days=prazo + n * passo) for n in range(parcelas)]


def _somar_meses(d: date, meses: int, dia: int | None = None) -> date:
    ano = d.year + (d.month - 1 + meses) // 12
    mes = (d.month - 1 + meses) % 12 + 1
    import calendar
    dia = min(dia or d.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


# ---------- Compras ----------

def _item_compra(item) -> dict:
    """Aceita (produto_id, quantidade, preço[, embalagem]) ou um dicionário com conversao, desconto, ipi, st e icms."""
    if isinstance(item, dict):
        d = dict(item)
        d.setdefault("custo", d.get("preco"))
    else:
        d = {"produto_id": item[0], "quantidade": item[1], "custo": item[2], "embalagem": item[3] if len(item) > 3 else None}
    try:
        return {"produto_id": int(d["produto_id"]), "quantidade": float(d["quantidade"]), "preco": float(d["custo"] or 0),
                "embalagem": d.get("embalagem") or None, "conversao": float(d.get("conversao") or 0),
                "desconto": float(d.get("desconto") or 0), "ipi": float(d.get("ipi") or 0),
                "st": str(d.get("st") or "").strip()[:10] or None, "icms": float(d.get("icms") or 0)}
    except (KeyError, TypeError, ValueError):
        raise ErroNegocio("item da compra inválido") from None


def registrar_compra(con, fornecedor_id, itens, data=None, parcelas=1, documento=None, observacoes=None, chave=None,
                     data_emissao=None, frete=0, outros=0, concluir=True, pagamentos=None, caixa_id=None, usuario="",
                     compra_id=None) -> int:
    """Itens com quantidade e preço na unidade de compra (2 caixas a R$ 90). Conversão = quantas unidades do produto vêm
    em cada uma (a embalagem cadastrada ou o número digitado). O estoque entra na unidade do produto e o custo do
    cadastro passa a ser (total do item − desconto) ÷ quantidade convertida, ou a média com o que já havia (ver _entrar_no_estoque). Frete, outros valores e IPI somam no
    total da compra (e nas contas a pagar), mas não mexem no custo, como no original.

    concluir=False guarda a compra sem mexer em estoque nem em contas (compra não concluída); compra_id regrava uma
    compra não concluída. pagamentos: ver pagar_compra; sem eles, o total todo vira contas a pagar em `parcelas`."""
    if chave and compra_id is None:
        antiga = con.execute("SELECT id FROM compras WHERE chave = ?", (chave,)).fetchone()
        if antiga:
            return antiga["id"]
    if not itens:
        raise ErroNegocio("compra sem itens")
    from opensac_core import configuracao as _cfg
    observacoes = _cfg.conferir_texto(con, "compra_obs", observacoes) or None
    documento = _cfg.conferir_texto(con, "compra_nota", documento) or None  # Número nota: digitado, da nota do fornecedor
    if parcelas < 1:
        raise ErroNegocio("parcelas deve ser ao menos 1")
    frete, outros = round(float(frete or 0), 2), round(float(outros or 0), 2)
    if frete < 0 or outros < 0:
        raise ErroNegocio("frete e outros valores não podem ser negativos")
    if fornecedor_id is not None:
        f = con.execute("SELECT nome, ativo FROM fornecedores WHERE id = ?", (fornecedor_id,)).fetchone()
        if f is None:
            raise ErroNegocio(f"o fornecedor {fornecedor_id} não existe")
        if not f["ativo"]:
            raise ErroNegocio(f"o fornecedor {fornecedor_id} ({f['nome']}) está inativo")
    from opensac_core import configuracao
    from opensac_core.embalagens import achar
    data = data or date.today().isoformat()
    aceita_zero = configuracao.obter(con, "compra_preco_zerado") == "1"
    linhas, produtos, descontos, ipi = [], 0.0, 0.0, 0.0
    for bruto_item in itens:
        it = _item_compra(bruto_item)
        quantidade, preco = it["quantidade"], it["preco"]
        if quantidade <= 0 or preco < 0 or it["desconto"] < 0 or it["ipi"] < 0 or it["icms"] < 0:
            raise ErroNegocio("quantidade, preço, desconto, IPI ou ICMS inválido")
        prod = con.execute("SELECT descricao, ativo FROM produtos WHERE id = ?", (it["produto_id"],)).fetchone()
        if prod is None:
            raise ErroNegocio(f"produto {it['produto_id']} não existe")
        if not prod["ativo"]:
            raise ErroNegocio(f"o produto {it['produto_id']} ({prod['descricao']}) está inativo")
        if preco == 0 and not aceita_zero:
            raise ErroNegocio(f"{prod['descricao']}: preço zerado. Para brinde ou doação, ligue "
                              "“Permitir compra com preço zerado” em Configurações > Produtos")
        emb = achar(con, it["produto_id"], it["embalagem"])
        fator = emb["fator"] if emb else (it["conversao"] if it["conversao"] > 0 else 1.0)
        conferir_limites(f"'{prod['descricao']}'", quantidade * fator, preco, quantidade * preco)
        bruto = arredondar(quantidade * preco, 2)
        if it["desconto"] > bruto + 0.001:
            raise ErroNegocio(f"{prod['descricao']}: desconto maior que o total do item")
        liquido = round(bruto - it["desconto"], 2)
        unidades = round(quantidade * fator, 6)
        linhas.append((it, unidades, round(liquido / unidades, 6), emb["nome"] if emb else None, fator))
        produtos += bruto
        descontos += it["desconto"]
        ipi += it["ipi"]
    produtos, descontos, ipi = round(produtos, 2), round(descontos, 2), round(ipi, 2)
    from opensac_core import transporte_compra
    # frete pago à parte (tela Transporte): frete e outros valores ficam fora do total da compra, como no original
    no_total = 0.0 if transporte_compra.a_parte(con, compra_id) else frete + outros
    total = round(produtos - descontos + no_total + ipi, 2)
    cabecalho = (fornecedor_id, data, total, documento or None, observacoes or None, data_emissao or None, produtos, descontos,
                 frete, outros, ipi)
    if compra_id is not None:  # regrava uma compra guardada (não concluída)
        atual = con.execute("SELECT concluida, estornada FROM compras WHERE id = ?", (int(compra_id),)).fetchone()
        if atual is None or atual["concluida"] or atual["estornada"]:
            raise ErroNegocio(f"a compra {compra_id} não está em aberto para alterar")
        pago = _pago_da_compra(con, int(compra_id))
        if pago > total + 0.005:
            raise ErroNegocio(f"já foram pagos {reais(pago)} desta compra: o total não pode ficar menor que isso")
        transporte_compra.conferir_valor(con, int(compra_id), round(frete + outros, 2))
        con.execute("UPDATE compras SET fornecedor_id = ?, data = ?, total = ?, documento = ?, observacoes = ?, data_emissao = ?, "
                    "total_produtos = ?, desconto = ?, frete = ?, outros = ?, ipi = ? WHERE id = ?", (*cabecalho, int(compra_id)))
        con.execute("DELETE FROM itens_compra WHERE compra_id = ?", (int(compra_id),))
    else:
        compra_id = con.execute("INSERT INTO compras (fornecedor_id, data, total, documento, observacoes, data_emissao, total_produtos, "
                                "desconto, frete, outros, ipi, chave, concluida) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                                (*cabecalho, chave or None)).lastrowid
    for it, unidades, custo_un, embalagem, fator in linhas:
        con.execute("INSERT INTO itens_compra (compra_id, produto_id, quantidade, custo_unitario, embalagem, fator, preco, desconto, "
                    "ipi, st, icms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (compra_id, it["produto_id"], unidades, custo_un, embalagem, fator, it["preco"], round(it["desconto"], 2),
                     round(it["ipi"], 2), it["st"], it["icms"]))
    if concluir:
        if pagamentos is None:  # jeito antigo: o total todo em contas a pagar
            pagamentos = [{"forma": "crediario", "valor": total, "parcelas": parcelas}] if total > 0 else []
        try:
            _pagar(con, compra_id, pagamentos, caixa_id, usuario)
        except Exception:
            con.rollback()
            raise
    con.commit()
    return compra_id


FORMAS_COMPRA = {"dinheiro": "Dinheiro", "pix": "PIX", "debito": "Cartão de débito", "credito": "Cartão de crédito",
                 "cheque": "Cheque à vista", "cheque_pre": "Cheque pré-datado (contas a pagar)",
                 "crediario": "A prazo (contas a pagar)", "outros": "Outra forma"}


def _pago_da_compra(con, compra_id: int) -> float:
    return round(con.execute("SELECT COALESCE(SUM(valor), 0) FROM pagamentos_compra WHERE compra_id = ?", (compra_id,)).fetchone()[0], 2)


def _conferir_pagamentos(pagamentos, falta: float) -> tuple[list[dict], float, float]:
    """(pagamentos conferidos, soma, troco) para pagar o que falta de uma compra ou do transporte dela."""
    partes = []
    for p in pagamentos or []:
        forma = str(p.get("forma") or "")
        if forma not in FORMAS_COMPRA:
            raise ErroNegocio(f"forma de pagamento desconhecida: {forma}")
        valor = round(float(p.get("valor") or 0), 2)
        if valor <= 0:
            raise ErroNegocio("o valor de cada pagamento precisa ser maior que zero")
        partes.append({"forma": forma, "valor": valor, "parcelas": max(1, int(p.get("parcelas") or 1)),
                       "origem": str(p.get("origem") or "").strip()[:80]})
    soma = round(sum(p["valor"] for p in partes), 2)
    troco = round(max(0.0, soma - falta), 2)
    if troco > 0:  # só dinheiro dá troco
        dinheiro = next((p for p in partes if p["forma"] == "dinheiro" and p["valor"] >= troco), None)
        if dinheiro is None:
            raise ErroNegocio(f"o pagamento passa {reais(troco)} do que falta ({reais(falta)}); só em dinheiro há troco")
        dinheiro["troco"] = troco
    return partes, soma, troco


def _dinheiro_do_pagamento(con, p: dict, liquido: float, caixa_id, motivo: str, usuario: str, agora: str) -> int | None:
    """Pagamento em dinheiro: do caixa aberto vira sangria (devolve o número do caixa); de outro lugar, exige dizer de onde."""
    from opensac_core import caixa as cx
    if p["forma"] != "dinheiro":
        return None
    if p["origem"].lower() == "caixa":
        if not caixa_id:
            raise ErroNegocio("o caixa deste computador está fechado: abra o caixa ou diga de onde veio o dinheiro")
        cx._exigir_aberto(con, int(caixa_id))
        gaveta = cx.resumo(con, int(caixa_id))["esperado"]["dinheiro"]
        if liquido > gaveta + 0.005:
            raise ErroNegocio(f"não há {reais(liquido)} no caixa (esperado na gaveta: {reais(gaveta)})")
        con.execute("INSERT INTO caixa_movimentos (caixa_id, tipo, valor, motivo, usuario, quando) VALUES (?, 'sangria', ?, ?, ?, ?)",
                    (int(caixa_id), liquido, motivo, usuario or None, agora))
        p["origem"] = "caixa"
        return int(caixa_id)
    if not p["origem"]:
        raise ErroNegocio("diga de onde veio o dinheiro do pagamento (ou que saiu do caixa aberto)")
    return None


def _pagar(con, compra_id: int, pagamentos: list, caixa_id=None, usuario="") -> dict:
    """Grava os pagamentos (sem commit). A prazo vira contas a pagar; dinheiro do caixa vira sangria do caixa aberto;
    dinheiro de outro lugar precisa dizer de onde veio. Pagou tudo: conclui (estoque entra, custo atualiza).
    Faltou: a compra fica não concluída com o que já foi pago, como no original."""
    from datetime import datetime

    from opensac_core import bancario
    c = con.execute("SELECT * FROM compras WHERE id = ?", (compra_id,)).fetchone()
    if c is None or c["estornada"] or c["concluida"]:
        raise ErroNegocio(f"a compra {compra_id} não está em aberto")
    from opensac_core import transporte_compra
    transporte_compra.exigir_para_concluir_compra(con, compra_id, usuario)
    falta = round(c["total"] - _pago_da_compra(con, compra_id), 2)
    partes, soma, troco = _conferir_pagamentos(pagamentos, falta)
    agora = datetime.now().isoformat(timespec="seconds")
    numero = con.execute("SELECT COUNT(*) FROM titulos WHERE tipo = 'pagar' AND origem_id = ?", (compra_id,)).fetchone()[0] + 1
    for p in partes:
        liquido = round(p["valor"] - p.get("troco", 0), 2)
        id_caixa = _dinheiro_do_pagamento(con, p, liquido, caixa_id, f"Pagamento da compra {compra_id}", usuario, agora)
        if p["forma"] in A_PRAZO:
            gerar_parcelas(con, "pagar", compra_id, c["fornecedor_id"], liquido, p["parcelas"], c["data"], numero_inicial=numero)
            numero += p["parcelas"]
        con.execute("INSERT INTO pagamentos_compra (compra_id, forma, valor, parcelas, origem, caixa_id, troco, quando) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (compra_id, p["forma"], liquido, p["parcelas"], p["origem"] or None, id_caixa, p.get("troco", 0), agora))
        bancario.lancar_sozinho(con, p["forma"], liquido, agora, compra_id=compra_id, saida=True)
    resto = round(falta - (soma - troco), 2)
    if resto <= 0.005:
        _entrar_no_estoque(con, compra_id)
        con.execute("UPDATE compras SET concluida = 1 WHERE id = ?", (compra_id,))
    return {"concluida": resto <= 0.005, "resto": max(resto, 0.0), "troco": troco}


def _novo_preco_de_venda(con, produto, custo_novo: float) -> float:
    """Com "Atualizar o preço de venda" ligado, o preço acompanha o custo (mesma proporção), como no original."""
    from opensac_core import configuracao
    if produto["custo"] > 0 and custo_novo > 0 and configuracao.obter(con, "compra_atualizar_preco_venda") == "1":
        return arredondar(custo_novo * produto["preco"] / produto["custo"], int(configuracao.obter(con, "casas_preco")))
    return produto["preco"]


def _somas_da_compra(con, compra_id: int) -> list:
    return con.execute(f"SELECT i.produto_id, SUM(i.quantidade) quantidade, SUM({TOTAL_ITEM_COMPRA}) total, "
                       "p.descricao, p.estoque, p.servico, COALESCE(p.custo, 0) custo, p.preco FROM itens_compra i "
                       "JOIN produtos p ON p.id = i.produto_id WHERE i.compra_id = ? GROUP BY i.produto_id", (compra_id,)).fetchall()


def _entrar_no_estoque(con, compra_id: int) -> None:
    """Compra concluída: soma no estoque e acerta o custo. Custo médio (padrão do original) = (custo × estoque + total da
    compra) ÷ (estoque + quantidade); com estoque negativo, ou com a opção desligada, vale o custo desta compra."""
    from opensac_core import configuracao
    medio = configuracao.obter(con, "compra_custo_ultima") != "1"
    for p in _somas_da_compra(con, compra_id):
        if medio and p["estoque"] >= 0:
            custo = (p["custo"] * p["estoque"] + p["total"]) / (p["estoque"] + p["quantidade"])
        else:
            custo = p["total"] / p["quantidade"]
        custo = round(custo, 6)
        con.execute("UPDATE produtos SET estoque = ROUND(estoque + ?, 6), custo = ?, preco = ? WHERE id = ?",
                    (p["quantidade"], custo, _novo_preco_de_venda(con, p, custo), p["produto_id"]))


def _sair_do_estoque(con, compra_id: int) -> None:
    """Estorno da compra: tira do estoque e desfaz o custo. No custo médio, retira a parte desta compra da média; sem ele,
    volta o custo da compra concluída anterior. Recusa se a mercadoria já foi vendida (salvo venda sem estoque ligada)."""
    from opensac_core import configuracao
    medio = configuracao.obter(con, "compra_custo_ultima") != "1"
    negativo = configuracao.obter(con, "venda_sem_estoque") == "1"
    for p in _somas_da_compra(con, compra_id):
        if not negativo and not p["servico"] and p["estoque"] < p["quantidade"] - 1e-6:
            raise ErroNegocio(f"estoque insuficiente para estornar: {p['descricao']} tem {num_txt(p['estoque'])} e a compra trouxe "
                              f"{num_txt(p['quantidade'])}")
        custo = p["custo"]
        if medio:
            if p["estoque"] > p["quantidade"] + 1e-6:
                custo = max((custo * p["estoque"] - p["total"]) / (p["estoque"] - p["quantidade"]), 0.0)
        else:
            ultima = con.execute(
                f"SELECT SUM({TOTAL_ITEM_COMPRA}) / SUM(i.quantidade) FROM itens_compra i JOIN compras c ON c.id = i.compra_id "
                "WHERE i.produto_id = ? AND c.id <> ? AND c.concluida = 1 AND c.estornada = 0 "
                "GROUP BY c.id ORDER BY COALESCE(c.data_emissao, c.data) DESC, c.id DESC LIMIT 1", (p["produto_id"], compra_id)).fetchone()
            custo = ultima[0] if ultima and ultima[0] else custo
        custo = round(custo, 6)
        con.execute("UPDATE produtos SET estoque = ROUND(estoque - ?, 6), custo = ?, preco = ? WHERE id = ?",
                    (p["quantidade"], custo, _novo_preco_de_venda(con, p, custo), p["produto_id"]))


def pagar_compra(con, compra_id: int, pagamentos: list, caixa_id=None, usuario="") -> dict:
    """Conclui (F2) uma compra não concluída com as formas de pagamento: {forma, valor, parcelas, origem}."""
    try:
        r = _pagar(con, int(compra_id), pagamentos, caixa_id, usuario)
    except Exception:
        con.rollback()
        raise
    con.commit()
    return r


def _situacao_compra(c) -> str:
    return "estornada" if c["estornada"] else "concluída" if c["concluida"] else "não concluída"


def listar_compras(con, limite: int = 200, texto: str = "", so_abertas: bool = False, campo: str = "", de: str = "", ate: str = "") -> list[dict]:
    """Compras mais novas primeiro. `texto`: número, fornecedor ou nota (ou `campo`: produto, forma, nota)."""
    if campo == "nota":
        filtro, args = filtro_de_movimento("", "", de, ate, tabela="c", itens="itens_compra", ligacao="compra_id")
        if texto.strip():
            filtro.append("c.documento LIKE ? ESCAPE '\\'"); args.append(_parecido(texto.strip()))
    else:
        filtro, args = filtro_de_movimento(campo, texto, de, ate, tabela="c", itens="itens_compra", ligacao="compra_id",
                                           pessoa="(f.nome LIKE ? ESCAPE '\\' OR c.documento LIKE ? ESCAPE '\\')",
                                           formas="c.id IN (SELECT compra_id FROM pagamentos_compra WHERE forma IN ({}))")
    filtro.append("1=1")
    if so_abertas:
        filtro.append("c.concluida = 0 AND c.estornada = 0")
    return [{"id": l["id"], "data": l["data"], "total": l["total"], "fornecedor": l["fornecedor"], "documento": l["documento"] or "",
             "situacao": _situacao_compra(l)}
            for l in con.execute(
                "SELECT c.id, c.data, c.total, c.documento, c.estornada, c.concluida, COALESCE(f.nome, '') fornecedor FROM compras c "
                f"LEFT JOIN fornecedores f ON f.id = c.fornecedor_id WHERE {' AND '.join(filtro)} ORDER BY c.id DESC LIMIT ?",
                (*args, limite))]


def obter_compra(con, compra_id: int) -> dict:
    c = con.execute("SELECT c.*, COALESCE(f.nome, '') fornecedor FROM compras c "
                    "LEFT JOIN fornecedores f ON f.id = c.fornecedor_id WHERE c.id = ?", (compra_id,)).fetchone()
    if c is None:
        raise ErroNegocio(f"a compra {compra_id} não existe")
    compra = {k: c[k] for k in ("id", "data", "total", "fornecedor_id", "fornecedor", "documento", "observacoes", "data_emissao",
                                "desconto", "frete", "outros", "ipi", "concluida")}
    compra["total_produtos"] = c["total_produtos"] if c["total_produtos"] is not None else c["total"]
    compra["situacao"] = _situacao_compra(c)
    compra["itens"] = [dict(l) for l in con.execute(
        "SELECT i.produto_id, p.codigo, p.descricao, COALESCE(i.embalagem, p.unidade) unidade, i.quantidade / i.fator quantidade, "
        f"i.custo_unitario * i.fator custo, ROUND({TOTAL_ITEM_COMPRA}, 2) total, i.embalagem, i.fator, "
        "i.quantidade unidades, COALESCE(i.preco, i.custo_unitario * i.fator) preco, i.desconto, i.ipi, i.st, i.icms "
        "FROM itens_compra i JOIN produtos p ON p.id = i.produto_id WHERE i.compra_id = ? ORDER BY i.id", (compra_id,))]
    compra["parcelas"] = [dict(l) for l in con.execute(
        "SELECT parcela, valor, vencimento, pago, quitado FROM titulos WHERE tipo = 'pagar' AND origem_id = ? ORDER BY parcela",
        (compra_id,))]
    compra["pagamentos"] = [dict(l) for l in con.execute(
        "SELECT forma, valor, parcelas, origem, caixa_id, troco, quando FROM pagamentos_compra WHERE compra_id = ? ORDER BY id",
        (compra_id,))]
    compra["pago"] = round(sum(p["valor"] for p in compra["pagamentos"]), 2)
    from opensac_core import transporte_compra
    compra["transporte"] = transporte_compra.obter(con, compra_id)
    compra["resto"] = 0.0 if c["concluida"] else round(max(c["total"] - compra["pago"], 0), 2)
    return compra


def _devolver_ao_caixa(con, do_caixa, texto: str, caixa_id, usuario: str) -> list[str]:
    """Estorno: o dinheiro volta ao caixa de onde saiu ou, se ele já fechou, ao caixa aberto deste computador. Devolve os avisos."""
    from datetime import datetime

    from opensac_core import caixa as cx
    agora, avisos = datetime.now().isoformat(timespec="seconds"), []
    aberto_aqui = None
    if caixa_id not in (None, ""):
        aqui = cx.obter(con, int(caixa_id))
        aberto_aqui = None if aqui["fechado_em"] else aqui["id"]
    for m in do_caixa:
        valor, destino, motivo = round(m["valor"], 2), m["caixa_id"], texto
        if cx.obter(con, destino)["fechado_em"]:
            destino, motivo = aberto_aqui, f"{texto} (o dinheiro saiu do caixa nº {m['caixa_id']}, já fechado)"
        if destino is None:
            avisos.append(f"{reais(valor)} tinham saído do caixa nº {m['caixa_id']}, que já fechou, e não há caixa aberto neste "
                          "computador: esse dinheiro não voltou para nenhum caixa.")
            continue
        con.execute("INSERT INTO caixa_movimentos (caixa_id, tipo, valor, motivo, usuario, quando) VALUES (?, 'suprimento', ?, ?, ?, ?)",
                    (destino, valor, motivo, usuario or None, agora))
        if destino != m["caixa_id"]:
            avisos.append(f"{reais(valor)} voltaram para o caixa aberto deste computador (o caixa nº {m['caixa_id']} já fechou).")
    return avisos


def estornar_compra(con, compra_id: int, usuario: str = "", caixa_id=None, com_transporte: bool = False) -> list[str]:
    """Desfaz a compra: tira a mercadoria do estoque (se tinha entrado), apaga as contas a pagar e devolve ao caixa o
    dinheiro que saiu dele. Se aquele caixa já fechou, devolve ao caixa aberto deste computador (`caixa_id`); sem caixa
    aberto, estorna assim mesmo e avisa. Recusa só se uma conta a pagar já foi paga. Devolve os avisos."""

    c = con.execute("SELECT estornada, concluida FROM compras WHERE id = ?", (compra_id,)).fetchone()
    if c is None:
        raise ErroNegocio(f"a compra {compra_id} não existe")
    if c["estornada"]:
        raise ErroNegocio(f"a compra {compra_id} já foi estornada")
    pago = con.execute("SELECT COALESCE(SUM(pago), 0) FROM titulos WHERE tipo = 'pagar' AND origem_id = ?", (compra_id,)).fetchone()[0]
    if pago > 0:
        raise ErroNegocio(f"já foram pagos {reais(pago)} dessa compra: estorne os pagamentos antes")
    from opensac_core import transporte_compra
    try:
        avisos = transporte_compra.ao_estornar_compra(con, compra_id, com_transporte, usuario, caixa_id)
        if c["concluida"]:
            _sair_do_estoque(con, compra_id)
    except ErroNegocio:
        con.rollback()
        raise
    do_caixa = con.execute("SELECT caixa_id, SUM(valor) valor FROM pagamentos_compra WHERE compra_id = ? AND caixa_id IS NOT NULL "
                           "GROUP BY caixa_id", (compra_id,)).fetchall()
    avisos += _devolver_ao_caixa(con, do_caixa, f"Estorno da compra {compra_id}", caixa_id, usuario)
    con.execute("DELETE FROM titulos WHERE tipo = 'pagar' AND origem_id = ?", (compra_id,))
    con.execute("DELETE FROM movimentos_bancarios WHERE compra_id = ?", (compra_id,))
    con.execute("UPDATE compras SET estornada = 1 WHERE id = ?", (compra_id,))
    con.commit()
    return avisos


# ---------- Financeiro ----------

def receber(con, titulo_id: int, valor: float) -> float:
    """Registra pagamento (total ou parcial) de um título. Retorna o saldo restante."""
    row = con.execute("SELECT valor, pago, quitado FROM titulos WHERE id = ?", (titulo_id,)).fetchone()
    if row is None:
        raise ErroNegocio("título não existe")
    if row["quitado"]:
        raise ErroNegocio("título já quitado")
    if valor <= 0:
        raise ErroNegocio("valor do pagamento deve ser positivo")
    novo_pago = round(row["pago"] + valor, 2)
    if novo_pago > row["valor"] + 0.001:
        raise ErroNegocio("pagamento maior que o saldo")
    quitado = int(novo_pago >= row["valor"] - 0.001)
    if not quitado:  # como no original, a conta não fica paga pela metade: o resto vira outra conta, e o recebimento fica com a data dele
        from opensac_core import financeiro
        financeiro.receber_titulo(con, titulo_id, valor, restante="restante")
        return round(row["valor"] - novo_pago, 2)
    con.execute("UPDATE titulos SET pago = ?, quitado = 1, data_recebimento = COALESCE(data_recebimento, ?), total_recebido = ?, "
                "forma_recebimento = COALESCE(forma_recebimento, 'dinheiro') WHERE id = ?", (novo_pago, date.today().isoformat(), novo_pago, titulo_id))
    con.commit()
    return round(row["valor"] - novo_pago, 2)


def estornar_pagamento(con, titulo_id: int) -> None:
    from opensac_core import financeiro
    financeiro.estornar_recebimento(con, titulo_id)


def contas_em_aberto(con, tipo: str, limite: int | None = None):
    return con.execute(
        "SELECT * FROM titulos WHERE tipo = ? AND quitado = 0 ORDER BY vencimento" + (" LIMIT ?" if limite else ""),
        (tipo, limite) if limite else (tipo,)
    ).fetchall()


def carne(con, venda_id: int):
    """Lista as parcelas a receber de uma venda, para impressão de carnê."""
    return con.execute(
        "SELECT parcela, valor, vencimento FROM titulos WHERE tipo = 'receber' AND origem_id = ? ORDER BY parcela",
        (venda_id,),
    ).fetchall()
