"""Carpeta de entrega: reel final + portada + caption listos para subir."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image

from .. import config
from ..models import Manifest, parse_ts
from ..narrative import intro_window, pick_intro
from .captions import build_caption


def _fullbleed_cover(manifest: Manifest, out_dir: Path) -> Path:
    """Portada a sangre completa, estilo cinephile: un frame de la escena
    de intro en resolución origen, recortado al centro en 9:16 y escalado
    a lienzo completo. Sin overlay ni barras: el grid del perfil muestra
    solo imagen de película."""
    intro = pick_intro(manifest)
    if manifest.cover_ts:
        mid = parse_ts(manifest.cover_ts)
    else:
        a, b = intro_window(intro)
        mid = (parse_ts(a) + parse_ts(b)) / 2

    frame = out_dir / "_cover_frame.png"
    subprocess.run(
        [config.load()["paths"]["ffmpeg"], "-y", "-ss", f"{mid:.3f}",
         "-i", intro.archivo_origen.replace("\\", "/"),
         "-frames:v", "1", str(frame)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    cover = out_dir / "cover.jpg"
    with Image.open(frame) as im:
        W, H = im.size
        target = 9 / 16
        if W / H > target:  # film landscape: recorte vertical centrado
            new_w = int(H * target)
            box = ((W - new_w) // 2, 0, (W + new_w) // 2, H)
        else:
            new_h = int(W / target)
            box = (0, (H - new_h) // 2, W, (H + new_h) // 2)
        im.crop(box).resize((1080, 1920), Image.Resampling.LANCZOS) \
          .convert("RGB").save(cover, quality=92)
    frame.unlink(missing_ok=True)
    return cover


def export(manifest: Manifest, reel_path: Path, slug: str) -> Path:
    out_dir = config.resolve(config.load()["paths"]["output_dir"]) / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    final = out_dir / f"Reel_{slug}.mp4"
    shutil.copy2(reel_path, final)

    _fullbleed_cover(manifest, out_dir)

    (out_dir / "caption.txt").write_text(build_caption(manifest), encoding="utf-8")
    return out_dir
