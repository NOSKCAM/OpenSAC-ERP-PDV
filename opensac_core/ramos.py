"""Ramo da loja: mercado, roupa, oficina, salão... Cada ramo traz campos, grupos e unidades prontos; o que faltar, a loja acrescenta.

De fábrica não há ramo escolhido e nada muda em tela nenhuma (igual ao original). Os campos valem para produto, cliente ou venda e
ficam em `campos_extras`; o que a pessoa escreve neles, em `valores_extras`. Trocar de ramo nunca apaga o que já foi preenchido."""
from __future__ import annotations

import re
from datetime import date, datetime

from opensac_core import configuracao
from opensac_core.servicos import ErroNegocio

ONDE = {"produto": "produto_id", "cliente": "cliente_id", "venda": "venda_id"}
TIPOS = ("texto", "numero", "data", "sim_nao", "lista")
MAX_CAMPOS, MAX_NOME, MAX_VALOR = 30, 40, 200

# (onde, nome, tipo, opções da lista, sai impresso no pedido)
RAMOS = {
    "mercado": {"nome": "Mercado e mercearia", "servicos": False, "unidades": ["UN", "KG", "CX", "FD", "PCT", "DZ", "L"],
                "grupos": ["Mercearia", "Bebidas", "Hortifruti", "Frios e laticínios", "Carnes", "Padaria", "Limpeza", "Higiene", "Pet"],
                "campos": [("produto", "Validade", "data", "", 0), ("produto", "Vendido por peso", "sim_nao", "", 0)]},
    "roupa": {"nome": "Roupas e calçados", "servicos": False, "unidades": ["UN", "PAR", "PC", "KIT"],
              "grupos": ["Feminino", "Masculino", "Infantil", "Calçados", "Acessórios", "Moda íntima", "Moda praia"],
              "campos": [("produto", "Tamanho", "texto", "", 1), ("produto", "Cor", "texto", "", 1), ("produto", "Coleção", "texto", "", 0),
                         ("cliente", "Veste tamanho", "texto", "", 0), ("cliente", "Calça número", "texto", "", 0)]},
    "oficina": {"nome": "Oficina e autopeças", "servicos": True, "unidades": ["UN", "PC", "JG", "L", "HR", "KIT"],
                "grupos": ["Mão de obra", "Motor", "Freios", "Suspensão", "Elétrica", "Óleos e filtros", "Pneus", "Funilaria"],
                "campos": [("venda", "Placa", "texto", "", 1), ("venda", "Veículo", "texto", "", 1), ("venda", "Quilometragem", "numero", "", 1),
                           ("venda", "Defeito", "texto", "", 1), ("venda", "Garantia até", "data", "", 1),
                           ("produto", "Serve em", "texto", "", 0), ("produto", "Código da peça", "texto", "", 0)]},
    "salao": {"nome": "Salão, barbearia e estética", "servicos": True, "unidades": ["UN", "ML", "FR", "HR"],
              "grupos": ["Cabelo", "Barba", "Unhas", "Estética", "Maquiagem", "Produtos para vender"],
              "campos": [("venda", "Profissional", "texto", "", 1), ("venda", "Horário", "texto", "", 1), ("produto", "Duração (minutos)", "numero", "", 0),
                         ("cliente", "Preferências", "texto", "", 0), ("cliente", "Alergias", "texto", "", 0)]},
    "assistencia": {"nome": "Celulares e assistência técnica", "servicos": True, "unidades": ["UN", "PC", "KIT", "HR"],
                    "grupos": ["Aparelhos", "Capas e películas", "Carregadores e cabos", "Peças", "Conserto"],
                    "campos": [("venda", "Aparelho", "texto", "", 1), ("venda", "IMEI ou número de série", "texto", "", 1),
                               ("venda", "Defeito", "texto", "", 1), ("venda", "Situação do conserto", "lista", "Recebido;Aguardando peça;Pronto;Entregue", 1),
                               ("venda", "Garantia até", "data", "", 1), ("produto", "Serve em", "texto", "", 0)]},
    "restaurante": {"nome": "Restaurante, lanchonete e bar", "servicos": True, "unidades": ["UN", "KG", "PORC", "L", "ML"],
                    "grupos": ["Pratos", "Lanches", "Porções", "Bebidas", "Sobremesas", "Adicionais"],
                    "campos": [("venda", "Mesa ou comanda", "texto", "", 1), ("venda", "Consumo", "lista", "No local;Para viagem;Entrega", 1),
                               ("venda", "Observação da cozinha", "texto", "", 1), ("produto", "Ingredientes", "texto", "", 0)]},
    "farmacia": {"nome": "Farmácia e perfumaria", "servicos": False, "unidades": ["UN", "CX", "FR", "CP", "ML", "TB"],
                 "grupos": ["Medicamentos", "Genéricos", "Higiene", "Perfumaria", "Infantil", "Suplementos"],
                 "campos": [("produto", "Princípio ativo", "texto", "", 0), ("produto", "Laboratório", "texto", "", 0), ("produto", "Lote", "texto", "", 0),
                            ("produto", "Validade", "data", "", 0), ("cliente", "Alergias", "texto", "", 0)]},
    "construcao": {"nome": "Material de construção", "servicos": False, "unidades": ["UN", "SC", "M", "M2", "M3", "KG", "BR", "LT", "CX"],
                   "grupos": ["Cimento e argamassa", "Hidráulica", "Elétrica", "Tintas", "Ferragens", "Pisos e azulejos", "Madeira", "Ferramentas"],
                   "campos": [("produto", "Medida", "texto", "", 1), ("produto", "Rendimento", "texto", "", 0), ("venda", "Endereço da obra", "texto", "", 1),
                              ("venda", "Entregar em", "data", "", 1)]},
    "pet": {"nome": "Pet shop", "servicos": True, "unidades": ["UN", "KG", "PCT", "ML", "FR"],
            "grupos": ["Rações", "Petiscos", "Higiene", "Acessórios", "Medicamentos", "Banho e tosa"],
            "campos": [("cliente", "Nome do pet", "texto", "", 0), ("cliente", "Raça", "texto", "", 0), ("cliente", "Próxima vacina", "data", "", 0),
                       ("venda", "Pet", "texto", "", 1), ("venda", "Horário", "texto", "", 1), ("produto", "Indicado para", "texto", "", 0)]},
    "servicos": {"nome": "Prestação de serviços", "servicos": True, "unidades": ["UN", "HR", "DIA", "M2"],
                 "grupos": ["Mão de obra", "Visita técnica", "Material"],
                 "campos": [("venda", "Serviço em", "texto", "", 1), ("venda", "Data do serviço", "data", "", 1),
                            ("venda", "Responsável", "texto", "", 1), ("venda", "Garantia até", "data", "", 1)]},
    "outro": {"nome": "Outro ramo", "servicos": True, "unidades": [], "grupos": [], "campos": []},
}


