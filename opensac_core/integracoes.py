"""O que as integrações pela internet (maquininha e boleto registrado) têm em comum: as chaves e a conversa HTTPS.

As chaves ficam só no PC do servidor, num arquivo fora do banco: não vão no backup, na exportação nem no registro de
auditoria, e a API nunca as devolve (só diz se estão preenchidas)."""
import json
import os
import ssl
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from opensac_core.atualizacao import pasta_dados
from opensac_core.servicos import ErroNegocio

ESPERA = 30
_trava = threading.Lock()


class ErroIntegracao(ErroNegocio):
    """`incerto`: o pedido pode ter chegado do outro lado (queda no meio). Quem chama não deve repetir às cegas."""

    def __init__(self, texto: str, status: int = 0, incerto: bool = False):
        super().__init__(texto)
        self.status, self.incerto = status, incerto


# ---------- chaves ----------
def _arquivo() -> Path:
    return pasta_dados() / "integracoes.json"


def _ler_tudo() -> dict:
    try:
        dados = json.loads(_arquivo().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ErroNegocio("não consegui ler o arquivo das chaves das integrações no PC do servidor") from None
    return dados if isinstance(dados, dict) else {}


def segredos(nome: str) -> dict:
    return _ler_tudo().get(nome) or {}


def guardar_segredos(nome: str, novos: dict) -> None:
    """Campo vazio = fica o que já estava. None apaga."""
    with _trava:
        tudo = _ler_tudo()
        atual = tudo.get(nome) or {}
        for chave, valor in novos.items():
            if valor is None:
                atual.pop(chave, None)
            elif str(valor).strip():
                atual[chave] = str(valor).strip()
        tudo[nome] = atual
        arq = _arquivo()
        arq.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=arq.parent, prefix="integracoes-")  # mkstemp já nasce só para o dono
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(tudo, f)
        os.replace(temp, arq)


def preenchidas(nome: str) -> list[str]:
    return sorted(k for k, v in segredos(nome).items() if v)


# ---------- conversa ----------
class _SemDesvio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_a, **_k):
        return None  # a chave nunca segue para outro endereço


def _contexto(certificado: str | None, chave: str | None) -> ssl.SSLContext:
    contexto = ssl.create_default_context()
    if certificado and chave:  # certificado da loja (Inter e Sicoob): o Python só lê de arquivo, então vai num temporário
        fd, nome = tempfile.mkstemp(suffix=".pem")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as f:
                f.write(certificado.strip() + "\n" + chave.strip() + "\n")
            contexto.load_cert_chain(nome)
        except (ssl.SSLError, UnicodeEncodeError, OSError):
            raise ErroNegocio("o certificado do banco não foi aceito: confira o arquivo do certificado e o da chave") from None
        finally:
            os.unlink(nome)
    return contexto


def _mensagem(corpo) -> str:
    """O motivo que o serviço mandou, seja qual for o formato dele."""
    achados: list[str] = []

    def andar(x, nome=""):
        if isinstance(x, dict):
            for k, v in x.items():
                andar(v, str(k).lower())
        elif isinstance(x, list):
            for v in x:
                andar(v, nome)
        elif x and nome in ("message", "mensagem", "detail", "description", "error_description", "title", "msg", "razao", "ocorrencia", "textomensagem"):
            if str(x) not in achados:
                achados.append(str(x))
    andar(corpo)
    return "; ".join(achados)[:300]


def chamar(metodo: str, url: str, corpo=None, cabecalhos: dict | None = None, formulario: dict | None = None,
           consulta: dict | None = None, certificado: str | None = None, chave: str | None = None, quem: str = "o serviço"):
    if consulta:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode({k: v for k, v in consulta.items() if v is not None})
    cab = {"Accept": "application/json", "User-Agent": "OpenSAC", **(cabecalhos or {})}
    dados = None
    if formulario is not None:
        dados, cab["Content-Type"] = urllib.parse.urlencode(formulario).encode(), "application/x-www-form-urlencoded"
    elif corpo is not None:
        dados, cab["Content-Type"] = json.dumps(corpo, ensure_ascii=False).encode(), "application/json"
    abridor = urllib.request.build_opener(_SemDesvio, urllib.request.HTTPSHandler(context=_contexto(certificado, chave)))
    try:
        with abridor.open(urllib.request.Request(url, data=dados, headers=cab, method=metodo), timeout=ESPERA) as r:
            texto = r.read(4_000_000)
    except urllib.error.HTTPError as e:
        try:
            motivo = _mensagem(json.loads(e.read(200_000)))
        except (ValueError, OSError):
            motivo = ""
        if e.code in (401, 403) and not motivo:
            motivo = "chave de acesso recusada: confira as chaves"
        raise ErroIntegracao(f"{quem} recusou (código {e.code})" + (f": {motivo}" if motivo else ""), e.code, e.code >= 500) from None
    except urllib.error.URLError as e:  # não conectou: com certeza não chegou, a não ser que tenha sido demora
        raise ErroIntegracao(f"não consegui falar com {quem}: confira a internet do servidor", 0,
                             isinstance(e.reason, TimeoutError)) from None
    except (OSError, ValueError):
        raise ErroIntegracao(f"a conversa com {quem} caiu no meio", 0, True) from None
    if not texto.strip():
        return {}
    try:
        return json.loads(texto)
    except ValueError:
        raise ErroIntegracao(f"{quem} respondeu algo que não entendi", 0, True) from None
