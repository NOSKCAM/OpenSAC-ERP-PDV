"""Maquininha pela internet (TEF), como no original: o programa manda o valor e a maquininha já abre para o cliente passar o
cartão. Serviços aceitos lá e aqui: SmartTEF e TEFPos (pagos, contratados à parte). De fábrica fica desligado."""
import uuid
from datetime import datetime, timedelta

from opensac_core import configuracao, integracoes
from opensac_core.integracoes import ErroIntegracao
from opensac_core.servicos import ErroNegocio

INTEGRADORES = {"": "Nenhum (desligado)", "smarttef": "SmartTEF", "tefpos": "TEFPos"}
FORMAS = ("debito", "credito", "pix")
ANDAMENTO = ("enviando", "aguardando", "estornando", "incerto")  # ainda pode mudar do outro lado


class _SmartTef:
    BASE = "https://api.smarttef.mobi"
    CHAVES = (("bearer_token", "Token de acesso (Bearer)"), ("ocp_token", "Chave de assinatura (Ocp-Apim)"))
    SITUACOES = {"PDT": "aguardando", "PROC_PAG": "aguardando", "CNC": "aprovado", "REJ_PAG": "negado", "CAN_ERP": "cancelado",
                 "SOL_EST": "estornando", "PROC_EST": "estornando", "EST": "estornado", "REJ_EST": "aprovado"}

    def __init__(self, s: dict):
        self.cab = {"Authorization": f"Bearer {s.get('bearer_token', '')}", "Ocp-Apim-Subscription-Key": s.get("ocp_token", "")}

    def _ir(self, caminho: str, corpo: dict | None = None):
        r = integracoes.chamar("GET" if corpo is None else "POST", self.BASE + caminho, corpo, self.cab, quem="o SmartTEF")
        return r["data"] if isinstance(r, dict) and isinstance(r.get("data"), (list, dict)) else r

    def _um(self, r) -> dict:
        if isinstance(r, list):
            if len(r) != 1:
                raise ErroIntegracao(f"o SmartTEF devolveu {len(r)} registros quando se esperava 1", incerto=True)
            r = r[0]
        cod = r.get("payment_status")
        if cod not in self.SITUACOES:
            raise ErroIntegracao(f"o SmartTEF devolveu uma situação desconhecida: {cod}", incerto=True)
        motivo = r.get("reason")
        return {"externo_id": str(r.get("payment_identifier") or ""), "situacao": self.SITUACOES[cod],
                "motivo": (motivo.get("msg") if isinstance(motivo, dict) else motivo) or "", "nsu": r.get("nsu_host") or r.get("nsu_sitef"),
                "autorizacao": r.get("autorization_code"), "adquirente": r.get("acquirer"), "bandeira": r.get("card_brand")}

    def cobrar(self, p: dict) -> dict:
        corpo = {"value": p["valor"], "charge_id": p["referencia"], "order_type": "CRD_UNICO", "serial_pos": p["serial"], "has_details": False,
                 "payment_type": {"debito": "DEBIT", "credito": "CREDIT", "pix": "PIX"}[p["forma"]]}
        if p["parcelas"] > 1:
            corpo |= {"installments": p["parcelas"], "fee_type": "F_CLIENT" if p["juros_cliente"] else "F_STORE"}
        extras = {k: v for k, v in (("CPF", p.get("cpf")), ("Nome", p.get("nome"))) if v}
        return self._um(self._ir("/commands/order/create", corpo | ({"extras": extras} if extras else {})))

    def consultar(self, externo_id: str) -> dict:
        return self._um(self._ir("/pooling/order/get", {"payment_identifier": externo_id}))

    def cancelar(self, externo_id: str) -> None:
        self._ir("/commands/order/status/cancelar", {"payment_identifier": externo_id})

    def estornar(self, externo_id: str) -> None:
        self._ir("/commands/order/status/estornar", {"payment_identifier": externo_id})

    def terminais(self) -> list[dict]:
        r = self._ir("/manager/terminals/get")
        return [{"serial": str(t["serial_pos"]), "nome": t.get("nickname") or str(t["serial_pos"]), "ativo": t.get("active") is not False}
                for t in (r if isinstance(r, list) else [r]) if t.get("serial_pos")]


