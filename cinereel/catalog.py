"""Lectura y validación del banco de escenas compartido con MyCinema."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from . import config
from .models import MovieScenes, TagVocabulary


def scene_bank_dir() -> Path:
    return config.resolve(config.load()["paths"]["scene_bank"])


def load_tags() -> TagVocabulary:
    """Vocabulario canónico (tags.json). Acepta v2 agrupado y v1 plano;
    si el archivo no existe, vocabulario vacío."""
    path = scene_bank_dir() / "tags.json"
    if not path.exists():
        return TagVocabulary()
    with open(path, encoding="utf-8") as f:
        return TagVocabulary.model_validate(json.load(f))


def load_all(strict: bool = False) -> list[MovieScenes]:
    """Carga todas las películas del banco. Con strict=False, los archivos
    inválidos se reportan y se saltan (MyCinema pudo escribir a medias)."""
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
    return movies


def rebuild_index(movies: list[MovieScenes] | None = None) -> Path:
    """Regenera movies.json (índice rápido). MyCinema hace lo mismo en C#."""
    movies = movies if movies is not None else load_all()
    index = [
        {
            "tmdb_id": m.tmdb_id,
            "title": m.title,
            "year": m.year,
            "director": m.director,
            "rating": m.rating,
            "watched_at": m.watched_at.isoformat() if m.watched_at else None,
            "scene_count": len(m.scenes),
            "file": m.file,
        }
        for m in movies
    ]
    out = scene_bank_dir() / "movies.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"schema_version": 1, "movies": index}, f, ensure_ascii=False, indent=2)
    return out
