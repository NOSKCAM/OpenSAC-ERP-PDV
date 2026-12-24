"""Descobre as impressoras instaladas no computador (Windows: PowerShell; Linux/Mac: lpstat). Sem nomes de marca no código."""
from __future__ import annotations

import re

from opensac_core.impressao_remota import listar_locais

PALAVRAS_CUPOM = ("termic", "térmic", "thermal", "receipt", "cupom", "pos", "80", "58")


def listar() -> list[dict]:
    """[{'nome': ..., 'padrao': bool}]. Lista vazia se não der para consultar (sem impressora ou sem permissão)."""
    return listar_locais()


def papel_provavel(nome: str) -> str:
    """Palpite pelo nome: parece impressora de cupom? Devolve 'bobina58', 'bobina80' ou 'a4'."""
    n = nome.lower()
    if re.search(r"\b58\b|58\s*mm", n):
        return "bobina58"
    if any(p in n for p in PALAVRAS_CUPOM):
        return "bobina80"
    return "a4"
