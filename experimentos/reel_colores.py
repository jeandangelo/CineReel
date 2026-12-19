"""EXPERIMENTO — reel "Los colores de <película>" (dic-2026).

Prueba de formato inspirada en un reel de referencia ("The Colors of Call Me
by Your Name", ver `cinereel analizar`): intro tipográfica palabra por
palabra, trípticos (tres escenas apiladas) alternados con planos completos,
cortes cada ~2 beats y a CONTRATIEMPO.

La idea propia: las escenas no se eligen a mano sino por COLOR. Cada
fotograma muestreado pasa por k-means (el mismo motor que tiñe las placas de
CineReel), se clasifica en una familia de color y se le asocia un
sentimiento (solo en plan.json: el reel no lleva texto fuera de la intro);
cada tríptico junta escenas distintas que comparten color.

Está FUERA del paquete a propósito: el tríptico rompe la invariante 1
(composición única) y recorta el cuadro original. Si el formato se aprueba,
se integra como corresponde (geometry.py / graph.py / tema propio).

Uso (desde la raíz de CineReel):
  uv run python experimentos/reel_colores.py \\
      --pelicula "X:/Peliculas/Hero.2002.DC.1080p.BluRay.mp4" \\
      --frames "C:/CineReel/prueba_colores/frames" \\
      --musica "C:/CineReel/audio/dam_keeper_the_cloud.mp3" \\
      --titulo "HERO" --salida "C:/CineReel/prueba_colores/reel"

Los frames se esperan como t_SSSSSS.jpg (segundo de la película).
"""

from __future__ import annotations

import argparse
import colorsys
import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from sklearn.cluster import KMeans

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cinereel import config  # noqa: E402
from cinereel.referencia import audio as audio_mod  # noqa: E402

ANCHO, ALTO, FPS = 1080, 1920, 24
PANEL_ALTO = ALTO // 3          # 640: cada panel del tríptico

# Familias de color → sentimiento asociado. Para Hero coinciden con su
# código cromático (rojo = pasión y celos, azul = melancolía, blanco = la
# verdad, verde = la memoria, ámbar = la furia del bosque amarillo).
FAMILIAS = {
    "rojo":   {"hue": [(0, 15), (340, 360)], "sentimiento": "pasión"},
    "ambar":  {"hue": [(15, 50)],            "sentimiento": "furia"},
    "verde":  {"hue": [(70, 170)],           "sentimiento": "memoria"},
    "azul":   {"hue": [(170, 260)],          "sentimiento": "melancolía"},
    "violeta": {"hue": [(260, 340)],         "sentimiento": "misterio"},
    "blanco": {"hue": [],                    "sentimiento": "verdad"},
}
# Duración objetivo de cada plano, en segundos y en ciclo; se cuantiza al
# beat más cercano de la música. La referencia va a ~1,1 s; la versión
# pausada (aprobada en la prueba de Hero) a ~3,4-4,5 s. Va en segundos y no
# en beats para que un slowed (que divide el tempo) no duplique los planos.
PATRON_SEGUNDOS = [3.4, 3.4, 4.5]
SEPARACION_MIN = 60.0           # s entre escenas elegidas (que no se repita la toma)
MARGEN_TOMA = 4.0               # s alrededor del fotograma para buscar los cortes de la película


@dataclass
class Fotograma:
    t: float
    ruta: str
    color: tuple[int, int, int]      # color dominante (k-means)
    hue: float
    sat: float
    val: float
    luma: float
    pureza: float                    # peso del color dominante × saturación
    familia: str | None
    cara_x: float | None = None      # x relativa del rostro más grande
    cara_area: float = 0.0
    extra: dict = field(default_factory=dict)


# ----------------------------- análisis ----------------------------------


def _familia(hue: float, sat: float, val: float) -> str | None:
    if val < 0.22:
        return None                                  # oscuro: no define color
    if sat < 0.16:
        return "blanco" if val > 0.62 else None      # gris apagado: fuera
    for nombre, f in FAMILIAS.items():
        if any(a <= hue < b for a, b in f["hue"]):
            return nombre
    return None


