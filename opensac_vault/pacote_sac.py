"""O que só o OpenSAC tem, guardado dentro do banco do Tecnobyte: à vista lá e completo na volta.

À vista no original (sem mexer em estoque nem em dinheiro de ninguém):
- listas de pedido: orçamentos com a observação “LISTA DE PEDIDO OPENSAC: ...”;
- histórico (quem fez o quê), embalagens e itens de lista sem cadastro: conta bancária “HISTORICO OPENSAC”, com valor zero.
Completo: o pacote, um registro da tabela CONFIG que o original não usa. Leva o que não cabe nos campos de lá (de que caixa é cada
venda, textos inteiros, embalagens, histórico com a conferência...). Nada de senha entra nele: usuário volta sem senha.
Tudo aponta pelo número do registro no original, que é o que as duas pontas têm em comum."""
from __future__ import annotations

import json
import secrets
import textwrap
import zlib

from opensac_core import configuracao, seguranca, servicos
from opensac_core.dinheiro import num_txt
from opensac_core.servicos import texto_pagamento
from opensac_vault import sac_comum as sc

NOME = "OpenSAC"            # CONFIG.NOME do pacote
CONTA = "HISTORICO OPENSAC"
LISTA = "LISTA DE PEDIDO OPENSAC: "
MAX_HISTORICO = 20000       # quantos acontecimentos aparecem na conta (os mais novos); no pacote vão todos
MAX_PACOTE = 64 * 1024 * 1024
_LINHAS = 4                 # um texto comprido ocupa até 4 lançamentos de 50 letras

# coluna que aponta para outra tabela. As pessoas são achadas pela ficha (o mesmo número lá para cliente, fornecedor e vendedor)
_REF = {"produto_id": "produtos", "venda_id": "vendas", "titulo_id": "titulos", "cliente_id": "clientes", "fornecedor_id": "fornecedores",
        "vendedor_id": "vendedores", "conta_bancaria_id": "contas_bancarias"}
_PAPEIS = ("clientes", "fornecedores", "vendedores")
# tabelas que não existem lá: vão inteiras. {coluna: tabela do próprio pacote}
_INTEIRAS = {"grupos_clientes": {}, "listas": {}, "itens_lista": {"lista_id": "listas"}, "embalagens": {}, "vinculos_fornecedor": {},
             "acesso_horarios": {}, "cobrancas_bancarias": {}, "boletos": {"cobranca_id": "cobrancas_bancarias"}, "terminais_pos": {},
             "pagamentos_tef": {"terminal_id": "terminais_pos"}, "caixa_tecnobyte": {}, "vendas_importadas": {},
             "campos_extras": {}, "valores_extras": {"campo_id": "campos_extras"}, "pedidos_ramo": {}}
_SEM_NUMERO = {"vinculos_fornecedor", "caixa_tecnobyte", "vendas_importadas"}
# colunas que faltam nas tabelas que existem lá. Só entram onde a importação deixou vazio ou com o texto cortado
_FALTAM = {
    "vendas": ("caixa_id", "observacoes", "taxa"),
    "titulos": ("caixa_id", "observacao"),
    "devolucoes": ("caixa_id", "usuario", "movimento_id", "motivo", "abatido", "a_devolver", "parcelas_antes"),
    "ajustes_estoque": ("usuario", "motivo", "quando", "antes", "depois"),
    "movimentos_bancarios": ("usuario", "descricao", "documento", "ofx_chave"),
    "compras": ("observacoes",),
    "baixas_estoque": ("observacoes", "destinatario", "motivo"),
    "cheques": ("observacoes", "emitente"),
    "produtos": ("fornecedor_id", "aviso_reposicao", "complemento", "aviso", "servico"),
    "pessoas": ("observacoes", "aviso"),
}
_SEM_AUTOR = {None, "", "SAC", "importado do SAC"}
_SO_DESTE_PC = ("backup_", "tecnobyte_", "pwa_")
_USUARIO = ("login", "admin", "papel", "nome", "permissoes_extra", "permissoes_negadas", "desconto_max", "ativo", "vendedor_id")


