"""Decisiones narrativas del reel: quién abre, en qué orden se cuenta.

Conserva la lógica del orquestador original: la intro usa la escena
marcada (o la de mayor rating como fallback) y el cuerpo se ordena en
rating ascendente para construir una curva de clímax.
"""
from __future__ import annotations

from .models import ClipSpec, Manifest


def pick_intro(manifest: Manifest) -> ClipSpec:
    for clip in manifest.peliculas:
        if clip.es_intro:
            return clip
    # Fallback: la de mayor rating abre el reel.
    return max(manifest.peliculas, key=lambda c: float(c.rating))


def intro_window(clip: ClipSpec) -> tuple[str, str]:
    """La intro puede usar una ventana de tiempo distinta a la del clip
    del cuerpo (intro_inicio/intro_fin), como en el proyecto original."""
    return (clip.intro_inicio or clip.inicio, clip.intro_fin or clip.fin)


def body_order(manifest: Manifest) -> list[ClipSpec]:
    """Curva de clímax: de menor a mayor rating."""
    return sorted(manifest.peliculas, key=lambda c: float(c.rating))