class _TefPos:
    BASE = "https://api.tefpos.com.br/v1"
    CHAVES = (("company_token", "Token da empresa"), ("company_document", "CNPJ da empresa"))
    SITUACOES = {"pending": "aguardando", "processing": "aguardando", "completed": "aprovado", "cancelled_by_pos": "cancelado",
                 "cancelled_by_erp": "cancelado", "cancelled_by_panel": "cancelado", "refund": "estornando", "refunded": "estornado",
                 "rejected": "negado"}

    def __init__(self, s: dict):
        self.cab = {"Authorization": f"Bearer {s.get('company_token', '')}",
                    "company_document": "".join(c for c in s.get("company_document", "") if c.isalnum())}

    def _ir(self, metodo: str, caminho: str, corpo: dict | None = None):
        r = integracoes.chamar(metodo, self.BASE + caminho, corpo, self.cab, quem="o TEFPos")
        return r["data"] if isinstance(r, dict) and isinstance(r.get("data"), (list, dict)) else r

    def _um(self, r) -> dict:
        if isinstance(r, list):
            if len(r) != 1:
                raise ErroIntegracao(f"o TEFPos devolveu {len(r)} registros quando se esperava 1", incerto=True)
            r = r[0]
        cod = str(r.get("status") or "").lower()
        if cod not in self.SITUACOES:
            raise ErroIntegracao(f"o TEFPos devolveu uma situação desconhecida: {cod}", incerto=True)
        return {"externo_id": str(r.get("id") or ""), "situacao": self.SITUACOES[cod], "motivo": r.get("rejection_reason") or "",
                "nsu": r.get("nsu_host"), "autorizacao": r.get("authorization_code"), "adquirente": r.get("acquirer"),
                "bandeira": r.get("card_brand")}

    def cobrar(self, p: dict) -> dict:
        corpo = {"operation_type": "payment", "value": p["valor"], "external_id": p["referencia"], "terminal_serial": p["serial"],
                 "payment_type": {"debito": "debit", "credito": "credit", "pix": "pix"}[p["forma"]]}
        if p["parcelas"] > 1:
            corpo |= {"installments": p["parcelas"], "interest_type": "client" if p["juros_cliente"] else "store"}
        return self._um(self._ir("POST", "/operations", corpo))

    def consultar(self, externo_id: str) -> dict:
        return self._um(self._ir("GET", f"/operations/{externo_id}"))

    def cancelar(self, externo_id: str) -> None:  # cancelar e estornar são o mesmo pedido lá
        self._ir("POST", "/operations", {"operation_type": "cancel", "payment_operation_id": externo_id})

    estornar = cancelar

    def terminais(self) -> list[dict]:
        r = self._ir("GET", "/terminals")
        return [{"serial": str(s), "nome": t.get("nickname") or t.get("name") or str(s), "ativo": t.get("active") is not False}
                for t in (r if isinstance(r, list) else [r]) if (s := t.get("terminal_serial") or t.get("serial_pos") or t.get("serial"))]


_CLASSES = {"smarttef": _SmartTef, "tefpos": _TefPos}


def _servico(nome: str):
    s = integracoes.segredos(f"tef-{nome}")
    faltam = [rotulo for chave, rotulo in _CLASSES[nome].CHAVES if not s.get(chave)]
    if faltam:
        raise ErroNegocio("falta preencher em Maquininha: " + ", ".join(faltam))
    return _CLASSES[nome](s)


