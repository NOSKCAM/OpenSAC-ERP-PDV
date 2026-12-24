"""Venda em andamento guardada no servidor a cada item (Vendas e PDV), para não perder se o programa fechar sem querer.

É só uma cópia de trabalho: não mexe em estoque, caixa nem contas, não aparece nos relatórios e não vai para o
original. Ao concluir, guardar ou descartar a venda, o rascunho é apagado.
"""
import json
from datetime import datetime

from opensac_core.servicos import ErroNegocio

MAX_DADOS = 900_000  # uma venda com centenas de itens cabe folgado
TELAS = ("vendas", "pdv", "orcamento", "compra", "perda", "consumo", "doacao")


def salvar(con, id_: str, usuario: str, tela: str, dados: dict) -> None:
    id_ = str(id_ or "").strip()
    if not id_ or len(id_) > 64 or tela not in TELAS:
        raise ErroNegocio("rascunho inválido")
    texto = json.dumps(dados, ensure_ascii=False)
    if len(texto) > MAX_DADOS:
        raise ErroNegocio("venda grande demais para o rascunho")
    dono = con.execute("SELECT usuario FROM vendas_rascunho WHERE id = ?", (id_,)).fetchone()
    if dono and dono[0] != usuario:
        raise ErroNegocio("rascunho de outro usuário")
    con.execute("INSERT INTO vendas_rascunho (id, usuario, tela, dados, atualizado) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET dados = excluded.dados, tela = excluded.tela, atualizado = excluded.atualizado",
                (id_, usuario, tela, texto, datetime.now().isoformat(timespec="seconds")))
    con.commit()


def apagar(con, id_: str, usuario: str) -> None:
    con.execute("DELETE FROM vendas_rascunho WHERE id = ? AND usuario = ?", (str(id_ or ""), usuario))
    con.commit()


def listar(con, usuario: str, tela: str | None = None) -> list[dict]:
    sql = "SELECT id, tela, dados, atualizado FROM vendas_rascunho WHERE usuario = ?"
    args: list = [usuario]
    if tela:
        sql += " AND tela = ?"
        args.append(tela)
    return [{"id": r[0], "tela": r[1], "dados": json.loads(r[2]), "atualizado": r[3]}
            for r in con.execute(sql + " ORDER BY atualizado DESC", args)]
