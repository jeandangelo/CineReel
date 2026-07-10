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
from ..models import MusicSpec, parse_ts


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


def _preparar_segmento(cmd_in: list[str], af: str, dest: Path, que: str) -> Path:
    ffmpeg = config.load()["paths"]["ffmpeg"]
    proc = subprocess.run(
        [ffmpeg, "-y", *cmd_in, "-vn", "-af", af, str(dest)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or not dest.exists():
        raise RuntimeError(
            f"Falló la preparación de {que}:\n"
            f"{proc.stderr.decode('utf-8', 'replace')[-800:]}")
    return dest


def music_track(music: MusicSpec, total_seconds: float, workdir: Path,
                prefijo: tuple[str, str, str, float] | None = None) -> Path:
    """Pista maestra del reel: recorte desde start -> slowed -> loudnorm
    2 pasadas (sobre el audio YA ralentizado) -> fades globales.

    prefijo=(archivo, inicio, fin, speed): la primera escena conserva su
    audio original (ralentizado y normalizado, con el mismo fade-in del
    reel). Su audio se prolonga music.crossfade segundos dentro de la
    escena siguiente — sostiene un tramo y se desvanece — mientras la
    música entra solapada. Devuelve un wav."""
    dur_prefijo = 0.0
    seg_prefijo: Path | None = None
    if prefijo is not None:
        archivo, ini, fin, speed = prefijo
        dur_prefijo = (parse_ts(fin) - parse_ts(ini)) / speed

        # Cola del crossfade: ~40% sostenida a nivel pleno, ~60% de fade.
        cola = music.crossfade
        sostener, desvanecer = cola * 0.4, cola * 0.6
        dur_con_cola = dur_prefijo + cola
        fuente = dur_con_cola * speed  # el material extra sale de la película

        crudo = _preparar_segmento(
            ["-ss", ini, "-t", f"{fuente:.3f}", "-i", archivo],
            slowed_chain(speed), workdir / "prefijo_slowed.wav",
            "el audio original de la primera escena")

        fade_out_pre = (f"afade=t=out:st={dur_prefijo + sostener:.3f}:d={max(desvanecer, 0.1):.3f}"
                        if cola > 0 else
                        f"afade=t=out:st={max(dur_prefijo - 0.8, 0):.3f}:d=0.8")
        seg_prefijo = _preparar_segmento(
            ["-i", str(crudo)],
            (f"atrim=0:{dur_con_cola:.3f},"
             f"{loudnorm_filter(str(crudo))},"
             "aformat=channel_layouts=stereo,aresample=48000,"
             f"afade=t=in:st=0:d={min(music.fade_in, dur_prefijo / 2):.3f},"
             f"{fade_out_pre}"),
            workdir / "prefijo_master.wav",
            "el audio original de la primera escena")

    dur_musica = total_seconds - dur_prefijo
    src_seconds = dur_musica * music.speed + 1.0  # +1s de colchón para el trim
    slowed = _preparar_segmento(
        ["-ss", music.start, "-t", f"{src_seconds:.3f}", "-i", music.file],
        slowed_chain(music.speed), workdir / "musica_slowed.wav", "la música")

    fade_out_st = max(dur_musica - music.fade_out, 0)
    fade_in = music.fade_in if prefijo is None else min(music.fade_in, 1.5)
    tramo_musica = _preparar_segmento(
        ["-i", str(slowed)],
        (f"atrim=0:{dur_musica:.3f},"
         f"{loudnorm_filter(str(slowed))},"
         "aformat=channel_layouts=stereo,aresample=48000,"
         f"afade=t=in:st=0:d={fade_in},"
         f"afade=t=out:st={fade_out_st:.3f}:d={music.fade_out}"),
        workdir / "musica_master.wav", "la música")

    if seg_prefijo is None:
        return tramo_musica

    # Mezcla con solape: la música entra (con su fade-in) exactamente donde
    # termina la escena 1, mientras la cola del audio original aún suena.
    ffmpeg = config.load()["paths"]["ffmpeg"]
    delay_ms = int(dur_prefijo * 1000)
    master = workdir / "pista_reel.wav"
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", str(seg_prefijo), "-i", str(tramo_musica),
         "-filter_complex",
         (f"[1:a]adelay={delay_ms}|{delay_ms}[mus];"
          f"[0:a][mus]amix=inputs=2:duration=longest:normalize=0,"
          f"atrim=0:{total_seconds:.3f}[a]"),
         "-map", "[a]", str(master)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or not master.exists():
        raise RuntimeError(
            f"Falló el ensamblado de la pista del reel:\n"
            f"{proc.stderr.decode('utf-8', 'replace')[-800:]}")
    return master
