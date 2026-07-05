"""Tema mensual: look NATURAL (decisión jul-2026 tras el prototipo final).

La fotografía original no se toca: los +5% de contraste/saturación
amarilleaban Ichi, el grano+unsharp emborronaba las escenas oscuras e
Instagram recomprime mejor un master limpio. Los temas estilizados
(violentas, halloween) conservan su look; look_override sigue vivo."""
from ..render.graph import LookSpec
from .base import Theme, register

register(Theme(
    name="mensual",
    look=LookSpec.none(),
    intro_line1="películas que he visto",
    hashtags=["#cine", "#peliculas", "#filmtok", "#cinephile",
              "#peliculasrecomendadas", "#movienight"],
))
