"""Consultas al banco de escenas -> Manifiesto.

Aquí se invierte el flujo del proyecto original: en vez de escribir un
manifiesto a mano por reel, el manifiesto se GENERA consultando el banco.
"""
from __future__ import annotations

import random
import re
from datetime import date
from typing import Optional

from .catalog import load_all
from .models import ClipSpec, Manifest, MovieScenes, Scene, format_ts, parse_ts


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


def by_notes_blocks(pelicula: str, titulo: str, cut_seconds: float,
                    speed: float = 1.0, seed: Optional[int] = None,
                    theme: str = "trance") -> Manifest:
    """Edit por bloques narrativos desde las notas del banco (tema trance).

    Toma las escenas de la película cuya nota siga el patrón
    `<grupo><número opcional>` (jeansolo3, clairesola, jeanyclaire7...)
    y arma DOS bloques: soledades (el grupo contiene 'solo'/'sola') y
    compañía (el resto). Cada bloque se baraja con la semilla dada —
    mismo seed, mismo orden — y las soledades van siempre primero.

    Montaje métrico: fin se materializa a in + cut_seconds*speed, así
    todas las escenas duran exactamente cut_seconds en pantalla. Si el
    material marcado no alcanza, error claro indicando qué escenas."""
    movie = next((mv for mv in load_all()
                  if pelicula.lower() in mv.title.lower()), None)
    if movie is None:
        raise ValueError(f"No hay ninguna película '{pelicula}' en el banco.")

    material = cut_seconds * speed
    solos: list[ClipSpec] = []
    juntos: list[ClipSpec] = []
    cortas: list[str] = []
    for s in movie.scenes:
        grupo = re.sub(r"\d+$", "", (s.note or "").strip().lower())
        if not grupo:
            continue
        if s.duration + 1e-6 < material:
            cortas.append(f"  {s.id} ({s.note}): {s.duration:.2f}s marcados, "
                          f"se necesitan {material:.2f}s")
            continue
        clip = _clip_from(movie, s)
        clip.es_intro = False  # los edits no llevan intro narrativa
        clip.fin = format_ts(parse_ts(s.in_) + material)
        (solos if ("solo" in grupo or "sola" in grupo) else juntos).append(clip)

    if cortas:
        raise ValueError(
            f"Material insuficiente para cortes de {cut_seconds}s en pantalla "
            f"(= {material:.2f}s de fuente con speed {speed}):\n" + "\n".join(cortas))
    if not solos and not juntos:
        raise ValueError(f"'{movie.title}' no tiene escenas con nota de grupo.")

    rng = random.Random(seed)
    rng.shuffle(solos)
    rng.shuffle(juntos)
    return Manifest(titulo=titulo, theme=theme, peliculas=solos + juntos,
                    cut_seconds=cut_seconds, speed=speed, orden_seed=seed)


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