# ---------- números daqui <-> números de lá ----------
def _tabela_de_numeros(con, tabela: str) -> str:
    if tabela in _PAPEIS:
        return f"SELECT x.id, p.sac_id FROM {tabela} x JOIN pessoas p ON p.id = x.pessoa_id WHERE p.sac_id IS NOT NULL"
    return f"SELECT id, sac_id FROM {tabela} WHERE sac_id IS NOT NULL"


class _Caixas:
    """Os caixas voltam com o mesmo número. Se aqui já havia outros caixas, o número seria de outro: não liga."""

    def __init__(self, con, caixas: list):
        aqui = {r[0]: r[1][:19] for r in con.execute("SELECT id, aberto_em FROM caixas")}
        self._certos = {i for i, aberto in caixas if aqui.get(i) == aberto[:19]}
        self._movimentos = {r[0] for r in con.execute("SELECT id, caixa_id FROM caixa_movimentos") if r[1] in self._certos}

    def __call__(self, coluna: str, valor):
        return valor if valor in (self._certos if coluna == "caixa_id" else self._movimentos) else None


class _Numeros:
    def __init__(self, con, daqui_para_la: bool):
        self._con, self._ida, self._mapas = con, daqui_para_la, {}

    def __call__(self, tabela: str, valor):
        if valor is None:
            return None
        if tabela not in self._mapas:
            pares = self._con.execute(_tabela_de_numeros(self._con, tabela)).fetchall()
            self._mapas[tabela] = {a: b for a, b in pares} if self._ida else {b: a for a, b in pares}
        return self._mapas[tabela].get(valor)


def _colunas(con, tabela: str) -> list[str]:
    return [r[1] for r in con.execute(f"PRAGMA table_info({tabela})")]


# ---------- montar ----------
def _parcelas(texto, numeros: _Numeros):
    """As parcelas guardadas pela devolução citam contas e vendas pelo número: troca pelo da outra ponta."""
    if not texto:
        return None
    parcelas = json.loads(texto)
    for p in parcelas:
        p["id"], p["origem_id"] = numeros("titulos", p.get("id")), numeros("vendas", p.get("origem_id"))
        p["titulo_origem_id"] = numeros("titulos", p["titulo_origem_id"]) if p.get("titulo_origem_id") else None
        p.pop("_cheques", None)  # o número do cheque muda na outra ponta
    return json.dumps(parcelas)


def _faltantes(con, tabela: str, colunas: tuple, numeros: _Numeros) -> list[list]:
    onde = " OR ".join(f"COALESCE({c}, '') NOT IN ('', 0)" for c in colunas)
    saida = []
    for linha in con.execute(f"SELECT sac_id, {', '.join(colunas)} FROM {tabela} WHERE sac_id IS NOT NULL AND ({onde})"):
        valores = []
        for c, v in zip(colunas, tuple(linha)[1:]):
            if c == "parcelas_antes":
                v = _parcelas(v, numeros)
            elif c in _REF:
                v = numeros(_REF[c], v)
            valores.append(None if v in _SEM_AUTOR else v)
        if any(v is not None for v in valores):
            saida.append([linha[0], *valores])
    return saida