def _detector_caras():
    modelo = config.resolve("assets/models/face_detection_yunet_2023mar.onnx")
    if not Path(modelo).exists():
        return None
    return cv2.FaceDetectorYN.create(str(modelo), "", (320, 136), score_threshold=0.6)


def analizar_fotograma(ruta: Path, detector) -> Fotograma | None:
    m = re.search(r"t_(\d+)", ruta.stem)
    if not m:
        return None
    img = Image.open(ruta).convert("RGB")
    chico = np.asarray(img.resize((80, max(1, round(80 * img.height / img.width)))))
    px = chico.reshape(-1, 3).astype(np.float32)
    km = KMeans(n_clusters=3, n_init=2, random_state=0).fit(px)
    pesos = np.bincount(km.labels_, minlength=3) / len(px)
    # Dominante = el de más peso × saturación, ignorando los casi negros
    # (letterbox, sombras): definen la luz, no el color de la escena.
    mejor, mejor_score, info = None, -1.0, None
    for c, p in zip(km.cluster_centers_, pesos):
        h, s, v = colorsys.rgb_to_hsv(*(c / 255.0))
        if v < 0.12:
            continue
        score = float(p) * (0.25 + float(s))
        if score > mejor_score:
            mejor, mejor_score, info = c, score, (float(h) * 360, float(s), float(v), float(p))
    if mejor is None:
        return None
    hue, sat, val, peso = info
    f = Fotograma(
        t=float(m.group(1)), ruta=str(ruta),
        color=tuple(int(x) for x in mejor), hue=round(hue, 1), sat=round(sat, 3),
        val=round(val, 3), luma=round(float(chico.mean()), 1),
        pureza=round(float(peso * sat if sat >= 0.16 else peso * 0.3 * val), 4),
        familia=_familia(hue, sat, val),
    )
    if detector is not None:
        bgr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
        detector.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, caras = detector.detect(bgr)
        if caras is not None and len(caras):
            x, _, w, h = max(caras, key=lambda c: float(c[2]) * float(c[3]))[:4]
            f.cara_x = round(float(x + w / 2) / bgr.shape[1], 3)
            f.cara_area = round(float(w * h) / (bgr.shape[0] * bgr.shape[1]), 4)
    return f


# ----------------------------- selección ---------------------------------


def _lejos(t: float, usados: list[float], separacion: float) -> bool:
    return all(abs(t - u) >= separacion for u in usados)


def seleccionar(fotos: list[Fotograma], n_grupos: int = 4,
                separacion: float = SEPARACION_MIN) -> list[dict]:
    """Elige n familias y, por familia: tríptico, completo, tríptico.
    Paisaje/ambiente al tríptico (sin rostro grande); rostros al completo."""
    por_familia: dict[str, list[Fotograma]] = {}
    for f in fotos:
        if f.familia:
            por_familia.setdefault(f.familia, []).append(f)
    # Peso de la familia en la película: cuántos fotogramas y cuán puros.
    ranking = sorted(por_familia, key=lambda k: -sum(x.pureza for x in por_familia[k]))
    elegidas = [k for k in ranking if len(por_familia[k]) >= 8][:n_grupos]
    # Orden narrativo: según dónde aparece cada color en la película.
    elegidas.sort(key=lambda k: float(np.median([x.t for x in por_familia[k]])))

    usados: list[float] = []
    grupos = []
    for fam in elegidas:
        cand = sorted(por_familia[fam], key=lambda x: -x.pureza)
        sin_cara = [c for c in cand if c.cara_area < 0.02]
        con_cara = sorted([c for c in cand if c.cara_area >= 0.01], key=lambda x: -x.cara_area * x.pureza)

        def tomar(lista, n):
            out = []
            for c in lista:
                if len(out) == n:
                    break
                if _lejos(c.t, usados, separacion):
                    out.append(c)
                    usados.append(c.t)
            return out

        respaldo = list(usados)
        t1 = tomar(sin_cara or cand, 3)
        if len(t1) < 3:
            t1 += tomar([c for c in cand if c not in t1], 3 - len(t1))
        comp = tomar(con_cara or cand, 1) or tomar(cand, 1)
        t2 = tomar(sin_cara or cand, 3)
        if len(t2) < 3:
            t2 += tomar([c for c in cand if c not in t2], 3 - len(t2))
        if len(t1) < 3 or not comp:
            usados[:] = respaldo          # el grupo no se arma: libera sus escenas
            continue
        acento = np.median([c.color for c in t1 + comp], axis=0).astype(int).tolist()
        grupos.append({
            "familia": fam, "sentimiento": FAMILIAS[fam]["sentimiento"], "acento": acento,
            "planos": [
                {"tipo": "triptico", "escenas": t1},
                {"tipo": "completo", "escenas": comp},
                *([{"tipo": "triptico", "escenas": t2}] if len(t2) == 3 else []),
            ],
        })
    return grupos


