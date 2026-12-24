"""Relatórios simples do OpenSAC-Core."""
from datetime import date


def vendas_por_periodo(con, inicio: str, fim: str):
    """Vendas confirmadas (não orçamentos) entre duas datas ISO, inclusive."""
    return con.execute(
        "SELECT id, cliente_id, data, total FROM vendas "
        "WHERE orcamento = 0 AND data BETWEEN ? AND ? ORDER BY data, id",
        (inicio, fim),
    ).fetchall()


def total_vendido(con, inicio: str, fim: str) -> float:
    linhas = vendas_por_periodo(con, inicio, fim)
    return round(sum(l["total"] for l in linhas), 2)


def inadimplencia(con, hoje: str | None = None):
    """Títulos a receber vencidos e ainda não quitados, com saldo e dias de atraso."""
    hoje_d = date.fromisoformat(hoje) if hoje else date.today()
    linhas = con.execute(
        "SELECT id, parte, parcela, valor, pago, vencimento FROM titulos "
        "WHERE tipo = 'receber' AND quitado = 0 AND vencimento < ? ORDER BY vencimento",
        (hoje_d.isoformat(),),
    ).fetchall()
    resultado = []
    for l in linhas:
        atraso = (hoje_d - date.fromisoformat(l["vencimento"])).days
        resultado.append({
            "titulo_id": l["id"],
            "cliente_id": l["parte"],
            "parcela": l["parcela"],
            "saldo": round(l["valor"] - l["pago"], 2),
            "dias_atraso": atraso,
        })
    return resultado


LIMITE_LEMBRETES = 500  # a janela abre no login: nunca carregar milhares de linhas


def _contas_lembrete(con, tipo: str, hoje: date) -> list[dict]:
    """Contas em aberto vencidas ou vencendo hoje, mais recentes primeiro (usa o índice tipo, quitado, vencimento)."""
    from opensac_core.financeiro import juros_atraso
    parte = ("LEFT JOIN clientes c ON c.id = t.parte LEFT JOIN pessoas p ON p.id = c.pessoa_id" if tipo == "receber"
             else "LEFT JOIN fornecedores c ON c.id = t.parte LEFT JOIN pessoas p ON p.id = c.pessoa_id")
    linhas = con.execute(
        f"SELECT t.*, c.nome AS nome_parte, p.nome_usual AS nome_usual FROM titulos t {parte} "
        "WHERE t.tipo = ? AND t.quitado = 0 AND t.vencimento <= ? ORDER BY t.vencimento DESC, t.id DESC LIMIT ?",
        (tipo, hoje.isoformat(), LIMITE_LEMBRETES)).fetchall()
    saida = []
    for t in linhas:
        saldo = round(t["valor"] - t["pago"], 2)
        juro = juros_atraso(saldo, t["juro_mensal"], t["vencimento"], hoje.isoformat())
        saida.append({"id": t["id"], "parte": t["parte"], "nome": t["nome_parte"] or f"({t['parte']})",
                      "nome_usual": t["nome_usual"] or "", "documento": t["documento"] or "", "parcela": t["parcela"],
                      "emissao": t["emissao"] or "", "vencimento": t["vencimento"], "origem_id": t["origem_id"],
                      "juro_mensal": t["juro_mensal"], "observacao": t["observacao"] or "",
                      "dias_atraso": (hoje - date.fromisoformat(t["vencimento"])).days,
                      "sem_juro": saldo, "juro": juro, "com_juro": round(saldo + juro, 2)})
    return saida


def lembretes(con, hoje: str | None = None, receber: bool = True, pagar: bool = True,
              aniversarios: bool = True) -> dict:
    """O que a janela Lembretes mostra ao entrar: contas vencidas/vencendo hoje e aniversariantes do dia."""
    hoje_d = date.fromisoformat(hoje) if hoje else date.today()
    aniv = []
    if aniversarios:
        aniv = [dict(r) for r in con.execute(
            "SELECT id, nome, nome_usual, data_nascimento FROM pessoas WHERE data_nascimento LIKE ? ORDER BY nome LIMIT ?",
            (f"%-{hoje_d:%m-%d}", LIMITE_LEMBRETES))]
    return {"data": hoje_d.isoformat(),
            "receber": _contas_lembrete(con, "receber", hoje_d) if receber else [],
            "pagar": _contas_lembrete(con, "pagar", hoje_d) if pagar else [],
            "aniversarios": aniv}


def painel(con, hoje: str | None = None) -> dict:
    """Resumo da tela inicial: vendas do dia, contas do dia/atrasadas e produtos abaixo do mínimo."""
    hoje = hoje or date.today().isoformat()
    v = con.execute("SELECT COUNT(*) n, COALESCE(SUM(total), 0) t FROM vendas "
                    "WHERE orcamento = 0 AND estornada = 0 AND data = ?", (hoje,)).fetchone()
    def contas(tipo, cond):
        r = con.execute(f"SELECT COUNT(*) n, COALESCE(SUM(valor - pago), 0) t FROM titulos "
                        f"WHERE tipo = ? AND quitado = 0 AND {cond}", (tipo, hoje)).fetchone()
        return {"quantidade": r["n"], "valor": round(r["t"], 2)}
    baixo = con.execute("SELECT codigo, descricao, estoque, estoque_minimo FROM produtos "
                        "WHERE ativo = 1 AND servico = 0 AND estoque_minimo > 0 AND estoque <= estoque_minimo ORDER BY estoque LIMIT 10").fetchall()
    return {"data": hoje,
            "vendas_hoje": {"quantidade": v["n"], "total": round(v["t"], 2)},
            "receber_hoje": contas("receber", "vencimento = ?"),
            "receber_atrasado": contas("receber", "vencimento < ?"),
            "pagar_hoje": contas("pagar", "vencimento = ?"),
            "pagar_atrasado": contas("pagar", "vencimento < ?"),
            "estoque_baixo": [dict(b) for b in baixo]}
