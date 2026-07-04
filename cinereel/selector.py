"""Consultas al banco de escenas -> Manifiesto.

Aquí se invierte el flujo del proyecto original: en vez de escribir un
manifiesto a mano por reel, el manifiesto se GENERA consultando el banco.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from .catalog import load_all
from .models import ClipSpec, Manifest, MovieScenes, Scene


def _clip_from(movie: MovieScenes, scene: Scene) -> ClipSpec:
    return ClipSpec(
        titulo=movie.title,
        director=movie.director,
        ano=str(movie.year),
        rating=movie.rating,
        archivo_origen=movie.file,
        inicio=scene.in_,
        fin=scene.out,
        es_intro=scene.intro_candidate,
        look_override=scene.look_override,
    )


def by_period(year: int, month: int, titulo: str, theme: str = "mensual") -> Manifest:
    """Reel mensual: una escena por película vista en el período."""
    clips: list[ClipSpec] = []
    for movie in load_all():
        if not movie.watched_at or not movie.scenes:
            continue
        w = movie.watched_at
        if w.year == year and w.month == month:
            # La escena más intensa representa a la película en el mensual;
            # si hay candidata a intro, se prefiere para conservar la bandera.
            scene = max(movie.scenes, key=lambda s: (s.intro_candidate, s.intensity))
            clips.append(_clip_from(movie, scene))
    return Manifest(titulo=titulo, theme=theme, peliculas=clips)


def by_tag(tag: str, titulo: str, theme: str, limit: Optional[int] = None,
           min_rating: float = 0.0) -> Manifest:
    """Reel temático: todas las escenas del banco con un tag dado."""
    clips: list[ClipSpec] = []
    for movie in load_all():
        if movie.rating < min_rating:
            continue
        for scene in movie.scenes:
            if tag in scene.tags:
                clips.append(_clip_from(movie, scene))
    clips.sort(key=lambda c: c.rating, reverse=True)
    if limit:
        clips = clips[:limit]
    return Manifest(titulo=titulo, theme=theme, peliculas=clips)