# ----------------------------- tiempos -----------------------------------


def grilla_de_cortes(musica: Path, inicio_musica: float, n_planos: int, intro: float,
                     ffmpeg: str, segundos: list[float], beats: list[int] | None = None
                     ) -> tuple[list[float], dict]:
    """Instantes de corte (s desde el inicio del reel) a contratiempo."""
    tmp = musica.parent / f"_{musica.stem}_recorte.wav"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", str(inicio_musica), "-i", str(musica),
                    "-t", "90", "-ac", "1", str(tmp)], check=True)
    try:
        aud = audio_mod.analizar(tmp, ffmpeg)
    finally:
        tmp.unlink(missing_ok=True)
    if aud is None or not aud.pulso_marcado:
        periodo = 0.56      # sin pulso: ~107 BPM como el reel de referencia
        fase0 = 0.0
        info = {"tempo_bpm": None, "pulso": False}
    else:
        periodo, fase0 = aud.periodo, float(aud.beats[0])
        info = {"tempo_bpm": aud.tempo_bpm, "pulso": True}
    contratiempo = fase0 + periodo / 2
    # Primer corte: el contratiempo más cercano a la duración pedida de intro.
    k0 = max(1, round((intro - contratiempo) / periodo))
    cortes = [contratiempo + k0 * periodo]
    for i in range(n_planos):
        if beats:
            n = beats[i % len(beats)]
        else:
            n = max(1, round(segundos[i % len(segundos)] / periodo))
        cortes.append(cortes[-1] + n * periodo)
    info["periodo"] = round(periodo, 4)
    return cortes, info


# ----------------------------- render ------------------------------------


def _ff(ffmpeg: str, *args: str) -> None:
    subprocess.run([ffmpeg, "-y", "-v", "error", *args], check=True)


def _crop_x(cara_x: float | None, ancho_escalado: int, ancho_salida: int) -> int:
    centro = (cara_x if cara_x is not None else 0.5) * ancho_escalado
    return int(min(max(0, centro - ancho_salida / 2), ancho_escalado - ancho_salida))


