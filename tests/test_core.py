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


def test_trance_filter_speed_sin_placa_y_corte_seco():
    lay = layout()
    vf = clip_filter(duration=4.0, look=LookSpec.none(), fade=0, speed=0.5, overlay=False)
    # Ralentizado con setpts (sin interpolación) y salida a los fps del lienzo.
    assert "setpts=2*PTS" in vf and f"fps=fps={lay.fps}" in vf
    # Sin placa: no se referencia la entrada [1:v]; sin fades por clip.
    assert "[1:v]" not in vf and "fade=" not in vf
    # El flujo normal no cambia: overlay y fades presentes.
    vf_normal = clip_filter(duration=12.0, look=LookSpec.none())
    assert "[1:v]" in vf_normal and "fade=t=in" in vf_normal and "setpts=2*PTS" not in vf_normal


def test_titulo_letra_por_letra_escalonado():
    from cinereel.render.graph import LetterTiming
    lt = LetterTiming(count=3, in_start=1.0, in_step=0.4, in_dur=0.8,
                      out_start=10.0, out_dur=1.2)
    vf = clip_filter(duration=13.0, look=LookSpec.none(), fade=0,
                     speed=0.5, overlay=False, letters=lt)
    # Tres letras como entradas [1..3], cada una enciende 0.4s después
    # de la anterior y todas se apagan juntas antes del final.
    assert "[1:v]" in vf and "[2:v]" in vf and "[3:v]" in vf
    assert "fade=t=in:st=1.000" in vf and "fade=t=in:st=1.400" in vf \
        and "fade=t=in:st=1.800" in vf
    assert vf.count("fade=t=out:st=10.000") == 3


def test_slowed_chain_usa_asetrate_nunca_atempo():
    from cinereel.render.audio import slowed_chain
    chain = slowed_chain(0.5)
    assert "asetrate=24000" in chain and "atempo" not in chain


def test_music_spec_valida_speed():
    import pytest
    from cinereel.models import MusicSpec
    with pytest.raises(Exception):
        MusicSpec(file="x.mp3", speed=1.5)  # >1 no es slowed
    assert MusicSpec(file="x.mp3", speed=0.5).mode == "slowed"


def test_format_ts_es_inverso_de_parse_ts():
    from cinereel.models import format_ts
    for ts in ("00:09:13.655", "01:37:29.959", "00:00:02.000"):
        assert format_ts(parse_ts(ts)) == ts


def test_by_notes_blocks_ordena_y_materializa(monkeypatch):
    from cinereel import selector
    from cinereel.models import MovieScenes

    movie = MovieScenes(
        tmdb_id=1, title="Sombre", director="Grandrieux", year=1998,
        file="X:/Peliculas/Sombre.mp4", rating=0,
        scenes=[
            {"id": "1-01", "in": "00:01:00.000", "out": "00:01:10.000", "note": "asolo1"},
            {"id": "1-02", "in": "00:02:00.000", "out": "00:02:10.000", "note": "bsola2"},
            {"id": "1-03", "in": "00:03:00.000", "out": "00:03:10.000", "note": "pareja1"},
            {"id": "1-04", "in": "00:04:00.000", "out": "00:04:10.000", "note": "asolo7"},
            {"id": "1-05", "in": "00:05:00.000", "out": "00:05:10.000", "note": None},
        ])
    monkeypatch.setattr(selector, "load_all", lambda: [movie])

    m = selector.by_notes_blocks("sombre", titulo="SOMBRE", cut_seconds=4.0,
                                 speed=0.5, seed=7)
    # Solo entran las escenas con nota de grupo; soledades antes que compañía.
    assert len(m.peliculas) == 4
    assert m.peliculas[-1].inicio == "00:03:00.000"  # 'pareja1' cierra
    # Montaje métrico materializado: fin = in + cut*speed (2s de fuente).
    for c in m.peliculas:
        assert abs(c.duration - 2.0) < 1e-6
    # Reproducible: mismo seed, mismo orden.
    m2 = selector.by_notes_blocks("sombre", titulo="SOMBRE", cut_seconds=4.0,
                                  speed=0.5, seed=7)
    assert [c.inicio for c in m2.peliculas] == [c.inicio for c in m.peliculas]

    # Material insuficiente -> error claro con la escena señalada.
    import pytest
    with pytest.raises(ValueError, match="1-01"):
        selector.by_notes_blocks("sombre", titulo="X", cut_seconds=30.0, speed=0.5)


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