def listar() -> list[dict]:
    return [{"codigo": c, "nome": r["nome"], "grupos": r["grupos"], "unidades": r["unidades"], "servicos": r["servicos"],
             "campos": [{"onde": o, "nome": n, "tipo": t, "opcoes": op, "impresso": i} for o, n, t, op, i in r["campos"]]} for c, r in RAMOS.items()]


def situacao(con) -> dict:
    """O que está valendo na loja."""
    codigo = configuracao.obter(con, "ramo")
    return {"ramo": codigo, "nome": configuracao.obter(con, "ramo_nome") or (RAMOS[codigo]["nome"] if codigo in RAMOS else ""),
            "servicos": configuracao.obter(con, "ramo_servicos") == "1", "campos": campos(con, todos=True)}


def campos(con, onde: str | None = None, todos: bool = False) -> list[dict]:
    r = con.execute("SELECT id, onde, nome, tipo, opcoes, impresso, ativo FROM campos_extras WHERE (? OR ativo = 1) AND onde = COALESCE(?, onde) "
                    "ORDER BY CASE onde WHEN 'venda' THEN 0 WHEN 'produto' THEN 1 ELSE 2 END, ordem, id", (1 if todos else 0, onde))
    return [dict(x) for x in r]


# ---------- escolher ----------
def escolher(con, codigo: str, nome: str = "", grupos=None, unidades=None, campos_escolhidos=None) -> dict:
    """Passa a loja para o ramo. As três listas dizem o que a pessoa deixou marcado (None = tudo o que o ramo traz)."""
    codigo = str(codigo or "")
    if codigo and codigo not in RAMOS:
        raise ErroNegocio("ramo desconhecido")
    nome = " ".join(str(nome or "").split())[:MAX_NOME]
    modelo = RAMOS.get(codigo, {"grupos": [], "unidades": [], "campos": [], "servicos": False, "nome": ""})
    quer = lambda lista, escolhidos: [x for x in lista if escolhidos is None or x in escolhidos]  # noqa: E731
    marcados = None if campos_escolhidos is None else {tuple(x) for x in campos_escolhidos}
    novos = [c for c in modelo["campos"] if marcados is None or (c[0], c[1]) in marcados]
    configuracao.todas(con)  # cria a tabela, se ninguém abriu as configurações ainda
    with con:
        # os campos que vieram do ramo anterior: sem nada preenchido saem; com algo escrito só deixam de aparecer
        con.execute("DELETE FROM campos_extras WHERE ramo IS NOT NULL AND id NOT IN (SELECT campo_id FROM valores_extras)")
        con.execute("UPDATE campos_extras SET ativo = 0 WHERE ramo IS NOT NULL")
        for ordem, (onde, titulo, tipo, opcoes, impresso) in enumerate(novos):
            con.execute("INSERT INTO campos_extras (onde, nome, tipo, opcoes, impresso, ordem, ramo) VALUES (?, ?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT (onde, nome) DO UPDATE SET ativo = 1, ramo = COALESCE(ramo, excluded.ramo)",
                        (onde, titulo, tipo, opcoes, impresso, ordem, codigo))
        for g in quer(modelo["grupos"], grupos):
            if not con.execute("SELECT 1 FROM classificacoes WHERE tipo = 'grupo' AND nome = ? COLLATE NOCASE", (g,)).fetchone():
                con.execute("INSERT INTO classificacoes (tipo, nome) VALUES ('grupo', ?)", (configuracao.maiusculo(con, g),))
    for u in quer(modelo["unidades"], unidades):
        if u not in configuracao.unidades(con):
            configuracao.adicionar_unidade(con, u)
    configuracao.definir(con, "ramo", codigo)
    configuracao.definir(con, "ramo_nome", nome if codigo == "outro" else "")
    configuracao.definir(con, "ramo_servicos", "1" if modelo["servicos"] else "0")
    return situacao(con)


