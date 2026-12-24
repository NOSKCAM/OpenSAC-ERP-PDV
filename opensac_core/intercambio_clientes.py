"""Importação e exportação de clientes em CSV."""
import csv
from pathlib import Path

from opensac_core import servicos as s
from opensac_core.seguranca import celula_segura


def exportar_clientes(con, destino: Path) -> int:
    linhas = con.execute(
        "SELECT c.nome, c.documento, c.email, g.nome AS grupo FROM clientes c "
        "LEFT JOIN grupos_clientes g ON g.id = c.grupo_id ORDER BY c.nome"
    ).fetchall()
    with open(destino, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["nome", "documento", "email", "grupo"])
        for l in linhas:
            w.writerow([celula_segura(l["nome"]), celula_segura(l["documento"]),
                        celula_segura(l["email"]), celula_segura(l["grupo"])])
    return len(linhas)


def importar_clientes(con, origem: Path) -> tuple[int, list[str]]:
    importados = 0
    erros: list[str] = []
    with open(origem, newline="", encoding="utf-8") as f:
        for n, linha in enumerate(csv.DictReader(f, delimiter=";"), start=2):
            try:
                s.cadastrar_cliente(
                    con,
                    linha["nome"].strip(),
                    documento=(linha.get("documento") or "").strip() or None,
                    email=(linha.get("email") or "").strip() or None,
                    grupo=(linha.get("grupo") or "").strip() or None,
                )
                importados += 1
            except Exception as e:
                erros.append(f"linha {n}: {e}")
    return importados, erros
