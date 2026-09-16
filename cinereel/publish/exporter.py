"""Carpeta de entrega: reel final + portada + caption listos para subir."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageFilter

from .. import config
from ..models import Manifest, parse_ts
from ..narrative import intro_window, pick_intro
from .captions import build_caption


def _caja_recorte(ancho: int, alto: int, align: float,
                  ratio: float = 3 / 4) -> tuple[int, int, int, int]:
    """Ventana de recorte ratio (ancho/alto) dentro de un frame ancho x alto,
    con su centro horizontal en align (0.0 = izq ... 1.0 = der), sin salirse."""
    if ancho / alto > ratio:  # film landscape: recorte vertical
        w = int(alto * ratio)
        cx = int(align * ancho)
        left = min(max(cx - w // 2, 0), ancho - w)
        return left, 0, left + w, alto
    h = int(ancho / ratio)
    top = (alto - h) // 2
    return 0, top, ancho, top + h


def _alinear_al_sujeto(frame_path: Path) -> float | None:
    """x relativo (0-1) del rostro más grande del frame, o None si no hay.
    Detector YuNet (cv2.FaceDetectorYN): OpenCV 5 eliminó las cascadas Haar
    y YuNet además rinde mejor con rostros chicos o de perfil."""
    import cv2

    modelo = config.resolve("assets/models/face_detection_yunet_2023mar.onnx")
    if not Path(modelo).exists():
        return None
    img = cv2.imread(str(frame_path))
    if img is None:
        return None

    alto, ancho = img.shape[:2]
    detector = cv2.FaceDetectorYN.create(
        str(modelo), "", (ancho, alto), score_threshold=0.6)
    _, caras = detector.detect(img)
    if caras is None or len(caras) == 0:
        return None

    x, _, w, _ = max(caras, key=lambda c: float(c[2]) * float(c[3]))[:4]
    return float(x + w / 2) / ancho


def _portada_source(manifest: Manifest) -> tuple[str, float] | None:
    """B9: si el manifiesto trae `portada` (tmdb_id + timestamp), resuelve el
    archivo de esa película desde el banco y devuelve (ruta, segundos). Es la
    decisión editorial del frame del grid; sin ella se cae al comportamiento
    histórico (frame de la intro)."""
    p = manifest.portada
    if not p or not p.timestamp:
        return None
    if p.tmdb_id is not None:
        from ..catalog import load_all
        for mv in load_all(validar_tags=False):
            if mv.tmdb_id == p.tmdb_id:
                return mv.file, parse_ts(p.timestamp)
    return None


def _fullbleed_cover(manifest: Manifest, out_dir: Path) -> Path:
    """Portada estilo cinephile: frame recortado en 3:4 centrado en el sujeto
    (cover_align manual > rostro detectado > centro), colocado en el área del
    grid sobre lienzo negro 1080x1920. El grid del perfil (recorte 3:4 central)
    lo muestra a sangre completa; el 3:4 estira 33% menos que un 9:16 directo,
    así que llega mucho más nítido. Sin overlay.

    Prioridad del frame (B9): manifest.portada > cover_ts > punto medio intro."""
    portada = _portada_source(manifest)
    if portada:
        origen, mid = portada
    else:
        intro = pick_intro(manifest)
        origen = intro.archivo_origen
        if manifest.cover_ts:
            mid = parse_ts(manifest.cover_ts)
        else:
            a, b = intro_window(intro)
            mid = (parse_ts(a) + parse_ts(b)) / 2

    frame = out_dir / "_cover_frame.png"
    subprocess.run(
        [config.load()["paths"]["ffmpeg"], "-y", "-ss", f"{mid:.3f}",
         "-i", origen.replace("\\", "/"),
         "-frames:v", "1", str(frame)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    align = manifest.cover_align
    if align is None:
        align = _alinear_al_sujeto(frame)
    if align is None:
        align = 0.5

    cover = out_dir / "cover.jpg"
    with Image.open(frame) as im:
        box = _caja_recorte(im.width, im.height, align)
        recorte = im.crop(box).resize((1080, 1440), Image.Resampling.LANCZOS)
        # Unsharp suave: recupera la nitidez que se pierde al escalar.
        recorte = recorte.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))

        lienzo = Image.new("RGB", (1080, 1920), (0, 0, 0))
        lienzo.paste(recorte.convert("RGB"), (0, (1920 - 1440) // 2))
        lienzo.save(cover, quality=95)
    frame.unlink(missing_ok=True)
    return cover


def export(manifest: Manifest, reel_path: Path, slug: str) -> Path:
    out_dir = config.resolve(config.load()["paths"]["output_dir"]) / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    final = out_dir / f"Reel_{slug}.mp4"
    shutil.copy2(reel_path, final)

    _fullbleed_cover(manifest, out_dir)

    (out_dir / "caption.txt").write_text(build_caption(manifest), encoding="utf-8")

    # B10: copia permanente del reel. output/ es regenerable y se limpia; el
    # portafolio no puede depender de eso ni desaparecer si Instagram baja la
    # publicación por Content ID. Ruta configurable (nunca hardcodeada).
    portafolio = config.resolve(config.load()["paths"].get("portafolio", "portafolio"))
    portafolio.mkdir(parents=True, exist_ok=True)
    shutil.copy2(final, portafolio / f"Reel_{slug}.mp4")

    return out_dir
