"""Gera o ícone do PC Optimizer: packaging/app.png (janela) e packaging/app.ico (executável).

Desenho próprio: um quadrado escuro com arredondamento, um medidor em anel na cor de
destaque do tema e um ponto central. Rode de novo se mudar o desenho:
    python packaging/make_icon.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
BACKGROUND = (31, 31, 31, 255)  # mesma base escura do tema
RING_TRACK = (58, 58, 58, 255)
ACCENT = (96, 205, 255, 255)  # cor de destaque do tema escuro
SIZE = 1024  # desenhado grande e reduzido: as bordas ficam lisas
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw(size: int = SIZE) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw_ = ImageDraw.Draw(img)
    radius = int(size * 0.22)
    draw_.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=BACKGROUND)
    margin = int(size * 0.2)
    box = (margin, margin, size - margin, size - margin)
    width = int(size * 0.09)
    # Trilha do medidor (anel completo, discreto) e o arco de destaque (~3/4 do anel).
    draw_.arc(box, start=0, end=360, fill=RING_TRACK, width=width)
    draw_.arc(box, start=135, end=45, fill=ACCENT, width=width)
    center = size / 2
    dot = int(size * 0.07)
    draw_.ellipse((center - dot, center - dot, center + dot, center + dot), fill=ACCENT)
    # Ponteiro curto do centro, apontando para o fim do arco.
    angle = math.radians(-60)
    length = size * 0.26
    tip = (center + length * math.cos(angle), center + length * math.sin(angle))
    draw_.line((center, center, *tip), fill=ACCENT, width=int(size * 0.045))
    return img


def main() -> None:
    master = draw(SIZE)
    master.resize((256, 256), Image.Resampling.LANCZOS).save(HERE / "app.png")
    master.save(HERE / "app.ico", format="ICO", sizes=ICO_SIZES)
    print("ícone gerado:", HERE / "app.ico", HERE / "app.png")


if __name__ == "__main__":
    main()
