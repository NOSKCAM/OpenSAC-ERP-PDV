"""Tecnobyte ao vivo: o app do celular consulta o Tecnobyte em uso e o caixa daqui soma as vendas de lá. Só leitura.

Desligado por padrão. Ligado, o servidor mantém ao lado do banco uma cópia do Tecnobyte (opensac_vault/espelho.py), que o
app consulta. Caixa, sangria, usuários e configurações continuam no banco do OpenSAC. O caixa lê os pagamentos direto do
Tecnobyte na hora, pela numeração: conta o que foi pago lá entre a abertura e o fechamento."""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from opensac_core import configuracao, integracoes
from opensac_core.servicos import ErroNegocio

OLHAR_A_CADA = 5         # segundos entre as perguntas "mexeram em alguma coisa?" (custa uns centésimos de segundo)
FOLGA = 12               # depois de ler, descansa 12 vezes o que demorou: num computador lento a leitura ocupa menos de um décimo dele
GERAL_A_CADA = 3600      # segundos entre as conferências que olham também as vendas antigas
FORMAS = {1: "dinheiro", 2: "cheque", 3: "cheque_pre", 4: "crediario", 5: "credito", 7: "deposito", 8: "transferencia", 9: "pix"}
AVISO_SO_CONSULTA = "Com o Tecnobyte ao vivo ligado, o app só consulta: faça essa alteração no Tecnobyte."

# o que continua no banco do OpenSAC mesmo com a ponte ligada; o resto das consultas do app vai para a cópia do Tecnobyte
_DAQUI = ("/api/caixa/", "/api/preferencias", "/api/configuracoes", "/api/impressoras", "/api/notificacoes", "/api/backup",
          "/api/acesso", "/api/usuarios", "/api/atualizacao", "/api/remoto", "/api/auditoria", "/api/tecnobyte", "/api/diagnostico",
          "/api/empresa", "/api/logout", "/api/trocar-senha", "/api/sair-todos", "/api/tef", "/api/vendas/rascunhos", "/api/copia")
_PODE_ENVIAR = ("/api/caixa/", "/api/preferencias", "/api/configuracoes", "/api/impressoras", "/api/notificacoes", "/api/backup",
                "/api/acesso", "/api/usuarios", "/api/remoto", "/api/tecnobyte", "/api/empresa", "/api/logout", "/api/trocar-senha",
                "/api/sair-todos", "/api/imprimir", "/api/avulsos")
# permissões que o app deixa de mostrar enquanto só consulta
_SO_LER = ("configuracoes:", "usuarios:", "diagnostico:")


def daqui(caminho: str) -> bool:
    return caminho.startswith(_DAQUI)


def so_daqui(caminho: str) -> bool:
    """Gravação que nunca vai para o Tecnobyte (caixa, usuários, rascunho...): na mão dupla nem espera a vez."""
    return daqui(caminho) and not caminho.startswith("/api/configuracoes")


def pode_enviar(caminho: str) -> bool:
    return caminho.startswith(_PODE_ENVIAR)


def so_consulta(permissoes) -> list[str]:
    """As permissões da pessoa sem as que gravam (o app usa isto para esconder os botões; quem barra é o servidor)."""
    from opensac_core import seguranca
    todas = {p for _area, itens in seguranca.CATALOGO for p, _texto in itens}
    return sorted(p for p in todas if seguranca.pode(permissoes, p) and (":ver" in p or p.startswith(_SO_LER)))


def exige_vendedor(permissoes) -> bool:
    """A pessoa só pode ver o que é do vendedor dela em alguma área."""
    from opensac_core import seguranca, vinculos_produto, vinculos_vendedor
    return not all(seguranca.pode(permissoes, p) for p in (*vinculos_vendedor.PERMISSOES.values(), vinculos_produto.PERMISSAO))


class SemLigacao(ErroNegocio):
    """O computador do Tecnobyte está desligado ou fora da rede."""


def caiu(e: BaseException) -> bool:
    """O erro é da rede (desligaram o computador, tiraram o cabo), e não do banco?"""
    texto = str(e).lower()
    return isinstance(e, (ConnectionError, TimeoutError)) or any(t in texto for t in (
        "connection lost", "connection shutdown", "error reading data", "error writing data", "unable to complete network", "connection refused",
        "can not recv", "cannot recv", "timed out", "unreachable", "broken pipe", "bad file descriptor",
        "_op_response:op_code"))  # cortada no meio de uma leitura: a resposta que vem em seguida é o resto da anterior


