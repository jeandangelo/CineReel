"""Tema monólogos: limpio, casi sin intervención; la palabra manda."""
from ..render.graph import LookSpec
from .base import Theme, register

register(Theme(
    name="monologos",
    look=LookSpec(contrast=1.02, saturation=1.0, grain=0, unsharp=0.2),
    intro_line1="monólogos que me marcaron",
    hashtags=["#cine", "#monologo", "#actuacion", "#filmquotes", "#cinephile"],
))
