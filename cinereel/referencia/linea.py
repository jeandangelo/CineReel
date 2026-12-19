"""Línea de tiempo PNG de la receta: para contrastar la medición con el ojo.

Franja superior: cada plano es un bloque de ancho proporcional a su duración,
pintado con su color mediano (los tramos negro, en negro con borde).
Debajo: marcas de corte (blanco) y beats (gris) en la misma escala.
Abajo: curva de luminancia por plano.
"""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ANCHO, ALTO = 1600, 420
MARGEN = 40
FONDO = (12, 12, 14)


def _fuente(t: int):
    for ruta in ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(ruta):
            return ImageFont.truetype(ruta, t)
    return ImageFont.load_default()


def dibujar(receta: dict, ruta: Path) -> None:
    img = Image.new("RGB", (ANCHO, ALTO), FONDO)
    d = ImageDraw.Draw(img)
    total = receta["video"]["duracion"] or 1.0
    util = ANCHO - 2 * MARGEN

    def x(t: float) -> int:
        return MARGEN + int(round(t / total * util))

    m = receta["montaje"]
    titulo = (f"{receta['archivo']}  ·  {m['tipo']}  ·  {len(receta['planos'])} planos  ·  "
              f"mediana {m['planos']['mediana']:.2f}s  ·  cv {m['planos']['cv']:.2f}")
    if receta["audio"] and receta["audio"]["tempo_bpm"]:
        titulo += f"  ·  {receta['audio']['tempo_bpm']} BPM"
    d.text((MARGEN, 12), titulo, fill=(230, 230, 230), font=_fuente(18))

    y0, y1 = 50, 200
    for p in receta["planos"]:
        rgb = tuple(int(p["color"][i:i + 2], 16) for i in (1, 3, 5))
        d.rectangle([x(p["inicio"]), y0, max(x(p["inicio"]), x(p["fin"]) - 1), y1], fill=rgb,
                    outline=(60, 60, 60) if p["negro"] else None)
        # Divisiones de mosaico y barras negras, a la altura relativa del cuadro.
        for f in p.get("franjas") or []:
            ya, yb = y0 + int(f["desde"] * (y1 - y0)), y0 + int(f["hasta"] * (y1 - y0))
            if f["negra"]:
                d.rectangle([x(p["inicio"]), ya, max(x(p["inicio"]), x(p["fin"]) - 1), yb], fill=(0, 0, 0))
            if f["desde"] > 0:
                tinta = (200, 200, 200) if sum(rgb) < 150 else FONDO
                d.line([x(p["inicio"]), ya, x(p["fin"]) - 1, ya], fill=tinta, width=3)

    # Cortes y beats.
    for b in receta.get("_beats", []):
        d.line([x(b), 215, x(b), 235], fill=(110, 110, 110), width=1)
    for p in receta["planos"][1:]:
        d.line([x(p["inicio"]), 205, x(p["inicio"]), 245], fill=(240, 240, 240), width=2)
    d.text((MARGEN, 250), "cortes (blanco) · beats (gris) · líneas oscuras = división de mosaico", fill=(140, 140, 140), font=_fuente(13))

    # Luminancia por plano (0-255 → franja inferior).
    ya, yb = 280, ALTO - 30
    d.line([MARGEN, yb, ANCHO - MARGEN, yb], fill=(50, 50, 50))
    puntos = []
    for p in receta["planos"]:
        yy = yb - int(p["luma"] / 255 * (yb - ya))
        puntos += [(x(p["inicio"]), yy), (x(p["fin"]), yy)]
    if len(puntos) >= 2:
        d.line(puntos, fill=(220, 190, 120), width=2)
    d.text((MARGEN, ALTO - 24), "luminancia por plano", fill=(140, 140, 140), font=_fuente(13))
    img.save(ruta)
