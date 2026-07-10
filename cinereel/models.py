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


def format_ts(seconds: float) -> str:
    """Segundos -> 'HH:MM:SS.mmm' (inverso de parse_ts)."""
    ms = round((seconds % 1) * 1000)
    s = int(seconds)
    if ms == 1000:  # redondeo que desborda al segundo siguiente
        ms, s = 0, s + 1
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}.{ms:03d}"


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
    # Edits con música: este clip conserva su audio original (ralentizado y
    # normalizado); la música entra al terminar. Hoy solo aplica al PRIMER
    # clip del cuerpo.
    audio_original: bool = False

    @property
    def duration(self) -> float:
        return parse_ts(self.fin) - parse_ts(self.inicio)


class MusicSpec(BaseModel):
    """Pista musical externa del reel (manifiesto interno; NO toca SCHEMA.md).

    mode="slowed" ralentiza velocidad Y pitch juntos (asetrate+aresample,
    nunca atempo). El loudnorm de 2 pasadas se aplica DESPUÉS de ralentizar.
    Con música presente, el audio diegético de las escenas se silencia salvo
    keep_diegetic=true."""
    file: str
    start: str = "00:00:00"
    speed: float = Field(default=1.0, gt=0, le=1.0)
    mode: Literal["slowed"] = "slowed"
    fade_in: float = Field(default=3.0, ge=0)
    fade_out: float = Field(default=4.0, ge=0)
    keep_diegetic: bool = False
    # Con audio_original en la primera escena: segundos que su audio se
    # prolonga dentro de la escena siguiente (mantiene un tramo y luego se
    # desvanece), solapándose con la entrada de la música. 0 = corte seco.
    crossfade: float = Field(default=2.5, ge=0)


class Manifest(BaseModel):
    schema_version: int = 1
    titulo: str  # p. ej. "Mayo", "Monólogos Vol. 1"
    theme: str = "mensual"
    peliculas: list[ClipSpec]
    # ---- Formato "edit" (tema trance y futuros) ----
    # Montaje métrico: duración EN PANTALLA de cada escena, uniforme.
    cut_seconds: Optional[float] = Field(default=None, gt=0)
    # Velocidad del video (0.5 = mitad de velocidad; setpts, sin interpolar).
    speed: float = Field(default=1.0, gt=0, le=1.0)
    music: Optional[MusicSpec] = None
    # Placa mínima tipo créditos al final ("SOMBRE — P. Grandrieux, 1998").
    end_card_text: Optional[str] = None
    end_card_seconds: float = Field(default=3.0, gt=0)
    # Semilla del barajado por bloques (trazabilidad: mismo seed = mismo orden).
    orden_seed: Optional[int] = None
    # Título animado sobre la PRIMERA escena: aparece letra por letra
    # (fade alfa escalonado, teñido K-Means) y se desvanece antes de que
    # la escena termine. None = sin título.
    title_letters: Optional[str] = None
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
