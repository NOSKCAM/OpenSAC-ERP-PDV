"""Comparação de valores das tabelas (número, data dd/mm/aaaa ou texto) e filtro personalizado, sem tela."""
import re
from datetime import date

COMPARACOES = ["contém", "igual a", "começa com", "termina com", "maior que", "menor que", "maior ou igual a",
               "menor ou igual a", "vazio"]


# ---------- valores ----------
def valor_comparavel(texto):
    """Número (R$ 1.234,56 / 10% / 3,5), data (dd/mm/aaaa) ou texto em minúsculas — para ordenar e comparar."""
    t = str(texto).strip()
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})(?:\s.*)?", t)
    if m:
        try:
            return (1, date(int(m[3]), int(m[2]), int(m[1])).toordinal(), "")
        except ValueError:
            pass
    limpo = t.replace("R$", "").replace("%", "").replace(" ", "")
    if re.fullmatch(r"-?[\d.]*\d(,\d+)?", limpo):
        try:
            return (0, float(limpo.replace(".", "").replace(",", ".")), "")
        except ValueError:
            pass
    return (2, 0, t.lower())


def atende(valor: str, comparacao: str, alvo: str) -> bool:
    v, a = str(valor).strip(), str(alvo).strip()
    if comparacao == "vazio":
        return v == ""
    if comparacao in ("contém", "igual a", "começa com", "termina com"):
        vl, al = v.lower(), a.lower()
        return {"contém": al in vl, "igual a": vl == al, "começa com": vl.startswith(al), "termina com": vl.endswith(al)}[comparacao]
    cv, ca = valor_comparavel(v), valor_comparavel(a)
    if cv[0] != ca[0]:  # número com texto, por exemplo: não dá para comparar
        return False
    return {"maior que": cv > ca, "menor que": cv < ca, "maior ou igual a": cv >= ca, "menor ou igual a": cv <= ca}[comparacao]


def passa(valores: dict, condicoes: list[dict], modo: str = "E") -> bool:
    """condicoes: [{"coluna", "nao", "comparacao", "valor"}]; modo "E" (todas) ou "OU" (qualquer)."""
    if not condicoes:
        return True
    res = [atende(valores.get(c["coluna"], ""), c["comparacao"], c.get("valor", "")) != bool(c.get("nao")) for c in condicoes]
    return all(res) if modo == "E" else any(res)


# ---------- cadastros (registros em dicionário, não linhas de tabela) ----------
_DATA_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def texto_do_valor(valor) -> str:
    """Valor do banco como aparece na tela: 2,50; dd/mm/aaaa; Sim/Não — para filtrar e ordenar igual às tabelas."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    if isinstance(valor, (int, float)):
        return f"{valor:.2f}".replace(".", ",") if isinstance(valor, float) and valor != int(valor) else str(int(valor))
    m = _DATA_ISO.fullmatch(str(valor))
    return f"{m[3]}/{m[2]}/{m[1]}" if m else str(valor)


def aplicar_em_registros(registros: list[dict], filtro=None, ordem=None) -> list[dict]:
    """filtro = (condições, "E"/"OU") como no filtro personalizado; ordem = [(campo, decrescente)], o primeiro manda."""
    def textos(r):
        return {k: texto_do_valor(v) for k, v in r.items()}
    if filtro and filtro[0]:
        registros = [r for r in registros if passa(textos(r), filtro[0], filtro[1])]
    else:
        registros = list(registros)
    for campo, desc in reversed([k for k in (ordem or []) if k[0]]):
        registros.sort(key=lambda r, c=campo: valor_comparavel(texto_do_valor(r.get(c))), reverse=desc)
    return registros
