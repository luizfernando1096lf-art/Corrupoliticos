"""Gera assets/icon.ico e assets/icon.png a partir da identidade visual do app.

Uso:  python tools/make_icon.py
Requer Pillow (dependencia de desenvolvimento).
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parent.parent
ASSETS = BASE / "assets"
SIZE = 256
SCALE = 4  # desenha em 1024 px e reduz para suavizar as bordas

VERDE_CLARO = (0, 224, 161)
VERDE_ESCURO = (0, 163, 116)
FUNDO_BARRAS = (4, 20, 14)


def _gradiente(tamanho: int) -> Image.Image:
    """Gradiente diagonal equivalente ao QLinearGradient do LogoMark."""
    img = Image.new("RGBA", (tamanho, tamanho))
    pixels = img.load()
    for y in range(tamanho):
        for x in range(tamanho):
            t = (x + y) / (2 * (tamanho - 1))
            cor = tuple(
                round(a + (b - a) * t) for a, b in zip(VERDE_CLARO, VERDE_ESCURO)
            )
            pixels[x, y] = (*cor, 255)
    return img


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    lado = SIZE * SCALE

    # Fundo: quadrado arredondado com gradiente.
    fundo = _gradiente(lado)
    mascara = Image.new("L", (lado, lado), 0)
    ImageDraw.Draw(mascara).rounded_rectangle(
        (0, 0, lado - 1, lado - 1), radius=int(lado * 0.265), fill=255
    )
    icone = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    icone.paste(fundo, (0, 0), mascara)

    # Três barras, como no logotipo da barra lateral.
    desenho = ImageDraw.Draw(icone)
    largura = lado * 0.13
    base = lado - lado * 0.22
    x = lado * 0.24
    for altura_relativa in (0.24, 0.42, 0.32):
        altura = lado * altura_relativa
        desenho.rounded_rectangle(
            (x, base - altura, x + largura, base),
            radius=largura / 2,
            fill=(*FUNDO_BARRAS, 255),
        )
        x += largura + lado * 0.09

    icone = icone.resize((SIZE, SIZE), Image.LANCZOS)

    png = ASSETS / "icon.png"
    icone.save(png)
    ico = ASSETS / "icon.ico"
    icone.save(
        ico,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"gerado {png}")
    print(f"gerado {ico}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
