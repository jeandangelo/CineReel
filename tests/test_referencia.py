"""Tests del analizador de edits de referencia (cinereel analizar).

Genera con ffmpeg edits sintéticos de estructura CONOCIDA (planos de color
con ruido, fundidos, clics de metrónomo) y verifica que la receta la
recupere: cortes al frame, tempo, alineación corte/beat y clasificación.
"""
import shutil
import subprocess

import numpy as np
import pytest

from cinereel.referencia import receta as rec
from cinereel.referencia import video as vid
from cinereel.referencia.receta import alineacion_con_beats, clasificar, estadisticas_duraciones

FFMPEG = shutil.which("ffmpeg")
necesita_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg no disponible")

COLORES = ["0x8a2b2b", "0x2b4f8a", "0xd8c9a0", "0x2f6b3a", "0x6b2f6b", "0xc07a30",
           "0x3a3a3a", "0x9fb8c8"]
FPS = 24


def _edit_sintetico(ruta, duraciones, bpm=None, fade_in=0.0, fade_out=0.0, desfase_audio=0.0):
    """Planos de color + ruido (textura), opcionalmente clics a `bpm`."""
    entradas, filtros = [], []
    for i, d in enumerate(duraciones):
        entradas += ["-f", "lavfi", "-i",
                     f"color=c={COLORES[i % len(COLORES)]}:s=240x426:r={FPS}:d={d}"]
        filtros.append(f"[{i}:v]noise=alls=25:allf=t,format=yuv420p[v{i}]")
    total = sum(duraciones)
    cadena = "".join(f"[v{i}]" for i in range(len(duraciones)))
    v = f"{cadena}concat=n={len(duraciones)}:v=1:a=0"
    if fade_in:
        v += f",fade=t=in:st=0:d={fade_in}"
    if fade_out:
        v += f",fade=t=out:st={total - fade_out}:d={fade_out}"
    filtros.append(v + "[vout]")
    cmd = [FFMPEG, "-y", "-v", "error", *entradas]
    mapa = ["-map", "[vout]"]
    if bpm:
        p = 60.0 / bpm
        expr = (f"0.8*sin(2*PI*1500*t)*exp(-80*mod(t+{p - desfase_audio % p},{p}))")
        cmd += ["-f", "lavfi", "-i", f"aevalsrc='{expr}':s=22050:d={total}"]
        mapa += ["-map", f"{len(duraciones)}:a", "-c:a", "aac"]
    cmd += ["-filter_complex", ";".join(filtros), *mapa, "-c:v", "libx264", "-crf", "18",
            "-pix_fmt", "yuv420p", "-shortest", str(ruta)]
    subprocess.run(cmd, check=True)
    return ruta


# ----------------------------- unidades puras -----------------------------


def test_estadisticas_y_clasificacion_metrica():
    est = estadisticas_duraciones([2.0, 2.04, 1.96, 2.0])
    assert est["cv"] < 0.05
    assert clasificar(est["cv"], None)["tipo"] == "metrico"


def test_alineacion_distingue_azar():
    beats = np.arange(0, 20, 0.5)
    en_beat = alineacion_con_beats([1.0, 2.5, 4.0, 6.0], beats, 0.5)
    fuera = alineacion_con_beats([1.25, 2.75, 4.2, 6.3], beats, 0.5)
    assert en_beat["fraccion"] == 1.0
    assert fuera["fraccion"] == 0.0
    assert 0 < en_beat["azar"] < 0.5


def test_fundido_sobre_rampa_de_luminancia():
    luma = np.concatenate([np.zeros(6), np.linspace(0, 120, 24), np.full(48, 120)])
    assert 1.0 <= vid.medir_fundido(luma, 24.0) <= 1.3
    assert vid.medir_fundido(np.full(48, 120.0), 24.0) == 0.0


# ----------------------------- end to end ---------------------------------


@necesita_ffmpeg
def test_edit_metrico_sobre_pulso(tmp_path):
    # 8 planos de 1.5 s = 3 beats a 120 BPM; clics en t = 0, 0.5, 1.0...
    durs = [1.5] * 8
    ruta = _edit_sintetico(tmp_path / "metrico.mp4", durs, bpm=120)
    r = rec.analizar(ruta, FFMPEG)

    inicios = [p["inicio"] for p in r["planos"]]
    esperados = np.cumsum([0] + durs[:-1])
    assert len(inicios) == len(esperados)
    assert np.max(np.abs(np.array(inicios) - esperados)) <= 1.0 / FPS + 1e-6

    assert r["montaje"]["metrico"]
    assert abs(r["audio"]["tempo_bpm"] - 120) < 3
    assert r["audio"]["alineacion_cortes"]["fraccion"] >= 0.8
    assert r["montaje"]["tipo"] == "metrico_sobre_pulso"
    assert abs(r["audio"]["beats_por_plano"] - 3) < 0.2
    sug = r["sugerencia_cinereel"]
    assert sug["theme"] == "trance" and abs(sug["cut_seconds"] - 1.5) < 0.06


