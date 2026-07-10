"""Generación de caption + hashtags según el tema."""
from __future__ import annotations

from ..models import Manifest
from ..themes import get as get_theme


def build_caption(manifest: Manifest) -> str:
    theme = get_theme(manifest.theme)
    lines = []
    vistas: set[tuple[str, str]] = set()  # los edits repiten película: 1 línea
    for c in sorted(manifest.peliculas, key=lambda x: -float(x.rating)):
        if (c.titulo, c.ano) in vistas:
            continue
        vistas.add((c.titulo, c.ano))
        stars = "★" * int(round(float(c.rating)))
        lines.append(f"🎞 {c.titulo} ({c.ano}) — {c.director} {stars}")
    return theme.caption_template.format(
        titulo=manifest.titulo,
        peliculas="\n".join(lines),
        hashtags=" ".join(theme.hashtags),
    )
