"""Boleto registrado pela internet direto no banco, como no original (lá, pelas APIs dos bancos). Cada cobrança bancária
escolhe se usa; de fábrica nenhuma usa. Aqui só a conversa com cada banco: as contas e os boletos ficam em `boletos`.

Todos devolvem o mesmo formato: {id_banco, nosso_numero, codigo_barras, linha_digitavel, pix, situacao, valor_pago, pago_em}
com situacao em: registrado, processando, pago, cancelado."""
from datetime import date, timedelta

from opensac_core import integracoes
from opensac_core.integracoes import ErroIntegracao
from opensac_core.servicos import ErroNegocio

BANCOS_INTERNET = {"077": "Inter", "461": "Asaas"}  # só existem pela internet: o número do boleto é dado por eles


def _digitos(texto) -> str:
    return "".join(c for c in str(texto or "") if c.isdigit())


def _brasil(iso: str) -> str:
    return ".".join(reversed(iso.split("-")))


def _iso(texto) -> str | None:
    t = str(texto or "")[:10]
    if len(t) == 10 and t[2] in "./":
        t = "-".join((t[6:], t[3:5], t[:2]))
    try:
        return date.fromisoformat(t).isoformat()
    except ValueError:
        return None


def _dia_seguinte(iso: str) -> str:
    return (date.fromisoformat(iso) + timedelta(days=1)).isoformat()


def _pagador(b: dict, exigir_endereco: bool = True) -> dict:
    c = b["cliente"]
    doc = _digitos(c.get("documento"))
    p = {"doc": doc, "nome": str(c.get("nome") or "").strip(), "endereco": f"{c.get('logradouro') or ''} {c.get('numero') or ''}".strip(),
         "bairro": c.get("bairro") or "", "cidade": c.get("localidade") or "", "uf": (c.get("uf") or "").upper(), "cep": _digitos(c.get("cep"))}
    faltam = ([] if len(doc) in (11, 14) else ["CPF ou CNPJ"]) + ([] if not exigir_endereco else [
        nome for nome, chave in (("endereço", "endereco"), ("bairro", "bairro"), ("cidade", "cidade"), ("UF", "uf")) if not p[chave]]
        + ([] if len(p["cep"]) == 8 else ["CEP"]))
    if faltam:
        raise ErroNegocio(f"o banco exige no cadastro de {p['nome'] or 'cliente'}: {', '.join(faltam)}")
    return p


class _Banco:
    CHAVES: tuple = ()
    CERTIFICADO = False
    MUDA_VENCIMENTO = True

    def __init__(self, cobranca: dict, segredos: dict):
        self.c, self.s = cobranca, segredos
        self._token = None

    def _chamar(self, metodo, url, corpo=None, cab=None, **k):
        if self.CERTIFICADO:
            k |= {"certificado": self.s.get("certificado"), "chave": self.s.get("certificado_chave")}
        return integracoes.chamar(metodo, url, corpo, cab, quem=f"o banco ({self.NOME})", **k)

    def _pegar_token(self, url: str, formulario: dict, cab: dict | None = None) -> str:
        if not self._token:
            r = self._chamar("POST", url, cab=cab, formulario=formulario)
            self._token = r.get("access_token") if isinstance(r, dict) else None
            if not self._token:
                raise ErroIntegracao(f"o banco ({self.NOME}) não liberou o acesso: confira as chaves")
        return self._token

    def procurar(self, b: dict) -> dict | None:
        """O pedido anterior caiu no meio: o boleto chegou a ser registrado? None = o banco diz que não existe."""
        raise ErroNegocio(f"não dá para perguntar ao {self.NOME} se este boleto entrou: confira no site do banco. "
                          "Se não estiver lá, cancele aqui e gere de novo")


