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
from .graph import LetterTiming, LookSpec, clip_filter
from .overlay import intro_overlay, scene_title_overlay, title_letter_overlays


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
                as_intro: bool = False, intro_lines: tuple[str, str] | None = None,
                show_title: bool = True, speed: float = 1.0,
                fade: float | None = None, mute: bool = False,
                idx: int = 0, title_letters: str | None = None,
                intro_accent_line1: bool = False) -> Path:
    """Renderiza un clip completo (o la intro) con la estética del tema.

    speed<1 ralentiza el video (la duración en pantalla = fuente/speed).
    show_title=False omite la placa de título (temas edit). mute=True
    descarta el audio diegético (cuando el reel lleva música externa).
    fade=0 desactiva los fundidos por clip (corte seco).
    title_letters: título letra por letra sobre este clip (edits), teñido
    K-Means; aparece escalonado y se desvanece antes del final."""
    safe = "".join(c for c in clip.titulo if c.isalnum() or c in " _-").rstrip().replace(" ", "_")
    tag = "intro" if as_intro else f"clip_{idx:02d}_{safe}"

    if as_intro:
        from ..narrative import intro_window
        inicio, fin = intro_window(clip)
    else:
        inicio, fin = clip.inicio, clip.fin
    src_duration = parse_ts(fin) - parse_ts(inicio)
    screen_duration = src_duration / speed

    raw = workdir / f"raw_{tag}.mp4"
    extract_raw(clip.archivo_origen.replace("\\", "/"), inicio, fin, raw)

    overlay_png = workdir / f"overlay_{tag}.png"
    has_overlay = as_intro or show_title
    title_secs = None
    if as_intro:
        # Acento K-Means del propio clip: tiñe la tipografía.
        accent = vibrant_color(str(raw))
        l1, l2 = intro_lines or ("películas que he visto", clip.titulo)
        intro_overlay(l1, l2, accent, str(overlay_png),
                      accent_line1=intro_accent_line1)
    elif show_title:
        # Placa breve de título+rating; el resto de la info va al caption.
        accent = vibrant_color(str(raw))
        scene_title_overlay(clip.titulo, float(clip.rating), accent, str(overlay_png))
        title_secs = float(config.load()["render"]["title_seconds"])

    # Título letra por letra (solo en clips sin placa ni intro).
    letters = None
    letter_pngs: list[str] = []
    if title_letters and not has_overlay:
        accent = vibrant_color(str(raw))
        letter_pngs = title_letter_overlays(title_letters, accent, workdir)
        n = len(letter_pngs)
        letters = LetterTiming(
            count=n,
            in_start=min(1.2, screen_duration * 0.12),
            in_step=min(0.4, max(0.15, screen_duration * 0.25 / max(n, 1))),
            in_dur=0.8,
            out_start=max(screen_duration * 0.6, screen_duration - 2.5),
            out_dur=1.2,
        )

    effective_look = LookSpec.none() if clip.look_override == "none" else look
    fade_val = config.load()["render"]["fade_seconds"] if fade is None else fade
    vf = clip_filter(screen_duration, effective_look, fade=fade_val,
                     overlay_seconds=title_secs, speed=speed, overlay=has_overlay,
                     letters=letters)

    cmd = [_ffmpeg(), "-y", "-i", str(raw)]
    if has_overlay:
        cmd += ["-loop", "1", "-i", str(overlay_png)]
    for png in letter_pngs:
        cmd += ["-loop", "1", "-i", png]
    cmd += ["-filter_complex", vf]
    if mute:
        cmd += ["-an"]
    else:
        cmd += ["-af", audio_mod.audio_chain(str(raw), screen_duration, fade_val or 0.01)]
    cmd += [*_encode_args(), "-t", f"{screen_duration:.3f}", str(dest := workdir / f"{tag}.mp4")]
    _run(cmd, f"render de {clip.titulo}")

    raw.unlink(missing_ok=True)
    overlay_png.unlink(missing_ok=True)
    for png in letter_pngs:
        Path(png).unlink(missing_ok=True)
    return dest


def concat(clips: list[Path], dest: Path, with_audio: bool = True) -> Path:
    """Concatenación con re-render (filter concat), como el original.
    with_audio=False concatena solo video (reels con música externa)."""
    inputs: list[str] = []
    labels = ""
    for i, c in enumerate(clips):
        inputs.extend(["-i", str(c)])
        labels += f"[{i}:v:0][{i}:a:0]" if with_audio else f"[{i}:v:0]"
    a = 1 if with_audio else 0
    fc = f"{labels}concat=n={len(clips)}:v=1:a={a}[outv]" + ("[outa]" if with_audio else "")
    maps = ["-map", "[outv]"] + (["-map", "[outa]"] if with_audio else [])
    _run([
        _ffmpeg(), "-y", *inputs,
        "-filter_complex", fc, *maps,
        *_encode_args(),
        str(dest),
    ], "concatenación final")
    return dest


def render_end_card(text: str, seconds: float, workdir: Path) -> Path:
    """Placa mínima tipo créditos sobre negro (final opcional de los edits)."""
    from .geometry import layout
    from .overlay import intro_overlay

    lay = layout()
    overlay_png = workdir / "end_card.png"
    intro_overlay("", text, (225, 225, 225), str(overlay_png))

    dest = workdir / "end_card.mp4"
    _run([
        _ffmpeg(), "-y",
        "-f", "lavfi", "-i",
        f"color=c=black:s={lay.canvas_w}x{lay.canvas_h}:r={lay.fps}:d={seconds:.3f}",
        "-loop", "1", "-i", str(overlay_png),
        "-filter_complex", "[0:v][1:v]overlay=0:0,setsar=1,format=yuv420p",
        *_encode_args(),
        "-t", f"{seconds:.3f}",
        str(dest),
    ], "placa final")
    overlay_png.unlink(missing_ok=True)
    return dest


def master_music(reel: Path, music: Path, total: float, fade_in: float,
                 fade_out: float, dest: Path, diegetic: bool = False) -> Path:
    """Máster final de los edits: fundidos globales de video (desde negro /
    a negro) sincronizados con los fades ya impresos en la pista musical.
    diegetic=True mezcla el audio del reel con la música (keep_diegetic)."""
    fo_st = max(total - fade_out, 0)
    fc = (f"[0:v]fade=t=in:st=0:d={fade_in},"
          f"fade=t=out:st={fo_st:.3f}:d={fade_out}[v]")
    maps = ["-map", "[v]"]
    if diegetic:
        fc += f";[0:a][1:a]amix=inputs=2:duration=first:normalize=0[a]"
        maps += ["-map", "[a]"]
    else:
        maps += ["-map", "1:a"]
    _run([
        _ffmpeg(), "-y", "-i", str(reel), "-i", str(music),
        "-filter_complex", fc, *maps,
        *_encode_args(),
        "-t", f"{total:.3f}",
        str(dest),
    ], "máster con música")
    return dest
