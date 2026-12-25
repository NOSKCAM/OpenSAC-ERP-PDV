"""Logo da empresa: duas versões em PNG guardadas no banco.

- tela: como o usuário enviou (pode ter transparência), reduzida; aparece no login e no menu.
- impressao: RGB ou cinza de 8 bits, sem transparência e sem entrelaçamento, para entrar direto no PDF sem biblioteca de imagem.
O terminal prepara as duas; aqui só se confere o formato e se guarda.
"""
import base64
import struct
import zlib

ASSINATURA = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 600_000
MAX_LADO = 2000


class ErroLogo(ValueError):
    pass


def ler_png(dados: bytes) -> dict:
    """Largura, altura, tipo de cor, profundidade, entrelaçamento e o fluxo IDAT juntado."""
    if not dados.startswith(ASSINATURA):
        raise ErroLogo("a imagem não é um PNG válido")
    pos, idat, ihdr = 8, [], None
    while pos + 8 <= len(dados):
        tam, tipo = struct.unpack(">I4s", dados[pos:pos + 8])
        corpo = dados[pos + 8:pos + 8 + tam]
        if tipo == b"IHDR":
            if len(corpo) != 13:
                raise ErroLogo("PNG incompleto")
            ihdr = struct.unpack(">IIBBBBB", corpo)
        elif tipo == b"IDAT":
            idat.append(corpo)
        elif tipo == b"IEND":
            break
        pos += 12 + tam
    if ihdr is None or not idat:
        raise ErroLogo("PNG incompleto")
    larg, alt, prof, cor, _comp, _filtro, entrel = ihdr
    if not (0 < larg <= MAX_LADO and 0 < alt <= MAX_LADO):
        raise ErroLogo(f"a imagem deve ter no máximo {MAX_LADO} pixels de lado")
    return {"largura": larg, "altura": alt, "profundidade": prof, "cor": cor, "entrelacado": entrel, "idat": b"".join(idat)}


def validar_impressao(png: bytes) -> dict:
    info = ler_png(png)
    if info["profundidade"] != 8 or info["cor"] not in (0, 2) or info["entrelacado"]:
        raise ErroLogo("a versão de impressão precisa ser PNG de 8 bits, RGB ou cinza, sem transparência")
    try:
        zlib.decompress(info["idat"])
    except zlib.error:
        raise ErroLogo("PNG de impressão corrompido") from None
    return info


def salvar(con, tela_b64: str, impressao_b64: str) -> None:
    from opensac_core import configuracao
    try:
        tela, imp = base64.b64decode(tela_b64, validate=True), base64.b64decode(impressao_b64, validate=True)
    except ValueError:
        raise ErroLogo("imagem em formato inválido") from None
    if len(tela) > MAX_BYTES or len(imp) > MAX_BYTES:
        raise ErroLogo("a imagem é grande demais (máximo 600 KB depois de reduzida)")
    ler_png(tela)
    validar_impressao(imp)
    configuracao.definir_interna(con, "logo_tela", tela_b64)
    configuracao.definir_interna(con, "logo_impressao", impressao_b64)


def remover(con) -> None:
    from opensac_core import configuracao
    configuracao.definir_interna(con, "logo_tela", "")
    configuracao.definir_interna(con, "logo_impressao", "")


def obter(con, qual: str = "impressao") -> bytes | None:
    from opensac_core import configuracao
    b64 = configuracao.interna(con, f"logo_{qual}")
    return base64.b64decode(b64) if b64 else None