def montar(con, prevendas: dict[int, dict]) -> dict:
    """Tudo o que o original não guarda, já com os números de lá."""
    configuracao.todas(con)  # cria a tabela, se ninguém abriu as configurações ainda
    numeros = _Numeros(con, True)
    inteiras = {}
    for tabela in _INTEIRAS:
        colunas = _colunas(con, tabela)
        inteiras[tabela] = {"colunas": colunas, "linhas": [
            [numeros(_REF[c], v) if c in _REF else v for c, v in zip(colunas, tuple(r))] for r in con.execute(f"SELECT * FROM {tabela}")]}
    itens: dict[str, list] = {}
    for tabela, mae, chave in (("itens_venda", "vendas", "venda_id"), ("itens_compra", "compras", "compra_id")):
        itens[tabela] = [list(r) for r in con.execute(
            f"SELECT m.sac_id, p.sac_id, i.quantidade, i.embalagem, i.fator FROM {tabela} i JOIN {mae} m ON m.id = i.{chave} "
            "JOIN produtos p ON p.id = i.produto_id WHERE m.sac_id IS NOT NULL AND COALESCE(i.embalagem, '') <> '' ORDER BY i.id")]
    return {
        "versao": 1, "inteiras": inteiras, "itens": itens, "prevendas": {str(k): v for k, v in prevendas.items()},
        "faltam": {t: {"colunas": c, "linhas": _faltantes(con, t, c, numeros)} for t, c in _FALTAM.items()},
        "compras_pagas": [list(r) for r in con.execute(
            "SELECT c.sac_id, p.forma, p.valor, p.caixa_id, p.origem, p.parcelas, p.quando FROM pagamentos_compra p "
            "JOIN compras c ON c.id = p.compra_id WHERE p.quando IS NOT NULL AND c.sac_id IS NOT NULL ORDER BY p.id")],
        "transportes_pagos": [list(r) for r in con.execute(
            "SELECT t.sac_id, p.forma, p.valor, p.caixa_id, p.origem, p.parcelas, p.quando FROM pagamentos_transporte p "
            "JOIN compra_transportes t ON t.id = p.transporte_id WHERE p.quando IS NOT NULL AND t.sac_id IS NOT NULL ORDER BY p.id")],
        "divididas": [[r[1], texto_pagamento(con, r[0]), r[2]] for r in con.execute(
            "SELECT id, sac_id, observacoes FROM vendas WHERE forma_pagamento = 'varias' AND sac_id IS NOT NULL AND orcamento = 0 "
            "AND COALESCE(caixa_id, '') || COALESCE(hora, '') <> ''").fetchall()],
        "cartoes": [list(r) for r in con.execute(
            "SELECT v.sac_id, r.forma, r.parcela, r.parcelas, r.bruto, r.taxa_operadora, r.liquido, r.previsto, r.recebido_em, b.nome, "
            "(SELECT COUNT(*) FROM pagamentos_venda x WHERE x.venda_id = v.id AND x.id < r.pagamento_id) + (r.pagamento_id IS NOT NULL) "
            "FROM recebiveis_cartao r JOIN vendas v ON v.id = r.venda_id LEFT JOIN bandeiras_cartao b ON b.id = r.bandeira_id "
            "WHERE v.sac_id IS NOT NULL AND (v.hora IS NOT NULL OR v.caixa_id IS NOT NULL) ORDER BY r.id")],
        "conferencias": [list(r) for r in con.execute(  # lá a quantidade é inteira: aqui vai a de verdade
            "SELECT c.sac_id, p.sac_id, i.origem, i.conferida FROM itens_conferencia i JOIN conferencias c ON c.id = i.conferencia_id "
            "JOIN produtos p ON p.id = i.produto_id WHERE c.sac_id IS NOT NULL AND (i.origem <> ROUND(i.origem) OR i.conferida <> ROUND(i.conferida))")],
        "grupos": [list(r) for r in con.execute("SELECT p.sac_id, g.nome FROM clientes c JOIN pessoas p ON p.id = c.pessoa_id "
                                                "JOIN grupos_clientes g ON g.id = c.grupo_id WHERE p.sac_id IS NOT NULL")],
        "usuarios": [[numeros("vendedores", v) if c == "vendedor_id" else v for c, v in zip(_USUARIO, tuple(u))]
                     for u in con.execute(f"SELECT {', '.join(_USUARIO)} FROM usuarios ORDER BY id")],
        "configuracoes": {k: v for k, v in con.execute("SELECT chave, valor FROM configuracoes").fetchall()
                          if k in configuracao.PADROES and not k.startswith(_SO_DESTE_PC)},
        "primeiros_passos": configuracao.interna(con, "primeiros_passos"),
        "caixas": [list(r) for r in con.execute("SELECT id, aberto_em FROM caixas")],
        "auditoria": [list(r) for r in con.execute("SELECT quando, usuario, acao, detalhe, origem, hash_anterior, hash FROM auditoria ORDER BY id")],
    }


# ---------- o que dá para ver lá ----------
def contas_nossas(cur) -> set[int]:
    """Contas que o OpenSAC criou lá e que não são contas da loja."""
    from opensac_vault.caixa_sac import CONTA as CAIXA
    cur.execute("SELECT ID FROM CONTABANCO WHERE NOME IN (?, ?)", (CAIXA, CONTA))
    return {r[0] for r in cur.fetchall()}


