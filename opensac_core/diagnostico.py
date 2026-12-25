"""Solucionador de problemas do banco: verifica e corrige só o que é seguro.

Cada verificação devolve um `Achado` (ok / aviso / erro). As que têm correção
segura trazem `corrigivel=True`; `corrigir()` copia o banco antes de mexer.
Nada aqui apaga dados de negócio: o que é duvidoso só é relatado.
"""
import os
import shutil
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from opensac_core import seguranca
from opensac_core.dinheiro import BRUTO_ITEM_VENDA, num_txt
from opensac_core.servicos import ErroNegocio, normalizar_documento

OK, AVISO, ERRO = "ok", "aviso", "erro"
ICONE = {OK: "✔", AVISO: "⚠", ERRO: "✘"}


@dataclass
class Achado:
    id: str
    titulo: str
    status: str
    detalhe: str = ""
    sugestao: str = ""          # o que fazer quando não dá para corrigir sozinho
    corrigivel: bool = False    # existe correção automática segura
    itens: list = field(default_factory=list)

    def como_dict(self):
        return {"id": self.id, "titulo": self.titulo, "status": self.status, "detalhe": self.detalhe,
                "sugestao": self.sugestao, "corrigivel": self.corrigivel, "itens": self.itens[:20]}


def _amostra(linhas, formato, limite=5):
    itens = [formato(l) for l in linhas]
    return itens[:limite] + ([f"... e mais {len(itens) - limite}"] if len(itens) > limite else [])


# conta com data de recebimento foi baixada de propósito, mesmo valendo mais que o pago: cancelada, com desconto, ou recebida
# em parte (o resto é outra conta). Só a marcada como quitada SEM baixa está errada; reabrir as outras cobraria o cliente de novo
_SEM_BAIXA = "COALESCE(data_recebimento, '') = '' AND COALESCE(forma_recebimento, '') = ''"


def _resultado(id_, titulo, linhas, formato, mensagem, sugestao="", status=ERRO, corrigivel=False):
    if not linhas:
        return Achado(id_, titulo, OK, "Tudo certo.")
    return Achado(id_, titulo, status, f"{len(linhas)} {mensagem}", sugestao, corrigivel, _amostra(linhas, formato))


# ---------- verificações ----------

def _integridade(con):
    linhas = [r[0] for r in con.execute("PRAGMA integrity_check")]
    if linhas == ["ok"]:
        return Achado("integridade", "Integridade do arquivo do banco", OK, "O banco está íntegro.")
    return Achado("integridade", "Integridade do arquivo do banco", ERRO, "O arquivo do banco está danificado.",
                  "Pare de usar o sistema e restaure o último backup pelo OpenSAC-Vault.", False, linhas[:5])


def _orfaos(con):
    linhas = con.execute("PRAGMA foreign_key_check").fetchall()
    return _resultado("orfaos", "Registros ligados a algo que não existe", linhas,
                      lambda l: f"{l[0]} #{l[1]} aponta para {l[2]} inexistente",
                      "registro(s) apontam para cadastros que sumiram.",
                      "Restaure um backup ou recadastre o item que falta.")


def _codigos_produto(con):
    linhas = con.execute("SELECT UPPER(TRIM(codigo)) c, COUNT(*) n FROM produtos GROUP BY c HAVING n > 1").fetchall()
    return _resultado("codigo_duplicado", "Códigos de produto repetidos", linhas,
                      lambda l: f"código {l['c']} em {l['n']} produtos", "código(s) repetido(s).",
                      "Edite um dos produtos e dê outro código.")


def _documentos(con):
    ruins, dups = [], {}
    for tabela in ("clientes", "fornecedores"):
        for r in con.execute(f"SELECT id, nome, documento FROM {tabela} WHERE documento IS NOT NULL"):
            try:
                n = normalizar_documento(r["documento"])
            except ErroNegocio:
                ruins.append((tabela, r["id"], r["nome"], r["documento"], None))
                continue
            if n != r["documento"]:
                ruins.append((tabela, r["id"], r["nome"], r["documento"], n))
            dups.setdefault((tabela, n), []).append(r["id"])
    repetidos = [(k, v) for k, v in dups.items() if len(v) > 1]
    if not ruins and not repetidos:
        return Achado("documentos", "CPF/CNPJ dos cadastros", OK, "Tudo certo.")
    arrumaveis = [r for r in ruins if r[4]]
    itens = [f"{t[:-1]} #{i} ({n}): '{d}' " + (f"→ {novo}" if novo else "é inválido") for t, i, n, d, novo in ruins[:5]]
    itens += [f"{k[0][:-1]}s {v} têm o mesmo documento" for k, v in repetidos[:5]]
    return Achado("documentos", "CPF/CNPJ dos cadastros", AVISO if not repetidos else ERRO,
                  f"{len(ruins)} fora do padrão, {len(repetidos)} repetido(s).",
                  "Corrija à mão os inválidos/repetidos; os só mal formatados o botão arruma.",
                  bool(arrumaveis), itens)