class BancoDoBrasil(_Banco):
    NOME = "Banco do Brasil"
    CHAVES = (("client_id", "Client ID"), ("client_secret", "Client Secret"), ("app_key", "Chave do aplicativo (gw-dev-app-key)"))
    ENDERECOS = {1: ("https://oauth.bb.com.br/oauth/token", "https://api.bb.com.br/cobrancas/v2"),
                 0: ("https://oauth.sandbox.bb.com.br/oauth/token", "https://api.sandbox.bb.com.br/cobrancas/v2")}

    def _ir(self, metodo, caminho, corpo=None, consulta=None):
        import base64
        oauth, api = self.ENDERECOS[int(self.c["producao"])]
        basico = base64.b64encode(f"{self.s['client_id']}:{self.s['client_secret']}".encode()).decode()
        token = self._pegar_token(oauth, {"grant_type": "client_credentials", "scope": "cobrancas.boletos-info cobrancas.boletos-requisicao"},
                                  {"Authorization": f"Basic {basico}"})
        return self._chamar(metodo, api + caminho, corpo, {"Authorization": f"Bearer {token}"},
                            consulta={"gw-dev-app-key": self.s["app_key"], **(consulta or {})})

    def _convenio(self) -> int:
        convenio = _digitos(self.c["cedente"])
        if len(convenio) != 7:
            raise ErroNegocio("pela internet o Banco do Brasil exige convênio de 7 dígitos")
        return int(convenio)

    def _numero(self, b) -> str:
        return f"000{self._convenio():07d}{int(b['numero']):010d}"

    def registrar(self, b):
        p = _pagador(b)
        corpo = {"numeroConvenio": self._convenio(), "numeroCarteira": int(_digitos(self.c["carteira"]) or 17),
                 "numeroVariacaoCarteira": int(_digitos(self.c["variacao"]) or 35), "codigoModalidade": 1,
                 "dataEmissao": _brasil(b["emissao"]), "dataVencimento": _brasil(b["vencimento"]), "valorOriginal": b["valor"],
                 "codigoAceite": "A" if self.c.get("aceite") == "S" else "N", "codigoTipoTitulo": 2, "indicadorPermissaoRecebimentoParcial": "N",
                 "numeroTituloBeneficiario": str(b["titulo_id"])[:15], "numeroTituloCliente": self._numero(b),
                 "pagador": {"tipoInscricao": 1 if len(p["doc"]) == 11 else 2, "numeroInscricao": p["doc"], "nome": p["nome"][:60],
                             "endereco": p["endereco"][:60], "cep": p["cep"], "cidade": p["cidade"][:30], "bairro": p["bairro"][:30], "uf": p["uf"]}}
        if b["juro_mensal"]:
            corpo["jurosMora"] = {"tipo": 2, "porcentagem": b["juro_mensal"]}
        if b["multa"]:
            corpo["multa"] = {"tipo": 2, "data": _brasil(_dia_seguinte(b["vencimento"])), "porcentagem": b["multa"]}
        r = self._ir("POST", "/boletos", corpo)
        return {"id_banco": self._numero(b), "nosso_numero": self._numero(b)[3:], "codigo_barras": r.get("codigoBarraNumerico"),
                "linha_digitavel": r.get("linhaDigitavel"), "pix": (r.get("qrCode") or {}).get("emv"), "situacao": "registrado"}

    def consultar(self, b):
        r = self._ir("GET", f"/boletos/{self._numero(b)}", consulta={"numeroConvenio": self._convenio()})
        estado = int(r.get("codigoEstadoTituloCobranca") or 1)
        return {"id_banco": self._numero(b), "nosso_numero": self._numero(b)[3:], "codigo_barras": r.get("textoCodigoBarrasTituloCobranca"),
                "linha_digitavel": r.get("codigoLinhaDigitavel"), "situacao": {6: "pago", 7: "cancelado"}.get(estado, "registrado"),
                "valor_pago": r.get("valorPagoSacado"), "pago_em": _iso(r.get("dataRecebimentoTitulo"))}

    def procurar(self, b):
        try:
            return self.consultar(b)
        except ErroIntegracao as e:
            if e.status == 404:
                return None
            raise

    def cancelar(self, b):
        self._ir("POST", f"/boletos/{self._numero(b)}/baixar", {"numeroConvenio": self._convenio()})

    def mudar_vencimento(self, b, novo):
        self._ir("PATCH", f"/boletos/{self._numero(b)}", {"numeroConvenio": self._convenio(), "indicadorNovaDataVencimento": "S",
                                                          "alteracaoData": {"novaDataVencimento": _brasil(novo)}})