def e_lista(obs) -> bool:
    return str(obs or "").startswith(LISTA.rstrip())


def _listas(cur, con, produtos, vendedor) -> tuple[dict[int, dict], list[tuple]]:
    """As listas viram orçamento. Devolve {número do orçamento: lista e itens como foram} e as linhas dos itens sem cadastro."""
    for (pid,) in cur.linhas("SELECT ID FROM PREVENDA WHERE OBS STARTING WITH ?", (LISTA.rstrip(),)):
        cur.execute("DELETE FROM PREVENDAITEM WHERE PREVENDA_ID = ?", (pid,))
        cur.execute("DELETE FROM PREVENDA WHERE ID = ?", (pid,))
    feitas, linhas = {}, []
    for lista in con.execute("SELECT l.*, f.nome fornecedor FROM listas l LEFT JOIN fornecedores f ON f.id = l.fornecedor_id ORDER BY l.id").fetchall():
        itens = con.execute("SELECT i.*, p.custo FROM itens_lista i LEFT JOIN produtos p ON p.id = i.produto_id WHERE i.lista_id = ? ORDER BY i.id",
                            (lista["id"],)).fetchall()
        dia = lista["criada"]
        for i in itens:
            if i["produto_id"] not in produtos:
                linhas.append((dia, "LISTA", f"{lista['nome']}: {num_txt(i['quantidade'])} {i['unidade']} {i['descricao']}"))
        obs = " - ".join(x for x in (LISTA + lista["nome"], lista["fornecedor"], "ENVIADA" if lista["enviada"] else None) if x)
        pid = cur.inserir("PREVENDA", vendedor_id=vendedor(None), tabelapreco_id=1, dataemissao=sc.dia(dia), obs=obs)
        quantos: dict[str, float] = {}
        for i in itens:
            la = produtos.get(i["produto_id"])
            if la:
                quantos[str(la)] = quantos.get(str(la), 0) + float(i["quantidade"])
                cur.inserir("PREVENDAITEM", prevenda_id=pid, produto_id=la, qtd=float(i["quantidade"]), precocusto=float(i["custo"] or 0),
                            precovenda=float(i["custo"] or 0), percdescto=0.0)
        feitas[pid] = {"lista": lista["id"], "itens": quantos}
    return feitas, linhas


def _historico(cur, con, extras: list[tuple]) -> int:
    """Refaz a conta “HISTORICO OPENSAC”. Valor zero em tudo: nenhum total de lá muda."""
    eventos = con.execute("SELECT quando, usuario, acao, detalhe FROM (SELECT * FROM auditoria ORDER BY id DESC LIMIT ?) ORDER BY id", (MAX_HISTORICO,)).fetchall()
    embalagens = [(None, "EMBALAGEM", f"{r[0]}: {r[1]} COM {num_txt(r[2])}" + (f" POR {r[3]:.2f}".replace(".", ",") if r[3] else "")) for r in con.execute(
        "SELECT p.descricao, e.nome, e.fator, e.preco FROM embalagens e JOIN produtos p ON p.id = e.produto_id ORDER BY p.descricao, e.fator")]
    conta = cur.um("SELECT ID FROM CONTABANCO WHERE NOME = ?", (CONTA,))
    if not eventos and not embalagens and not extras and conta is None:
        return 0
    if conta is None:
        conta = cur.inserir("CONTABANCO", codigo=cur.um("SELECT COALESCE(MAX(CODIGO), 0) + 1 FROM CONTABANCO"), nome=CONTA, ativa=sc.SIM)
    cur.execute("DELETE FROM MOVBANCO WHERE CONTA_ID = ?", (conta,))
    linhas = [*extras, *embalagens]
    for quando, usuario, acao, detalhe in eventos:
        local = seguranca.hora_local(quando)
        linhas.append((local, usuario, f"{local[11:16]} {acao.replace('_', ' ')}" + (f": {detalhe}" if detalhe else "")))
    hoje = sc.dia(max((e[0] for e in linhas if e[0]), default=None)) or cur.um("SELECT CURRENT_DATE FROM RDB$DATABASE")
    for quando, quem, texto in linhas:
        dia = sc.dia(quando) or hoje
        texto = " ".join(texto.upper().split())
        partes = [texto] if len(texto) <= 50 else textwrap.wrap(texto, 46)[:_LINHAS]
        for n, parte in enumerate(partes, start=1):
            if len(partes) > 1:
                parte = f"{n}/{len(partes)} {parte}"  # lá a lista vem do mais novo para o mais velho: o número diz a ordem
            cur.inserir("MOVBANCO", conta_id=conta, dataemissao=dia, datavencto=dia, datacomp=dia, tipo=5, historico=parte,
                        numdocto=(quem or "")[:15] or None, valor=0, situacao=sc.MOV_COMPENSADO)
    return len(eventos)