def _estoque_negativo(con):
    linhas = con.execute("SELECT id, codigo, descricao, estoque FROM produtos WHERE estoque < 0 AND servico = 0").fetchall()
    return _resultado("estoque_negativo", "Estoque negativo", linhas,
                      lambda l: f"{l['codigo']} {l['descricao']}: {num_txt(l['estoque'])}", "produto(s) com estoque negativo.",
                      "Faça uma entrada de estoque (compra) ou confira a contagem física.", AVISO)


def _precos(con):
    linhas = con.execute("SELECT id, codigo, descricao, preco, custo FROM produtos "
                         "WHERE preco < 0 OR custo < 0 OR (preco > 0 AND preco < custo)").fetchall()
    return _resultado("precos", "Preços suspeitos", linhas,
                      lambda l: f"{l['codigo']} {l['descricao']}: preço {l['preco']:.2f}, custo {l['custo']:.2f}",
                      "produto(s) com preço negativo ou abaixo do custo.", "Confira o preço de venda.", AVISO)


def _promocoes(con):
    hoje = date.today().isoformat()
    linhas = con.execute("SELECT p.id, p.codigo, p.descricao, x.fim promocao_fim FROM promocoes x JOIN produtos p ON p.id = x.produto_id "
                         "WHERE NULLIF(x.fim, '') < ?", (hoje,)).fetchall()
    return _resultado("promocoes", "Promoções vencidas", linhas, lambda l: f"{l['codigo']} {l['descricao']} (acabou em {l['promocao_fim']})",
                      "produto(s) com promoção vencida ainda cadastrada.",
                      "Não afeta o preço cobrado (só vale dentro das datas), mas dá para limpar.", AVISO, True)


def _inventario_aberto(con):
    limite = (date.today() - timedelta(days=7)).isoformat()
    linhas = con.execute("SELECT id, descricao, data FROM inventarios WHERE situacao = 'aberto' AND data < ?", (limite,)).fetchall()
    return _resultado("inventario", "Inventário esquecido aberto", linhas, lambda l: f"{l['descricao']} (aberto em {l['data']})",
                      "inventário(s) aberto(s) há mais de 7 dias.",
                      "Em Movimentação > Inventário de estoque: conclua ou cancele. Enquanto aberto, os produtos dele não entram em outro inventário.", AVISO)


def _vendas_total(con):
    linhas = con.execute(
        f"SELECT v.id, v.total, COALESCE(SUM({BRUTO_ITEM_VENDA} - i.desconto), 0) + v.taxa + v.frete + v.seguro + v.despesas soma FROM vendas v "
        "LEFT JOIN itens_venda i ON i.venda_id = v.id GROUP BY v.id "
        # preço por caixa vira preço por unidade com 4 casas (50,00 ÷ 12 = 4,1667): em muita quantidade sobram uns centavos
        "HAVING ABS(v.total - soma) > 0.01 + COALESCE(SUM(ABS(i.quantidade)), 0) * 0.00005").fetchall()
    return _resultado("venda_total", "Total da venda x itens", linhas,
                      lambda l: f"venda {l['id']}: total {l['total']:.2f}, itens somam {l['soma']:.2f}",
                      "venda(s) cujo total não bate com os itens.",
                      "Não corrijo sozinho (mexe no financeiro). Confira a venda e, se preciso, estorne.")


