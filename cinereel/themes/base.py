"""Un Theme es una decisión estética COMPLETA, no un filtro suelto:
look (color/grano/LUT), textos de la intro y plantilla de caption.

Fase 3 sumará: paleta fija opcional, tipografía por tema y ritmo de corte.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..render.graph import LookSpec


@dataclass
class Theme:
    name: str
    look: LookSpec = field(default_factory=LookSpec)
    intro_line1: str = "películas que he visto"
    caption_template: str = "{titulo} 🎬\n\n{peliculas}\n\n{hashtags}"
    hashtags: list[str] = field(default_factory=lambda: [
        "#cine", "#peliculas", "#film", "#cinephile", "#movierecommendations",
    ])


_REGISTRY: dict[str, Theme] = {}


def register(theme: Theme) -> Theme:
    _REGISTRY[theme.name] = theme
    return theme


def get(name: str) -> Theme:
    # Importa los temas para poblar el registro.
    from . import halloween, mensual, monologos, violentas  # noqa: F401
    if name not in _REGISTRY:
        raise KeyError(f"Tema desconocido: {name}. Disponibles: {sorted(_REGISTRY)}")
    return _REGISTRY[name]
