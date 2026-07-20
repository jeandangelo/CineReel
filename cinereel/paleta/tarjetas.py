"""Tarjetas PNG del formato color: barcode, paleta global y actos.

Formato 1080x1350 (4:5 de publicación IG). Estas tarjetas son la versión
estática; el reel animado del formato llegará en la fase siguiente y
consumirá el mismo analisis.json.
"""

from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ANCHO = 1080
ALTO = 1350
FONDO = (12, 12, 14)


def _fuente(tamano: int) -> ImageFont.FreeTypeFont:
    for ruta in (
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if os.path.exists(ruta):
            return ImageFont.truetype(ruta, tamano)
    return ImageFont.load_default()


def generar_barcode(promedios: list[np.ndarray], ruta_salida: Path) -> None:
    """Cada muestra de la película = una columna vertical con su color."""
    barra = np.zeros((ALTO, len(promedios), 3), dtype=np.uint8)
    for i, c in enumerate(promedios):
        barra[:, i] = c
    img = cv2.resize(barra, (ANCHO, ALTO), interpolation=cv2.INTER_NEAREST)
    Image.fromarray(img).save(ruta_salida)


def tarjeta_paleta(colores, pesos, titulo: str, ruta_salida: Path) -> None:
    """La película en N colores: franjas proporcionales a su peso."""
    img = Image.new("RGB", (ANCHO, ALTO), FONDO)
    d = ImageDraw.Draw(img)
    y = int(ALTO * 0.14)
    alto_util = int(ALTO * 0.78)
    for c, p in zip(colores, pesos):
        alto = max(int(alto_util * p / pesos.sum()), 8)
        d.rectangle([0, y, ANCHO, y + alto], fill=tuple(int(v) for v in c))
        hexcode = "#{:02X}{:02X}{:02X}".format(*[int(v) for v in c])
        lum = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
        texto_color = (0, 0, 0) if lum > 140 else (255, 255, 255)
        d.text((40, y + alto // 2 - 16), hexcode, fill=texto_color, font=_fuente(32))
        y += alto
    d.text((40, int(ALTO * 0.045)), titulo.upper(), fill=(240, 240, 240), font=_fuente(52))
    img.save(ruta_salida)


def tarjeta_actos(paletas_actos, titulo: str, ruta_salida: Path) -> None:
    """Tres columnas (acto 1/2/3), cada una con su paleta vertical."""
    img = Image.new("RGB", (ANCHO, ALTO), FONDO)
    d = ImageDraw.Draw(img)
    d.text((40, int(ALTO * 0.045)), f"{titulo.upper()} · COLOR POR ACTOS",
           fill=(240, 240, 240), font=_fuente(44))
    margen, gap = 40, 24
    ancho_col = (ANCHO - 2 * margen - 2 * gap) // 3
    y0, y1 = int(ALTO * 0.16), int(ALTO * 0.92)
    for i, (colores, pesos) in enumerate(paletas_actos):
        x = margen + i * (ancho_col + gap)
        d.text((x, y0 - 44), f"ACTO {i + 1}", fill=(200, 200, 200), font=_fuente(30))
        y = y0
        alto_util = y1 - y0
        for c, p in zip(colores, pesos):
            alto = max(int(alto_util * p / pesos.sum()), 6)
            d.rectangle([x, y, x + ancho_col, y + alto], fill=tuple(int(v) for v in c))
            y += alto
    img.save(ruta_salida)