def _parcelas(con):
    linhas = con.execute(
        # a conta que sobrou de um recebimento em parte repete valor da primeira, a venda dividida só deve a parte fiada, e a
        # devolução diminui a dívida: nada disso é erro
        "SELECT v.id, COALESCE(d.fiado, v.total) deve, SUM(t.valor) soma FROM titulos t JOIN vendas v ON v.id = t.origem_id "
        "LEFT JOIN (SELECT venda_id, SUM(CASE WHEN forma IN ('crediario', 'cheque', 'cheque_pre') THEN valor + taxa ELSE 0 END) fiado, "
        "SUM(CASE WHEN forma IN ('cheque', 'cheque_pre') THEN valor + taxa ELSE 0 END) cheque, "
        "SUM(CASE WHEN forma = 'cheque' THEN valor + taxa ELSE 0 END) a_vista FROM pagamentos_venda GROUP BY venda_id) d ON d.venda_id = v.id "
        "WHERE t.tipo = 'receber' AND t.titulo_origem_id IS NULL AND v.orcamento = 0 AND v.estornada = 0 "
        "AND v.id NOT IN (SELECT venda_id FROM devolucoes WHERE venda_id IS NOT NULL) "
        "GROUP BY v.id HAVING ABS(deve - soma) > 0.015 AND ABS(deve - COALESCE(d.cheque, 0) - soma) > 0.015 "
        "AND ABS(deve - COALESCE(d.a_vista, 0) - soma) > 0.015").fetchall()  # cheque pode não virar conta (à vista nunca vira)
    return _resultado("parcelas", "Parcelas x total da venda", linhas,
                      lambda l: f"venda {l['id']}: a parcelar {l['deve']:.2f}, parcelas somam {l['soma']:.2f}",
                      "venda(s) com parcelas que não fecham o total.", "Confira o financeiro dessas vendas.")


def _orcamento_com_titulo(con):
    linhas = con.execute("SELECT t.id, t.origem_id FROM titulos t JOIN vendas v ON v.id = t.origem_id "
                         "WHERE t.tipo = 'receber' AND v.orcamento = 1").fetchall()
    return _resultado("orcamento_titulo", "Orçamento cobrando parcelas", linhas,
                      lambda l: f"título {l['id']} da venda {l['origem_id']} (orçamento)",
                      "título(s) gerado(s) por orçamento.", "Orçamento não deveria gerar cobrança; confira.")


def _vendas_vazias(con):
    linhas = con.execute("SELECT v.id FROM vendas v LEFT JOIN itens_venda i ON i.venda_id = v.id "
                         "WHERE i.id IS NULL").fetchall()
    return _resultado("venda_vazia", "Vendas sem itens", linhas, lambda l: f"venda {l['id']}",
                      "venda(s) sem nenhum item.", "Confira se não foi cancelada pela metade.", AVISO)


def _titulos(con):
    linhas = con.execute("SELECT id, valor, pago, quitado FROM titulos WHERE pago < 0 OR pago > valor + 0.005 "
                         f"OR (quitado = 1 AND {_SEM_BAIXA} AND pago + 0.005 < valor) OR (quitado = 0 AND pago + 0.005 >= valor AND valor > 0)").fetchall()
    return _resultado("titulos", "Títulos com baixa inconsistente", linhas,
                      lambda l: f"título {l['id']}: valor {l['valor']:.2f}, pago {l['pago']:.2f}, quitado={l['quitado']}",
                      "título(s) com 'quitado' que não combina com o valor pago.",
                      "A correção acerta a marcação de quitado (não mexe em valores).", ERRO,
                      corrigivel=any(not (l["pago"] < 0 or l["pago"] > l["valor"] + 0.005) for l in linhas))


def _datas(con):
    ruins = []
    for tabela, coluna in (("vendas", "data"), ("compras", "data"), ("titulos", "vencimento")):
        for r in con.execute(f"SELECT id, {coluna} d FROM {tabela}"):
            try:
                date.fromisoformat(str(r["d"]))
            except ValueError:
                ruins.append((tabela, r["id"], r["d"]))
    return _resultado("datas", "Datas inválidas", ruins, lambda l: f"{l[0]} #{l[1]}: '{l[2]}'",
                      "data(s) fora do formato AAAA-MM-DD.", "Edite o registro com a data certa.")


