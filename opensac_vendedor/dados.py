"""OpenSAC Portátil: o vendedor externo trabalha no notebook, sem servidor.

Recebe o arquivo .osv do escritório (clientes, produtos e regras), faz pedidos e cadastra clientes novos (se
liberado) e gera o arquivo .osp de volta, assinado com a chave dele. Tudo fica numa pasta local, em JSON."""
import hmac
import json
import math
import os
import uuid
from datetime import date, datetime
from pathlib import Path

from opensac_core.dinheiro import arredondar, num_txt
from opensac_core.vendedor_externo import (
    FORMATO_IDA,
    FORMATO_VOLTA,
    assinar,
    hash_senha,
)


class ErroVendedor(ValueError):
    pass


def pasta_padrao() -> Path:
    """Onde ficam os pedidos. O programa já se chamou "OpenSAC Vendedor": a pasta antiga é aproveitada, sem perder nada."""
    if base := os.environ.get("OPENSAC_VENDEDOR_PASTA"):
        return Path(base)
    nova, antiga = Path.home() / "OpenSAC Portátil", Path.home() / "OpenSAC Vendedor"
    if antiga.is_dir() and not nova.exists():
        try:
            antiga.rename(nova)
        except OSError:  # aberta em outro programa: continua nela
            return antiga
    return nova


def _numero(texto, nome: str) -> float:
    try:
        n = float(str(texto).replace(",", "."))
    except ValueError:
        raise ErroVendedor(f"{nome} inválido") from None
    if not math.isfinite(n):
        raise ErroVendedor(f"{nome} inválido")
    return n


