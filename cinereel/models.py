"""Contrato de datos de CineReel.

Estos modelos definen el lenguaje común entre MyCinema (que escribe el
banco de escenas en C#) y CineReel (que lo consume). Cualquier cambio
aquí debe reflejarse en SCHEMA.md y en los modelos C# de MyCinema.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

TIME_FMT = "%H:%M:%S"


def parse_ts(ts: str) -> float:
    """'HH:MM:SS' o 'HH:MM:SS.mmm' -> segundos (float)."""
    if "." in ts:
        base, ms = ts.split(".")
        extra = float(f"0.{ms}")
    else:
        base, extra = ts, 0.0
    t = datetime.strptime(base, TIME_FMT)
    return t.hour * 3600 + t.minute * 60 + t.second + extra


# ---------------------------------------------------------------
# Banco de escenas (lo que escribe MyCinema)
# ---------------------------------------------------------------

class Scene(BaseModel):
    id: str
    in_: str = Field(alias="in")
    out: str
    tags: list[str] = []
    mood: Optional[str] = None
    intensity: int = Field(default=3, ge=1, le=5)
    note: Optional[str] = None
    intro_candidate: bool = False
    look_override: Optional[Literal["none", "filmic", "cold", "warm"]] = None
    audio_peak: bool = False

    model_config = {"populate_by_name": True}

    @property
    def duration(self) -> float:
        return parse_ts(self.out) - parse_ts(self.in_)

    @field_validator("out")
    @classmethod
    def out_after_in(cls, v: str, info):
        if "in_" in info.data and parse_ts(v) <= parse_ts(info.data["in_"]):
            raise ValueError(f"out ({v}) debe ser posterior a in")
        return v


class MovieScenes(BaseModel):
    """Archivo scenes/<tmdb_id>.json"""
    schema_version: int = 1
    tmdb_id: int
    title: str
    director: str
    year: int
    file: str
    rating: float = Field(ge=0, le=5)
    watched_at: Optional[date] = None
    scenes: list[Scene] = []


class TagVocabulary(BaseModel):
    """Archivo tags.json — vocabulario canónico de tags.

    Desde schema_version 2 el vocabulario viene agrupado
    (funcion/contenido/estetica); se acepta también el v1 plano por
    compatibilidad. Al selector solo le importa el conjunto de tags
    válidos, no el grupo: usar `all_tags`.
    """
    schema_version: int = 2
    groups: dict[str, list[str]] = {}
    # Solo presente en archivos v1 (lista plana).
    tags: list[str] = []

    @property
    def all_tags(self) -> list[str]:
        """Vocabulario aplanado, sin duplicados, preservando el orden."""
        planos = [t for grupo in self.groups.values() for t in grupo] or self.tags
        return list(dict.fromkeys(planos))


# ---------------------------------------------------------------
# Manifiesto (lo que consume el motor de render)
# ---------------------------------------------------------------

class ClipSpec(BaseModel):
    """Un clip del reel. Compatible con las claves del manifiesto.json
    original (titulo/director/ano/...) para migración sin dolor."""
    titulo: str
    director: str
    ano: str
    rating: float
    archivo_origen: str
    inicio: str
    fin: str
    es_intro: bool = False
    intro_inicio: Optional[str] = None
    intro_fin: Optional[str] = None
    look_override: Optional[str] = None

    @property
    def duration(self) -> float:
        return parse_ts(self.fin) - parse_ts(self.inicio)


class Manifest(BaseModel):
    schema_version: int = 1
    titulo: str  # p. ej. "Mayo", "Monólogos Vol. 1"
    theme: str = "mensual"
    peliculas: list[ClipSpec]
    # Timestamp (dentro de la película de la intro) del frame para la
    # portada full-bleed. Sin él, se usa el punto medio de la intro.
    cover_ts: Optional[str] = None
    # Posición horizontal del recorte 9:16 de la portada: 0.0 = borde
    # izquierdo, 0.5 = centro, 1.0 = derecho. Sin él, se detecta el
    # rostro del sujeto (OpenCV) y se centra ahí; si no hay rostro, centro.
    cover_align: Optional[float] = Field(default=None, ge=0.0, le=1.0)

    @classmethod
    def from_legacy(cls, data: dict) -> "Manifest":
        """Convierte el manifiesto.json del proyecto 'ig' original."""
        return cls(
            titulo=data.get("mes", data.get("titulo", "Reel")),
            theme=data.get("theme", "mensual"),
            peliculas=[ClipSpec(**p) for p in data["peliculas"]],
            cover_ts=data.get("cover_ts"),
            cover_align=data.get("cover_align"),
        )
