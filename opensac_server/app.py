"""OpenSAC-Server: API HTTP leve (só biblioteca padrão) sobre o banco do OpenSAC-Core.

- Escuta em 127.0.0.1 por padrão. Para a rede local use --host 0.0.0.0; para acesso
  de fora, exponha por túnel ou VPN (o servidor não precisa saber qual).
- Todo endpoint, exceto /api/login, exige o cabeçalho Authorization: Bearer <token>.
- Cada rota exige uma permissão do papel do usuário (menor privilégio).
- Ações importantes e tentativas negadas vão para a trilha de auditoria.
- O banco nunca é entregue: a API só devolve os dados que cada endpoint expõe.
- Com --cert e --key o servidor fala HTTPS (TLS 1.3).
"""
import argparse
import base64
import contextlib
import json
import os
import secrets
import sqlite3
import ssl
import threading
import time
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from opensac_core import (
    acesso,
    backup,
    configuracao,
    copia_terminal,
    logo,
    notificacoes,
    primeiros_passos,
    promocoes,
    seguranca,
    servicos,
    tecnobyte,
    usuarios,
)
from opensac_core.db import conectar
from opensac_core.servicos import ErroNegocio
from opensac_server import entrada, rotas

PASTA_WEB = Path(__file__).parent / "web"
_MANUAL: bytes | None = None  # manual em HTML, gerado na primeira vez que alguém abre
ESTATICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/demo.js": ("demo.js", "text/javascript; charset=utf-8"),
    "/gestao.js": ("gestao.js", "text/javascript; charset=utf-8"),
    "/icones.js": ("icones.js", "text/javascript; charset=utf-8"),
    "/ponte.js": ("ponte.js", "text/javascript; charset=utf-8"),
    "/copias.js": ("copias.js", "text/javascript; charset=utf-8"),
    "/ramo.js": ("ramo.js", "text/javascript; charset=utf-8"),
    "/passos.js": ("passos.js", "text/javascript; charset=utf-8"),
    "/sozinho.js": ("sozinho.js", "text/javascript; charset=utf-8"),
    "/mais.js": ("mais.js", "text/javascript; charset=utf-8"),
    "/ferramentas.js": ("ferramentas.js", "text/javascript; charset=utf-8"),
    "/telagrande.js": ("telagrande.js", "text/javascript; charset=utf-8"),
    "/telagrande.css": ("telagrande.css", "text/css; charset=utf-8"),
    "/ajuda_app.js": ("ajuda_app.js", "text/javascript; charset=utf-8"),
    "/logo.png": ("logo.png", "image/png"),
    "/icone.jpg": ("icone.jpg", "image/jpeg"),
    # leitor de código de barras para celulares sem leitor no navegador (iPhone): zxing-wasm, licença MIT/Apache
    "/leitor/leitor.js": ("leitor/leitor.js", "text/javascript; charset=utf-8"),
    "/leitor/zxing_reader.wasm": ("leitor/zxing_reader.wasm", "application/wasm"),
    # leitor de texto da foto da lista de mercadoria (Compras): tesseract.js, licença Apache-2.0; roda no celular
    "/ocr/tesseract.min.js": ("ocr/tesseract.min.js", "text/javascript; charset=utf-8"),
    "/ocr/worker.min.js": ("ocr/worker.min.js", "text/javascript; charset=utf-8"),
    "/ocr/tesseract-core-simd-lstm.wasm.js": ("ocr/tesseract-core-simd-lstm.wasm.js", "text/javascript; charset=utf-8"),
    "/ocr/tesseract-core-lstm.wasm.js": ("ocr/tesseract-core-lstm.wasm.js", "text/javascript; charset=utf-8"),
    "/ocr/por.traineddata.gz": ("ocr/por.traineddata.gz", "application/octet-stream"),
}
ESPERA_NOVIDADE_S = 45           # quanto o pedido de novidade do app fica esperando antes de perguntar de novo
TOKEN_VALIDADE_S = 8 * 3600      # limite absoluto da sessão
TOKEN_OCIOSO_S = 30 * 60         # sessão sem uso por 30 minutos expira
MAX_TENTATIVAS = 5
MAX_TENTATIVAS_IP = 20           # mesmo computador tentando vários logins (adivinhação em massa)
JANELA_TENTATIVAS_S = 300
MAX_CORPO = 1024 * 1024  # venda com milhares de itens cabe
MAX_CORPO_LOGO = 2 * 1024 * 1024  # só a rota da logo (exige permissão de configurar), duas imagens em base64
MAX_CORPO_ARQUIVO = 4 * 1024 * 1024  # nota fiscal (XML) ou lista de mercadoria importada nas compras
MAIORES = {"/api/empresa/logo": MAX_CORPO_LOGO, "/api/compras/importar/ler": MAX_CORPO_ARQUIVO,
           "/api/compras/importar/gravar": MAX_CORPO_ARQUIVO, "/api/importar-texto": MAX_CORPO_ARQUIVO}
