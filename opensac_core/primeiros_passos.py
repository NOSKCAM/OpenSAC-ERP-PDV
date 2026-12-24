"""Primeiros passos: o que se pergunta uma vez só, quando a loja é nova (dados da empresa, ramo, como quer trabalhar e a senha).

O PC e o app mostram as mesmas perguntas, que saem daqui. Nada é obrigatório, e o que não for respondido fica como de fábrica.
A situação é da loja, não do aparelho: respondida num computador, não volta a aparecer nos outros."""
import re

from opensac_core import configuracao, servicos
from opensac_core.servicos import ErroNegocio

# (campo, rótulo, tamanho). Endereço e cidade viram um texto só em empresa_endereco, com a cidade depois da última vírgula
EMPRESA = (("empresa_nome", "Nome da loja (sai no pedido e no cupom)", 80), ("empresa_documento", "CNPJ ou CPF", 18),
           ("empresa_ie", "Inscrição estadual", 20), ("empresa_telefone", "Telefone ou WhatsApp", 20), ("empresa_email", "E-mail", 80),
           ("endereco", "Endereço (rua, nº, bairro, CEP)", 120), ("cidade", "Cidade e estado (ex.: Recife - PE)", 50))
# (configuração, pergunta, escolhas ou None para sim/não). O que vem marcado é o padrão de fábrica, igual ao original
USO = (("pedido_papel", "Em que papel sai o pedido?", (("bobina80", "Bobina de 80 mm (cupom)"), ("bobina58", "Bobina de 58 mm"), ("a4", "Folha A4"), ("meia", "Meia folha"))),
       ("venda_imprimir_ao_concluir", "Imprimir sozinho quando concluir a venda", None),
       ("venda_sem_estoque", "Deixar vender produto sem estoque", None),
       ("caixa_obrigatorio", "Só vender com o caixa aberto", None),
       ("venda_exige_vendedor", "Exigir o vendedor em toda venda", None),
       ("produto_obrigatorios", "Exigir grupo, fabricante e comissão no cadastro de produto", None),
       ("backup_automatico", "Fazer backup sozinho todo dia", None))
_MARCA = "primeiros_passos"  # andando = começou e não terminou; feito = não pergunta mais


def falta(con) -> bool:
    marca = configuracao.interna(con, _MARCA)
    if marca:
        return marca != "feito"
    return configuracao.obter(con, "empresa_nome") == configuracao.PADROES["empresa_nome"] and not configuracao.obter(con, "empresa_documento")


def situacao(con) -> dict:
    cfg = configuracao.todas(con)
    rua, cidade = separar_endereco(cfg["empresa_endereco"])
    valores = {c: cfg[c] for c, _r, _t in EMPRESA if c in cfg} | {"endereco": rua, "cidade": cidade}
    if valores["empresa_nome"] == configuracao.PADROES["empresa_nome"]:
        valores["empresa_nome"] = ""
    return {"falta": falta(con), "empresa": EMPRESA, "uso": USO, "valores": valores | {k: cfg[k] for k, _r, _o in USO}}


def senha_de_fabrica(con, login: str) -> bool:
    return login == servicos.USUARIO_PADRAO[0] and servicos.autenticar(con, *servicos.USUARIO_PADRAO)


def separar_endereco(texto: str) -> tuple[str, str]:
    """Só separa a cidade quando dá para reconhecer ("…, Recife - PE"); senão fica tudo no endereço, sem perder nada."""
    achado = re.fullmatch(r"(?:(.*),)?\s*([^,\d]+ ?[-/] ?[A-Za-z]{2})\s*", texto)
    return ((achado[1] or "").strip(), achado[2].strip()) if achado else (texto.strip(), "")


def juntar_endereco(rua: str, cidade: str) -> str:
    return ", ".join(x for x in (rua.strip(" ,"), cidade.replace(",", " ").strip()) if x)


def gravar(con, dados: dict, fim: bool = False) -> dict:
    """Grava uma etapa. Confere tudo antes de gravar a primeira coisa: com um dado errado, nada muda."""
    tamanhos = {c: (r, t) for c, r, t in EMPRESA}
    limpos = {}
    for chave, valor in dados.items():
        if chave in tamanhos:
            valor, (rotulo, tamanho) = " ".join(str(valor or "").split()), tamanhos[chave]
            if len(valor) > tamanho:
                raise ErroNegocio(f"{rotulo}: no máximo {tamanho} letras")
        elif chave not in {k for k, _r, _o in USO}:
            raise ErroNegocio(f"pergunta desconhecida: {chave}")
        limpos[chave] = valor
    if limpos.get("empresa_documento"):
        servicos.normalizar_documento(limpos["empresa_documento"])  # recusa CPF/CNPJ com número errado
    if limpos.get("empresa_email") and "@" not in limpos["empresa_email"]:
        raise ErroNegocio("E-mail inválido")
    if "empresa_nome" in limpos:
        limpos["empresa_nome"] = limpos["empresa_nome"] or configuracao.PADROES["empresa_nome"]
    if "endereco" in limpos or "cidade" in limpos:
        atual = situacao(con)["valores"]
        limpos["empresa_endereco"] = juntar_endereco(limpos.pop("endereco", atual["endereco"]), limpos.pop("cidade", atual["cidade"]))
    if fim or falta(con):  # começou: a falta passa a ser dita pela marca, senão bastava o nome para as outras etapas sumirem
        configuracao.definir_interna(con, _MARCA, "feito" if fim else "andando")
    for chave, valor in limpos.items():
        configuracao.definir(con, chave, valor)
    return situacao(con)
