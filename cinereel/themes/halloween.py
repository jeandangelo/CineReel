"""Tema Halloween: cálido-ámbar sobre sombras, grano medio."""
from ..render.graph import LookSpec
from .base import Theme, register

register(Theme(
    name="halloween",
    look=LookSpec(contrast=1.12, saturation=0.95, gamma=0.97, grain=7,
                  unsharp=0.3, lut="assets/luts/amber.cube"),
    intro_line1="para ver en octubre",
    hashtags=["#halloween", "#terror", "#horrormovies", "#cinedeterror", "#cine"],
))
