"""E-mail (SMTP) deste computador: guardar a senha protegida, testar a conta e enviar mensagens com anexos.

A configuração fica nas Configurações locais > E-mail (cada computador usa a sua conta).
A senha nunca fica em texto puro no arquivo: no Windows é protegida pelo próprio Windows (DPAPI, só o mesmo
usuário do mesmo computador consegue ler); nos outros sistemas fica embaralhada (não é criptografia forte).
"""
import base64
import mimetypes
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from pathlib import Path

SEGURANCAS = {"starttls": "STARTTLS (porta 587)", "ssl": "SSL/TLS (porta 465)", "nenhuma": "Nenhuma (porta 25)"}
LIMITE_ANEXOS = 20 * 1024 * 1024  # a maioria dos provedores recusa mensagens maiores que ~25 MB


class ErroEmail(Exception):
    pass


# ---------- senha protegida ----------
def _dpapi(dados: bytes, proteger: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    entrada = Blob(len(dados), ctypes.create_string_buffer(dados, len(dados)))
    saida = Blob()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    funcao = crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
    if not funcao(ctypes.byref(entrada), None, None, None, None, 0, ctypes.byref(saida)):
        raise ErroEmail("o Windows não conseguiu ler a senha do e-mail: digite-a de novo nas Configurações locais")
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        kernel32.LocalFree(saida.pbData)


def proteger_senha(senha: str) -> str:
    if not senha:
        return ""
    if sys.platform == "win32":
        return "dpapi:" + base64.b64encode(_dpapi(senha.encode(), True)).decode()
    return "b64:" + base64.b64encode(senha.encode()[::-1]).decode()


def ler_senha(guardada: str) -> str:
    if not guardada:
        return ""
    tipo, _, valor = guardada.partition(":")
    try:
        bruto = base64.b64decode(valor)
    except ValueError:
        raise ErroEmail("senha do e-mail ilegível: digite-a de novo nas Configurações locais") from None
    if tipo == "dpapi":
        return _dpapi(bruto, False).decode()
    if tipo == "b64":
        return bruto[::-1].decode()
    raise ErroEmail("senha do e-mail ilegível: digite-a de novo nas Configurações locais")


# ---------- configuração ----------
def config_email(cfg: dict) -> dict:
    """Lê das Configurações locais e confere o mínimo para conseguir enviar."""
    servidor = str(cfg.get("smtp_servidor") or "").strip()
    usuario = str(cfg.get("smtp_usuario") or "").strip()
    seguranca = cfg.get("smtp_seguranca") or "starttls"
    porta_txt = str(cfg.get("smtp_porta") or "").strip() or {"ssl": "465", "nenhuma": "25"}.get(seguranca, "587")
    if not servidor or not usuario:
        raise ErroEmail("configure o e-mail em Configurações locais > E-mail (servidor e conta)")
    if not porta_txt.isdigit() or not 1 <= int(porta_txt) <= 65535:
        raise ErroEmail("porta do e-mail inválida (use 587, 465 ou 25)")
    if seguranca not in SEGURANCAS:
        raise ErroEmail("segurança do e-mail inválida")
    remetente = str(cfg.get("smtp_remetente") or "").strip() or usuario
    ocultas = [e.strip() for e in str(cfg.get("smtp_copia_oculta") or "").split(";") if e.strip()]
    if errado := next((e for e in ocultas if not endereco_valido(e)), None):
        raise ErroEmail(f"e-mail inválido em “Cópia oculta para”: {errado}")
    return {"servidor": servidor, "porta": int(porta_txt), "seguranca": seguranca, "usuario": usuario,
            "senha": ler_senha(str(cfg.get("smtp_senha") or "")), "nome": str(cfg.get("smtp_nome") or "").strip(),
            "remetente": remetente, "ocultas": ocultas, "autenticar": cfg.get("smtp_autenticar", True) not in (False, "0", 0)}


def endereco_valido(email: str) -> bool:
    _nome, end = parseaddr(email or "")
    local, arroba, dominio = end.partition("@")
    return bool(arroba and local and "." in dominio and " " not in end and "\n" not in end and "\r" not in end)


def conectar(c: dict, tempo: float = 25):
    try:
        if c["seguranca"] == "ssl":
            smtp = smtplib.SMTP_SSL(c["servidor"], c["porta"], timeout=tempo, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(c["servidor"], c["porta"], timeout=tempo)
            if c["seguranca"] == "starttls":
                smtp.starttls(context=ssl.create_default_context())
        if c["autenticar"]:
            smtp.login(c["usuario"], c["senha"])
        return smtp
    except smtplib.SMTPAuthenticationError:
        raise ErroEmail("o servidor recusou a conta ou a senha (no Gmail/Outlook use uma “senha de app”)") from None
    except (OSError, smtplib.SMTPException) as e:
        raise ErroEmail(f"não consegui falar com {c['servidor']}:{c['porta']}: {e}") from None


# ---------- mensagem ----------
def montar(c: dict, para: str, assunto: str, texto: str, anexos: list[str] | None = None) -> EmailMessage:
    if not endereco_valido(para):
        raise ErroEmail(f"e-mail inválido: {para}")
    if "\n" in assunto or "\r" in assunto:
        raise ErroEmail("o assunto não pode ter quebra de linha")
    m = EmailMessage()
    m["From"] = formataddr((c["nome"], c["remetente"])) if c["nome"] else c["remetente"]
    m["To"] = para
    if c.get("ocultas"):
        m["Bcc"] = ", ".join(c["ocultas"])  # o smtplib entrega e tira esta linha da mensagem
    m["Subject"] = assunto
    m.set_content(texto or "")
    total = 0
    for caminho in anexos or []:
        arq = Path(caminho)
        try:
            dados = arq.read_bytes()
        except OSError as e:
            raise ErroEmail(f"não consegui ler o anexo {arq.name}: {e}") from None
        total += len(dados)
        if total > LIMITE_ANEXOS:
            raise ErroEmail("anexos grandes demais (máximo 20 MB por mensagem)")
        tipo = (mimetypes.guess_type(arq.name)[0] or "application/octet-stream").split("/", 1)
        m.add_attachment(dados, maintype=tipo[0], subtype=tipo[1], filename=arq.name)
    return m


def enviar(cfg: dict, destinatarios: list[str], assunto: str, texto: str, anexos: list[str] | None = None,
           parar=lambda: False, ao_enviar=lambda _para, _erro: None) -> tuple[int, list[tuple[str, str]]]:
    """Uma mensagem por destinatário (ninguém vê o e-mail dos outros). Devolve (enviados, [(e-mail, erro)])."""
    c = config_email(cfg)
    if not destinatarios:
        raise ErroEmail("escolha ao menos um destinatário")
    mensagens = [(d, montar(c, d, assunto, texto, anexos)) for d in destinatarios]  # confere tudo antes de enviar
    enviados, falhas = 0, []
    smtp = conectar(c)
    try:
        for para, msg in mensagens:
            if parar():
                break
            try:
                smtp.send_message(msg)
                enviados += 1
                ao_enviar(para, None)
            except smtplib.SMTPException as e:
                falhas.append((para, str(e)))
                ao_enviar(para, str(e))
    finally:
        try:
            smtp.quit()
        except (OSError, smtplib.SMTPException):
            pass
    return enviados, falhas


def testar(cfg: dict, para: str | None = None) -> str:
    """Conecta e entra na conta; com `para`, manda uma mensagem de teste."""
    c = config_email(cfg)
    if para:
        enviar(cfg, [para], "Teste do OpenSAC", "Se você recebeu esta mensagem, o e-mail do OpenSAC está funcionando.")
        return f"Mensagem de teste enviada para {para}."
    conectar(c).quit()
    return "Conexão e senha conferidas."
