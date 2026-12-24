"""Gera os ícones da barra do OpenSAC Fix (PNG 22 px + versão apagada). Rodar só quando mudar o desenho:

    python opensac_terminal/assets/icones/fix/_gerar.py

Desenho próprio: formas simples em 4x reduzidas com suavização. O programa só abre os PNG prontos.
"""
from pathlib import Path

from PIL import Image, ImageDraw

PASTA = Path(__file__).parent
T, E = 22, 4
S = T * E
VERDE, VERDE_E = (34, 160, 90), (20, 110, 60)
AZUL, AZUL_E = (37, 110, 220), (25, 75, 160)
LARANJA, LARANJA_E = (235, 140, 30), (170, 95, 15)
AMARELO, AMARELO_E = (245, 190, 40), (180, 130, 10)
CINZA, CINZA_E = (110, 118, 128), (60, 66, 74)
ROXO, ROXO_E = (124, 58, 237), (88, 40, 170)
BRANCO = (255, 255, 255)


def p(v):
    return int(round(v * E))


def caixa(*v):
    return [p(x) for x in v]


def verificar(d):  # lupa com visto
    d.ellipse(caixa(2, 2, 15, 15), fill=BRANCO, outline=VERDE_E, width=p(1.6))
    d.line(caixa(13, 13, 19.5, 19.5), fill=CINZA_E, width=p(3))
    d.line([(p(5.5), p(9)), (p(7.8), p(11.3)), (p(12), p(6))], fill=VERDE, width=p(1.8), joint="curve")


def corrigir(d):  # chave inglesa
    d.line(caixa(5, 17, 14, 8), fill=LARANJA_E, width=p(4.2))
    d.line(caixa(5, 17, 14, 8), fill=LARANJA, width=p(2.4))
    d.ellipse(caixa(11, 2, 20, 11), fill=LARANJA, outline=LARANJA_E, width=p(1.2))
    d.polygon([(p(17.5), p(1)), (p(21), p(4.5)), (p(16.5), p(9)), (p(13), p(5.5))], fill=(0, 0, 0, 0))
    d.ellipse(caixa(3, 15, 7, 19), fill=LARANJA, outline=LARANJA_E, width=p(1))


def relatorio(d):  # folha com linhas
    d.rounded_rectangle(caixa(4, 2, 18, 20), radius=p(1.5), fill=BRANCO, outline=AZUL_E, width=p(1.3))
    for y in (7, 10.5, 14):
        d.line(caixa(7, y, 15, y), fill=AZUL, width=p(1.3))
    d.line(caixa(7, 17, 12, 17), fill=AZUL, width=p(1.3))


def recuperar(d):  # chave
    d.ellipse(caixa(2, 6, 11, 15), fill=AMARELO, outline=AMARELO_E, width=p(1.3))
    d.ellipse(caixa(5, 9, 8, 12), fill=BRANCO)
    d.line(caixa(10.5, 10.5, 20, 10.5), fill=AMARELO_E, width=p(2.6))
    d.line(caixa(16, 10.5, 16, 14.5), fill=AMARELO_E, width=p(2.2))
    d.line(caixa(19, 10.5, 19, 13.5), fill=AMARELO_E, width=p(2.2))


def suporte(d):  # fone de atendimento
    d.arc(caixa(3, 3, 19, 19), 180, 360, fill=AZUL_E, width=p(2))
    d.rounded_rectangle(caixa(2, 10, 6.5, 17), radius=p(1.5), fill=AZUL, outline=AZUL_E, width=p(1))
    d.rounded_rectangle(caixa(15.5, 10, 20, 17), radius=p(1.5), fill=AZUL, outline=AZUL_E, width=p(1))
    d.line([(p(18), p(17)), (p(17), p(20)), (p(12), p(20))], fill=AZUL_E, width=p(1.4))


def passo(d):  # lista com vistos
    d.rounded_rectangle(caixa(3, 2, 19, 20), radius=p(2), fill=BRANCO, outline=VERDE_E, width=p(1.3))
    for y in (6.5, 11, 15.5):
        d.line([(p(5.5), p(y)), (p(6.8), p(y + 1.3)), (p(9), p(y - 1.2))], fill=VERDE, width=p(1.3))
        d.line(caixa(11, y, 16.5, y), fill=CINZA, width=p(1.3))


def manual(d):  # livro aberto
    d.polygon([(p(11), p(5)), (p(2), p(3)), (p(2), p(17)), (p(11), p(19))], fill=(232, 240, 255), outline=AZUL_E)
    d.polygon([(p(11), p(5)), (p(20), p(3)), (p(20), p(17)), (p(11), p(19))], fill=(232, 240, 255), outline=AZUL_E)
    d.line(caixa(11, 5, 11, 19), fill=AZUL_E, width=p(1.4))
    for y in (8, 11, 14):
        d.line(caixa(4.5, y - .3, 8.5, y + .5), fill=AZUL, width=p(1))
        d.line(caixa(13.5, y + .5, 17.5, y - .3), fill=AZUL, width=p(1))


def desempenho(d):  # raio
    d.polygon([(p(13), p(1)), (p(4), p(12.5)), (p(10), p(12.5)), (p(8), p(21)), (p(18), p(8.5)), (p(12), p(8.5))],
              fill=AMARELO, outline=AMARELO_E)


def ajuda(d):  # círculo com ?
    d.ellipse(caixa(2, 2, 20, 20), fill=ROXO, outline=ROXO_E, width=p(1))
    d.arc(caixa(7.5, 5.5, 14.5, 12), 200, 360 + 60, fill=BRANCO, width=p(1.9))
    d.line(caixa(11, 11.5, 11, 13.5), fill=BRANCO, width=p(1.9))
    d.ellipse(caixa(10, 15.2, 12, 17.2), fill=BRANCO)


def salvar(nome, desenho):
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    desenho(ImageDraw.Draw(img))
    img = img.resize((T, T), Image.LANCZOS)
    img.save(PASTA / f"{nome}.png")
    cinza = img.convert("LA").convert("RGBA")
    alfa = cinza.getchannel("A").point(lambda a: a * 45 // 100)
    cinza.putalpha(alfa)
    cinza.save(PASTA / f"{nome}_off.png")


if __name__ == "__main__":
    for nome, f in (("verificar", verificar), ("corrigir", corrigir), ("relatorio", relatorio), ("recuperar", recuperar),
                    ("suporte", suporte), ("passo", passo), ("manual", manual), ("desempenho", desempenho), ("ajuda", ajuda)):
        salvar(nome, f)