def exportar(cur, con, produtos, vendedor) -> dict:
    """Por último na exportação: aí tudo daqui já tem o número de lá."""
    prevendas, sem_cadastro = _listas(cur, con, produtos, vendedor)
    historico = _historico(cur, con, sem_cadastro)
    dados = zlib.compress(json.dumps(montar(con, prevendas), ensure_ascii=False, separators=(",", ":")).encode(), 9)
    cur.execute("DELETE FROM CONFIG WHERE NOME = ?", (NOME,))
    cur.execute("INSERT INTO CONFIG (NOME, VALOR, VALORBINARIO) VALUES (?, ?, ?)", (NOME, "Dados que so o OpenSAC usa (nao apagar)", dados))
    return {"listas": len(prevendas), "historico": historico}


# ---------- volta ----------
def ler(cur) -> dict | None:
    if not sc.tem(cur, "CONFIG", "VALORBINARIO"):
        return None
    cur.execute("SELECT VALORBINARIO FROM CONFIG WHERE NOME = ?", (NOME,))
    r = cur.fetchone()
    if not r or not r[0]:
        return None
    bruto = r[0].read() if hasattr(r[0], "read") else bytes(r[0])
    abrir = zlib.decompressobj()
    texto = abrir.decompress(bruto, MAX_PACOTE)
    if abrir.unconsumed_tail:
        raise ValueError("pacote maior que o permitido")
    return json.loads(texto)


def _por_inteiras(con, pacote: dict, numeros: _Numeros, caixas: _Caixas) -> dict[str, dict]:
    """Devolve, por tabela, o número que a linha tinha -> o que ganhou aqui."""
    novos: dict[str, dict] = {}
    for tabela, pais in _INTEIRAS.items():
        dados, mapa = pacote["inteiras"].get(tabela), {}
        novos[tabela] = mapa
        if not dados or con.execute(f"SELECT 1 FROM {tabela} LIMIT 1").fetchone():
            continue
        aqui = {r[1]: r[3] and r[4] is None for r in con.execute(f"PRAGMA table_info({tabela})")}  # coluna -> obrigatória
        for linha in dados["linhas"]:
            campos = {}
            for c, v in zip(dados["colunas"], linha):
                if c not in aqui:
                    continue
                campos[c] = novos[pais[c]].get(v) if c in pais else numeros(_REF[c], v) if c in _REF else caixas(c, v) if c == "caixa_id" else v
            if any(obrigatoria and campos.get(c) is None for c, obrigatoria in aqui.items() if c != "id"):
                continue  # o produto, a venda ou a conta foi apagado lá
            novo = con.execute(f"INSERT OR IGNORE INTO {tabela} ({', '.join(campos)}) VALUES ({', '.join('?' * len(campos))})", list(campos.values()))
            if tabela not in _SEM_NUMERO and novo.rowcount:
                mapa[campos["id"]] = campos["id"]
    return novos