def situacao(con) -> dict:
    """Para as telas. Nunca devolve as chaves: só diz quais estão preenchidas."""
    nome = configuracao.obter(con, "tef_integrador")
    return {"integrador": nome if nome in _CLASSES else "", "integradores": INTEGRADORES,
            "chaves": {k: [{"campo": c, "rotulo": r, "preenchida": c in integracoes.preenchidas(f"tef-{k}")} for c, r in v.CHAVES]
                       for k, v in _CLASSES.items()},
            "terminais": listar_terminais(con)}


def configurar(con, integrador: str, chaves: dict | None = None) -> dict:
    if integrador not in INTEGRADORES:
        raise ErroNegocio("serviço de maquininha desconhecido")
    if integrador:
        validas = {c for c, _r in _CLASSES[integrador].CHAVES}
        integracoes.guardar_segredos(f"tef-{integrador}", {k: v for k, v in (chaves or {}).items() if k in validas})
        _servico(integrador)  # recusa ligar com chave faltando
    configuracao.definir(con, "tef_integrador", integrador)
    return situacao(con)


# ---------- terminais ----------
def listar_terminais(con, so_ativos: bool = False) -> list[dict]:
    return [dict(t) for t in con.execute("SELECT * FROM terminais_pos" + (" WHERE ativo = 1" if so_ativos else "") + " ORDER BY nome, id")]


def salvar_terminal(con, nome: str, serial: str, ativo: bool = True, terminal_id: int | None = None) -> int:
    nome, serial = str(nome or "").strip(), str(serial or "").strip()
    if not nome or not serial:
        raise ErroNegocio("informe o nome e o número de série da maquininha")
    if con.execute("SELECT 1 FROM terminais_pos WHERE serial = ? AND id <> ?", (serial, terminal_id or 0)).fetchone():
        raise ErroNegocio("já existe maquininha com esse número de série")
    if terminal_id:
        con.execute("UPDATE terminais_pos SET nome = ?, serial = ?, ativo = ? WHERE id = ?", (nome[:60], serial[:60], int(ativo), terminal_id))
    else:
        terminal_id = con.execute("INSERT INTO terminais_pos (nome, serial, ativo) VALUES (?, ?, ?)",
                                  (nome[:60], serial[:60], int(ativo))).lastrowid
    con.commit()
    return terminal_id


def buscar_terminais(con) -> list[dict]:
    """Traz do serviço as maquininhas da loja. O nome que já foi dado aqui não é trocado."""
    nome = configuracao.obter(con, "tef_integrador")
    if nome not in _CLASSES:
        raise ErroNegocio("a maquininha pela internet está desligada")
    for t in _servico(nome).terminais():
        con.execute("INSERT INTO terminais_pos (nome, serial, ativo) VALUES (?, ?, ?) ON CONFLICT(serial) DO UPDATE SET ativo = excluded.ativo",
                    (t["nome"][:60], t["serial"][:60], int(t["ativo"])))
    con.commit()
    return listar_terminais(con)


# ---------- pagamentos ----------
def obter(con, pagamento_id: int) -> dict:
    l = con.execute("SELECT p.*, COALESCE(t.nome, '') terminal, COALESCE(t.serial, '') serial FROM pagamentos_tef p "
                    "LEFT JOIN terminais_pos t ON t.id = p.terminal_id WHERE p.id = ?", (pagamento_id,)).fetchone()
    if l is None:
        raise ErroNegocio("pagamento da maquininha não encontrado")
    return dict(l)


def _gravar(con, pagamento_id: int, r: dict) -> dict:
    con.execute("UPDATE pagamentos_tef SET externo_id = COALESCE(NULLIF(?, ''), externo_id), situacao = ?, motivo = ?, "
                "nsu = COALESCE(?, nsu), autorizacao = COALESCE(?, autorizacao), adquirente = COALESCE(?, adquirente), "
                "bandeira = COALESCE(?, bandeira), estornado_em = CASE WHEN ? = 'estornado' THEN COALESCE(estornado_em, ?) ELSE estornado_em END "
                "WHERE id = ?",
                (r["externo_id"], r["situacao"], str(r["motivo"] or "")[:300], r["nsu"], r["autorizacao"], r["adquirente"], r["bandeira"],
                 r["situacao"], datetime.now().isoformat(sep=" ", timespec="seconds"), pagamento_id))
    con.commit()
    return obter(con, pagamento_id)


