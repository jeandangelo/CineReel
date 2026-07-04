"""Motor de render: extracción, composición y codificación de clips.

Perfil de exportación pensado para sobrevivir la recompresión de
Instagram: CRF constante (calidad pareja) en vez de bitrate fijo,
preset slow, BT.709 etiquetado, yuv420p.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .. import config
from ..models import ClipSpec, parse_ts
from . import audio as audio_mod
from .color import vibrant_color
from .graph import LookSpec, clip_filter
from .overlay import intro_overlay, scene_title_overlay


def _ffmpeg() -> str:
    return config.load()["paths"]["ffmpeg"]


def _run(cmd: list[str], what: str) -> None:
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg falló en {what}:\n{proc.stderr.decode('utf-8', 'replace')[-2000:]}")


def _encode_args() -> list[str]:
    r = config.load()["render"]
    return [
        "-colorspace", "bt709", "-color_trc", "bt709", "-color_primaries", "bt709",
        "-c:v", "libx264", "-preset", r["preset"], "-crf", str(r["crf"]),
        "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", r["audio_bitrate"], "-ar", "48000",
    ]


def extract_raw(source: str, inicio: str, fin: str, dest: Path) -> Path:
    """Extracción maestra local (video copy + audio AAC), como el original."""
    duration = parse_ts(fin) - parse_ts(inicio)
    _run([
        _ffmpeg(), "-y", "-ss", inicio, "-t", f"{duration:.3f}", "-i", source,
        "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "copy", "-c:a", "aac", "-sn",
        str(dest),
    ], f"extracción de {Path(source).name}")
    return dest


def render_clip(clip: ClipSpec, look: LookSpec, workdir: Path,
                as_intro: bool = False, intro_lines: tuple[str, str] | None = None) -> Path:
    """Renderiza un clip completo (o la intro) con la estética del tema."""
    safe = "".join(c for c in clip.titulo if c.isalnum() or c in " _-").rstrip().replace(" ", "_")
    tag = "intro" if as_intro else f"clip_{safe}"

    if as_intro:
        from ..narrative import intro_window
        inicio, fin = intro_window(clip)
    else:
        inicio, fin = clip.inicio, clip.fin
    duration = parse_ts(fin) - parse_ts(inicio)

    raw = workdir / f"raw_{tag}.mp4"
    extract_raw(clip.archivo_origen.replace("\\", "/"), inicio, fin, raw)

    # Acento K-Means del propio clip: tiñe la tipografía de intro y escena.
    accent = vibrant_color(str(raw))

    overlay_png = workdir / f"overlay_{tag}.png"
    if as_intro:
        l1, l2 = intro_lines or ("películas que he visto", clip.titulo)
        intro_overlay(l1, l2, accent, str(overlay_png))
        title_secs = None  # la tipografía de la intro dura todo el clip
    else:
        # Placa breve de título+rating; el resto de la info va al caption.
        scene_title_overlay(clip.titulo, float(clip.rating), accent, str(overlay_png))
        title_secs = float(config.load()["render"]["title_seconds"])

    effective_look = LookSpec.none() if clip.look_override == "none" else look
    vf = clip_filter(duration, effective_look, overlay_seconds=title_secs)
    fade = config.load()["render"]["fade_seconds"]
    af = audio_mod.audio_chain(str(raw), duration, fade)

    dest = workdir / f"{tag}.mp4"
    _run([
        _ffmpeg(), "-y", "-i", str(raw), "-loop", "1", "-i", str(overlay_png),
        "-filter_complex", vf, "-af", af,
        *_encode_args(),
        "-t", f"{duration:.3f}",
        str(dest),
    ], f"render de {clip.titulo}")

    raw.unlink(missing_ok=True)
    overlay_png.unlink(missing_ok=True)
    return dest


def concat(clips: list[Path], dest: Path) -> Path:
    """Concatenación con re-render (filter concat), como el original."""
    inputs: list[str] = []
    labels = ""
    for i, c in enumerate(clips):
        inputs.extend(["-i", str(c)])
        labels += f"[{i}:v:0][{i}:a:0]"
    fc = f"{labels}concat=n={len(clips)}:v=1:a=1[outv][outa]"
    _run([
        _ffmpeg(), "-y", *inputs,
        "-filter_complex", fc, "-map", "[outv]", "-map", "[outa]",
        *_encode_args(),
        str(dest),
    ], "concatenación final")
    return dest
