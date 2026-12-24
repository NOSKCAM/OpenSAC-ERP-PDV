"""A última cópia do banco neste terminal: atualiza sozinha com o servidor ligado, abre com ele desligado e entrega na volta.

Arquivos em ~/.opensac_copia: banco.db (a cópia), dados.json (autorização e datas), fila.json (o que falta entrar no servidor).
Sem dependência de interface. A regra de gravar no servidor está em opensac_core/copia_terminal.py.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import platform
import queue
import shutil
import struct
import threading
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime
from pathlib import Path

from opensac_core import copia_terminal as ct
from opensac_terminal.cliente import ClienteApi, ErroApi

OLHAR_A_CADA = 20  # segundos: o servidor voltou? já é hora de atualizar?
GUARDAR_ENTRADAS = 200


class EmUso(ErroApi):
    pass


class CopiaLocal:
    def __init__(self, pasta: Path):
        self.pasta = pasta
        self.banco = self.pasta / "banco.db"
        self.trava = threading.RLock()   # atualizar, abrir e enviar: um de cada vez
        self.avisos: queue.Queue = queue.Queue()
        self.parar = threading.Event()
        self.url: str | None = None      # endereço do servidor da cópia, enquanto ela está aberta
        self._srv = None
        self._arquivo_trava = None
        self.erro = ""

    # ---------- o que está guardado ----------
    def _ler(self, nome: str, padrao):
        try:
            return json.loads((self.pasta / nome).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return padrao

    def _gravar(self, nome: str, dados) -> None:
        self.pasta.mkdir(parents=True, exist_ok=True, mode=0o700)
        temp = self.pasta / f"{nome}.{threading.get_ident()}.tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        for _ in range(20):
            try:
                os.replace(temp, self.pasta / nome)
                return
            except PermissionError:  # antivírus lendo bem nesse instante
                time.sleep(0.05)
        os.replace(temp, self.pasta / nome)

    @property
    def dados(self) -> dict:
        return self._ler("dados.json", {})

    def anotar(self, **novos) -> None:
        with self.trava:
            self._gravar("dados.json", {**self.dados, **novos})

    @property
    def ativa(self) -> bool:
        return bool(self.dados.get("ativa"))

    @property
    def pronta(self) -> bool:
        return self.ativa and self.banco.exists() and bool(self.dados.get("de"))

    @property
    def de(self) -> str:
        """“24/12 às 18:03”: de quando é a cópia."""
        d = self.dados.get("de") or ""
        return f"{d[8:10]}/{d[5:7]} às {d[11:16]}" if d else ""

    def fila(self) -> list[dict]:
        return self._ler("fila.json", [])

    def esperando(self) -> int:
        """Quantas operações faltam entrar no servidor (as da cópia aberta também)."""
        return sum(o["situacao"] == "esperando" for o in self.fila()) + (self._na_copia(ct.quantas) or 0)

    def lista(self) -> list[dict]:
        """O que falta entrar no servidor: o que já saiu da cópia e o que ainda está nela."""
        return self.fila() + [{**o, "situacao": "esperando", "motivo": ""} for o in self._na_copia(ct.ver_fila) or ()]

    def _na_copia(self, ler):
        if self.banco.exists() and self.dados.get("usada"):
            with contextlib.suppress(ct.sqlite3.Error):  # (a cópia ainda sem as tabelas da fila: nada foi feito nela)
                con = ct.sqlite3.connect(self.banco, timeout=5)
                try:
                    return ler(con)
                finally:
                    con.close()
        return None

    # ---------- um programa por vez neste computador ----------
    @contextlib.contextmanager
    def _so_eu(self):
        with self.trava:
            if self._arquivo_trava:
                yield
                return
            self._segurar()
            try:
                yield
            finally:
                self._soltar()

    def _segurar(self) -> None:
        self.pasta.mkdir(parents=True, exist_ok=True, mode=0o700)
        f = open(self.pasta / "trava", "a+b")  # noqa: SIM115 - fica aberto enquanto a cópia estiver em uso
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            raise EmUso("a cópia já está aberta em outra janela do OpenSAC neste computador") from None
        self._arquivo_trava = f

    def _soltar(self) -> None:
        if self._arquivo_trava:
            self._arquivo_trava.close()
            self._arquivo_trava = None

    # ---------- ligar e desligar ----------
    def ligar(self, api: ClienteApi, minutos: int = 5) -> None:
        d = self.dados
        if not d.get("chave") or d.get("servidor") != api.base_url:
            novo = api.copia_autorizar(platform.node() or "Terminal")
            if d.get("servidor") not in (None, api.base_url):
                self._apagar_banco()  # era de outro servidor
            self.anotar(servidor=api.base_url, chave=f"{novo['id']}:{novo['chave']}", marca=None)
        self.anotar(ativa=True, minutos=max(1, int(minutos)))

    def desligar(self, api: ClienteApi | None = None) -> None:
        """Apaga a cópia deste computador. O que ainda não entrou no servidor precisa ser resolvido antes."""
        if self.esperando() or self.fila():
            raise ErroApi("ainda há operações que não entraram no servidor: mande ou descarte antes de desligar")
        numero = str(self.dados.get("chave") or "").partition(":")[0]
        if api and numero.isdigit():
            with contextlib.suppress(ErroApi):
                api.copia_cancelar(int(numero))
        self._apagar_banco()
        self._gravar("dados.json", {"ativa": False})

    def _apagar_banco(self) -> None:
        with self._so_eu():
            for nome in ("banco.db", "banco.db-wal", "banco.db-shm", "resumos", "remendo", "remendo.pronto"):
                (self.pasta / nome).unlink(missing_ok=True)

    # ---------- conversar com o servidor ----------
    def _pedir(self, caminho: str, corpo: dict, espera: float):
        d = self.dados
        req = urllib.request.Request(d["servidor"] + caminho, method="POST", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json", "X-OpenSAC-Terminal": d["chave"]})
        return urllib.request.urlopen(req, timeout=espera)

    def servidor_ligado(self) -> bool:
        try:
            ClienteApi(self.dados["servidor"], timeout=3).publico()
            return True
        except (ErroApi, KeyError):
            return False

    def atualizar(self, progresso=None) -> bool:
        """Traz o que mudou no servidor desde a última vez. False: já estava em dia."""
        with self._so_eu():
            if self.url:
                raise ErroApi("a cópia está aberta: volte ao servidor para atualizar")
            self._terminar_remendo()
            if self.esperando():
                raise ErroApi("primeiro o que foi feito com o servidor desligado precisa entrar nele")
            resumos = self._resumos()
            try:
                r = self._pedir("/api/copia/baixar", {"marca": self.dados.get("marca") if resumos else None,
                                                     "resumos": base64.b64encode(resumos).decode()}, 60)
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    self._cancelada()
                raise ErroApi(_mensagem(e)) from None
            except OSError as e:
                raise ErroApi(f"não foi possível falar com o servidor: {getattr(e, 'reason', e)}") from None
            agora = datetime.now().isoformat(timespec="seconds")
            with r:
                if r.headers.get("Content-Type", "").startswith("application/json"):
                    self.anotar(de=agora, erro=None)
                    return False
                try:
                    marca = self._receber(r, resumos, progresso)
                except (OSError, struct.error, zlib.error, ValueError) as e:
                    raise ErroApi(f"a cópia não chegou inteira (fica a anterior): {e}") from None
            self._terminar_remendo()
            self.anotar(marca=marca, de=agora, erro=None, usada=False)
            return True

    def _cancelada(self) -> None:
        """O administrador tirou a autorização deste terminal: a cópia sai daqui."""
        if not self.esperando():
            self._apagar_banco()
        self.anotar(ativa=False, chave=None, marca=None, de=None)
        raise ErroApi("o administrador cancelou a cópia deste computador")

    def _resumos(self) -> bytes:
        """O resumo de cada pedaço da cópia de agora, para o servidor mandar só os diferentes."""
        if not self.banco.exists():
            return b""
        try:
            if not self.dados.get("usada"):
                guardado = (self.pasta / "resumos").read_bytes()
                if len(guardado) == 16 * ((self.banco.stat().st_size + ct.BLOCO - 1) // ct.BLOCO):
                    return guardado
        except OSError:
            pass
        with open(self.banco, "rb") as f:
            return b"".join(ct.resumo(p) for p in iter(lambda: f.read(ct.BLOCO), b""))

    def _receber(self, r, resumos: bytes, progresso) -> str:
        """Guarda os pedaços num arquivo à parte. Só depois de conferir que chegou tudo eles entram na cópia. Devolve a marca do servidor."""
        def ler(n: int) -> bytes:
            partes = b""
            while len(partes) < n:
                p = r.read(n - len(partes))
                if not p:
                    raise ValueError("a ligação caiu")
                partes += p
            return partes
        if ler(4) != ct.MARCA_INICIO:
            raise ValueError("resposta desconhecida do servidor")
        marca = ler(ler(1)[0]).decode()
        tamanho = struct.unpack(">Q", ler(8))[0]
        if shutil.disk_usage(self.pasta).free < max(0, tamanho - (self.banco.stat().st_size if self.banco.exists() else 0)) + 50_000_000:
            raise ValueError("falta espaço no disco deste computador")
        quantos = (tamanho + ct.BLOCO - 1) // ct.BLOCO
        novos = bytearray(resumos[:quantos * 16].ljust(quantos * 16, b"\0"))
        with open(self.pasta / "remendo", "wb") as f:
            f.write(struct.pack(">Q", tamanho))
            while True:
                i = struct.unpack(">I", ler(4))[0]
                if i == ct.FIM:
                    break
                n = struct.unpack(">I", ler(4))[0]
                if i >= quantos or n > ct.BLOCO * 2:
                    raise ValueError("pedaço inválido")
                dados = ler(n)
                pedaco = zlib.decompress(dados)
                novos[i * 16:i * 16 + 16] = ct.resumo(pedaco)
                f.write(struct.pack(">II", i, n) + dados)
                if progresso and i % 32 == 0:
                    progresso(int(100 * i / max(1, quantos)))
            if ler(16) != hashlib.blake2b(bytes(novos), digest_size=16).digest():
                raise ValueError("a conferência não bateu")
            f.flush()
            os.fsync(f.fileno())
        (self.pasta / "resumos").write_bytes(bytes(novos))
        os.replace(self.pasta / "remendo", self.pasta / "remendo.pronto")
        return marca

    def _terminar_remendo(self) -> None:
        """Põe os pedaços novos na cópia. Se faltar luz no meio, faz de novo na próxima vez: o remendo só some no fim."""
        pronto = self.pasta / "remendo.pronto"
        if not pronto.exists():
            return
        for fim in ("-wal", "-shm"):
            Path(f"{self.banco}{fim}").unlink(missing_ok=True)
        with open(pronto, "rb") as r, open(self.banco, "r+b" if self.banco.exists() else "w+b") as f:
            tamanho = struct.unpack(">Q", r.read(8))[0]
            while cabeca := r.read(8):
                i, n = struct.unpack(">II", cabeca)
                f.seek(i * ct.BLOCO)
                f.write(zlib.decompress(r.read(n)))
            f.truncate(tamanho)
            f.flush()
            os.fsync(f.fileno())
        self.anotar(usada=False)
        pronto.unlink()

    # ---------- trabalhar na cópia ----------
    def abrir(self) -> str:
        """Liga um servidor só deste computador em cima da cópia. Devolve o endereço dele."""
        from opensac_server.app import criar_servidor
        with self.trava:
            if self.url:
                return self.url
            self._segurar()
            try:
                self._terminar_remendo()
                self.anotar(usada=True)
                ct.preparar(str(self.banco))
                srv = criar_servidor(str(self.banco), "127.0.0.1", 0)
                srv.estado.fabrica, srv.estado.trava_copia = ct.fabrica(str(self.banco)), threading.Lock()
                srv.estado.copia_de = self.dados.get("de")
                threading.Thread(target=srv.serve_forever, daemon=True).start()
            except BaseException:
                self._soltar()
                raise
            self._srv, self.url = srv, f"http://127.0.0.1:{srv.server_address[1]}"
            return self.url

    def fechar(self) -> None:
        with self.trava:
            if not self.url:
                return
            self._srv.shutdown()
            with self._srv.estado.trava_copia:  # espera a gravação que estiver no meio
                self._srv.server_close()
            self._srv = self.url = None
            con = ct.sqlite3.connect(self.banco, timeout=5)
            try:
                con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                con.close()
            self._soltar()

    # ---------- entregar ao servidor ----------
    def _recolher(self) -> None:
        """Da cópia para a fila deste computador (repetir não duplica: cada operação tem o seu código)."""
        def guardar(operacoes: list[dict]) -> None:
            fila = self.fila()
            tem = {o["id"] for o in fila}
            self._gravar("fila.json", fila + [{**o, "situacao": "esperando", "motivo": ""} for o in operacoes if o["id"] not in tem])
        if self.banco.exists() and self.dados.get("usada"):
            ct.retirar(str(self.banco), guardar)

    def enviar(self) -> dict:
        """Manda, na ordem, o que foi feito com o servidor desligado. {"entraram": [...], "recusadas": n, "avisos": [...]}"""
        with self._so_eu():
            if self.url:
                raise ErroApi("a cópia está aberta: volte ao servidor para mandar")
            self._recolher()
            r = {"entraram": [], "recusadas": 0, "avisos": []}
            for o in self.fila():
                if o["situacao"] == "esperando":
                    resposta = self._mandar_uma(o)
                    if resposta is None:
                        r["recusadas"] += 1
                    else:
                        r["entraram"].append({"resumo": o["resumo"], "vendas": resposta.get("vendas") or []})
                        r["avisos"] += resposta.get("avisos") or []
            return r

    def _mandar_uma(self, o: dict, forcar: bool = False) -> dict | None:
        """None: o servidor não aceitou; fica na lista com o motivo. Sem ligação (ou servidor ainda ligando): ErroApi, e continua esperando."""
        operacao = {k: v for k, v in o.items() if k not in ("situacao", "motivo")}
        try:
            with self._pedir("/api/copia/receber", {"operacao": operacao, "forcar": forcar}, 120) as r:
                resposta = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 409:
                raise ErroApi(_mensagem(e)) from None
            self._marcar(o["id"], situacao="recusada", motivo=_mensagem(e))
            return None
        except (OSError, ValueError) as e:
            raise ErroApi(f"não foi possível falar com o servidor: {getattr(e, 'reason', e)}") from None
        self._gravar("fila.json", [x for x in self.fila() if x["id"] != o["id"]])
        entrou = {"resumo": o["resumo"], "quando": o["quando"], "login": o["login"], "vendas": resposta.get("vendas") or [], "avisos": resposta.get("avisos") or []}
        self._gravar("entraram.json", [entrou, *self._ler("entraram.json", [])][:GUARDAR_ENTRADAS])
        return resposta

    def _marcar(self, id_: str, **novos) -> None:
        self._gravar("fila.json", [{**x, **novos} if x["id"] == id_ else x for x in self.fila()])

    def entradas(self) -> list[dict]:
        return self._ler("entraram.json", [])

    def tentar_de_novo(self, id_: str, forcar: bool = False) -> bool:
        with self._so_eu():
            o = next(x for x in self.fila() if x["id"] == id_)
            return self._mandar_uma(o, forcar) is not None

    def descartar(self, id_: str) -> None:
        with self._so_eu():
            self._gravar("fila.json", [x for x in self.fila() if x["id"] != id_ or x["situacao"] != "recusada"])

    # ---------- sozinha, enquanto o programa está aberto ----------
    def passo(self) -> dict | None:
        """Uma volta do vigia: entrega o que espera e atualiza a cópia, se já for hora."""
        if not self.ativa or self.url:
            return None
        entrou = None
        if self.esperando():
            if not self.servidor_ligado():
                return None
            entrou = self.enviar()
            self.avisos.put(entrou)
        ultima = self.dados.get("de")
        velha = not ultima or (datetime.now() - datetime.fromisoformat(ultima)).total_seconds() >= 60 * int(self.dados.get("minutos") or 5)
        if entrou or velha or not self.banco.exists():
            self.atualizar()
        return entrou

    def vigiar(self) -> None:
        def rodar():
            while not self.parar.is_set():
                try:
                    self.passo()
                    self.erro = ""
                except Exception as e:  # noqa: BLE001 - sem rede agora: tenta na próxima volta
                    self.erro = str(e)
                self.parar.wait(OLHAR_A_CADA)
        threading.Thread(target=rodar, daemon=True, name="copia-do-banco").start()


def _mensagem(e: urllib.error.HTTPError) -> str:
    try:
        return json.loads(e.read()).get("erro") or f"erro {e.code}"
    except (ValueError, AttributeError, OSError):
        return f"erro {e.code}"
