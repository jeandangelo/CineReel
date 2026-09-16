"""Lectura y validación del banco de escenas compartido con MyCinema."""
from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import ValidationError

from . import config
from .models import MovieScenes, PublishedEntry, PublishedLog, TagVocabulary


def scene_bank_dir() -> Path:
    return config.resolve(config.load()["paths"]["scene_bank"])


def _write_atomic(path: Path, data: dict) -> None:
    """Escritura atómica (*.tmp + replace), como exige el contrato: nadie
    debe leer un archivo a medias."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_tags() -> TagVocabulary:
    """Vocabulario canónico (tags.json). Acepta v2 agrupado y v1 plano;
    si el archivo no existe, vocabulario vacío."""
    path = scene_bank_dir() / "tags.json"
    if not path.exists():
        return TagVocabulary()
    with open(path, encoding="utf-8") as f:
        return TagVocabulary.model_validate(json.load(f))


def tags_desconocidos(movies: list[MovieScenes]) -> dict[str, list[str]]:
    """B2/A6: tags usados en las escenas que NO están en el vocabulario
    canónico. Vocabulario CERRADO: ninguna herramienta inventa tags, así que
    un tag fuera de `tags.json` es señal de dato viejo o error de captura.
    Devuelve {tag_desconocido: [scene_id, ...]}."""
    validos = set(load_tags().all_tags)
    if not validos:
        return {}
    fuera: dict[str, list[str]] = {}
    for mv in movies:
        for s in mv.scenes:
            for t in s.tags:
                if t not in validos:
                    fuera.setdefault(t, []).append(s.id)
    return fuera


def load_all(strict: bool = False, validar_tags: bool = True) -> list[MovieScenes]:
    """Carga todas las películas del banco. Con strict=False, los archivos
    inválidos se reportan y se saltan (MyCinema pudo escribir a medias).

    Con validar_tags=True avisa (no falla) de tags fuera del vocabulario."""
    scenes_dir = scene_bank_dir() / "scenes"
    movies: list[MovieScenes] = []
    if not scenes_dir.exists():
        return movies
    for path in sorted(scenes_dir.glob("*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                movies.append(MovieScenes.model_validate(json.load(f)))
        except (ValidationError, json.JSONDecodeError) as e:
            if strict:
                raise
            print(f"[catalog] AVISO: {path.name} inválido, se ignora: {e}")

    if validar_tags:
        fuera = tags_desconocidos(movies)
        if fuera:
            detalle = ", ".join(f"{t} ({len(ids)})" for t, ids in sorted(fuera.items()))
            print(f"[catalog] AVISO: tags fuera del vocabulario (tags.json): {detalle}")

    return movies


# ---------------------------------------------------------------
# published.json (A3): escenas ya publicadas. Llave = scene_id.
# ---------------------------------------------------------------

def published_path() -> Path:
    return scene_bank_dir() / "published.json"


def load_published() -> PublishedLog:
    """Registro de escenas publicadas; vacío si el archivo no existe."""
    path = published_path()
    if not path.exists():
        return PublishedLog()
    with open(path, encoding="utf-8") as f:
        return PublishedLog.model_validate(json.load(f))


def save_published(log: PublishedLog) -> Path:
    path = published_path()
    _write_atomic(path, log.model_dump(mode="json", exclude_none=True))
    return path


def escena_publicada(scene_id: str) -> list[str]:
    """Slugs de los reels donde ya se publicó una escena (vacío si nunca).
    La unidad de 'no repetir' es la ESCENA, no la película."""
    return [e.reel for e in load_published().published if e.scene_id == scene_id]


def registrar_publicadas(entries: list[PublishedEntry]) -> Path:
    """Agrega escenas al published.json, sin duplicar (scene_id, reel)."""
    log = load_published()
    ya = {(e.scene_id, e.reel) for e in log.published}
    for e in entries:
        if (e.scene_id, e.reel) not in ya:
            log.published.append(e)
            ya.add((e.scene_id, e.reel))
    return save_published(log)


def rebuild_index(movies: list[MovieScenes] | None = None) -> Path:
    """Regenera movies.json (índice rápido, schema_version 2). MyCinema hace
    lo mismo en C#. Los metadatos de película (genres/keywords/idioma/
    watchings) se copian desde scenes/<tmdb_id>.json, su fuente de verdad."""
    movies = movies if movies is not None else load_all(validar_tags=False)
    index = [
        {
            "tmdb_id": m.tmdb_id,
            "title": m.title,
            "year": m.year,
            "director": m.director,
            "rating": m.rating,
            "genres": m.genres,
            "keywords": m.keywords,
            "original_language": m.original_language,
            "watchings": [d.isoformat() for d in m.watchings],
            "scene_count": len(m.scenes),
            "file": m.file,
        }
        for m in movies
    ]
    out = scene_bank_dir() / "movies.json"
    _write_atomic(out, {"schema_version": 2, "movies": index})
    return out