# Conferir e gravar são dois passos. Com dois aparelhos no mesmo instante, os dois conferiam antes de qualquer um gravar: vendia além
# do estoque e devolvia a mesma mercadoria duas vezes. Por isso cada gravação espera a anterior. Ficam fora as que falam com a
# internet, com a impressora ou com o Tecnobyte (podem demorar e não mexem em estoque nem em dinheiro daqui, ou têm trava própria).
SEM_FILA = ("/api/tef/", "/api/boletos/registrar", "/api/boletos/conciliar", "/api/boletos/vencimento", "/api/boletos/cancelar",
            "/api/backup", "/api/tecnobyte", "/api/imprimir", "/api/impressoras/", "/api/notificacoes/", "/api/remoto/",
            "/api/consulta-sql", "/api/filtro-sql", "/api/compras/importar/ler", "/api/vendedor-externo/", "/api/layouts/teste")
ESPERA_FILA_S = 60
MAX_CORPO_COPIA = 64 * 1024 * 1024  # só terminal autorizado: uma compra ou inventário enorme feito com o servidor desligado
TEMPO_LIMITE_CONEXAO_S = 15      # corta conexões lentas (ataque slowloris)

class Sessao:
    __slots__ = ("expira", "login", "papel", "ultimo_uso", "permissoes", "desconto_max", "canal")

    def __init__(self, login: str, papel: str, permissoes=None, desconto_max=None, canal: str = "terminal"):
        self.login, self.papel, self.canal = login, papel, canal
        self.permissoes = permissoes if permissoes is not None else seguranca.permissoes_efetivas(papel)
        self.desconto_max = desconto_max
        agora = time.time()
        self.expira, self.ultimo_uso = agora + TOKEN_VALIDADE_S, agora


APPS_OFICIAIS = {"https://opensac.web.app", "https://opensac.firebaseapp.com",
                 "https://opensac-8f480.web.app", "https://opensac-8f480.firebaseapp.com"}  # app de celular publicado pelo projeto: vale para toda loja
CACHE_ACESSO_S = 5
CACHE_ORIGENS_S = 30  # releitura dos endereços do app de fora (pwa_origens)


class Estado:
    """Sessões e contagem de tentativas de login, em memória (reiniciar o servidor desloga todos)."""

    def __init__(self, caminho_banco: str):
        self.caminho_banco = caminho_banco
        self.sessoes: dict[str, Sessao] = {}
        self.falhas: dict[str, list[float]] = {}
        self.trava = threading.Lock()
        self.fila = threading.Lock()  # uma gravação por vez: ver SEM_FILA
        self._origens: tuple[float, set[str]] = (0.0, set())
        self._acesso: dict[str, tuple[float, dict]] = {}
        self.ponte = tecnobyte.Ponte(caminho_banco)  # Tecnobyte ao vivo (desligado por padrão)
        self.fabrica = sqlite3.Connection
        self.trava_copia: threading.Lock | None = None  # ligada: este servidor atende um terminal na última cópia do banco
        self.copia_de: str | None = None
        self.reiniciar = None  # função que fecha e abre este servidor de novo (só no servidor de verdade: ver main)

    def origens_pwa(self) -> set[str]:
        """Endereços do app de celular hospedado fora (Configurações globais > pwa_origens), relidos a cada 30 s."""
        lido_em, origens = self._origens
        if time.time() - lido_em < CACHE_ORIGENS_S:
            return origens
        con = conectar(self.caminho_banco)
        try:
            origens = set(filter(None, configuracao.obter(con, "pwa_origens").split(","))) | APPS_OFICIAIS
        finally:
            con.close()
        self._origens = (time.time(), origens)
        return origens

    def bloqueado(self, login: str) -> bool:
        agora = time.time()
        with self.trava:
            recentes = [t for t in self.falhas.get(login, []) if agora - t < JANELA_TENTATIVAS_S]
            self.falhas[login] = recentes
            return len(recentes) >= MAX_TENTATIVAS

    def registrar_falha(self, login: str) -> None:
        with self.trava:
            self.falhas.setdefault(login, []).append(time.time())

    def limpar_falhas(self, login: str) -> None:
        with self.trava:
            self.falhas.pop(login, None)

    def bloqueado_ip(self, ip: str) -> bool:
        agora = time.time()
        with self.trava:
            recentes = [t for t in self.falhas.get("@" + ip, []) if agora - t < JANELA_TENTATIVAS_S]
            self.falhas["@" + ip] = recentes
            return len(recentes) >= MAX_TENTATIVAS_IP

    def criar_token(self, login: str, papel: str, permissoes=None, desconto_max=None, canal: str = "terminal") -> str:
        token = secrets.token_urlsafe(32)
        agora = time.time()
        with self.trava:
            # sessões vencidas que ninguém usou mais são limpas aqui (a memória não cresce sem fim)
            for t in [t for t, s in self.sessoes.items() if agora > s.expira or agora - s.ultimo_uso > TOKEN_OCIOSO_S]:
                del self.sessoes[t]
            self.sessoes[token] = Sessao(login, papel, permissoes, desconto_max, canal)
        return token

    def sessao(self, token: str) -> Sessao | None:
        agora = time.time()
        with self.trava:
            s = self.sessoes.get(token)
            if s is None:
                return None
            if agora > s.expira or agora - s.ultimo_uso > TOKEN_OCIOSO_S:
                del self.sessoes[token]
                return None
            s.ultimo_uso = agora
            return s

    def revogar(self, token: str) -> None:
        with self.trava:
            self.sessoes.pop(token, None)

    def acesso_app(self, login: str) -> dict:
        """Horário de acesso do app (lido no máximo a cada 5 s por usuário; liberar/encerrar limpa na hora)."""
        agora = time.time()
        guardado = self._acesso.get(login)
        if guardado and agora - guardado[0] < CACHE_ACESSO_S:
            return guardado[1]
        con = conectar(self.caminho_banco)
        try:
            s = acesso.situacao(con, login)
        finally:
            con.close()
        self._acesso[login] = (agora, s)
        return s

    def vendedor_do_login(self, login: str) -> int | None:
        con = conectar(self.caminho_banco)
        try:
            return usuarios.vendedor_do_login(con, login)
        finally:
            con.close()

    def faltam_primeiros_passos(self, sessao) -> bool:
        """Loja nova: as telas abrem as perguntas iniciais para quem pode configurar."""
        if not seguranca.pode(sessao.permissoes, "configuracoes:editar"):
            return False
        with contextlib.closing(conectar(self.caminho_banco)) as con:
            return primeiros_passos.falta(con)

    def copia_do_tecnobyte(self, sessao) -> dict | None:
        """Só para o app, com a ponte ligada: {"arquivo": cópia pronta ou None, "atualizado_em", "erro", "progresso"}."""
        if sessao.canal != "app":
            return None
        con = conectar(self.caminho_banco)
        try:
            op = tecnobyte.opcoes(con)
        finally:
            con.close()
        if not op["ativo"] or op["mao_dupla"]:  # na mão dupla o banco da loja já é o gêmeo: o app usa tudo
            return None
        s = tecnobyte.situacao(self.caminho_banco)
        return {"arquivo": tecnobyte.copia(self.caminho_banco, op), "na_hora": op["na_hora"], **{k: s.get(k) for k in ("atualizado_em", "erro", "progresso", "mudou_em")}}

    def mao_dupla(self) -> dict | None:
        """Ligada: {"pronta", "erro", "progresso", "mudou_em", "atualizado_em", "esperando"}, para as telas avisarem."""
        d = tecnobyte.mao_dupla(self.caminho_banco)
        if d is None:
            return None
        with contextlib.closing(conectar(self.caminho_banco)) as con:
            return {**{k: v for k, v in d.items() if k != "op"}, "esperando": tecnobyte.esperando_por_la(con)}

    def esquecer_acesso(self, login: str) -> None:
        self._acesso.pop(login, None)

    def revogar_usuario(self, login: str) -> None:
        with self.trava:
            for t in [t for t, s in self.sessoes.items() if s.login == login]:
                del self.sessoes[t]


