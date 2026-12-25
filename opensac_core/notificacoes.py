"""Notificações no celular (Web Push), mesmo com o app fechado.

O servidor da loja manda o aviso direto ao serviço de push do navegador (Google, Apple, Mozilla), cifrado de
ponta a ponta (RFC 8291) e assinado com a chave VAPID da loja (RFC 8292). Nada passa pelo Firebase.
Cada aparelho escolhe quais avisos quer; cada aviso só vai para quem tem a permissão daquele assunto."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from urllib.parse import urlparse

from opensac_core import configuracao, seguranca, usuarios
from opensac_core.dinheiro import num_txt
from opensac_core.servicos import ErroNegocio

# chave: (título na tela, explicação, ligado por padrão, permissão necessária)
EVENTOS = {
    "venda_grande": ("Venda grande", "Venda concluída a partir do valor escolhido", True, "vendas:ver"),
    "venda_estornada": ("Venda estornada", "Alguém estornou (cancelou) uma venda", True, "vendas:estornar"),
    "caixa": ("Caixa aberto e fechado", "Quem abriu ou fechou e a diferença no fechamento", True, "financeiro:ver"),
    "contas_do_dia": ("Contas do dia", "Resumo de manhã: a receber hoje, atrasadas e a pagar hoje", True, "financeiro:ver"),
    "estoque_baixo": ("Estoque baixo", "Produto vendido que ficou no estoque mínimo ou abaixo", True, "produtos:ver"),
    "impressao_erro": ("Impressão com erro", "O que você mandou imprimir pelo celular não saiu", True, ""),
    "fora_horario": ("Tentativa fora do horário", "Usuário tentou entrar no app fora do horário dele", True, "usuarios:gerenciar"),
    "backup": ("Backup", "Backup automático feito ou com problema", False, "configuracoes:editar"),
}
VENDA_MINIMA_PADRAO = 500.0
TEMPO_MAX_ENVIO = 10


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


# ---------- chave VAPID da loja (criada uma vez, fica no banco do servidor) ----------
def _chave_privada(con):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    pem = configuracao.interna(con, "push_vapid_privada")
    if pem:
        return serialization.load_pem_private_key(pem.encode(), password=None)
    chave = ec.generate_private_key(ec.SECP256R1())
    pem = chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode()
    configuracao.definir_interna(con, "push_vapid_privada", pem)
    return chave


def _ponto(chave_publica) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return chave_publica.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def chave_publica(con) -> str:
    """Chave pública VAPID (base64url), que o app usa ao se inscrever."""
    return _b64(_ponto(_chave_privada(con).public_key()))


def _vapid(con, endpoint: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    chave = _chave_privada(con)
    u = urlparse(endpoint)
    corpo = {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": "https://opensac.web.app"}
    base = _b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()) + "." + \
        _b64(json.dumps(corpo, separators=(",", ":")).encode())
    r, s = decode_dss_signature(chave.sign(base.encode(), ec.ECDSA(hashes.SHA256())))
    jwt = base + "." + _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={jwt}, k={_b64(_ponto(chave.public_key()))}"


# ---------- cifra do conteúdo (RFC 8291, aes128gcm) ----------
def _hkdf(sal: bytes, ikm: bytes, info: bytes, tamanho: int) -> bytes:
    prk = hmac.new(sal, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:tamanho]


def cifrar(texto: bytes, p256dh: str, auth: str, sal: bytes | None = None, efemera=None) -> bytes:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    pub_cliente = _de_b64(p256dh)
    efemera = efemera or ec.generate_private_key(ec.SECP256R1())
    pub_servidor = _ponto(efemera.public_key())
    segredo = efemera.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub_cliente))
    ikm = _hkdf(_de_b64(auth), segredo, b"WebPush: info\x00" + pub_cliente + pub_servidor, 32)
    sal = sal or os.urandom(16)
    cek = _hkdf(sal, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(sal, ikm, b"Content-Encoding: nonce\x00", 12)
    cifrado = AESGCM(cek).encrypt(nonce, texto + b"\x02", None)
    return sal + struct.pack(">IB", 4096, len(pub_servidor)) + pub_servidor + cifrado


# ---------- inscrições (uma por aparelho) ----------
def eventos_para(permissoes) -> dict:
    return {k: v for k, v in EVENTOS.items() if not v[3] or seguranca.pode(permissoes, v[3])}


def inscrever(con, login: str, inscricao: dict, eventos: dict | None = None, venda_minima=None) -> dict:
    try:
        endpoint = str(inscricao["endpoint"])
        chaves = inscricao["keys"]
        p256dh, auth = str(chaves["p256dh"]), str(chaves["auth"])
    except (KeyError, TypeError):
        raise ErroNegocio("inscrição de notificação inválida") from None
    if not endpoint.startswith("https://") or len(endpoint) > 1000 or len(_de_b64(p256dh)) != 65 or len(_de_b64(auth)) != 16:
        raise ErroNegocio("inscrição de notificação inválida")
    antes = con.execute("SELECT eventos, venda_minima FROM inscricoes_push WHERE endpoint = ?", (endpoint,)).fetchone()
    escolhidos = _limpar_eventos(eventos) if eventos is not None else (
        json.loads(antes["eventos"]) if antes else {k: v[2] for k, v in EVENTOS.items()})
    minima = _minima(venda_minima, antes["venda_minima"] if antes else VENDA_MINIMA_PADRAO)
    con.execute("INSERT INTO inscricoes_push (endpoint, login, p256dh, auth, eventos, venda_minima, criado_em) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(endpoint) DO UPDATE SET login = excluded.login, p256dh = excluded.p256dh, "
                "auth = excluded.auth, eventos = excluded.eventos, venda_minima = excluded.venda_minima",
                (endpoint, login, p256dh, auth, json.dumps(escolhidos), minima, datetime.now().isoformat(timespec="seconds")))
    con.commit()
    return preferencias(con, login, endpoint)


def _limpar_eventos(eventos) -> dict:
    if not isinstance(eventos, dict):
        raise ErroNegocio("eventos inválidos")
    return {k: bool(eventos.get(k, v[2])) for k, v in EVENTOS.items()}


def _minima(valor, padrao) -> float:
    if valor in (None, ""):
        return float(padrao)
    v = float(str(valor).replace(",", "."))
    if not 0 <= v <= 10_000_000:
        raise ErroNegocio("valor mínimo da venda grande inválido")
    return round(v, 2)


def preferencias(con, login: str, endpoint: str) -> dict:
    l = con.execute("SELECT eventos, venda_minima FROM inscricoes_push WHERE endpoint = ? AND login = ?",
                    (endpoint, login)).fetchone()
    return {"inscrito": bool(l), "eventos": json.loads(l["eventos"]) if l else {k: v[2] for k, v in EVENTOS.items()},
            "venda_minima": l["venda_minima"] if l else VENDA_MINIMA_PADRAO}


def alterar(con, login: str, endpoint: str, eventos=None, venda_minima=None) -> dict:
    l = con.execute("SELECT eventos, venda_minima FROM inscricoes_push WHERE endpoint = ? AND login = ?",
                    (endpoint, login)).fetchone()
    if l is None:
        raise ErroNegocio("ative as notificações neste aparelho primeiro")
    escolhidos = _limpar_eventos(eventos) if eventos is not None else json.loads(l["eventos"])
    con.execute("UPDATE inscricoes_push SET eventos = ?, venda_minima = ? WHERE endpoint = ?",
                (json.dumps(escolhidos), _minima(venda_minima, l["venda_minima"]), endpoint))
    con.commit()
    return preferencias(con, login, endpoint)


def sair(con, login: str, endpoint: str) -> None:
    con.execute("DELETE FROM inscricoes_push WHERE endpoint = ? AND login = ?", (endpoint, login))
    con.commit()


# ---------- envio ----------
def _postar(endpoint: str, corpo: bytes, autorizacao: str, ttl: int) -> int:
    req = urllib.request.Request(endpoint, data=corpo, method="POST", headers={
        "Authorization": autorizacao, "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
        "TTL": str(ttl), "Urgency": "normal"})
    try:
        with urllib.request.urlopen(req, timeout=TEMPO_MAX_ENVIO) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


ENVIAR = _postar  # os testes trocam por um falso


def destinatarios(con, evento: str, exceto: str = "", valor: float | None = None, login: str | None = None) -> list:
    """Inscrições que querem este evento e têm permissão para ele (login: só daquele usuário)."""
    perm = EVENTOS[evento][3]
    saida, cache = [], {}
    for l in con.execute("SELECT * FROM inscricoes_push").fetchall():
        if (login and l["login"] != login) or (exceto and l["login"] == exceto):
            continue
        if not json.loads(l["eventos"]).get(evento):
            continue
        if evento == "venda_grande" and valor is not None and valor < (l["venda_minima"] or 0):
            continue
        if l["login"] not in cache:
            papel, permissoes, _d, ativo = usuarios.dados_do_login(con, l["login"])
            cache[l["login"]] = ativo and (not perm or seguranca.pode(permissoes, perm))
        if cache[l["login"]]:
            saida.append(dict(l))
    return saida


def enviar(con, evento: str, titulo: str, texto: str, tela: str = "inicio", exceto: str = "", valor: float | None = None,
           login: str | None = None, esperar: bool = False, tag: str = "") -> int:
    """Manda o aviso a quem quer; inscrição que o serviço diz não existir mais (404/410) é apagada.
    Roda numa linha separada (a venda não espera a internet), a não ser com esperar=True."""
    alvos = destinatarios(con, evento, exceto, valor, login)
    if not alvos:
        return 0
    conteudo = json.dumps({"titulo": titulo, "texto": texto, "tela": tela, "tag": tag or evento}, ensure_ascii=False).encode()
    pacotes = [(a["endpoint"], cifrar(conteudo, a["p256dh"], a["auth"]), _vapid(con, a["endpoint"])) for a in alvos]
    caminho = con.execute("PRAGMA database_list").fetchone()["file"]

    def mandar():
        mortos = []
        for endpoint, corpo, aut in pacotes:
            try:
                if ENVIAR(endpoint, corpo, aut, 24 * 3600) in (404, 410):
                    mortos.append(endpoint)
            except Exception as e:  # sem internet, serviço fora: o aviso se perde, a loja segue
                print(f"AVISO: notificação não enviada: {e}")
        if mortos and caminho:
            from opensac_core.db import conectar
            c = conectar(caminho)
            try:
                c.executemany("DELETE FROM inscricoes_push WHERE endpoint = ?", [(m,) for m in mortos])
                c.commit()
            finally:
                c.close()
    if esperar:
        mandar()
    else:
        threading.Thread(target=mandar, daemon=True, name="notificacao").start()
    return len(pacotes)


def _brl(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------- o que acontece na loja ----------
def depois_da_rota(con, caminho: str, corpo: dict, resposta, login: str) -> None:
    """Chamado pelo servidor depois de cada POST que deu certo. Nunca levanta erro."""
    try:
        _depois(con, caminho, corpo or {}, resposta if isinstance(resposta, dict) else {}, login)
    except Exception as e:
        print(f"AVISO: notificação: {e}")


def _venda_feita(con, dados, vid: int, total: float, **k) -> None:
    v = dados.execute("SELECT COALESCE(c.nome, 'consumidor') cliente, COALESCE(vd.nome, '') vendedor FROM vendas v "
                      "LEFT JOIN clientes c ON c.id = v.cliente_id LEFT JOIN vendedores vd ON vd.id = v.vendedor_id "
                      "WHERE v.id = ?", (vid,)).fetchone()
    enviar(con, "venda_grande", f"Venda {vid}: {_brl(total)}",
           f"{v['cliente']}" + (f" · vendedor {v['vendedor']}" if v["vendedor"] else ""), "vendas", valor=total, **k)


def _estoque_baixo(con, dados, vendas: list[int]) -> None:
    baixos = dados.execute("SELECT DISTINCT p.descricao, p.estoque FROM itens_venda i JOIN produtos p ON p.id = i.produto_id "
                           f"WHERE i.venda_id IN ({','.join('?' * len(vendas))}) AND p.servico = 0 AND p.estoque_minimo > 0 "
                           "AND p.estoque <= p.estoque_minimo", vendas).fetchall()
    if baixos:
        nomes = ", ".join(f"{b['descricao']} ({num_txt(b['estoque'])})" for b in baixos[:3]) + ("…" if len(baixos) > 3 else "")
        enviar(con, "estoque_baixo", "Estoque baixo", nomes, "produtos")


def retrato_das_vendas(dados) -> dict:
    """Número -> (concluída, estornada, total) das vendas recentes, para achar o que mudou de uma leitura do Tecnobyte para a outra."""
    return {l[0]: (not l[1] and not l[2], bool(l[2]), l[3]) for l in dados.execute(
        "SELECT id, orcamento, estornada, total FROM vendas WHERE id < 900000000 ORDER BY id DESC LIMIT 3000")}  # acima disso são os orçamentos


def vendas_do_tecnobyte(con, dados, antes: dict, esperar: bool = False) -> None:
    """Tecnobyte ao vivo: avisa as vendas concluídas e estornadas lá desde a leitura anterior. Os mesmos avisos das vendas daqui."""
    agora, nada = retrato_das_vendas(dados), (False, False, 0)
    novas = [(i, t) for i, (ok, _e, t) in sorted(agora.items()) if ok and not antes.get(i, nada)[0] and not antes.get(i, nada)[1]]
    if len(novas) > 5:  # o computador ficou desligado, por exemplo: um aviso só, sem encher o celular
        enviar(con, "venda_grande", f"{len(novas)} vendas novas no Tecnobyte", f"Total de {_brl(sum(t for _i, t in novas))}", "vendas",
               valor=max(t for _i, t in novas), esperar=esperar)
    else:
        for vid, total in novas:
            _venda_feita(con, dados, vid, total, esperar=esperar, tag=f"venda-{vid}")
    if novas:
        _estoque_baixo(con, dados, [i for i, _t in novas][-500:])
    for vid, (_ok, estornada, total) in agora.items():
        if estornada and antes.get(vid, nada)[0]:
            enviar(con, "venda_estornada", f"Venda {vid} estornada", f"{_brl(total)} · no Tecnobyte", "vendas", esperar=esperar, tag=f"estorno-{vid}")


def _depois(con, caminho, corpo, resposta, login):
    if caminho == "/api/vendas" and resposta.get("id") and not corpo.get("orcamento"):
        _venda_feita(con, con, resposta["id"], float(resposta.get("total") or 0), exceto=login)
        _estoque_baixo(con, con, [resposta["id"]])
    elif caminho == "/api/vendas/estornar":
        vid = int(corpo.get("venda_id") or 0)
        total = con.execute("SELECT total FROM vendas WHERE id = ?", (vid,)).fetchone()
        enviar(con, "venda_estornada", f"Venda {vid} estornada", f"{_brl(total[0]) if total else ''} · por {login}", "vendas",
               exceto=login)
    elif caminho == "/api/caixa/abrir":
        enviar(con, "caixa", "Caixa aberto", f"por {login} · troco {_brl(float(corpo.get('troco_inicial') or 0))}", "caixa",
               exceto=login)
    elif caminho == "/api/caixa/fechar":
        dif = float(resposta.get("diferenca") or 0)
        enviar(con, "caixa", "Caixa fechado", f"por {login} · " + ("sem diferença" if abs(dif) < 0.005 else
               f"diferença de {_brl(dif)}"), "caixa", exceto=login)
    elif caminho == "/api/impressoras/feito" and corpo.get("erro"):
        ped = con.execute("SELECT titulo, pedido_por FROM fila_impressao WHERE id = ?", (int(corpo.get("id") or 0),)).fetchone()
        if ped and ped["pedido_por"]:
            enviar(con, "impressao_erro", "Não imprimiu", f"{ped['titulo'] or 'Documento'}: {str(corpo['erro'])[:120]}",
                   "inicio", login=ped["pedido_por"])


def fora_do_horario(con, login: str) -> None:
    try:
        enviar(con, "fora_horario", "Tentativa fora do horário", f"{login} tentou entrar no app agora", "usuarios", exceto=login)
    except Exception as e:
        print(f"AVISO: notificação: {e}")


def backup_feito(con, arquivo: str | None, erro: str = "") -> None:
    try:
        if erro:
            enviar(con, "backup", "Backup com problema", erro[:150], "config")
        elif arquivo:
            enviar(con, "backup", "Backup feito", os.path.basename(arquivo), "config")
    except Exception as e:
        print(f"AVISO: notificação: {e}")


def resumo_do_dia(con, agora: datetime | None = None, contas=None) -> bool:
    """Uma vez por dia, a partir da hora escolhida (padrão 08:00): contas a receber hoje, atrasadas e a pagar hoje."""
    agora = agora or datetime.now()
    hoje = agora.date().isoformat()
    if f"{agora:%H:%M}" < (configuracao.obter(con, "notificacao_hora_resumo") or "08:00"):
        return False
    if configuracao.interna(con, "push_resumo_dia") == hoje:
        return False
    configuracao.definir_interna(con, "push_resumo_dia", hoje)

    def soma(sql, *a):
        l = (contas or con).execute(sql, a).fetchone()  # com o Tecnobyte ao vivo, as contas são as de lá
        return int(l[0] or 0), float(l[1] or 0)
    sql = "SELECT COUNT(*), SUM(valor - pago) FROM titulos WHERE tipo = ? AND quitado = 0 AND vencimento {} ?"
    rec_hoje = soma(sql.format("="), "receber", hoje)
    atrasadas = soma(sql.format("<"), "receber", hoje)
    pag_hoje = soma(sql.format("="), "pagar", hoje)
    if not (rec_hoje[0] or atrasadas[0] or pag_hoje[0]):
        return False
    partes = [f"A receber hoje: {rec_hoje[0]} ({_brl(rec_hoje[1])})", f"Atrasadas: {atrasadas[0]} ({_brl(atrasadas[1])})",
              f"A pagar hoje: {pag_hoje[0]} ({_brl(pag_hoje[1])})"]
    enviar(con, "contas_do_dia", f"Contas de {date.fromisoformat(hoje):%d/%m}", " · ".join(partes), "contas")
    return True