def _duracion(ffprobe: str, ruta: Path) -> float:
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(ruta)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def ajustar_a_toma(ffmpeg: str, pelicula: Path, t: float, dur: float, tmp: Path) -> float:
    """Inicio del clip para que [inicio, inicio+dur] quede dentro de UNA toma.

    Baja una ventana chica (320 px) de ±MARGEN_TOMA alrededor del fotograma,
    detecta los cortes reales con el analizador de referencia y elige el
    tramo sin cortes que contiene t (o el más cercano si la toma es corta).
    """
    from cinereel.referencia import video as video_mod

    desde = max(0.0, t - MARGEN_TOMA)
    largo = dur + 2 * MARGEN_TOMA
    ventana = tmp / f"_ventana_{int(t)}.mp4"
    try:
        _ff(ffmpeg, "-ss", f"{desde:.3f}", "-i", str(pelicula), "-t", f"{largo:.3f}", "-an",
            "-vf", "scale=320:-2", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", str(ventana))
        senal = video_mod.leer_senal(ventana)
        cortes = [desde + c / senal.fps for c in video_mod.detectar_cortes(senal)]
    except (subprocess.CalledProcessError, RuntimeError):
        return max(0.0, t - 0.25)
    finally:
        ventana.unlink(missing_ok=True)
    bordes = [desde, *cortes, desde + largo]
    tomas = list(zip(bordes[:-1], bordes[1:]))
    # La toma que contiene t; si alcanza, centra el clip en t dentro de ella.
    for a, b in tomas:
        if a <= t < b:
            if b - a >= dur:
                inicio = min(max(a + 0.05, t - dur / 3), b - dur - 0.05)
                return max(a, inicio)
            break
    # Toma demasiado corta: la toma más larga de la ventana que entre entera.
    largas = [(a, b) for a, b in tomas if b - a >= dur + 0.1]
    if largas:
        a, b = min(largas, key=lambda ab: abs((ab[0] + ab[1]) / 2 - t))
        return a + (b - a - dur) / 2
    # Ninguna entra: empieza en el corte que abre la toma de t.
    return next((a for a, b in tomas if a <= t < b), max(0.0, t - 0.25))


def extraer_clip(ffmpeg: str, pelicula: Path, f: Fotograma, dur: float, alto: int,
                 fuente_wh: tuple[int, int], destino: Path, frames: int | None = None,
                 inicio: float | None = None) -> None:
    """Clip de `dur` s desde el fotograma, escalado a `alto` px y recortado a
    1080 de ancho centrado en el rostro (o al centro)."""
    w, h = fuente_wh
    ancho_esc = int(round(w * alto / h / 2) * 2)
    x = _crop_x(f.cara_x, ancho_esc, ANCHO)
    ss = inicio if inicio is not None else max(0.0, f.t - 0.25)
    _ff(ffmpeg, "-ss", f"{ss:.3f}", "-i", str(pelicula), "-t", f"{dur + 0.1:.3f}",
        "-an", "-vf", f"scale={ancho_esc}:{alto}:flags=lanczos,crop={ANCHO}:{alto}:{x}:0,fps={FPS},setsar=1",
        *(["-frames:v", str(frames)] if frames else []),
        "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", str(destino))


def _fuente(ruta_cfg: str, respaldo: list[str], tam: int, variacion: str | None = None):
    for r in [str(config.resolve(ruta_cfg)), *respaldo]:
        if r and Path(r).exists():
            fnt = ImageFont.truetype(r, tam)
            if variacion:
                try:
                    fnt.set_variation_by_name(variacion)
                except Exception:  # fuente no variable: se usa tal cual
                    pass
            return fnt
    return ImageFont.load_default()


def capas_intro(titulo: str, acento: tuple[int, int, int], carpeta: Path, fuentes: dict) -> list[Path]:
    """PNG transparentes 1080x1920: 'LOS', 'LOS COLORES', 'LOS COLORES DE',
    y finalmente el título en el color acento (k-means de la película)."""
    palabras = ["LOS", "COLORES", "DE"]
    f_txt = _fuente(fuentes["info"], fuentes["respaldo_info"], 92, "Bold")
    f_tit = _fuente(fuentes["titulo"], fuentes["respaldo_titulo"], 170, "Bold")
    rutas = []
    for n in range(1, len(palabras) + 2):
        img = Image.new("RGBA", (ANCHO, ALTO), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        y = 620
        for i, p in enumerate(palabras[:n]):
            bw = d.textbbox((0, 0), p, font=f_txt)
            d.text(((ANCHO - (bw[2] - bw[0])) / 2, y), p, font=f_txt, fill=(255, 255, 255, 255),
                   stroke_width=3, stroke_fill=(0, 0, 0, 140))
            y += 108
        if n == len(palabras) + 1:
            bw = d.textbbox((0, 0), titulo, font=f_tit)
            d.text(((ANCHO - (bw[2] - bw[0])) / 2, y + 10), titulo, font=f_tit, fill=(*acento, 255),
                   stroke_width=5, stroke_fill=(0, 0, 0, 170))
        ruta = carpeta / f"intro_{n}.png"
        img.save(ruta)
        rutas.append(ruta)
    return rutas


def _aclarar(rgb, minimo_v=0.75, max_s=1.0):
    """El acento se usa como color de letra: se sube el brillo (y se baja la
    saturación si hace falta) para que lea sobre su propia escena, que es
    del mismo tono."""
    h, s, v = colorsys.rgb_to_hsv(*[c / 255 for c in rgb])
    r, g, b = colorsys.hsv_to_rgb(h, min(max_s, s * 1.1), max(v, minimo_v))
    return (int(r * 255), int(g * 255), int(b * 255))


def hoja_de_contacto(grupos: list[dict], ruta: Path) -> None:
    """Panel de control: por grupo, sus escenas con color y sentimiento."""
    filas = sum(1 for _ in grupos)
    img = Image.new("RGB", (1400, 40 + 230 * filas), (12, 12, 14))
    d = ImageDraw.Draw(img)
    for gi, g in enumerate(grupos):
        y = 20 + gi * 230
        d.rectangle([20, y, 60, y + 200], fill=tuple(g["acento"]))
        d.text((70, y), f"{g['familia']} · {g['sentimiento']}", fill=(230, 230, 230))
        x = 70
        for p in g["planos"]:
            for e in p["escenas"]:
                th = Image.open(e.ruta).convert("RGB")
                th.thumbnail((200, 180))
                img.paste(th, (x, y + 18))
                d.text((x, y + 18 + th.height + 2), f"{p['tipo'][0].upper()} {int(e.t // 60)}:{int(e.t % 60):02d}",
                       fill=(150, 150, 150))
                x += th.width + 6
            x += 14
    img.save(ruta)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pelicula", type=Path, required=True)
    ap.add_argument("--frames", type=Path, required=True)
    ap.add_argument("--musica", type=Path, required=True)
    ap.add_argument("--musica-inicio", type=float, default=0.0)
    ap.add_argument("--musica-velocidad", type=float, default=1.0,
                    help="<1 = slowed (velocidad y tono juntos, como el edit de Sombre); ej. 0.5")
    ap.add_argument("--titulo", required=True)
    ap.add_argument("--salida", type=Path, required=True)
    ap.add_argument("--intro", type=float, default=4.5, help="segundos aproximados de intro")
    ap.add_argument("--segundos", default=",".join(map(str, PATRON_SEGUNDOS)),
                    help="duración objetivo por plano, en ciclo (ej. 1.1,1.1,1.7 = ritmo de la referencia)")
    ap.add_argument("--beats", default="", help="alternativa exacta: beats por plano, en ciclo")
    ap.add_argument("--fundido", type=float, default=1.2, help="fundido de entrada y salida (s)")
    ap.add_argument("--grupos", type=int, default=4)
    ap.add_argument("--separacion", type=float, default=SEPARACION_MIN,
                    help="segundos mínimos entre escenas elegidas")
    ap.add_argument("--solo-plan", action="store_true", help="analiza y elige, sin extraer ni renderizar")
    ap.add_argument("--fuente-titulo", default="", help="respaldo si falta la de config.toml")
    ap.add_argument("--fuente-info", default="")
    a = ap.parse_args()

    cfg = config.load()
    ffmpeg, ffprobe = cfg["paths"]["ffmpeg"], cfg["paths"]["ffprobe"]
    a.salida.mkdir(parents=True, exist_ok=True)
    tmp = a.salida / "_tmp"
    tmp.mkdir(exist_ok=True)
    if not 0 < a.musica_velocidad <= 1:
        sys.exit("--musica-velocidad debe estar entre 0 y 1")
    if a.musica_velocidad < 1:
        # Slowed con la MISMA cadena del tema trance (asetrate + aresample,
        # nunca atempo). El loudnorm va después, en la mezcla final.
        from cinereel.render.audio import slowed_chain
        lenta = tmp / "musica_slowed.wav"
        _ff(ffmpeg, "-ss", str(a.musica_inicio), "-i", str(a.musica), "-vn",
            "-af", slowed_chain(a.musica_velocidad), str(lenta))
        print(f"Música slowed al {a.musica_velocidad:.0%}: {_duracion(ffprobe, lenta):.1f}s")
        a.musica, a.musica_inicio = lenta, 0.0
    fuentes = {"titulo": cfg["fonts"]["titulo"], "info": cfg["fonts"]["info"],
               "respaldo_titulo": [a.fuente_titulo, "C:/Windows/Fonts/georgiab.ttf",
                                   "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"],
               "respaldo_info": [a.fuente_info, "C:/Windows/Fonts/arialbd.ttf",
                                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]}

    # 1. k-means por fotograma.
    detector = _detector_caras()
    rutas = sorted(a.frames.glob("t_*.jpg"))
    if not rutas:
        sys.exit(f"No hay fotogramas t_*.jpg en {a.frames}")
    print(f"Analizando {len(rutas)} fotogramas...")
    fotos = [f for f in (analizar_fotograma(r, detector) for r in rutas) if f]
    conteo: dict[str, int] = {}
    for f in fotos:
        conteo[f.familia or "-"] = conteo.get(f.familia or "-", 0) + 1
    print("Familias:", json.dumps(conteo, ensure_ascii=False))

    # 2. Selección por color.
    grupos = seleccionar(fotos, a.grupos, a.separacion)
    if not grupos:
        sys.exit("No alcanzaron los fotogramas para armar ningún grupo de color.")
    hoja_de_contacto(grupos, a.salida / "plan.png")
    planos = [p for g in grupos for p in g["planos"]]

    # 3. Tiempos sobre la música.
    segundos = [float(x) for x in a.segundos.split(",") if x.strip()]
    beats = [int(x) for x in a.beats.split(",") if x.strip()] or None
    cortes, info_musica = grilla_de_cortes(a.musica, a.musica_inicio, len(planos), a.intro, ffmpeg,
                                           segundos, beats)
    largo_musica = _duracion(ffprobe, a.musica) - a.musica_inicio
    if cortes[-1] > largo_musica:
        print(f"⚠ El reel ({cortes[-1]:.1f}s) es más largo que la música ({largo_musica:.1f}s); "
              "se recortan planos del final.")
        while len(cortes) > 2 and cortes[-1] > largo_musica:
            cortes.pop()
            planos.pop()
        # Quita también los planos sobrantes de los grupos.
        n = len(planos)
        for g in grupos:
            g["planos"] = g["planos"][:max(0, n)]
            n -= len(g["planos"])
        grupos = [g for g in grupos if g["planos"]]
    # Cada segmento dura un número ENTERO de frames calculado desde los cortes
    # acumulados: si cada uno redondeara por su cuenta, el error se suma y a
    # los 20 s los cortes ya no caen a contratiempo.
    bordes = [0] + [round(c * FPS) for c in cortes]
    n_frames = [b - x for x, b in zip(bordes[:-1], bordes[1:])]
    duraciones = [n / FPS for n in n_frames]
    total = bordes[-1] / FPS
    plan = {
        "titulo": a.titulo, "musica": {**info_musica, "archivo": str(a.musica), "inicio": a.musica_inicio},
        "familias": conteo, "duracion": round(total, 3),
        "grupos": [{**{k: v for k, v in g.items() if k != "planos"},
                    "planos": [{"tipo": p["tipo"], "escenas": [asdict(e) for e in p["escenas"]]}
                               for p in g["planos"]]} for g in grupos],
        "duraciones": [round(x, 3) for x in duraciones],
    }
    (a.salida / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Plan: {len(grupos)} colores, {len(planos)} planos + intro, {total:.1f}s "
          f"({info_musica.get('tempo_bpm') or 'sin pulso'} BPM)")
    if a.solo_plan:
        return

    # 4. Extraer clips (seeks cortos sobre la unidad: nunca lectura completa).
    r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0", str(a.pelicula)],
                       capture_output=True, text=True, check=True)
    fuente_wh = tuple(int(v) for v in r.stdout.strip().split(",")[:2])
    # Intro: el rostro más grande y puro del primer color que NO se use después.
    usados_t = {e.t for g in grupos for p in g["planos"] for e in p["escenas"]}
    fam0 = grupos[0]["familia"]
    libres = [f for f in fotos if f.familia == fam0 and _lejos(f.t, list(usados_t), a.separacion)]
    intro_escena = max(libres, key=lambda f: (f.cara_area > 0.01, f.cara_area * f.pureza, f.pureza),
                       default=grupos[0]["planos"][1]["escenas"][0])
    segmentos: list[Path] = []

    # Intro: plano completo + capas de texto palabra por palabra.
    # Título teñido con el acento k-means de la propia escena de intro (misma
    # regla que las placas de CineReel), aclarado para que lea sobre ella.
    acento_pelicula = _aclarar(tuple(intro_escena.color), minimo_v=1.0, max_s=0.45)
    base = tmp / "intro_base.mp4"
    extraer_clip(ffmpeg, a.pelicula, intro_escena, duraciones[0], ALTO, fuente_wh, base,
                 inicio=ajustar_a_toma(ffmpeg, a.pelicula, intro_escena.t, duraciones[0], tmp))
    capas = capas_intro(a.titulo, acento_pelicula, tmp, fuentes)
    d0 = duraciones[0]
    momentos = [0.35, 0.35 + d0 * 0.18, 0.35 + d0 * 0.36, 0.35 + d0 * 0.52]
    entradas = ["-i", str(base)]
    for c in capas:
        entradas += ["-i", str(c)]
    cadena, prev = [], "[0:v]"
    for i, t0 in enumerate(momentos):
        t1 = momentos[i + 1] if i + 1 < len(momentos) else d0 + 1
        out = f"[v{i}]"
        cadena.append(f"{prev}[{i + 1}:v]overlay=0:0:enable='between(t,{t0:.3f},{t1:.3f})'{out}")
        prev = out
    seg = tmp / "seg_00.mp4"
    _ff(ffmpeg, *entradas, "-filter_complex", ";".join(cadena), "-map", prev, "-frames:v", str(n_frames[0]),
        "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", str(seg))
    segmentos.append(seg)

    # Planos.
    idx = 1
    for g in grupos:
        for p in g["planos"]:
            dur = duraciones[idx]
            seg = tmp / f"seg_{idx:02d}.mp4"
            if p["tipo"] == "completo":
                e = p["escenas"][0]
                extraer_clip(ffmpeg, a.pelicula, e, dur, ALTO, fuente_wh, seg, frames=n_frames[idx],
                             inicio=ajustar_a_toma(ffmpeg, a.pelicula, e.t, dur, tmp))
            else:
                paneles = []
                for k, e in enumerate(p["escenas"]):
                    pp = tmp / f"panel_{idx:02d}_{k}.mp4"
                    extraer_clip(ffmpeg, a.pelicula, e, dur, PANEL_ALTO, fuente_wh, pp,
                                 inicio=ajustar_a_toma(ffmpeg, a.pelicula, e.t, dur, tmp))
                    paneles.append(pp)
                filtro = "[0:v][1:v][2:v]vstack=3,setsar=1[m]"
                salida_v = "[m]"
                entradas = [x for pp in paneles for x in ("-i", str(pp))]
                _ff(ffmpeg, *entradas, "-filter_complex", filtro, "-map", salida_v,
                    "-frames:v", str(n_frames[idx]),
                    "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", str(seg))
            segmentos.append(seg)
            idx += 1

    # 5. Unir video + música, con fundido de entrada y salida (más largo al cerrar).
    lista = tmp / "lista.txt"
    lista.write_text("".join(f"file '{s.resolve().as_posix()}'\n" for s in segmentos), encoding="utf-8")
    final = a.salida / f"colores_{a.titulo.lower().replace(' ', '_')}.mp4"
    lufs = cfg["audio"]["lufs"]
    _ff(ffmpeg, "-f", "concat", "-safe", "0", "-i", str(lista),
        "-ss", str(a.musica_inicio), "-i", str(a.musica),
        "-filter_complex",
        f"[1:a]atrim=0:{total:.4f},asetpts=N/SR/TB,loudnorm=I={lufs}:TP=-1.0:LRA=11,"
        f"afade=t=in:d={a.fundido:.2f},afade=t=out:st={max(0.0, total - a.fundido * 1.5):.3f}:"
        f"d={a.fundido * 1.5:.2f}[a];"
        f"[0:v]fade=t=in:d={a.fundido:.2f},fade=t=out:st={max(0.0, total - a.fundido * 1.5):.3f}:"
        f"d={a.fundido * 1.5:.2f}[v]",
        "-map", "[v]", "-map", "[a]", "-t", f"{total:.4f}",
        "-c:v", "libx264", "-crf", str(cfg["render"]["crf"]), "-preset", cfg["render"]["preset"],
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "aac", "-b:a", cfg["render"]["audio_bitrate"], "-movflags", "+faststart", str(final))
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"Listo: {final}")


if __name__ == "__main__":
    main()
