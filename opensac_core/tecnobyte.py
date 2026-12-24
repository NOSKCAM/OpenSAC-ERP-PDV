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

GERAL_A_CADA = 3600      # segundos entre as conferências que olham também as vendas antigas
FORMAS = {1: "dinheiro", 2: "cheque", 3: "cheque_pre", 4: "crediario", 5: "credito", 7: "deposito", 8: "transferencia", 9: "pix"}
AVISO_SO_CONSULTA = "Com o Tecnobyte ao vivo ligado, o app só consulta: faça essa alteração no Tecnobyte."

# o que continua no banco do OpenSAC mesmo com a ponte ligada; o resto das consultas do app vai para a cópia do Tecnobyte
_DAQUI = ("/api/caixa/", "/api/preferencias", "/api/configuracoes", "/api/impressoras", "/api/notificacoes", "/api/backup",
          "/api/acesso", "/api/usuarios", "/api/atualizacao", "/api/remoto", "/api/auditoria", "/api/tecnobyte", "/api/diagnostico",
          "/api/empresa", "/api/logout", "/api/trocar-senha", "/api/sair-todos", "/api/tef", "/api/vendas/rascunhos")
_PODE_ENVIAR = ("/api/caixa/", "/api/preferencias", "/api/configuracoes", "/api/impressoras", "/api/notificacoes", "/api/backup",
                "/api/acesso", "/api/usuarios", "/api/remoto", "/api/tecnobyte", "/api/empresa", "/api/logout", "/api/trocar-senha",
                "/api/sair-todos", "/api/imprimir", "/api/avulsos")
# permissões que o app deixa de mostrar enquanto só consulta
_SO_LER = ("configuracoes:", "usuarios:", "diagnostico:")


def daqui(caminho: str) -> bool:
    return caminho.startswith(_DAQUI)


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


# ---------- ligação ----------
def opcoes(con) -> dict:
    v = configuracao.todas(con)
    return {"ativo": v["tecnobyte_ativo"] == "1", "banco": v["tecnobyte_banco"], "servidor": v["tecnobyte_servidor"] or "localhost",
            "porta": int(v["tecnobyte_porta"] or 3050), "minutos": max(1, int(v["tecnobyte_minutos"] or 5))}


def abrir(op: dict, espera: float | None = 20):
    """Conexão só de leitura com o Tecnobyte em uso. Erro vira frase que diz o que conferir."""
    from opensac_vault import fb_puro
    fb_puro._modulo()  # se faltar no programa instalado, aparece logo aqui
    if not op["banco"]:
        raise ErroNegocio("informe onde fica o banco do Tecnobyte (o arquivo dados.fdb)")
    if not fb_puro.ouvindo(op["servidor"], op["porta"]):
        raise ErroNegocio(f"o Firebird não respondeu em {op['servidor']}, porta {op['porta']}: confira se o computador do Tecnobyte está "
                          "ligado e se o serviço do Firebird está iniciado")
    senha = integracoes.segredos("tecnobyte").get("senha") or "masterkey"
    try:
        return fb_puro.conectar(op["banco"], op["servidor"], op["porta"], senha=senha, so_leitura=True, espera=espera, numeros_float=True)
    except Exception as e:  # noqa: BLE001 - o driver tem vários tipos de erro
        texto = str(e)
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
    return arquivo if arquivo and s.get("origem") == _origem(op) and Path(arquivo).exists() else None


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
    novo = str(Path(banco).with_name(f"{Path(banco).stem}_tecnobyte_{int(time.time())}.db"))
    _anotar(banco, fase="preparando", progresso="começando...", erro=None)
    ultimo = [0.0]

    def progresso(texto):
        if time.time() - ultimo[0] > 2:
            ultimo[0] = time.time()
            _anotar(banco, fase="preparando", progresso=str(texto).strip())
    fb = abrir(op, espera=None)
    try:
        espelho.primeira_copia(fb, novo, progresso, _levar_configuracoes(banco))
        ultimo_pagamento = _ultimo_pagamento(fb.cursor())
    except BaseException:
        _apagar(novo)
        raise
    finally:
        fb.close()
    agora = datetime.now().isoformat(timespec="seconds")
    _anotar(banco, fase="pronta", progresso=None, erro=None, arquivo=novo, origem=_origem(op), atualizado_em=agora, geral_em=time.time(),
            ultimo_pagamento=ultimo_pagamento)
    limpar_velhas(banco)


def _apagar(arquivo: str) -> None:
    for fim in ("", "-wal", "-shm"):
        with contextlib.suppress(OSError):  # em uso no Windows: sai na próxima vez
            Path(arquivo + fim).unlink(missing_ok=True)


def limpar_velhas(banco: str) -> None:
    atual = situacao(banco).get("arquivo")
    for velha in Path(banco).parent.glob(f"{Path(banco).stem}_tecnobyte_*.db"):
        if str(velha) != atual:
            _apagar(str(velha))