@necesita_ffmpeg
def test_edit_libre_con_fundidos_y_sin_audio(tmp_path):
    durs = [0.8, 2.6, 1.1, 3.4, 0.6, 2.0]
    ruta = _edit_sintetico(tmp_path / "libre.mp4", durs, fade_in=1.0, fade_out=1.5)
    r = rec.analizar(ruta, FFMPEG)

    assert r["audio"] is None
    assert r["montaje"]["tipo"] == "libre"
    assert len(r["planos"]) == len(durs)
    assert 0.6 <= r["fundidos"]["entrada"] <= 1.1
    assert 1.0 <= r["fundidos"]["salida"] <= 1.6
    rec.guardar_json(r, tmp_path / "receta.json")
    assert "_beats" not in (tmp_path / "receta.json").read_text(encoding="utf-8")


@necesita_ffmpeg
def test_cortes_fuera_de_beat_no_son_ritmicos(tmp_path):
    # Duraciones variables y clics desfasados un cuarto de período.
    durs = [1.1, 2.3, 0.9, 1.7, 2.9, 1.3]
    ruta = _edit_sintetico(tmp_path / "desfasado.mp4", durs, bpm=100, desfase_audio=0.15)
    r = rec.analizar(ruta, FFMPEG)
    assert abs(r["audio"]["tempo_bpm"] - 100) < 3
    assert not r["montaje"]["ritmico"]


@necesita_ffmpeg
def test_musica_sin_pulso_no_inventa_tempo(tmp_path):
    ruta = tmp_path / "dron.mp4"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"color=c=0x202830:s=240x426:r={FPS}:d=6,noise=alls=20:allf=t",
                    "-f", "lavfi", "-i", "sine=f=110:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(ruta)], check=True)
    r = rec.analizar(ruta, FFMPEG)
    assert r["audio"]["pulso_marcado"] is False
    assert r["audio"]["tempo_bpm"] is None
    assert r["audio"]["alineacion_cortes"] is None


@necesita_ffmpeg
def test_fundido_de_salida_no_inventa_un_plano(tmp_path):
    durs = [1.5] * 6
    ruta = _edit_sintetico(tmp_path / "fade.mp4", durs, fade_in=0.5, fade_out=1.2)
    r = rec.analizar(ruta, FFMPEG)
    assert len(r["planos"]) == len(durs)


@necesita_ffmpeg
def test_planos_oscuros_con_movimiento_y_grano(tmp_path):
    """Caso Sombre: blanco y negro, subexpuesto, con grano y movimiento
    dentro de cada plano. Ni el grano ni el movimiento son cortes."""
    ruta = tmp_path / "oscuro.mp4"
    fuentes = ["mandelbrot=s=240x426:r=24", "cellauto=s=240x426:r=24", "testsrc2=s=240x426:r=24",
               "mandelbrot=s=240x426:r=24:start_scale=0.5"]
    cmd = [FFMPEG, "-y", "-v", "error"]
    for f in fuentes:
        cmd += ["-f", "lavfi", "-i", f + ",trim=duration=3"]
    cmd += ["-filter_complex",
            "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0,format=gray,eq=brightness=-0.35:contrast=0.5,"
            "noise=alls=18:allf=t,fade=t=in:d=1.5,fade=t=out:st=10:d=2,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "20", str(ruta)]
    subprocess.run(cmd, check=True)
    r = rec.analizar(ruta, FFMPEG)
    inicios = [p["inicio"] for p in r["planos"]]
    assert len(inicios) == 4
    assert np.max(np.abs(np.array(inicios) - [0, 3, 6, 9])) <= 1.0 / FPS + 1e-6


@necesita_ffmpeg
def test_composicion_triptico_completo_y_letterbox(tmp_path):
    """Plano 1: tríptico (3 paneles apilados). Plano 2: cuadro completo.
    Plano 3: imagen apaisada con barras negras arriba y abajo."""
    ruta = tmp_path / "mosaico.mp4"
    w, h = 240, 426
    t = h // 3
    filtro = (
        f"[0:v]scale={w}:{t},setsar=1[a];[1:v]scale={w}:{t},setsar=1[b];"
        f"[2:v]scale={w}:{h - 2 * t},setsar=1[c];[a][b][c]vstack=3,trim=duration=2[trip];"
        f"[3:v]scale={w}:{h},setsar=1,trim=duration=2[full];"
        f"[4:v]scale={w}:136,setsar=1,pad={w}:{h}:0:(oh-ih)/2:black,trim=duration=2[lb];"
        "[trip][full][lb]concat=n=3:v=1:a=0,format=yuv420p[v]"
    )
    fuentes = ["mandelbrot", "testsrc2", "cellauto", "life=mold=10:ratio=0.5",
               "mandelbrot=start_scale=0.5"]
    cmd = [FFMPEG, "-y", "-v", "error"]
    for f in fuentes:
        sep = ":" if "=" in f else "="
        cmd += ["-f", "lavfi", "-i", f"{f}{sep}s={w}x{h}:r={FPS},trim=duration=2"]
    cmd += ["-filter_complex", filtro, "-map", "[v]", "-c:v", "libx264", "-crf", "18", str(ruta)]
    subprocess.run(cmd, check=True)

    r = rec.analizar(ruta, FFMPEG)
    assert [p["paneles"] for p in r["planos"]] == [3, 1, 1]
    assert r["planos"][2]["franjas"][0]["negra"] and r["planos"][2]["franjas"][-1]["negra"]
    assert r["composicion"]["conteo"] == {"triptico": 1, "completo": 2}
    assert "aviso_composicion" in r["sugerencia_cinereel"]
