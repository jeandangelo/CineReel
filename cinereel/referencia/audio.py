"""Análisis del audio de un edit: ataques, tempo y beats.

ffmpeg decodifica a mono 22.05 kHz y el resto es numpy:
  1. Envolvente de ataques = flujo espectral (suma de aumentos positivos del
     espectro log-magnitud entre ventanas consecutivas).
  2. Tempo = máximo de la autocorrelación de esa envolvente entre 60 y 180
     BPM, ponderada hacia ~110 BPM (evita elegir el doble o la mitad).
  3. Beats = programación dinámica de Ellis (2007): elige la secuencia de
     instantes que coincide con ataques fuertes manteniendo el período.

No intenta adivinar si la música está "slowed": eso requiere conocer la
versión original. Sí reporta el brillo espectral (centroide), que en un
slowed baja notoriamente.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 22050
N_FFT = 2048
HOP = 512
BPM_MIN, BPM_MAX = 60.0, 180.0
BPM_PREFERIDO = 110.0
RIGIDEZ_BEAT = 100.0      # alpha de Ellis: cuánto se penaliza desviarse del período
RMS_SILENCIO = 1e-3       # bajo esto el video se considera sin audio
# Autocorrelación normalizada en el período elegido. Bajo esto no hay pulso
# marcado (drones, ambient, slowed muy embarrado): el tempo no es confiable
# y no tiene sentido medir si los cortes "caen en el beat".
CLARIDAD_MINIMA = 0.15


@dataclass
class AnalisisAudio:
    duracion: float
    tempo_bpm: float
    beats: np.ndarray           # segundos
    ataques: np.ndarray         # segundos de los ataques más marcados
    envolvente: np.ndarray      # flujo espectral normalizado (por ventana HOP)
    rms_db: np.ndarray          # loudness por ventana, dBFS
    centroide_hz: float         # brillo medio
    claridad_pulso: float       # 0-1; < CLARIDAD_MINIMA = sin pulso marcado

    @property
    def pulso_marcado(self) -> bool:
        return self.claridad_pulso >= CLARIDAD_MINIMA

    @property
    def periodo(self) -> float:
        return 60.0 / self.tempo_bpm


def decodificar(ruta: Path, ffmpeg: str = "ffmpeg") -> np.ndarray | None:
    """Audio mono float32 a SR. None si el archivo no tiene pista de audio."""
    cmd = [ffmpeg, "-v", "error", "-i", str(ruta), "-vn", "-ac", "1", "-ar", str(SR),
           "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        err = r.stderr.decode(errors="replace")
        if "does not contain any stream" in err or "matches no streams" in err:
            return None
        raise RuntimeError(f"ffmpeg no pudo decodificar el audio de {ruta.name}: {err.strip()[:300]}")
    datos = np.frombuffer(r.stdout, dtype=np.float32)
    return datos if len(datos) > N_FFT else None


def _espectrograma(x: np.ndarray) -> np.ndarray:
    ventana = np.hanning(N_FFT).astype(np.float32)
    n = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return np.abs(np.fft.rfft(x[idx] * ventana, axis=1))  # (n, N_FFT/2+1)


def envolvente_ataques(mag: np.ndarray) -> np.ndarray:
    log = np.log1p(1000.0 * mag)
    flujo = np.maximum(0.0, np.diff(log, axis=0)).sum(axis=1)
    flujo = np.concatenate([[0.0], flujo])
    # Resta la media local (~0.5 s) para quedarse con los ataques, no el nivel.
    k = max(1, int(0.5 * SR / HOP))
    local = np.convolve(flujo, np.ones(k) / k, mode="same")
    env = np.maximum(0.0, flujo - local)
    pico = env.max()
    return env / pico if pico > 0 else env


def estimar_tempo(env: np.ndarray) -> tuple[float, float]:
    """(tempo en BPM, claridad del pulso 0-1)."""
    fps_env = SR / HOP
    e = env - env.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    lag_min = int(np.floor(60.0 * fps_env / BPM_MAX))
    lag_max = int(np.ceil(60.0 * fps_env / BPM_MIN))
    lag_max = min(lag_max, len(ac) - 1)
    if lag_max <= lag_min or ac[0] <= 0:
        return BPM_PREFERIDO, 0.0
    lags = np.arange(lag_min, lag_max + 1)
    bpms = 60.0 * fps_env / lags
    # Prior log-gaussiano alrededor del tempo preferido (1 octava ≈ 1 sigma).
    prior = np.exp(-0.5 * (np.log2(bpms / BPM_PREFERIDO)) ** 2)
    # Armónicos: un tempo real se repite también a 2 y 4 beats (compás). Sin
    # esto, un patrón en tresillo (4:3 del tempo) puede ganarle al pulso.
    # El lag es entero (ventanas de HOP): k×L puede caer a una ventana del
    # pico real, así que cada armónico toma el máximo en ±k ventanas.
    def ac_en(k: int) -> np.ndarray:
        out = np.zeros(len(lags))
        for j, lag in enumerate(lags):
            a, b = k * lag - k, k * lag + k + 1
            if a < len(ac):
                out[j] = ac[a:min(b, len(ac))].max()
        return out
    puntaje = ac_en(1) + 0.5 * ac_en(2) + 0.25 * ac_en(4)
    mejor = int(lags[np.argmax(puntaje * prior)])
    # Ajusta al pico real dentro de ±1 ventana antes de refinar.
    mejor = mejor - 1 + int(np.argmax(ac[mejor - 1:mejor + 2])) if mejor >= 1 else mejor
    # Refinamiento parabólico del máximo para no quedar cuantizado al HOP.
    if lag_min < mejor < lag_max:
        y0, y1, y2 = ac[mejor - 1], ac[mejor], ac[mejor + 1]
        den = y0 - 2 * y1 + y2
        delta = 0.5 * (y0 - y2) / den if den != 0 else 0.0
    else:
        delta = 0.0
    return float(60.0 * fps_env / (mejor + delta)), float(max(0.0, ac[mejor] / ac[0]))


def seguir_beats(env: np.ndarray, tempo: float) -> np.ndarray:
    """Programación dinámica de Ellis. Devuelve índices de ventana."""
    periodo = 60.0 * SR / HOP / tempo
    n = len(env)
    puntaje = env.astype(np.float64).copy()
    previo = -np.ones(n, dtype=int)
    lo, hi = int(round(periodo / 2)), int(round(2 * periodo))
    for t in range(n):
        a, b = max(0, t - hi), t - lo
        if b <= a:
            continue
        cand = np.arange(a, b)
        costo = -RIGIDEZ_BEAT * np.log((t - cand) / periodo) ** 2
        tot = puntaje[cand] + costo
        j = int(np.argmax(tot))
        puntaje[t] += tot[j]
        previo[t] = cand[j]
    # El último beat: máximo de puntaje en el último período.
    t = int(np.argmax(puntaje[max(0, n - int(periodo) - 1):])) + max(0, n - int(periodo) - 1)
    beats = []
    while t >= 0:
        beats.append(t)
        t = previo[t]
    return np.array(beats[::-1], dtype=int)


def picos_ataque(env: np.ndarray, umbral: float = 0.3) -> np.ndarray:
    """Índices de máximos locales de la envolvente sobre el umbral."""
    m = (env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:]) & (env[1:-1] > umbral)
    return np.flatnonzero(m) + 1


def analizar(ruta: Path, ffmpeg: str = "ffmpeg") -> AnalisisAudio | None:
    x = decodificar(ruta, ffmpeg)
    if x is None or float(np.sqrt(np.mean(x ** 2))) < RMS_SILENCIO:
        return None
    mag = _espectrograma(x)
    env = envolvente_ataques(mag)
    tempo, claridad = estimar_tempo(env)
    beats = seguir_beats(env, tempo)
    a_seg = HOP / SR
    # Tiempo de cada ventana = su centro.
    t0 = N_FFT / 2 / SR

    rms = np.sqrt(np.mean(mag ** 2, axis=1) * 2) / (N_FFT / 2)
    rms_db = 20 * np.log10(np.maximum(rms, 1e-6))
    freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
    energia = mag.sum(axis=1)
    validas = energia > energia.max() * 0.01
    centroide = float(((mag[validas] * freqs).sum(axis=1) / energia[validas]).mean()) if validas.any() else 0.0

    return AnalisisAudio(
        duracion=len(x) / SR,
        tempo_bpm=round(tempo, 1),
        beats=beats * a_seg + t0,
        ataques=picos_ataque(env) * a_seg + t0,
        envolvente=env,
        rms_db=rms_db,
        centroide_hz=round(centroide, 0),
        claridad_pulso=round(claridad, 2),
    )
