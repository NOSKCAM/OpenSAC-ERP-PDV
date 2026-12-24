"""Gera os ícones da barra de ferramentas (PNG 22 px + versão apagada). Rodar só quando mudar o desenho:

    python opensac_terminal/assets/icones/barra/_gerar.py

Desenho próprio do OpenSAC: formas simples desenhadas em 4x e reduzidas com suavização.
Precisa do Pillow só aqui; o programa apenas abre os PNG prontos.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

PASTA = Path(__file__).parent
T, E = 22, 4  # tamanho final e fator de desenho
S = T * E

VERDE, VERDE_E = (34, 160, 90), (20, 110, 60)
AZUL, AZUL_E = (37, 110, 220), (25, 75, 160)
VERMELHO, VERMELHO_E = (220, 50, 50), (150, 30, 30)
LARANJA = (235, 140, 30)
AMARELO = (245, 190, 40)
CINZA, CINZA_E = (110, 118, 128), (60, 66, 74)
BRANCO = (255, 255, 255)


def p(v):  # coordenada em 22 px -> desenho em 4x
    return int(round(v * E))


def tela():
    return Image.new("RGBA", (S, S), (0, 0, 0, 0))


def triangulo(d, x0, x1, cor, borda, esquerda=False):
    pts = [(p(x1), p(4)), (p(x1), p(18)), (p(x0), p(11))] if esquerda else [(p(x0), p(4)), (p(x0), p(18)), (p(x1), p(11))]
    d.polygon(pts, fill=cor, outline=borda, width=E)


def barra_v(d, x, cor, borda):
    d.rounded_rectangle([p(x), p(4), p(x + 3), p(18)], radius=E, fill=cor, outline=borda, width=E)


def primeira(d):
    barra_v(d, 3, VERDE, VERDE_E)
    triangulo(d, 7, 19, VERDE, VERDE_E, esquerda=True)


def anterior(d):
    triangulo(d, 5, 17, VERDE, VERDE_E, esquerda=True)


def proxima(d):
    triangulo(d, 5, 17, VERDE, VERDE_E)


def ultima(d):
    triangulo(d, 3, 15, VERDE, VERDE_E)
    barra_v(d, 16, VERDE, VERDE_E)


def nova(d):
    d.rounded_rectangle([p(9), p(3), p(13), p(19)], radius=E, fill=AZUL, outline=AZUL_E, width=E)
    d.rounded_rectangle([p(3), p(9), p(19), p(13)], radius=E, fill=AZUL, outline=AZUL_E, width=E)
    d.rectangle([p(9) + E, p(9) + E, p(13) - E, p(13) - E], fill=AZUL)


def excluir(d):
    d.rounded_rectangle([p(3), p(9), p(19), p(13)], radius=E, fill=AZUL, outline=AZUL_E, width=E)


def alterar(d):  # lápis inclinado
    corpo = [(p(5), p(14)), (p(14), p(5)), (p(17), p(8)), (p(8), p(17))]
    d.polygon(corpo, fill=AMARELO, outline=(170, 120, 20), width=E)
    d.polygon([(p(14), p(5)), (p(16), p(3)), (p(19), p(6)), (p(17), p(8))], fill=(230, 110, 120), outline=(150, 60, 70), width=E)
    d.polygon([(p(5), p(14)), (p(8), p(17)), (p(3), p(19))], fill=(240, 220, 180), outline=(170, 120, 20), width=E)
    d.polygon([(p(3), p(19)), (p(4), p(17)), (p(5), p(18))], fill=CINZA_E)


def visto(d, cor=VERDE, borda=VERDE_E):
    d.line([(p(4), p(11)), (p(9), p(16)), (p(18), p(6))], fill=borda, width=p(4), joint="curve")
    d.line([(p(4), p(11)), (p(9), p(16)), (p(18), p(6))], fill=cor, width=p(2.6), joint="curve")


def salvar(d):  # "postar": visto cinza-esverdeado, como gravar
    visto(d, (120, 140, 130), (80, 95, 88))


def cancelar(d):
    for a, b in (((5, 5), (17, 17)), ((17, 5), (5, 17))):
        d.line([(p(a[0]), p(a[1])), (p(b[0]), p(b[1]))], fill=VERMELHO_E, width=p(4.4))
        d.line([(p(a[0]), p(a[1])), (p(b[0]), p(b[1]))], fill=VERMELHO, width=p(3))


def seta_circular(d, cor, borda, inicio, fim, ponta):
    caixa = [p(4), p(4), p(18), p(18)]
    d.arc(caixa, inicio, fim, fill=borda, width=p(3.6))
    d.arc(caixa, inicio, fim, fill=cor, width=p(2.2))
    d.polygon([(p(x), p(y)) for x, y in ponta], fill=cor, outline=borda, width=E)


def atualizar(d):
    seta_circular(d, AZUL, AZUL_E, 200, 350, [(14, 2), (20, 7), (13, 9)])
    seta_circular(d, AZUL, AZUL_E, 20, 170, [(8, 20), (2, 15), (9, 13)])


def localizar(d):
    d.ellipse([p(3), p(3), p(14), p(14)], fill=(220, 236, 250), outline=AZUL_E, width=p(2.2))
    d.line([(p(12.5), p(12.5)), (p(19), p(19))], fill=CINZA_E, width=p(3.6))


def filtrar(d):
    d.polygon([(p(3), p(4)), (p(19), p(4)), (p(13), p(11)), (p(13), p(18)), (p(9), p(16)), (p(9), p(11))],
              fill=(90, 160, 230), outline=AZUL_E, width=E)


def ordenar(d):
    for x, sobe in ((6, False), (15, True)):
        d.line([(p(x), p(4)), (p(x), p(18))], fill=AZUL_E, width=p(2.4))
        ponta = [(p(x - 3), p(8)), (p(x + 3), p(8)), (p(x), p(3))] if sobe else [(p(x - 3), p(14)), (p(x + 3), p(14)), (p(x), p(19))]
        d.polygon(ponta, fill=AZUL, outline=AZUL_E, width=E)


def concluir(d):
    d.ellipse([p(2), p(2), p(20), p(20)], fill=VERDE, outline=VERDE_E, width=E)
    d.line([(p(6), p(11)), (p(9.5), p(14.5)), (p(16), p(7.5))], fill=BRANCO, width=p(2.4), joint="curve")


def estornar(d):  # seta voltando (desfaz o fechamento)
    d.arc([p(5), p(5), p(19), p(19)], 180, 450, fill=(180, 95, 15), width=p(3.6))
    d.arc([p(5), p(5), p(19), p(19)], 180, 450, fill=LARANJA, width=p(2.2))
    d.polygon([(p(1), p(12)), (p(9), p(12)), (p(5), p(7))], fill=LARANJA, outline=(180, 95, 15), width=E)
    d.rectangle([p(5), p(11), p(9), p(13)], fill=(0, 0, 0, 0))


def documento(d):
    d.polygon([(p(4), p(2)), (p(13), p(2)), (p(18), p(7)), (p(18), p(20)), (p(4), p(20))], fill=BRANCO, outline=CINZA_E, width=E)
    d.polygon([(p(13), p(2)), (p(13), p(7)), (p(18), p(7))], fill=(220, 224, 230), outline=CINZA_E, width=E)


def html(d):
    documento(d)
    d.ellipse([p(8), p(10), p(17), p(19)], fill=(90, 160, 230), outline=AZUL_E, width=E)
    d.line([(p(8.5), p(14.5)), (p(16.5), p(14.5))], fill=BRANCO, width=E)
    d.ellipse([p(10.5), p(10), p(14.5), p(19)], outline=BRANCO, width=E)


def imprimir(d):
    d.rectangle([p(6), p(2), p(16), p(9)], fill=BRANCO, outline=CINZA_E, width=E)
    d.rounded_rectangle([p(2), p(8), p(20), p(16)], radius=p(2), fill=CINZA, outline=CINZA_E, width=E)
    d.rectangle([p(6), p(13), p(16), p(20)], fill=BRANCO, outline=CINZA_E, width=E)
    d.line([(p(8), p(16)), (p(14), p(16))], fill=CINZA, width=E)
    d.ellipse([p(16), p(10), p(18), p(12)], fill=(120, 220, 120))


DESENHOS = {f.__name__: f for f in (primeira, anterior, proxima, ultima, nova, excluir, alterar, salvar, cancelar,
                                    atualizar, localizar, filtrar, ordenar, concluir, estornar, html, imprimir)}


def gerar() -> list[Path]:
    feitos = []
    for nome, desenho in DESENHOS.items():
        img = tela()
        desenho(ImageDraw.Draw(img))
        pequena = img.resize((T, T), Image.LANCZOS)
        pequena.save(PASTA / f"{nome}.png")
        # apagada: cinza claro e meio transparente (botão desabilitado)
        r, g, b, a = pequena.split()
        cinza = Image.merge("RGB", (r, g, b)).convert("L").point(lambda v: 150 + v // 3)
        apagada = Image.merge("RGBA", (cinza, cinza, cinza, a.point(lambda v: v * 55 // 100)))
        apagada.filter(ImageFilter.SMOOTH).save(PASTA / f"{nome}_off.png")
        feitos.append(PASTA / f"{nome}.png")
    return feitos


if __name__ == "__main__":
    print(len(gerar()), "ícones gerados em", PASTA)
