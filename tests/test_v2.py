"""Tests del contrato v2 (Bloque A/B del REQUERIMIENTOS_v2):
lectura v1→v2, elegibilidad por watchings (revisionado), orden explícito,
estado de publicación por escena y criterios derivados."""
import json

import pytest

from cinereel import catalog, selector
from cinereel.models import Manifest, MovieScenes
from cinereel.narrative import body_order


# ------------------------------------------------------------------
# Banco temporal: apunta el catálogo a un scene_bank de prueba.
# ------------------------------------------------------------------

def _bank(tmp_path, monkeypatch, movies: dict, published: dict | None = None):
    scenes = tmp_path / "scenes"
    scenes.mkdir()
    for fn, data in movies.items():
        (scenes / fn).write_text(json.dumps(data), encoding="utf-8")
    (tmp_path / "tags.json").write_text(
        json.dumps({"schema_version": 2,
                    "groups": {"contenido": ["violenta", "iconica"]}}),
        encoding="utf-8")
    if published is not None:
        (tmp_path / "published.json").write_text(json.dumps(published), encoding="utf-8")
    monkeypatch.setattr(catalog, "scene_bank_dir", lambda: tmp_path)


def _peli(tmdb, title, year, director, watchings, scenes, **extra):
    return {"schema_version": 2, "tmdb_id": tmdb, "title": title, "year": year,
            "director": director, "file": "X:/f.mkv", "rating": extra.pop("rating", 4.0),
            "watchings": watchings, "scenes": scenes, **extra}


def _escena(sid, tags=None, **kw):
    return {"id": sid, "in": "00:00:01.000", "out": "00:00:05.000",
            "tags": tags or [], **kw}


# ------------------------------------------------------------------
# A1/A2 — lectura v1 → v2
# ------------------------------------------------------------------

def test_lectura_v1_a_v2():
    m = MovieScenes.model_validate({
        "schema_version": 1, "tmdb_id": 670, "title": "Oldboy", "director": "Park",
        "year": 2003, "file": "f", "rating": 5.0, "watched_at": "2026-05-14",
        "scenes": [{"id": "670-01", "in": "00:00:01", "out": "00:00:05", "tags": []}],
    })
    assert [d.isoformat() for d in m.watchings] == ["2026-05-14"]  # A1
    assert m.scenes[0].source == "manual"                          # A2 default


# ------------------------------------------------------------------
# B3 — elegibilidad por watchings: el revisionado entra en AMBOS meses
# ------------------------------------------------------------------

def test_by_period_revisionado(tmp_path, monkeypatch):
    peli = _peli(670, "Oldboy", 2003, "Park Chan-wook",
                 ["2026-05-14", "2026-07-02"],
                 [_escena("670-01", intro_candidate=True, intensity=5)])
    _bank(tmp_path, monkeypatch, {"670.json": peli})

    mayo = selector.by_period(2026, 5, "Mayo")
    julio = selector.by_period(2026, 7, "Julio")
    assert [c.titulo for c in mayo.peliculas] == ["Oldboy"]
    assert [c.titulo for c in julio.peliculas] == ["Oldboy"]
    # Y no aparece en un mes sin visualización.
    assert selector.by_period(2026, 6, "Junio").peliculas == []


# ------------------------------------------------------------------
# B8 — orden explícito manda; sin él, rating ascendente
# ------------------------------------------------------------------

def _clip(scene_id, rating):
    return {"titulo": scene_id, "director": "d", "ano": "2000", "rating": rating,
            "archivo_origen": "f", "inicio": "00:00:01", "fin": "00:00:02",
            "scene_id": scene_id}


def test_orden_explicito_manda_sobre_rating():
    m = Manifest.model_validate({
        "titulo": "x", "peliculas": [_clip("1-01", 1.0), _clip("2-01", 5.0)],
        "orden": ["2-01", "1-01"],
    })
    assert [c.scene_id for c in body_order(m)] == ["2-01", "1-01"]


def test_orden_default_rating_ascendente():
    m = Manifest.model_validate({
        "titulo": "x", "peliculas": [_clip("2-01", 5.0), _clip("1-01", 1.0)],
    })
    assert [c.rating for c in body_order(m)] == [1.0, 5.0]


# ------------------------------------------------------------------
# A3/B2 — estado de publicación POR ESCENA
# ------------------------------------------------------------------

def test_candidata_marca_escena_publicada(tmp_path, monkeypatch):
    peli = _peli(670, "Oldboy", 2003, "Park", ["2026-05-14"],
                 [_escena("670-01"), _escena("670-02")])
    published = {"schema_version": 1, "published": [
        {"scene_id": "670-01", "tmdb_id": 670, "reel": "2026-05_mensual",
         "published_at": "2026-06-02"}]}
    _bank(tmp_path, monkeypatch, {"670.json": peli}, published=published)

    cands = selector.candidates("mes", "2026-05")
    por_id = {s.scene.id: s for s in cands[0].scenes}
    assert por_id["670-01"].publicada
    assert por_id["670-01"].published_in == ["2026-05_mensual"]
    assert not por_id["670-02"].publicada        # descartar ≠ publicar
    assert cands[0].tiene_libres                  # 670-02 sigue libre


# ------------------------------------------------------------------
# B5 — criterios derivados (sobre datos que ya existen)
# ------------------------------------------------------------------

def test_criterios_derivados(tmp_path, monkeypatch):
    peli = _peli(2061, "Pusher", 1996, "Nicolas Winding Refn", ["2026-08-17"],
                 [_escena("2061-01", tags=["violenta"])],
                 genres=["Crimen"], keywords=["drogas"], original_language="da")
    _bank(tmp_path, monkeypatch, {"2061.json": peli})

    assert len(selector.candidates("inicial", "p")) == 1
    assert len(selector.candidates("decada", "1990")) == 1
    assert len(selector.candidates("director", "refn")) == 1
    assert len(selector.candidates("genero", "crimen")) == 1
    assert len(selector.candidates("keyword", "drogas")) == 1
    assert len(selector.candidates("idioma", "da")) == 1
    assert len(selector.candidates("tag", "violenta")) == 1
    assert len(selector.candidates("decada", "2000")) == 0     # no cumple
    with pytest.raises(ValueError):
        selector.candidates("inexistente", "x")
