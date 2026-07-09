"""Tests de núcleo: modelos, geometría, narrativa y grafo de filtros."""
import json
from pathlib import Path

from cinereel.models import Manifest, TagVocabulary, parse_ts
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


def test_tags_v2_agrupado():
    # Formato actual del contrato: grupos funcion/contenido/estetica.
    v2 = TagVocabulary.model_validate({
        "schema_version": 2,
        "groups": {
            "funcion": ["apertura", "final", "monologo", "plano-secuencia"],
            "contenido": ["violenta", "romance", "iconica"],
            "estetica": ["estetica", "nostalgico", "inspirador", "halloween"],
        },
    })
    assert v2.all_tags[:4] == ["apertura", "final", "monologo", "plano-secuencia"]
    assert "halloween" in v2.all_tags and len(v2.all_tags) == 11


def test_tags_v1_plano_compatible():
    # Un tags.json v1 (lista plana) sigue siendo legible: el selector solo
    # necesita el conjunto de tags válidos, no el grupo.
    v1 = TagVocabulary.model_validate({
        "schema_version": 1,
        "tags": ["monologo", "violenta", "violenta", "terror"],
    })
    assert v1.all_tags == ["monologo", "violenta", "terror"]  # sin duplicados
    assert v1.groups == {}


def test_layout_is_feed_safe():
    lay = layout()
    assert lay.validate() == [], "El layout viola safe zones o el recorte 3:4"
    t_top, t_bottom = lay.text_zone
    assert t_bottom <= lay.canvas_h - lay.safe_bottom
    assert lay.screen_top >= lay.grid_crop_top


def test_filter_graph_scene_is_natural_on_black():
    lay = layout()
    box_w, box_h = lay.scene_box
    vf = clip_filter(duration=12.0, look=LookSpec(grain=5))
    # Aspecto natural dentro de la caja 3:4, centrado en lienzo negro.
    assert f"scale={box_w}:{box_h}:force_original_aspect_ratio=decrease" in vf
    assert f"pad={lay.canvas_w}:{lay.canvas_h}" in vf
    # Sin fondo blur: el negro es lienzo real.
    assert "boxblur" not in vf
    # El grano va antes del pad (solo sobre la imagen, no las barras).
    assert vf.index("noise=alls=5") < vf.index(f"pad={lay.canvas_w}")
    # look_override="none" no debe meter eq ni grano
    vf_clean = clip_filter(duration=12.0, look=LookSpec.none())
    assert "eq=" not in vf_clean and "noise=" not in vf_clean


def test_title_card_fades_out_only_for_scenes():
    # Escena: la placa de título se desvanece (fade alfa) tras title_seconds.
    vf = clip_filter(duration=12.0, look=LookSpec.none(), overlay_seconds=2.8)
    assert "fade=t=out:st=2.8" in vf and "alpha=1" in vf
    # Intro: su tipografía queda visible todo el clip.
    vf_intro = clip_filter(duration=12.0, look=LookSpec.none())
    assert "alpha=1" not in vf_intro


def test_cover_crop_box_respeta_bordes():
    from cinereel.publish.exporter import _caja_recorte
    # Frame scope 2048x858: la ventana 3:4 mide 643px de ancho.
    l, t, r, b = _caja_recorte(2048, 858, 0.5)
    assert (r - l, b - t) == (643, 858)
    assert abs((l + r) // 2 - 1024) <= 1  # centrada en el align pedido
    # Sujeto pegado a un borde: la caja se clava al borde sin salirse.
    l, t, r, b = _caja_recorte(2048, 858, 1.0)
    assert r == 2048 and l == 2048 - 643
    l, t, r, b = _caja_recorte(2048, 858, 0.0)
    assert l == 0