def _por_faltantes(con, pacote: dict, numeros: _Numeros, caixas: _Caixas) -> None:
    for tabela, dados in pacote["faltam"].items():
        colunas = [c for c in dados["colunas"] if tabela in _FALTAM and c in _FALTAM[tabela]]
        if not colunas:
            continue
        for sac, *valores in dados["linhas"]:
            atual = con.execute(f"SELECT {', '.join(colunas)} FROM {tabela} WHERE sac_id = ?", (sac,)).fetchone()
            if atual is None:
                continue
            muda = {}
            for c, v in zip(dados["colunas"], valores):
                if v is None or c not in colunas:
                    continue
                if c == "parcelas_antes":
                    v = _parcelas(v, numeros)
                elif c in _REF:
                    v = numeros(_REF[c], v)
                elif c in ("caixa_id", "movimento_id"):
                    v = caixas(c, v)
                velho = atual[c]
                cortado = isinstance(v, str) and isinstance(velho, str) and len(v) > len(velho) and v.upper().startswith(velho.upper())
                # quanto a devolução abateu das parcelas só existe aqui; o resto não passa por cima do que foi mudado lá
                if v is not None and (velho in _SEM_AUTOR or velho == 0 or cortado or c in ("abatido", "a_devolver")):
                    muda[c] = v
            if tabela == "ajustes_estoque":  # de lá só vem a diferença: com ela igual, vale o antes e depois daqui
                veio = dict(zip(dados["colunas"], valores))
                antes, depois = veio.get("antes") or 0, veio.get("depois") or 0
                if abs((depois - antes) - (atual["depois"] - atual["antes"])) < 0.0006:
                    muda |= {"antes": antes, "depois": depois, "quando": veio.get("quando") or atual["quando"]}
                else:
                    muda = {c: v for c, v in muda.items() if c in ("usuario", "motivo")}
            if tabela == "devolucoes" and "abatido" in muda:
                muda.setdefault("a_devolver", 0)
            if tabela == "vendas" and "taxa" in muda:  # lá o acréscimo do cartão vai somado nas despesas
                con.execute("UPDATE vendas SET despesas = ROUND(despesas - ?, 2) WHERE sac_id = ? AND despesas >= ?", (muda["taxa"], sac, muda["taxa"]))
            if muda:
                con.execute(f"UPDATE {tabela} SET {', '.join(f'{c} = ?' for c in muda)} WHERE sac_id = ?", [*muda.values(), sac])


def _por_embalagens(con, itens: dict) -> None:
    """Só na linha que continua com o mesmo produto e a mesma quantidade."""
    for tabela, mae, chave in (("itens_venda", "vendas", "venda_id"), ("itens_compra", "compras", "compra_id")):
        for venda, produto, qtd, nome, fator in itens.get(tabela, []):
            con.execute(f"UPDATE {tabela} SET embalagem = ?, fator = ? WHERE id = (SELECT MIN(i.id) FROM {tabela} i JOIN {mae} m ON m.id = i.{chave} "
                        "JOIN produtos p ON p.id = i.produto_id WHERE m.sac_id = ? AND p.sac_id = ? AND ABS(i.quantidade - ?) < 0.0006 "
                        "AND COALESCE(i.embalagem, '') = '')", (nome, fator, venda, produto, qtd))


def _por_conferencias(con, itens: list) -> None:
    """Quantidade por peso (0,350), que lá foi arredondada para cima: volta a exata, se ninguém mudou a contagem lá."""
    for conferencia, produto, origem, conferida in itens:
        for coluna, exata in (("origem", origem), ("conferida", conferida)):
            con.execute(f"UPDATE itens_conferencia SET {coluna} = ? WHERE {coluna} = ? AND conferencia_id = (SELECT id FROM conferencias WHERE sac_id = ?) "
                        "AND produto_id = (SELECT id FROM produtos WHERE sac_id = ?)", (exata, sc.inteira(exata), conferencia, produto))


def _por_caixa_dos_pagamentos(con, pacote: dict, caixas: _Caixas) -> None:
    for chave, tabela, mae, coluna in (("compras_pagas", "pagamentos_compra", "compras", "compra_id"),
                                       ("transportes_pagos", "pagamentos_transporte", "compra_transportes", "transporte_id")):
        for sac, forma, valor, caixa, origem, parcelas, quando in pacote.get(chave, []):
            con.execute(f"UPDATE {tabela} SET caixa_id = ?, origem = ?, parcelas = ?, quando = ? WHERE id = (SELECT MIN(p.id) FROM {tabela} p JOIN {mae} m ON m.id = p.{coluna} "
                        "WHERE m.sac_id = ? AND p.forma = ? AND ABS(p.valor - ?) < 0.006 AND p.quando IS NULL)", (caixas("caixa_id", caixa), origem, parcelas, quando, sac, forma, valor))


