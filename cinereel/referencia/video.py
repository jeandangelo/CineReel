"""Análisis visual de un edit: cortes, planos, luminancia, color y fundidos.

Lee TODOS los frames (un reel dura < 3 min) reducidos a ANCHO_ANALISIS px.
El corte se detecta combinando dos señales por par de frames consecutivos:
  - distancia de histogramas HSV (Bhattacharyya): cambio de "qué colores hay"
  - diferencia media de luminancia píxel a píxel: cambio de "dónde están"
Un corte es un pico de esa señal que supera un umbral absoluto Y destaca
sobre su vecindario (así un plano con cámara en mano no dispara cortes).

Limitación conocida: los encadenados (disolvencias) largos no se detectan
como corte; los fundidos a/desde negro sí, como tramos "negro".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

ANCHO_ANALISIS = 96        # px de ancho al que se reduce cada frame
BINS_HSV = (16, 4, 4)      # histograma H×S×V
UMBRAL_ABSOLUTO = 0.15     # score mínimo para considerar corte (bajo: los planos oscuros
                           # de poco contraste cortan con señales chicas; el filtro
                           # real es destacar sobre el vecindario)
FACTOR_VECINDARIO = 3.0    # el pico debe superar N× la mediana local
VENTANA_VECINDARIO = 0.5   # segundos a cada lado para la mediana local
PLANO_MINIMO = 0.20        # s; dos cortes más juntos se fusionan (flashes)
LUMA_NEGRO = 10.0          # luminancia media (0-255) bajo la cual el frame es "negro"


@dataclass
class SenalVideo:
    """Señales por frame, ya reducidas (no se guardan los frames)."""

    fps: float
    n_frames: int
    luma: np.ndarray                  # (n,) luminancia media 0-255
    saturacion: np.ndarray            # (n,) saturación media 0-255
    color: np.ndarray                 # (n, 3) RGB medio
    score_corte: np.ndarray           # (n,) score entre frame i-1 e i (score[0]=0)
    # Diferencia entre frames normalizados por su brillo medio: en un
    # fundido cada frame es casi un múltiplo del anterior y esto queda bajo;
    # en un corte la forma cambia y se dispara. (n,), forma[0]=0.
    score_forma: np.ndarray = field(default_factory=lambda: np.zeros(0))
    # Distancia de histogramas H×S (sin V): un fundido escala el RGB y deja
    # tono y saturación intactos; un corte entre planos de distinto color no.
    score_tono: np.ndarray = field(default_factory=lambda: np.zeros(0))
    ancho: int = 0
    alto: int = 0
    pixeles_muestra: list[np.ndarray] = field(default_factory=list)  # para k-means
    grises: list[np.ndarray] = field(default_factory=list)  # frames reducidos (composición)


@dataclass
class Plano:
    inicio: float
    fin: float
    frame_inicio: int
    frame_fin: int            # exclusivo
    luma: float
    saturacion: float
    color: tuple[int, int, int]
    negro: bool
    composicion: dict = field(default_factory=dict)

    @property
    def duracion(self) -> float:
        return self.fin - self.inicio


def leer_senal(ruta: Path) -> SenalVideo:
    """Recorre el video una vez y calcula las señales por frame."""
    if not ruta.exists():
        raise FileNotFoundError(f"No existe el video: {ruta}")
    cap = cv2.VideoCapture(str(ruta))
    if not cap.isOpened():
        raise RuntimeError(
            f"OpenCV no pudo abrir {ruta.name}; prueba remuxar a mp4 con ffmpeg."
        )
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    if fps <= 1 or fps > 240:
        raise RuntimeError(f"FPS inválido reportado por {ruta.name}: {fps}")
    ancho = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    alto = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    lumas, sats, colores, scores, formas, tonos, muestras, grises = [], [], [], [], [], [], [], []
    hist_prev = gris_prev = hs_prev = norm_prev = None
    i = 0
    try:
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            h, w = bgr.shape[:2]
            chico = cv2.resize(bgr, (ANCHO_ANALISIS, max(1, round(h * ANCHO_ANALISIS / w))),
                               interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(chico, cv2.COLOR_BGR2HSV)
            gris = cv2.cvtColor(chico, cv2.COLOR_BGR2GRAY)
            hist = cv2.calcHist([hsv], [0, 1, 2], None, list(BINS_HSV), [0, 180, 0, 256, 0, 256])
            cv2.normalize(hist, hist)

            lumas.append(float(gris.mean()))
            sats.append(float(hsv[..., 1].mean()))
            colores.append(chico.reshape(-1, 3).mean(axis=0)[::-1])  # BGR → RGB
            norm = gris.astype(np.float32) / max(float(gris.mean()), 1.0)
            # Solo píxeles con algo de luz: en el negro el tono es ruido.
            mascara = (hsv[..., 2] > 2 * LUMA_NEGRO).astype(np.uint8)
            hs = cv2.calcHist([hsv], [0, 1], mascara, [BINS_HSV[0], 8], [0, 180, 0, 256])
            cv2.normalize(hs, hs)
            if hist_prev is None:
                scores.append(0.0)
                formas.append(0.0)
                tonos.append(0.0)
            else:
                d_hist = cv2.compareHist(hist_prev, hist, cv2.HISTCMP_BHATTACHARYYA)
                d_pix = float(np.abs(gris.astype(np.int16) - gris_prev).mean()) / 255.0
                # d_pix pesa doble: entre dos planos oscuros el histograma
                # cambia poco pero la geometría sí.
                scores.append(0.5 * d_hist + 1.0 * d_pix)
                formas.append(float(np.abs(norm - norm_prev).mean()))
                tonos.append(cv2.compareHist(hs_prev, hs, cv2.HISTCMP_BHATTACHARYYA)
                             if hs.sum() > 0 and hs_prev.sum() > 0 else 0.0)
            grises.append(gris)
            if i % 6 == 0:
                muestras.append(cv2.cvtColor(chico, cv2.COLOR_BGR2RGB).reshape(-1, 3)[::4])
            hist_prev, gris_prev, norm_prev, hs_prev = hist, gris.astype(np.int16), norm, hs
            i += 1
    finally:
        cap.release()

    if i < 2:
        raise RuntimeError(f"El video {ruta.name} no tiene frames legibles.")
    return SenalVideo(
        fps=fps, n_frames=i,
        luma=np.array(lumas), saturacion=np.array(sats),
        color=np.array(colores), score_corte=np.array(scores), score_forma=np.array(formas),
        score_tono=np.array(tonos),
        ancho=ancho, alto=alto, pixeles_muestra=muestras, grises=grises,
    )


def detectar_cortes(senal: SenalVideo) -> list[int]:
    """Índices de frame donde empieza un plano nuevo (sin incluir el 0)."""
    s = senal.score_corte
    radio = max(2, int(round(VENTANA_VECINDARIO * senal.fps)))
    candidatos: list[int] = []
    for i in range(1, len(s)):
        if s[i] < UMBRAL_ABSOLUTO:
            continue
        # Dentro de un fundido, el paso de negro puro a "casi negro con
        # grano" dispara el histograma sin ser un corte.
        if max(senal.luma[i - 1], senal.luma[i]) < 2 * LUMA_NEGRO:
            continue
        a, b = max(1, i - radio), min(len(s), i + radio + 1)
        # En un fundido solo vale como corte si la forma o el tono saltan
        # (ambos son invariantes al brillo).
        if _en_rampa(senal.luma, i) and not (
            _destaca(senal.score_forma, i, a, b) or _destaca(senal.score_tono, i, a, b)
        ):
            continue
        vecinos = np.concatenate([s[a:i], s[i + 1:b]])
        local = float(np.median(vecinos)) if len(vecinos) else 0.0
        if s[i] >= FACTOR_VECINDARIO * max(local, 0.02) and s[i] == s[a:b].max():
            candidatos.append(i)

    # Fusiona cortes demasiado juntos (flash de un frame = dos picos).
    minimo = max(1, int(round(PLANO_MINIMO * senal.fps)))
    cortes: list[int] = []
    for c in candidatos:
        if cortes and c - cortes[-1] < minimo:
            if s[c] > s[cortes[-1]]:
                cortes[-1] = c
            continue
        cortes.append(c)
    return cortes


def _destaca(serie: np.ndarray, i: int, a: int, b: int) -> bool:
    vecinos = np.concatenate([serie[a:i], serie[i + 1:b]])
    return bool(len(vecinos)) and serie[i] >= FACTOR_VECINDARIO * max(float(np.median(vecinos)), 0.02)


def _en_rampa(luma: np.ndarray, i: int, radio: int = 3) -> bool:
    """True si el frame i está en medio de un fundido: la luminancia sube o
    baja sin pausa varios frames antes y después. Dentro de un plano (aunque
    sea oscuro y con cámara en mano) el ruido rompe la monotonía."""
    a, b = i - radio, i + radio
    if a < 0 or b >= len(luma):
        return False
    pasos = np.diff(luma[a:b + 1])
    if np.any(np.abs(pasos) < 0.3):
        return False
    signos = np.sign(pasos)
    return bool(np.all(signos == signos[0]))


def construir_planos(senal: SenalVideo, cortes: list[int]) -> list[Plano]:
    bordes = [0, *cortes, senal.n_frames]
    planos = []
    for a, b in zip(bordes[:-1], bordes[1:]):
        luma = float(np.median(senal.luma[a:b]))
        planos.append(Plano(
            inicio=a / senal.fps, fin=b / senal.fps,
            frame_inicio=a, frame_fin=b,
            luma=luma,
            saturacion=float(np.median(senal.saturacion[a:b])),
            color=tuple(int(v) for v in np.median(senal.color[a:b], axis=0)),
            negro=luma < LUMA_NEGRO,
            composicion=composicion_plano(senal, a, b),
        ))
    return planos


# ----------------------------- composición -------------------------------
# Mosaicos (tríptico, díptico) y barras negras. Los editores dividen el
# cuadro en fracciones simples, así que solo se buscan bordes ahí: eso evita
# confundir un horizonte o una baldosa con la división entre paneles.

FRACCIONES = (1 / 4, 1 / 3, 1 / 2, 2 / 3, 3 / 4)
UMBRAL_SALTO = 10          # salto de gris entre filas vecinas para contar
COBERTURA_FUERTE = 0.80    # fracción del ancho que cruza un borde seguro
COBERTURA_PAREJA = 0.50    # basta esto si su pareja (1/3 ↔ 2/3) es segura
CORRELACION_MAXIMA = 0.30  # filas a ambos lados de un borde real no se parecen
                           # (un tablero de auto, recto y de lado a lado, da ~0.4)
FRAMES_COMPOSICION = 9


def _medir_borde(grises: list[np.ndarray], fraccion: float) -> tuple[float, float]:
    """(cobertura, correlación) medianas en la fila de esa fracción (±2 filas)."""
    alto = grises[0].shape[0]
    y0 = round(fraccion * alto)
    mejor_cob, mejor_cor = 0.0, 1.0
    for y in range(max(1, y0 - 2), min(alto - 3, y0 + 2)):
        cob, cor = [], []
        for g in grises:
            g = g.astype(np.float32)
            cob.append(float((np.abs(g[y + 1] - g[y]) > UMBRAL_SALTO).mean()))
            arriba, abajo = g[y - 1], g[y + 2]
            if arriba.std() > 1 and abajo.std() > 1:
                cor.append(float(np.corrcoef(arriba, abajo)[0, 1]))
            else:
                # Fila plana (p. ej. barra negra contra imagen): sin correlación medible.
                cor.append(0.0 if abs(arriba.mean() - abajo.mean()) > UMBRAL_SALTO else 1.0)
        mejor_cob = max(mejor_cob, float(np.median(cob)))
        mejor_cor = min(mejor_cor, float(np.median(cor)))
    return mejor_cob, mejor_cor


def composicion_plano(senal: SenalVideo, a: int, b: int) -> dict:
    """Paneles visibles del plano y barras negras."""
    if not senal.grises:
        return {}
    idx = sorted(set(np.linspace(a, b - 1, FRAMES_COMPOSICION).astype(int).tolist()))
    grises = [senal.grises[i] for i in idx]
    medidas = {f: _medir_borde(grises, f) for f in FRACCIONES}
    seguros = {f for f, (cob, cor) in medidas.items()
               if cob >= COBERTURA_FUERTE and cor <= CORRELACION_MAXIMA}
    parejas = {1 / 3: 2 / 3, 2 / 3: 1 / 3, 1 / 4: 3 / 4, 3 / 4: 1 / 4}
    bordes = set(seguros)
    for f in seguros:
        p = parejas.get(f)
        if p is not None and medidas[p][0] >= COBERTURA_PAREJA:
            bordes.add(p)

    medio = grises[len(grises) // 2]
    alto = medio.shape[0]
    limites = [0.0, *sorted(bordes), 1.0]
    franjas = []
    for y0, y1 in zip(limites[:-1], limites[1:]):
        trozo = medio[int(y0 * alto):max(int(y0 * alto) + 1, int(y1 * alto))]
        franjas.append({"desde": round(y0, 3), "hasta": round(y1, 3),
                        "negra": bool(trozo.mean() < LUMA_NEGRO)})
    paneles = [f for f in franjas if not f["negra"]]
    return {
        "paneles": len(paneles),
        "barras_negras": len(franjas) - len(paneles),
        "franjas": franjas,
    }


def medir_fundido(luma: np.ndarray, fps: float, desde_el_final: bool = False) -> float:
    """Segundos de fundido desde/hacia negro en un extremo del video.

    Cuenta los frames que tarda la luminancia en pasar de "negro" al 85% del
    nivel estable del primer (o último) segundo con imagen. 0 si arranca
    (o termina) con imagen plena.
    """
    serie = luma[::-1] if desde_el_final else luma
    con_imagen = np.flatnonzero(serie >= LUMA_NEGRO)
    if len(con_imagen) == 0:
        return 0.0
    primero = int(con_imagen[0])
    ventana = serie[primero: primero + int(fps * 1.5)]
    estable = float(np.percentile(ventana, 90)) if len(ventana) else 0.0
    if estable <= LUMA_NEGRO * 1.5:
        return 0.0
    llegada = np.flatnonzero(serie[primero:] >= 0.85 * estable)
    fin = primero + (int(llegada[0]) if len(llegada) else 0)
    # Solo es fundido si hubo negro o rampa visible (> 3 frames).
    return round(fin / fps, 2) if fin > 3 else 0.0