# ---------- ligação ----------
def opcoes(con) -> dict:
    v = configuracao.todas(con)
    return {"ativo": v["tecnobyte_ativo"] == "1", "banco": v["tecnobyte_banco"], "servidor": v["tecnobyte_servidor"] or "localhost",
            "porta": int(v["tecnobyte_porta"] or 3050), "minutos": max(1, int(v["tecnobyte_minutos"] or 5)), "na_hora": v["tecnobyte_na_hora"] == "1",
            "mao_dupla": v["tecnobyte_ativo"] == "1" and v["tecnobyte_mao_dupla"] == "1"}


def abrir(op: dict, espera: float | None = 20, gravar: bool = False):
    """Conexão só de leitura com o Tecnobyte em uso (`gravar`: a da mão dupla). Erro vira frase que diz o que conferir."""
    from opensac_vault import fb_puro
    fb_puro._modulo()  # se faltar no programa instalado, aparece logo aqui
    if not op["banco"]:
        raise ErroNegocio("informe onde fica o banco do Tecnobyte (o arquivo dados.fdb)")
    if not fb_puro.ouvindo(op["servidor"], op["porta"]):
        raise SemLigacao(f"o Firebird não respondeu em {op['servidor']}, porta {op['porta']}: confira se o computador do Tecnobyte está "
                          "ligado e se o serviço do Firebird está iniciado")
    senha = integracoes.segredos("tecnobyte").get("senha") or "masterkey"
    try:
        return fb_puro.conectar(op["banco"], op["servidor"], op["porta"], senha=senha, so_leitura=not gravar, ao_vivo=gravar, espera=espera, numeros_float=True)
    except Exception as e:  # noqa: BLE001 - o driver tem vários tipos de erro
        texto = str(e)
        if caiu(e):
            raise SemLigacao(f"a ligação com o Firebird em {op['servidor']} caiu: confira se o computador do Tecnobyte está ligado e na rede") from None
        if "user name and password" in texto:
            raise ErroNegocio("o Firebird recusou a senha do banco do Tecnobyte: digite a senha usada lá") from None
        if "open" in texto.lower() or "No such file" in texto or "CreateFile" in texto:
            raise ErroNegocio("não achei o arquivo do banco nesse endereço (é o caminho no computador do Tecnobyte, ex.: "
                              "C:\\Tecnobyte\\SAC_Plus\\dados.fdb)") from None
        raise ErroNegocio(f"não consegui abrir o banco do Tecnobyte: {texto.strip().splitlines()[-1][:150] if texto.strip() else 'sem detalhe'}") from None


def testar(op: dict) -> dict:
    fb = abrir(op)
    try:
        cur = fb.cursor()
        try:
            cur.execute("SELECT (SELECT COUNT(*) FROM PRODUTO), (SELECT COUNT(*) FROM PESSOA), (SELECT MAX(ID) FROM VENDA) FROM RDB$DATABASE")
            produtos, pessoas, venda = cur.fetchone()
        except Exception:  # noqa: BLE001
            raise ErroNegocio("esse banco abriu, mas não é o do Tecnobyte SAC") from None
        return {"produtos": produtos, "pessoas": pessoas, "ultima_venda": venda}
    finally:
        fb.close()


