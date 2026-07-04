"""Tests de núcleo: modelos, geometría, narrativa y grafo de filtros."""
import json
from pathlib import Path

from cinereel.models import Manifest, parse_ts
from cinereel.narrative import body_order, pick_intro
from cinereel.render.geometry import layout
from cinereel.render.graph import LookSpec, clip_filter

ROOT = Path(__file__).resolve().parent.parent


def test_parse_ts():
    assert parse_ts("01:00:00") == 3600
    assert parse_ts("00:00:01.500") == 1.5


def test_legacy_manifest():
    data = json.loads((ROOT / "builds/mayo_legacy.json").read_text(encoding="utf-8"))
    m = Manifest.from_legacy(data)
    assert m.titulo == "Mayo"
    assert len(m.peliculas) == 5
    intro = pick_intro(m)
    assert intro.titulo == "Oldboy"
    ratings = [float(c.rating) for c in body_order(m)]
    assert ratings == sorted(ratings)


def test_layout_is_feed_safe():
    lay = layout()
    assert lay.validate() == [], "El layout viola safe zones o el recorte 3:4"
    t_top, t_bottom = lay.text_zone
    assert t_bottom <= lay.canvas_h - lay.safe_bottom
    assert lay.screen_top >= lay.grid_crop_top


def test_filter_graph_contains_fixed_screen():
    lay = layout()
    vf = clip_filter(duration=12.0, look=LookSpec(grain=5))
    assert f"pad={lay.screen_w}:{lay.screen_h}" in vf
    assert "force_original_aspect_ratio=decrease" in vf
    assert "noise=alls=5" in vf
    # look_override="none" no debe meter eq ni grano
    vf_clean = clip_filter(duration=12.0, look=LookSpec.none())
    assert "eq=" not in vf_clean and "noise=" not in vf_clean
