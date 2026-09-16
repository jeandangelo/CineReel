"""Mensual v2 (sep-2026): misma fotografía natural que `mensual`, otra voz.

Cambia respecto de v1:
- La intro dice "algunas películas que vi en / <MES>" en vez de
  "películas que he visto / <MES>": menos inventario, más selección.
- La línea chica también se tiñe con el acento K-Means del clip, así toda
  la tipografía del reel (intro, título de escena y estrellas) sale del
  mismo color y se lee sobre cualquier fotografía.

`mensual` queda intacto a propósito: las versiones del formato conviven
para poder compararlas en el feed.
"""
from ..render.graph import LookSpec
from .base import Theme, register

register(Theme(
    name="mensual_v2",
    look=LookSpec.none(),
    intro_line1="algunas películas que vi en",
    intro_accent_line1=True,
    hashtags=["#cine", "#peliculas", "#filmtok", "#cinephile",
              "#peliculasrecomendadas", "#movienight"],
))