# ---------- os campos da loja ----------
def salvar_campo(con, dados: dict) -> int:
    onde, tipo = str(dados.get("onde") or ""), str(dados.get("tipo") or "texto")
    nome = " ".join(str(dados.get("nome") or "").split())
    opcoes = [" ".join(o.split()) for o in str(dados.get("opcoes") or "").replace("\n", ";").split(";")]
    opcoes = ";".join(dict.fromkeys(o for o in opcoes if o))
    if onde not in ONDE or tipo not in TIPOS:
        raise ErroNegocio("diga onde o campo aparece e o que se escreve nele")
    if not nome or len(nome) > MAX_NOME:
        raise ErroNegocio(f"dê um nome de até {MAX_NOME} letras ao campo")
    if tipo == "lista" and not opcoes:
        raise ErroNegocio("escreva as opções da lista, separadas por ponto e vírgula")
    if len(opcoes) > 500:
        raise ErroNegocio("opções demais: use até 500 letras")
    id_ = int(dados["id"]) if dados.get("id") else None
    velho = con.execute("SELECT onde, tipo FROM campos_extras WHERE id = ?", (id_,)).fetchone() if id_ else None
    if id_ and velho is None:
        raise ErroNegocio("este campo não existe mais")
    if velho and (velho["onde"], velho["tipo"]) != (onde, tipo) and con.execute("SELECT 1 FROM valores_extras WHERE campo_id = ?", (id_,)).fetchone():
        raise ErroNegocio("este campo já está preenchido em algum cadastro: dá para mudar o nome, não o lugar nem o tipo. Crie outro campo")
    igual = [r for r in con.execute("SELECT id, nome FROM campos_extras WHERE onde = ? AND id <> ?", (onde, id_ or 0)) if r["nome"].casefold() == nome.casefold()]
    if igual and not id_:  # já existia desligado: liga de novo em vez de recusar
        id_ = igual[0]["id"]
        if con.execute("SELECT ativo FROM campos_extras WHERE id = ?", (id_,)).fetchone()[0]:
            raise ErroNegocio(f"já existe o campo “{igual[0]['nome']}” neste lugar")
        with con:
            con.execute("UPDATE campos_extras SET ativo = 1 WHERE id = ?", (id_,))
        return id_
    if igual:
        raise ErroNegocio(f"já existe o campo “{igual[0]['nome']}” neste lugar")
    impresso, ativo = int(bool(dados.get("impresso"))), int(bool(dados.get("ativo", True)))
    if not id_ and con.execute("SELECT COUNT(*) FROM campos_extras WHERE onde = ? AND ativo = 1", (onde,)).fetchone()[0] >= MAX_CAMPOS:
        raise ErroNegocio(f"já são {MAX_CAMPOS} campos neste lugar: desligue um que não usa")
    with con:
        if id_:
            con.execute("UPDATE campos_extras SET onde = ?, nome = ?, tipo = ?, opcoes = ?, impresso = ?, ativo = ? WHERE id = ?",
                        (onde, nome, tipo, opcoes, impresso, ativo, id_))
            return id_
        return con.execute("INSERT INTO campos_extras (onde, nome, tipo, opcoes, impresso, ordem) "
                           "VALUES (?, ?, ?, ?, ?, (SELECT COALESCE(MAX(ordem), 0) + 1 FROM campos_extras WHERE onde = ?))",
                           (onde, nome, tipo, opcoes, impresso, onde)).lastrowid