class Inter(_Banco):
    NOME = "Inter"
    CHAVES = (("client_id", "Client ID"), ("client_secret", "Client Secret"))
    CERTIFICADO = True
    MUDA_VENCIMENTO = False
    ENDERECOS = {1: "https://cdpj.partners.bancointer.com.br", 0: "https://cdpj-sandbox.partners.uatinter.co"}
    SITUACOES = {"RECEBIDO": "pago", "MARCADO_RECEBIDO": "pago", "CANCELADO": "cancelado", "EXPIRADO": "cancelado", "EM_PROCESSAMENTO": "processando"}

    def _ir(self, metodo, caminho, corpo=None):
        base = self.ENDERECOS[int(self.c["producao"])]
        token = self._pegar_token(base + "/oauth/v2/token", {"client_id": self.s["client_id"], "client_secret": self.s["client_secret"],
                                                             "scope": "boleto-cobranca.read boleto-cobranca.write", "grant_type": "client_credentials"})
        conta = _digitos(f"{self.c['conta'] or ''}{self.c['conta_dv'] or ''}")
        return self._chamar(metodo, base + caminho, corpo, {"Authorization": f"Bearer {token}", **({"x-conta-corrente": conta} if conta else {})})

    def registrar(self, b):
        p = _pagador(b)
        if b["valor"] < 2.5:
            raise ErroNegocio("o Inter só aceita boleto a partir de R$ 2,50")
        corpo = {"seuNumero": str(b["numero"])[:15], "valorNominal": b["valor"], "dataVencimento": b["vencimento"], "numDiasAgenda": 60,
                 "pagador": {"cpfCnpj": p["doc"], "tipoPessoa": "FISICA" if len(p["doc"]) == 11 else "JURIDICA", "nome": p["nome"][:100],
                             "endereco": p["endereco"][:100], "bairro": p["bairro"][:60], "cidade": p["cidade"][:60], "uf": p["uf"], "cep": p["cep"]},
                 "formasRecebimento": ["BOLETO", "PIX"]}
        if b["multa"]:
            corpo["multa"] = {"codigo": "PERCENTUAL", "taxa": b["multa"]}
        if b["juro_mensal"]:
            corpo["mora"] = {"codigo": "TAXAMENSAL", "taxa": b["juro_mensal"]}
        codigo = self._ir("POST", "/cobranca/v3/cobrancas", corpo).get("codigoSolicitacao")
        if not codigo:
            raise ErroIntegracao("o Inter não devolveu o código do boleto", incerto=True)
        try:  # o Inter gera o número logo depois: se ainda não ficou pronto, a conciliação busca
            return self.consultar(b | {"id_banco": codigo})
        except ErroIntegracao:
            return {"id_banco": codigo, "situacao": "processando"}

    def consultar(self, b):
        r = self._ir("GET", f"/cobranca/v3/cobrancas/{b['id_banco']}")
        cob, bol = r.get("cobranca") or {}, r.get("boleto") or {}
        situacao = self.SITUACOES.get(cob.get("situacao"), "registrado" if bol.get("linhaDigitavel") else "processando")
        return {"id_banco": b["id_banco"], "nosso_numero": bol.get("nossoNumero"), "codigo_barras": bol.get("codigoBarras"),
                "linha_digitavel": bol.get("linhaDigitavel"), "pix": (r.get("pix") or {}).get("pixCopiaECola"), "situacao": situacao,
                "valor_pago": cob.get("valorTotalRecebido"), "pago_em": _iso(cob.get("dataSituacao"))}

    def cancelar(self, b):
        self._ir("POST", f"/cobranca/v3/cobrancas/{b['id_banco']}/cancelar", {"motivoCancelamento": "ACERTOS"})


