"""Tema mensual: el look Letterboxd original, grano fino solo en el clip."""
from ..render.graph import LookSpec
from .base import Theme, register

register(Theme(
    name="mensual",
    look=LookSpec(contrast=1.05, saturation=1.05, grain=5, unsharp=0.3),
    intro_line1="películas que he visto",
    hashtags=["#cine", "#peliculas", "#filmtok", "#cinephile",
              "#peliculasrecomendadas", "#movienight"],
))
