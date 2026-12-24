"""Horário de acesso pelo app de celular/navegador.

Cada usuário pode ter faixas de horário por dia da semana (ex.: seg–sáb 07:00–13:00 e 15:00–19:00).
Sem nenhuma faixa cadastrada, o usuário entra a qualquer hora (como sempre foi).
Quem gerencia usuários pode liberar alguém fora do horário por alguns minutos e encerrar a liberação na hora.
Vale só para o app (navegador); o terminal do computador não é afetado.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from opensac_core.servicos import ErroNegocio

DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")  # weekday(): 0 = segunda
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$")
MAX_MINUTOS = 24 * 60


def _min(hora: str) -> int:
    h, m = hora.split(":")
    return int(h) * 60 + int(m)


def existe(con, login: str) -> None:
    if con.execute("SELECT 1 FROM usuarios WHERE login = ?", (login,)).fetchone() is None:
        raise ErroNegocio(f"usuário {login} não existe")


def horarios(con, login: str) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT dia, inicio, fim FROM acesso_horarios WHERE login = ? ORDER BY dia, inicio", (login,))]


def salvar_horarios(con, login: str, lista: list) -> list[dict]:
    """Troca todas as faixas do usuário. Lista vazia = sem restrição de horário."""
    existe(con, login)
    limpas = []
    for f in lista or []:
        dia, inicio, fim = int(f["dia"]), str(f["inicio"]).strip(), str(f["fim"]).strip()
        if not 0 <= dia <= 6:
            raise ErroNegocio("dia da semana inválido")
        if not (_HORA.match(inicio) and _HORA.match(fim)):
            raise ErroNegocio(f"horário inválido em {DIAS[dia]}: use HH:MM, como 07:00")
        if _min(fim) <= _min(inicio):
            raise ErroNegocio(f"em {DIAS[dia]}, o fim ({fim}) precisa ser depois do início ({inicio})")
        limpas.append((dia, inicio, fim))
    limpas.sort()
    for (d1, _i1, f1), (d2, i2, _f2) in zip(limpas, limpas[1:]):
        if d1 == d2 and _min(i2) < _min(f1):
            raise ErroNegocio(f"em {DIAS[d1]} há faixas que se sobrepõem")
    with con:
        con.execute("DELETE FROM acesso_horarios WHERE login = ?", (login,))
        con.executemany("INSERT INTO acesso_horarios (login, dia, inicio, fim) VALUES (?, ?, ?, ?)",
                        [(login, *f) for f in limpas])
    return horarios(con, login)


def liberar(con, login: str, minutos, por: str, agora: datetime | None = None) -> str:
    """Libera o usuário fora do horário por `minutos`. Devolve até quando (ISO)."""
    existe(con, login)
    try:
        minutos = int(minutos)
    except (TypeError, ValueError):
        raise ErroNegocio("informe os minutos da liberação") from None
    if not 1 <= minutos <= MAX_MINUTOS:
        raise ErroNegocio(f"a liberação vai de 1 a {MAX_MINUTOS} minutos")
    ate = ((agora or datetime.now()) + timedelta(minutes=minutos)).isoformat(timespec="seconds")
    with con:
        con.execute("INSERT INTO acesso_liberacoes (login, ate, por) VALUES (?, ?, ?) "
                    "ON CONFLICT(login) DO UPDATE SET ate = excluded.ate, por = excluded.por", (login, ate, por))
    return ate


def encerrar(con, login: str) -> None:
    with con:
        con.execute("DELETE FROM acesso_liberacoes WHERE login = ?", (login,))


def _proximo(faixas: list[dict], agora: datetime) -> str | None:
    """Quando começa a próxima faixa, em texto ('hoje às 15:00', 'segunda às 07:00')."""
    for passo in range(8):
        dia = (agora.weekday() + passo) % 7
        for f in faixas:
            if f["dia"] == dia and (passo or _min(f["inicio"]) > agora.hour * 60 + agora.minute):
                quando = "hoje" if passo == 0 else "amanhã" if passo == 1 else DIAS[dia]
                return f"{quando} às {f['inicio']}"
    return None


def situacao(con, login: str, agora: datetime | None = None) -> dict:
    agora = agora or datetime.now()
    faixas = horarios(con, login)
    lib = con.execute("SELECT ate, por FROM acesso_liberacoes WHERE login = ?", (login,)).fetchone()
    liberado_ate = lib["ate"] if lib and lib["ate"] > agora.isoformat(timespec="seconds") else None
    minuto = agora.hour * 60 + agora.minute
    no_horario = any(f["dia"] == agora.weekday() and _min(f["inicio"]) <= minuto < _min(f["fim"]) for f in faixas)
    return {"restrito": bool(faixas), "no_horario": no_horario, "liberado_ate": liberado_ate,
            "liberado_por": lib["por"] if liberado_ate else None,
            "permitido": not faixas or no_horario or bool(liberado_ate),
            "proximo": None if no_horario else _proximo(faixas, agora), "horarios": faixas}


def mensagem_bloqueio(s: dict) -> str:
    texto = "Fora do seu horário de uso do app."
    if s.get("proximo"):
        texto += f" Volta a liberar {s['proximo']}."
    return texto + " Para usar agora, peça ao administrador uma liberação."
