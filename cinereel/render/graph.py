"""Constructor ÚNICO del grafo de filtros FFmpeg.

Antes este grafo vivía copiado en extractor.py e intro_generator.py.
Ahora hay una sola función; cambiar el look del proyecto es tocar esto.

Cambios clave respecto al original:
- Pantalla de cine FIJA (scale-to-fit + pad a screen_w x screen_h):
  toda película entra al mismo marco sin recortar la composición,
  y el feed queda geométricamente uniforme.
- Look (eq/grano/unsharp/LUT) parametrizado por el Theme y anulable
  por escena con look_override="none".
- Grano solo en el foreground: no gastamos el bitrate de Instagram
  en ruido sobre el fondo desenfocado.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from .geometry import layout


@dataclass
class LookSpec:
    """Decisión estética de un tema (o de un override por escena)."""
    contrast: float = 1.05
    saturation: float = 1.05
    gamma: float = 1.0
    grain: int = 0            # 0 = sin grano; 4-8 = fino; >10 = marcado
    unsharp: float = 0.3      # 0 desactiva
    lut: str | None = None    # ruta a .cube relativa al proyecto
    extra_fg: list[str] = field(default_factory=list)  # filtros libres

    @classmethod
    def none(cls) -> "LookSpec":
        return cls(contrast=1.0, saturation=1.0, gamma=1.0, grain=0, unsharp=0.0)


def clip_filter(duration: float, look: LookSpec, fade: float | None = None) -> str:
    lay = layout()
    cfg = config.load()
    fade = cfg["render"]["fade_seconds"] if fade is None else fade
    fade_out = max(duration - fade, 0)

    fg_chain = [
        f"scale={lay.screen_w}:{lay.screen_h}:force_original_aspect_ratio=decrease:flags=lanczos",
        f"pad={lay.screen_w}:{lay.screen_h}:(ow-iw)/2:(oh-ih)/2:color=black",
    ]
    if look.contrast != 1.0 or look.saturation != 1.0 or look.gamma != 1.0:
        fg_chain.append(f"eq=contrast={look.contrast}:saturation={look.saturation}:gamma={look.gamma}")
    if look.lut:
        lut_path = config.resolve(look.lut)
        if Path(lut_path).exists():
            fg_chain.append(f"lut3d='{lut_path.as_posix()}'")
    if look.unsharp > 0:
        fg_chain.append(f"unsharp=3:3:{look.unsharp}")
    if look.grain > 0:
        fg_chain.append(f"noise=alls={look.grain}:allf=t+u")
    fg_chain.extend(look.extra_fg)

    return (
        f"[0:v]setpts=PTS-STARTPTS,fps=fps={lay.fps},split=2[bg_src][fg_src];"
        f"[bg_src]scale=-2:{lay.canvas_h},crop={lay.canvas_w}:{lay.canvas_h},"
        f"boxblur=40:2,colorchannelmixer=rr=0.4:gg=0.4:bb=0.4[bg];"
        f"[fg_src]{','.join(fg_chain)}[fg];"
        f"[bg][fg]overlay=(W-w)/2:{lay.screen_top}[mixed];"
        f"[mixed][1:v]overlay=0:0[with_text];"
        f"[with_text]fade=t=in:st=0:d={fade},fade=t=out:st={fade_out}:d={fade},"
        f"setsar=1,format=yuv420p"
    )