def _usuarios(con):
    from opensac_core.seguranca import PAPEIS
    sem_papel = con.execute("SELECT login, papel FROM usuarios").fetchall()
    estranhos = [u for u in sem_papel if u["papel"] not in PAPEIS]
    admins = [u for u in sem_papel if u["papel"] == "admin"]
    if not sem_papel:
        return Achado("usuarios", "Usuários e papéis", ERRO, "Não há nenhum usuário cadastrado.",
                      "Crie um admin: python3 -m opensac_core criar-usuario ...")
    if not admins:
        return Achado("usuarios", "Usuários e papéis", ERRO, "Não há nenhum usuário admin.",
                      "Crie um admin pela linha de comando para poder gerenciar o sistema.")
    if estranhos:
        return Achado("usuarios", "Usuários e papéis", AVISO, f"{len(estranhos)} usuário(s) com papel desconhecido.",
                      "A correção os deixa como 'leitura' (sem privilégios).", True,
                      [f"{u['login']}: '{u['papel']}'" for u in estranhos])
    return Achado("usuarios", "Usuários e papéis", OK, f"{len(sem_papel)} usuário(s), {len(admins)} admin.")


def _auditoria(con):
    quebrado = seguranca.verificar_auditoria(con)
    if quebrado is None:
        return Achado("auditoria", "Registro de auditoria", OK, "Cadeia de auditoria intacta.")
    return Achado("auditoria", "Registro de auditoria", ERRO, f"Adulteração ou remoção detectada no registro {quebrado}.",
                  "Alguém mexeu no histórico. Guarde uma cópia do banco e investigue quem tem acesso.")


def _arquivo(con, caminho):
    if not caminho or caminho == ":memory:" or not os.path.exists(caminho):
        return []
    achados = []
    pasta = Path(caminho).resolve().parent
    livre = shutil.disk_usage(pasta).free
    tamanho = os.path.getsize(caminho)
    if livre < max(100 * 2**20, tamanho * 2):
        achados.append(Achado("disco", "Espaço em disco", ERRO, f"Só {livre // 2**20} MB livres (banco: {tamanho // 2**20} MB).",
                              "Libere espaço: sem ele o banco pode falhar ao gravar e corromper."))
    else:
        achados.append(Achado("disco", "Espaço em disco", OK, f"{livre // 2**20} MB livres."))
    if not os.access(caminho, os.W_OK) or not os.access(pasta, os.W_OK):
        achados.append(Achado("permissao", "Permissão de gravação", ERRO, "O programa não consegue gravar no banco/pasta.",
                              "Rode o servidor com um usuário que tenha permissão na pasta do banco."))
    livres = con.execute("PRAGMA freelist_count").fetchone()[0]
    total = con.execute("PRAGMA page_count").fetchone()[0] or 1
    if livres / total > 0.3 and total > 200:
        achados.append(Achado("otimizar", "Banco com espaço desperdiçado", AVISO, f"{livres * 100 // total}% do arquivo está vazio.",
                              "A correção compacta o arquivo (VACUUM).", True))
    return achados


def _relogio():
    ano = datetime.now().year
    if ano < 2024 or ano > 2100:
        return Achado("relogio", "Data e hora do computador", ERRO, f"O relógio marca o ano {ano}.",
                      "Acerte a data do computador: vencimentos e auditoria dependem dela.")
    return Achado("relogio", "Data e hora do computador", OK, datetime.now().strftime("%d/%m/%Y %H:%M"))


def _backup(pasta):
    if not pasta:
        return None
    arquivos = [p for p in Path(pasta).glob("*") if p.is_file() and p.suffix.lower() in (".zip", ".fbk", ".bkp", ".db", ".osb")]
    if not arquivos:
        return Achado("backup", "Backup", ERRO, f"Nenhum backup em {pasta}.", "Faça um backup agora pelo OpenSAC-Vault.")
    dias = (time.time() - max(p.stat().st_mtime for p in arquivos)) / 86400
    if dias > 7:
        return Achado("backup", "Backup", AVISO, f"O último backup tem {dias:.0f} dias.", "Faça um backup novo.")
    return Achado("backup", "Backup", OK, f"Último backup há {dias:.1f} dia(s).")


VERIFICACOES = (_integridade, _orfaos, _codigos_produto, _documentos, _estoque_negativo, _precos, _promocoes, _inventario_aberto, _vendas_total,
                _parcelas, _orcamento_com_titulo, _vendas_vazias, _titulos, _datas, _usuarios, _auditoria)


