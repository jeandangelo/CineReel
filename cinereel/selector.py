"""Consultas al banco de escenas -> candidatas / Manifiesto.

Aquí se invierte el flujo del proyecto original: en vez de escribir un
manifiesto a mano por reel, se CONSULTA el banco. Pero el reel es una
selección editorial (decisión #1 del REQUERIMIENTOS_v2): el selector
PROPONE candidatas e informa su estado de publicación; nunca decide un
reel por su cuenta. La unidad de "no repetir" es la ESCENA (decisión #2):
`published.json` marca por `scene_id`, no por película.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from datetime import date
from typing import Optional

from .catalog import escena_publicada, load_all
from .models import ClipSpec, Manifest, MovieScenes, Scene, format_ts, parse_ts


# ------------------------------------------------------------------
# Candidatas (B3/B6): el selector informa, no filtra solo.
# ------------------------------------------------------------------

@dataclass
class SceneCandidate:
    scene: Scene
    published_in: list[str]  # reels donde YA se publicó esta escena

    @property
    def publicada(self) -> bool:
        return bool(self.published_in)


@dataclass
class MovieCandidate:
    movie: MovieScenes
    scenes: list[SceneCandidate]

    @property
    def tiene_libres(self) -> bool:
        """True si al menos una escena de la película no se publicó aún."""
        return any(not s.publicada for s in self.scenes)


# Criterios derivados (B5): salen de datos que ya existen (no requieren
# etiquetar) y funcionan retroactivamente sobre todo el catálogo. Son la
# fuente principal de formatos de reel.
CRITERIOS = ("mes", "inicial", "decada", "director", "genero", "keyword",
             "idioma", "tag")


def _en_periodo(watchings: list[date], periodo: str) -> bool:
    """¿Alguna fecha de visualización cae en el período 'YYYY-MM'?
    Un revisionado de julio hace elegible al reel de julio aunque la
    película se viera primero en mayo (decisión #4)."""
    try:
        y, mth = (int(x) for x in periodo.split("-"))
    except ValueError:
        raise ValueError(f"Período inválido '{periodo}', se espera 'YYYY-MM'.")
    return any(d.year == y and d.month == mth for d in watchings)


def _cumple(movie: MovieScenes, tipo: str, valor: str) -> bool:
    """¿La PELÍCULA cumple el criterio? Los metadatos de película filtran
    películas; nunca son tags de escena (decisión #7)."""
    v = (valor or "").strip().lower()
    if tipo == "mes":
        return _en_periodo(movie.watchings, valor)
    if tipo == "inicial":
        titulo = movie.title.strip()
        return bool(titulo) and titulo[0].lower() == v
    if tipo == "decada":
        base = int(re.sub(r"\D", "", valor)[:4] or 0)
        decada = base - base % 10
        return decada <= movie.year <= decada + 9
    if tipo == "director":
        return v in movie.director.lower()
    if tipo == "genero":
        return any(v == g.lower() for g in movie.genres)
    if tipo == "keyword":
        return any(v == k.lower() for k in movie.keywords)
    if tipo == "idioma":
        return (movie.original_language or "").lower() == v
    if tipo == "tag":
        return any(valor in s.tags for s in movie.scenes)
    raise ValueError(f"Criterio desconocido '{tipo}'. Válidos: {', '.join(CRITERIOS)}")


def candidates(tipo: str, valor: str, min_rating: float = 0.0,
               solo_con_libres: bool = False) -> list[MovieCandidate]:
    """Películas que cumplen el criterio, con sus escenas anotadas con el
    estado de publicación. NO filtra escenas: informa (badge 'ya publicada').

    Con solo_con_libres=True descarta películas cuyas escenas están todas
    publicadas (útil para el paso 2 del asistente de MyCinema)."""
    resultado: list[MovieCandidate] = []
    for movie in load_all():
        if movie.rating < min_rating:
            continue
        if not movie.scenes or not _cumple(movie, tipo, valor):
            continue
        escenas = [SceneCandidate(s, escena_publicada(s.id)) for s in movie.scenes]
        cand = MovieCandidate(movie, escenas)
        if solo_con_libres and not cand.tiene_libres:
            continue
        resultado.append(cand)
    return resultado


# ------------------------------------------------------------------
# Constructores de manifiesto (para `cinereel build`)
# ------------------------------------------------------------------

def _clip_from(movie: MovieScenes, scene: Scene) -> ClipSpec:
    return ClipSpec(
        titulo=movie.title,
        director=movie.director,
        ano=str(movie.year),
        rating=movie.rating,
        archivo_origen=movie.file,
        inicio=scene.in_,
        fin=scene.out,
        scene_id=scene.id,
        es_intro=scene.intro_candidate,
        look_override=scene.look_override,
    )


def by_period(year: int, month: int, titulo: str, theme: str = "mensual") -> Manifest:
    """Reel mensual: una escena por película elegible en el período. Elegible
    = alguna fecha de `watchings` cae en ese mes (incluye revisionados)."""
    periodo = f"{year}-{month:02d}"
    clips: list[ClipSpec] = []
    for movie in load_all():
        if not movie.scenes or not _en_periodo(movie.watchings, periodo):
            continue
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