def procurar_banco() -> list[str]:
    """Onde o Tecnobyte costuma ficar neste computador."""
    if os.name != "nt":
        return []
    achados = []
    for raiz in ("C:\\", "D:\\", os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")):
        if raiz:
            with contextlib.suppress(OSError):
                achados += [str(a) for a in Path(raiz).glob("Tecnobyte*/*/*.fdb")]
    return achados


# ---------- cópia e situação ----------
def _arquivo_situacao(banco: str) -> Path:
    return Path(banco).with_suffix(".tecnobyte.json")


def situacao(banco: str) -> dict:
    try:
        return json.loads(_arquivo_situacao(banco).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _anotar(banco: str, **novos) -> dict:
    dados = {**situacao(banco), **novos}
    arq = _arquivo_situacao(banco)
    temp = arq.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    temp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):  # no Windows a troca falha se alguém estiver lendo bem nesse instante
        try:
            os.replace(temp, arq)
            break
        except PermissionError:
            time.sleep(0.05)
    return dados


def copia(banco: str, op: dict) -> str | None:
    """Arquivo da cópia pronta para consulta, ou None (ainda não terminou a primeira, ou é de outro banco)."""
    s = situacao(banco)
    arquivo = s.get("arquivo")
    if op.get("mao_dupla") and not _e_gemeo(banco):
        return None
    return arquivo if arquivo and s.get("origem") == _origem(op) and bool(s.get("gemeo")) == bool(op.get("mao_dupla")) and Path(arquivo).exists() else None


def _e_gemeo(banco: str) -> bool:
    """O banco da loja é mesmo o que veio do Tecnobyte (não um backup de antes da mão dupla, restaurado por cima)."""
    import sqlite3
    try:
        con = sqlite3.connect(f"file:{Path(banco).as_posix()}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return False
    try:
        return con.execute("SELECT 1 FROM sqlite_master WHERE name = 'espelho_marcas'").fetchone() is not None
    finally:
        con.close()


def separar(banco: str) -> None:
    """Mão dupla desligada: o banco da loja fica com os dados de agora e deixa de ser o gêmeo (religar faz tudo de novo, com backup)."""
    from opensac_vault import esperando
    esperando.separar(banco)
    _anotar(banco, gemeo=False, arquivo=None, erro=None)


def _origem(op: dict) -> str:
    return f"{op['servidor']}/{op['porta']}:{op['banco']}"


def _levar_configuracoes(banco: str):
    """O que é daqui e vale também nas consultas da cópia: configurações (nome da loja, logo, casas decimais) e quem é cada
    usuário no cadastro de vendedores (achado lá pelo nome), para as permissões por vendedor continuarem valendo. Sem senhas."""
    from opensac_core import codigos, etiquetas, pessoas, vendedor_externo
    from opensac_core.db import conectar
    con = conectar(banco)
    try:
        configuracao._garantir(con)
        linhas = [tuple(r) for r in con.execute("SELECT chave, valor FROM configuracoes WHERE chave NOT LIKE 'sac_%'")]
        quem = [tuple(r) for r in con.execute("SELECT u.login, v.nome FROM usuarios u JOIN vendedores v ON v.id = u.vendedor_id AND v.ativo = 1")]
    finally:
        con.close()

    def levar(c):
        configuracao._garantir(c)
        c.executemany("INSERT OR REPLACE INTO configuracoes (chave, valor) VALUES (?, ?)", linhas)
        c.execute("DELETE FROM usuarios")
        c.executemany("INSERT INTO usuarios (login, senha_hash, salt, vendedor_id) "
                      "SELECT ?, '', '', MIN(id) FROM vendedores WHERE nome = ? COLLATE NOCASE", quem)
        for preparar in (pessoas._sincronizar, etiquetas._garantir, vendedor_externo._tabela, codigos._tabela):
            preparar(c)  # o que as telas criam na primeira vez: na consulta a cópia não aceita gravação
    return levar


def fazer_copia(banco: str, op: dict) -> None:
    """A primeira cópia (ou refazer): arquivo novo ao lado; a troca só acontece quando ele fica pronto."""
    from opensac_vault import espelho
    if op.get("mao_dupla"):
        from opensac_vault import gemeo
        ao_fim = lambda con: gemeo.levar(con, banco)  # noqa: E731
    else:
        ao_fim = _levar_configuracoes(banco)
    novo = str(Path(banco).with_name(f"{Path(banco).stem}_tecnobyte_{int(time.time())}.db"))
    _anotar(banco, fase="preparando", progresso="começando...", erro=None)
    ultimo = [0.0]

    def progresso(texto):
        if time.time() - ultimo[0] > 2:
            ultimo[0] = time.time()
            _anotar(banco, fase="preparando", progresso=str(texto).strip())
    antes = situacao(banco)
    if op.get("mao_dupla") and not antes.get("gemeo") and antes.get("guardando_la") != _origem(op):  # se a cópia parar no meio, não repete o backup
        _anotar(banco, guardado_la=_guardar_tecnobyte(banco, op), guardando_la=_origem(op))
    fb = abrir(op, espera=None)
    try:
        espelho.primeira_copia(fb, novo, progresso, ao_fim)
        ultimo_pagamento = _ultimo_pagamento(fb.cursor())
    except BaseException:
        _apagar(novo)
        raise
    finally:
        fb.close()
    agora = datetime.now().isoformat(timespec="seconds")
    if op.get("mao_dupla"):
        guardado = _guardar_loja(banco)
        gemeo.trocar(novo, banco)
        _anotar(banco, guardado=guardado)
        novo = banco
    _anotar(banco, fase="pronta", progresso=None, erro=None, guardando_la=None, gemeo=bool(op.get("mao_dupla")), arquivo=novo, origem=_origem(op), atualizado_em=agora, mudou_em=agora, geral_em=time.time(),
            ultimo_pagamento=ultimo_pagamento)
    limpar_velhas(banco)


def _guardar_tecnobyte(banco: str, op: dict) -> str:
    """Antes da primeira gravação lá: um backup completo do Tecnobyte, feito pelo próprio Firebird na pasta do banco dele."""
    from opensac_vault import fb_puro
    _anotar(banco, progresso="fazendo um backup do Tecnobyte antes de começar...")
    pasta = op["banco"][:max(op["banco"].rfind("\\"), op["banco"].rfind("/")) + 1]
    destino = f"{pasta}Tecnobyte_antes_da_mao_dupla_{datetime.now():%Y%m%d_%H%M%S}.fbk"
    try:
        fb_puro.fazer_backup(op["banco"], destino, op["servidor"], op["porta"], senha=integracoes.segredos("tecnobyte").get("senha") or "masterkey")
    except Exception as e:  # noqa: BLE001
        raise ErroNegocio(f"a mão dupla não foi ligada: não consegui fazer o backup do Tecnobyte em {destino} ({str(e).strip()[:120]})") from None
    return destino


def _guardar_loja(banco: str) -> str:
    """O banco da loja como estava antes da mão dupla (só da primeira vez; refazer o gêmeo não troca o guardado)."""
    import sqlite3
    antes = situacao(banco)
    if antes.get("gemeo") and antes.get("guardado"):
        return antes["guardado"]
    destino = str(Path(banco).with_name(f"{Path(banco).stem}_antes_da_mao_dupla_{datetime.now():%Y%m%d_%H%M%S}.db"))
    de, para = sqlite3.connect(banco), sqlite3.connect(destino)
    try:
        de.backup(para)
        para.execute("UPDATE configuracoes SET valor = '0' WHERE chave = 'tecnobyte_mao_dupla'")  # restaurar este não grava lá
        para.commit()
    finally:
        de.close()
        para.close()
    return destino


def _apagar(arquivo: str) -> None:
    for fim in ("", "-wal", "-shm"):
        with contextlib.suppress(OSError):  # em uso no Windows: sai na próxima vez
            Path(arquivo + fim).unlink(missing_ok=True)


def limpar_velhas(banco: str) -> None:
    atual = situacao(banco).get("arquivo")
    for velha in Path(banco).parent.glob(f"{Path(banco).stem}_tecnobyte_*.db"):
        if str(velha) != atual:
            _apagar(str(velha))


def pulso(cur, con=None) -> tuple[int, frozenset, int | None]:
    """O contador de transações do banco, as que estão abertas agora e quantas foram deste programa. Toda gravação no Tecnobyte
    passa por uma transação: se o contador só andou com as nossas e nenhuma das abertas terminou, ninguém mexeu em nada."""
    from opensac_vault.fb_linhas import transacoes
    contar = (lambda: transacoes(con)) if hasattr(con, "hostname") else (lambda: (0, 1))
    cur.execute("SELECT 1 FROM RDB$DATABASE")  # a transação desta pergunta já começou
    cur.fetchone()
    antes = contar()
    cur.execute("SELECT MON$NEXT_TRANSACTION FROM MON$DATABASE")
    numero = cur.fetchone()[0]
    nossas = antes[0] if antes[0] == antes[1] and antes == contar() else None  # outra nossa começando agora mesmo: não dá para saber
    cur.execute("SELECT MON$TRANSACTION_ID FROM MON$TRANSACTIONS WHERE MON$TRANSACTION_ID <> CURRENT_TRANSACTION")
    return numero, frozenset(r[0] for r in cur.fetchall()), nossas


def parado(antes: tuple | None, agora: tuple) -> bool:
    if antes is None:
        return False
    contadas = len(antes) > 2 and len(agora) > 2 and None not in (antes[2], agora[2])
    return agora[0] - antes[0] <= (agora[2] - antes[2] if contadas else 1) and antes[1] <= agora[1]


def _ultima_venda(cur) -> int:
    """O contador de vendas de lá: uma venda começada e cancelada no Tecnobyte também gasta o número."""
    cur.execute("SELECT GEN_ID(SQ_VENDA_ID, 0) FROM RDB$DATABASE")
    return int(cur.fetchone()[0] or 0)


def atualizar(banco: str, op: dict, geral: bool = False, completa: bool = True, antes: tuple | None = None) -> dict:
    """`antes`: o pulso da última leitura; se nada mexeu desde então, devolve só o pulso novo, sem ler."""
    from opensac_core import notificacoes
    from opensac_core.db import conectar
    from opensac_vault import espelho
    arquivo, dona = copia(banco, op), bool(op.get("mao_dupla"))
    if arquivo is None:  # mudaram a ligação neste instante
        return {"mudou": False, "pulso": None, "leu": False}
    fb = abrir(op, espera=120)
    try:
        agora = pulso(fb.cursor(), fb)
        ultima_venda = _ultima_venda(fb.cursor()) if dona else None
        if not geral and parado(antes, agora):
            return {"mudou": False, "pulso": agora, "leu": False, "ultima_venda": ultima_venda}
        con = conectar(arquivo)
        try:
            vendas = notificacoes.retrato_das_vendas(con)
        finally:
            con.close()
        try:
            r = {**espelho.atualizar(fb, arquivo, geral, None if dona else _levar_configuracoes(banco), completa, dona), "pulso": agora, "leu": True,
                 "ultima_venda": ultima_venda}
        except espelho.CodigoTrocado:
            return {"mudou": True, "pulso": None, "leu": False, "refazer": True}
        ultimo_pagamento = _ultimo_pagamento(fb.cursor())
    finally:
        fb.close()
    quando = datetime.now().isoformat(timespec="milliseconds")
    marcas = {**({"geral_em": time.time()} if geral else {}), **({"mudou_em": quando} if r["mudou"] else {})}
    _anotar(banco, fase="pronta", erro=None, atualizado_em=quando[:19], ultimo_pagamento=ultimo_pagamento, **marcas)
    if r["vendas"]:
        _avisar_vendas(banco, arquivo, vendas)
    return r


def _avisar_vendas(banco: str, arquivo: str, antes: dict) -> None:
    from opensac_core import notificacoes
    from opensac_core.db import conectar
    con, dados = conectar(banco), conectar(arquivo)
    try:
        notificacoes.vendas_do_tecnobyte(con, dados, antes)
    except Exception as e:  # noqa: BLE001 - aviso que falha não atrapalha a leitura
        print(f"AVISO: notificação: {e}")
    finally:
        con.close()
        dados.close()


# ---------- trabalho em segundo plano ----------
def _devagar() -> None:
    """Windows: esta linha só usa o processador que sobra (os caixas e o Tecnobyte passam na frente)."""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority(ctypes.c_void_p(k.GetCurrentThread()), -2)


def mao_dupla(banco: str) -> dict | None:
    """Situação da mão dupla para quem vai gravar: None = desligada; {"pronta", "op", "erro", "progresso"}."""
    from opensac_core.db import conectar
    con = conectar(banco)
    try:
        op = opcoes(con)
    finally:
        con.close()
    if not op["mao_dupla"]:
        return None
    s = situacao(banco)
    return {"pronta": copia(banco, op) is not None, "op": op, **{k: s.get(k) for k in ("atualizado_em", "mudou_em")}, "erro": s.get("erro"), "progresso": s.get("progresso")}


def esperando_por_la(con) -> int:
    """Vendas feitas com o Tecnobyte desligado que ainda não entraram nele."""
    from opensac_vault import esperando
    return esperando.quantas(con, recusadas=True)


class Ponte:
    """Uma linha só no servidor cuida da cópia. A primeira cópia roda em outro processo, com prioridade baixa, para não
    deixar os caixas lentos."""

    def __init__(self, banco: str):
        self.banco, self.acordar, self.refazer, self.trava = banco, threading.Event(), False, threading.Lock()
        self.pulso, self.completa_em, self.anotado_em, self.ultima_venda = None, 0.0, 0.0, 0
        self.novidade, self.versao, self.recusadas = threading.Condition(), "", False

    def _publicar(self) -> None:
        """Acorda os aplicativos que estão esperando novidade."""
        s = situacao(self.banco)
        versao = f"{s.get('mudou_em') or ''}{'!' if s.get('erro') else ''}"
        with self.novidade:
            if versao != self.versao:
                self.versao = versao
                self.novidade.notify_all()

    def esperar(self, versao: str, segundos: float) -> str:
        """Segura o pedido do aplicativo até algo mudar (ou o tempo acabar): a novidade chega na hora e com poucos pedidos."""
        with self.novidade:
            self.novidade.wait_for(lambda: self.versao != versao, segundos)
            return self.versao

    def pedir(self, refazer: bool = False, recusadas: bool = False) -> None:
        self.recusadas = self.recusadas or recusadas
        self.refazer, self.pulso = self.refazer or refazer, None
        self.acordar.set()

    def ligar(self) -> None:
        threading.Thread(target=self._rodar, daemon=True, name="tecnobyte").start()

    def _opcoes(self) -> dict:
        from opensac_core.db import conectar
        con = conectar(self.banco)
        try:
            return opcoes(con)
        finally:
            con.close()

    def volta(self) -> float:
        """Faz o que estiver na hora e devolve quantos segundos esperar."""
        op = self._opcoes()
        if not op["ativo"]:
            return 60
        inicio, espera = time.time(), op["minutos"] * 60
        with self.trava:
            try:
                recusadas, self.recusadas = self.recusadas, False
                self._mandar_espera(op, recusadas)
                if self.refazer or copia(self.banco, op) is None:
                    self.refazer = False
                    self._primeira(op)
                    self.pulso = None
                    espera = OLHAR_A_CADA if op["na_hora"] else espera
                else:
                    espera = self._ler(op, inicio, espera)
            except Exception as e:  # noqa: BLE001 - a ponte nunca derruba o servidor
                if situacao(self.banco).get("erro") != str(e)[:300]:  # o mesmo erro de novo (computador dele desligado): não repete o aviso
                    _anotar(self.banco, fase="erro", erro=str(e)[:300])
                    print(f"AVISO: Tecnobyte ao vivo: {type(e).__name__}: {e}")
                self.pulso = None
                if op["na_hora"]:  # volta sozinho pouco depois de ligarem o computador do Tecnobyte
                    espera = min(espera, 30 if copia(self.banco, op) else 60)
        self._publicar()
        return espera

    def gravar(self, op: dict, fazer, espera: bool = False, origem_id: int | None = None):
        """Mão dupla: roda `fazer(con)` com a conexão que grava nos dois bancos. `espera`: é uma venda nova; se o computador do
        Tecnobyte estiver desligado, ela fica guardada com número provisório e entra lá quando ele voltar (esperando.py)."""
        from opensac_vault import esperando
        if not self.trava.acquire(timeout=90):
            raise ErroNegocio("o servidor está lendo o Tecnobyte: tente de novo em um minuto")
        try:
            try:
                self._mandar_espera(op)
                return self._gravar(op, fazer, exige_ligacao=espera)
            except SemLigacao:
                if not espera:
                    raise
                self.pulso = None
                return esperando.guardar(self.banco, fazer, origem_id)
        except BaseException:
            self.pulso = None  # não se sabe até onde foi: a próxima leitura confere tudo
            raise
        finally:
            self.trava.release()
            if self.pulso is None:
                self.acordar.set()

    def _gravar(self, op: dict, fazer, exige_ligacao: bool = False):
        """Se o Tecnobyte mexer no mesmo registro bem nesse instante, lê o que mudou e faz de novo, com o que ele gravou."""
        from opensac_core.db import conectar
        from opensac_vault import mao_dupla as md
        for tentativa in range(5):
            if tentativa:
                self.pulso = None
                time.sleep(0.2 * tentativa)
            try:
                self._em_dia(op)
                md.conferir_envio(self.banco)
            except ErroNegocio:  # sem ligação agora: o que é só daqui (lista, impressão) grava do mesmo jeito
                if exige_ligacao:
                    raise
            con = conectar(self.banco, md.Dupla)
            try:
                con.ligar(lambda: abrir(op, espera=60, gravar=True))
                resposta = fazer(con)
                if con.mandou:  # os outros aparelhos ficam sabendo na hora (o que é nosso não precisa ser lido de volta)
                    _anotar(self.banco, mudou_em=datetime.now().isoformat(timespec="milliseconds"))
                    self.ultima_venda = con.numeros["VENDA"]
                    self._publicar()
                return resposta
            except md.Refazer:
                if con.mandou:
                    raise ErroNegocio("o Tecnobyte mudou este registro no meio da gravação: só uma parte foi feita. Confira antes de repetir") from None
            finally:
                con.fechar()
        raise ErroNegocio("o Tecnobyte está usando este registro agora: feche a tela dele lá, ou tente de novo em instantes")

    def _mandar_espera(self, op: dict, recusadas: bool = False) -> int:
        """Voltou a ligação: as vendas guardadas entram no Tecnobyte, na ordem em que foram feitas. Antes de ler o que mudou lá."""
        from opensac_core.db import conectar
        from opensac_vault import esperando
        with contextlib.closing(conectar(self.banco)) as con:
            if recusadas:
                esperando.tentar_de_novo(con)
            if not op.get("mao_dupla") or not esperando.quantas(con) or copia(self.banco, op) is None:
                return 0
            abrir(op).close()  # só tira as provisórias com a ligação funcionando
            fila = esperando.recolher(con)
        for i in fila:
            try:
                self._gravar(op, lambda c, i=i: esperando.enviar(c, i), exige_ligacao=True)
            except SemLigacao:
                raise
            except Exception as e:  # noqa: BLE001 - uma que não entra não segura as outras; fica na lista com o motivo
                with contextlib.closing(conectar(self.banco)) as con:
                    esperando.recusar(con, i, str(e) or type(e).__name__)
        _anotar(self.banco, mudou_em=datetime.now().isoformat(timespec="milliseconds"))
        return len(fila)

    def _em_dia(self, op: dict) -> None:
        """Antes de gravar, traz o que mudou lá desde a última leitura."""
        try:
            r = atualizar(self.banco, op, completa=False, antes=self.pulso)
        except Exception as e:
            if caiu(e):
                raise SemLigacao("a ligação com o Tecnobyte caiu") from None
            raise
        self.pulso, self.ultima_venda = r["pulso"], r.get("ultima_venda") or self.ultima_venda
        if r.get("refazer"):
            self.refazer = True  # trocaram o código de uma pessoa lá: a próxima volta refaz o gêmeo

    def _ler(self, op: dict, inicio: float, espera: float) -> float:
        s = situacao(self.banco)
        geral = inicio - (s.get("geral_em") or 0) > GERAL_A_CADA
        completa = not op["na_hora"] or inicio - self.completa_em >= espera
        r = atualizar(self.banco, op, geral, completa, self.pulso if op["na_hora"] and not s.get("erro") else None)
        self.pulso, self.ultima_venda = r["pulso"], r.get("ultima_venda") or self.ultima_venda
        if r.get("refazer"):
            self.refazer = True
            return 0.1
        if r["leu"]:
            self.anotado_em = inicio
            if completa:
                self.completa_em = inicio
        elif inicio - self.anotado_em >= 60:  # nada mudou, mas foi conferido: a hora mostrada anda (sem gravar no disco a cada 5 segundos)
            self.anotado_em = inicio
            _anotar(self.banco, atualizado_em=datetime.now().isoformat(timespec="seconds"))
        return min(60, max(OLHAR_A_CADA, (time.time() - inicio) * FOLGA)) if op["na_hora"] else espera

    def _primeira(self, op: dict) -> None:
        abrir(op).close()  # senha, endereço e serviço errados aparecem na hora
        congelado = getattr(sys, "frozen", False)
        if congelado and "espelho" not in os.environ.get("OPENSAC_MODOS", ""):
            fazer_copia(self.banco, op)  # programa instalado antes desta versão: faz aqui mesmo
            return
        comando = [sys.executable, "espelho"] if congelado else [sys.executable, "-m", "opensac_core.tecnobyte"]
        extra = {"creationflags": 0x00004000 | 0x08000000} if os.name == "nt" else {}  # prioridade baixa, sem janela
        r = subprocess.run([*comando, "--banco", self.banco], stdin=subprocess.DEVNULL, capture_output=True, check=False,
                           cwd=None if congelado else Path(__file__).resolve().parents[1], **extra)
        if r.returncode != 0:
            raise ErroNegocio(situacao(self.banco).get("erro") or "a cópia do Tecnobyte parou no meio")

    def _rodar(self) -> None:
        _devagar()
        self._publicar()
        while True:
            espera = self.volta()
            self.acordar.wait(espera)
            self.acordar.clear()


def main(argv=None) -> None:
    import argparse
    import gc

    from opensac_core.db import conectar
    gc.disable()  # processo curto que só copia: sem a faxina automática termina uns 15% antes
    p = argparse.ArgumentParser(prog="opensac-espelho")
    p.add_argument("--banco", required=True)
    banco = p.parse_args(argv).banco
    con = conectar(banco)
    try:
        op = opcoes(con)
    finally:
        con.close()
    try:
        fazer_copia(banco, op)
    except Exception as e:  # noqa: BLE001
        _anotar(banco, fase="erro", erro=str(e)[:300])
        raise SystemExit(1) from None


# ---------- caixa ----------
def _um(cur, sql: str) -> int:
    cur.execute(sql)
    return int(cur.fetchone()[0] or 0)


def _ultimo_pagamento(cur) -> int:
    return _um(cur, "SELECT GEN_ID(SQ_PAGTO_ID, 0) FROM RDB$DATABASE")


def _nome_forma(meio, tipo_plano) -> str:
    return "debito" if meio == 5 and tipo_plano == 1 else FORMAS.get(meio, "dinheiro")


def _somar_pagamentos(cur, de: int, ate: int, daqui: frozenset = frozenset()) -> dict:
    """O que foi pago no Tecnobyte entre dois números de pagamento: vendas, contas recebidas e contas pagas, por forma.
    `daqui`: os que o OpenSAC gravou lá (mão dupla); o caixa já os conta como dele."""
    faixa = f"P.ID > {int(de)} AND P.ID <= {int(ate)}"
    plano = "LEFT JOIN PLANOCARTAO C ON C.ID = P.PLANOCARTAO_ID"
    vendas: dict[str, float] = {}
    troco: dict[int, float] = {}
    cur.execute(f"SELECT P.ID, P.MEIOPAGTO, C.TIPOPAGTO, PV.VALOR, V.ID, V.VALORTROCO FROM PAGTO P JOIN PAGTOVENDA PV ON PV.PAGTO_ID = P.ID "
                f"JOIN VENDA V ON V.ID = PV.VENDA_ID {plano} WHERE {faixa} AND V.SITUACAO NOT IN (1, 6)")
    for pagto, meio, tipo, valor, venda, devolvido in cur.fetchall():
        if pagto in daqui:
            continue
        forma = _nome_forma(meio, tipo)
        vendas[forma] = vendas.get(forma, 0) + float(valor or 0)
        troco[venda] = float(devolvido or 0)
    if troco:  # o valor em dinheiro de lá é o que o cliente entregou
        vendas["dinheiro"] = vendas.get("dinheiro", 0) - sum(troco.values())
    contas: dict[int, dict[str, float]] = {1: {}, 2: {}}
    cur.execute(f"SELECT P.ID, T.SENTIDO, P.MEIOPAGTO, C.TIPOPAGTO, SUM(T.CAPITALPAGO + T.JUROPAGO) FROM PAGTO P JOIN PAGTOCRP X ON X.PAGTO_ID = P.ID "
                f"JOIN CRP T ON T.ID = X.CRP_ID {plano} WHERE {faixa} AND T.TIPO <> 3 GROUP BY 1, 2, 3, 4")
    for pagto, sentido, meio, tipo, valor in cur.fetchall():
        if pagto in daqui:
            continue
        forma = _nome_forma(meio, tipo)
        contas[sentido][forma] = contas[sentido].get(forma, 0) + float(valor or 0)

    def limpo(d):
        return {k: round(v, 2) for k, v in d.items() if round(v, 2)}
    return {"vendas": limpo(vendas), "recebido": limpo(contas[1]), "pago": limpo(contas[2]), "quantidade": len(troco)}


def ao_abrir_caixa(con, caixa_id: int) -> None:
    """Guarda em que pagamento o Tecnobyte está. Só um caixa por vez soma as vendas de lá (senão contariam em dobro)."""
    op = opcoes(con)
    if not op["ativo"] or con.execute("SELECT 1 FROM caixa_tecnobyte t JOIN caixas c ON c.id = t.caixa_id WHERE c.fechado_em IS NULL "
                                      "AND c.id <> ?", (caixa_id,)).fetchone():
        return
    try:
        fb = abrir(op, espera=10)
        try:
            ultimo = _ultimo_pagamento(fb.cursor())
        finally:
            fb.close()
    except Exception:  # noqa: BLE001 - computador do Tecnobyte desligado: o caixa abre do mesmo jeito, a partir da última leitura
        ultimo = situacao(con.execute("PRAGMA database_list").fetchone()[2]).get("ultimo_pagamento")
        if ultimo is None:
            raise ErroNegocio("não consegui ler o Tecnobyte para começar o caixa: ligue o computador dele e tente de novo, ou desligue "
                              "“Tecnobyte ao vivo” em Ferramentas") from None
    con.execute("INSERT OR REPLACE INTO caixa_tecnobyte (caixa_id, de, ate) VALUES (?, ?, ?)", (caixa_id, ultimo, ultimo))


def do_caixa(con, caixa: dict) -> dict | None:
    """Somas do Tecnobyte neste caixa. Aberto: lê na hora; sem ligação usa a última leitura e avisa. Fechado: o que valeu no fechamento."""
    r = con.execute("SELECT * FROM caixa_tecnobyte WHERE caixa_id = ?", (caixa["id"],)).fetchone()
    if r is None:
        return None
    vazio = {"vendas": {}, "recebido": {}, "pago": {}, "quantidade": 0}
    guardado = {**vazio, **json.loads(r["somas"] or "{}"), "lido_em": r["lido_em"], "aviso": None}
    if caixa["fechado_em"]:
        return guardado
    try:
        fb = abrir(opcoes(con), espera=10)
        try:
            cur = fb.cursor()
            ate = _ultimo_pagamento(cur)
            somas = _somar_pagamentos(cur, r["de"], ate, frozenset(x[0] for x in con.execute("SELECT id FROM pagamentos_enviados WHERE id > ?", (r["de"],))))
        finally:
            fb.close()
    except Exception as e:  # noqa: BLE001 - o caixa abre mesmo sem o Tecnobyte
        quando = f"às {r['lido_em'][11:16]}" if r["lido_em"] else "nunca"
        return {**guardado, "aviso": f"Sem ligação com o Tecnobyte agora (última leitura: {quando}). {e}"}
    lido = datetime.now().isoformat(timespec="seconds")
    if json.dumps(somas, sort_keys=True) != (r["somas"] or "") or ate != r["ate"]:
        con.execute("UPDATE caixa_tecnobyte SET ate = ?, somas = ?, lido_em = ? WHERE caixa_id = ?",
                    (ate, json.dumps(somas, sort_keys=True), lido, caixa["id"]))
        con.commit()
    return {**somas, "lido_em": lido, "aviso": None}


if __name__ == "__main__":
    main()