def cobrar(con, forma: str, valor: float, parcelas: int = 1, terminal_id: int | None = None, juros_cliente: bool = False,
           cliente_id: int | None = None, usuario: str = "") -> dict:
    """Manda o valor para a maquininha. Volta na hora; a tela fica perguntando (`consultar`) até aprovar ou negar."""
    nome = configuracao.obter(con, "tef_integrador")
    if nome not in _CLASSES:
        raise ErroNegocio("a maquininha pela internet está desligada")
    if forma not in FORMAS:
        raise ErroNegocio("a maquininha aceita crédito, débito e Pix")
    if valor < 1 or round(valor, 2) != valor:
        raise ErroNegocio("a maquininha aceita a partir de R$ 1,00, com no máximo 2 casas")
    parcelas = parcelas if forma == "credito" else 1
    if not 1 <= parcelas <= 99:
        raise ErroNegocio("quantidade de parcelas inválida")
    terminais = [t for t in listar_terminais(con, True) if terminal_id in (None, t["id"])]
    if not terminais:
        raise ErroNegocio("nenhuma maquininha ativa cadastrada (Cadastro > Maquininhas)")
    if len(terminais) > 1:
        raise ErroNegocio("escolha a maquininha")
    servico, terminal = _servico(nome), terminais[0]
    cliente = con.execute("SELECT nome, documento FROM clientes WHERE id = ?", (cliente_id or 0,)).fetchone()
    referencia = uuid.uuid4().hex
    pid = con.execute("INSERT INTO pagamentos_tef (referencia, integrador, terminal_id, forma, parcelas, valor, situacao, criado_em, usuario) "
                      "VALUES (?, ?, ?, ?, ?, ?, 'enviando', ?, ?)",
                      (referencia, nome, terminal["id"], forma, parcelas, valor, datetime.now().isoformat(sep=" ", timespec="seconds"),
                       usuario)).lastrowid
    con.commit()  # grava antes de mandar: se a internet cair no meio, o pagamento não some daqui
    try:
        r = servico.cobrar({"valor": valor, "referencia": referencia, "serial": terminal["serial"], "forma": forma, "parcelas": parcelas,
                            "juros_cliente": bool(juros_cliente) and parcelas > 1, "nome": (cliente["nome"] if cliente else "")[:60],
                            "cpf": "".join(c for c in (cliente["documento"] or "") if c.isdigit()) if cliente else ""})
        if not r["externo_id"]:
            raise ErroIntegracao("o serviço da maquininha não devolveu o número do pagamento", incerto=True)
    except ErroIntegracao as e:
        con.execute("UPDATE pagamentos_tef SET situacao = ?, motivo = ? WHERE id = ?", ("incerto" if e.incerto else "negado", str(e)[:300], pid))
        con.commit()
        if e.incerto:
            raise ErroIntegracao(f"{e}. O pedido pode ter chegado: olhe a maquininha antes de cobrar de novo", e.status, True) from None
        raise
    return _gravar(con, pid, r)


def consultar(con, pagamento_id: int) -> dict:
    p = obter(con, pagamento_id)
    if not p["externo_id"] or p["situacao"] not in ANDAMENTO:
        return p
    return _gravar(con, pagamento_id, _servico(p["integrador"]).consultar(p["externo_id"]))