class Sicoob(_Banco):
    NOME = "Sicoob"
    CHAVES = (("client_id", "Client ID"),)
    CERTIFICADO = True
    OAUTH = "https://auth.sicoob.com.br/auth/realms/cooperado/protocol/openid-connect/token"
    ENDERECOS = {1: "https://api.sicoob.com.br/cobranca-bancaria/v3"}

    def _ir(self, metodo, caminho, corpo=None, consulta=None):
        if not int(self.c["producao"]):
            raise ErroNegocio("no Sicoob o ambiente de testes é só pelo site deles: use produção")
        token = self._pegar_token(self.OAUTH, {"grant_type": "client_credentials", "client_id": self.s["client_id"],
                                               "scope": "boletos_inclusao boletos_consulta boletos_alteracao"})
        return self._chamar(metodo, self.ENDERECOS[1] + caminho, corpo, {"Authorization": f"Bearer {token}", "client_id": self.s["client_id"]},
                            consulta=consulta)

    def _contrato(self) -> dict:
        return {"numeroCliente": int(_digitos(self.c["cedente"]) or 0), "codigoModalidade": int(_digitos(self.c["modalidade"]) or 1)}

    def _ler(self, r) -> dict:
        r = r.get("resultado") if isinstance(r, dict) else None
        r = r[0] if isinstance(r, list) and r else r
        if not isinstance(r, dict) or not r.get("nossoNumero"):
            raise ErroIntegracao("o Sicoob não devolveu os dados do boleto", incerto=True)
        texto = str(r.get("situacaoBoleto") or "").lower()
        situacao = "pago" if "liquidado" in texto else "cancelado" if "baixado" in texto else "registrado"
        # a consulta diz que foi pago, mas não o valor: a conciliação usa o do boleto e avisa para conferir no extrato
        dia = next((_iso(h.get("dataHistorico")) for h in reversed(r.get("listaHistorico") or [])
                    if "LIQUIDA" in str(h.get("descricaoHistorico")).upper()), None)
        return {"id_banco": str(r["nossoNumero"]), "nosso_numero": str(r["nossoNumero"]), "codigo_barras": r.get("codigoBarras"),
                "linha_digitavel": r.get("linhaDigitavel"), "pix": r.get("qrCode"), "situacao": situacao, "pago_em": dia}

    def registrar(self, b):
        p, depois = _pagador(b), _dia_seguinte(b["vencimento"])
        conta = _digitos(f"{self.c['conta'] or ''}{self.c['conta_dv'] or ''}")
        corpo = {**self._contrato(), "numeroContaCorrente": int(conta or 0), "codigoEspecieDocumento": (self.c.get("especie") or "DM").upper(),
                 "dataEmissao": b["emissao"], "seuNumero": str(b["numero"])[:18], "identificacaoEmissaoBoleto": 2, "identificacaoDistribuicaoBoleto": 2,
                 "valor": b["valor"], "dataVencimento": b["vencimento"], "tipoDesconto": 0, "tipoMulta": 2 if b["multa"] else 0,
                 "tipoJurosMora": 2 if b["juro_mensal"] else 3, "numeroParcela": 1, "aceite": self.c.get("aceite") == "S",
                 "pagador": {"numeroCpfCnpj": p["doc"], "nome": p["nome"][:50], "endereco": p["endereco"][:40], "bairro": p["bairro"][:30],
                             "cidade": p["cidade"][:40], "cep": p["cep"], "uf": p["uf"]}, "gerarPdf": False}
        if b["multa"]:
            corpo |= {"dataMulta": depois, "valorMulta": b["multa"]}
        if b["juro_mensal"]:
            corpo |= {"dataJurosMora": depois, "valorJurosMora": b["juro_mensal"]}
        return self._ler(self._ir("POST", "/boletos", corpo))

    def consultar(self, b):
        return self._ler(self._ir("GET", "/boletos", consulta={**self._contrato(), "nossoNumero": b["id_banco"]}))

    def cancelar(self, b):
        self._ir("POST", f"/boletos/{b['id_banco']}/baixar", self._contrato())

    def mudar_vencimento(self, b, novo):
        r = self._ir("PATCH", "/boletos/prorrogacoes/data-vencimento", [{**self._contrato(), "nossoNumero": int(b["id_banco"]), "dataVencimento": novo}])
        for item in (r.get("resultado") or []) if isinstance(r, dict) else []:
            status = item.get("status") or {}
            if int(status.get("codigo") or 200) >= 300:
                raise ErroIntegracao(f"o Sicoob não mudou o vencimento: {status.get('mensagem') or 'sem motivo'}")


class Asaas(_Banco):
    NOME = "Asaas"
    CHAVES = (("client_secret", "Chave de API (access_token)"),)
    ENDERECOS = {1: "https://api.asaas.com/v3", 0: "https://api-sandbox.asaas.com/v3"}

    def _ir(self, metodo, caminho, corpo=None, consulta=None):
        return self._chamar(metodo, self.ENDERECOS[int(self.c["producao"])] + caminho, corpo, {"access_token": self.s["client_secret"]}, consulta=consulta)

    def _referencia(self, b) -> str:
        return f"opensac-{self.c['id']}-{b['numero']}"

    def registrar(self, b):
        p = _pagador(b, exigir_endereco=False)
        if b["valor"] < 5:
            raise ErroNegocio("o Asaas só aceita boleto a partir de R$ 5,00")
        achados = self._ir("GET", "/customers", consulta={"cpfCnpj": p["doc"]}).get("data") or []
        cliente = achados[0]["id"] if achados else self._ir("POST", "/customers", {
            "name": p["nome"], "cpfCnpj": p["doc"], "address": p["endereco"], "province": p["bairro"], "postalCode": p["cep"],
            "notificationDisabled": True})["id"]
        corpo = {"customer": cliente, "billingType": "BOLETO", "value": b["valor"], "dueDate": b["vencimento"],
                 "description": f"Conta {b['titulo_id']}", "externalReference": self._referencia(b)}
        if b["juro_mensal"]:
            corpo["interest"] = {"value": b["juro_mensal"]}
        if b["multa"]:
            corpo["fine"] = {"value": b["multa"]}
        return self._completo(self._ir("POST", "/payments", corpo))

    def _completo(self, r) -> dict:
        if not r.get("id"):
            raise ErroIntegracao("o Asaas não devolveu o código do boleto", incerto=True)
        base = {"id_banco": r["id"], "nosso_numero": r.get("nossoNumero"), "valor_pago": r.get("value"),
                "pago_em": _iso(r.get("clientPaymentDate") or r.get("paymentDate")),
                "situacao": "cancelado" if r.get("deleted") else "pago" if r.get("status") in ("RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH") else "registrado"}
        if base["situacao"] != "registrado":
            return base
        try:
            linha = self._ir("GET", f"/payments/{r['id']}/identificationField")
        except ErroIntegracao:
            return base | {"situacao": "processando"}
        return base | {"linha_digitavel": linha.get("identificationField"), "codigo_barras": linha.get("barCode"),
                       "nosso_numero": linha.get("nossoNumero") or base["nosso_numero"]}

    def consultar(self, b):
        return self._completo(self._ir("GET", f"/payments/{b['id_banco']}"))

    def procurar(self, b):
        achados = self._ir("GET", "/payments", consulta={"externalReference": self._referencia(b)}).get("data") or []
        return self._completo(achados[0]) if achados else None

    def cancelar(self, b):
        self._ir("DELETE", f"/payments/{b['id_banco']}")

    def mudar_vencimento(self, b, novo):
        self._ir("PUT", f"/payments/{b['id_banco']}", {"dueDate": novo})


