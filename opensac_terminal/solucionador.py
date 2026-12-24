"""Diagnóstico de conexão do terminal com o servidor (roda mesmo antes do login)."""
import socket
import ssl
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from opensac_core.diagnostico import AVISO, ERRO, OK, Achado


def diagnosticar_conexao(endereco: str, timeout: float = 5.0) -> list[Achado]:
    """Testa, em ordem, o endereço, o nome, a porta, o servidor, o certificado, a velocidade e o relógio."""
    achados = []
    url = urlparse(endereco.strip() if "://" in endereco else "http://" + endereco.strip())
    if url.scheme not in ("http", "https") or not url.hostname:
        return [Achado("endereco", "Endereço do servidor", ERRO, f"'{endereco}' não é um endereço válido.",
                       "Use algo como http://192.168.0.10:8080 ou https://sac.suaempresa.com.br")]
    porta = url.port or (443 if url.scheme == "https" else 80)
    achados.append(Achado("endereco", "Endereço do servidor", OK, f"{url.scheme}://{url.hostname}:{porta}"))

    try:
        socket.getaddrinfo(url.hostname, porta)
        achados.append(Achado("nome", "Nome do servidor", OK, "O nome foi encontrado."))
    except socket.gaierror:
        achados.append(Achado("nome", "Nome do servidor", ERRO, f"Não achei '{url.hostname}'.",
                              "Confira se digitou certo, se o computador tem rede/internet e, se for um IP, se é o do servidor."))
        return achados

    inicio = time.monotonic()
    try:
        socket.create_connection((url.hostname, porta), timeout=timeout).close()
        achados.append(Achado("porta", "Porta do servidor", OK, f"A porta {porta} atende."))
    except ConnectionRefusedError:
        achados.append(Achado("porta", "Porta do servidor", ERRO, f"O computador respondeu, mas nada atende na porta {porta}.",
                              "O OpenSAC-Server está ligado? Confira a porta (--porta) e se ele escuta fora de 127.0.0.1 (--host 0.0.0.0)."))
        return achados
    except OSError as e:
        achados.append(Achado("porta", "Porta do servidor", ERRO, f"Sem resposta na porta {porta} ({e}).",
                              "Provável firewall bloqueando, servidor desligado, ou outra rede. Libere a porta no firewall do servidor."))
        return achados

    base = f"{url.scheme}://{url.netloc}"
    data_servidor = None
    try:
        req = urllib.request.Request(base + "/api/eu")
        req.add_header("X-OpenSAC-Cliente", "terminal")
        try:
            urllib.request.urlopen(req, timeout=timeout)
            status, cab, corpo = 200, {}, b""
        except urllib.error.HTTPError as e:
            status, cab, corpo = e.code, e.headers, e.read()
        ms = (time.monotonic() - inicio) * 1000
        eh_opensac = status in (200, 401) and b"erro" in corpo or status == 200
        if eh_opensac:
            achados.append(Achado("servidor", "Servidor OpenSAC", OK, "O servidor respondeu como esperado."))
        else:
            achados.append(Achado("servidor", "Servidor OpenSAC", ERRO, f"Algo respondeu, mas não parece o OpenSAC (código {status}).",
                                  "Outro programa usa essa porta, ou o endereço aponta para outra máquina."))
        data_servidor = cab.get("Date") if cab else None
        achados.append(Achado("velocidade", "Velocidade da conexão", OK if ms < 800 else AVISO, f"{ms:.0f} ms para responder.",
                              "" if ms < 800 else "Conexão lenta: verifique o Wi-Fi/cabo ou a internet."))
    except ssl.SSLCertVerificationError as e:
        achados.append(Achado("certificado", "Certificado HTTPS", ERRO, f"O certificado do servidor não é confiável ({e.verify_message}).",
                              "Se o certificado é seu (autoassinado), instale-o como confiável neste PC; senão, alguém pode estar interceptando a conexão."))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        achados.append(Achado("servidor", "Servidor OpenSAC", ERRO, f"Falha ao conversar com o servidor: {getattr(e, 'reason', e)}",
                              "Se o servidor usa HTTPS, o endereço deve começar com https://."))
    if data_servidor:
        try:
            dif = abs((parsedate_to_datetime(data_servidor) - datetime.now(UTC)).total_seconds())
            ok = dif < 300
            achados.append(Achado("relogio", "Relógio deste PC", OK if ok else AVISO,
                                  "Bate com o do servidor." if ok else f"Diferença de {dif / 60:.0f} min em relação ao servidor.",
                                  "" if ok else "Acerte data/hora do PC: sessões e vencimentos podem se comportar de forma estranha."))
        except (TypeError, ValueError):
            pass
    return achados


def recuperar_acesso_admin(caminho_banco: str, login: str, senha: str) -> bool:
    """Redefine a senha de um admin direto no arquivo do banco (só funciona no PC do servidor).

    É a mesma operação do comando `opensac_core recuperar-admin`, com a mesma auditoria.
    Devolve True se o usuário já existia; False se foi criado.
    """
    from pathlib import Path

    from opensac_core import seguranca, servicos
    from opensac_core.db import conectar
    if not Path(caminho_banco).is_file():
        raise servicos.ErroNegocio(f"arquivo do banco não encontrado: {caminho_banco}")
    con = conectar(caminho_banco)
    try:
        existia = servicos.recuperar_admin(con, login, senha)
        seguranca.registrar_auditoria(con, login, "recuperacao-admin", "pelo solucionador", "terminal")
        return existia
    finally:
        con.close()
