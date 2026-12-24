"""Importação e exportação de cadastros em CSV (clientes e produtos)."""
import csv
from pathlib import Path

from opensac_core import servicos as s
from opensac_core.seguranca import celula_segura


def exportar_produtos(con, destino: Path) -> int:
    linhas = con.execute(
        "SELECT codigo, descricao, unidade, ncm, preco, custo, estoque FROM produtos ORDER BY codigo"
    ).fetchall()
    with open(destino, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["codigo", "descricao", "unidade", "ncm", "preco", "custo", "estoque"])
        for l in linhas:
            w.writerow([celula_segura(l["codigo"]), celula_segura(l["descricao"]), celula_segura(l["unidade"]),
                        celula_segura(l["ncm"]),
                        f"{l['preco']:.2f}", f"{l['custo']:.2f}", f"{l['estoque']:g}"])
    return len(linhas)


def importar_produtos(con, origem: Path) -> tuple[int, list[str]]:
    """Importa produtos. Linhas com erro são puladas e listadas no retorno."""
    importados = 0
    erros: list[str] = []
    with open(origem, newline="", encoding="utf-8") as f:
        for n, linha in enumerate(csv.DictReader(f, delimiter=";"), start=2):
            try:
                s.cadastrar_produto(
                    con,
                    linha["codigo"].strip(),
                    linha["descricao"].strip(),
                    float(linha["preco"].replace(",", ".")),
                    custo=float(linha.get("custo") or 0),
                    unidade=linha.get("unidade") or "UN",
                    ncm=linha.get("ncm") or None,
                )
                importados += 1
            except Exception as e:  # linha ruim não derruba a importação inteira
                erros.append(f"linha {n}: {e}")
    return importados, erros