def excluir_campo(con, campo_id: int) -> None:
    """Só sai de vez o campo que ninguém preencheu; senão a pessoa desliga e o que foi escrito continua guardado."""
    n = con.execute("SELECT COUNT(*) FROM valores_extras WHERE campo_id = ?", (campo_id,)).fetchone()[0]
    if n:
        raise ErroNegocio(f"este campo está preenchido em {n} registro(s). Para ele sumir das telas sem perder o que foi escrito, desligue-o")
    with con:
        con.execute("DELETE FROM campos_extras WHERE id = ?", (campo_id,))


# ---------- o que se escreve neles ----------
def _valor(campo: dict, bruto) -> str:
    texto = " ".join(str(bruto if bruto is not None else "").split())
    if campo["tipo"] == "sim_nao":
        return "1" if texto.lower() in ("1", "true", "sim") else ""
    if not texto:
        return ""
    if len(texto) > MAX_VALOR:
        raise ErroNegocio(f"{campo['nome']}: use até {MAX_VALOR} letras")
    if campo["tipo"] == "data":
        for formato in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(texto, formato).date().isoformat()
            except ValueError:
                pass
        raise ErroNegocio(f"{campo['nome']}: data inválida (use dia/mês/ano)")
    if campo["tipo"] == "numero":
        try:
            milhar = "," in texto or re.fullmatch(r"-?\d{1,3}(\.\d{3})+", texto)  # 45.200 km são 45200, não 45,2
            numero = float(texto.replace(".", "").replace(",", ".") if milhar else texto)
        except ValueError:
            raise ErroNegocio(f"{campo['nome']}: precisa ser um número") from None
        if abs(numero) > 1e12:
            raise ErroNegocio(f"{campo['nome']}: número grande demais")
        return f"{numero:.4f}".rstrip("0").rstrip(".")
    return texto


def conferir(con, onde: str, dados) -> dict[int, str]:
    """Os valores já arrumados, por campo. Não grava: a venda confere antes de concluir e grava depois."""
    if not isinstance(dados, dict):
        return {}
    ativos = {c["id"]: c for c in campos(con, onde)}
    saida = {}
    for k, v in dados.items():
        if not str(k).isdigit() or int(k) not in ativos:
            raise ErroNegocio("a loja mudou os campos do ramo enquanto esta tela estava aberta: feche e abra de novo")
        saida[int(k)] = _valor(ativos[int(k)], v)
    return saida


