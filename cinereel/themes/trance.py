"""Tema trance: edits métricos sobre música slowed (nacido con Sombre).

Look oscuro fiel a Grandrieux pero defensivo ante la recompresión de
Instagram: negros ligeramente levantados (el banding vive en los
gradientes cercanos a negro) y grano denso que aquí es protagonista —
actúa como dithering, no como decoración. Ligera desaturación.
Sin intro narrativa ni placas de título: la imagen y el pulso mandan.
"""
from ..render.graph import LookSpec
from .base import Theme, register

register(Theme(
    name="trance",
    look=LookSpec(
        contrast=0.98, saturation=0.88, gamma=1.0,
        grain=14, unsharp=0.0,
        # Levanta el negro puro a ~3.5%: da aire a los gradientes oscuros
        # antes de que el códec de IG los aplaste en bandas.
        extra_fg=["curves=all='0/0.035 0.5/0.5 1/1'"],
    ),
    has_intro=False,
    title_card=False,
    caption_template="{titulo}\n\n{peliculas}\n\n{hashtags}",
    hashtags=["#cine", "#filmedit", "#edit", "#cinephile", "#arthouse"],
))