def criar_servidor(caminho_banco: str, host: str = "127.0.0.1", porta: int = 8080,
                   cert: str | None = None, chave: str | None = None) -> ThreadingHTTPServer:
    estado = Estado(caminho_banco)
    https = bool(cert and chave)

    class Handler(BaseHTTPRequestHandler):
        server_version = "OpenSAC"
        sys_version = ""
        timeout = TEMPO_LIMITE_CONEXAO_S

        def log_message(self, *args):  # sem log de acesso com dados sensíveis
            pass

        # ---------- infraestrutura ----------
        def _origem_pwa(self) -> str | None:
            """O app de fora (ex.: Firebase) só fala com a API se o endereço dele estiver cadastrado."""
            origem = self.headers.get("Origin") or ""
            return origem if origem and origem in estado.origens_pwa() else None

        def _cabecalhos_seguranca(self) -> None:
            origem = self._origem_pwa() if self.path.startswith("/api/") else None
            if origem:  # o login usa o cabeçalho Authorization (sem cookies): nada de credenciais automáticas
                self.send_header("Access-Control-Allow-Origin", origem)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, ngrok-skip-browser-warning")
                self.send_header("Access-Control-Allow-Methods", "GET, POST")
                self.send_header("Access-Control-Max-Age", "600")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            if https:
                self.send_header("Strict-Transport-Security", "max-age=31536000")

        def _responder(self, codigo: int, corpo: dict | list) -> None:
            try:
                dados = json.dumps(corpo, ensure_ascii=False, allow_nan=False).encode()
            except ValueError:  # NaN ou infinito: o app não consegue nem ler a resposta
                codigo, dados = 400, json.dumps({"erro": entrada.GRANDE}, ensure_ascii=False).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Cache-Control", "no-store")
            self._cabecalhos_seguranca()
            try:
                self.end_headers()
                self.wfile.write(dados)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True  # o terminal desistiu de esperar: nada a responder

        def _responder_arquivo(self, arquivo: "rotas.Arquivo") -> None:
            dados = arquivo.dados
            self.send_response(200)
            self.send_header("Content-Type", arquivo.tipo)
            self.send_header("Content-Disposition", f'inline; filename="{arquivo.nome}"')
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Cache-Control", "no-store")
            self._cabecalhos_seguranca()
            self.end_headers()
            self.wfile.write(dados)

        def _ler_json(self, maximo: int = MAX_CORPO) -> dict | None:
            try:
                tamanho = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                self._responder(400, {"erro": "Content-Length inválido"})
                return None
            if tamanho < 0 or tamanho > maximo:
                self._responder(413, {"erro": "corpo grande demais"})
                return None
            try:
                return entrada.ler(self.rfile.read(tamanho))
            except ErroNegocio as e:
                self._responder(400, {"erro": str(e)})
                return None

        def _origem(self) -> str:
            return self.client_address[0]

        def _auditar(self, usuario, acao, detalhe=""):
            con = conectar(estado.caminho_banco)
            try:
                seguranca.registrar_auditoria(con, usuario, acao, detalhe, self._origem())
            finally:
                con.close()

        def _token(self) -> str:
            cabecalho = self.headers.get("Authorization", "")
            return cabecalho[7:] if cabecalho.startswith("Bearer ") else ""

        def _autorizar(self, permissao: str | None) -> Sessao | None:
            """Valida login e permissão. Responde 401/403 e devolve None se negar."""
            sessao = estado.sessao(self._token())
            if sessao is None:
                self._responder(401, {"erro": "sessão inválida ou expirada"})
                return None
            if self.headers.get("X-Autorizacao"):
                sessao = self._autorizacao_de_outro(sessao, permissao)
                if sessao is None:
                    return None
            if sessao.canal == "app" and not seguranca.pode(sessao.permissoes, "usuarios:gerenciar"):
                situacao = estado.acesso_app(sessao.login)
                if not situacao["permitido"]:
                    self._responder(403, {"erro": acesso.mensagem_bloqueio(situacao), "fora_horario": True})
                    return None
            if permissao and not seguranca.pode(sessao.permissoes, permissao):
                self._auditar(sessao.login, "acesso-negado", f"{self.command} {self.path} ({permissao})")
                self._responder(403, {"erro": "você não tem permissão para isso", "autorizacao": True})
                return None
            return sessao

        def _autorizacao_de_outro(self, sessao: Sessao, permissao: str | None) -> Sessao | None:
            """“Autorização requerida”, como no original: outro usuário digita login e senha e libera só este pedido.
            Vale só para esta requisição (nada fica guardado) e vai para a auditoria com os dois nomes."""
            try:
                dados = json.loads(base64.b64decode(self.headers["X-Autorizacao"], validate=True))
                login, senha = str(dados["login"])[:100], str(dados["senha"])[:200]
            except (ValueError, KeyError, TypeError):
                self._responder(400, {"erro": "autorização mal formada"})
                return None
            if estado.bloqueado(login) or estado.bloqueado_ip(self._origem()):
                self._responder(429, {"erro": "muitas tentativas, aguarde alguns minutos"})
                return None
            con = conectar(estado.caminho_banco)
            try:
                if not servicos.autenticar(con, login, senha):
                    estado.registrar_falha(login)
                    estado.registrar_falha("@" + self._origem())
                    seguranca.registrar_auditoria(con, sessao.login, "autorizacao-falhou", f"por {login}: {self.path}", self._origem())
                    self._responder(403, {"erro": "autorização recusada: login ou senha inválidos", "autorizacao": True})
                    return None
                _papel, permissoes, desc_aut, ativo = usuarios.dados_do_login(con, login)
                if not ativo or (permissao and not seguranca.pode(permissoes, permissao)):
                    seguranca.registrar_auditoria(con, sessao.login, "autorizacao-negada", f"por {login}: {self.path}", self._origem())
                    self._responder(403, {"erro": f"{login} também não tem permissão para isso", "autorizacao": True})
                    return None
                estado.limpar_falhas(login)
                seguranca.registrar_auditoria(con, sessao.login, "autorizado-por", f"{login}: {self.command} {self.path}", self._origem())
            finally:
                con.close()
            unida = set(permissoes) | set(sessao.permissoes)
            return Sessao(sessao.login, sessao.papel, unida, desc_aut)  # vale o limite de desconto de quem autorizou

        # ---------- estáticos ----------
        def _estatico(self) -> bool:
            nome = ESTATICOS.get(self.path)
            if nome is None:
                return False
            arquivo, tipo = nome
            dados = (PASTA_WEB / arquivo).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(dados)))
            self._cabecalhos_seguranca()
            if arquivo == "index.html":
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; img-src 'self' data: blob:; media-src 'self' blob:; "
                    "frame-ancestors 'none'",
                )
            self.end_headers()
            self.wfile.write(dados)
            return True

        # ---------- despacho pela tabela de rotas ----------
        def _atender(self, metodo: str) -> None:
            caminho, _, consulta = self.path.partition("?")
            if metodo == "GET" and caminho == "/api/eu":
                sessao = self._autorizar(None)
                if sessao:
                    ponte = estado.copia_do_tecnobyte(sessao)
                    permissoes = sorted(sessao.permissoes) if ponte is None else tecnobyte.so_consulta(sessao.permissoes)
                    self._responder(200, {"login": sessao.login, "papel": sessao.papel, "permissoes": permissoes,
                                          "tecnobyte": ponte and {**ponte, "arquivo": None, "pronta": bool(ponte["arquivo"])},
                                          "mao_dupla": estado.mao_dupla(),
                                          "copia_de": estado.copia_de,
                                          "desconto_max": sessao.desconto_max, "vendedor_id": estado.vendedor_do_login(sessao.login),
                                          "hora": datetime.now().isoformat(timespec="seconds"),  # para conferir o relógio
                                          "canal": sessao.canal,
                                          "primeiros_passos": ponte is None and estado.faltam_primeiros_passos(sessao),
                                          "acesso": estado.acesso_app(sessao.login) if sessao.canal == "app" else None})
                return
            if metodo == "GET" and caminho == "/api/tecnobyte/novidade":  # fica esperando: responde quando algo mudar no Tecnobyte
                if self._autorizar(None):
                    versao = urllib.parse.parse_qs(consulta).get("versao", [""])[0]
                    self._responder(200, {"versao": estado.ponte.esperar(versao, ESPERA_NOVIDADE_S)})
                return
            if metodo == "GET" and caminho == "/api/publico":  # só o nome da empresa, para a tela de login
                con = conectar(estado.caminho_banco)
                try:
                    return self._responder(200, {"empresa": configuracao.obter(con, "empresa_nome"),
                                                 "logo": bool(logo.obter(con, "tela"))})
                finally:
                    con.close()
            if metodo == "GET" and caminho == "/api/publico/logo":
                con = conectar(estado.caminho_banco)
                try:
                    png = logo.obter(con, "tela")
                finally:
                    con.close()
                if not png:
                    return self._responder(404, {"erro": "sem logo"})
                return self._responder_arquivo(rotas.Arquivo(png, "logo.png", "image/png"))
            if metodo == "POST" and caminho == "/api/login":
                return self._login()
            if metodo == "POST" and caminho in ("/api/copia/baixar", "/api/copia/receber"):
                return self._copia_do_terminal(caminho)
            if estado.trava_copia and not copia_terminal.pode_na_copia(metodo, caminho):
                return self._responder(403, {"erro": copia_terminal.AVISO_NAO})
            if estado.trava_copia and metodo == "POST":
                with estado.trava_copia:  # uma gravação por vez: cada uma vira uma operação para mandar ao servidor
                    return self._atender_rota(metodo, caminho, consulta)
            self._atender_rota(metodo, caminho, consulta)

        def _copia_do_terminal(self, caminho: str) -> None:
            """Terminal autorizado (Ferramentas > Trabalhar com o servidor desligado): leva a cópia do banco e entrega o que foi feito nela."""
            if estado.trava_copia or estado.bloqueado_ip(self._origem()):
                return self._responder(429, {"erro": "aguarde alguns minutos"})
            with contextlib.closing(conectar(estado.caminho_banco)) as con:
                terminal = copia_terminal.conferir(con, self.headers.get("X-OpenSAC-Terminal", ""))
            if terminal is None:
                estado.registrar_falha("@" + self._origem())
                return self._responder(401, {"erro": "este terminal não está autorizado a ter a cópia do banco"})
            corpo = self._ler_json(MAX_CORPO_COPIA)
            if corpo is None:
                return
            if caminho == "/api/copia/receber":
                return self._receber_operacao(terminal, corpo)
            if corpo.get("marca") == copia_terminal.marca(estado.caminho_banco):
                return self._responder(200, {"igual": True})
            with contextlib.closing(conectar(estado.caminho_banco)) as con:
                con.execute("UPDATE terminais_copia SET copia_em = ? WHERE id = ?", (datetime.now().isoformat(timespec="seconds"), terminal["id"]))
                con.commit()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self._cabecalhos_seguranca()
            self.end_headers()
            self.close_connection = True
            try:
                copia_terminal.transmitir(estado.caminho_banco, base64.b64decode(corpo.get("resumos") or ""), self.wfile.write)
            except OSError:
                return  # o terminal foi desligado no meio: na próxima vez ele pede de novo

        def _receber_operacao(self, terminal: dict, corpo: dict) -> None:
            dupla = tecnobyte.mao_dupla(estado.caminho_banco)
            if dupla and not dupla["pronta"]:
                return self._responder(503, {"erro": "o servidor ainda está preparando a ligação com o Tecnobyte", "aguarde": True})
            try:
                grupo, forcar = corpo["operacao"], bool(corpo.get("forcar"))
                do_servidor: dict = {}
                fazer = lambda c: copia_terminal.aplicar(c, grupo, terminal, forcar, do_servidor)  # noqa: E731
                if dupla:
                    resposta = estado.ponte.gravar(dupla["op"], fazer)
                else:
                    with estado.fila, contextlib.closing(conectar(estado.caminho_banco)) as con:
                        resposta = fazer(con)
                with contextlib.closing(conectar(estado.caminho_banco)) as con, contextlib.suppress(ErroNegocio, KeyError):
                    copia_terminal.lembrar(con, grupo, do_servidor)
                self._auditar(str(grupo.get("login") or "?")[:100], "feito-com-servidor-desligado",
                              f"{terminal['nome']}, {str(grupo.get('quando'))[:19]}: {str(grupo.get('resumo'))[:200]}")
                self._responder(200, resposta)
            except (tecnobyte.SemLigacao, ErroNegocio, KeyError, ValueError, TypeError, AttributeError, sqlite3.Error) as e:
                if isinstance(e, tecnobyte.SemLigacao) or isinstance(e, sqlite3.OperationalError) and "locked" in str(e):
                    return self._responder(503, {"erro": str(e), "aguarde": True})
                self._responder(409, {"erro": str(e) if isinstance(e, ErroNegocio) else f"operação mal formada: {type(e).__name__}: {e}"[:300]})
            finally:
                rotas.MUDANCAS[0] += 1

        def _atender_rota(self, metodo: str, caminho: str, consulta: str) -> None:
            achada = rotas.ROTAS.get((metodo, caminho))
            if achada is None:
                if self._autorizar(None):  # rota desconhecida: exige login antes de dizer qualquer coisa
                    self._responder(404, {"erro": "não encontrado"})
                return
            permissao, funcao = achada
            sessao = self._autorizar(permissao or None)
            if sessao is None:
                return
            if metodo == "POST" and caminho == "/api/logout":
                estado.revogar(self._token())
                self._auditar(sessao.login, "logout")
                return self._responder(200, {"ok": True})
            corpo = self._ler_json(MAIORES.get(caminho, MAX_CORPO)) if metodo == "POST" else {}
            if corpo is None:
                return
            try:
                query = entrada.ler_consulta({k: v[0] for k, v in urllib.parse.parse_qs(consulta).items()})
            except ErroNegocio as e:
                return self._responder(400, {"erro": str(e)})
            if caminho.startswith(("/api/vendas", "/api/devolucoes", "/api/imprimir")):
                self._numero_definitivo(query, corpo)
            ponte = estado.copia_do_tecnobyte(sessao)
            do_estado, copia = estado, None
            if ponte is not None:
                if metodo == "POST" and not tecnobyte.pode_enviar(caminho):
                    return self._responder(403, {"erro": tecnobyte.AVISO_SO_CONSULTA})
                if metodo == "GET" and not tecnobyte.daqui(caminho) or caminho == "/api/imprimir":
                    if not ponte["arquivo"]:
                        return self._responder(503, {"erro": "Preparando a cópia do Tecnobyte pela primeira vez. "
                                                             + (ponte["erro"] or ponte["progresso"] or "Aguarde alguns minutos.")})
                    copia = conectar(ponte["arquivo"])
                    copia.execute("PRAGMA query_only = ON")
                    if usuarios.vendedor_do_login(copia, sessao.login) is None and tecnobyte.exige_vendedor(sessao.permissoes) \
                            and estado.vendedor_do_login(sessao.login) is not None:
                        copia.close()
                        return self._responder(403, {"erro": "Não achei no Tecnobyte um vendedor ativo com o mesmo nome do seu: "
                                                             "peça ao administrador para igualar os nomes."})
            dupla = tecnobyte.mao_dupla(estado.caminho_banco) if metodo == "POST" and not tecnobyte.so_daqui(caminho) else None
            if dupla and not dupla["pronta"]:
                return self._responder(503, {"erro": "Preparando a mão dupla com o Tecnobyte: por enquanto só dá para consultar. "
                                                     + (dupla["erro"] or dupla["progresso"] or "Aguarde alguns minutos.")})
            principal = conectar(estado.caminho_banco, estado.fabrica)
            con = principal
            if estado.trava_copia and metodo == "POST":
                copia_terminal.esquecer_soltas(con)
            if copia is not None and caminho != "/api/imprimir":  # consulta: a rota inteira enxerga só a cópia
                con, do_estado = copia, rotas.estado_da_copia(estado, ponte["arquivo"])
            if metodo == "POST":
                rotas.MUDANCAS[0] += 1  # invalida as listas guardadas (antes e depois: vale também para pedidos simultâneos)
            try:
                def fazer(c):
                    return funcao(rotas.Pedido(c, sessao, do_estado, self._origem(), corpo, query, copia))
                if dupla:
                    venda = caminho == "/api/vendas"
                    resposta = estado.ponte.gravar(dupla["op"], fazer, espera=venda, origem_id=corpo.get("origem_id") if venda else None)
                elif metodo == "POST" and not caminho.startswith(SEM_FILA):
                    if not estado.fila.acquire(timeout=ESPERA_FILA_S):
                        return self._responder(503, {"erro": "O servidor está ocupado com outra gravação. Tente de novo em um minuto."})
                    try:
                        resposta = fazer(con)
                    finally:
                        estado.fila.release()
                else:
                    resposta = fazer(con)
                if estado.trava_copia and metodo == "POST":
                    con.commit()
                    copia_terminal.fechar_operacao(con, sessao.login, caminho)
                if isinstance(resposta, rotas.Arquivo):
                    return self._responder_arquivo(resposta)
                self._responder(*resposta)
                if metodo == "POST" and not estado.trava_copia and resposta[0] < 300:  # avisos no celular (em outra linha: não atrasa a resposta)
                    notificacoes.depois_da_rota(con, caminho, corpo, resposta[1], sessao.login)
            except sqlite3.IntegrityError as e:
                con.rollback()
                self._responder(409, {"erro": entrada.explicar(e)})
            except servicos.ErroDuplicado as e:
                con.rollback()
                self._responder(409, {"erro": str(e), "sugestao": e.sugestao})
            except Exception as e:  # noqa: BLE001 - erro inesperado: desfaz, registra e responde (o terminal não fica esperando)
                con.rollback()
                if entrada.erro_de_quem_mandou(e):
                    return self._responder(400, {"erro": entrada.explicar(e)})
                with contextlib.suppress(Exception):
                    self._auditar(sessao.login, "erro-interno", f"{metodo} {caminho}: {type(e).__name__}: {e}"[:500])
                self._responder(500, {"erro": "erro interno no servidor (registrado na auditoria)"})
            finally:
                if estado.trava_copia and metodo == "POST":  # deu erro depois de já ter gravado uma parte: ela também vai
                    copia_terminal.fechar_operacao(principal, sessao.login, caminho)
                principal.close()
                if copia is not None:
                    copia.close()
                if metodo == "POST":
                    rotas.MUDANCAS[0] += 1

        def _numero_definitivo(self, *pedidos: dict) -> None:
            """Venda feita com o Tecnobyte desligado: quem ainda usa o número provisório chega na mesma venda depois que ela ganhou o dela."""
            for pedido in pedidos:
                for campo in ("id", "venda_id"):
                    if str(pedido.get(campo) or "").isdigit() and int(pedido[campo]) > 800_000_000:
                        from opensac_vault import esperando
                        with contextlib.closing(conectar(estado.caminho_banco)) as con:
                            pedido[campo] = type(pedido[campo])(esperando.definitivo(con, int(pedido[campo])))

        def _manual(self) -> bool:
            """Manual do OpenSAC (o mesmo da Central de ajuda): só texto de ajuda, aberto sem senha, feito uma vez."""
            if self.path.split("?")[0] != "/api/manual":
                return False
            global _MANUAL
            if _MANUAL is None:
                from opensac_terminal.manual import gerar_html
                _MANUAL = gerar_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(_MANUAL)))
            self._cabecalhos_seguranca()
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src data:")
            self.end_headers()
            self.wfile.write(_MANUAL)
            return True

        def do_GET(self):
            if not self._estatico() and not self._manual():
                self._atender_sempre("GET")

        def do_POST(self):
            self._atender_sempre("POST")

        def _atender_sempre(self, metodo: str) -> None:
            """Erro inesperado fora da rota (login, permissão, cópia): responde e anota, em vez de derrubar a conexão calado."""
            try:
                self._atender(metodo)
            except (ConnectionError, TimeoutError):
                self.close_connection = True
            except Exception as e:  # noqa: BLE001
                self.close_connection = True
                with contextlib.suppress(Exception):
                    self._auditar("?", "erro-interno", f"{metodo} {self.path.partition('?')[0]}: {type(e).__name__}: {e}"[:500])
                with contextlib.suppress(Exception):
                    self._responder(500, {"erro": "erro interno no servidor (registrado na auditoria)"})

        def do_OPTIONS(self):  # pré-verificação do navegador para o app de fora
            self.send_response(204 if self.path.startswith("/api/") and self._origem_pwa() else 403)
            self.send_header("Content-Length", "0")
            self._cabecalhos_seguranca()
            self.end_headers()

        def _login(self):
            corpo = self._ler_json()
            if corpo is None:
                return
            login = str(corpo.get("login", ""))[:100]
            senha = str(corpo.get("senha", ""))[:200]
            if estado.bloqueado(login) or estado.bloqueado_ip(self._origem()):
                self._auditar(login, "login-bloqueado")
                return self._responder(429, {"erro": "muitas tentativas, aguarde alguns minutos"})
            con = conectar(estado.caminho_banco)
            try:
                if servicos.autenticar(con, login, senha):
                    papel, permissoes, desc_max, ativo = usuarios.dados_do_login(con, login)
                    if not ativo:
                        seguranca.registrar_auditoria(con, login, "login-usuario-inativo", "", self._origem())
                        return self._responder(403, {"erro": "este usuário está desativado: peça ao administrador"})
                    canal = "terminal" if self.headers.get("X-OpenSAC-Cliente") == "terminal" else "app"
                    if canal == "app" and not seguranca.pode(permissoes, "usuarios:gerenciar"):
                        situacao = acesso.situacao(con, login)
                        if not situacao["permitido"]:
                            seguranca.registrar_auditoria(con, login, "login-fora-do-horario", "", self._origem())
                            notificacoes.fora_do_horario(con, login)
                            return self._responder(403, {"erro": acesso.mensagem_bloqueio(situacao), "fora_horario": True})
                    estado.limpar_falhas(login)
                    seguranca.registrar_auditoria(con, login, "login", canal, self._origem())
                    return self._responder(200, {"token": estado.criar_token(login, papel, permissoes, desc_max, canal), "papel": papel})
                seguranca.registrar_auditoria(con, login, "login-falhou", "", self._origem())
            finally:
                con.close()
            estado.registrar_falha(login)
            estado.registrar_falha("@" + self._origem())
            self._responder(401, {"erro": "login ou senha inválidos"})

    class Servidor(ThreadingHTTPServer):
        # no Windows, "reusar endereço" deixa DOIS programas na mesma porta ao mesmo tempo: aqui o segundo é recusado
        allow_reuse_address = os.name != "nt"
        request_queue_size = 128  # o padrão (5) derrubava a conexão quando vários aparelhos chamavam no mesmo instante
    srv = Servidor((host, porta), Handler)
    srv.estado = estado
    if https:
        contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contexto.minimum_version = ssl.TLSVersion.TLSv1_3
        contexto.load_cert_chain(cert, chave)
        srv.socket = contexto.wrap_socket(srv.socket, server_side=True)
    return srv