def atualizar(banco: str, op: dict, geral: bool = False) -> dict:
    from opensac_core import notificacoes
    from opensac_core.db import conectar
    from opensac_vault import espelho
    arquivo = copia(banco, op)
    con = conectar(arquivo)
    try:
        antes = notificacoes.retrato_das_vendas(con)
    finally:
        con.close()
    fb = abrir(op, espera=120)
    try:
        r = espelho.atualizar(fb, arquivo, geral, _levar_configuracoes(banco))
        ultimo_pagamento = _ultimo_pagamento(fb.cursor())
    finally:
        fb.close()
    marcas = {"geral_em": time.time()} if geral else {}
    _anotar(banco, fase="pronta", erro=None, atualizado_em=datetime.now().isoformat(timespec="seconds"), ultimo_pagamento=ultimo_pagamento, **marcas)
    if r["vendas"]:
        _avisar_vendas(banco, arquivo, antes)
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
class Ponte:
    """Uma linha só no servidor cuida da cópia. A primeira cópia roda em outro processo, com prioridade baixa, para não
    deixar os caixas lentos."""

    def __init__(self, banco: str):
        self.banco, self.acordar, self.refazer, self.trava = banco, threading.Event(), False, threading.Lock()

    def pedir(self, refazer: bool = False) -> None:
        self.refazer = self.refazer or refazer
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
        with self.trava:
            try:
                if self.refazer or copia(self.banco, op) is None:
                    self.refazer = False
                    self._primeira(op)
                else:
                    atualizar(self.banco, op, time.time() - (situacao(self.banco).get("geral_em") or 0) > GERAL_A_CADA)
            except Exception as e:  # noqa: BLE001 - a ponte nunca derruba o servidor
                _anotar(self.banco, fase="erro", erro=str(e)[:300])
                print(f"AVISO: Tecnobyte ao vivo: {type(e).__name__}: {e}")
        return op["minutos"] * 60

    def _primeira(self, op: dict) -> None:
        abrir(op).close()  # senha, endereço e serviço errados aparecem na hora
        congelado = getattr(sys, "frozen", False)
        if congelado and "espelho" not in os.environ.get("OPENSAC_MODOS", ""):
            fazer_copia(self.banco, op)  # programa instalado antes desta versão: faz aqui mesmo
            return
        comando = [sys.executable, "espelho"] if congelado else [sys.executable, "-m", "opensac_core.tecnobyte"]
        extra = {"creationflags": 0x00004000 | 0x08000000} if os.name == "nt" else {}  # prioridade baixa, sem janela
        r = subprocess.run([*comando, "--banco", self.banco], stdin=subprocess.DEVNULL, capture_output=True, check=False, **extra)
        if r.returncode != 0:
            raise ErroNegocio(situacao(self.banco).get("erro") or "a cópia do Tecnobyte parou no meio")

    def _rodar(self) -> None:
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


def _somar_pagamentos(cur, de: int, ate: int) -> dict:
    """O que foi pago no Tecnobyte entre dois números de pagamento: vendas, contas recebidas e contas pagas, por forma."""
    faixa = f"P.ID > {int(de)} AND P.ID <= {int(ate)}"
    plano = "LEFT JOIN PLANOCARTAO C ON C.ID = P.PLANOCARTAO_ID"
    vendas: dict[str, float] = {}
    troco: dict[int, float] = {}
    cur.execute(f"SELECT P.MEIOPAGTO, C.TIPOPAGTO, PV.VALOR, V.ID, V.VALORTROCO FROM PAGTO P JOIN PAGTOVENDA PV ON PV.PAGTO_ID = P.ID "
                f"JOIN VENDA V ON V.ID = PV.VENDA_ID {plano} WHERE {faixa} AND V.SITUACAO NOT IN (1, 6)")
    linhas = cur.fetchall()
    for meio, tipo, valor, venda, devolvido in linhas:
        forma = _nome_forma(meio, tipo)
        vendas[forma] = vendas.get(forma, 0) + float(valor or 0)
        troco[venda] = float(devolvido or 0)
    if troco:  # o valor em dinheiro de lá é o que o cliente entregou
        vendas["dinheiro"] = vendas.get("dinheiro", 0) - sum(troco.values())
    contas: dict[int, dict[str, float]] = {1: {}, 2: {}}
    cur.execute(f"SELECT T.SENTIDO, P.MEIOPAGTO, C.TIPOPAGTO, SUM(T.CAPITALPAGO + T.JUROPAGO) FROM PAGTO P JOIN PAGTOCRP X ON X.PAGTO_ID = P.ID "
                f"JOIN CRP T ON T.ID = X.CRP_ID {plano} WHERE {faixa} AND T.TIPO <> 3 GROUP BY 1, 2, 3")
    for sentido, meio, tipo, valor in cur.fetchall():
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
            somas = _somar_pagamentos(cur, r["de"], ate)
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
