"""Motor del análisis cromático de película completa.

Pipeline: muestreo uniforme de frames → recorte automático de letterbox →
barcode + paletas k-means (global y por actos) → analisis.json.

Origen: prototipo color_de_cine.py (validado jul-2026), robustecido para
películas reales: barras negras fuera, créditos opcionalmente fuera,
progreso visible y errores con nombre.
"""

from __future__ import annotations

import colorsys
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from rich.progress import Progress
from sklearn.cluster import KMeans

N_COLORES_GLOBAL = 5      # colores de la paleta principal
N_COLORES_ACTO = 4        # colores por acto
MUESTRAS_OBJETIVO = 600   # frames a muestrear en toda la película
ESCALA_FRAME = 120        # ancho al que se reduce cada frame para el k-means
UMBRAL_BARRA = 18         # luminancia mediana bajo la cual una fila/columna es "barra"
RECORTE_MAXIMO = 0.40     # nunca recortar más de este 40% por lado (paracaídas)

SCHEMA_VERSION = "color-1"


@dataclass
class Muestreo:
    """Resultado del muestreo: frames chicos RGB + sus timestamps."""

    frames: list[np.ndarray]
    tiempos: list[float]
    duracion_seg: float
    recorte: dict


# ----------------------------- muestreo ----------------------------------


