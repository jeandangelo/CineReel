"""Geometría del reel: lienzo, pantalla de cine fija y safe zones.

Este módulo es la ÚNICA autoridad sobre dónde vive cada cosa.
El grafo de FFmpeg y el motor de overlays leen de aquí; si mañana
Instagram cambia su UI, se ajusta config.toml y todo se recoloca.
"""
from __future__ import annotations

from dataclasses import dataclass

from .. import config


@dataclass(frozen=True)
class Layout:
    canvas_w: int
    canvas_h: int
    fps: int
    screen_w: int
    screen_h: int
    screen_top: int
    safe_top: int
    safe_bottom: int
    safe_right: int

    # ---- Derivados ----
    @property
    def screen_bottom(self) -> int:
        return self.screen_top + self.screen_h

    @property
    def grid_crop_top(self) -> int:
        """El grid del perfil muestra un recorte 3:4 centrado del 9:16."""
        visible_h = int(self.canvas_w * 4 / 3)
        return (self.canvas_h - visible_h) // 2

    @property
    def grid_crop_bottom(self) -> int:
        return self.canvas_h - self.grid_crop_top

    @property
    def text_zone(self) -> tuple[int, int]:
        """Franja vertical disponible para tipografía: entre el borde
        inferior de la pantalla y el techo de la UI de Instagram,
        sin salir del recorte del grid."""
        top = self.screen_bottom + 40
        bottom = min(self.canvas_h - self.safe_bottom, self.grid_crop_bottom)
        return top, bottom

    def validate(self) -> list[str]:
        """Chequeos de sanidad del layout. Devuelve lista de problemas."""
        problems = []
        if self.screen_top < self.grid_crop_top:
            problems.append("La pantalla se sale del recorte 3:4 del grid (arriba).")
        if self.screen_bottom > self.grid_crop_bottom:
            problems.append("La pantalla se sale del recorte 3:4 del grid (abajo).")
        if self.screen_top < self.safe_top:
            problems.append("La pantalla invade la zona muerta superior de la UI.")
        t, b = self.text_zone
        if b - t < 300:
            problems.append(f"Zona de texto muy chica ({b - t}px); mínimo razonable 300px.")
        return problems


def layout() -> Layout:
    cfg = config.load()
    return Layout(
        canvas_w=cfg["canvas"]["width"],
        canvas_h=cfg["canvas"]["height"],
        fps=cfg["canvas"]["fps"],
        screen_w=cfg["screen"]["width"],
        screen_h=cfg["screen"]["height"],
        screen_top=cfg["screen"]["top"],
        safe_top=cfg["safe_zones"]["top"],
        safe_bottom=cfg["safe_zones"]["bottom"],
        safe_right=cfg["safe_zones"]["right"],
    )
