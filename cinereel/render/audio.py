"""Audio: normalización de loudness en dos pasadas (EBU R128) y pista
musical externa de los edits (slowed clásico).

Todos los clips salen al mismo volumen percibido (-14 LUFS, estándar
de redes sociales), sin importar la mezcla de la película original.
Única autoridad de audio: graph.py solo conecta streams.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .. import config
from ..models import MusicSpec


def _measure(input_path: str, target: dict) -> dict | None:
    """Primera pasada: mide el loudness real del clip."""
    ffmpeg = config.load()["paths"]["ffmpeg"]
    ln = f"loudnorm=I={target['lufs']}:TP={target['true_peak']}:LRA={target['lra']}:print_format=json"
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", input_path, "-af", ln, "-f", "null", "-"],
        capture_output=True, text=True,
    )
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def loudnorm_filter(input_path: str) -> str:
    """Devuelve el filtro loudnorm calibrado (2a pasada) para el clip.
    Si la medición falla (p. ej. clip sin audio), cae a una pasada simple."""
    a = config.load()["audio"]
    target = {"lufs": a["lufs"], "true_peak": a["true_peak"], "lra": a["lra"]}
    m = _measure(input_path, target)
    base = f"loudnorm=I={target['lufs']}:TP={target['true_peak']}:LRA={target['lra']}"
    if not m:
        return base
    return (
        f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
        f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
        f":offset={m.get('target_offset', 0)}:linear=true"
    )


def audio_chain(input_path: str, duration: float, fade: float) -> str:
    """Cadena de audio completa del clip: loudnorm + estéreo + fades."""
    fade_out = max(duration - fade, 0)
    return (
        "asetpts=PTS-STARTPTS,"
        f"{loudnorm_filter(input_path)},"
        "aformat=channel_layouts=stereo,aresample=48000,"
        f"afade=t=in:st=0:d={fade},afade=t=out:st={fade_out}:d={fade}"
    )


# ------------------------------------------------------------------
# Música externa de los edits (tema trance y futuros)
# ------------------------------------------------------------------

def slowed_chain(speed: float) -> str:
    """Slowed clásico: velocidad Y pitch caen juntos. Se implementa con
    asetrate (reinterpreta el sample rate) + aresample de vuelta a 48k.
    NUNCA atempo: atempo conserva el pitch y mata el efecto."""
    return (
        "aresample=48000,"
        f"asetrate={int(48000 * speed)},"
        "aresample=48000,aformat=channel_layouts=stereo"
    )


def music_track(music: MusicSpec, total_seconds: float, workdir: Path) -> Path:
    """Pista maestra del reel: recorte desde start -> slowed -> loudnorm
    2 pasadas (sobre el audio YA ralentizado) -> fades globales.
    Devuelve un wav listo para el máster final."""
    ffmpeg = config.load()["paths"]["ffmpeg"]

    # Material fuente necesario: total * speed (+1s de colchón para el trim).
    src_seconds = total_seconds * music.speed + 1.0
    slowed = workdir / "musica_slowed.wav"
    proc = subprocess.run(
        [ffmpeg, "-y", "-ss", music.start, "-t", f"{src_seconds:.3f}",
         "-i", music.file, "-af", slowed_chain(music.speed), str(slowed)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or not slowed.exists():
        raise RuntimeError(
            f"No se pudo preparar la música ({music.file}):\n"
            f"{proc.stderr.decode('utf-8', 'replace')[-800:]}")

    fade_out_st = max(total_seconds - music.fade_out, 0)
    master = workdir / "musica_master.wav"
    chain = (
        f"atrim=0:{total_seconds:.3f},"
        f"{loudnorm_filter(str(slowed))},"
        "aformat=channel_layouts=stereo,aresample=48000,"
        f"afade=t=in:st=0:d={music.fade_in},"
        f"afade=t=out:st={fade_out_st:.3f}:d={music.fade_out}"
    )
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", str(slowed), "-af", chain, str(master)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or not master.exists():
        raise RuntimeError(
            f"Falló la masterización de la música:\n"
            f"{proc.stderr.decode('utf-8', 'replace')[-800:]}")
    return master
