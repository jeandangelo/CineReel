"""Combina el análisis visual y el de audio en una receta de montaje.

La receta responde las preguntas de dirección que nos hicimos a ojo con el
edit de Sombre:
  - ¿Cuántos planos y de qué duración? ¿Son uniformes (montaje métrico)?
  - ¿Los cortes caen sobre el pulso de la música (montaje rítmico)?
    ¿Cada cuántos beats?
  - ¿Abre y cierra con fundido? ¿Cuánto dura?
  - ¿Qué luz y qué paleta tiene? ¿Evoluciona a lo largo del edit?
Y propone cómo llevarlo a CineReel (tema y parámetros del manifiesto).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.cluster import KMeans

from ..paleta.analisis import temperatura_emocional
from . import audio as audio_mod
from . import video as video_mod

SCHEMA_VERSION = "receta-1"
TOLERANCIA_BEAT = 0.07     # s; un corte "cae en el beat" si está a menos de esto
CV_METRICO = 0.20          # coeficiente de variación bajo el cual el montaje es métrico
N_COLORES = 5


def _hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*[int(v) for v in rgb])


def _r(x: float, d: int = 3) -> float:
    return round(float(x), d)


def estadisticas_duraciones(duraciones: list[float]) -> dict:
    d = np.array(duraciones, dtype=float)
    media = float(d.mean())
    return {
        "n": len(d),
        "media": _r(media),
        "mediana": _r(np.median(d)),
        "minima": _r(d.min()),
        "maxima": _r(d.max()),
        "desvio": _r(d.std()),
        "cv": _r(d.std() / media if media > 0 else 0.0),
    }


def alineacion_con_beats(cortes: list[float], beats: np.ndarray, periodo: float) -> dict:
    """Qué fracción de cortes cae en un beat, contra lo esperable por azar."""
    if not len(cortes) or not len(beats):
        return {"fraccion": 0.0, "azar": 0.0, "desfase_mediano": None}
    cortes_a = np.array(cortes)
    dist = np.abs(cortes_a[:, None] - beats[None, :])
    cercano = dist.min(axis=1)
    signo = (cortes_a - beats[dist.argmin(axis=1)])
    azar = min(1.0, 2 * TOLERANCIA_BEAT / periodo)
    # Fase de cada corte dentro del beat (0 = en el beat, 0.5 = a contratiempo)
    # y cuán concentradas están (longitud del vector medio, 0-1). Un editor
    # puede cortar siempre "en el y" del compás: no cae en el beat pero está
    # igual de amarrado a la grilla. Al azar, la concentración ronda 1/√n.
    fases = ((cortes_a - beats[0]) / periodo) % 1.0
    vector = np.exp(2j * np.pi * fases).mean()
    return {
        "fraccion": _r((cercano <= TOLERANCIA_BEAT).mean()),
        "azar": _r(azar),
        # Positivo = el corte llega DESPUÉS del beat.
        "desfase_mediano": _r(np.median(signo)),
        "concentracion_fase": _r(abs(vector)),
        "fase_media": _r((np.angle(vector) / (2 * np.pi)) % 1.0, 2),
    }


def alineacion_con_ataques(cortes: list[float], ataques: np.ndarray, duracion: float) -> dict:
    """Qué fracción de cortes cae sobre un ACENTO de la música (golpe, nota,
    entrada de un instrumento), aunque no esté en la grilla del tempo. Muchos
    editores cortan "a oído" sobre los acentos, no sobre el metrónomo."""
    if not len(cortes) or not len(ataques) or duracion <= 0:
        return {"fraccion": 0.0, "azar": 0.0}
    cercano = np.abs(np.array(cortes)[:, None] - ataques[None, :]).min(axis=1)
    densidad = len(ataques) / duracion
    return {
        "fraccion": _r((cercano <= TOLERANCIA_BEAT).mean()),
        "azar": _r(min(1.0, 2 * TOLERANCIA_BEAT * densidad)),
    }


CONCENTRACION_MINIMA = 0.6   # fase de corte "amarrada" a la grilla del tempo


def _significativa(al: dict | None) -> bool:
    if not al:
        return False
    if al["fraccion"] >= max(0.5, 2 * al["azar"]):
        return True
    return al.get("concentracion_fase", 0.0) >= CONCENTRACION_MINIMA


def clasificar(cv: float, alineacion: dict | None, acentos: dict | None = None) -> dict:
    """métrico / rítmico / libre (pueden coexistir: métrico sobre el pulso).
    Rítmico = los cortes caen en la grilla del tempo O sobre los acentos."""
    metrico = cv < CV_METRICO
    ritmico = _significativa(alineacion) or _significativa(acentos)
    if metrico and ritmico:
        tipo, lectura = "metrico_sobre_pulso", (
            "Planos de duración casi igual y cortes sobre el beat: un metrónomo que "
            "además respira con la música.")
    elif metrico:
        tipo, lectura = "metrico", (
            "Planos de duración casi igual, independientes del pulso: trance, liturgia "
            "(como el edit de Sombre).")
    elif ritmico:
        tipo, lectura = "ritmico", (
            "Duraciones variables pero los cortes siguen la música (beat, contratiempo o "
            "acentos): la música dicta el montaje.")
    else:
        tipo, lectura = "libre", (
            "Ni duración fija ni corte en beat: el montaje lo dicta el contenido de cada plano.")
    return {"tipo": tipo, "metrico": metrico, "ritmico": ritmico, "lectura": lectura}


def paleta_global(pixeles: list[np.ndarray]) -> list[dict]:
    if not pixeles:
        return []
    px = np.concatenate(pixeles).astype(np.float32)
    if len(px) > 40000:
        px = px[np.random.default_rng(42).choice(len(px), 40000, replace=False)]
    n = min(N_COLORES, len(np.unique(px.astype(np.uint8), axis=0)))
    km = KMeans(n_clusters=max(1, n), n_init=4, random_state=42).fit(px)
    pesos = np.bincount(km.labels_, minlength=n) / len(px)
    orden = np.argsort(pesos)[::-1]
    centros = [[int(round(float(v))) for v in c] for c in km.cluster_centers_]
    return [{"hex": _hex(centros[i]), "peso": _r(pesos[i]),
             **temperatura_emocional(centros[i])} for i in orden]


def evolucion(planos: list[video_mod.Plano], tercios: int = 3) -> list[dict]:
    """Luz y saturación por tercio del edit: ¿hay progresión (oscuro → claro)?"""
    if not planos:
        return []
    total = planos[-1].fin
    salida = []
    for k in range(tercios):
        a, b = total * k / tercios, total * (k + 1) / tercios
        sel = [p for p in planos if a <= (p.inicio + p.fin) / 2 < b and not p.negro]
        if not sel:
            continue
        salida.append({
            "tramo": f"{k + 1}/{tercios}",
            "luma": _r(np.mean([p.luma for p in sel]), 1),
            "saturacion": _r(np.mean([p.saturacion for p in sel]), 1),
            "duracion_media_plano": _r(np.mean([p.duracion for p in sel])),
        })
    return salida


def resumen_composicion(planos: list[video_mod.Plano]) -> dict:
    """Cuántos planos van en cada composición y cómo se alternan."""
    con_imagen = [p for p in planos if not p.negro and p.composicion]
    conteo: dict[str, int] = {}
    secuencia = []
    for p in con_imagen:
        n = p.composicion["paneles"]
        clave = {1: "completo", 2: "diptico", 3: "triptico"}.get(n, f"{n}_paneles")
        conteo[clave] = conteo.get(clave, 0) + 1
        secuencia.append(n)
    alternancias = sum(1 for x, y in zip(secuencia, secuencia[1:]) if x != y)
    return {
        "conteo": conteo,
        "secuencia_paneles": secuencia,
        # 1.0 = cambia de composición en cada corte; 0 = siempre la misma.
        "alternancia": _r(alternancias / max(1, len(secuencia) - 1), 2),
        "con_barras_negras": sum(1 for p in con_imagen if p.composicion["barras_negras"]),
    }


def sugerencia_cinereel(clase: dict, est: dict, fundidos: dict,
                        aud: audio_mod.AnalisisAudio | None, beats_por_plano: float | None,
                        composicion: dict | None = None) -> dict:
    """Traducción a parámetros de CineReel. Es una propuesta, no se aplica sola."""
    sug: dict = {"fade_in": fundidos["entrada"], "fade_out": fundidos["salida"]}
    if composicion and any(k != "completo" for k in composicion["conteo"]):
        sug["aviso_composicion"] = (
            "El edit usa mosaicos (varios paneles por cuadro). CineReel hoy no los "
            "compone y la invariante 1 (composición única sobre negro) lo impide: "
            "adoptarlo es una decisión de dirección, no un parámetro.")
    if clase["metrico"]:
        sug["theme"] = "trance"
        sug["cut_seconds"] = round(est["mediana"] / 0.05) * 0.05
        sug["nota"] = ("cut_seconds es la duración EN PANTALLA. Si el edit usa imagen "
                       "ralentizada, el material de origen por escena es cut_seconds × speed.")
    elif clase["ritmico"] and aud and beats_por_plano:
        sug["theme"] = None
        sug["cortar_cada_beats"] = beats_por_plano
        sug["tempo_bpm"] = aud.tempo_bpm
        sug["nota"] = ("Montaje rítmico: hoy CineReel no corta sobre beats. Sería un modo "
                       "nuevo del bloque music (cortes cuantizados a la grilla del tempo).")
    else:
        sug["theme"] = None
        sug["nota"] = "Montaje libre: el orden y duración los decide el manifiesto escena por escena."
    return sug


def analizar(ruta: Path, ffmpeg: str = "ffmpeg") -> dict:
    senal = video_mod.leer_senal(ruta)
    cortes_f = video_mod.detectar_cortes(senal)
    planos = video_mod.construir_planos(senal, cortes_f)
    aud = audio_mod.analizar(ruta, ffmpeg)

    con_imagen = [p for p in planos if not p.negro]
    # Primer y último plano suelen estar mutilados por fundidos o el loop:
    # las estadísticas de "ritmo" usan los planos interiores si hay suficientes.
    interiores = con_imagen[1:-1] if len(con_imagen) >= 5 else con_imagen
    est = estadisticas_duraciones([p.duracion for p in interiores] or [planos[0].duracion])
    cortes_s = [c / senal.fps for c in cortes_f]

    alin = acentos = None
    beats_por_plano = None
    if aud is not None and aud.pulso_marcado and len(aud.beats) >= 4:
        alin = alineacion_con_beats(cortes_s, aud.beats, aud.periodo)
        beats_por_plano = _r(est["mediana"] / aud.periodo, 2)
    if aud is not None:
        acentos = alineacion_con_ataques(cortes_s, aud.ataques, aud.duracion)
    clase = clasificar(est["cv"], alin, acentos)
    fundidos = {
        "entrada": video_mod.medir_fundido(senal.luma, senal.fps),
        "salida": video_mod.medir_fundido(senal.luma, senal.fps, desde_el_final=True),
    }

    receta = {
        "schema_version": SCHEMA_VERSION,
        "archivo": ruta.name,
        "video": {
            "duracion": _r(senal.n_frames / senal.fps, 2),
            "fps": _r(senal.fps, 3),
            "resolucion": [senal.ancho, senal.alto],
        },
        "montaje": {
            **clase,
            "planos": est,
            "cortes_por_minuto": _r(len(cortes_f) / (senal.n_frames / senal.fps) * 60, 1),
            "tramos_negro": sum(1 for p in planos if p.negro),
        },
        "fundidos": fundidos,
        "audio": None if aud is None else {
            "pulso_marcado": aud.pulso_marcado,
            "claridad_pulso": aud.claridad_pulso,
            # Sin pulso marcado el tempo es solo orientativo.
            "tempo_bpm": aud.tempo_bpm if aud.pulso_marcado else None,
            "beats": len(aud.beats) if aud.pulso_marcado else 0,
            "brillo_hz": aud.centroide_hz,
            "rango_dinamico_db": _r(np.percentile(aud.rms_db, 95) - np.percentile(aud.rms_db, 10), 1),
            "alineacion_cortes": alin,
            "cortes_en_acentos": acentos,
            "beats_por_plano": beats_por_plano,
        },
        "luz": {
            "luma_mediana": _r(np.median(senal.luma), 1),
            "saturacion_mediana": _r(np.median(senal.saturacion), 1),
            "evolucion": evolucion(planos),
        },
        "paleta": paleta_global(senal.pixeles_muestra),
        "composicion": resumen_composicion(planos),
        "sugerencia_cinereel": sugerencia_cinereel(clase, est, fundidos, aud, beats_por_plano,
                                                   resumen_composicion(planos)),
        "planos": [
            {"n": i + 1, "inicio": _r(p.inicio), "fin": _r(p.fin), "duracion": _r(p.duracion),
             "luma": _r(p.luma, 1), "saturacion": _r(p.saturacion, 1), "color": _hex(p.color),
             "negro": p.negro, "paneles": p.composicion.get("paneles"),
             "franjas": p.composicion.get("franjas")}
            for i, p in enumerate(planos)
        ],
    }
    # Para la línea de tiempo (no van al JSON).
    receta["_beats"] = aud.beats.tolist() if aud is not None and aud.pulso_marcado else []
    return receta


def guardar_json(receta: dict, ruta: Path) -> None:
    limpio = {k: v for k, v in receta.items() if not k.startswith("_")}
    ruta.write_text(json.dumps(limpio, ensure_ascii=False, indent=2), encoding="utf-8")
