"""Mão dupla com o computador do Tecnobyte desligado: a venda é feita na hora com um número provisório e espera aqui.

A venda provisória fica no banco da loja (dá para ver e imprimir) e, inteira, na fila `vendas_esperando`. Quando o Tecnobyte
volta: 1) a provisória sai do banco (o estoque volta ao que era na última leitura); 2) lê o que mudou lá; 3) a mesma venda entra
nos dois bancos com o número definitivo, com os preços, a data e o caixa de quando foi feita. A fila só é marcada como enviada
na mesma gravação em que a venda entra: se faltar luz no meio, ela continua esperando.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from opensac_core.servicos import ErroNegocio
from opensac_vault.importar_movimentos import ORCAMENTO_ESPELHO

PROVISORIO = 800_000_000  # as vendas esperando usam esta faixa de números (os orçamentos do Tecnobyte usam a de 900 milhões)
AVISO = ("O computador do Tecnobyte está desligado ou sem rede: a venda foi guardada com número provisório e recebe o número "
         "definitivo sozinha quando ele voltar.")
# o que uma venda cria, na ordem em que volta a ser gravado; coluna -> a que tabela ela se refere
_TABELAS = ("vendas", "itens_venda", "pagamentos_venda", "titulos", "cheques", "dados_cartao", "recebiveis_cartao", "movimentos_bancarios",
            "vendas_importadas", "valores_extras")
_LIGA = {"venda_id": "vendas", "origem_id": "vendas", "pagamento_id": "pagamentos_venda", "titulo_id": "titulos", "titulo_origem_id": "titulos",
         "cheque_id": "cheques", "movimento_id": "movimentos_bancarios"}


class Provisoria(sqlite3.Connection):
    """Conexão comum que anota tudo o que a venda criou; só confirma no fim, junto com a fila."""
    mesmo_numero = True
    _segurar = False

    def ligar(self) -> None:
        self.execute("CREATE TEMP TABLE criadas (tabela TEXT, linha INTEGER, PRIMARY KEY (tabela, linha)) WITHOUT ROWID")
        self.execute("CREATE TEMP TABLE baixou (produto INTEGER PRIMARY KEY, quanto REAL NOT NULL)")
        existem = {r[0] for r in self.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for t in (t for t in _TABELAS if t in existem):
            self.execute(f"CREATE TEMP TRIGGER criou_{t} AFTER INSERT ON main.{t} BEGIN INSERT OR IGNORE INTO criadas VALUES ('{t}', NEW.rowid); END")
            self.execute(f"CREATE TEMP TRIGGER tirou_{t} AFTER DELETE ON main.{t} BEGIN DELETE FROM criadas WHERE tabela = '{t}' AND linha = OLD.rowid; END")
        self.execute("CREATE TEMP TRIGGER mudou_estoque AFTER UPDATE OF estoque ON main.produtos WHEN NEW.estoque <> OLD.estoque BEGIN "
                     "INSERT OR IGNORE INTO baixou VALUES (NEW.id, 0); UPDATE baixou SET quanto = quanto + NEW.estoque - OLD.estoque WHERE produto = NEW.id; END")
        super().commit()
        self._segurar = True

    def proximo_numero(self, _orcamento: bool) -> int:
        maior = self.execute("SELECT MAX(COALESCE((SELECT MAX(id) FROM vendas WHERE id > ? AND id < ?), 0), COALESCE((SELECT MAX(provisorio) FROM vendas_esperando), 0))",
                             (PROVISORIO, ORCAMENTO_ESPELHO)).fetchone()[0]
        return max(maior, PROVISORIO) + 1

    def commit(self) -> None:
        if not self._segurar:
            super().commit()

    def confirmar(self) -> None:
        self._segurar = False
        super().commit()


def guardar(banco: str, fazer, origem_id: int | None = None):
    """Faz a venda (`fazer(con)`: a mesma função da rota) só no banco da loja e a põe na fila. Devolve a resposta da rota."""
    from opensac_core.db import conectar
    con = conectar(banco, Provisoria)
    try:
        con.ligar()
        resposta = fazer(con)
        if not isinstance(resposta, tuple) or resposta[0] >= 300:
            con.rollback()
            return resposta
        numero = resposta[1]["id"]
        dados = {t: [dict(r) for i, in con.execute("SELECT linha FROM criadas WHERE tabela = ? ORDER BY linha", (t,)).fetchall()
                     for r in con.execute(f"SELECT * FROM {t} WHERE rowid = ?", (i,))] for t in _TABELAS}
        if not dados["vendas"]:  # o mesmo envio repetido: a venda já estava guardada
            con.rollback()
            return resposta
        for t in dados:
            for d in dados[t]:
                d.pop("sac_id", None)
        dados["estoque"] = [list(r) for r in con.execute("SELECT produto, quanto FROM baixou WHERE ABS(quanto) > 0.0005")]
        dados["origem"] = origem_id
        con.execute("INSERT INTO vendas_esperando (provisorio, quando, total, dados) VALUES (?, ?, ?, ?)",
                    (numero, datetime.now().isoformat(timespec="seconds"), resposta[1]["total"], json.dumps(dados, ensure_ascii=False)))
        con.confirmar()
        return resposta[0], {**resposta[1], "provisoria": numero > PROVISORIO, "aviso": AVISO if numero > PROVISORIO else
                             AVISO.replace("com número provisório e recebe o número definitivo sozinha", "e entra lá sozinha")}
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def quantas(con, recusadas: bool = False) -> int:
    situacoes = "'esperando', 'recolhida', 'recusada'" if recusadas else "'esperando', 'recolhida'"
    return con.execute(f"SELECT COUNT(*) FROM vendas_esperando WHERE situacao IN ({situacoes})").fetchone()[0]


def listar(con) -> list[dict]:
    """O que ainda não entrou no Tecnobyte e o que entrou nos últimos dias (com o número definitivo)."""
    linhas = con.execute("SELECT id, provisorio, quando, total, situacao, numero, erro FROM vendas_esperando "
                         "WHERE situacao <> 'enviada' OR quando > date('now', '-3 days') ORDER BY id DESC LIMIT 200").fetchall()
    return [dict(r) for r in linhas]


def definitivo(con, venda_id: int) -> int:
    """Número provisório de uma venda que já entrou no Tecnobyte -> o número dela agora."""
    if not PROVISORIO < venda_id < ORCAMENTO_ESPELHO:
        return venda_id
    r = con.execute("SELECT numero FROM vendas_esperando WHERE provisorio = ? AND numero IS NOT NULL ORDER BY id DESC LIMIT 1", (venda_id,)).fetchone()
    return r[0] if r else venda_id


def recolher(con) -> list[int]:
    """Tira do banco da loja as vendas provisórias (os dados seguem na fila), antes de ler o Tecnobyte. Devolve as que vão ser enviadas."""
    con.execute("BEGIN IMMEDIATE")
    con.execute("PRAGMA defer_foreign_keys = ON")
    for r in con.execute("SELECT id, provisorio, dados FROM vendas_esperando WHERE situacao = 'esperando'").fetchall():
        dados = json.loads(r["dados"])
        for t in reversed(_TABELAS):
            for d in dados.get(t, ()):
                if "id" in d:
                    con.execute(f"DELETE FROM {t} WHERE id = ?", (d["id"],))
                elif "venda_id" in d:
                    con.execute(f"DELETE FROM {t} WHERE venda_id = ?", (d["venda_id"],))
        con.executemany("UPDATE produtos SET estoque = ROUND(estoque - ?, 3) WHERE id = ?", [(q, p) for p, q in dados["estoque"]])
        con.execute("UPDATE vendas SET convertido_em = NULL WHERE convertido_em = ?", (r["provisorio"],))
        con.execute("UPDATE vendas_esperando SET situacao = 'recolhida' WHERE id = ?", (r["id"],))
    ids = [r[0] for r in con.execute("SELECT id FROM vendas_esperando WHERE situacao = 'recolhida' ORDER BY id")]
    con.commit()
    return ids


def enviar(con, fila_id: int) -> int:
    """Grava a venda da fila pela conexão da mão dupla (`con`): entra nos dois bancos, com o número definitivo."""
    r = con.execute("SELECT * FROM vendas_esperando WHERE id = ?", (fila_id,)).fetchone()
    if r["situacao"] == "enviada":
        return r["numero"]
    dados, provisorio = json.loads(r["dados"]), r["provisorio"]
    venda = dados["vendas"][0]
    marca, diario = f"{r['quando']}|{provisorio}|{r['total']}", _diario(con)
    ja = (venda["chave"] and con.execute("SELECT id FROM vendas WHERE chave = ?", (venda["chave"],)).fetchone()) or (
        marca in diario and con.execute("SELECT id FROM vendas WHERE id = ? AND ABS(total - ?) < 0.005", (diario[marca], r["total"])).fetchone())
    if ja:
        numero = ja[0]
    else:
        numero = _gravar(con, dados, provisorio, venda)
    con.execute("UPDATE vendas_esperando SET situacao = 'enviada', numero = ?, erro = NULL WHERE id = ?", (numero, fila_id))
    con.commit()
    _arquivo_diario(con).write_text(json.dumps(dict([*diario.items(), (marca, numero)][-2000:])), encoding="utf-8")
    return numero


def _arquivo_diario(con) -> Path:
    return Path(con.execute("PRAGMA database_list").fetchone()[2]).with_suffix(".enviadas.json")


def _diario(con) -> dict[str, int]:
    """As que já entraram no Tecnobyte, fora do banco da loja: restaurar um backup antigo do OpenSAC não manda a venda duas vezes."""
    try:
        return json.loads(_arquivo_diario(con).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(con, dados: dict, provisorio: int, venda: dict) -> int:
    sac_id = None
    la = con.execute("SELECT orcamento, convertido_em, estornada, sac_id FROM vendas WHERE id = ?", (provisorio,)).fetchone()
    fechada = la is not None and not (la["orcamento"] and not la["estornada"])
    if provisorio < PROVISORIO and fechada and not dados.get("nova"):
        raise ErroNegocio(f"a venda {provisorio} já foi concluída ou cancelada no Tecnobyte. Mandar de novo: entra como outra venda. "
                          "Descartar: vale só a de lá")
    if provisorio < PROVISORIO and not fechada:  # venda que estava em aberto lá: conclui a mesma
        numero, sac_id = provisorio, la["sac_id"] if la else None
        con.execute("DELETE FROM itens_venda WHERE venda_id = ?", (numero,))
        con.execute("DELETE FROM vendas WHERE id = ?", (numero,))
    else:
        numero = con.proximo_numero(bool(venda["orcamento"]))
    novos: dict[str, dict[int, int]] = {t: {} for t in _TABELAS}
    novos["vendas"][provisorio] = numero

    def ajeitar(tabela: str, d: dict) -> dict:
        s = {}
        for coluna, valor in d.items():
            if coluna == "id" or valor is None:
                continue
            if coluna in _LIGA:
                valor = novos[_LIGA[coluna]].get(valor, valor)
            elif isinstance(valor, str) and coluna != "chave" and provisorio > PROVISORIO:
                valor = valor.replace(str(provisorio), str(numero))  # “Venda nº …”, documento 123-1
            elif coluna == "documento" and numero != provisorio and valor.startswith(f"{provisorio}-"):
                valor = f"{numero}{valor[len(str(provisorio)):]}"
            s[coluna] = valor
        return s
    con.execute("PRAGMA defer_foreign_keys = ON")
    for tabela in _TABELAS:
        for d in dados.get(tabela, ()):
            linha = ajeitar(tabela, d)
            if tabela == "vendas":
                linha.update(id=numero, sac_id=sac_id)
            i = con.execute(f"INSERT INTO {tabela} ({', '.join(linha)}) VALUES ({', '.join('?' * len(linha))})", list(linha.values())).lastrowid
            if "id" in d:
                novos[tabela][d["id"]] = i
    con.executemany("UPDATE produtos SET estoque = ROUND(estoque + ?, 3) WHERE id = ?", [(q, p) for p, q in dados["estoque"]])
    if dados.get("origem") and dados["origem"] != numero:
        con.execute("UPDATE vendas SET convertido_em = ? WHERE id = ? AND convertido_em IS NULL", (numero, dados["origem"]))
    return numero


def recusar(con, fila_id: int, motivo: str) -> None:
    con.execute("UPDATE vendas_esperando SET situacao = 'recusada', erro = ? WHERE id = ?", (motivo[:300], fila_id))
    con.commit()


def tentar_de_novo(con, situacoes: str = "'recusada'") -> None:
    """As recusadas voltam para a fila (já estão fora do banco da loja). A que era para concluir uma venda já fechada lá entra como outra."""
    for r in con.execute(f"SELECT id, dados FROM vendas_esperando WHERE situacao IN ({situacoes})").fetchall():
        con.execute("UPDATE vendas_esperando SET situacao = 'recolhida', erro = NULL, dados = ? WHERE id = ?",
                    (json.dumps({**json.loads(r["dados"]), "nova": True}, ensure_ascii=False), r["id"]))
    con.commit()


def descartar(con, fila_id: int) -> float:
    """Desiste de uma recusada (ela já não está nas vendas nem mexe no estoque). Devolve o total, para a auditoria."""
    r = con.execute("SELECT total FROM vendas_esperando WHERE id = ? AND situacao = 'recusada'", (fila_id,)).fetchone()
    if r is None:
        raise ErroNegocio("só dá para descartar uma venda recusada pelo Tecnobyte")
    con.execute("DELETE FROM vendas_esperando WHERE id = ?", (fila_id,))
    con.commit()
    return r["total"]


class Separada(sqlite3.Connection):
    """Para desligar a mão dupla: as vendas que ainda esperavam entram só no banco da loja, com a numeração normal."""
    def proximo_numero(self, _orcamento: bool) -> int:
        return self.execute("SELECT MAX(COALESCE((SELECT MAX(id) FROM vendas WHERE id < ?1), 0), COALESCE((SELECT MAX(provisorio) FROM vendas_esperando "
                            "WHERE provisorio < ?1), 0)) + 1", (PROVISORIO,)).fetchone()[0]


def separar(banco: str) -> None:
    """Mão dupla desligada: nada fica esperando, os orçamentos ganham números normais e a próxima venda segue a última."""
    from opensac_core.db import conectar
    con = conectar(banco, Separada)
    try:
        recolher(con)
        tentar_de_novo(con, "'recusada', 'recolhida'")
        for (i,) in con.execute("SELECT id FROM vendas_esperando WHERE situacao = 'recolhida' ORDER BY id").fetchall():
            enviar(con, i)
        con.execute("BEGIN IMMEDIATE")
        con.execute("PRAGMA defer_foreign_keys = ON")
        tabelas = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE '%venda_id%'")]
        com_venda = [t for t in tabelas if any(c[1] == "venda_id" for c in con.execute(f"PRAGMA table_info({t})"))]
        for (i,) in con.execute("SELECT id FROM vendas WHERE id > ? ORDER BY id", (ORCAMENTO_ESPELHO,)).fetchall():
            novo = con.proximo_numero(True)
            con.execute("UPDATE vendas SET id = ? WHERE id = ?", (novo, i))
            con.execute("UPDATE vendas SET convertido_em = ? WHERE convertido_em = ?", (novo, i))
            for t in com_venda:
                con.execute(f"UPDATE {t} SET venda_id = ? WHERE venda_id = ?", (novo, i))
        con.execute("UPDATE sqlite_sequence SET seq = (SELECT COALESCE(MAX(id), 0) FROM vendas) WHERE name = 'vendas'")
        for tabela in ("espelho_marcas", "espelho_usuarios"):
            con.execute(f"DROP TABLE IF EXISTS {tabela}")
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