def gravar(con, onde: str, dono: int, valores: dict[int, str]) -> None:
    coluna = ONDE[onde]
    with con:
        for campo, v in valores.items():
            con.execute(f"DELETE FROM valores_extras WHERE campo_id = ? AND {coluna} = ?", (campo, dono))
            if v:
                con.execute(f"INSERT INTO valores_extras (campo_id, {coluna}, valor) VALUES (?, ?, ?)", (campo, dono, v))


def de(con, onde: str, dono: int) -> dict[int, str]:
    return {r[0]: r[1] for r in con.execute(f"SELECT campo_id, valor FROM valores_extras WHERE {ONDE[onde]} = ?", (dono,))}


def mostrar(tipo: str, valor: str) -> str:
    if tipo == "sim_nao":
        return "Sim"
    if tipo == "data":
        return f"{date.fromisoformat(valor):%d/%m/%Y}"
    return valor.replace(".", ",") if tipo == "numero" else valor


def linhas(con, onde: str, dono: int, so_impresso: bool = False) -> list[str]:
    """“Placa: ABC1D23”, na ordem da tela."""
    return [f"{r['nome']}: {mostrar(r['tipo'], r['valor'])}" for r in con.execute(
        f"SELECT c.nome, c.tipo, v.valor FROM valores_extras v JOIN campos_extras c ON c.id = v.campo_id WHERE v.{ONDE[onde]} = ? AND c.ativo = 1 "
        "AND (c.impresso = 1 OR ?) ORDER BY c.ordem, c.id", (dono, 0 if so_impresso else 1))]


def impressos_dos_produtos(con, venda_id: int) -> dict[int, str]:
    """O que sai embaixo de cada item: “Tamanho: M, Cor: Azul”."""
    saida: dict[int, list] = {}
    for r in con.execute("SELECT v.produto_id, c.nome, c.tipo, v.valor FROM valores_extras v JOIN campos_extras c ON c.id = v.campo_id "
                         "WHERE c.ativo = 1 AND c.impresso = 1 AND v.produto_id IN (SELECT produto_id FROM itens_venda WHERE venda_id = ?) "
                         "ORDER BY c.ordem, c.id", (venda_id,)):
        saida.setdefault(r["produto_id"], []).append(f"{r['nome']}: {mostrar(r['tipo'], r['valor'])}")
    return {k: ", ".join(v) for k, v in saida.items()}


def textos(con, onde: str) -> dict[int, str]:
    """Tudo o que está escrito, por registro, para a busca das listas."""
    saida: dict[int, str] = {}
    for dono, valor in con.execute(f"SELECT v.{ONDE[onde]}, v.valor FROM valores_extras v JOIN campos_extras c ON c.id = v.campo_id "
                                   f"WHERE v.{ONDE[onde]} IS NOT NULL AND c.ativo = 1 AND c.tipo <> 'sim_nao'"):
        saida[dono] = f"{saida[dono]} {valor}" if dono in saida else valor
    return saida


# ---------- o que a pessoa sentiu falta ----------
def pedir(con, texto: str, usuario: str = "") -> int:
    texto = " ".join(str(texto or "").split())
    if not 5 <= len(texto) <= 500:
        raise ErroNegocio("conte o que falta em 5 a 500 letras")
    with con:
        return con.execute("INSERT INTO pedidos_ramo (quando, usuario, ramo, texto) VALUES (?, ?, ?, ?)",
                           (datetime.now().isoformat(" ", "minutes"), usuario, situacao(con)["nome"], texto)).lastrowid


def pedidos(con) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT id, quando, usuario, ramo, texto, feito FROM pedidos_ramo ORDER BY feito, id DESC LIMIT 200")]


def marcar_pedido(con, pedido_id: int, feito: bool) -> None:
    with con:
        con.execute("UPDATE pedidos_ramo SET feito = ? WHERE id = ?", (int(bool(feito)), pedido_id))