def _por_divididas(con, divididas: list) -> None:
    """Lá a observação leva junto como foi pago (“Pagamento: ...”): aqui isso já tem lugar próprio."""
    for sac, pagamento, obs in divididas:
        con.execute("UPDATE vendas SET observacoes = ? WHERE sac_id = ? AND INSTR(observacoes, ?) > 0", (obs, sac, f"Pagamento: {pagamento}"[:35]))


def _por_cartoes(con, cartoes: list) -> None:
    """Parcelas do cartão de venda que lá ficou sem plano (e o Pix, que lá não tem conta a receber)."""
    com = {r[0] for r in con.execute("SELECT DISTINCT venda_id FROM recebiveis_cartao")}
    bandeiras = {r[1]: r[0] for r in con.execute("SELECT id, nome FROM bandeiras_cartao")}
    for sac, *dados, bandeira, parte in cartoes:
        venda = con.execute("SELECT id FROM vendas WHERE sac_id = ? AND estornada = 0", (sac,)).fetchone()
        if venda is None or venda[0] in com:
            continue
        pagamento = con.execute("SELECT id FROM pagamentos_venda WHERE venda_id = ? ORDER BY id LIMIT 1 OFFSET ?", (venda[0], parte - 1)).fetchone() if parte else None
        con.execute("INSERT INTO recebiveis_cartao (venda_id, forma, parcela, parcelas, bruto, taxa_operadora, liquido, previsto, recebido_em, "
                    "bandeira_id, pagamento_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (venda[0], *dados, bandeiras.get(bandeira), pagamento and pagamento[0]))


def _por_usuarios(con, usuarios: list, numeros: _Numeros, log: list[str]) -> None:
    """Voltam com o papel e as permissões, mas sem senha (ela não vai para o Tecnobyte): o administrador define outra."""
    servicos.garantir_usuario_padrao(con)  # antes deles: alguém tem que conseguir entrar
    voltaram = []
    for u in usuarios:
        d = dict(zip(_USUARIO, u))
        if con.execute("SELECT 1 FROM usuarios WHERE login = ? COLLATE NOCASE", (d["login"],)).fetchone():
            continue
        d["vendedor_id"] = numeros("vendedores", d["vendedor_id"])
        d |= {"senha_hash": secrets.token_hex(32), "salt": secrets.token_hex(16)}  # não é o resultado de senha nenhuma
        con.execute(f"INSERT INTO usuarios ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))
        voltaram.append(d["login"])
    if voltaram:
        log.append(f"usuário(s) de volta sem senha, por segurança: {', '.join(voltaram)}. O administrador define a senha nova em Usuários")


def _por_auditoria(con, registros: list) -> None:
    if not con.execute("SELECT 1 FROM auditoria LIMIT 1").fetchone():
        con.executemany("INSERT INTO auditoria (quando, usuario, acao, detalhe, origem, hash_anterior, hash) VALUES (?,?,?,?,?,?,?)", registros)
        return
    ja = {tuple(r) for r in con.execute("SELECT quando, usuario, acao, detalhe, origem FROM auditoria")}
    for r in registros:  # aqui já tem histórico: entram no fim da corrente, com a data de quando aconteceram
        if tuple(r[:5]) not in ja:
            seguranca.encadear_auditoria(con, dict(zip(("quando", "usuario", "acao", "detalhe", "origem"), r)))


def _listas_mexidas_la(cur, con, prevendas: dict) -> None:
    """Se a lista foi mudada no Tecnobyte (quantidade, item a mais ou a menos), vale o que está lá."""
    produtos = {r["sac_id"]: r for r in con.execute("SELECT sac_id, id, descricao, unidade FROM produtos WHERE sac_id IS NOT NULL")}
    for pid, feita in prevendas.items():
        if not con.execute("SELECT 1 FROM listas WHERE id = ?", (feita["lista"],)).fetchone():
            continue
        cur.execute("SELECT 1 FROM PREVENDA WHERE ID = ?", (int(pid),))
        if cur.fetchone() is None:
            continue  # apagada ou virou venda lá: aqui a lista continua
        cur.execute("SELECT PRODUTO_ID, SUM(QTD) FROM PREVENDAITEM WHERE PREVENDA_ID = ? GROUP BY PRODUTO_ID", (int(pid),))
        la = {p: float(q) for p, q in cur.fetchall()}
        antes = {int(p): q for p, q in feita["itens"].items()}
        for p in antes.keys() | la.keys():
            if p not in produtos or abs(antes.get(p, 0) - la.get(p, 0)) < 0.0006:
                continue
            onde = (feita["lista"], produtos[p]["id"])
            if p not in la:
                con.execute("DELETE FROM itens_lista WHERE lista_id = ? AND produto_id = ?", onde)
            elif p in antes:
                con.execute("UPDATE itens_lista SET quantidade = ? WHERE id = (SELECT MIN(id) FROM itens_lista WHERE lista_id = ? AND produto_id = ?)", (la[p], *onde))
            else:
                con.execute("INSERT INTO itens_lista (lista_id, produto_id, descricao, quantidade, unidade) VALUES (?,?,?,?,?)",
                            (*onde, produtos[p]["descricao"], la[p], produtos[p]["unidade"]))


def importar(cur, con, log: list[str]) -> bool:
    """Depois de tudo importado. True se havia pacote. Pacote estragado não derruba a importação: o resto já entrou."""
    try:
        pacote = ler(cur)
    except Exception:  # noqa: BLE001 - mexeram no registro: vira aviso
        log.append("os dados que só o OpenSAC usa (listas, embalagens, histórico) estavam estragados no backup e não voltaram")
        return False
    if not pacote:
        return False
    con.commit()
    com_numero = [t for (t,) in con.execute("SELECT m.name FROM sqlite_master m JOIN pragma_table_info(m.name) c ON c.name = 'sac_id' WHERE m.type = 'table'").fetchall()]
    for t in com_numero:  # tudo aqui se acha pelo número de lá: sem índice, 490 mil vendas levam horas
        con.execute(f"CREATE INDEX IF NOT EXISTS tmp_pacote_{t} ON {t}(sac_id)")
    con.commit()
    try:
        configuracao.todas(con)
        numeros, caixas = _Numeros(con, False), _Caixas(con, pacote.get("caixas", []))
        _por_inteiras(con, pacote, numeros, caixas)
        _listas_mexidas_la(cur, con, pacote.get("prevendas", {}))
        _por_faltantes(con, pacote, numeros, caixas)
        _por_embalagens(con, pacote.get("itens", {}))
        _por_conferencias(con, pacote.get("conferencias", []))
        _por_caixa_dos_pagamentos(con, pacote, caixas)
        _por_divididas(con, pacote.get("divididas", []))
        _por_cartoes(con, pacote.get("cartoes", []))
        for sac, grupo in pacote.get("grupos", []):
            con.execute("UPDATE clientes SET grupo_id = (SELECT id FROM grupos_clientes WHERE nome = ?) WHERE grupo_id IS NULL "
                        "AND pessoa_id = (SELECT id FROM pessoas WHERE sac_id = ?)", (grupo, sac))
        for chave, valor in pacote.get("configuracoes", {}).items():
            if chave in configuracao.PADROES and not chave.startswith(_SO_DESTE_PC):
                # os dados da empresa daqui valem mais que os do registro do original, que a importação acabou de pôr
                con.execute(f"INSERT OR {'REPLACE' if chave.startswith('empresa_') else 'IGNORE'} INTO configuracoes (chave, valor) VALUES (?, ?)", (chave, str(valor)))
        if pacote.get("primeiros_passos"):
            con.execute("INSERT OR REPLACE INTO configuracoes (chave, valor) VALUES ('primeiros_passos', ?)", (str(pacote["primeiros_passos"]),))
        _por_auditoria(con, pacote.get("auditoria", []))
        con.commit()
        _por_usuarios(con, pacote.get("usuarios", []), numeros, log)
        con.commit()
    except Exception as e:  # noqa: BLE001
        con.rollback()
        log.append(f"os dados que só o OpenSAC usa (listas, embalagens, histórico) não voltaram: {type(e).__name__}")
        return False
    finally:
        for t in com_numero:
            con.execute(f"DROP INDEX IF EXISTS tmp_pacote_{t}")
        con.commit()
    return True
