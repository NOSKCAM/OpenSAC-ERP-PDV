"""O que a importação e a exportação do Tecnobyte SAC têm em comum: gravar no Firebird do original sem estourar campo,
códigos do original (sexo, tipo de saída...) e a marca que diz de qual backup os dados daqui vieram."""
from __future__ import annotations

import base64
import json
import math
import uuid
from datetime import date
from decimal import Decimal

from opensac_core import configuracao
from opensac_vault.firebird import ErroFirebird

TIPOS_PRODUTO = {3: "VEÍCULO NOVO", 4: "FARMACÊUTICO", 5: "ARMAMENTO", 6: "COMBUSTÍVEL", 7: "PAPEL IMUNE", 8: "FINANCEIRO"}
TIPO_SERVICO, TIPO_COMUM = 1, 2  # PRODUTO.TIPO; a tela dele só lista comum, farmacêutico, combustível e financeiro
GRUPO_SERVICO = "SERVIÇOS"  # grupo, lá, do serviço que não tem grupo
MARCA_SERVICO = "SERVIÇO"  # vai na Localização vazia do serviço, para ele aparecer na tela de lá; sai sozinha quando volta
SIM, NAO = 1, 2
SEXOS = {1: "Masculino", 2: "Feminino"}
ESTADOS_CIVIS = {1: "Solteiro", 2: "Casado", 3: "Separado", 4: "Divorciado", 5: "Viúvo"}
RESIDENCIAS = {1: "Própria", 2: "Financiada", 3: "Alugada", 4: "Cedida"}
INDICADORES_IE = {1: "Contribuinte ICMS", 2: "Contribuinte isento", 3: "Não contribuinte"}
TIPOS_SAIDA = {1: "consumo", 2: "perda", 3: "doacao"}  # OUTRASAIDA.TIPO
MOTIVOS_PERDA = {"D": "DANIFICADO", "V": "VENCIDO", "F": "FURTADO", "P": "PERDA DE PESO", "O": "OUTRO"}
SEM_DATA_INICIAL = date(2000, 1, 1)
SEM_DATA_FINAL = date(2099, 12, 31)  # promoção sem fim: o original exige uma data
# MOVBANCO.TIPO pela forma de pagamento (5 = lançamento comum) e MOVBANCO.SITUACAO
TIPO_MOVIMENTO = {"deposito": 2, "transferencia": 3, "pix": 4}
MOV_PENDENTE, MOV_COMPENSADO, MOV_CANCELADO = 1, 2, 3
# contagens que identificam o backup: se o original foi usado depois dele, alguma muda
_MARCAS = {"pessoa": "SELECT MAX(ID) FROM PESSOA", "produto": "SELECT MAX(ID) FROM PRODUTO", "venda": "SELECT MAX(ID) FROM VENDA",
           "crp": "SELECT MAX(ID) FROM CRP", "pagto": "SELECT MAX(ID) FROM PAGTO", "ajuste": "SELECT MAX(ID) FROM AJUSTEESTOQUE",
           "movbanco": "SELECT MAX(ID) FROM MOVBANCO", "baixas": "SELECT COUNT(DATABAIXA) FROM CRP",
           "estoque": "SELECT SUM(ESTOQUE) FROM PRODUTO"}


def codigo(mapa: dict, texto) -> int | str | None:
    """Volta do texto daqui para o código do original (sem ligar para maiúscula)."""
    alvo = str(texto or "").replace("(a)", "").strip().upper()
    alvo = {"DESQUITADO": "SEPARADO"}.get(alvo, alvo)  # nome antigo da mesma opção
    return next((k for k, v in mapa.items() if v.upper() == alvo), None)


def marca_do_backup(fb) -> dict:
    cur = fb.cursor()
    marca = {}
    for nome, sql in _MARCAS.items():
        cur.execute(sql)
        v = cur.fetchone()[0] or 0
        marca[nome] = f"{v:.3f}" if isinstance(v, float) else str(v)  # lido sem Firebird vem float; tem que dar o mesmo texto
    return marca


def guardar_marca(con, fb, vendas: bool, desde: str | None) -> None:
    configuracao.definir_interna(con, "sac_origem", json.dumps({"marca": marca_do_backup(fb), "vendas": bool(vendas), "desde": desde}))


def ler_marca(con) -> dict | None:
    texto = configuracao.interna(con, "sac_origem")
    return json.loads(texto) if texto else None


def conferir_marca(con, fb, log: list[str]) -> dict:
    """O modelo tem que ser o MESMO backup que foi importado. Com outro, os números não batem e o banco do original sairia errado."""
    origem = ler_marca(con)
    if origem is None:
        log.append("ATENÇÃO: este banco não guarda de qual backup veio (importado por versão antiga): confira se o modelo é o mesmo "
                   "backup que foi importado")
        return {"vendas": True, "desde": "?"}
    agora = marca_do_backup(fb)
    diferentes = [k for k, v in origem["marca"].items() if agora.get(k) != v]
    if diferentes:
        raise ErroFirebird("este não é o backup que foi importado no OpenSAC (ou o Tecnobyte foi usado depois dele): "
                           f"diferença em {', '.join(diferentes)}. Escolha o mesmo arquivo usado na importação.")
    return origem


ESTORNADA = "ESTORNADA NO OPENSAC"  # começo da observação: lá aparece como cancelada, e com isto fica claro o que houve


def marcar_estorno(obs, limite: int = 80) -> str:
    resto = tirar_estorno(obs)[1]
    return (f"{ESTORNADA} - {resto}" if resto else ESTORNADA)[:limite]


