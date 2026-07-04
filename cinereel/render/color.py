"""Análisis cromático del clip. ÚNICA implementación (antes duplicada).

Mejora sobre el original: en vez de un solo frame (el primero, que suele
caer en negro por fades o fundidos), muestrea N frames distribuidos entre
el 10% y el 90% del clip y elige el cluster más saturado ponderado por
su tamaño (un color vibrante que además ocupa pantalla).
"""
from __future__ import annotations

import colorsys

import cv2
import numpy as np
from sklearn.cluster import KMeans

RGB = tuple[int, int, int]
FALLBACK: RGB = (235, 235, 235)


def vibrant_color(video_path: str, samples: int = 7, clusters: int = 5) -> RGB:
    cap = cv2.VideoCapture(video_path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        cap.release()
        return FALLBACK

    positions = np.linspace(0.10, 0.90, samples)
    pixels = []
    for pos in positions:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * pos))
        ok, frame = cap.read()
        if not ok:
            continue
        small = cv2.resize(frame, (80, 80)).reshape(-1, 3)
        pixels.append(small)
    cap.release()

    if not pixels:
        return FALLBACK

    px = np.vstack(pixels).astype(np.float32)
    # Descarta casi-negros y casi-blancos (no son "color de la escena").
    mask = (px.max(axis=1) > 40) & (px.min(axis=1) < 240)
    px = px[mask]
    if len(px) < clusters:
        return FALLBACK

    km = KMeans(n_clusters=clusters, n_init=10, random_state=42)
    labels = km.fit_predict(px)
    counts = np.bincount(labels, minlength=clusters)

    best, best_score = FALLBACK, -1.0
    for i, center in enumerate(km.cluster_centers_):
        b, g, r = center
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        weight = counts[i] / len(px)
        score = s * (0.5 + 0.5 * weight)  # saturación con premio por área
        if score > best_score:
            best_score = score
            # Empuje a zona legible: brillo mínimo alto, saturación acotada.
            v2, s2 = max(v, 0.80), min(s, 0.80)
            r2, g2, b2 = colorsys.hsv_to_rgb(h, s2, v2)
            best = (int(r2 * 255), int(g2 * 255), int(b2 * 255))
    return best