def ja_ligado(porta: int) -> bool:
    """Já existe um OpenSAC atendendo nesta porta, neste computador?"""
    import urllib.request
    try:
        abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # sem proxy: é este mesmo computador
        with abrir(f"http://127.0.0.1:{porta}/api/publico", timeout=3) as r:
            return r.headers.get("Server", "").startswith("OpenSAC")
    except (OSError, ValueError):
        return False


def _avisar(texto: str) -> None:
    """Só quando a pessoa abriu com dois cliques (o servidor não tem janela). Ligando com o Windows, fica quieto."""
    print(texto)
    if os.environ.get("OPENSAC_ABERTO_COM_CLIQUE") == "1" and os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, "OpenSAC Core (servidor)", 0x40)


def _resumo_do_dia(con, banco: str) -> None:
    op = tecnobyte.opcoes(con)
    copia = tecnobyte.copia(banco, op) if op["ativo"] else None
    if op["ativo"] and not copia:
        return
    contas = conectar(copia) if copia else con
    try:
        notificacoes.resumo_do_dia(con, contas=contas)
    finally:
        if copia:
            contas.close()


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="opensac-server")
    p.add_argument("--banco", default="opensac.db")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--porta", type=int, default=8080)
    p.add_argument("--cert", help="certificado TLS (PEM) para HTTPS")
    p.add_argument("--chave", help="chave privada TLS (PEM)")
    args = p.parse_args(argv)
    if args.host not in ("127.0.0.1", "localhost", "::1") and not (args.cert and args.chave):
        print("AVISO: escutando fora do próprio computador sem HTTPS. Em rede local isso expõe "
              "senhas a quem estiver na rede; use --cert e --chave, ou um túnel/VPN.")
    from opensac_terminal.suporte import ip_local
    enderecos = (f"Neste computador: http://127.0.0.1:{args.porta}\nNos terminais: http://{ip_local()}:{args.porta}\n\n"
                 "Ele liga sozinho com o Windows. Para vender e consultar, abra o OpenSAC.")
    if not (args.cert and args.chave) and ja_ligado(args.porta):
        _avisar("O servidor já está ligado.\n\n" + enderecos)
        return
    con = conectar(args.banco)  # garante o esquema
    try:
        servicos.garantir_usuario_padrao(con)  # banco novo: ADM / 12345, como no original
    finally:
        con.close()
    limite = time.monotonic() + (30 if os.environ.pop("OPENSAC_REINICIO", "") else 0)  # reabrindo: o anterior ainda pode estar soltando a porta
    try:
        while True:
            try:
                srv = criar_servidor(args.banco, args.host, args.porta, args.cert, args.chave)
                break
            except OSError:
                if time.monotonic() >= limite:
                    raise
                time.sleep(1)
    except OSError as e:
        _avisar(f"O servidor não ligou: a porta {args.porta} está sendo usada por outro programa.\n\n({e})")
        raise SystemExit(1) from None
    em_uso = conectar(args.banco)  # aberta enquanto o servidor roda: o programa de backup percebe e não restaura por cima
    em_uso.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()

    def _backup_diario():
        while True:
            try:
                c = conectar(args.banco)
                try:
                    if configuracao.obter(c, "promocoes_excluir_vencidas") == "1":
                        promocoes.encerrar_vencidas(c)
                    try:
                        feito = backup.backup_se_precisar(c, args.banco)
                    except Exception as e:
                        notificacoes.backup_feito(c, None, str(e))
                        raise
                    notificacoes.backup_feito(c, feito)
                    try:
                        _resumo_do_dia(c, args.banco)
                    except Exception as e:
                        print(f"AVISO: resumo do dia: {e}")
                finally:
                    c.close()
            except Exception as e:  # backup nunca derruba o servidor
                print(f"AVISO: backup automático falhou: {e}")
            time.sleep(60)  # confere a cada minuto: o backup sai na hora escolhida
    threading.Thread(target=_backup_diario, daemon=True).start()
    srv.estado.ponte.ligar()
    abrir_outra_vez = threading.Event()

    def _reiniciar():
        def rodar():
            time.sleep(1)  # a resposta de quem pediu sai antes
            abrir_outra_vez.set()
            srv.shutdown()
        threading.Thread(target=rodar, daemon=True).start()
    srv.estado.reiniciar = _reiniciar
    from opensac_server import bandeja
    bandeja.ligar(args.banco, srv.estado.ponte.pedir, lambda: threading.Thread(target=srv.shutdown, daemon=True).start())
    esquema = "https" if args.cert and args.chave else "http"
    print(f"OpenSAC-Server em {esquema}://{args.host}:{args.porta}")
    threading.Thread(target=_avisar, args=("Servidor ligado.\n\n" + enderecos,), daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        em_uso.close()
    if abrir_outra_vez.is_set():
        time.sleep(2)  # o que estava sendo gravado termina
        srv.server_close()
        from opensac_core.atualizacao import abrir_de_novo
        abrir_de_novo(OPENSAC_REINICIO="1")


if __name__ == "__main__":
    main()
