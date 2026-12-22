"""Tests del cierre con voz sola frenada y la velocidad por clip."""
import shutil
import subprocess

import pytest

from cinereel.models import ClipSpec, MusicSpec, VozFinal
from cinereel.render import audio


def _clip(**kw):
    base = dict(titulo="Sans toit ni loi", director="Agnès Varda", ano="1985",
                rating=4, archivo_origen="x.mp4", inicio="00:00:10", fin="00:00:14")
    base.update(kw)
    return ClipSpec(**base)


def test_velocidad_por_clip_pisa_la_del_reel():
    assert _clip().en_pantalla(1.0) == pytest.approx(4.0)
    assert _clip(speed=0.5).en_pantalla(1.0) == pytest.approx(8.0)
    assert _clip().velocidad(0.8) == 0.8


def test_voz_final_valida_speed():
    with pytest.raises(ValueError):
        VozFinal(file="voz.wav", desde="00:00:40", speed=1.2)
    assert VozFinal(file="voz.wav", desde="00:00:40").speed == pytest.approx(0.78)


def test_punto_voz_sigue_la_linea_de_tiempo_de_la_cancion():
    m = MusicSpec(file="c.mp3", start="00:00:05",
                  voz_final=VozFinal(file="v.wav", desde="00:00:40"))
    assert audio.punto_voz(m) == pytest.approx(35.0)
    m.speed = 0.5  # la mezcla frenada tarda el doble en llegar al mismo punto
    assert audio.punto_voz(m) == pytest.approx(70.0)


def _duracion(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return float(out.stdout.strip())


def _agudos(path, desde, hasta):
    """Volumen medio por encima de 3 kHz: el ruido de la "canción" vive ahí;
    la "voz" (tono de 440 Hz frenado) no."""
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-ss", str(desde), "-to", str(hasta), "-i", str(path),
         "-af", "highpass=f=3000,highpass=f=3000,volumedetect", "-f", "null", "-"],
        capture_output=True, text=True)
    linea = next(l for l in proc.stderr.splitlines() if "mean_volume" in l)
    return float(linea.split(":")[1].split()[0])


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="sin ffmpeg")
def test_musica_con_voz_dura_lo_pedido_y_deja_la_voz_al_final(tmp_path):
    cancion = tmp_path / "cancion.wav"
    voz = tmp_path / "voz.wav"
    # "Canción" ruidosa y "voz" de un tono puro, ambas de 20 s.
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anoisesrc=d=20:a=0.3",
                    "-ac", "2", "-ar", "48000", str(cancion)], check=True,
                   capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=440:d=20",
                    "-ac", "2", "-ar", "48000", str(voz)], check=True,
                   capture_output=True)
    m = MusicSpec(file=str(cancion), fade_in=0.5, fade_out=0.5,
                  voz_final=VozFinal(file=str(voz), desde="00:00:06", speed=0.8,
                                     fundido=0.5))
    out = audio._musica_con_voz(m, 10.0, 0.5, tmp_path)
    assert _duracion(out) == pytest.approx(10.0, abs=0.1)
    # Antes del corte suena la canción; en la cola, solo la voz (tono puro).
    assert _agudos(out, 1, 5) > -40
    assert _agudos(out, 7, 9) < _agudos(out, 1, 5) - 30


def test_musica_con_voz_rechaza_corte_fuera_del_reel(tmp_path):
    m = MusicSpec(file="c.wav", voz_final=VozFinal(file="v.wav", desde="00:01:00"))
    with pytest.raises(ValueError, match="alarga el reel"):
        audio._musica_con_voz(m, 30.0, 1.0, tmp_path)


def test_curva_velocidad_baja_suave_y_se_queda():
    vel = audio.curva_velocidad(audio.SR * 10, corte=2.0, rampa=4.0, v0=1.0, v1=0.75)
    sr = audio.SR
    assert vel[int(1.9 * sr)] == pytest.approx(1.0)
    assert 0.75 < vel[int(4.0 * sr)] < 1.0          # a mitad de la rampa
    assert vel[int(7.0 * sr)] == pytest.approx(0.75)
    assert abs(vel[1:] - vel[:-1]).max() < 1e-5      # sin saltos


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="sin ffmpeg")
def test_cierre_difuminado_con_instrumental(tmp_path):
    voz = tmp_path / "voz.wav"
    ins = tmp_path / "ins.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=440:d=20",
                    "-ac", "2", "-ar", "48000", str(voz)], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anoisesrc=d=20:a=0.3",
                    "-ac", "2", "-ar", "48000", str(ins)], check=True, capture_output=True)
    m = MusicSpec(file=str(voz), fade_in=0.5, fade_out=0.5,
                  voz_final=VozFinal(file=str(voz), instrumental=str(ins),
                                     desde="00:00:04", speed=0.75, fundido=3, rampa=3))
    out = audio._musica_con_voz(m, 12.0, 0.5, tmp_path)
    assert _duracion(out) == pytest.approx(12.0, abs=0.1)
    assert _agudos(out, 9, 11) < _agudos(out, 1, 3) - 30   # instrumentos apagados
