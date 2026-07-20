"""Tests del formato color: recorte de letterbox y clasificación emocional."""
import numpy as np

from cinereel.paleta.analisis import (
    RECORTE_MAXIMO,
    detectar_recorte,
    temperatura_emocional,
)


def _frames_con_barras(alto=68, ancho=120, barra_v=10, barra_h=0, n=20):
    """Frames grises con letterbox (barra_v filas) y/o pillarbox (barra_h cols)."""
    frames = []
    rng = np.random.default_rng(7)
    for _ in range(n):
        f = np.zeros((alto, ancho, 3), dtype=np.uint8)
        # contenido: gris con algo de ruido, claramente sobre el umbral
        contenido = rng.integers(90, 170, size=(alto, ancho, 3), dtype=np.uint8)
        f[barra_v: alto - barra_v if barra_v else alto,
          barra_h: ancho - barra_h if barra_h else ancho] = contenido[
            barra_v: alto - barra_v if barra_v else alto,
            barra_h: ancho - barra_h if barra_h else ancho]
        frames.append(f)
    return frames


def test_recorte_letterbox():
    frames = _frames_con_barras(barra_v=10)
    r = detectar_recorte(frames)
    assert r["aplicado"]
    assert r["y0"] == 10 and r["y1"] == 58  # barras de 10 filas arriba/abajo
    assert r["x0"] == 0 and r["x1"] == 120  # sin pillarbox


def test_recorte_pillarbox():
    frames = _frames_con_barras(barra_v=0, barra_h=15)
    r = detectar_recorte(frames)
    assert r["aplicado"]
    assert r["x0"] == 15 and r["x1"] == 105


def test_sin_barras_no_recorta():
    frames = _frames_con_barras(barra_v=0, barra_h=0)
    r = detectar_recorte(frames)
    assert not r["aplicado"]


def test_pelicula_negra_no_recorta():
    # Paracaídas: si todo es "barra", mejor no recortar nada.
    frames = [np.zeros((68, 120, 3), dtype=np.uint8) for _ in range(10)]
    r = detectar_recorte(frames)
    assert not r["aplicado"]
    assert r["y0"] == 0 and r["x1"] == 120


def test_escena_oscura_no_confunde():
    # Unos pocos frames negros (fade) no deben inducir recorte extra:
    # la mediana a lo largo de la muestra los ignora.
    frames = _frames_con_barras(barra_v=10)
    frames += [np.zeros((68, 120, 3), dtype=np.uint8) for _ in range(4)]
    r = detectar_recorte(frames)
    assert r["aplicado"] and r["y0"] == 10


def test_temperatura_emocional():
    rojo = temperatura_emocional([220, 40, 30])
    assert rojo["temperatura"] == "calido" and rojo["energia"] == "alta"
    azul = temperatura_emocional([30, 60, 200])
    assert azul["temperatura"] == "frio"
    gris = temperatura_emocional([128, 128, 128])
    assert gris["temperatura"] == "neutro"
    verde = temperatura_emocional([40, 160, 60])
    assert verde["temperatura"] == "natural"
    assert 0 < RECORTE_MAXIMO < 1