class Base:
    """base.json = o arquivo do escritório; pedidos.json = o que o vendedor fez aqui."""

    def __init__(self, pasta: Path | None = None):
        self.pasta = Path(pasta or pasta_padrao())
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.aviso = ""  # arquivo daqui que estragou (a janela mostra ao abrir)
        self.dados = self._ler("base.json", None)
        self.trabalho = self._ler("pedidos.json", {"proximo_pedido": 1, "proximo_cliente": 1, "clientes_novos": [], "pedidos": []})

    def _ler(self, nome, padrao):
        arq = self.pasta / nome
        if not arq.exists():
            return padrao
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
            if isinstance(dados, dict) and set(padrao or {"vendedor": 0, "clientes": 0, "produtos": 0}) <= set(dados):
                return dados
        except ValueError:
            pass
        guardado = arq.with_name(f"{arq.stem}-estragado-{datetime.now():%Y%m%d-%H%M%S}.json")
        arq.replace(guardado)  # nunca apaga: o escritório ainda pode tentar aproveitar
        self.aviso += (f"O arquivo {nome} deste computador estava estragado. Ele foi guardado em {guardado} e "
                       + ("receba de novo os dados do escritório.\n" if padrao is None else
                          "a lista de pedidos começou vazia: antes de vender, confira com o escritório quais pedidos já chegaram.\n"))
        return padrao

    def _gravar(self, nome, dados):
        tmp = self.pasta / (nome + ".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.pasta / nome)  # grava inteiro ou nada (queda de energia não corrompe)

    # ---------- arquivo do escritório ----------
    @property
    def opcoes(self) -> dict:
        return (self.dados or {}).get("opcoes", {})

    def pode(self, regra: str) -> bool:
        """preco_menor / preco_maior: arquivo de escritório antigo tinha uma permissão só para os dois."""
        return bool(self.opcoes.get(regra, self.opcoes.get("alterar_precos")))

    def vencido(self) -> str:
        """Texto do aviso quando os dados passaram da validade que o escritório escolheu ('' = ainda valem)."""
        fim = (self.dados or {}).get("vence_em")
        if not fim or date.today().isoformat() <= fim:
            return ""
        return (f"os dados do escritório venceram em {'/'.join(reversed(fim.split('-')))}: peça um arquivo novo. "
                "Os pedidos já feitos podem ser enviados normalmente")

    def pendentes(self) -> list[dict]:
        return [p for p in self.trabalho["pedidos"] if not p.get("enviado")]

    def receber(self, conteudo: bytes) -> dict:
        """Carrega o .osv. Recusa arquivo alterado e, se houver pedidos não enviados, arquivo de outro vendedor."""
        try:
            novo = json.loads(conteudo.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ErroVendedor("arquivo inválido: escolha o arquivo .osv que o escritório mandou") from None
        if not isinstance(novo, dict) or novo.get("formato") != FORMATO_IDA:
            raise ErroVendedor("arquivo errado: escolha o arquivo .osv que o escritório mandou")
        if not hmac.compare_digest(str(novo.get("assinatura") or ""), assinar(novo, str(novo.get("chave") or ""))):
            raise ErroVendedor("arquivo alterado ou corrompido: peça outro ao escritório")
        if self.dados and novo["vendedor"]["id"] != self.dados["vendedor"]["id"]:
            if self.pendentes():
                raise ErroVendedor(f"este arquivo é de {novo['vendedor']['nome']}, e há pedidos de "
                                   f"{self.dados['vendedor']['nome']} não enviados: gere o arquivo de pedidos antes")
            self.trabalho = {"proximo_pedido": 1, "proximo_cliente": 1, "clientes_novos": [], "pedidos": []}
        else:  # clientes novos já enviados agora vêm na lista do escritório; ficam só os de pedidos não enviados
            usados = {p.get("cliente_ref") for p in self.pendentes()}
            enviados = {p.get("cliente_ref") for p in self.trabalho["pedidos"] if p.get("enviado")}
            self.trabalho["clientes_novos"] = [c for c in self.trabalho["clientes_novos"]
                                               if c["ref"] in usados or c["ref"] not in enviados]
        self._gravar("pedidos.json", self.trabalho)
        self.dados = novo
        self._gravar("base.json", novo)
        return novo

    def precisa_senha(self) -> bool:
        return bool(self.dados and self.dados.get("senha"))

    def conferir_senha(self, senha: str) -> bool:
        s = (self.dados or {}).get("senha")
        return not s or hmac.compare_digest(hash_senha(senha, s["sal"]), s["hash"])

    # ---------- clientes e produtos ----------
    def clientes(self) -> list[dict]:
        novos = [{**c, "id": None, "novo": True} for c in self.trabalho["clientes_novos"]]
        return sorted((self.dados or {}).get("clientes", []) + novos, key=lambda c: str(c.get("nome", "")).lower())

    def produtos(self, tabela_id: int | None = None) -> list[dict]:
        """Produtos com o preço da tabela escolhida (sem tabela = preço normal)."""
        todos = (self.dados or {}).get("produtos", [])
        tabela = next((t for t in self.tabelas() if t["id"] == tabela_id), None)
        if tabela_id and tabela is None:
            raise ErroVendedor("esta tabela de preço não veio no arquivo do escritório")
        return [{**p, "preco": tabela["precos"].get(str(p["id"]), p["preco"])} for p in todos] if tabela else todos

    def tabelas(self) -> list[dict]:
        return (self.dados or {}).get("tabelas") or []

    def novo_cliente(self, campos: dict) -> dict:
        if not self.opcoes.get("cadastrar_clientes"):
            raise ErroVendedor("o escritório não liberou o cadastro de clientes para você")
        nome = str(campos.get("nome") or "").strip()
        if not nome:
            raise ErroVendedor("informe o nome do cliente")
        c = {k: str(v).strip() for k, v in campos.items() if str(v or "").strip()}
        for k, limite in ((self.dados or {}).get("limites") or {}).get("cliente", {}).items():
            if len(c.get(k, "")) > limite:
                raise ErroVendedor(f"{k}: no máximo {limite} letras (tem {len(c[k])})")
        # o fim aleatório separa este cliente do "N1" de um notebook formatado ou trocado
        c["ref"] = f"N{self.trabalho['proximo_cliente']}-{uuid.uuid4().hex[:12]}"
        self.trabalho["proximo_cliente"] += 1
        self.trabalho["clientes_novos"].append(c)
        self._gravar("pedidos.json", self.trabalho)
        return {**c, "id": None, "novo": True}

    # ---------- pedidos ----------
    def linha(self, prod: dict, i: dict) -> dict:
        """Um item do pedido, conferido pelas regras do escritório: {quantidade, preco, desconto, desconto_pct, total…}."""
        o, limites = self.opcoes, (self.dados or {}).get("limites") or {}
        q = _numero(i.get("quantidade"), "quantidade")
        if q <= 0:
            raise ErroVendedor(f"quantidade de {prod['descricao']} deve ser maior que zero")
        preco, novo = prod["preco"], _numero(i["preco"], "preço") if i.get("preco") not in (None, "") else prod["preco"]
        if abs(novo - preco) >= 0.005:
            if novo < 0 or not self.pode("preco_menor" if novo < preco else "preco_maior"):
                raise ErroVendedor(f"o escritório não liberou alterar preços para {'menor' if novo < preco else 'maior'} ({prod['descricao']})")
            preco = novo
        if preco < 0.005 and "preco_zerado" in limites and not limites["preco_zerado"]:
            raise ErroVendedor(f"{prod['descricao']} está sem preço")
        pct, livre = _numero(i.get("desconto_pct") or 0, "desconto"), self.pode("preco_menor")
        teto = 100.0 if livre else float(o.get("desconto_max") or 0)
        if not 0 <= pct <= teto:
            raise ErroVendedor(f"desconto máximo liberado: {num_txt(teto)}%")
        if pct and prod.get("sem_desconto") and not livre:
            raise ErroVendedor(f"{prod['descricao']} está em promoção: não aceita desconto")
        bruto = arredondar(preco * q)  # a mesma conta do escritório
        # o centavo arredondado para cima não pode passar do desconto máximo
        desconto = min(arredondar(bruto * pct / 100), math.floor(round(bruto * teto, 4) + 1e-6) / 100)
        return {"produto_id": prod["id"], "codigo": prod["codigo"], "descricao": prod["descricao"], "quantidade": q, "preco": preco,
                "desconto": desconto, "desconto_pct": pct, "total": round(bruto - desconto, 2)}

    def novo_pedido(self, cliente: dict | None, itens: list[dict], condicoes: str = "", observacoes: str = "",
                    data: str | None = None, tabela_id: int | None = None, numero: int | None = None) -> dict:
        """itens: {produto_id, quantidade, preco (opcional), desconto_pct}. Confere as regras do escritório.
        numero: altera um pedido que ainda não foi enviado (mantém o número e a identidade dele)."""
        antigo = self.pedido(numero) if numero else None
        if numero and not antigo:
            raise ErroVendedor(f"o pedido {numero} não existe mais")
        if antigo and antigo.get("enviado"):
            raise ErroVendedor("pedido já enviado ao escritório: só ele pode alterar")
        if not itens:
            raise ErroVendedor("pedido sem itens")
        if not antigo and (aviso := self.vencido()):
            raise ErroVendedor(aviso)
        o, por_id = self.opcoes, {p["id"]: p for p in self.produtos(tabela_id)}
        limites = (self.dados or {}).get("limites") or {}
        condicoes, observacoes = condicoes.strip(), observacoes.strip()
        tamanho = len(" · ".join(x for x in (f"Pedido {numero or self.trabalho['proximo_pedido']}", condicoes, observacoes) if x))
        if limites.get("observacao") and tamanho > limites["observacao"]:
            raise ErroVendedor(f"condições e observações: diminua {tamanho - limites['observacao']} letra(s) para caber na venda do escritório")
        linhas, total = [], 0.0
        for i in itens:
            prod = por_id.get(i.get("produto_id"))
            if prod is None:
                raise ErroVendedor("produto não encontrado")
            linhas.append(self.linha(prod, i))
            total += linhas[-1]["total"]
        hoje = antigo["data"] if antigo else date.today().isoformat()
        if data and data != hoje:
            if not o.get("alterar_data"):
                raise ErroVendedor("o escritório não liberou alterar a data do pedido")
            date.fromisoformat(data)
        pedido = {"numero": numero or self.trabalho["proximo_pedido"], "uuid": antigo.get("uuid") if antigo else str(uuid.uuid4()),
                  **({"tabela_id": tabela_id} if tabela_id else {}), "data": data or hoje, "itens": linhas, "total": round(total, 2),
                  "condicoes": condicoes, "observacoes": observacoes, "enviado": False,
                  **({"cliente_ref": cliente["ref"]} if cliente and cliente.get("ref") else
                     {"cliente_id": cliente["id"]} if cliente else {}),
                  "cliente_nome": (cliente or {}).get("nome", "")}
        if antigo:
            self.trabalho["pedidos"][self.trabalho["pedidos"].index(antigo)] = pedido
        else:
            self.trabalho["proximo_pedido"] += 1
            self.trabalho["pedidos"].append(pedido)
        self._gravar("pedidos.json", self.trabalho)
        return pedido

    def pedido(self, numero: int) -> dict | None:
        return next((p for p in self.trabalho["pedidos"] if p["numero"] == numero), None)

    def excluir_pedido(self, numero: int) -> None:
        p = self.pedido(numero)
        if p is None:
            return
        if p.get("enviado"):
            raise ErroVendedor("pedido já enviado ao escritório: só ele pode cancelar")
        self.trabalho["pedidos"].remove(p)
        self._gravar("pedidos.json", self.trabalho)

    def gerar_volta(self, pasta: Path) -> Path:
        """Arquivo .osp com os pedidos e clientes novos. Mandar de novo não duplica (o escritório ignora repetidos)."""
        if not self.dados:
            raise ErroVendedor("receba primeiro o arquivo do escritório")
        if not self.trabalho["pedidos"] and not self.trabalho["clientes_novos"]:
            raise ErroVendedor("não há pedidos nem clientes novos para enviar")
        volta = {"formato": FORMATO_VOLTA, "versao": 1, "vendedor_id": self.dados["vendedor"]["id"],
                 "gerado_em": datetime.now().isoformat(timespec="seconds"),
                 "clientes_novos": self.trabalho["clientes_novos"],
                 "pedidos": [{k: v for k, v in p.items() if k not in ("enviado", "cliente_nome", "total")}
                             | {"itens": [{"produto_id": i["produto_id"], "quantidade": i["quantidade"], "preco": i["preco"],
                                           "desconto": i["desconto"]} for i in p["itens"]]}
                             for p in self.trabalho["pedidos"]]}
        volta["assinatura"] = assinar(volta, self.dados["chave"])
        Path(pasta).mkdir(parents=True, exist_ok=True)
        nome = f"Pedidos - {self.dados['vendedor']['nome']} - {datetime.now().strftime('%Y-%m-%d %H%M')}.osp"
        arq = Path(pasta) / "".join(ch for ch in nome if ch not in '\\/:*?"<>|')
        arq.write_text(json.dumps(volta, ensure_ascii=False), encoding="utf-8")
        for p in self.trabalho["pedidos"]:
            p["enviado"] = True
        self._gravar("pedidos.json", self.trabalho)
        return arq

    def limpar_enviados(self) -> int:
        """Tira da lista os pedidos já enviados (depois que o escritório confirmou que recebeu)."""
        antes = len(self.trabalho["pedidos"])
        self.trabalho["pedidos"] = self.pendentes()
        self._gravar("pedidos.json", self.trabalho)
        return antes - len(self.trabalho["pedidos"])