POR_BANCO = {"001": BancoDoBrasil, "077": Inter, "461": Asaas, "756": Sicoob}


def nome_segredo(cobranca_id: int) -> str:
    return f"boleto-{cobranca_id}"


def campos(banco: str) -> list[tuple[str, str]]:
    """Chaves que este banco pede (campo, rótulo). Vazio = o banco não tem registro pela internet aqui."""
    classe = POR_BANCO.get(banco)
    if classe is None:
        return []
    return [*classe.CHAVES, *((("certificado", "Certificado"), ("certificado_chave", "Chave do certificado")) if classe.CERTIFICADO else ())]


def abrir(cobranca: dict):
    classe = POR_BANCO.get(cobranca["banco"])
    if classe is None:
        raise ErroNegocio("este banco não tem registro de boleto pela internet no programa")
    s = integracoes.segredos(nome_segredo(cobranca["id"]))
    faltam = [rotulo for campo, rotulo in campos(cobranca["banco"]) if not s.get(campo)]
    if faltam:
        raise ErroNegocio("falta preencher na cobrança bancária: " + ", ".join(faltam))
    return classe(cobranca, s)


def ler_certificado(conteudo: bytes, senha: str = "") -> dict:
    """.pfx/.p12 (com senha), .crt/.pem ou .key: devolve o que der para guardar em certificado e certificado_chave."""
    if b"-----BEGIN" in conteudo:
        texto = conteudo.decode("ascii", "ignore")
        achado, bloco = {}, []
        for linha in texto.splitlines():
            if linha.startswith("-----BEGIN"):
                bloco = [linha]
            elif bloco:
                bloco.append(linha)
                if linha.startswith("-----END"):
                    qual = "certificado_chave" if "PRIVATE KEY" in linha else "certificado" if "CERTIFICATE" in linha else None
                    if qual:
                        achado[qual] = (achado.get(qual, "") + "\n" + "\n".join(bloco)).strip()
                    bloco = []
        if "ENCRYPTED" in achado.get("certificado_chave", ""):
            raise ErroNegocio("a chave do certificado está com senha: use o arquivo .pfx ou a chave sem senha")
        if achado:
            return achado
        raise ErroNegocio("não achei certificado nem chave neste arquivo")
    try:
        from cryptography.hazmat.primitives import serialization as ser
        from cryptography.hazmat.primitives.serialization import pkcs12
    except ImportError:
        raise ErroNegocio("para usar arquivo .pfx o servidor precisa do pacote 'cryptography'") from None
    try:
        chave, cert, outros = pkcs12.load_key_and_certificates(conteudo, senha.encode() or None)
    except ValueError:
        raise ErroNegocio("não consegui abrir o certificado: confira o arquivo e a senha") from None
    if chave is None or cert is None:
        raise ErroNegocio("este arquivo não tem o certificado junto com a chave")
    return {"certificado": "".join(c.public_bytes(ser.Encoding.PEM).decode() for c in (cert, *outros)),
            "certificado_chave": chave.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()).decode()}
