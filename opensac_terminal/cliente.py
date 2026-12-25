"""Cliente da API do OpenSAC-Server (sem dependências de interface)."""
import json
import socket
import urllib.error
import urllib.parse
import urllib.request


class ErroApi(Exception):
    def __init__(self, mensagem="", sugestao=None):
        super().__init__(mensagem)
        self.sugestao = sugestao  # ex.: próximo código livre quando o digitado já existe


def sem_servidor(e: Exception) -> str:
    """O motivo em português: “[Errno 111] Connection refused” não ajuda ninguém."""
    motivo = getattr(e, "reason", e)
    if isinstance(motivo, TimeoutError) or "timed out" in str(motivo):
        dica = "ele demorou demais para responder. Confira a rede e tente de novo"
    elif isinstance(motivo, ConnectionRefusedError):
        dica = "o OpenSAC Servidor não está aberto no computador dele"
    elif isinstance(motivo, socket.gaierror):
        dica = "não achei esse endereço na rede. Confira o nome ou o IP do servidor"
    else:
        dica = "confira se o computador do servidor está ligado e se a rede está funcionando"
    return f"não foi possível falar com o servidor: {dica}"


class ClienteApi:
    def __init__(self, base_url: str, timeout: float = 10.0):
        self.quedas = 0  # quantas vezes o servidor não respondeu: uma tela que abriu no meio disso não fica (telas/base.py)
        self.base_url = base_url.rstrip("/")
        if not self.base_url.lower().startswith(("http://", "https://")):
            raise ErroApi("endereço do servidor deve começar com http:// ou https://")
        self.timeout = timeout
        self.token: str | None = None

    # “Autorização requerida”: função (mensagem) -> (login, senha) ou None; a tela de login liga isto
    pedir_autorizacao = None

    def _chamar(self, caminho: str, metodo: str = "GET", corpo: dict | None = None, _autorizacao: str | None = None,
                espera: float = 0):
        """`espera`: segundos, para o que depende de banco ou maquininha pela internet."""
        req = urllib.request.Request(self.base_url + caminho, method=metodo)
        req.add_header("X-OpenSAC-Cliente", "terminal")  # o horário de acesso do app não vale para o terminal
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        if _autorizacao:
            req.add_header("X-Autorizacao", _autorizacao)
        dados = None
        if corpo is not None:
            dados = json.dumps(corpo).encode()
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, data=dados, timeout=max(self.timeout, espera)) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            sugestao = None
            try:
                corpo_erro = json.loads(e.read())
                msg = corpo_erro.get("erro", f"erro {e.code}")
                sugestao = corpo_erro.get("sugestao")
            except (ValueError, AttributeError):
                msg = f"erro {e.code}"
            if e.code == 401 and self.token:
                self.token = None
                self.quedas += 1
                msg = "sessão expirada, entre de novo"
            if e.code == 403 and "permiss" in msg and self.pedir_autorizacao and caminho != "/api/login":
                quem = self.pedir_autorizacao(msg)  # outro usuário libera só esta operação
                if quem:
                    import base64
                    cab = base64.b64encode(json.dumps({"login": quem[0], "senha": quem[1]}).encode()).decode()
                    return self._chamar(caminho, metodo, corpo, cab, espera)
            raise ErroApi(msg, sugestao) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self.quedas += 1
            raise ErroApi(sem_servidor(e)) from None

    def entrar(self, login: str, senha: str) -> None:
        self.token = self._chamar("/api/login", "POST", {"login": login, "senha": senha})["token"]

    def publico(self) -> dict:
        """Dados abertos (sem login): nome da empresa para a tela de entrada."""
        return self._chamar("/api/publico")

    def logo_da_empresa(self) -> bytes | None:
        """PNG da logo (sem login). None se a empresa não enviou."""
        req = urllib.request.Request(f"{self.base_url}/api/publico/logo")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, OSError):
            return None

    def enviar_logo(self, tela: bytes, impressao: bytes) -> None:
        import base64
        self._chamar("/api/empresa/logo", "POST", {"tela": base64.b64encode(tela).decode(),
                                                   "impressao": base64.b64encode(impressao).decode()})

    def remover_logo(self) -> None:
        self._chamar("/api/empresa/logo/remover", "POST", {})

    def produtos(self, completo: bool = False):
        """Por padrão a lista leve (sem os campos de cadastro que as telas de venda não usam); completo=True traz tudo."""
        return self._chamar("/api/produtos" + ("" if completo else "?leve=1"))

    def contas(self, tipo: str):
        return self._chamar(f"/api/contas/{tipo}?limite=2000")

    def atrasos(self):
        return self._chamar("/api/inadimplencia")

    def pagar(self, titulo_id: int, valor: float) -> float:
        return self._chamar("/api/pagar", "POST", {"titulo_id": titulo_id, "valor": valor})["saldo"]

    def clientes(self, completo: bool = False):
        return self._chamar("/api/clientes" + ("" if completo else "?leve=1"))

    def fornecedores(self):
        return self._chamar("/api/fornecedores")

    def novo_cliente(self, nome, documento="", email="", grupo="") -> int:
        return self._chamar("/api/clientes", "POST", {"nome": nome, "documento": documento,
                                                      "email": email, "grupo": grupo})["id"]

    def novo_fornecedor(self, nome, documento="") -> int:
        return self._chamar("/api/fornecedores", "POST", {"nome": nome, "documento": documento})["id"]

    def novo_produto(self, codigo, descricao, preco, custo=0.0, unidade="UN", ncm="", estoque=0.0) -> int:
        return self._chamar("/api/produtos", "POST", {
            "codigo": codigo, "descricao": descricao, "preco": preco, "custo": custo,
            "unidade": unidade, "ncm": ncm, "estoque": estoque})["id"]

    def vender(self, cliente_id: int | None, itens: list[tuple], parcelas: int = 1,
               orcamento: bool = False, chave: str | None = None, vendedor_id: int | None = None,
               observacoes: str = "", liberar_credito: bool = False, forma: str | None = None,
               recebido: float | None = None, taxa_pct: float = 0,
               origem_id: int | None = None, pendente: bool = False, tabela_id: int | None = None,
               bandeira_id: int | None = None, pagamentos: list[dict] | None = None, caixa_id: int | None = None,
               data: str | None = None, cheque: dict | None = None, acrescimos: dict | None = None,
               plano: list[dict] | None = None, juro: float | None = None, cartao: dict | None = None,
               precos_de: int | None = None, extras: dict | None = None) -> dict:
        """extras: campos do ramo da loja {id do campo: valor}. precos_de: nº do orçamento/venda de onde vieram os itens (o preço combinado lá vale).
        itens: (produto_id, quantidade[, desconto em R$[, embalagem]]). pagamentos: venda paga em várias partes.
        acrescimos: {frete, seguro, despesas} somados ao total."""
        return self._chamar("/api/vendas", "POST", {
            "cliente_id": cliente_id, "parcelas": parcelas, "orcamento": orcamento, "chave": chave,
            "vendedor_id": vendedor_id, "observacoes": observacoes, "liberar_credito": liberar_credito,
            "forma": forma, "recebido": recebido, "taxa_pct": taxa_pct,
            "origem_id": origem_id, "pendente": pendente, "tabela_id": tabela_id, "bandeira_id": bandeira_id,
            **({"pagamentos": pagamentos} if pagamentos else {}), **({"caixa_id": caixa_id} if caixa_id else {}),
            "obs_nas_contas": _obs_nas_contas(), **({"data": data} if data else {}), **({"cheque": cheque} if cheque else {}),
            **({"acrescimos": acrescimos} if acrescimos and any(acrescimos.values()) else {}),
            **({"plano": plano} if plano else {}), **({"juro": juro} if juro is not None else {}),
            **({"cartao": cartao} if cartao else {}), **({"precos_de": precos_de} if precos_de else {}),
            **({"extras": extras} if extras else {}),
            "itens": [{"produto_id": i[0], "quantidade": i[1], "desconto": i[2] if len(i) > 2 else 0,
                      "embalagem": i[3] if len(i) > 3 else None, **({"preco": i[4]} if len(i) > 4 and i[4] is not None else {}),
                      **(i[5] if len(i) > 5 and i[5] else {})}
                     for i in itens]})

    def aviso_situacao(self, venda_id: int) -> str:
        return self._chamar(f"/api/vendas/aviso-situacao?id={int(venda_id)}").get("aviso", "")

    def eu(self) -> dict:
        return self._chamar("/api/eu")

    def sair(self) -> None:
        if self.token:
            try:
                self._chamar("/api/logout", "POST", {})
            except ErroApi:
                pass
            self.token = None

    def trocar_senha(self, atual: str, nova: str) -> None:
        self._chamar("/api/trocar-senha", "POST", {"atual": atual, "nova": nova})
        self.token = None  # o servidor derruba as sessões; é preciso entrar de novo

    def proximo_codigo_produto(self) -> str:
        return self._chamar("/api/produtos/proximo-codigo")["codigo"]

    def conferir_codigo_produto(self, codigo: str) -> dict:
        return self._chamar("/api/produtos/conferir-codigo", "POST", {"codigo": codigo})

    def diagnostico(self) -> list[dict]:
        return self._chamar("/api/diagnostico")

    def corrigir_diagnostico(self, ids: list[str] | None = None) -> dict:
        return self._chamar("/api/diagnostico/corrigir", "POST", {"ids": ids})

    def sair_de_todos(self, login: str | None = None) -> None:
        """Derruba as sessões abertas em todos os aparelhos (de outro usuário: só admin)."""
        self._chamar("/api/sair-todos", "POST", {"login": login} if login else {})
        if not login:
            self.token = None

    def preferencias(self) -> dict:
        return self._chamar("/api/preferencias")

    def painel(self) -> dict:
        return self._chamar("/api/painel")

    def configuracoes(self) -> dict:
        return self._chamar("/api/configuracoes")

    def salvar_configuracoes(self, valores: dict) -> dict:
        return self._chamar("/api/configuracoes", "POST", valores)

    def definir_senha_backup(self, senha: str) -> None:
        self._chamar("/api/backup/senha", "POST", {"senha": senha})

    def situacao_backup(self) -> dict:
        return self._chamar("/api/backup/situacao")

    def pedir_backup(self, completo: bool = False) -> dict:
        """O servidor faz a cópia na pasta dele. Banco grande demora: espera até 10 minutos, sem mudar o limite das outras chamadas."""
        import copy
        outro = copy.copy(self)
        outro.timeout = 600.0
        return outro._chamar("/api/backup/pedir", "POST", {"completo": True} if completo else {})

    def andamento_backup(self) -> dict:
        return self._chamar("/api/backup/andamento")

    def backup_agora(self) -> str:
        return self._chamar("/api/backup", "POST", {})["arquivo"]

    def pdf_venda(self, venda_id: int, papel: str = "", opcoes: dict | None = None) -> bytes:
        from urllib.parse import urlencode
        extra = {"papel": papel} if papel else {}
        extra.update(_sem_acentos())
        for k, v in (opcoes or {}).items():
            extra[k] = ",".join(v) if isinstance(v, (list, tuple)) else v
        return self._baixar(f"/api/vendas/pdf?id={int(venda_id)}" + ("&" + urlencode(extra) if extra else ""))

    def vendas_em_lote(self, tipo: str, de: str, ate: str, **filtros) -> bytes:
        """tipo pedidos (Pedidos diversos) ou romaneio; filtros: vendedor_id, cliente_id, grupo_clientes, localidade, uf, pais."""
        from urllib.parse import urlencode
        extra = {k: v for k, v in filtros.items() if v}
        return self._baixar("/api/vendas/lote?" + urlencode({"tipo": tipo, "de": de, "ate": ate, **extra, **_sem_acentos()}))

    def atualizacao_do_servidor(self) -> dict:
        return self._chamar("/api/atualizacao")

    def reiniciar_servidor(self) -> bool:
        """Servidor já atualizado no disco: abre de novo com a versão nova. False = não precisava."""
        return bool(self._chamar("/api/atualizacao/reiniciar", "POST", {}).get("reiniciando"))

    def baixar_atualizacao(self) -> bytes:
        return self._baixar("/api/atualizacao/pacote")

    def html_venda(self, venda_id: int) -> bytes:
        return self._baixar(f"/api/vendas/html?id={int(venda_id)}")

    # ---- boleto bancário ----
    # ---------- cópia do banco neste terminal ----------
    def copia_autorizar(self, nome: str) -> dict:
        return self._chamar("/api/copia/autorizar", "POST", {"nome": nome})

    def copia_terminais(self) -> list[dict]:
        return self._chamar("/api/copia/terminais")

    def copia_cancelar(self, terminal_id: int) -> None:
        self._chamar("/api/copia/cancelar", "POST", {"id": terminal_id})

    # ---------- Tecnobyte ao vivo ----------
    def tecnobyte(self, contar: bool = False) -> dict:
        """contar: também quantos registros só existem no OpenSAC (para avisar antes de ligar a mão dupla)."""
        return self._chamar("/api/tecnobyte" + ("?contar=1" if contar else ""))

    def tecnobyte_salvar(self, dados: dict) -> dict:
        return self._chamar("/api/tecnobyte", "POST", dados, espera=45)

    def tecnobyte_testar(self, dados: dict) -> dict:
        return self._chamar("/api/tecnobyte/testar", "POST", dados, espera=45)

    def tecnobyte_descartar(self, fila_id: int) -> dict:
        return self._chamar("/api/tecnobyte/descartar", "POST", {"id": fila_id})

    def tecnobyte_atualizar(self, refazer: bool = False) -> dict:
        return self._chamar("/api/tecnobyte/atualizar", "POST", {"refazer": refazer})

    # ---------- maquininha pela internet ----------
    def tef(self) -> dict:
        return self._chamar("/api/tef")

    def tef_configurar(self, integrador: str, chaves: dict) -> dict:
        return self._chamar("/api/tef/configurar", "POST", {"integrador": integrador, "chaves": chaves})

    def tef_buscar_terminais(self) -> list[dict]:
        return self._chamar("/api/tef/terminais/buscar", "POST", {}, espera=45)["terminais"]

    def tef_salvar_terminal(self, nome: str, serial: str, ativo: bool, terminal_id: int | None = None) -> int:
        return self._chamar("/api/tef/terminais", "POST", {"nome": nome, "serial": serial, "ativo": ativo, "id": terminal_id})["id"]

    def tef_cobrar(self, forma: str, valor: float, parcelas: int, terminal_id: int, juros_cliente: bool, cliente_id: int | None) -> dict:
        return self._chamar("/api/tef/cobrar", "POST", {"forma": forma, "valor": valor, "parcelas": parcelas, "terminal_id": terminal_id,
                                                        "juros_cliente": juros_cliente, "cliente_id": cliente_id}, espera=45)

    def tef_pagamento(self, pagamento_id: int) -> dict:
        return self._chamar(f"/api/tef/pagamento?id={int(pagamento_id)}", espera=45)

    def tef_solto(self, forma: str, valor: float) -> dict | None:
        return self._chamar("/api/tef/solto?" + urllib.parse.urlencode({"forma": forma, "valor": valor}))["pagamento"]

    def tef_cancelar(self, pagamento_id: int) -> dict:
        return self._chamar("/api/tef/cancelar", "POST", {"id": pagamento_id}, espera=100)

    def tef_estornar(self, pagamento_id: int) -> dict:
        return self._chamar("/api/tef/estornar", "POST", {"id": pagamento_id}, espera=70)

    def tef_pagamentos(self, de: str = "", ate: str = "", situacao: str = "") -> list[dict]:
        return self._chamar("/api/tef/pagamentos?" + urllib.parse.urlencode({"de": de, "ate": ate, "situacao": situacao}))["pagamentos"]

    # ---------- boleto registrado pela internet ----------
    def boleto_internet(self) -> dict:
        return self._chamar("/api/boletos/internet")

    def registrar_boletos(self, ids: list[int]) -> list[dict]:
        return self._chamar("/api/boletos/registrar", "POST", {"ids": ids}, espera=300)

    def conciliar_boletos(self, cobranca_id: int | None = None) -> dict:
        return self._chamar("/api/boletos/conciliar", "POST", {"cobranca_id": cobranca_id}, espera=600)

    def vencimento_boleto(self, boleto_id: int, vencimento: str) -> dict:
        return self._chamar("/api/boletos/vencimento", "POST", {"id": boleto_id, "vencimento": vencimento}, espera=120)

    def cobrancas(self, ativas: bool = False) -> list:
        return self._chamar("/api/boletos/cobrancas" + ("?ativas=1" if ativas else ""))

    def salvar_cobranca(self, dados: dict) -> int:
        return self._chamar("/api/boletos/cobrancas", "POST", dados)["id"]

    def emitir_boletos(self, titulos: list[int], cobranca_id: int, venda_id: int | None = None) -> list:
        return self._chamar("/api/boletos/emitir", "POST", {"titulos": titulos, "cobranca_id": cobranca_id, "venda_id": venda_id}, espera=300)

    def pdf_boletos(self, ids: list[int], obs_venda: bool = False) -> bytes:
        return self._baixar("/api/boletos/pdf?" + urllib.parse.urlencode({"ids": ",".join(str(int(i)) for i in ids), "obs": "1" if obs_venda else ""}))

    def localizar_boleto(self, cobranca_id: int, numero: int, data: str = "") -> dict:
        return self._chamar("/api/boletos/localizar?" + urllib.parse.urlencode({"cobranca_id": cobranca_id, "numero": numero, "data": data}))

    def receber_boleto(self, boleto_id: int, valor: float, data: str = "", juro_mensal=None, restante: str = "") -> dict:
        return self._chamar("/api/boletos/receber", "POST", {"id": boleto_id, "valor": valor, "data": data,
                                                             "juro_mensal": juro_mensal, "restante": restante})

    def cancelar_boleto(self, boleto_id: int) -> None:
        self._chamar("/api/boletos/cancelar", "POST", {"id": boleto_id}, espera=100)

    def consultar_boletos(self, filtros: dict) -> list:
        return self._chamar("/api/boletos?" + urllib.parse.urlencode({k: v for k, v in filtros.items() if v not in (None, "")}))

    def bandeiras(self, ativas: bool = False) -> dict:
        return self._chamar("/api/bandeiras" + ("?ativas=1" if ativas else ""))

    def salvar_bandeira(self, dados: dict) -> int:
        return self._chamar("/api/bandeiras", "POST", dados)["id"]

    def salvar_administradora(self, dados: dict) -> int:
        return self._chamar("/api/administradoras", "POST", dados)["id"]

    def excluir_administradora(self, administradora_id: int) -> None:
        self._chamar("/api/administradoras/excluir", "POST", {"id": int(administradora_id)})

    def excluir_bandeira(self, bandeira_id: int) -> None:
        self._chamar("/api/bandeiras/excluir", "POST", {"id": int(bandeira_id)})

    def cupom_bobina(self, venda_id: int, colunas: int = 48) -> list[str]:
        from urllib.parse import quote

        from opensac_terminal.opcoes_locais import campos_bobina
        campos = quote(",".join(campos_bobina()))
        return self._chamar(f"/api/vendas/cupom?id={int(venda_id)}&colunas={int(colunas)}&campos={campos}")["linhas"]

    def grade_etiquetas(self, colunas: int, linhas: int, margem: float, espaco: float) -> dict:
        return self._chamar(f"/api/etiquetas/grade?colunas={colunas}&linhas={linhas}&margem={margem}&espaco={espaco}")

    def pdf_etiquetas(self, tipo: str, itens: list[tuple[int, int]], colunas: int, linhas: int, margem: float,
                      espaco: float, comeco: int, borda: bool, layout: str = "", papel: str = "a4",
                      medidas: dict | None = None) -> bytes:
        from urllib.parse import quote
        ids = ",".join(f"{i}:{q}" for i, q in itens)
        return self._baixar(f"/api/etiquetas/pdf?tipo={tipo}&ids={ids}&colunas={colunas}&linhas={linhas}&margem={margem}"
                            f"&espaco={espaco}&comeco={comeco}&borda={1 if borda else 0}&layout={quote(layout)}&papel={papel}"
                            f"&titulo={quote(_titulo_etiqueta())}" + "".join(f"&{k}={v}" for k, v in (medidas or {}).items()))

    def layouts(self) -> dict:
        return self._chamar("/api/layouts")

    def salvar_layout(self, nome: str, layout: dict) -> None:
        self._chamar("/api/layouts", "POST", {"nome": nome, "layout": layout})

    def excluir_layout(self, nome: str) -> None:
        self._chamar("/api/layouts/excluir", "POST", {"nome": nome})

    def pdf_recibo(self, titulo_id: int) -> bytes:
        return self._baixar(f"/api/contas/recibo?id={int(titulo_id)}" + _opcoes_form("recibo"))

    def pdf_formulario(self, tipo: str, numero: int, todas: bool = False) -> bytes:
        """tipo: carne (número da venda), promissoria ou duplicata (número do título)."""
        chave = "venda" if tipo == "carne" else "id"
        return self._baixar(f"/api/formularios/{tipo}?{chave}={int(numero)}" + ("&todas=1" if todas else "") + _opcoes_form(tipo))

    def pdf_formulario_da_venda(self, tipo: str, venda_id: int) -> bytes:
        """Promissória ou duplicata de todas as parcelas da venda."""
        return self._baixar(f"/api/formularios/{tipo}?venda={int(venda_id)}&todas=1" + _opcoes_form(tipo))

    def pdf_teste_cupom(self, layout: dict) -> bytes:
        """Cupom (ou carnê/promissória/recibo) de amostra com o layout que está no editor."""
        rota = "teste-cupom" if layout.get("tipo") == "cupom" else "teste-documento"
        return self._post_pdf(f"/api/layouts/{rota}", {"layout": layout})

    def pdf_avulso(self, tipo: str, dados: dict) -> bytes:
        """Recibo, promissória ou duplicata avulsa (Ferramentas), com o papel das Configurações locais."""
        from opensac_terminal.opcoes_locais import papel_escolhido
        papel = papel_escolhido({"recibo": "rec", "promissoria": "prom"}[tipo]) if tipo != "duplicata" else ""
        return self._post_pdf("/api/avulsos", {"tipo": tipo, "dados": dados, **({"papel": papel} if papel else {})})

    def documento_cliente(self, tipo: str, cliente_id: int) -> bytes:
        """Ficha cadastral (ficha) ou carta de inclusão/exclusão no SPC (spc_inclusao / spc_exclusao), em PDF."""
        return self._baixar(f"/api/clientes/documento?tipo={tipo}&cliente_id={int(cliente_id)}")

    def _post_pdf(self, caminho: str, corpo: dict) -> bytes:
        req = urllib.request.Request(f"{self.base_url}{caminho}", method="POST", data=json.dumps(corpo).encode())
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("X-OpenSAC-Cliente", "terminal")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("erro", "")
            except (ValueError, OSError):
                msg = ""
            raise ErroApi(msg or f"não foi possível gerar o teste (erro {e.code})") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self.quedas += 1
            raise ErroApi(sem_servidor(e)) from None

    def proximo_numero_venda(self) -> int:
        return int(self._chamar("/api/vendas/proximo")["numero"])

    def pdf_compra(self, compra_id: int) -> bytes:
        return self._baixar(f"/api/compras/pdf?id={int(compra_id)}")

    def _baixar(self, caminho: str) -> bytes:
        req = urllib.request.Request(f"{self.base_url}{caminho}")
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("X-OpenSAC-Cliente", "terminal")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise ErroApi(f"não foi possível gerar o PDF (erro {e.code})") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self.quedas += 1
            raise ErroApi(sem_servidor(e)) from None

    def vendas_do_produto(self, produto_id: int) -> list[dict]:
        return self._chamar(f"/api/devolucoes/vendas-do-produto?produto_id={int(produto_id)}")

    def itens_devolviveis(self, venda_id: int) -> list[dict]:
        return self._chamar(f"/api/devolucoes/itens?venda_id={int(venda_id)}")

    def usuarios(self) -> dict:
        return self._chamar("/api/usuarios")

    def criar_usuario(self, dados: dict) -> None:
        self._chamar("/api/usuarios", "POST", dados)

    def atualizar_usuario(self, login: str, dados: dict) -> None:
        self._chamar("/api/usuarios/atualizar", "POST", {**dados, "login": login})

    def senha_do_usuario(self, login: str, nova: str) -> None:
        self._chamar("/api/usuarios/senha", "POST", {"login": login, "nova": nova})

    def excluir_usuario(self, login: str) -> None:
        self._chamar("/api/usuarios/excluir", "POST", {"login": login})

    def pessoas(self) -> list[dict]:
        return self._chamar("/api/pessoas")

    def lista_telefonica(self) -> list[dict]:
        return self._chamar("/api/pessoas/telefones")

    def localizar_pessoas(self, papel: str) -> list[dict]:
        return self._chamar(f"/api/pessoas/localizar?papel={papel}")

    def pessoa(self, pessoa_id: int) -> dict:
        return self._chamar(f"/api/pessoas?id={int(pessoa_id)}")

    def salvar_pessoa(self, dados: dict, pessoa_id: int | None = None) -> int:
        if pessoa_id is None:
            return self._chamar("/api/pessoas", "POST", dados)["id"]
        self._chamar("/api/pessoas/atualizar", "POST", {**dados, "id": pessoa_id})
        return pessoa_id

    def excluir_pessoa(self, pessoa_id: int) -> None:
        self._chamar("/api/pessoas/excluir", "POST", {"id": pessoa_id})

    def detalhe_produto(self, produto_id: int) -> dict:
        return self._chamar(f"/api/produtos/detalhe?id={int(produto_id)}")

    def salvar_embalagens(self, produto_id: int, embalagens: list[dict], venda_padrao: str = "") -> None:
        self._chamar("/api/produtos/embalagens", "POST", {"id": produto_id, "embalagens": embalagens,
                                                           "venda_padrao": venda_padrao})

    def entrada_estoque(self, produto_id: int, quantidade: float, embalagem: str = "") -> dict:
        return self._chamar("/api/produtos/entrada", "POST", {"produto_id": produto_id, "quantidade": quantidade,
                                                              "embalagem": embalagem})

    def margem(self, custo: float, margem: float) -> float:
        return self._chamar(f"/api/produtos/margem?custo={custo}&margem={margem}")["preco"]

    def extras_cliente(self, cliente_id: int) -> dict:
        return self._chamar(f"/api/clientes/extras?id={int(cliente_id)}")

    def salvar_extras_cliente(self, cliente_id: int, contatos: list[dict], referencias: list[dict]) -> None:
        self._chamar("/api/clientes/extras", "POST", {"id": cliente_id, "contatos": contatos, "referencias": referencias})

    def listas(self) -> list[dict]:
        return self._chamar("/api/listas")

    def lista(self, lista_id: int) -> dict:
        return self._chamar(f"/api/listas?id={int(lista_id)}")

    def contatos_da_lista(self, fornecedor_id: int | None = None) -> dict:
        return self._chamar("/api/listas/contatos" + (f"?fornecedor_id={int(fornecedor_id)}" if fornecedor_id else ""))

    def salvar_lista(self, dados: dict) -> dict:
        return self._chamar("/api/listas", "POST", dados)

    def excluir_lista(self, lista_id: int) -> dict:
        return self._chamar("/api/listas/excluir", "POST", {"id": lista_id})

    def whatsapp_lista(self, lista_id: int) -> dict:
        return self._chamar(f"/api/listas/whatsapp?id={int(lista_id)}")

    def marcar_lista_enviada(self, lista_id: int, enviada: bool = True) -> dict:
        return self._chamar("/api/listas/enviada", "POST", {"id": lista_id, "enviada": enviada})

    def produtos_para_repor(self, produto_ids) -> list[dict]:
        ids = ",".join(str(int(i)) for i in dict.fromkeys(produto_ids))
        return self._chamar(f"/api/listas/repor?ids={ids}") if ids else []

    def por_na_lista(self, itens: list[dict]) -> list[dict]:
        return self._chamar("/api/listas/repor", "POST", {"itens": itens})

    def devolver(self, venda_id: int, itens: list[tuple[int, float]], motivo: str = "", chave: str | None = None,
                 caixa_id: int | None = None, data: str | None = None) -> dict:
        return self._chamar("/api/devolucoes", "POST", {
            "venda_id": venda_id, "data": data, "motivo": motivo, "chave": chave, "caixa_id": caixa_id,
            "itens": [{"produto_id": p, "quantidade": q} for p, q in itens]})

    def estornar_devolucao(self, devolucao_id: int, caixa_id: int | None = None, cancelar: bool = False) -> dict:
        return self._chamar("/api/devolucoes/estornar", "POST", {"devolucao_id": devolucao_id, "caixa_id": caixa_id, "cancelar": cancelar})

    def desfazer_cancelamento_devolucao(self, devolucao_id: int, caixa_id: int | None = None) -> dict:
        return self._chamar("/api/devolucoes/desfazer-cancelamento", "POST", {"devolucao_id": devolucao_id, "caixa_id": caixa_id})

    def devolucoes_abertas(self) -> list[dict]:
        return self._chamar("/api/devolucoes/abertas")["abertas"]

    def guardar_devolucao(self, venda_id: int, itens: list[tuple[int, float]], motivo: str = "") -> dict:
        return self._chamar("/api/devolucoes/abertas", "POST", {
            "venda_id": venda_id, "motivo": motivo, "itens": [{"produto_id": p, "quantidade": q} for p, q in itens]})

    def concluir_devolucao_aberta(self, devolucao_id: int, caixa_id: int | None = None) -> dict:
        return self._chamar("/api/devolucoes/abertas/concluir", "POST", {"devolucao_id": devolucao_id, "caixa_id": caixa_id})

    def excluir_devolucao_aberta(self, devolucao_id: int) -> None:
        self._chamar("/api/devolucoes/abertas/excluir", "POST", {"devolucao_id": devolucao_id})

    def relatorios(self) -> list[dict]:
        return self._chamar("/api/relatorios")

    def relatorio(self, nome: str, de: str = "", ate: str = "", **opcoes) -> dict:
        return self._chamar(f"/api/relatorios?{urllib.parse.urlencode({'nome': nome, 'de': de, 'ate': ate, **opcoes})}")

    def relatorio_arquivo(self, nome: str, formato: str, de: str = "", ate: str = "", **opcoes) -> bytes:
        extra = _sem_acentos() if formato == "pdf" else {}
        return self._baixar(f"/api/relatorios/arquivo?{urllib.parse.urlencode({'nome': nome, 'formato': formato, 'de': de, 'ate': ate, **opcoes, **extra})}")

    def cheques(self, situacao: str = "", **filtros) -> list[dict]:
        """filtros: pendentes_ate, texto, de, ate (bom para, AAAA-MM-DD), valor_min, valor_max."""
        q = {k: v for k, v in {"situacao": situacao, **filtros}.items() if v not in (None, "")}
        return self._chamar("/api/cheques" + (f"?{urllib.parse.urlencode(q)}" if q else ""))

    def criar_cheque(self, **dados) -> int:
        return self._chamar("/api/cheques", "POST", dados)["id"]

    def situacao_cheque(self, cheque_id: int, situacao: str, data: str = "") -> str:
        return self._chamar("/api/cheques/situacao", "POST", {"id": cheque_id, "situacao": situacao, "data": data})["situacao"]

    def excluir_cheque(self, cheque_id: int) -> None:
        self._chamar("/api/cheques/excluir", "POST", {"id": cheque_id})

    def lembretes(self, receber: bool = True, pagar: bool = True, aniversarios: bool = True) -> dict:
        b = lambda v: "1" if v else "0"  # noqa: E731
        return self._chamar(f"/api/lembretes?receber={b(receber)}&pagar={b(pagar)}&aniversarios={b(aniversarios)}")

    def receber_titulo(self, titulo_id: int, valor: float, restante: str | None = None) -> dict:
        corpo = {"titulo_id": int(titulo_id), "valor": valor, **({"restante": restante} if restante else {})}
        return self._chamar("/api/contas/receber-titulo", "POST", corpo)

    # ----- caixa -----
    def caixa_aberto(self, numero: int = 1) -> dict:
        return self._chamar(f"/api/caixa/aberto?numero={int(numero)}")

    def caixa_resumo(self, caixa_id: int) -> dict:
        return self._chamar(f"/api/caixa/resumo?id={int(caixa_id)}")

    def pdf_caixa(self, caixa_id: int) -> bytes:
        return self._baixar(f"/api/caixa/pdf?id={int(caixa_id)}")

    def caixas(self, numero=None) -> list[dict]:
        return self._chamar("/api/caixa/lista" + (f"?numero={int(numero)}" if numero else ""))

    def abrir_caixa(self, numero: int, troco_inicial: float) -> int:
        return self._chamar("/api/caixa/abrir", "POST", {"numero": numero, "troco_inicial": troco_inicial})["id"]

    def movimentar_caixa(self, caixa_id: int, tipo: str, valor: float, motivo: str = "") -> int:
        return self._chamar("/api/caixa/movimento", "POST", {"caixa_id": caixa_id, "tipo": tipo, "valor": valor, "motivo": motivo})["id"]

    def fechar_caixa(self, caixa_id: int, contado: dict, observacoes: str = "") -> dict:
        return self._chamar("/api/caixa/fechar", "POST", {"caixa_id": caixa_id, "contado": contado, "observacoes": observacoes})

    def lista_contas(self, tipo: str = "receber", **filtros) -> list[dict]:
        """filtros: parte_id, situacao (abertas|recebidas|todas), venc_de, venc_ate, rec_de, rec_ate, documento, origem_id, obs_venda."""
        q = {"tipo": tipo, **{k: ("1" if v is True else v) for k, v in filtros.items() if v not in (None, "", False)}}
        return self._chamar(f"/api/contas/lista?{urllib.parse.urlencode(q)}")

    def conta(self, titulo_id: int) -> dict:
        return self._chamar(f"/api/contas/titulo?id={int(titulo_id)}")

    def itens_da_conta(self, titulo_id: int) -> dict:
        return self._chamar(f"/api/contas/itens?id={int(titulo_id)}")

    def resumo_contas(self, parte_id: int, tipo: str = "receber") -> dict:
        return self._chamar(f"/api/contas/resumo?tipo={tipo}&parte_id={int(parte_id)}")

    def salvar_conta(self, tipo: str, dados: dict, titulo_id: int | None = None) -> int:
        return self._chamar("/api/contas/salvar", "POST", {"tipo": tipo, **dados, **({"id": titulo_id} if titulo_id else {})})["id"]

    def excluir_conta(self, titulo_id: int) -> None:
        self._chamar("/api/contas/excluir", "POST", {"id": int(titulo_id)})

    def calcular_conta(self, titulo_id: int, data: str = "", desconto: float = 0.0, juro_mensal=None) -> dict:
        q = {"titulo_id": int(titulo_id), "desconto": desconto, **({"data": data} if data else {}),
             **({"juro_mensal": juro_mensal} if juro_mensal is not None else {})}
        return self._chamar(f"/api/contas/calcular?{urllib.parse.urlencode(q)}")

    def baixar_conta(self, titulo_id: int, valor: float, data: str = "", desconto: float = 0.0,
                     restante: str | None = None, juro_mensal=None, forma: str | None = None, caixa_id=None) -> dict:
        corpo = {"titulo_id": int(titulo_id), "valor": valor, "desconto": desconto,
                 **({"forma": forma} if forma else {}), **({"caixa_id": caixa_id} if caixa_id else {}),
                 **({"juro_mensal": juro_mensal} if juro_mensal is not None else {}),
                 **({"data": data} if data else {}), **({"restante": restante} if restante else {})}
        return self._chamar("/api/contas/receber-titulo", "POST", corpo)

    def cancelar_conta(self, titulo_id: int, motivo: str = "") -> None:
        self._chamar("/api/contas/cancelar", "POST", {"titulo_id": int(titulo_id), "motivo": motivo})

    def estornar_conta(self, titulo_id: int) -> None:
        self._chamar("/api/contas/estornar", "POST", {"titulo_id": int(titulo_id)})

    def parcelar_contas(self, tipo: str, parte_id: int, valor: float, parcelas: int, prazo: int, intervalo: int,
                        data: str = "", documento: str = "", juro_mensal: float = 0.0, lista=None) -> list[int]:
        return self._chamar("/api/contas/parcelar", "POST", {"lista": [{"vencimento": v, "valor": x} for v, x in (lista or [])],
            "tipo": tipo, "parte_id": parte_id, "valor": valor, "parcelas": parcelas, "prazo": prazo,
            "intervalo": intervalo, "juro_mensal": juro_mensal, **({"data": data} if data else {}),
            **({"documento": documento} if documento else {})})["ids"]

    def juro_em_lote(self, tipo: str, juro: float, parte_id=None, venc_de: str = "", venc_ate: str = "") -> int:
        return self._chamar("/api/contas/juro-lote", "POST", {
            "tipo": tipo, "juro": juro, **({"parte_id": parte_id} if parte_id else {}),
            **({"venc_de": venc_de} if venc_de else {}), **({"venc_ate": venc_ate} if venc_ate else {})})["alterados"]

    def contas_da_parte(self, parte_id: int, tipo: str = "receber", quitadas: bool = False) -> list[dict]:
        return self._chamar(f"/api/contas/parte?tipo={tipo}&parte_id={int(parte_id)}" + ("&quitadas=1" if quitadas else ""))

    # ---------- fabricantes, grupos, promoções, inventário ----------
    # ----- bancário -----
    def contas_bancarias(self, ativas: bool = False) -> list[dict]:
        return self._chamar("/api/bancario/contas" + ("?ativas=1" if ativas else ""))

    def salvar_conta_bancaria(self, dados: dict) -> int:
        return self._chamar("/api/bancario/contas", "POST", dados)["id"]

    def excluir_conta_bancaria(self, conta_id: int) -> None:
        self._chamar("/api/bancario/contas/excluir", "POST", {"id": conta_id})

    def extrato_bancario(self, conta_id: int, inicio: str, fim: str) -> dict:
        return self._chamar(f"/api/bancario/extrato?conta={int(conta_id)}&inicio={inicio}&fim={fim}")

    def lancar_bancario(self, conta_id: int, tipo: str, valor, descricao: str, data: str, documento: str = "",
                        vencimento: str = "", compensacao: str = "") -> int:
        return self._chamar("/api/bancario/lancar", "POST", {"conta": conta_id, "tipo": tipo, "valor": valor,
                                                             "descricao": descricao, "data": data, "documento": documento,
                                                             "vencimento": vencimento or None, "compensacao": compensacao or None})["id"]

    def importar_texto(self, tipo: str, texto: str, gravar: bool = False, atualizar: bool = False) -> dict:
        normal, self.timeout = self.timeout, 900  # arquivo grande num computador fraco leva minutos
        try:
            return self._chamar("/api/importar-texto", "POST", {"tipo": tipo, "texto": texto, "gravar": gravar, "atualizar": atualizar})
        finally:
            self.timeout = normal

    def extrato_ofx(self, arquivo: bytes, conta_id: int = 0, chaves: list[str] | None = None) -> dict:
        import base64
        return self._chamar("/api/bancario/ofx", "POST", {"arquivo": base64.b64encode(arquivo).decode(), "conta": conta_id, "chaves": chaves})

    def compensar_bancario(self, movimento_id: int, data: str = "", estornar: bool = False) -> str | None:
        return self._chamar("/api/bancario/compensar", "POST", {"id": movimento_id, "data": data, "estornar": estornar})["compensacao"]

    def alterar_bancario(self, movimento_id: int, **dados) -> None:
        self._chamar("/api/bancario/alterar", "POST", {"id": movimento_id, **dados})

    def cancelar_bancario(self, movimento_id: int, desfazer: bool = False) -> int:
        return self._chamar("/api/bancario/cancelar", "POST", {"id": movimento_id, "desfazer": desfazer})["lancamentos"]

    def origem_bancaria(self, movimento_id: int) -> dict:
        return self._chamar(f"/api/bancario/origem?id={int(movimento_id)}")

    def cancelados_bancario(self) -> list[dict]:
        return self._chamar("/api/bancario/cancelados")

    def consulta_bancaria(self, **filtros) -> list[dict]:
        """filtros: pendentes=True, ate, conta_id, texto, de, valor_min, valor_max."""
        q = {k: ("1" if v is True else v) for k, v in filtros.items() if v not in (None, "", False)}
        return self._chamar("/api/bancario/consulta" + (f"?{urllib.parse.urlencode(q)}" if q else ""))

    def transferir_bancario(self, origem: int, destino: int, valor, data: str, descricao: str = "") -> list[int]:
        return self._chamar("/api/bancario/transferir", "POST", {"origem": origem, "destino": destino, "valor": valor,
                                                                 "data": data, "descricao": descricao})["ids"]

    def excluir_movimento_bancario(self, movimento_id: int) -> int:
        return self._chamar("/api/bancario/excluir", "POST", {"id": movimento_id})["apagados"]

    @staticmethod
    def _base_lista(tipo: str) -> str:
        return "/api/listas-pessoas" if tipo in ("profissao", "grupo_pessoa", "localidade", "pais") else "/api/classificacoes"

    def classificacoes(self, tipo: str) -> list[dict]:
        return self._chamar(f"{self._base_lista(tipo)}?tipo={tipo}")

    def localidade_uf(self, nome: str, uf: str) -> dict:
        return self._chamar("/api/listas-pessoas/uf", "POST", {"nome": nome, "uf": uf})

    def classificacao_nova(self, tipo: str, nome: str) -> str:
        return self._chamar(self._base_lista(tipo), "POST", {"tipo": tipo, "nome": nome})["nome"]

    def classificacao_renomear(self, tipo: str, antigo: str, novo: str) -> int:
        return self._chamar(self._base_lista(tipo) + "/renomear", "POST", {"tipo": tipo, "antigo": antigo, "novo": novo})["produtos"]

    def classificacao_excluir(self, tipo: str, nome: str) -> int:
        return self._chamar(self._base_lista(tipo) + "/excluir", "POST", {"tipo": tipo, "nome": nome})["produtos"]

    def promocoes(self) -> list[dict]:
        return self._chamar("/api/promocoes")

    def produtos_em_lote(self, acao: str, valor: float, alvo: str = "", grupo: str = "", fabricante: str = "",
                         contem: str = "") -> int:
        """acao: precos (valor = % de reajuste; alvo custo/venda/ambos) ou comissao (valor = taxa %)."""
        return self._chamar("/api/produtos/lote", "POST", {"acao": acao, "valor": valor, "alvo": alvo, "grupo": grupo,
                                                           "fabricante": fabricante, "contem": contem})["produtos"]

    def promocao_aplicar(self, desconto: float, inicio: str, fim: str, grupo: str = "", fabricante: str = "", ids=None,
                         tabela_id=None) -> int:
        return self._chamar("/api/promocoes", "POST", {"desconto": desconto, "inicio": inicio, "fim": fim, "grupo": grupo,
                                                       "fabricante": fabricante, "ids": ids or [], "tabela_id": tabela_id})["produtos"]

    def promocao_produto(self, produto_id: int, inicio: str, fim: str, preco=None, desconto=None, tabela_id=None, promocao_id=None) -> dict:
        return self._chamar("/api/promocoes/produto", "POST", {"produto_id": produto_id, "inicio": inicio, "fim": fim,
                                                                "preco": preco, "desconto": desconto, "tabela_id": tabela_id, "promocao_id": promocao_id})

    def promocao_encerrar(self, grupo: str = "", fabricante: str = "", ids=None, tabela_id=None, promocao_ids=None) -> int:
        """tabela_id: vazio = de todas as tabelas; 0 = só as do preço normal."""
        return self._chamar("/api/promocoes/encerrar", "POST", {"grupo": grupo, "fabricante": fabricante, "ids": ids or [], "tabela_id": tabela_id,
                                                                 "promocao_ids": promocao_ids or []})["produtos"]

    def inventarios(self) -> list[dict]:
        return self._chamar("/api/inventarios")

    def conferencias(self) -> list[dict]:
        return self._chamar("/api/conferencias")

    def conferencia(self, conferencia_id: int) -> dict:
        return self._chamar(f"/api/conferencias?id={int(conferencia_id)}")

    def conferencia_nova(self, tipo: str, numero: int) -> int:
        return self._chamar("/api/conferencias", "POST", {"tipo": tipo, "numero": numero})["id"]

    def conferencia_acao(self, conferencia_id: int, acao: str, **dados) -> dict:
        """acao: contar (codigo), reiniciar, concluir, estornar, observar (texto), excluir."""
        return self._chamar("/api/conferencias/acao", "POST", {"id": conferencia_id, "acao": acao, **dados})

    def inventario(self, inv: int, diferencas: bool = False, busca: str = "", limite: int = 2000) -> dict:
        consulta = urllib.parse.urlencode({"id": inv, "busca": busca, "limite": limite, **({"diferencas": 1} if diferencas else {})})
        return self._chamar(f"/api/inventarios?{consulta}")

    def inventario_abrir(self, descricao: str, grupo: str = "", fabricante: str = "") -> int:
        return self._chamar("/api/inventarios", "POST", {"descricao": descricao, "grupo": grupo, "fabricante": fabricante})["id"]

    def inventario_contar(self, inv: int, produto_id: int, contado, somar: bool = False):
        return self._chamar("/api/inventarios/contar", "POST", {"inventario_id": inv, "produto_id": produto_id,
                                                                 "contado": contado, "somar": somar})["contado"]

    def inventario_concluir(self, inv: int, zerar: bool = False) -> dict:
        return self._chamar("/api/inventarios/concluir", "POST", {"inventario_id": inv, "zerar_nao_contados": zerar})

    def inventario_estornar(self, inv: int) -> dict:
        return self._chamar("/api/inventarios/estornar", "POST", {"inventario_id": inv})

    def inventario_cancelar(self, inv: int) -> None:
        self._chamar("/api/inventarios/cancelar", "POST", {"inventario_id": inv})

    # ---------- conciliação de cartões ----------
    def cartoes(self, mes: str = "", forma: str = "", situacao: str = "todos") -> dict:
        return self._chamar(f"/api/cartoes?{urllib.parse.urlencode({'mes': mes, 'forma': forma, 'situacao': situacao})}")

    def cartoes_meses(self, meses: int = 12) -> list[dict]:
        return self._chamar(f"/api/cartoes?visao=meses&meses={int(meses)}")

    def cartoes_receber(self, ids=None, mes: str = "", forma: str = "", ate: str = "") -> int:
        return self._chamar("/api/cartoes/receber", "POST", {"ids": ids or [], "mes": mes, "forma": forma, "ate": ate})["marcados"]

    def cartoes_sem_plano(self) -> list[dict]:
        return self._chamar("/api/cartoes/sem-plano")

    def resolver_cartoes_sem_plano(self, pagamentos: list[dict], bandeira_id: int, administradora_id: int | None = None) -> int:
        return self._chamar("/api/cartoes/sem-plano", "POST", {"pagamentos": pagamentos, "bandeira_id": bandeira_id,
                                                               "administradora_id": administradora_id})["resolvidos"]

    def cartoes_desfazer(self, ids) -> int:
        return self._chamar("/api/cartoes/desfazer", "POST", {"ids": ids})["desfeitos"]

    def tabelas_preco(self, so_ativas: bool = False) -> list[dict]:
        return self._chamar("/api/tabelas-preco" + ("?ativas=1" if so_ativas else ""))

    def tabela_preco(self, tabela_id: int) -> dict:
        return self._chamar(f"/api/tabelas-preco?id={int(tabela_id)}")

    def salvar_tabela_preco(self, nome: str, ajuste_pct: float, tabela_id: int | None = None, ativo: bool = True) -> int:
        return self._chamar("/api/tabelas-preco", "POST", {"id": tabela_id, "nome": nome, "ajuste_pct": ajuste_pct,
                                                              "ativo": ativo})["id"]

    def definir_precos_tabela(self, tabela_id: int, precos: dict) -> int:
        return self._chamar("/api/tabelas-preco/precos", "POST", {"id": tabela_id, "precos": precos})["alterados"]

    def excluir_tabela_preco(self, tabela_id: int) -> None:
        self._chamar("/api/tabelas-preco/excluir", "POST", {"id": tabela_id})

    def _lista(self, caminho: str, **filtros) -> list[dict]:
        """Lista de movimento com os filtros que vierem preenchidos (texto, campo, de, ate, abertas, tipo)."""
        q = urllib.parse.urlencode({k: v for k, v in filtros.items() if v})
        return self._chamar(caminho + (f"?{q}" if q else ""))

    def compras(self, texto: str = "", abertas: bool = False, campo: str = "", de: str = "", ate: str = "", limite: int = 0) -> list[dict]:
        return self._lista("/api/compras", limite=limite, texto=texto, abertas="1" if abertas else "", campo=campo, de=de, ate=ate)

    def devolucoes(self, texto: str = "", campo: str = "", de: str = "", ate: str = "", limite: int = 0) -> list[dict]:
        return self._lista("/api/devolucoes", limite=limite, texto=texto, campo=campo, de=de, ate=ate)

    def pagar_compra(self, compra_id: int, pagamentos: list[dict], caixa_id: int | None = None) -> dict:
        return self._chamar("/api/compras/pagar", "POST", {"compra_id": compra_id, "pagamentos": pagamentos, "caixa_id": caixa_id})

    def salvar_rascunho(self, id_: str, tela: str, dados: dict) -> None:
        self._chamar("/api/vendas/rascunho", "POST", {"id": id_, "tela": tela, "dados": dados})

    def apagar_rascunho(self, id_: str) -> None:
        self._chamar("/api/vendas/rascunho/apagar", "POST", {"id": id_})

    def rascunhos(self, tela: str = "") -> list[dict]:
        return self._chamar(f"/api/vendas/rascunhos?tela={tela}")["rascunhos"]

    # ---------- primeiros passos (loja nova) ----------
    def primeiros_passos(self) -> dict:
        return self._chamar("/api/primeiros-passos")

    def primeiros_passos_gravar(self, dados: dict, fim: bool = False) -> dict:
        return self._chamar("/api/primeiros-passos", "POST", {"dados": dados, "fim": fim})

    # ---------- ramo da loja ----------
    def ramo(self, tudo: bool = False) -> dict:
        return self._chamar("/api/ramo" + ("?tudo=1" if tudo else ""))

    def ramo_escolher(self, corpo: dict) -> dict:
        return self._chamar("/api/ramo", "POST", corpo)

    def ramo_salvar_campo(self, corpo: dict) -> int:
        return self._chamar("/api/ramo/campos", "POST", corpo)["id"]

    def ramo_excluir_campo(self, campo_id: int) -> None:
        self._chamar("/api/ramo/campos/excluir", "POST", {"id": campo_id})

    def ramo_valores(self, onde: str, dono: int) -> dict:
        return self._chamar(f"/api/ramo/valores?onde={onde}&id={int(dono)}")["valores"]

    def ramo_gravar(self, onde: str, dono: int, valores: dict) -> None:
        self._chamar("/api/ramo/valores", "POST", {"onde": onde, "id": dono, "extras": valores})

    def ramo_pedir(self, texto: str) -> int:
        return self._chamar("/api/ramo/pedir", "POST", {"texto": texto})["id"]

    def ramo_pedido_feito(self, pedido_id: int) -> None:
        self._chamar("/api/ramo/pedir/feito", "POST", {"id": pedido_id})

    def nova_unidade(self, sigla: str) -> list[str]:
        return self._chamar("/api/produtos/unidades", "POST", {"sigla": sigla})["unidades"]

    def importar_compra_ler(self, nome: str = "", dados: bytes | None = None, texto: str | None = None,
                            fornecedor_id: int | None = None) -> dict:
        """Lê o XML da NF-e, a planilha/lista ou o texto colado; devolve os itens com o produto achado (ou as sugestões)."""
        import base64
        corpo = {"nome": nome, "fornecedor_id": fornecedor_id}
        if texto is not None:
            corpo["texto"] = texto
        else:
            corpo["conteudo"] = base64.b64encode(dados or b"").decode()
        return self._chamar("/api/compras/importar/ler", "POST", corpo)

    def importar_compra_gravar(self, corpo: dict) -> dict:
        return self._chamar("/api/compras/importar/gravar", "POST", corpo)

    def compra(self, compra_id: int) -> dict:
        return self._chamar(f"/api/compras?id={int(compra_id)}")

    def comprar(self, fornecedor_id: int | None, itens: list, data: str | None = None, parcelas: int = 1,
                documento: str = "", observacoes: str = "", chave: str | None = None, data_emissao: str | None = None,
                frete: float = 0, outros: float = 0, concluir: bool = True, pagamentos: list[dict] | None = None,
                caixa_id: int | None = None, compra_id: int | None = None) -> dict:
        """itens: (produto_id, quantidade, preço[, embalagem]) ou dicionários com conversao, desconto, ipi, st e icms."""
        def item(i):
            if isinstance(i, dict):
                return i
            return {"produto_id": i[0], "quantidade": i[1], "custo": i[2], "embalagem": i[3] if len(i) > 3 else None}
        return self._chamar("/api/compras", "POST", {
            "fornecedor_id": fornecedor_id, "data": data, "parcelas": parcelas, "documento": documento,
            "observacoes": observacoes, "chave": chave, "data_emissao": data_emissao, "frete": frete, "outros": outros,
            "concluir": concluir, "caixa_id": caixa_id, "compra_id": compra_id,
            **({"pagamentos": pagamentos} if pagamentos is not None else {}), "itens": [item(i) for i in itens]})

    def estornar_compra(self, compra_id: int, caixa_id: int | None = None, com_transporte: bool = False) -> list[str]:
        return self._chamar("/api/compras/estornar", "POST", {"compra_id": compra_id, "caixa_id": caixa_id,
                                                              "com_transporte": com_transporte}).get("avisos", [])

    def salvar_transporte(self, compra_id: int, modalidade: int, transportador_id: int | None = None) -> dict | None:
        return self._chamar("/api/compras/transporte", "POST", {"compra_id": compra_id, "modalidade": modalidade,
                                                                "transportador_id": transportador_id})["transporte"]

    def concluir_transporte(self, compra_id: int, pagamentos: list[dict], caixa_id: int | None = None) -> dict:
        return self._chamar("/api/compras/transporte/concluir", "POST", {"compra_id": compra_id, "pagamentos": pagamentos, "caixa_id": caixa_id})

    def estornar_transporte(self, compra_id: int, caixa_id: int | None = None) -> list[str]:
        return self._chamar("/api/compras/transporte/estornar", "POST", {"compra_id": compra_id, "caixa_id": caixa_id})["avisos"]

    def descartar_orcamento(self, venda_id: int) -> None:
        self._chamar("/api/vendas/descartar", "POST", {"venda_id": venda_id})

    def vendas(self, texto: str = "", de: str = "", ate: str = "", abertas: bool = False, campo: str = "", limite: int = 0) -> list[dict]:
        return self._lista("/api/vendas", limite=limite, texto=texto, de=de, ate=ate, abertas="1" if abertas else "", campo=campo)

    def contar_vendas(self) -> dict:
        return self._chamar("/api/vendas/contagem")

    def venda(self, venda_id: int) -> dict:
        return self._chamar(f"/api/vendas?id={int(venda_id)}")

    def navegar_venda(self, atual: int | None, direcao: str) -> int | None:
        consulta = urllib.parse.urlencode({"direcao": direcao, **({"id": int(atual)} if atual else {})})
        return self._chamar(f"/api/vendas/navegar?{consulta}")["id"]

    def estornar_venda(self, venda_id: int) -> dict:
        """Traz em `maquininha` os pagamentos feitos nela que ainda podem ser devolvidos."""
        return self._chamar("/api/vendas/estornar", "POST", {"venda_id": venda_id})

    def observacoes_da_venda(self, venda_id: int, observacoes: str) -> None:
        self._chamar("/api/vendas/observacoes", "POST", {"venda_id": venda_id, "observacoes": observacoes})

    def ajustar_estoque(self, produto_id: int, estoque: float, motivo: str = "") -> dict:
        return self._chamar("/api/produtos/estoque", "POST", {"produto_id": produto_id, "estoque": estoque, "motivo": motivo})

    def unificar_pessoas(self, manter: int, excluir: int) -> dict:
        return self._chamar("/api/pessoas/unificar", "POST", {"manter": manter, "excluir": excluir})

    def vincular_vendedor(self, vendedor_id: int | None, clientes: list[int]) -> int:
        return self._chamar("/api/clientes/vincular-vendedor", "POST", {"vendedor_id": vendedor_id, "clientes": clientes})["clientes"]

    def produtos_do_vendedor(self, vendedor_id: int) -> list[int]:
        return self._chamar(f"/api/produtos/do-vendedor?vendedor_id={int(vendedor_id)}")["produtos"]

    def vincular_produtos(self, vendedor_id: int, vincular: list[int], desvincular: list[int]) -> dict:
        return self._chamar("/api/produtos/do-vendedor", "POST", {"vendedor_id": vendedor_id, "vincular": vincular, "desvincular": desvincular})

    def produtos_parados(self, filtro: str = "recente", dias: int = 365) -> list[dict]:
        return self._chamar(f"/api/produtos/parados?filtro={filtro}&dias={int(dias)}")

    def desativar_produtos(self, produtos: list[int]) -> int:
        return self._chamar("/api/produtos/desativar", "POST", {"produtos": produtos})["produtos"]

    def criar_codigos_barras(self) -> int:
        return self._chamar("/api/produtos/criar-codigos-barras", "POST", {})["produtos"]

    def zerar_estoque(self, grupo: str = "", fabricante: str = "", tudo: bool = False) -> int:
        return self._chamar("/api/produtos/zerar-estoque", "POST", {"grupo": grupo, "fabricante": fabricante, "tudo": tudo})["produtos"]

    # --- cadastros genéricos (clientes, fornecedores, vendedores, produtos)
    def codigos(self, tipo: str, busca: str = "") -> list[dict]:
        from urllib.parse import quote
        return self._chamar(f"/api/codigos?tipo={tipo}&busca={quote(busca)}")

    def produto_consulta(self, tipo: str, produto_id: int | None = None, limite: int = 200) -> list[dict]:
        """tipo: vendas (últimas vendas), compras (últimas compras), movimentacao (movimentação de estoque) ou manual (alterações manuais)."""
        return self._chamar(f"/api/produtos/consulta?tipo={tipo}&produto_id={int(produto_id or 0)}&limite={int(limite)}")

    def salvar_codigo(self, tipo: str, dados: dict, antigo: str | None = None) -> str:
        return self._chamar("/api/codigos", "POST", {"tipo": tipo, "dados": dados, "antigo": antigo})["codigo"]

    def excluir_codigo(self, tipo: str, codigo: str) -> None:
        self._chamar("/api/codigos", "POST", {"tipo": tipo, "codigo": codigo, "excluir": True})

    def vendedor_externo(self, vendedor_id: int) -> dict:
        return self._chamar(f"/api/vendedor-externo?vendedor={int(vendedor_id)}")

    def exportar_vendedor(self, vendedor_id: int, opcoes: dict, senha: str = "") -> dict:
        return self._chamar("/api/vendedor-externo/exportar", "POST", {"vendedor_id": vendedor_id, "opcoes": opcoes, "senha": senha})

    def importar_vendedor(self, conteudo: str) -> dict:
        return self._chamar("/api/vendedor-externo/importar", "POST", {"conteudo": conteudo})

    def vendas_importadas(self) -> list[dict]:
        return self._chamar("/api/vendas/importadas")

    def consulta_sql(self, sql: str, valores: dict, limite: int = 1000) -> dict:
        return self._chamar("/api/consulta-sql", "POST", {"sql": sql, "valores": valores, "limite": limite})

    def ajustar_geradores(self) -> list[dict]:
        return self._chamar("/api/ajustar-geradores", "POST", {})["ajustados"]

    def filtro_sql(self, tela: str, expressao: str) -> list[int]:
        return self._chamar("/api/filtro-sql", "POST", {"tela": tela, "expressao": expressao})["ids"]

    def listar(self, tabela: str) -> list[dict]:
        return self._chamar(f"/api/{tabela}")

    def criar(self, tabela: str, dados: dict) -> int:
        return self._chamar(f"/api/{tabela}", "POST", dados)["id"]

    def atualizar(self, tabela: str, id_: int, dados: dict, era: dict | None = None) -> None:
        """era: a ficha como foi aberta (o servidor recusa se outro computador mudou o cadastro nesse meio tempo)."""
        try:
            self._chamar(f"/api/{tabela}/atualizar", "POST", {**dados, "id": id_} | ({"_era": era} if era else {}))
        except ErroApi as e:
            if not era or "desconhecido(s): _era" not in str(e):  # servidor ainda na versão anterior
                raise
            self._chamar(f"/api/{tabela}/atualizar", "POST", {**dados, "id": id_})

    def excluir(self, tabela: str, id_: int) -> None:
        self._chamar(f"/api/{tabela}/excluir", "POST", {"id": id_})

    def vendedores(self) -> list[dict]:
        return self.listar("vendedores")

    # --- perdas, consumo interno e doações
    def baixas(self, tipo: str = "", texto: str = "", campo: str = "", de: str = "", ate: str = "") -> list[dict]:
        return self._lista("/api/baixas", tipo=tipo, texto=texto, campo=campo, de=de, ate=ate)

    def registrar_baixa(self, tipo: str, itens: list[tuple[int, float]], motivo: str = "", destinatario: str = "",
                        observacoes: str = "", chave: str | None = None, data: str = "") -> int:
        return self._chamar("/api/baixas", "POST", {
            "tipo": tipo, "data": data, "motivo": motivo, "destinatario": destinatario, "observacoes": observacoes, "chave": chave,
            "itens": [{"produto_id": p, "quantidade": q} for p, q in itens]})["id"]

    def baixa(self, baixa_id: int) -> dict:
        return self._chamar(f"/api/baixas/detalhe?id={int(baixa_id)}")

    def observacoes_da_baixa(self, baixa_id: int, observacoes: str) -> None:
        self._chamar("/api/baixas/observacoes", "POST", {"baixa_id": baixa_id, "observacoes": observacoes})

    def observacoes_da_devolucao(self, devolucao_id: int, observacoes: str) -> None:
        self._chamar("/api/devolucoes/observacoes", "POST", {"devolucao_id": devolucao_id, "observacoes": observacoes})

    def observacoes_da_compra(self, compra_id: int, observacoes: str) -> None:
        self._chamar("/api/compras/observacoes", "POST", {"compra_id": compra_id, "observacoes": observacoes})

    def estornar_baixa(self, baixa_id: int) -> None:
        self._chamar("/api/baixas/estornar", "POST", {"baixa_id": baixa_id})

    def avisos_venda(self, cliente_id: int | None, produto_ids: list[int]) -> list[str]:
        return self._chamar("/api/vendas/avisos", "POST", {"cliente_id": cliente_id, "produto_ids": produto_ids})