def cancelar(con, pagamento_id: int) -> dict:
    """Desiste antes de o cliente pagar. Se ele pagou nesse meio tempo, volta como aprovado (e a venda pode usar)."""
    p = obter(con, pagamento_id)
    if p["situacao"] != "aguardando":
        return p
    servico = _servico(p["integrador"])
    antes = _gravar(con, pagamento_id, servico.consultar(p["externo_id"]))
    if antes["situacao"] != "aguardando":
        return antes
    servico.cancelar(p["externo_id"])
    return consultar(con, pagamento_id)


def estornar(con, pagamento_id: int) -> dict:
    """Devolve o dinheiro do cartão. A maquininha confirma; a tela continua consultando até virar estornado."""
    p = obter(con, pagamento_id)
    if p["situacao"] != "aprovado":
        raise ErroNegocio(f"só dá para estornar pagamento aprovado (este está {p['situacao']})")
    if p["venda_id"] and con.execute("SELECT 1 FROM vendas WHERE id = ? AND estornada = 0", (p["venda_id"],)).fetchone():
        raise ErroNegocio(f"este pagamento é da venda {p['venda_id']}: estorne a venda antes")
    servico = _servico(p["integrador"])
    con.execute("UPDATE pagamentos_tef SET situacao = 'estornando' WHERE id = ?", (pagamento_id,))
    con.commit()
    try:
        servico.estornar(p["externo_id"])
    except ErroIntegracao as e:
        if not e.incerto:
            con.execute("UPDATE pagamentos_tef SET situacao = 'aprovado', motivo = ? WHERE id = ?", (str(e)[:300], pagamento_id))
            con.commit()
        raise
    return consultar(con, pagamento_id)


def listar(con, de: str = "", ate: str = "", situacao: str = "", limite: int = -1) -> list[dict]:
    """`situacao` = 'solto': aprovado que não ficou em nenhuma venda (alguém passou o cartão e a venda não foi concluída)."""
    onde, args = ["1 = 1"], []
    if de:
        onde.append("p.criado_em >= ?"); args.append(de)
    if ate:
        onde.append("p.criado_em < ?"); args.append(ate + " 24")
    if situacao == "solto":
        onde.append("p.situacao = 'aprovado' AND p.venda_id IS NULL")
    elif situacao:
        onde.append("p.situacao = ?"); args.append(situacao)
    return [dict(l) for l in con.execute(
        "SELECT p.*, COALESCE(t.nome, '') terminal FROM pagamentos_tef p LEFT JOIN terminais_pos t ON t.id = p.terminal_id "
        f"WHERE {' AND '.join(onde)} ORDER BY p.id DESC LIMIT ?", (*args, limite))]


def solto_igual(con, forma: str, valor: float, usuario: str, minutos: int = 60) -> dict | None:
    """Cartão já aprovado para esta pessoa e que não entrou em venda: melhor usar esse do que cobrar o cliente duas vezes."""
    desde = (datetime.now() - timedelta(minutes=minutos)).isoformat(sep=" ", timespec="seconds")
    l = con.execute("SELECT id FROM pagamentos_tef WHERE situacao = 'aprovado' AND venda_id IS NULL AND forma = ? AND abs(valor - ?) < 0.005 "
                    "AND usuario = ? AND criado_em >= ? ORDER BY id DESC", (forma, valor, usuario, desde)).fetchone()
    return obter(con, l[0]) if l else None


def ligar_a_venda(con, venda_id: int, tef_id) -> None:
    """Sem commit. O mesmo pagamento nunca serve para duas vendas."""
    if tef_id and not con.execute("UPDATE pagamentos_tef SET venda_id = ? WHERE id = ? AND situacao = 'aprovado' AND venda_id IS NULL",
                                  (venda_id, int(tef_id))).rowcount:
        raise ErroNegocio("o pagamento da maquininha não está aprovado ou já foi usado em outra venda")


def da_venda(con, venda_id: int) -> list[dict]:
    return [dict(l) for l in con.execute("SELECT * FROM pagamentos_tef WHERE venda_id = ? AND situacao = 'aprovado' ORDER BY id", (venda_id,))]
