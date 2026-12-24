"""Exportar dados (como no manual): arquivo texto com os campos escolhidos, para o Excel, e arquivo padrão,
para levar cadastros a outro computador e importar lá. Sem tela: as janelas ficam em telas/exportar.py."""
from __future__ import annotations

import csv
import json
import re
from datetime import date

FORMATO = "opensac-arquivo-padrao"
VERSAO = 1
_NUMERO_NEGATIVO = re.compile(r"-[\d.,]+")


def _celula(valor) -> str:
    """Texto da célula; número com vírgula; = + - @ no começo vira texto no Excel (evita fórmula maliciosa)."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    if isinstance(valor, float):
        return f"{valor:.2f}".replace(".", ",") if valor != int(valor) else str(int(valor))
    texto = str(valor)
    if texto and texto[0] in "=+-@" and not _NUMERO_NEGATIVO.fullmatch(texto):
        return "'" + texto
    return texto


def gravar_texto(caminho: str, registros: list[dict], campos: list[tuple[str, str]]) -> int:
    """Arquivo texto separado por ; (o Excel abre), só com os campos escolhidos. Devolve quantas linhas."""
    with open(caminho, "w", newline="", encoding="utf-8-sig") as arq:
        w = csv.writer(arq, delimiter=";")
        w.writerow([rotulo for _chave, rotulo in campos])
        for r in registros:
            w.writerow([_celula(r.get(chave)) for chave, _rotulo in campos])
    return len(registros)


def gravar_padrao(caminho: str, tipo: str, registros: list[dict]) -> int:
    """Arquivo padrão: todos os dados de cada registro, para importar no OpenSAC de outro computador."""
    with open(caminho, "w", encoding="utf-8") as arq:
        json.dump({"formato": FORMATO, "versao": VERSAO, "tipo": tipo, "gerado_em": date.today().isoformat(),
                   "registros": registros}, arq, ensure_ascii=False, indent=1)
    return len(registros)


class ArquivoInvalido(ValueError):
    pass


def ler_padrao(caminho: str, tipo: str) -> list[dict]:
    """Lê um arquivo padrão do tipo pedido (clientes no cadastro de pessoas, produtos no de produtos...)."""
    try:
        with open(caminho, encoding="utf-8") as arq:
            dados = json.load(arq)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ArquivoInvalido(f"não foi possível ler o arquivo: {e}") from e
    if not isinstance(dados, dict) or dados.get("formato") != FORMATO:
        raise ArquivoInvalido("este não é um arquivo padrão do OpenSAC")
    if dados.get("tipo") != tipo:
        raise ArquivoInvalido(f"este arquivo é de “{dados.get('tipo')}”, e esta tela importa “{tipo}”")
    if dados.get("versao", 0) > VERSAO:
        raise ArquivoInvalido("arquivo feito por uma versão mais nova do OpenSAC; atualize este computador")
    registros = dados.get("registros")
    if not isinstance(registros, list) or not all(isinstance(r, dict) for r in registros):
        raise ArquivoInvalido("arquivo padrão sem a lista de registros")
    return registros


def separar_novos(registros: list[dict], existentes: list[dict], chaves: tuple[str, ...]) -> tuple[list[dict], int]:
    """Como no original: importa só o que ainda não existe aqui (não altera cadastros já existentes).
    Um registro já existe se bater em qualquer uma das `chaves` (ex.: código; CPF/CNPJ ou nome)."""
    def norm(v):
        return str(v).strip().upper() if v not in (None, "") else None
    vistos = {c: {norm(e.get(c)) for e in existentes} - {None} for c in chaves}
    novos, repetidos = [], 0
    for r in registros:
        if any(norm(r.get(c)) in vistos[c] for c in chaves if norm(r.get(c))):
            repetidos += 1
            continue
        novos.append(r)
        for c in chaves:
            if norm(r.get(c)):
                vistos[c].add(norm(r.get(c)))
    return novos, repetidos
