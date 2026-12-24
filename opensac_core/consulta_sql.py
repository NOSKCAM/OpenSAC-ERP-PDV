"""Ferramentas > Consulta SQL (só leitura) e Ajustar geradores de códigos.

Consulta parametrizada como no original: cada :nome no SQL vira um campo para digitar, sem mexer no script.
Só lê: usa a mesma conexão do Filtro SQL (somente leitura + porteiro do SQLite); usuários, auditoria,
configurações e colunas de senha/token ficam de fora."""
import re
import sqlite3

from opensac_core.filtro_sql import abrir_leitura
from opensac_core.servicos import ErroNegocio

_PARAM = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")
TEMPO_MAXIMO = 60.0  # segundos: uma consulta esquecida não prende o servidor


def parametros(sql: str) -> list[str]:
    """Nomes dos :parâmetros do SQL, na ordem em que aparecem (sem repetir); ignora o que está entre aspas."""
    sem_textos = re.sub(r"'(?:[^']|'')*'", "''", sql or "")
    vistos: list[str] = []
    for nome in _PARAM.findall(sem_textos):
        if nome not in vistos:
            vistos.append(nome)
    return vistos


def executar(caminho_banco: str, sql: str, valores: dict | None = None, limite: int = 1000) -> dict:
    """Roda um SELECT/WITH e devolve {"colunas", "linhas", "tem_mais"}; `limite` linhas por vez (a tela pede mais)."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        raise ErroNegocio("digite a consulta SQL")
    valores = {k: v for k, v in (valores or {}).items() if k in parametros(sql)}
    faltam = [p for p in parametros(sql) if p not in valores]
    if faltam:
        raise ErroNegocio(f"informe o valor de: {', '.join(faltam)}")
    con = abrir_leitura(caminho_banco, TEMPO_MAXIMO)
    try:
        try:
            cur = con.execute(sql, valores)
        except sqlite3.Warning:
            raise ErroNegocio("uma consulta por vez (sem ; no meio)") from None
        except sqlite3.DatabaseError as e:
            msg = str(e)
            if "one statement" in msg:
                msg = "uma consulta por vez (sem ; no meio)"
            elif "interrupted" in msg:
                msg = f"passou de {TEMPO_MAXIMO:.0f} segundos e foi interrompida"
            elif "not authorized" in msg or "prohibited" in msg:
                msg = "a consulta SQL só lê dados (SELECT); usuários, auditoria e configurações ficam de fora"
            raise ErroNegocio(msg if msg.startswith(("uma consulta", "a consulta", "passou")) else f"erro na consulta: {msg}") from None
        if cur.description is None:
            raise ErroNegocio("a consulta SQL só lê dados (SELECT)")
        linhas = cur.fetchmany(max(1, int(limite)) + 1)
        tem_mais = len(linhas) > limite
        return {"colunas": [d[0] for d in cur.description], "linhas": [list(l) for l in linhas[:limite]], "tem_mais": tem_mais}
    finally:
        con.close()


def ajustar_geradores(con) -> list[dict]:
    """Reinicia a contagem automática de cada área a partir do último código cadastrado, quando ficou para trás.
    Nunca volta para baixo: um número de venda/conta já usado (mesmo excluído) não é dado de novo."""
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'sqlite_sequence'").fetchone() is None:
        return []
    ajustados = []
    for nome, seq in con.execute("SELECT name, seq FROM sqlite_sequence").fetchall():
        if not re.fullmatch(r"\w+", nome or ""):
            continue
        existe = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (nome,)).fetchone()
        maior = con.execute(f"SELECT COALESCE(MAX(rowid), 0) FROM {nome}").fetchone()[0] if existe else 0
        if maior > (seq or 0):
            con.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = ?", (maior, nome))
            ajustados.append({"area": nome, "antes": seq, "agora": maior})
    con.commit()
    return ajustados
