"""Motor de dirección de arte: overlays tipográficos del reel.

Unifica lo que antes vivía duplicado en extractor.py e intro_generator.py.
Renderiza a 2x y reduce con LANCZOS para bordes limpios. Si no existe la
plantilla base (assets/templates/*.png) genera un degradado programático,
así el proyecto funciona recién clonado.

Todas las coordenadas verticales salen de geometry.Layout: la tipografía
vive dentro del recorte 3:4 del grid y fuera de la UI de Instagram.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .. import config
from .geometry import Layout, layout

RGB = tuple[int, int, int]
STARS = "\u2605" * 5  # ★★★★★
STAR_GREEN = (0, 224, 84)  # verde Letterboxd


# ------------------------------------------------------------------
# Recursos
# ------------------------------------------------------------------

def _font(key: str, size: int) -> ImageFont.FreeTypeFont:
    path = config.resolve(config.load()["fonts"][key])
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        try:  # fallback razonable multiplataforma
            return ImageFont.truetype("DejaVuSerif.ttf" if key == "titulo" else "DejaVuSans.ttf", size)
        except OSError:
            return ImageFont.load_default()


def _base_canvas(lay: Layout, template_name: str) -> Image.Image:
    tpl = config.resolve(f"assets/templates/{template_name}")
    if Path(tpl).exists():
        return Image.open(tpl).convert("RGBA")
    # Degradado programático: viñeta inferior para asentar la tipografía.
    W, H = lay.canvas_w, lay.canvas_h
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base)
    t_top, t_bottom = lay.text_zone
    for y in range(t_top - 120, H):
        alpha = int(min(max((y - (t_top - 120)) / 500, 0), 1) * 150)
        draw.line([(0, y), (W, y)], fill=(0, 0, 0, alpha))
    return base


def _center_x(draw: ImageDraw.ImageDraw, text: str, font, canvas_w: int) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    return (canvas_w - (box[2] - box[0])) // 2


def _tracked_width(draw, text: str, font, tracking: int) -> int:
    w = 0
    for ch in text:
        w += draw.textbbox((0, 0), ch, font=font)[2] + tracking
    return w - tracking


def _draw_tracked(draw, x: int, y: int, text: str, font, fill, tracking: int) -> None:
    cx = x
    for ch in text:
        draw.text((cx, y), ch, font=font, fill=fill)
        cx += draw.textbbox((0, 0), ch, font=font)[2] + tracking


# ------------------------------------------------------------------
# Título letra por letra (edits): un PNG por letra, en su posición
# final; el grafo FFmpeg las enciende escalonadas con fades alfa.
# ------------------------------------------------------------------

def title_letter_overlays(titulo: str, accent: RGB, dest_dir) -> list[str]:
    from pathlib import Path as _Path

    lay = layout()
    scale = 2
    W, H = lay.canvas_w, lay.canvas_h
    W2, H2 = W * scale, H * scale

    texto = titulo.upper()
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

    def medir(tam: int):
        fuente = _font("titulo", tam * scale)
        anchos = [probe.textbbox((0, 0), ch, font=fuente)[2] for ch in texto]
        track = max(2, tam // 12) * scale
        return fuente, anchos, track, sum(anchos) + track * (len(texto) - 1)

    # 120 px para títulos cortos (SOMBRE); los largos ("SANS TOIT NI LOI")
    # se achican hasta caber con margen dentro del ancho del lienzo.
    max_w = int(W2 * 0.86)
    tam = 120
    f_titulo, anchos, track, total_w = medir(tam)
    while total_w > max_w and tam > 40:
        tam -= 4
        f_titulo, anchos, track, total_w = medir(tam)
    x = (W2 - total_w) // 2
    y = (H // 2 - 85) * scale  # centrado sobre la imagen del clip

    rutas: list[str] = []
    for i, ch in enumerate(texto):
        if not ch.strip():  # los espacios solo avanzan el cursor
            x += anchos[i] + track
            continue

        shadow = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).text((x, y), ch, font=f_titulo, fill=(0, 0, 0, 210))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6 * scale))

        txt = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        ImageDraw.Draw(txt).text((x, y), ch, font=f_titulo, fill=accent)

        dest = str(_Path(dest_dir) / f"letra_{i:02d}.png")
        Image.alpha_composite(shadow, txt).resize((W, H), Image.Resampling.LANCZOS).save(dest)
        rutas.append(dest)
        x += anchos[i] + track
    return rutas


# ------------------------------------------------------------------
# Placa de título de escena (visible solo los primeros segundos)
# ------------------------------------------------------------------

def scene_title_overlay(titulo: str, rating: float, accent: RGB, dest: str) -> str:
    """Título + estrellas del rating centrados sobre la imagen del clip,
    ambos teñidos con el acento K-Means de la escena. El grafo FFmpeg los
    desvanece tras render.title_seconds; después la escena queda limpia."""
    lay = layout()
    scale = 2
    W, H = lay.canvas_w, lay.canvas_h
    W2, H2 = W * scale, H * scale

    f_titulo = _font("titulo", 92 * scale)
    f_stars = _font("simbolos", 55 * scale)

    # Centrado vertical sobre el clip (que vive centrado en el lienzo):
    # dentro de la imagen incluso para un scope 2.39:1.
    y_titulo = (H // 2 - 90) * scale
    y_stars = (H // 2 + 50) * scale

    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

    # Un título largo ("Nadie está a salvo de Sam") se cortaba contra los
    # bordes del lienzo: la placa se achica hasta entrar en el ancho útil.
    texto = titulo.upper()
    max_w = W2 - 120 * scale
    while (probe.textbbox((0, 0), texto, font=f_titulo)[2] > max_w
           and f_titulo.size > 44 * scale):
        f_titulo = _font("titulo", f_titulo.size - 4 * scale)

    x_titulo = _center_x(probe, texto, f_titulo, W2)
    stars_box = probe.textbbox((0, 0), STARS, font=f_stars)
    stars_w = stars_box[2] - stars_box[0]
    x_stars = (W2 - stars_w) // 2

    # Sombra difuminada para legibilidad sobre cualquier fotografía.
    shadow = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    s = ImageDraw.Draw(shadow)
    s.text((x_titulo, y_titulo), texto, font=f_titulo, fill=(0, 0, 0, 210))
    s.text((x_stars, y_stars), STARS, font=f_stars, fill=(0, 0, 0, 210))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6 * scale))

    txt = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    ImageDraw.Draw(txt).text((x_titulo, y_titulo), texto, font=f_titulo, fill=accent)

    # Estrellas con máscara de rating: llenas en acento, vacías en gris.
    stars = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    ImageDraw.Draw(stars).text((x_stars, y_stars), STARS, font=f_stars,
                               fill=(120, 120, 120, 180))
    filled = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    ImageDraw.Draw(filled).text((x_stars, y_stars), STARS, font=f_stars, fill=accent)
    mask = Image.new("L", (W2, H2), 0)
    ImageDraw.Draw(mask).rectangle(
        [0, 0, x_stars + stars_w * (rating / 5.0), H2], fill=255)
    stars.paste(filled, (0, 0), mask)
    txt = Image.alpha_composite(txt, stars)

    combined = Image.alpha_composite(shadow, txt).resize((W, H), Image.Resampling.LANCZOS)
    combined.save(dest)
    return dest


# ------------------------------------------------------------------
# Overlay de clip (layout Letterboxd — conservado para temas editoriales)
# ------------------------------------------------------------------

def clip_overlay(titulo: str, director: str, ano: str, rating: float,
                 accent: RGB, dest: str) -> str:
    lay = layout()
    scale = 2
    W, H = lay.canvas_w, lay.canvas_h
    W2, H2 = W * scale, H * scale

    base = _base_canvas(lay, "base_clip.png")

    f_titulo = _font("titulo", 90 * scale)
    f_info = _font("info", 32 * scale)
    f_stars = _font("simbolos", 65 * scale)

    # Posiciones verticales dentro de la zona de texto segura.
    t_top, t_bottom = lay.text_zone
    zone_h = t_bottom - t_top
    y_titulo = (t_top + int(zone_h * 0.05)) * scale
    y_director = (t_top + int(zone_h * 0.38)) * scale
    y_linea = (t_top + int(zone_h * 0.52)) * scale
    y_ano = (t_top + int(zone_h * 0.58)) * scale
    y_stars = (t_top + int(zone_h * 0.74)) * scale

    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    x_titulo = _center_x(probe, titulo.upper(), f_titulo, W2)
    x_director = _center_x(probe, director.upper(), f_info, W2)
    x_ano = _center_x(probe, ano, f_info, W2)
    stars_box = probe.textbbox((0, 0), STARS, font=f_stars)
    stars_w = stars_box[2] - stars_box[0]
    x_stars = (W2 - stars_w) // 2

    # --- Capa glow/sombra ---
    glow = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.text((x_titulo, y_titulo), titulo.upper(), font=f_titulo, fill=(*accent, 130))
    for x, y, txt, fnt in ((x_director, y_director, director.upper(), f_info),
                           (x_ano, y_ano, ano, f_info),
                           (x_stars, y_stars, STARS, f_stars)):
        g.text((x, y), txt, font=fnt, fill=(0, 0, 0, 180))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=8 * scale))

    # --- Capa de texto ---
    txt = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    d.text((x_titulo, y_titulo), titulo.upper(), font=f_titulo, fill=accent)
    d.text((x_director, y_director), director.upper(), font=f_info, fill=(235, 235, 235))
    half_line = 120 * scale
    d.line([(W2 // 2 - half_line, y_linea), (W2 // 2 + half_line, y_linea)],
           fill=(*accent, 100), width=scale)
    d.text((x_ano, y_ano), ano, font=f_info, fill=(180, 180, 180))

    # --- Estrellas con máscara de rating (sandbox aislado) ---
    stars = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    ImageDraw.Draw(stars).text((x_stars, y_stars), STARS, font=f_stars, fill=(50, 50, 50, 200))
    green = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    ImageDraw.Draw(green).text((x_stars, y_stars), STARS, font=f_stars, fill=STAR_GREEN)
    mask = Image.new("L", (W2, H2), 0)
    ImageDraw.Draw(mask).rectangle(
        [0, 0, x_stars + stars_w * (rating / 5.0), H2], fill=255)
    stars.paste(green, (0, 0), mask)
    txt = Image.alpha_composite(txt, stars)

    combined = Image.alpha_composite(glow, txt).resize((W, H), Image.Resampling.LANCZOS)
    Image.alpha_composite(base, combined).save(dest)
    return dest


# ------------------------------------------------------------------
# Overlay de intro
# ------------------------------------------------------------------

def intro_overlay(linea1: str, linea2: str, accent: RGB, dest: str,
                  accent_line1: bool = False) -> str:
    """Tipografía de la intro sobre lienzo transparente: las letras caen
    sobre la imagen del clip (centrado en el lienzo, igual que la escena).
    La sombra difuminada garantiza legibilidad sin plantilla de fondo.

    accent_line1 tiñe TAMBIÉN la línea chica con el acento K-Means (en vez
    del blanco): decide el tema, para que las versiones del mensual puedan
    compararse sin que una toque a la otra."""
    lay = layout()
    scale = 2
    W, H = lay.canvas_w, lay.canvas_h
    W2, H2 = W * scale, H * scale

    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    f_small = _font("info", 35 * scale)
    f_big = _font("titulo", 110 * scale)

    top, main = linea1.upper(), linea2.upper()
    track_top, track_main = 20 * scale, 2 * scale

    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

    # Ajuste al ancho útil: el texto de la intro lo decide el tema y puede
    # ser bastante más largo que el de v1 ("películas que he visto", que
    # entraba justo). Sin esto la línea se cortaba contra los bordes del
    # lienzo. Primero cede el tracking, que es puro aire; recién después
    # el cuerpo de la letra.
    max_w = W2 - 120 * scale
    while _tracked_width(probe, top, f_small, track_top) > max_w:
        if track_top > 4 * scale:
            track_top -= 2 * scale
        elif f_small.size > 22 * scale:
            f_small = _font("info", f_small.size - 2 * scale)
        else:
            break
    while _tracked_width(probe, main, f_big, track_main) > max_w and f_big.size > 48 * scale:
        f_big = _font("titulo", f_big.size - 4 * scale)

    x_top = (W2 - _tracked_width(probe, top, f_small, track_top)) // 2
    x_main = (W2 - _tracked_width(probe, main, f_big, track_main)) // 2
    y_top = H2 // 2 - 120 * scale
    y_main = H2 // 2 - 20 * scale

    shadow = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    s = ImageDraw.Draw(shadow)
    _draw_tracked(s, x_top, y_top, top, f_small, (0, 0, 0, 200), track_top)
    _draw_tracked(s, x_main, y_main, main, f_big, (0, 0, 0, 200), track_main)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6 * scale))

    txt = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    _draw_tracked(d, x_top, y_top, top, f_small,
                  accent if accent_line1 else (240, 240, 240), track_top)
    _draw_tracked(d, x_main, y_main, main, f_big, accent, track_main)

    combined = Image.alpha_composite(shadow, txt).resize((W, H), Image.Resampling.LANCZOS)
    Image.alpha_composite(base, combined).save(dest)
    return dest
