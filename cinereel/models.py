"""Contrato de datos de CineReel.

Estos modelos definen el lenguaje común entre MyCinema (que escribe el
banco de escenas en C#) y CineReel (que lo consume). Cualquier cambio
aquí debe reflejarse en SCHEMA.md y en los modelos C# de MyCinema.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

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
    # A2 (v2): quién marcó la escena. Una escena v1 sin el campo es "manual"
    # (default). "auto" la propuso un detector (Bloque E), para medir después
    # cuántas sugerencias automáticas se terminan descartando.
    source: Literal["manual", "auto"] = "manual"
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
    schema_version: int = 2
    tmdb_id: int
    title: str
    director: str
    year: int
    file: str
    rating: float = Field(ge=0, le=5)
    # A5 (v2): metadatos de TMDB a nivel PELÍCULA (nunca de escena). Sirven
    # como filtro de películas para criterios derivados (género/keyword/idioma),
    # no se traducen a tags de escena.
    genres: list[str] = []
    keywords: list[str] = []
    original_language: Optional[str] = None
    # A1 (v2): lista de fechas de visualización (una película puede verse
    # varias veces). Un revisionado de julio la hace elegible al reel de julio.
    watchings: list[date] = []
    scenes: list[Scene] = []

    @model_validator(mode="before")
    @classmethod
    def _compat_v1(cls, data):
        """Lectura retrocompatible: un archivo v1 con `watched_at` (string) se
        mapea a `watchings` de un elemento. `watched_at` se descarta al leer;
        al reescribir siempre se emite v2 con `watchings`."""
        if isinstance(data, dict) and "watchings" not in data:
            wa = data.get("watched_at")
            data = {**data, "watchings": [wa] if wa else []}
        return data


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
    # scene_id del banco, si el clip nació de una escena. Permite que
    # `manifest.orden` (lista de scene_id) mande sobre el orden del cuerpo (B8).
    scene_id: Optional[str] = None
    es_intro: bool = False
    intro_inicio: Optional[str] = None
    intro_fin: Optional[str] = None
    look_override: Optional[str] = None
    # Edits con música: este clip conserva su audio original (ralentizado y
    # normalizado); la música entra al terminar. Hoy solo aplica al PRIMER
    # clip del cuerpo.
    audio_original: bool = False
    # Velocidad propia de este clip (pisa la `speed` del manifiesto). Sirve
    # para los reels "de más a menos": los últimos planos van más lentos.
    speed: Optional[float] = Field(default=None, gt=0, le=1.0)

    @property
    def duration(self) -> float:
        return parse_ts(self.fin) - parse_ts(self.inicio)

    def velocidad(self, del_manifiesto: float) -> float:
        """Velocidad efectiva: la del clip si la trae, si no la del reel."""
        return self.speed if self.speed is not None else del_manifiesto

    def en_pantalla(self, del_manifiesto: float) -> float:
        """Duración EN PANTALLA del clip (fuente / velocidad)."""
        return self.duration / self.velocidad(del_manifiesto)


class VozFinal(BaseModel):
    """Cierre con voz sola: desde `desde` (tiempo DENTRO de la canción) los
    instrumentos se van y queda solo la voz, frenada a `speed`.

    `file` es la pista de voz aislada de la MISMA canción (p. ej. la que deja
    Demucs: `htdemucs/<cancion>/vocals.wav`), con la misma línea de tiempo que
    la original. La separación se hace aparte, una vez, fuera del paquete.

    Con `instrumental` (el `no_vocals.wav` de Demucs) el cierre es difuminado:
    la canción se rearma con las dos pistas, los instrumentos se apagan en
    `fundido` segundos y TODO se va frenando en `rampa` segundos, como un
    disco que pierde vueltas (tono y velocidad juntos, igual que el slowed).
    Sin `instrumental`, se hace un fundido cruzado entre la mezcla y la voz
    ya frenada (cambio más marcado)."""
    file: str
    desde: str
    speed: float = Field(default=0.78, gt=0, le=1.0)
    instrumental: Optional[str] = None
    # Segundos en que se apagan los instrumentos (o del fundido cruzado).
    fundido: float = Field(default=4.0, ge=0)
    # Segundos en que la velocidad baja de la de la canción a `speed`.
    rampa: float = Field(default=3.0, ge=0)
    # Ajuste de volumen de la voz sola respecto de la mezcla.
    ganancia_db: float = Field(default=0.0, le=6)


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
    # Cierre con voz sola frenada (ver VozFinal). None = la canción entera.
    voz_final: Optional[VozFinal] = None


class Criterio(BaseModel):
    """A4: qué filtro generó las candidatas (trazabilidad). El criterio de
    selección y el `theme` visual son decisiones independientes."""
    tipo: str  # mes | inicial | decada | director | genero | keyword | idioma | tag
    valor: Optional[str] = None


class Portada(BaseModel):
    """A4: frame del grid, decisión editorial (antes el exporter tomaba el
    segundo 2 a ciegas)."""
    tmdb_id: Optional[int] = None
    timestamp: Optional[str] = None  # HH:MM:SS[.mmm] dentro de la película


class PublishedEntry(BaseModel):
    """A3: una escena ya publicada. La llave es scene_id; tmdb_id es derivado."""
    scene_id: str
    tmdb_id: Optional[int] = None
    reel: str
    published_at: Optional[date] = None


class PublishedLog(BaseModel):
    """Archivo published.json (raíz del scene_bank)."""
    schema_version: int = 1
    published: list[PublishedEntry] = []


class Manifest(BaseModel):
    # Los manifiestos internos/legacy no declaran versión (default 1); los del
    # contrato (que escribe MyCinema, A4) traen schema_version 2 + criterio.
    schema_version: int = 1
    titulo: str  # p. ej. "Mayo", "Monólogos Vol. 1"
    theme: str = "mensual"
    peliculas: list[ClipSpec]
    # ---- Contrato v2 (A4): el manifiesto lo escribe MyCinema ----
    # Qué filtro generó las candidatas (independiente del theme visual).
    criterio: Optional[Criterio] = None
    # Frame del grid como decisión editorial (ver también cover_ts/cover_align).
    portada: Optional[Portada] = None
    # Orden explícito por scene_id; None = regla del tema (mensual = rating asc).
    orden: Optional[list[str]] = None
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