def tirar_estorno(obs) -> tuple[bool, str | None]:
    """(tinha a marca?, observação sem ela)."""
    texto = str(obs or "").strip()
    if not texto.startswith(ESTORNADA):
        return False, texto or None
    return True, texto[len(ESTORNADA):].removeprefix(" - ").strip() or None


def dia(v) -> date | None:
    return date.fromisoformat(str(v)[:10]) if v else None


def numero(con, sac_id: int) -> int | None:
    """Na ligação ao vivo o registro tem aqui o mesmo número de lá; na importação comum, o próximo livre."""
    return sac_id if getattr(con, "mesmo_numero", False) else None


def _valor(v):
    return Decimal(repr(round(v, 6))) if isinstance(v, float) else v


def inteira(quantidade: float) -> int:
    """Quantidade para coluna que lá é inteira: a de peso vai arredondada para cima."""
    return math.ceil(quantidade - 1e-6)


class Cursor:
    """Cursor do Firebird que manda número com vírgula como decimal exato (com float o driver corta centavo: 1,13 vira
    1,12), corta texto no tamanho do campo e gera o número do registro."""
    vivo = False  # True: gravando no Tecnobyte em uso (opensac_vault/mao_dupla.py), só o que acabou de mudar

    def __init__(self, cur):
        self._cur = cur
        self._tamanhos: dict[str, dict[str, int]] = {}
        self.cortados: dict[str, int] = {}  # campo -> quantos textos não couberam inteiros

    def execute(self, sql, params=()):
        return self._cur.execute(sql, [_valor(p) for p in params])

    def __getattr__(self, nome):
        return getattr(self._cur, nome)

    def linhas(self, sql, params=()) -> list:
        self.execute(sql, params)
        return self._cur.fetchall()

    def um(self, sql, params=()):
        self.execute(sql, params)
        r = self._cur.fetchone()
        return r[0] if r else None

    def tamanhos(self, tabela: str) -> dict[str, int]:
        if tabela not in self._tamanhos:
            self._tamanhos[tabela] = tamanhos_texto(self._cur, tabela)
        return self._tamanhos[tabela]

    def _ajustar(self, tabela: str, dados: dict) -> dict:
        tam = self.tamanhos(tabela)
        for c, v in dados.items():
            if isinstance(v, str) and len(v) > tam.get(c, len(v)):
                self.cortados[f"{tabela}.{c}"] = self.cortados.get(f"{tabela}.{c}", 0) + 1
        return {c: (v[:tam[c]] if isinstance(v, str) and c in tam else v) for c, v in dados.items()}

    def mesmo(self, numero: int) -> int | None:
        """Número para o registro novo: None = o próximo de lá. Ao vivo, o que ele já tem aqui (reservado lá)."""
        return None

    def so(self, tabela: str, coluna: str = "ID", liga: str = "WHERE") -> str:
        """Final da consulta. Vazio = a tabela toda; ao vivo, só os registros que mudaram."""
        return ""

    def novo_id(self, tabela: str) -> int:
        return self.um(f"SELECT NEXT VALUE FOR SQ_{tabela}_ID FROM RDB$DATABASE")

    def inserir(self, tabela: str, id_: int | None = None, **dados) -> int:
        """Colunas em minúscula ou maiúscula; vazio fica de fora (o driver recusa NULL em CHAR no 2.5)."""
        dados = {c.upper(): v for c, v in dados.items()}
        dados = {"ID": id_ or self.novo_id(tabela), **{c: v for c, v in self._ajustar(tabela, dados).items() if v is not None}}
        self.execute(f"INSERT INTO {tabela} ({', '.join(dados)}) VALUES ({', '.join('?' * len(dados))})", list(dados.values()))
        return dados["ID"]

    def atualizar(self, tabela: str, id_: int, chave: str = "ID", **dados) -> int:
        if not dados:
            return 0
        dados = self._ajustar(tabela, {c.upper(): v for c, v in dados.items()})
        campos = ", ".join(f"{c} = {'NULL' if v is None else '?'}" for c, v in dados.items())
        self.execute(f"UPDATE {tabela} SET {campos} WHERE {chave} = ?", [*(v for v in dados.values() if v is not None), id_])
        return self._cur.rowcount


def tem(cur, tabela: str, coluna: str = "ID") -> bool:
    """Bancos de versões antigas do original não têm todas as tabelas e colunas."""
    cur.execute(f"SELECT 1 FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = '{tabela}' AND RDB$FIELD_NAME = '{coluna}'")
    return cur.fetchone() is not None


def tamanhos_texto(cur, tabela: str) -> dict[str, int]:
    """coluna -> quantos caracteres cabem, para as colunas de texto da tabela no original."""
    cur.execute("SELECT TRIM(RF.RDB$FIELD_NAME), F.RDB$CHARACTER_LENGTH FROM RDB$RELATION_FIELDS RF JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME = RF.RDB$FIELD_SOURCE "
                "WHERE RF.RDB$RELATION_NAME = ? AND F.RDB$CHARACTER_LENGTH > 0", (tabela,))
    return {c: int(n) for c, n in cur.fetchall()}


def cursor(fb) -> Cursor:
    return Cursor(fb.cursor())


def uuid_longo() -> str:
    return str(uuid.uuid4()).upper()


def uuid_curto() -> str:
    """22 letras, como o original identifica cada pagamento em Pix."""
    return base64.urlsafe_b64encode(uuid.uuid4().bytes).decode().rstrip("=")


def tentar(fb, cur: Cursor, sql: str, params=()) -> bool:
    """Executa e, se o banco recusar (registro em uso), desfaz só este passo."""
    fb.savepoint("PASSO")
    try:
        cur.execute(sql, params)
        return True
    except Exception:  # noqa: BLE001 - o driver tem vários tipos de erro
        fb.rollback(savepoint="PASSO")
        return False