def _obs_nas_contas() -> bool:
    """Configurações locais > Vendas > Gravar observações em contas a receber."""
    try:
        from opensac_terminal.opcoes_locais import opcao
        return bool(opcao("ven_obs_contas"))
    except ImportError:  # sem tkinter (testes)
        return False


def _titulo_etiqueta() -> str:
    from opensac_terminal.opcoes_locais import opcao
    return str(opcao("prod_titulo_etiqueta") or "")


def _sem_acentos() -> dict:
    """Configurações locais > Relatórios > Substituir caracteres acentuados (relatórios e pedidos em PDF)."""
    from opensac_terminal.opcoes_locais import opcao
    return {"sem_acentos": "1"} if opcao("rel_sem_acentos") else {}


def _opcoes_form(tipo: str) -> str:
    """Configurações locais > Duplicata / Promissória, como parâmetros do PDF."""
    from urllib.parse import urlencode

    from opensac_terminal.opcoes_locais import opcao
    if tipo == "duplicata":
        return "&" + urlencode({"condicao1": opcao("dup_condicao1") or "", "condicao2": opcao("dup_condicao2")})
    from opensac_terminal.opcoes_locais import papel_escolhido
    if tipo == "promissoria":
        return "&" + urlencode({"praca": opcao("prom_praca"), "modelo": opcao("prom_modelo"), "numeracao": opcao("prom_numeracao"),
                                "papel": papel_escolhido("prom"), "dx": opcao("prom_dx"), "dy": opcao("prom_dy")})
    if tipo == "carne":
        return "&" + urlencode({"modelo": opcao("car_modelo"), "papel": papel_escolhido("car"), "dx": opcao("car_dx"),
                                "dy": opcao("car_dy")})
    if tipo == "recibo":
        papel = papel_escolhido("rec")
        return "&" + urlencode({"papel": papel}) if papel else ""
    return ""
