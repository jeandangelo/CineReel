"""Tema violentas: frío, desaturado, grano marcado. LUT opcional en assets/luts."""
from ..render.graph import LookSpec
from .base import Theme, register

register(Theme(
    name="violentas",
    look=LookSpec(contrast=1.10, saturation=0.85, grain=8, unsharp=0.3,
                  lut="assets/luts/cold.cube"),
    intro_line1="escenas que duelen",
    hashtags=["#cine", "#thriller", "#cineviolento", "#filmscene", "#cinephile"],
))