def muestrear_frames(
    ruta_video: Path,
    saltar_inicio: float = 0.0,
    saltar_fin: float = 0.0,
    progreso: Progress | None = None,
) -> Muestreo:
    """Extrae ~MUESTRAS_OBJETIVO frames repartidos uniformemente.

    saltar_inicio / saltar_fin: porcentaje (0-40) de la película a excluir
    por cada extremo — para dejar fuera logos de estudio y créditos, que
    contaminan la paleta con negros y blancos.
    """
    if not ruta_video.exists():
        raise FileNotFoundError(f"No existe el video: {ruta_video}")
    if not 0 <= saltar_inicio <= 40 or not 0 <= saltar_fin <= 40:
        raise ValueError("saltar_inicio/saltar_fin deben estar entre 0 y 40 (%).")

    cap = cv2.VideoCapture(str(ruta_video))
    if not cap.isOpened():
        raise RuntimeError(
            f"OpenCV no pudo abrir {ruta_video.name} — ¿códec soportado? "
            "(prueba remuxar a mp4 con ffmpeg si es un contenedor exótico)"
        )
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        if total <= 0:
            raise RuntimeError(f"El video no reporta frames ({ruta_video.name}).")

        # Ventana útil: fuera logos/créditos según los porcentajes pedidos.
        desde = int(total * saltar_inicio / 100)
        hasta = int(total * (1 - saltar_fin / 100))
        paso = max(1, (hasta - desde) // MUESTRAS_OBJETIVO)

        frames: list[np.ndarray] = []
        tiempos: list[float] = []
        indices = range(desde, hasta, paso)
        tarea = progreso.add_task("Muestreando frames", total=len(indices)) if progreso else None
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if ok:
                h = max(int(frame.shape[0] * ESCALA_FRAME / frame.shape[1]), 1)
                chico = cv2.resize(frame, (ESCALA_FRAME, h))
                frames.append(cv2.cvtColor(chico, cv2.COLOR_BGR2RGB))
                tiempos.append(idx / fps)
            if progreso and tarea is not None:
                progreso.advance(tarea)
    finally:
        cap.release()

    if len(frames) < 10:
        raise RuntimeError(
            f"Solo se leyeron {len(frames)} frames de {ruta_video.name}; "
            "el archivo puede estar dañado o el códec fallar en seeks."
        )

    recorte = detectar_recorte(frames)
    if recorte["aplicado"]:
        y0, y1, x0, x1 = recorte["y0"], recorte["y1"], recorte["x0"], recorte["x1"]
        frames = [f[y0:y1, x0:x1] for f in frames]

    return Muestreo(
        frames=frames,
        tiempos=tiempos,
        duracion_seg=total / fps,
        recorte=recorte,
    )


def detectar_recorte(frames: list[np.ndarray]) -> dict:
    """Detecta letterbox/pillarbox mirando TODA la muestra a la vez.

    Una fila (o columna) es barra si su luminancia MEDIANA a lo largo de
    todos los frames es casi negra: la mediana ignora los pocos frames
    donde una escena oscura o un fade podría confundir a un solo frame.
    """
    pila = np.stack(frames)  # (n, alto, ancho, 3)
    luma = pila.mean(axis=3)  # luminancia aproximada por píxel
    med_filas = np.median(luma.mean(axis=2), axis=0)     # una por fila
    med_columnas = np.median(luma.mean(axis=1), axis=0)  # una por columna

    alto, ancho = len(med_filas), len(med_columnas)
    y0 = int(np.argmax(med_filas > UMBRAL_BARRA))
    y1 = alto - int(np.argmax(med_filas[::-1] > UMBRAL_BARRA))
    x0 = int(np.argmax(med_columnas > UMBRAL_BARRA))
    x1 = ancho - int(np.argmax(med_columnas[::-1] > UMBRAL_BARRA))

    # Paracaídas: si "todo es barra" (película negra) o el recorte se pasa
    # del máximo razonable por lado, no se recorta nada.
    excesivo = (
        y0 >= y1
        or x0 >= x1
        or y0 > alto * RECORTE_MAXIMO
        or (alto - y1) > alto * RECORTE_MAXIMO
        or x0 > ancho * RECORTE_MAXIMO
        or (ancho - x1) > ancho * RECORTE_MAXIMO
    )
    if excesivo:
        return {"aplicado": False, "y0": 0, "y1": alto, "x0": 0, "x1": ancho}
    return {
        "aplicado": bool(y0 > 0 or y1 < alto or x0 > 0 or x1 < ancho),
        "y0": y0, "y1": y1, "x0": x0, "x1": x1,
    }


# ----------------------------- análisis ----------------------------------


def color_promedio(frame: np.ndarray) -> np.ndarray:
    return frame.reshape(-1, 3).mean(axis=0)


def paleta_kmeans(pixeles: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Los n colores dominantes ordenados por peso (descendente)."""
    km = KMeans(n_clusters=n, n_init=4, random_state=42)
    labels = km.fit_predict(pixeles)
    pesos = np.bincount(labels, minlength=n) / len(labels)
    orden = np.argsort(pesos)[::-1]
    return km.cluster_centers_[orden].astype(int), pesos[orden]


def temperatura_emocional(rgb) -> dict:
    """Clasifica un color en temperatura/energía (base de la narrativa)."""
    r, g, b = [c / 255.0 for c in rgb]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    grados = h * 360
    if s < 0.12:
        temp = "neutro"
    elif grados < 70 or grados >= 320:
        temp = "calido"
    elif 70 <= grados < 170:
        temp = "natural"  # verdes
    else:
        temp = "frio"
    energia = "alta" if s > 0.5 and v > 0.5 else ("baja" if v < 0.35 else "media")
    return {"temperatura": temp, "energia": energia,
            "hue": round(grados, 1), "saturacion": round(s, 2), "valor": round(v, 2)}


# ----------------------------- orquestación ------------------------------


def _entrada_color(c, p) -> dict:
    return {
        "rgb": [int(v) for v in c],
        "hex": "#{:02X}{:02X}{:02X}".format(*[int(v) for v in c]),
        "peso": round(float(p), 3),
        **temperatura_emocional(c),
    }


def analizar(muestreo: Muestreo, titulo: str) -> dict:
    """Corre paleta global, actos y línea de tiempo sobre un muestreo."""
    frames = muestreo.frames
    promedios = [color_promedio(f) for f in frames]

    pixeles = np.vstack([f.reshape(-1, 3) for f in frames])
    idx = np.random.default_rng(42).choice(
        len(pixeles), min(200_000, len(pixeles)), replace=False
    )
    colores, pesos = paleta_kmeans(pixeles[idx], N_COLORES_GLOBAL)

    tercio = len(frames) // 3
    paletas_actos = []
    for a in range(3):
        bloque = frames[a * tercio:(a + 1) * tercio] or frames[-tercio:]
        px = np.vstack([f.reshape(-1, 3) for f in bloque])
        idx = np.random.default_rng(a).choice(len(px), min(80_000, len(px)), replace=False)
        paletas_actos.append(paleta_kmeans(px[idx], N_COLORES_ACTO))

    datos = {
        "schema_version": SCHEMA_VERSION,
        "titulo": titulo,
        "muestras": len(frames),
        "duracion_seg": round(muestreo.duracion_seg, 1),
        "recorte": muestreo.recorte,
        "paleta_global": [_entrada_color(c, p) for c, p in zip(colores, pesos)],
        "actos": [
            {"acto": i + 1, "paleta": [_entrada_color(c, p) for c, p in zip(cs, ps)]}
            for i, (cs, ps) in enumerate(paletas_actos)
        ],
        "linea_de_tiempo": [
            {"t": round(t, 1), "rgb": [int(v) for v in c], **temperatura_emocional(c)}
            for t, c in zip(muestreo.tiempos, promedios)
        ],
    }
    # Los promedios crudos y las paletas van aparte para las tarjetas (no
    # se serializan: el JSON es el contrato, esto es materia prima interna).
    datos["_promedios"] = promedios
    datos["_paletas_actos"] = paletas_actos
    datos["_paleta_global"] = (colores, pesos)
    return datos


def guardar_json(datos: dict, ruta: Path) -> None:
    """Serializa el contrato público (sin los campos internos _*)."""
    publico = {k: v for k, v in datos.items() if not k.startswith("_")}
    ruta.write_text(json.dumps(publico, ensure_ascii=False, indent=2), encoding="utf-8")
