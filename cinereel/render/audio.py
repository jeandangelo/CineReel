"""Audio: normalización de loudness en dos pasadas (EBU R128).

Todos los clips salen al mismo volumen percibido (-14 LUFS, estándar
de redes sociales), sin importar la mezcla de la película original.
"""
from __future__ import annotations

import json
import re
import subprocess

from .. import config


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