def diagnosticar(con, caminho_banco=None, pasta_backup=None) -> list[Achado]:
    """Roda todas as verificações; uma que falhe vira um achado de erro, nunca derruba as outras."""
    achados = []
    for verificar in VERIFICACOES:
        try:
            achados.append(verificar(con))
        except Exception as e:  # defesa: banco muito estragado pode quebrar uma consulta
            achados.append(Achado(verificar.__name__.strip("_"), verificar.__name__.strip("_"), ERRO,
                                  f"Não consegui verificar: {e}", "Provável dano no banco: restaure um backup."))
    achados.extend(_arquivo(con, caminho_banco))
    achados.append(_relogio())
    b = _backup(pasta_backup)
    if b:
        achados.append(b)
    return achados


# ---------- correções seguras ----------

def _fix_documentos(con):
    n = 0
    for tabela in ("clientes", "fornecedores"):
        for r in con.execute(f"SELECT id, documento FROM {tabela} WHERE documento IS NOT NULL").fetchall():
            try:
                novo = normalizar_documento(r["documento"])
            except ErroNegocio:
                continue
            if novo != r["documento"] and not con.execute(f"SELECT 1 FROM {tabela} WHERE documento = ? AND id <> ?", (novo, r["id"])).fetchone():
                con.execute(f"UPDATE {tabela} SET documento = ? WHERE id = ?", (novo, r["id"]))
                n += 1
    return f"{n} documento(s) padronizado(s)"


def _fix_titulos(con):
    cur = con.execute("UPDATE titulos SET quitado = CASE WHEN pago + 0.005 >= valor AND valor > 0 THEN 1 ELSE 0 END "
                      f"WHERE pago >= 0 AND pago <= valor + 0.005 AND quitado <> (pago + 0.005 >= valor AND valor > 0) AND valor > 0 AND (quitado = 0 OR {_SEM_BAIXA})")
    return f"{cur.rowcount} título(s) com 'quitado' acertado"


def _fix_usuarios(con):
    from opensac_core.seguranca import PAPEIS
    marcas = ",".join("?" * len(PAPEIS))
    cur = con.execute(f"UPDATE usuarios SET papel = 'leitura' WHERE papel NOT IN ({marcas})", PAPEIS)
    return f"{cur.rowcount} usuário(s) colocado(s) como 'leitura'"


def _fix_otimizar(con):
    con.commit()
    con.execute("VACUUM")
    return "banco compactado"


def _fix_promocoes(con):
    from opensac_core import promocoes
    return f"{promocoes.encerrar_vencidas(con)} promoção(ões) vencida(s) encerrada(s)"


CORRECOES = {"promocoes": _fix_promocoes, "documentos": _fix_documentos, "titulos": _fix_titulos, "usuarios": _fix_usuarios, "otimizar": _fix_otimizar}


def copiar_banco(con, caminho_banco) -> str | None:
    """Cópia de segurança ao lado do banco, antes de qualquer correção."""
    if not caminho_banco or caminho_banco == ":memory:":
        return None
    destino = f"{caminho_banco}.antes-correcao-{datetime.now():%Y%m%d-%H%M%S}"
    copia = sqlite3.connect(destino)
    try:
        con.backup(copia)
    finally:
        copia.close()
    return destino


def corrigir(con, caminho_banco=None, ids=None) -> dict:
    """Aplica as correções seguras dos achados que as têm. Devolve o que fez e onde ficou a cópia."""
    achados = [a for a in diagnosticar(con, caminho_banco) if a.corrigivel and (ids is None or a.id in ids)]
    if not achados:
        return {"feito": [], "copia": None}
    copia = copiar_banco(con, caminho_banco)
    feito = []
    for a in achados:
        feito.append(f"{a.titulo}: {CORRECOES[a.id](con)}")
    con.commit()
    return {"feito": feito, "copia": copia}


def relatorio(achados, cabecalho="OpenSAC — relatório do solucionador") -> str:
    """Texto para mandar ao suporte. Não contém senhas nem dados de clientes além de ids e nomes dos itens."""
    linhas = [cabecalho, datetime.now().strftime("%d/%m/%Y %H:%M"), ""]
    for a in achados:
        linhas.append(f"{ICONE[a.status]} {a.titulo} — {a.detalhe}")
        linhas += [f"    · {i}" for i in a.itens]
        if a.status != OK and a.sugestao:
            linhas.append(f"    → {a.sugestao}")
    return "\n".join(linhas)
