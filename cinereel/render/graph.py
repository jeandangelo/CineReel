"""Constructor ÚNICO del grafo de filtros FFmpeg.

Antes este grafo vivía copiado en extractor.py e intro_generator.py.
Ahora hay una sola función; cambiar el look del proyecto es tocar esto.

Cambios clave respecto al original:
- Composición única (decisión jul-2026, ref. @cinephile.sphere): todo
  clip — intro incluida — conserva su aspecto natural, escala a la caja
  3:4 del grid sin recortar la composición y se centra sobre negro puro.
  Las barras son lienzo negro real, no un marco visible. La intro se
  distingue solo por su overlay tipográfico sobre la imagen.
- Look (eq/grano/unsharp/LUT) parametrizado por el Theme y anulable
  por escena con look_override="none".
- Grano solo sobre la imagen del clip (se aplica antes del pad): no
  gastamos el bitrate de Instagram en ruido sobre las barras.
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


def _look_chain(look: LookSpec) -> list[str]:
    chain: list[str] = []
    if look.contrast != 1.0 or look.saturation != 1.0 or look.gamma != 1.0:
        chain.append(f"eq=contrast={look.contrast}:saturation={look.saturation}:gamma={look.gamma}")
    if look.lut:
        lut_path = config.resolve(look.lut)
        if Path(lut_path).exists():
            chain.append(f"lut3d='{lut_path.as_posix()}'")
    if look.unsharp > 0:
        chain.append(f"unsharp=3:3:{look.unsharp}")
    if look.grain > 0:
        chain.append(f"noise=alls={look.grain}:allf=t+u")
    chain.extend(look.extra_fg)
    return chain


def clip_filter(duration: float, look: LookSpec, fade: float | None = None,
                overlay_seconds: float | None = None) -> str:
    """Aspecto natural centrado sobre negro puro (intro y escenas).
    El look va antes del pad para que grano/eq no toquen las barras.

    overlay_seconds=None deja el overlay [1:v] visible todo el clip (intro);
    con un valor, la placa de título se desvanece (fade alfa) tras esos
    segundos y la escena queda limpia."""
    lay = layout()
    cfg = config.load()
    fade = cfg["render"]["fade_seconds"] if fade is None else fade
    fade_out = max(duration - fade, 0)

    box_w, box_h = lay.scene_box
    fg_chain = [
        f"scale={box_w}:{box_h}:force_original_aspect_ratio=decrease:flags=lanczos",
        *_look_chain(look),
        f"pad={lay.canvas_w}:{lay.canvas_h}:(ow-iw)/2:(oh-ih)/2:color=black",
    ]
    if overlay_seconds is None:
        title_part = f"[fg][1:v]overlay=0:0[with_text];"
    else:
        title_part = (
            f"[1:v]format=rgba,fade=t=out:st={overlay_seconds}:d=0.8:alpha=1[title];"
            f"[fg][title]overlay=0:0[with_text];"
        )
    return (
        f"[0:v]setpts=PTS-STARTPTS,fps=fps={lay.fps},{','.join(fg_chain)}[fg];"
        + title_part +
        f"[with_text]fade=t=in:st=0:d={fade},fade=t=out:st={fade_out}:d={fade},"
        f"setsar=1,format=yuv420p"
    )
